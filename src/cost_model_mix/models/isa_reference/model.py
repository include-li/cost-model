"""Mechanism-level differential envelopes, not whole-kernel time prediction.

Each region exposes a dependency lower envelope and resource service demands.
Identical behavior/context is cancelled before pricing. Otherwise the comparison
retains common resource/dependency context and returns only differences.
"""
from dataclasses import dataclass,asdict
from collections import Counter,defaultdict
from pathlib import Path
import hashlib,json,math,re,difflib,ast
from .safety import load_json,check_case,sha256,allowed_path,InputError
from .extract import extract_kernel
from .geometry import analyze_memory
from .cfg import build_cfg,schedule_paths
from .conditional import stream_conditions

@dataclass
class Context:
    waves:int
    resident_blocks:float
    incoming_blocks:float
    effective_waves:float
    grid_estimate:float
    evidence:list
    grid_shape:tuple=()
    active_compute_units_estimate:float=0.

@dataclass
class Region:
    fingerprint:str
    kind_counts:dict
    resource_demand:dict
    critical_latency:float
    barrier_cycles:float
    unknown:dict
    lookups:list
    geometry:list
    warning:list
    active_service_demand:dict|None=None

def native_semantic_token(inst):
    # Registers and compiler-generated branch labels are alpha-renamable.
    # Constants, opcode/modifiers, memory width, DPP controls and repetition
    # remain hardware behavior, rather than file/candidate labels.
    operands=re.sub(r'(?<!\w)[sv](?:\[\d+:\d+\]|\d+)(?!\w)','REG',inst.operands.split(';',1)[0])
    operands=re.sub(r'\.LBB[\w_]+','BLOCK',operands)
    return inst.opcode,inst.width,inst.loop_weight,operands

def safe_common_prefix(b,c,same_context):
    if not same_context:return 0,0,{'cancelled_prefix':False,'reason':'Resource/wave context changed; common operations can be causally affected.'}
    bt=[native_semantic_token(i) for i in b.instructions];ct=[native_semantic_token(i) for i in c.instructions]
    end=0;value_map={}
    for bi,ci,x,y in zip(b.instructions,c.instructions,bt,ct):
        if x!=y or len(bi.defs)!=len(ci.defs) or len(bi.uses)!=len(ci.uses):break
        # Alpha-renaming is valid only with an established value correspondence.
        # Unknown ABI/live-in roots are not freely permutable registers.
        if any(value_map.get(br,br)!=cr for br,cr in zip(bi.uses,ci.uses)):break
        if len(set(bi.uses))!=len(set(ci.uses)):break
        for br,cr in zip(bi.defs,ci.defs):value_map[br]=cr
        end+=1
    if not end:return 0,0,{'cancelled_prefix':False,'reason':'No proven structurally identical native prefix.'}
    # Do not cancel async memory that can still be outstanding at the cut.
    # Nor split a repeated native loop: its common service can constrain the
    # changed section on every iteration.
    outstanding=[];loop_start=None
    for i in b.instructions[:end]:
        if i.kind.startswith(('vmem','scratch')) or i.kind in ('atomic','lds_load','lds_store','lds_atomic','shuffle') and i.opcode.startswith('ds_'):outstanding.append(i.index)
        if i.kind=='wait' and ('vmcnt(0)' in i.operands or 'lgkmcnt(0)' in i.operands):
            outstanding=[j for j in outstanding if not (b.instructions[j].kind.startswith(('vmem','scratch')) and 'vmcnt(0)' in i.operands or (b.instructions[j].kind.startswith('lds') or b.instructions[j].kind=='shuffle' and b.instructions[j].opcode.startswith('ds_')) and 'lgkmcnt(0)' in i.operands)]
        if i.loop_weight!=1:loop_start=i.index if loop_start is None else min(loop_start,i.index)
    cut=min([end]+outstanding+([loop_start] if loop_start is not None else []))
    return cut,cut,{'cancelled_prefix':bool(cut),'instruction_count':cut,'common_prefix_count':end,'retained_outstanding_memory':outstanding,'retained_loop_start':loop_start,'reason':'Completed identical prefix with unchanged execution context cancels; in-flight memory and loop service remain context.'}

def align_source_stages(baseline_calls,candidate_calls):
    """Align genuine compiler caller symbols; unmatched stages are all changed.

    Matching only cancels/prices corresponding native programs. A rename is
    not taken as proof of equivalence: unmatched programs are priced as removed
    and added, rather than connecting a hand-provided semantic graph.
    """
    import difflib
    key=lambda call:re.sub(r'_[0-9a-f]{10,64}$','',call['kernel_symbol'])
    b=[key(call) for call in baseline_calls];c=[key(call) for call in candidate_calls];pairs=[]
    for kind,lo,hi,clo,chi in difflib.SequenceMatcher(a=b,b=c,autojunk=False).get_opcodes():
        if kind=='equal':pairs.extend(zip(range(lo,hi),range(clo,chi)))
        else:
            pairs.extend((i,None) for i in range(lo,hi));pairs.extend((None,i) for i in range(clo,chi))
    return pairs

from .memory_alignment import MemoryGeometryIndex
from .native_lds import native_lds_geometry

class DifferentialModel:
    def __init__(self,calibration):self.cal=calibration;self.scene_cache={};self.geometry_cache={}

    def context(self,kernel,instance,upper_grid=None):
        h=self.cal.device;r=kernel.resources;w=r['num_waves'];ws=r['wavefront_size'];cu=h['compute_units']
        g=int(h.get('allocation_granule_vgpr',4));regs=math.ceil(max(r['vgpr'],1)/g)*g
        limits=[float(h.get('max_blocks_per_cu',16)),h.get('max_waves_per_cu',40)/max(w,1),h.get('vgpr_words_per_cu',196608)/(regs*w*ws)]
        if r['shared_bytes']:limits.append(h.get('lds_bytes_per_cu',65536)/r['shared_bytes'])
        resident=max(1,math.floor(min(limits)))
        sizes=instance.get('sizes',{});evidence=[]
        if upper_grid is not None:
            grid=float(math.prod(upper_grid));evidence.append('Actual launch extent from verified automatic upper IR, not supplied runtime grid.')
        elif 'total_items' in sizes:
            grid=float(sizes['total_items']);evidence.append('Problem task extent supplied with provenance; task/CTA identity requires upper launch verification.')
        else:
            # A provisional geometry envelope, not a hidden runtime measurement.
            extents=[float(v) for key,v in sizes.items() if isinstance(v,(int,float)) and not isinstance(v,bool) and v>0]
            grid=max(extents or [cu*resident]);evidence.append('Shape-derived workload envelope; exact launch expression not yet recovered.')
        incoming=max(grid/cu,0.)
        # A small grid does not give every CU a fractional wave. It occupies
        # fewer CUs, each with at least one whole workgroup. Service capacity
        # is per active CU; overall stream length remains a separate quantity.
        active_cus=min(float(cu),max(grid,0.));per_active=grid/active_cus if active_cus else 0.
        active=min(resident,per_active);ew=w*active
        evidence.append('Per-active-CU service occupancy; inactive CUs do not dilute a resident workgroup into fractional waves.')
        if h.get('provisional_attributes'):evidence.extend(h['provisional_attributes'])
        return Context(w,resident,incoming,ew,grid,evidence,tuple(upper_grid) if upper_grid is not None else (),active_cus)

    def _lane_sizes(self,kernel,instance):
        sizes=dict(instance.get('sizes',{}));ll=Path(kernel.paths['llir']).read_text() if kernel.paths.get('llir') else ''
        m=re.search(r'define\b.*?@[-\w.$]+\((.*?)\)\s*(?:local_unnamed_addr|#\d+|\{)',ll,re.S)
        if m:
            symbols=[]
            for piece in m.group(1).split(','):
                syms=re.findall(r'%[-\w.$]+',piece)
                if syms:symbols.append(syms[-1].lstrip('%'))
            for formal,actual in zip(kernel.arguments,symbols):
                if formal['name'] in sizes:sizes[actual]=sizes[formal['name']]
        return sizes

    def memory_geometry(self,kernel,instance,context=None):
        if not kernel.paths.get('llir'):return []
        try:
            text=Path(kernel.paths['llir']).read_text();sizes=self._lane_sizes(kernel,instance)
            # The first workgroup is often a special initialization path.
            # For a known compiled launch domain, use boundary and interior
            # representatives rather than treating pid0 as every workgroup.
            domain=context.grid_shape if context is not None else ()
            geometry_key=(kernel.hashes.get('llir') or hashlib.sha256(text.encode()).hexdigest(),kernel.resources['num_waves'],json.dumps(sizes,sort_keys=True),tuple(domain))
            if geometry_key in self.geometry_cache:return self.geometry_cache[geometry_key]
            grid=max(1,int(math.prod(domain))) if domain else 1
            points=[(0,1.)] if grid==1 else [(0,1./grid),(grid-1,1./grid)]+([(grid//2,(grid-2.)/grid)] if grid>2 else [])
            def coordinates(flat):
                dims=list(domain)+[1]*(3-len(domain));x=flat%dims[0];flat//=dims[0];y=flat%dims[1];flat//=dims[1];return x,y,flat%dims[2]
            samples=[(analyze_memory(text,kernel.resources['num_waves'],sizes,coordinates(pid),include_execution=True),weight,pid) for pid,weight in points]
            if len(samples)==1:
                self.geometry_cache[geometry_key]=samples[0][0]
                while len(self.geometry_cache)>2:self.geometry_cache.pop(next(iter(self.geometry_cache)))
                return samples[0][0]
            if len({len(rows) for rows,_,_ in samples})!=1:
                return samples[0][0]+[{'analysis_warning':'Representative CFG access counts differ; pid0 fallback is not full-domain coverage.'}]
            combined=[]
            for index in range(len(samples[0][0])):
                rows=[(data[index],weight,pid) for data,weight,pid in samples]
                # Match accesses by static LLVM occurrence, not result labels.
                g=dict(rows[0][0]);wave_count=len(g.get('waves',[]));averaged=[]
                for wave in range(wave_count):
                    out=dict(g['waves'][wave])
                    for name in ('active_lanes','lines','phase32_lines','groups','unknown_lanes','unknown_control_lanes','known_active_lanes'):
                        out[name]=sum(row.get('waves',[{}]*wave_count)[wave].get(name,0)*weight for row,weight,_ in rows)
                    averaged.append(out)
                g['waves']=averaged
                if any('issued_waves' in row for row,_,_ in rows):g['issued_waves']=sum(row.get('issued_waves',0)*weight for row,weight,_ in rows)
                g['program_domain_samples']=[{'pid':pid,'weight':weight,'active_lanes':[w['active_lanes'] for w in row.get('waves',[])]} for row,weight,pid in rows]
                combined.append(g)
            self.geometry_cache[geometry_key]=combined
            while len(self.geometry_cache)>2:self.geometry_cache.pop(next(iter(self.geometry_cache)))
            return combined
        
        except (ValueError,TypeError,IndexError,RecursionError) as exc:
            return [{'analysis_error':type(exc).__name__,'message':str(exc)}]

    def cache_scene(self,kernel,instance,geometry):
        if not geometry or not geometry.get('base'):
            return 'L2',{'evidence':'scenario_assumed','reason':'No input-shape binding for memory base; shared default L2 scene, not an observed hit rate.'}
        base=geometry['base'].lstrip('%');formal=base
        ll=Path(kernel.paths['llir']).read_text() if kernel.paths.get('llir') else ''
        signature=re.search(r'define\b.*?@[-\w.$]+\((.*?)\)\s*(?:local_unnamed_addr|#\d+|\{)',ll,re.S)
        if signature:
            names=[]
            for piece in signature.group(1).split(','):
                syms=re.findall(r'%[-\w.$]+',piece)
                if syms:names.append(syms[-1].lstrip('%'))
            if base in names and names.index(base)<len(kernel.arguments):formal=kernel.arguments[names.index(base)]['name']
        binding=instance.get('tensor_shapes',{}).get(formal)
        if not binding:return 'L2',{'evidence':'scenario_assumed','reason':'No explicit input-shape binding for '+formal,'base':base}
        shape=binding.get('shape',binding) if isinstance(binding,dict) else binding
        argument=next((a for a in kernel.arguments if a['name']==formal),{})
        typ=argument.get('type','')
        element=2 if 'bf16' in typ or 'f16' in typ else 8 if 'i64' in typ or 'f64' in typ else 1 if 'i8' in typ or 'fp8' in typ else 4
        footprint=math.prod(shape)*element
        knees=self.cal.cache_knees.get('boundaries',[])
        if len(knees)>=2:
            # Whole-allocation working set is a conservative cache-capacity
            # scene. Reuse narrowing must come from actual upper IR/address use.
            level='HBM' if footprint>=max(knees) else 'L2'
        else:level='L2'
        return level,{'evidence':'mechanism_derived_scene','base':base,'formal':formal,'input_shape':shape,'working_set_bytes':footprint,'measured_curve_boundaries':knees,'source':self.cal.cache_knees['source'],'binding_source':binding.get('source') if isinstance(binding,dict) else 'explicit input shape','assumption':'Allocation footprint, not measured hit probability; per-CTA reuse refinement remains separate.'}

    def _regions(self,kernel,instance,context):
        if context.grid_shape and math.prod(context.grid_shape)==0:return []
        geoms=self.memory_geometry(kernel,instance,context);geometry_index=MemoryGeometryIndex(geoms)
        assembly=Path(kernel.paths['amdgcn']).read_text() if kernel.paths.get('amdgcn') else ''
        native_banks,native_bank_proof=native_lds_geometry(assembly,kernel.instructions,kernel.resources['num_waves'],kernel.resources['wavefront_size']) if assembly else ({},{'supported':False,'reason':'No emitted native code object'})
        analysis_warnings=[str(g) for g in geoms if g.get('analysis_error') or g.get('analysis_warning')]
        groups=[];current=[]
        for inst in kernel.instructions:
            current.append(inst)
            if inst.kind=='barrier':groups.append(current);current=[]
        if current:groups.append(current)
        regions=[];native_prices={};native_issued={};native_requests={};native_service={};native_active_service={};native_frontend_service={};native_active_frontend_service={}
        for group in groups:
            demands=defaultdict(float);counts=defaultdict(float);unknown=defaultdict(float);lookups=[];geometry=[];ready={};barrier=0;tokens=[];warning=list(analysis_warnings)
            for inst in group:
                mul=max(inst.loop_weight,0);counts[inst.kind]+=mul
                geom=None;activewaves=float(context.waves);issued_waves=float(context.waves);factor=1.0
                execution_scope=geometry_index.match_execution(inst)
                if execution_scope is not None:
                    issued_waves=float(execution_scope['issued_waves']);activewaves=issued_waves
                match_evidence=None
                if inst.kind in ('vmem_load','vmem_store','lds_load','lds_store','atomic','lds_atomic'):
                    geom,match_evidence=geometry_index.match(inst)
                    if match_evidence['method'] in ('unresolved_compiler_source_geometry','unproven_order_fallback'):
                        warning.append(inst.opcode+': '+match_evidence['reason'])
                if geom is not None:
                    waves=geom.get('waves',[])
                    if waves:
                        activewaves=sum(x['active_lanes']>0 for x in waves);issued_waves=min(issued_waves,geom.get('issued_waves',activewaves))
                        if activewaves:
                            active=sum(x['active_lanes'] for x in waves)/activewaves
                            lines=sum(x['lines'] for x in waves)/activewaves
                            if inst.kind.startswith('vmem'):
                                topo=self.cal.topology(inst.width,inst.kind.endswith('store'),active,lines,phase32_lines=sum(x.get('phase32_lines',x['lines']) for x in waves)/activewaves)
                                factor=topo['factor'];geometry.append({'opcode':inst.opcode,'geometry':geom,'topology':topo,'native_geometry_matching':match_evidence})
                scene_key=(kernel.hashes.get('llir'),json.dumps(instance.get('tensor_shapes',{}),sort_keys=True),geom.get('base') if geom else None)
                if inst.kind.startswith('vmem'):
                    if scene_key not in self.scene_cache:self.scene_cache[scene_key]=self.cache_scene(kernel,instance,geom)
                    cache,cache_evidence=self.scene_cache[scene_key]
                else:cache,cache_evidence='L2',{}
                if geom and geometry:geometry[-1]['cache_scene']={'level':cache,**cache_evidence}
                native_bank=native_banks.get(inst.index)
                # A complete native register slice identifies the exact DS
                # instruction, unlike ambiguous debug-location occurrence zip.
                # It changes BANK lookup only, not LLVM execution/traffic counts.
                use_native_bank=native_bank is not None and native_bank.get('native_exec_unknown_lanes')==0
                bank_geometry=native_bank if use_native_bank else geom
                bank=self.cal.phase_conflict(inst.opcode,bank_geometry) if inst.kind in ('lds_load','lds_store') else {'factor':1}
                if inst.kind in ('lds_load','lds_store') and bank_geometry is not None:
                    geometry.append({'opcode':inst.opcode,'geometry':bank_geometry,'lds_phase':bank,'native_geometry_matching':{'method':'native_instruction_integer_cfg_address_slice','bank_address_only':True,'fixed_point_proof':native_bank_proof} if use_native_bank else match_evidence})
                atomic_unique=None;atomic_scene=None
                if geom and inst.kind in ('atomic','lds_atomic'):
                    waves=geom.get('waves',[]);active=[(i,w) for i,w in enumerate(waves) if w['active_lanes']>0]
                    atomic_counts=geom.get('known_atomic_unique_addresses_per_wave',[])
                    known=[atomic_counts[i] if i<len(atomic_counts) else None for i,w in active]
                    # Existing measured contention curves are full-Wave64.
                    # Partial/unknown scenes keep the disclosed default rather
                    # than pretending their cost was measured by a full wave.
                    if active and not geom.get('unknown_control') and all(w['active_lanes']==64 for i,w in active) and known and all(n is not None for n in known) and len(set(known))==1:
                        atomic_unique=known[0]
                    atomic_scene={'known_full_wave_unique_addresses':atomic_unique,'default_uniform16_scene_used':atomic_unique is None,'partial_wave_curve_not_measured':any(w['active_lanes']!=64 for i,w in active)}
                    geometry.append({'opcode':inst.opcode,'geometry':geom,'atomic_scene':atomic_scene,'native_geometry_matching':match_evidence})
                try:
                    p=self.cal.price(inst,cache=cache,conflict=bank['factor'],atomic_unique_addresses=atomic_unique) if atomic_unique is not None else self.cal.price(inst,cache=cache,conflict=bank['factor'])
                except InputError as e:p=None;warning.append(str(e))
                tokens.append((inst.opcode,mul,activewaves,round(factor,9)))
                native_issued[inst.index]=issued_waves
                if p is None:
                    unknown[inst.opcode]+=mul*issued_waves
                    ready[inst.index]=max([ready.get(d,0) for d in inst.deps] or [0]);continue
                if inst.kind=='barrier':
                    p=self.cal.barrier(context.waves);barrier+=p.latency*mul
                native_prices[inst.index]=p;native_issued[inst.index]=issued_waves;native_requests[inst.index]=activewaves;native_service[inst.index]=(p.service_interval if p.service_interval is not None else p.interval)*mul*issued_waves*factor
                service_resource=p.service_resource or p.resource
                contributing_capacity=self._active_service_capacity(service_resource,context,issued_waves)
                native_active_service[inst.index]=native_service[inst.index]/contributing_capacity
                if inst.kind!='barrier':
                    demands[service_resource]+=(p.service_interval if p.service_interval is not None else p.interval)*mul*issued_waves*factor
                    if p.service_resource is not None:
                        front=p.interval*mul*issued_waves*factor
                        native_frontend_service[inst.index]=front
                        native_active_frontend_service[inst.index]=front/self._active_service_capacity(p.resource,context,issued_waves)
                        demands[p.resource]+=front
                arrival=max([ready.get(d,0) for d in inst.deps] or [0])
                # Loop repetitions affect service demand. Recurrences require
                # their own dependency edge accounting, not latency*N for all ops.
                ready[inst.index]=arrival+(0 if inst.kind=='barrier' or inst.kind.startswith('vmem') and activewaves==0 else p.latency)
                # Barrier residual is charged once as the region-boundary
                # term, not again inside the critical dependency path.
                lookups.append({'opcode':inst.opcode,'count_per_wave':mul,'active_waves':activewaves,'issued_waves':issued_waves,'price':p.as_dict(),'execution_scope_evidence':{'method':'static_compiler_cfg_source_scope','source_location':execution_scope['llvm_debug_location'],'unknown_control':execution_scope.get('unknown_control'),'possible_issued_waves':execution_scope['issued_waves']} if execution_scope is not None else None,'contributing_resource_capacity':contributing_capacity})
            fingerprint=hashlib.sha256(json.dumps(tokens,separators=(',',':')).encode()).hexdigest()
            regions.append(Region(fingerprint,dict(counts),dict(demands),max(ready.values() or [0]),barrier,dict(unknown),lookups,geometry,warning))
        cfg=build_cfg(kernel.instructions)
        critical,trace=schedule_paths(cfg,native_prices,native_issued,native_requests)
        # A CFG path may pass through fewer regions than assembly order suggests.
        # Summing/zipping barrier partitions is not a semantic correspondence.
        # Keep partitions as explanation only; compute one affected-region
        # dependency/resource envelope on real forward paths.
        block_demands=defaultdict(lambda:defaultdict(float));block_active_service=defaultdict(lambda:defaultdict(float));unknown=defaultdict(float)
        for inst in kernel.instructions:
            price=native_prices.get(inst.index);block=cfg.instruction_blocks.get(inst.index)
            if block is None:continue
            if price is not None and inst.kind!='barrier':
                service_resource=price.service_resource or price.resource
                block_demands[block][service_resource]+=native_service[inst.index]
                block_active_service[block][service_resource]+=native_active_service[inst.index]
                if price.service_resource is not None:
                    block_demands[block][price.resource]+=native_frontend_service.get(inst.index,0.)
                    block_active_service[block][price.resource]+=native_active_frontend_service.get(inst.index,0.)
            elif price is None:unknown[inst.opcode]+=inst.loop_weight*native_issued.get(inst.index,context.waves)
        # Different forward branch paths are alternatives, not cumulative work.
        path_demands={};path_active_service={}
        for block in cfg.topological:
            parents=cfg.block_dependencies.get(block,[]);d=defaultdict(float)
            for parent in parents:
                for family,v in path_demands.get(parent,{}).items():d[family]=max(d[family],v)
            for family,v in block_demands[block].items():d[family]+=v
            path_demands[block]=dict(d)
            normalized=defaultdict(float)
            for parent in parents:
                for family,value in path_active_service.get(parent,{}).items():normalized[family]=max(normalized[family],value)
            for family,value in block_active_service[block].items():normalized[family]+=value
            path_active_service[block]=dict(normalized)
        demand={}
        for d in path_demands.values():
            for family,v in d.items():demand[family]=max(demand.get(family,0),v)
        active_demand={}
        for families in path_active_service.values():
            for family,value in families.items():active_demand[family]=max(active_demand.get(family,0),value)
        joined=Region(hashlib.sha256(json.dumps([r.fingerprint for r in regions]).encode()).hexdigest(),dict(Counter(inst.kind for inst in kernel.instructions)),demand,critical,0,dict(unknown),[x for r in regions for x in r.lookups],[x for r in regions for x in r.geometry],[w for r in regions for w in r.warning]+cfg.warnings,active_service_demand=active_demand)
        self.last_native_trace={'cfg_blocks':len(cfg.blocks),'native_backedges':cfg.backedges,'loop_carried':cfg.loop_carried,'scheduled_critical':critical,'path_resource_demand':demand,'partition_count_for_explanation':len(regions),'warnings':cfg.warnings}
        return [joined]

    def _service_capacity(self,resource,context):
        # Latency hiding and service capacity are separate. The initial resource
        # capacity envelope is bounded by available waves, not a tuned op weight.
        if resource in ('VALU','SALU'):return max(1,min(context.effective_waves,4))
        if resource=='MATRIX':return max(1,min(context.effective_waves,4))
        if resource in ('VMEM','LGKM'):return max(1,min(context.effective_waves,4))
        return 1.0

    def _active_service_capacity(self,resource,context,issued_waves):
        # Resident but statically idle waves cannot contribute parallel issue
        # slots to this operation. Additional resident CTAs still can. Scalar
        # operations keep their full native issued-wave count because EXEC
        # does not predicate them; the measured family capacity cap is intact.
        from types import SimpleNamespace
        active_blocks=context.effective_waves/max(context.waves,1)
        active=SimpleNamespace(effective_waves=max(0.,issued_waves*active_blocks))
        return self._service_capacity(resource,active)

    def _region_service(self,region,context):
        return dict(region.active_service_demand) if region.active_service_demand is not None else {k:v/self._service_capacity(k,context) for k,v in region.resource_demand.items()}

    def _envelope(self,region,context):
        service=self._region_service(region,context)
        hiding=max(1,min(context.effective_waves,4))
        # Other waves hide aggregate pipeline stalls; they cannot shorten the
        # true RAW dependency chain of this wave/region. Dividing the critical
        # path by residency would violate its latency lower bound.
        exposed=region.critical_latency
        return max([exposed]+list(service.values())+[0])+region.barrier_cycles,{'service':service,'dependency_exposed':exposed,'barrier':region.barrier_cycles,'latency_hiding_waves':hiding,'critical_chain_not_divided_by_other_waves':True}

    def stream_delta(self,baseline_region,candidate_region,baseline_context,candidate_context):
        # A pipeline of common workgroups does not repeat its latency tail for
        # every item. Only changed service II scales with stream length. Keep
        # the true RAW latency lower bound for the first/last item; do not
        # divide it by other waves or build whole-kernel absolute predictions.
        def components(region,context):
            if region is None:return 0.,0.,0.
            service=max(self._region_service(region,context).values() or [0.])
            tail=max(region.critical_latency,service)+region.barrier_cycles
            length=max(context.incoming_blocks,1.)
            return tail,service,length
        bt,bs,bn=components(baseline_region,baseline_context);ct,cs,cn=components(candidate_region,candidate_context)
        if abs(bn-cn)<1e-9:
            d=(ct-bt)+(bn-1)*(cs-bs)
            return d,{'changed_latency_tail':ct-bt,'changed_service_interval':cs-bs,'common_stream_length_per_cu':bn,'conditional_rule':'delta(L)=changed_latency_tail+(max(L,1)-1)*changed_service_interval'}
        # Genuine upper IR can expose different counts. This remains a delta
        # of the affected region's fill/drain and changed service work only.
        d=(ct-bt)+(cn-1)*cs-(bn-1)*bs
        return d,{'changed_latency_tail':ct-bt,'baseline_stream_length':bn,'candidate_stream_length':cn,'changed_service_work':(cn-1)*cs-(bn-1)*bs}

    def compare_kernels(self,baseline,candidate,instance,baseline_grid=None,candidate_grid=None,candidate_instance=None):
        ci=instance if candidate_instance is None else candidate_instance
        b=extract_kernel(baseline,instance);c=extract_kernel(candidate,ci)
        cb=self.context(b,instance,baseline_grid);cc=self.context(c,ci,candidate_grid)
        def shape_context(x):
            shapes={k:(v.get('shape') if isinstance(v,dict) else v) for k,v in x.get('tensor_shapes',{}).items()}
            return (x.get('sizes',{}),shapes)
        samecontext=asdict(cb)==asdict(cc) and shape_context(instance)==shape_context(ci)
        if baseline_grid is not None and candidate_grid is not None and math.prod(baseline_grid)==math.prod(candidate_grid)==0:
            return {'delta':0.,'cancelled':'verified zero workgroup extents: neither native program executes','baseline_resources':b.resources,'candidate_resources':c.resources,'unknown_delta':{},'regions':[]}
        # Exact lowered equivalence cancels even when source names differ.
        if b.hashes.get('amdgcn')==c.hashes.get('amdgcn') and b.resources==c.resources and samecontext:
            return {'delta':0.0,'cancelled':'identical native artifact and resource context','baseline_resources':b.resources,'candidate_resources':c.resources,'unknown_delta':{},'regions':[]}
        cut_b,cut_c,cancellation=safe_common_prefix(b,c,samecontext)
        # Only the affected suffix plus necessary outstanding/loop context is
        # priced. Completed common work is not a whole-kernel time estimate.
        b.instructions=b.instructions[cut_b:];c.instructions=c.instructions[cut_c:]
        rb=self._regions(b,instance,cb);rc=self._regions(c,ci,cc)
        rows=[];delta=0;unknown_delta=defaultdict(float)
        for idx in range(max(len(rb),len(rc))):
            br=rb[idx] if idx<len(rb) else None;cr=rc[idx] if idx<len(rc) else None
            # Equal opcode counts/token prices are NOT equal hardware
            # behavior: dependencies, addresses or CFG successors can differ.
            # Native equivalence is already proven above; do not cancel a
            # changed region merely because its inventory fingerprint matches.
            if br and cr and br.fingerprint==cr.fingerprint and samecontext and b.hashes.get('amdgcn')==c.hashes.get('amdgcn'):
                rows.append({'index':idx,'cancelled':True,'reason':'same hardware tokens and context'});continue
            eb,xb=self._envelope(br,cb) if br else (0,{})
            ec,xc=self._envelope(cr,cc) if cr else (0,{})
            d,stream_explanation=self.stream_delta(br,cr,cb,cc);delta+=d
            for op,n in (cr.unknown.items() if cr else []):unknown_delta[op]+=n
            for op,n in (br.unknown.items() if br else []):unknown_delta[op]-=n
            rows.append({'index':idx,'cancelled':False,'delta':d,'stream_differential':stream_explanation,'changed_demand':{k:(cr.resource_demand.get(k,0) if cr else 0)-(br.resource_demand.get(k,0) if br else 0) for k in set((br.resource_demand if br else {}))|set((cr.resource_demand if cr else {}))},'baseline_context_envelope':xb,'candidate_context_envelope':xc,'baseline_lookups':br.lookups if br else [],'candidate_lookups':cr.lookups if cr else [],'baseline_geometry':br.geometry if br else [],'candidate_geometry':cr.geometry if cr else [],'warnings':(br.warning if br else [])+(cr.warning if cr else [])})
        return {'delta':delta,'baseline_resources':b.resources,'candidate_resources':c.resources,'baseline_context':asdict(cb),'candidate_context':asdict(cc),'unknown_delta':dict(unknown_delta),'regions':rows,'artifact_hashes':{'baseline':b.hashes,'candidate':c.hashes},'extraction_warnings':b.warnings+c.warnings,'common_prefix_cancellation':cancellation}

    def changed_stage(self,record,instance,grid,side):
        """A wholly added/removed native stage is itself differential work.

        This is not a whole-operator runtime prediction. Default-stream launch
        overhead is uncalibrated here, and retained as a signed nonnegative
        term. Its sign can reinforce a comparison, never silently reverse one.
        """
        kernel=extract_kernel(record,instance);context=self.context(kernel,instance,grid)
        if grid is not None and math.prod(grid)==0:return {'delta':0.,'change':'unexecuted_zero_grid_stage','unknown_delta':{},'regions':[],'artifact_hashes':kernel.hashes}
        regions=self._regions(kernel,instance,context);delta=0.;rows=[];unknown=defaultdict(float);sign=1. if side=='candidate' else -1.
        for region in regions:
            value,explanation=self.stream_delta(region if side=='baseline' else None,region if side=='candidate' else None,context,context);delta+=value
            for opcode,count in region.unknown.items():unknown[opcode]+=sign*count
            _,envelope=self._envelope(region,context)
            rows.append({'delta':value,'entire_stage_changed':True,'stream_differential':explanation,'context_envelope':envelope,'lookups':region.lookups,'geometry':region.geometry,'warnings':region.warning})
        return {'delta':delta,'change':'added_native_stage' if side=='candidate' else 'removed_native_stage','resources':kernel.resources,'context':asdict(context),'unknown_delta':dict(unknown),'regions':rows,'artifact_hashes':kernel.hashes,'extraction_warnings':kernel.warnings,'uncalibrated_launch_term':{'sign':int(sign),'magnitude':'nonnegative','source':'serial default-stream extra/removed launch; no operator-timing calibration'}}

    def check_upper(self,case,baseline_count,candidate_count):
        spec=case.get('upper_ir')
        if not isinstance(spec,dict) or not all(spec.get(k) for k in ('baseline','candidate')):
            return 'Multi-stage comparisons require two genuine compiler-produced upper IR artifacts.'
        for side,count in (('baseline',baseline_count),('candidate',candidate_count)):
            try:
                p=allowed_path(spec[side]);ir=load_json(p)
                dialect=ir.get('dialect')
                if dialect not in ('host_ast_ssa.v1','symbolic_python_caller.v1','source_launch_geometry.v1'):return 'Unsupported upper IR dialect; a real importer is needed, not a handwritten graph.'
                if ir.get('handwritten_callgraph') is not False:return 'Upper IR graph is not attested compiler-generated.'
                if dialect=='source_launch_geometry.v1':
                    if baseline_count!=1 or candidate_count!=1 or count!=1:return 'A scalar launch slice cannot prove multi-stage operator coverage.'
                    if ir.get('scope')!='single_native_launch_extent_not_full_callgraph':return 'Invalid source launch projection scope.'
                    if ir.get('gpu_body_execution') is not False or ir.get('tensor_values_available') is not False or ir.get('operator_timing_used') is not False:return 'Grid projection must be source/shape-only.'
                    k=case[side]['kernels'][0]
                    if load_json(k['metadata']).get('hash')!=ir.get('compiled_hash'):return 'Grid projection compiler binding changed.'
                    if any(sha256(k[field])!=ir.get('native_artifact_sha256',{}).get(field) for field in ('ttgir','llir','amdgcn')):return 'Grid projection native artifact binding changed.'
                    if not ir.get('scalar_ssa_slice') or not ir.get('source_callback_proof'):return 'Grid projection lacks an actual source dependency/callback proof.'
                if dialect=='symbolic_python_caller.v1':
                    if ir.get('gpu_body_execution') is not False or ir.get('tensor_values_available') is not False:return 'Caller trace must be shape-only compilation, not tensor execution.'
                elif ir.get('operator_timing_used') is not False:return 'Upper IR timing isolation is not established.'
                if sha256(ir['source'])!=ir.get('source_sha256'):return 'Upper IR source hash no longer matches.'
                for dependency in ir.get('dependency_sources',[]):
                    if sha256(allowed_path(dependency['source']))!=dependency.get('source_sha256'):return 'Upper IR dependency source changed.'
                projection=ir.get('automatic_scope_projection')
                if projection:
                    for proof in projection.get('omitted_native_stages',[]):
                        if not proof.get('same_compiler_hash_in_both_variants'):return 'Unproven omitted native stage.'
                        if sha256(allowed_path(proof['metadata']))!=proof.get('metadata_sha256') or sha256(allowed_path(proof['amdgcn']))!=proof.get('native_sha256'):return 'Omitted native compiler proof changed.'
                        if load_json(proof['metadata']).get('hash')!=proof.get('compiled_hash'):return 'Omitted native compiler hash does not match proof.'
                    for proof in projection.get('compiler_state_sources',[])+projection.get('native_registry_sources',[]):
                        if sha256(allowed_path(proof['source']))!=proof.get('sha256'):return 'Compiler state/projection provenance changed.'
                    other=load_json(allowed_path(spec['candidate' if side=='baseline' else 'baseline']))
                    effects=[op for op in ir['operations'] if op.get('op')=='host.opaque_gpu_effect']
                    other_effects=[op for op in other['operations'] if op.get('op')=='host.opaque_gpu_effect']
                    if effects!=other_effects:return 'A source-opaque GPU effect changed; native lowering is required.'
                    for effect in effects:
                        if sha256(allowed_path(effect['source']))!=effect.get('source_sha256'):return 'Source-opaque effect provenance changed.'
                    if not projection.get('serial_default_stream_required'):return 'Opaque projection requires source-serial default-stream proof.'
                elif any(op.get('op')=='host.opaque_gpu_effect' for op in ir['operations']):return 'Opaque GPU effects require explicit common-stage projection and matching context proof.'
                producer=allowed_path(ir['producer'])
                if sha256(producer)!=ir.get('frontend_sha256',ir.get('producer_sha256')):return 'Upper IR producer hash no longer matches.'
                if dialect in ('symbolic_python_caller.v1','source_launch_geometry.v1'):
                    for binding in ir.get('automatic_module_bindings',[]):
                        if sha256(allowed_path(binding['source']))!=binding.get('source_sha256'):return 'Automatically resolved GPU module source changed.'
                    launches=[ir['operations'][x] for x in ir['launches']]
                else:
                    ops={x['result']:x for x in ir['operations']};launches=[ops[x] for x in ir['launches']]
                if len(launches)!=count:return 'Upper IR launch coverage does not match the provided native stage bundle.'
                if any(x.get('control_conditions') for x in launches):return 'Unresolved host control requires explicit compiler specialization; not all launch alternatives execute.'
                for launch in launches:
                    if any(isinstance(proof,dict) and proof.get('derivation')=='source scalar expression' for proof in launch.get('argument_derivations',{}).values()):
                        if launch.get('scalar_argument_source_sha256')!=ir.get('source_sha256'):return 'Source scalar argument proof is not tied to the verified host source.'
                names=[]
                for k in case[side]['kernels']:
                    name=extract_kernel(k,case.get('instance',{})).metadata.get('name')
                    if not name:
                        text=Path(k['ttgir']).read_text();m=re.search(r'tt\.func\s+(?:public\s+)?@([\w.$]+)',text);name=m.group(1) if m else ''
                    names.append(name)
                alias=ir.get('native_callable_aliases');mapping={}
                if alias:
                    if sha256(alias['source'])!=alias.get('source_sha256') or sha256(alias['resolver'])!=alias.get('resolver_sha256'):return 'Automatic callable alias provenance changed.'
                    mapping=alias['aliases']
                def linked(name,symbol):
                    if name==symbol or name.startswith(symbol+'_'):return True
                    return any((name==fn or name.startswith(fn+'_')) and symbol in originals for fn,originals in mapping.items())
                if any(not linked(name,x['kernel_symbol']) for name,x in zip(names,launches)):
                    return 'Native/upper kernel identity needs automatic symbol/provenance linkage.'
            except (KeyError,ValueError,OSError,TypeError) as e:return 'Invalid upper IR: '+str(e)
        return None

    def caller_instance(self,record,instance,launch):
        derived=json.loads(json.dumps(instance));parent=Path(record['amdgcn']).parent
        source=next((parent/n for n in ('kernel.py','kernel.source') if (parent/n).exists()),None)
        if not source:return derived
        try:
            tree=ast.parse(source.read_text());functions=[n for n in tree.body if isinstance(n,ast.FunctionDef)]
            expected=extract_kernel(record,instance).metadata.get('name','')
            matching=[n for n in functions if n.name==expected or expected.startswith(n.name+'_')]
            fn=matching[0] if matching else functions[0] if len(functions)==1 else None
            if fn is None:return derived
            for index,(formal,value) in enumerate(zip(fn.args.posonlyargs+fn.args.args,launch.get('arguments',[]))):
                if isinstance(value,dict) and 'shape' in value:
                    derived.setdefault('tensor_shapes',{})[formal.arg]={'shape':value['shape'],'source':'verified automatic caller allocation/argument shape'}
                elif isinstance(value,(int,float)) and not isinstance(value,bool) and not 'grid' in formal.arg:
                    proof=launch.get('argument_derivations',{}).get(str(index))
                    source_scalar=bool(isinstance(proof,dict) and proof.get('derivation')=='source scalar expression' and proof.get('source_sha256')==launch.get('scalar_argument_source_sha256') and proof.get('source_expression'))
                    if 'stride' not in formal.arg or isinstance(proof,dict) and proof.get('derivation') in ('source allocator','source view/slice propagation','source entry assert contiguity contract') or source_scalar:
                        derived.setdefault('sizes',{})[formal.arg]=value
                        if 'stride' in formal.arg:derived.setdefault('provenance',{}).setdefault('strides_derived_from_verified_source_ir',{})[formal.arg]=proof
        except (SyntaxError,ValueError,IndexError,OSError):pass
        return derived

    def compare(self,case):
        case=check_case(case);bs=case['baseline'].get('kernels',[]);cs=case['candidate'].get('kernels',[])
        base={'id':case.get('id'),'model_version':'causal-cfg-native-lds-complete-domain-layout-delta-v15','cost_unit':'normalized primitive cycles','calibration_tables':self.cal.hashes}
        if (not bs or not cs or len(bs)!=len(cs)) and not case.get('upper_ir'):
            return dict(base,result='insufficient_evidence',reason='missing paired lowered artifacts, or a changed graph without genuine automatic upper IR',delta_cost=None)
        if len(bs)>1 or len(cs)>1 or case.get('upper_ir'):
            invalid=self.check_upper(case,len(bs),len(cs))
            if invalid:return dict(base,result='insufficient_evidence',reason=invalid,delta_cost=None)
        diffs=[];unknown=defaultdict(float);delta=0
        grids={'baseline':[],'candidate':[]};calls={'baseline':[],'candidate':[]}
        if case.get('upper_ir'):
            for side in grids:
                ir=load_json(case['upper_ir'][side])
                if ir.get('dialect') in ('symbolic_python_caller.v1','source_launch_geometry.v1'):
                    calls[side]=[ir['operations'][i] for i in ir['launches']];grids[side]=[x.get('grid') for x in calls[side]]
        alignment=list(zip(range(len(bs)),range(len(cs)))) if len(bs)==len(cs) else align_source_stages(calls['baseline'],calls['candidate'])
        if len(bs)!=len(cs) and (len(calls['baseline'])!=len(bs) or len(calls['candidate'])!=len(cs)):
            return dict(base,result='insufficient_evidence',reason='Changed graph requires an imported genuine symbolic caller, not an inferred stage sequence.',delta_cost=None)
        launch_signs=[]
        for bi_index,ci_index in alignment:
            b=bs[bi_index] if bi_index is not None else None;c=cs[ci_index] if ci_index is not None else None
            bg=grids['baseline'][bi_index] if bi_index is not None and bi_index<len(grids['baseline']) else None
            cg=grids['candidate'][ci_index] if ci_index is not None and ci_index<len(grids['candidate']) else None
            bi=case.get('instance',{});ci=case.get('instance',{})
            if bi_index is not None and bi_index<len(calls['baseline']):bi=self.caller_instance(b,bi,calls['baseline'][bi_index])
            if ci_index is not None and ci_index<len(calls['candidate']):ci=self.caller_instance(c,ci,calls['candidate'][ci_index])
            if b is None:d=self.changed_stage(c,ci,cg,'candidate')
            elif c is None:d=self.changed_stage(b,bi,bg,'baseline')
            else:d=self.compare_kernels(b,c,bi,bg,cg,candidate_instance=ci)
            d['source_stage_pair']={'baseline':bi_index,'candidate':ci_index};diffs.append(d);delta+=d['delta']
            if d.get('uncalibrated_launch_term'):launch_signs.append(d['uncalibrated_launch_term']['sign'])
            for op,n in d['unknown_delta'].items():unknown[op]+=n
        nonzero={k:v for k,v in unknown.items() if abs(v)>1e-9}
        if nonzero:
            result='insufficient_evidence';reason='critical differential native primitive lacks independent calibration'
        elif launch_signs and not (delta<0 and all(sign<0 for sign in launch_signs) or delta>0 and all(sign>0 for sign in launch_signs)):
            result='insufficient_evidence';reason='Uncalibrated extra/removed launch can oppose the changed native cost; independent launch calibration is required.'
        elif abs(delta)<1e-9:result='indistinguishable';reason='no distinguishable changed hardware envelope'
        else:result='candidate_better' if delta<0 else 'baseline_better';reason='differential dependency/resource envelope'
        sizes=case.get('instance',{}).get('sizes',{});shapes=case.get('instance',{}).get('tensor_shapes',{})
        shape_extents=[n for binding in shapes.values() for n in (binding.get('shape',[]) if isinstance(binding,dict) else binding)]
        has_extent=any(isinstance(v,(int,float)) and not isinstance(v,bool) for v in sizes.values()) or any(isinstance(v,(int,float)) for v in shape_extents)
        explicit_symbolic=any(value is None or isinstance(value,str) for value in sizes.values())
        real_grid=bool(grids['baseline'] or grids['candidate'])
        conditional=None
        if not real_grid and (explicit_symbolic or not has_extent) and not nonzero:
            partitions=[]
            for difference in diffs:
                bcontext=difference.get('baseline_context',{});ccontext=difference.get('candidate_context',{})
                domain=max(1.,*(min(context.get('resident_blocks',1),4/max(context.get('waves',1),1)) for context in (bcontext,ccontext)))
                for region in difference.get('regions',[]):
                    equation=region.get('stream_differential',{})
                    if 'changed_service_interval' in equation:
                        partitions.append(stream_conditions(equation['changed_latency_tail'],equation['changed_service_interval'],domain))
            conditional={'partitions':partitions,'complete_global_parameter_partition':False,'reason':'Problem extent/launch relation is uninstantiated; these are hardware-derived fixed-context stream conditions, not an invented N threshold.','validity_conditions':['Compiled loop repetition, active-lane geometry and disclosed cache scenes must remain those of each listed context.','L domain starts at the active-wave service saturation bound; smaller streams require context repricing.'],'instantiated_shape_required_for_numeric_direction':True}
            result='insufficient_evidence';reason='problem scale is not instantiated; hardware-only symbolic conditions are retained';delta=None
        return dict(base,result=result,reason=reason,delta_cost=delta,unpriced_differential=nonzero,kernel_differences=diffs,source_stage_alignment=alignment,uncalibrated_launch_signs=launch_signs,conditional_comparison=conditional,assumptions=['Initial capacity envelope capped at four concurrent service streams; independent multiwave refinement pending.','Memory addresses analyzed symbolically; closest measured topology and declared cache scene, not observed operator hit rates.'])
