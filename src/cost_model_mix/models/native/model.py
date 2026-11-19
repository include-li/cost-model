"""Single-candidate native hardware mechanisms for native-ranking.v1."""
from ..primitive_tables import capacity_scene
from ..grid_domain import DomainError
from ..memory_service import service as memory_service
from ...decision_facts import DecisionFacts

from dataclasses import dataclass, asdict

from collections import Counter, defaultdict

from pathlib import Path

import hashlib, json, math, re, difflib, ast

from .safety import load_json, sha256, allowed_path, InputError

from .extract import extract_kernel,kernel_metadata

from .geometry import analyze_memory

from .cfg import build_cfg, schedule_paths

from ..resources import Context,context as resource_context
from ...core.hardware_contract import HardwareContract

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
    decision_facts:object=None

from .memory_alignment import MemoryGeometryIndex

from .native_lds import native_lds_geometry

class NativeModel:

    def __init__(self,calibration):
        self.cal=calibration
        self.scene_cache={}
        self.geometry_cache={}
        self.hardware_contract=HardwareContract.from_device(getattr(calibration,'device',{}))

    def context(self,kernel,instance,upper_grid=None):
        return resource_context(self.cal,kernel,instance,upper_grid)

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
            from ..static_memory import bind
            initialized=bind(instance)
            geometry_key=(kernel.hashes.get('llir') or hashlib.sha256(text.encode()).hexdigest(),kernel.hashes.get('ttgir'),kernel.resources['num_waves'],json.dumps(sizes,sort_keys=True),tuple(domain),getattr(initialized,'identity',None))
            if geometry_key in self.geometry_cache:return self.geometry_cache[geometry_key]
            inferred=None;partial=getattr(self,'partial_ttgir_geometry',False)
            if getattr(self,'analysis_policy',{}).get('runtime_data_estimates') and hasattr(self,'ttgir_model'):
                from .ttgir_guidance import geometry_from_ttgir
                try:inferred=geometry_from_ttgir(self,kernel,instance,context,global_only=partial)
                except (ValueError,TypeError,IndexError,KeyError,RecursionError):inferred=None
                if inferred is not None and not partial:
                    self.geometry_cache[geometry_key]=inferred
                    while len(self.geometry_cache)>2:self.geometry_cache.pop(next(iter(self.geometry_cache)))
                    return inferred
            grid=max(1,int(math.prod(domain))) if domain else 1
            from ..grid_domain import domain_points,coordinates as domain_coordinates
            typed=getattr(self,'ttgir_model',None)
            program=typed.program({'ttgir':kernel.paths['ttgir']}) if typed is not None and kernel.paths.get('ttgir') else None
            points=domain_points(domain or (1,),program,instance)
            def coordinates(flat):
                return domain_coordinates(flat,domain or (1,))
            remaining=frozenset(('lds_load','lds_store','lds_atomic')) if inferred is not None else None
            samples=[(analyze_memory(text,kernel.resources['num_waves'],sizes,coordinates(pid),include_execution=True,memory_kinds=remaining,static_memory=initialized,grid_shape=domain),weight,pid) for pid,weight in points]
            if program is not None and any(pid is None for _,_,pid in samples):
                fact={'kind':'symbolic launch domain bound',
                      'reason':getattr(program,'launch_domain_bounds',{}).get(tuple(domain or (1,)))}
                for rows,_,_ in samples:
                    for row in rows:row.setdefault('domain_analysis_approximations',[]).append(fact)
            if len(samples)==1:
                self.geometry_cache[geometry_key]=(inferred or [])+samples[0][0]
                while len(self.geometry_cache)>2:self.geometry_cache.pop(next(iter(self.geometry_cache)))
                return self.geometry_cache[geometry_key]
            from ..memory_geometry import merge_domain_geometry
            combined=(inferred or [])+merge_domain_geometry(samples)
            self.geometry_cache[geometry_key]=combined
            while len(self.geometry_cache)>2:self.geometry_cache.pop(next(iter(self.geometry_cache)))
            return combined
        
        except DomainError:
            raise
        except (ValueError,TypeError,IndexError,RecursionError) as exc:
            return [{'analysis_error':type(exc).__name__,'message':str(exc)}]

    def cache_scene(self,kernel,instance,geometry):
        if not geometry or not geometry.get('base'):
            return 'HBM',{'evidence':'unavailable_locality_bound','reason':'No input-shape binding; retain backing-memory completion rather than assume cache residency.'}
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
        if not binding:return 'HBM',{'evidence':'unavailable_locality_bound','reason':'No explicit input-shape binding for '+formal,'base':base}
        shape=binding.get('shape',binding) if isinstance(binding,dict) else binding
        argument=next((a for a in kernel.arguments if a['name']==formal),{})
        typ=argument.get('type','')
        element=2 if 'bf16' in typ or 'f16' in typ else 8 if 'i64' in typ or 'f64' in typ else 1 if 'i8' in typ or 'fp8' in typ else 4
        footprint=math.prod(shape)*element
        knees=self.cal.cache_knees.get('boundaries',[])
        if len(knees)>=2:
            # Whole-allocation working set is a conservative cache-capacity
            # scene. Reuse narrowing must come from actual upper IR/address use.
            level=capacity_scene(self.cal.cache_knees,footprint)
        else:level='HBM'
        return level,{'evidence':'mechanism_derived_scene','base':base,'formal':formal,'input_shape':shape,'working_set_bytes':footprint,'measured_curve_boundaries':knees,'effective_cache_plateaus':self.cal.cache_knees.get('plateaus',[]),'source':self.cal.cache_knees['source'],'binding_source':binding.get('source') if isinstance(binding,dict) else 'explicit input shape','assumption':'Allocation footprint, not measured hit probability; per-CTA reuse refinement remains separate.'}

    def _regions(self,kernel,instance,context):
        from ...execution import evidence_enabled
        collect_evidence=evidence_enabled()
        decisions=DecisionFacts()
        if context.grid_shape and math.prod(context.grid_shape)==0:return []
        geoms=self.memory_geometry(kernel,instance,context);geometry_index=MemoryGeometryIndex(geoms)
        decisions.collect(geoms)
        assembly=Path(kernel.paths['amdgcn']).read_text() if kernel.paths.get('amdgcn') else ''
        if assembly:
            bank_cache=getattr(self,'native_bank_cache',None)
            if bank_cache is None:bank_cache={};self.native_bank_cache=bank_cache
            bank_key=(hashlib.sha256(assembly.encode()).digest(),kernel.resources['num_waves'],kernel.resources['wavefront_size'])
            if bank_key not in bank_cache:
                bank_cache[bank_key]=native_lds_geometry(assembly,kernel.instructions,kernel.resources['num_waves'],kernel.resources['wavefront_size'])
                while len(bank_cache)>8:bank_cache.pop(next(iter(bank_cache)))
            native_banks,native_bank_proof=bank_cache[bank_key]
        else:native_banks,native_bank_proof={},{'supported':False,'reason':'No emitted native code object'}
        analysis_warnings=[str(g) for g in geoms if g.get('analysis_error') or g.get('analysis_warning')]
        groups=[];current=[]
        for inst in kernel.instructions:
            current.append(inst)
            if inst.kind=='barrier':groups.append(current);current=[]
        if current:groups.append(current)
        regions=[];native_prices={};native_issued={};native_requests={};native_service={};native_active_service={};native_frontend_service={};native_active_frontend_service={};memory_work={}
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
                    if match_evidence['method'] in ('unresolved_compiler_source_geometry','unattributed_geometry_bound','compiler_source_compatible_geometry_bound'):
                        warning.append(inst.opcode+': '+match_evidence['reason'])
                        decisions.backend_uncertainty=True
                scene_key=(kernel.hashes.get('llir'),json.dumps(instance.get('tensor_shapes',{}),sort_keys=True),geom.get('base') if geom else None)
                if inst.kind.startswith('vmem'):
                    if scene_key not in self.scene_cache:self.scene_cache[scene_key]=self.cache_scene(kernel,instance,geom)
                    cache,cache_evidence=self.scene_cache[scene_key]
                    decisions.runtime_bounds=True
                else:cache,cache_evidence='L2',{}
                if geom is not None:
                    waves=geom.get('waves',[])
                    # Runtime-data-dependent lanes are feasible, not known:
                    # the knowable point uses the compile-proven lane set and
                    # records the dense remainder as an explicit conditional.
                    point_waves=geom.get('known_waves') or waves
                    if geom.get('known_waves') and waves!=point_waves:
                        geometry.append({'opcode':inst.opcode,'runtime_conditional_traffic':{'known_waves':point_waves,'feasible_waves':waves,
                            'contract':'Runtime-mask lanes stay feasible upper-side traffic; never sampled, never a known cost'}})
                    if waves:
                        activewaves=sum(x['active_lanes']>0 for x in waves);issued_waves=min(issued_waves,geom.get('issued_waves',activewaves))
                        if activewaves:
                            expected=max(geom.get('issued_waves',activewaves),1e-30)
                            active=sum(x['active_lanes'] for x in point_waves)/expected
                            lines=sum(x['lines'] for x in point_waves)/expected
                            if inst.kind.startswith('vmem'):
                                topo=self.cal.topology(inst.width,inst.kind.endswith('store'),active,lines,cache=cache,path='buffer' if inst.opcode.startswith(('buffer','scratch')) else 'global',phase32_lines=sum(x.get('phase32_lines',x['lines']) for x in point_waves)/expected)
                                factor=topo['factor'];geometry.append({'opcode':inst.opcode,'geometry':geom,'topology':topo,'native_geometry_matching':match_evidence})
                if geom and geometry:geometry[-1]['cache_scene']={'level':cache,**cache_evidence}
                native_bank=native_banks.get(inst.index)
                # A complete native register slice identifies the exact DS
                # instruction, unlike ambiguous debug-location occurrence zip.
                # It changes BANK lookup only, not LLVM execution/traffic counts.
                use_native_bank=native_bank is not None and native_bank.get('native_exec_unknown_lanes')==0
                bank_geometry=native_bank if use_native_bank else geom
                bank=self.cal.phase_conflict(inst.opcode,bank_geometry) if inst.kind in ('lds_load','lds_store') else {'factor':1}
                if inst.kind in ('lds_load','lds_store'):decisions.collect([{'lds_phase':bank}])
                if inst.kind in ('lds_load','lds_store') and bank_geometry is not None:
                    if collect_evidence: geometry.append({'opcode':inst.opcode,'geometry':bank_geometry,'lds_phase':bank,'native_geometry_matching':{'method':'native_instruction_integer_cfg_address_slice','bank_address_only':True,'fixed_point_proof':native_bank_proof} if use_native_bank else match_evidence})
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
                    atomic_scene={'known_full_wave_unique_addresses':atomic_unique,'measured_contention_envelope_used':atomic_unique is None,'partial_wave_curve_not_measured':any(w['active_lanes']!=64 for i,w in active)}
                    if collect_evidence: geometry.append({'opcode':inst.opcode,'geometry':geom,'atomic_scene':atomic_scene,'native_geometry_matching':match_evidence})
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
                if inst.kind.startswith('vmem'):
                    store=inst.kind.endswith('store')
                    point_waves=geom.get('known_waves') if geom is not None and geom.get('known_waves') else (geom.get('waves',[]) if geom is not None else [])
                    # Stores dirty whole lines just as loads fetch them; both
                    # directions are line-granular channel traffic.
                    byte_count=(sum(wave['lines']*64 for wave in point_waves)
                                if point_waves else issued_waves*64*64)
                    bound=memory_service(self.cal).bound(byte_count,'store' if store else 'load',cache,context.active_compute_units_estimate,inst.opcode)
                    if bound is not None:
                        resource,work,proof=bound
                        memory_work[inst.index]=(resource,work)
                        demands[resource]+=work*mul
                        if collect_evidence:geometry.append({'memory_service_contract':proof,'opcode':inst.opcode})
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
                lookups.append({'opcode':inst.opcode,'count_per_wave':mul,'active_waves':activewaves,'issued_waves':issued_waves,'price':p.as_dict() if collect_evidence else p,'execution_scope_evidence':{'method':'static_compiler_cfg_source_scope','source_location':execution_scope['llvm_debug_location'],'unknown_control':execution_scope.get('unknown_control'),'possible_issued_waves':execution_scope['issued_waves']} if collect_evidence and execution_scope is not None else None,'contributing_resource_capacity':contributing_capacity})
                if inst.index in memory_work:lookups[-1]['memory_service']=memory_work[inst.index]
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
            if inst.index in memory_work:
                resource,work=memory_work[inst.index]
                block_demands[block][resource]+=work*inst.loop_weight
                block_active_service[block][resource]+=work*inst.loop_weight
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
        joined.decision_facts=decisions
        self.last_native_trace={'cfg_blocks':len(cfg.blocks),'native_backedges':cfg.backedges,'loop_carried':cfg.loop_carried,'scheduled_critical':critical,'path_resource_demand':demand,'partition_count_for_explanation':len(regions),'warnings':cfg.warnings}
        return [joined]

    def _service_capacity(self,resource,context):
        # Latency hiding and service capacity are separate. The initial resource
        # capacity envelope is bounded by available waves, not a tuned op weight.
        return self.hardware_contract.service_capacity(resource,context.effective_waves)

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

    def caller_instance(self,record,instance,launch):
        derived=json.loads(json.dumps(instance));parent=Path(record['amdgcn']).parent
        source=next((parent/n for n in ('kernel.py','kernel.source') if (parent/n).exists()),None)
        if not source:return derived
        try:
            tree=ast.parse(source.read_text());functions=[n for n in tree.body if isinstance(n,ast.FunctionDef)]
            expected=kernel_metadata(record).get('name','')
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

    def check_caller(self, spec, instance):
        caller_path = spec.get('upper_ir')
        records = spec.get('kernels', [])
        count = len(records)
        if not caller_path:
            return 'Missing genuine caller IR.'
        try:
            p = allowed_path(caller_path)
            ir = load_json(p)
            dialect = ir.get('dialect')
            if dialect not in ('host_ast_ssa.v1', 'symbolic_python_caller.v1', 'source_launch_geometry.v1'):
                return 'Unsupported upper IR dialect; a real importer is needed, not a handwritten graph.'
            if ir.get('handwritten_callgraph') is not False:
                return 'Upper IR graph is not attested compiler-generated.'
            if dialect == 'source_launch_geometry.v1':
                if count != 1:
                    return 'A scalar launch slice cannot prove multi-stage operator coverage.'
                if ir.get('scope') != 'single_native_launch_extent_not_full_callgraph':
                    return 'Invalid source launch projection scope.'
                if ir.get('gpu_body_execution') is not False or ir.get('tensor_values_available') is not False or ir.get('operator_timing_used') is not False:
                    return 'Grid projection must be source/shape-only.'
                k = records[0]
                if load_json(k['metadata']).get('hash') != ir.get('compiled_hash'):
                    return 'Grid projection compiler binding changed.'
                if any((sha256(k[field]) != ir.get('native_artifact_sha256', {}).get(field) for field in ('ttgir', 'llir', 'amdgcn'))):
                    return 'Grid projection native artifact binding changed.'
                if not ir.get('scalar_ssa_slice') or not ir.get('source_callback_proof'):
                    return 'Grid projection lacks an actual source dependency/callback proof.'
            if dialect == 'symbolic_python_caller.v1':
                if ir.get('gpu_body_execution') is not False or ir.get('tensor_values_available') is not False:
                    return 'Caller trace must be shape-only compilation, not tensor execution.'
            elif ir.get('operator_timing_used') is not False:
                return 'Upper IR timing isolation is not established.'
            if sha256(ir['source']) != ir.get('source_sha256'):
                return 'Upper IR source hash no longer matches.'
            for dependency in ir.get('dependency_sources', []):
                if sha256(allowed_path(dependency['source'])) != dependency.get('source_sha256'):
                    return 'Upper IR dependency source changed.'
            projection = ir.get('automatic_scope_projection')
            if projection:
                for proof in projection.get('omitted_native_stages', []):
                    if not proof.get('same_compiler_hash_in_both_variants'):
                        return 'Unproven omitted native stage.'
                    if sha256(allowed_path(proof['metadata'])) != proof.get('metadata_sha256') or sha256(allowed_path(proof['amdgcn'])) != proof.get('native_sha256'):
                        return 'Omitted native compiler proof changed.'
                    if load_json(proof['metadata']).get('hash') != proof.get('compiled_hash'):
                        return 'Omitted native compiler hash does not match proof.'
                for proof in projection.get('compiler_state_sources', []) + projection.get('native_registry_sources', []):
                    if sha256(allowed_path(proof['source'])) != proof.get('sha256'):
                        return 'Compiler state/projection provenance changed.'
                effects = [op for op in ir['operations'] if op.get('op') == 'host.opaque_gpu_effect']
                for effect in effects:
                    if sha256(allowed_path(effect['source'])) != effect.get('source_sha256'):
                        return 'Source-opaque effect provenance changed.'
                if not projection.get('serial_default_stream_required'):
                    return 'Opaque projection requires source-serial default-stream proof.'
            elif any((op.get('op') == 'host.opaque_gpu_effect' for op in ir['operations'])):
                return 'Opaque GPU effects require explicit common-stage projection and matching context proof.'
            producer = allowed_path(ir['producer'])
            if sha256(producer) != ir.get('frontend_sha256', ir.get('producer_sha256')):
                return 'Upper IR producer hash no longer matches.'
            if dialect in ('symbolic_python_caller.v1', 'source_launch_geometry.v1'):
                for binding in ir.get('automatic_module_bindings', []):
                    if sha256(allowed_path(binding['source'])) != binding.get('source_sha256'):
                        return 'Automatically resolved GPU module source changed.'
                launches = [ir['operations'][x] for x in ir['launches']]
            else:
                ops = {x['result']: x for x in ir['operations']}
                launches = [ops[x] for x in ir['launches']]
            if len(launches) != count:
                return 'Upper IR launch coverage does not match the provided native stage bundle.'
            if any((x.get('control_conditions') for x in launches)):
                return 'Unresolved host control requires explicit compiler specialization; not all launch alternatives execute.'
            for launch in launches:
                if any((isinstance(proof, dict) and proof.get('derivation') == 'source scalar expression' for proof in launch.get('argument_derivations', {}).values())):
                    if launch.get('scalar_argument_source_sha256') != ir.get('source_sha256'):
                        return 'Source scalar argument proof is not tied to the verified host source.'
            names = []
            for k in records:
                name = kernel_metadata(k).get('name')
                if not name:
                    text = Path(k['ttgir']).read_text()
                    m = re.search('tt\\.func\\s+(?:public\\s+)?@([\\w.$]+)', text)
                    name = m.group(1) if m else ''
                names.append(name)
            alias = ir.get('native_callable_aliases')
            mapping = {}
            if alias:
                if sha256(alias['source']) != alias.get('source_sha256') or sha256(alias['resolver']) != alias.get('resolver_sha256'):
                    return 'Automatic callable alias provenance changed.'
                mapping = alias['aliases']

            def linked(name, symbol):
                if name == symbol or name.startswith(symbol + '_'):
                    return True
                return any(((name == fn or name.startswith(fn + '_')) and symbol in originals for fn, originals in mapping.items()))
            if any((not linked(name, x['kernel_symbol']) for name, x in zip(names, launches))):
                return 'Native/upper kernel identity needs automatic symbol/provenance linkage.'
        except (KeyError, ValueError, OSError, TypeError) as e:
            return 'Invalid upper IR: ' + str(e)
        return None
