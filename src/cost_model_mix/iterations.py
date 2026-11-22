"""Request-level iteration knowledge shared without sharing candidate costs.

TTGIR and native bound proofs run in their own declared read closures. The
coordinator grants a loop fallback only for the same source loop when both
proofs fail. TTGIR never opens an ISA artifact or receives its instructions,
resource counts or prices. Known TTGIR trip counts may guide native expansion.
"""
from dataclasses import dataclass,field
from pathlib import Path
import re

from .inputs import read_guard
from .storage import digest,identity


def location_key(location):
    return (str(location[0]),int(location[1])) if location and len(location)>1 else None


@dataclass
class IterationResolution:
    permissions: dict = field(default_factory=dict)
    known_counts: dict = field(default_factory=dict)
    native_unknown: set = field(default_factory=set)
    typed_unknown: set = field(default_factory=set)
    permitted_sources: set = field(default_factory=set)
    reads: dict = field(default_factory=dict)
    record_contracts: dict = field(default_factory=dict)
    identity: str = ''

    def evidence(self):
        return dict(contract='same-source dual-layer iteration knowledge.v1',
            identity=self.identity,known_source_counts=[dict(source=list(k),trip_count=v) for k,v in self.known_counts.items()],
            ttgir_unknown=[list(k) for k in sorted(self.typed_unknown)],
            native_unknown=[list(k) for k in sorted(self.native_unknown)],
            empirical_fallback_sources=[list(k) for k in sorted(self.permitted_sources)],
            coordinator_reads=self.reads,counts_or_costs_fitted_to_gpu_labels=False)


class IterationResolver:
    def __init__(self,typed,native):
        self.typed=typed;self.native=native;self.cache={};self.request=None;self.contracts={}

    def guard(self,request,layer):
        if request is not self.request:
            self.request=request
            self.contracts={name:{str(Path(p).resolve()):h for p,h in paths.items()}
                            for name,paths in request.get('read_contract',{}).items()}
        return self.contracts.get(layer,{})

    @staticmethod
    def verify(opened,contract):
        for path in opened:
            if path in contract and digest(path)!=contract[path]:
                from .inputs import InputError
                raise InputError('Iteration proof artifact changed: '+path)

    def resolve(self,request,candidate):
        from ._resources import code_files
        from .plan_inputs import _caller
        from .models.ttgir.ttgir_ir import Evaluator,known
        from .models.ttgir.runtime_estimates import runtime_dependent
        from .models.native.extract import debug_locations,extract_kernel
        from .models.native.cfg import build_cfg
        from .native_recurrence import _native_count,_source_count
        from .native_expansion import physical_multiblock_count
        from .models.grid_domain import domain_points,coordinates
        contracts={**self.guard(request,'ttgir'),**self.guard(request,'isa')}
        primary={}
        def bind(value):
            if isinstance(value,dict):
                for child in value.values():bind(child)
            elif isinstance(value,(list,tuple)):
                for child in value:bind(child)
            elif isinstance(value,str) and value in contracts:primary[value]=contracts[value]
        bind(candidate.get('layers',{}))
        key=identity([candidate.get('layers'),request.get('instance'),primary])
        if key in self.cache:return self.cache[key]
        self.typed.iteration_resolution=None
        result=IterationResolution();unknown=[];conflicts=set();records=[]
        spec=candidate.get('layers',{}).get('ttgir')
        if not spec or spec.get('error'):
            result.identity=identity(['missing_ttgir_iteration_proof',key]);self.cache[key]=result;return result
        code = {str(path.resolve()) for path in code_files(include_bytecode=True)}
        contract=self.guard(request,'ttgir')
        with read_guard(set(contract) | code, canonical=True) as opened:
            stages,_,_=_caller(self.typed,spec,request.get('instance',{}))
            for record,instance,grid in stages:
                program=self.typed.program(record)
                locations=debug_locations(Path(record['ttgir']).read_text())
                sources={}
                records.append((record['ttgir'],program,sources))
                def walk(region,evaluator):
                    for operation in region.operations:
                        code=operation.opcode
                        if code in ('scf.for','scf.while'):
                            count,proof=evaluator.loop_count(operation)
                            refs=re.findall(r'loc\((#loc[\w]*)\)',operation.text)
                            reference=operation.location_ref or (refs[-1] if refs else None)
                            source=location_key(locations.get(reference)) if reference else None
                            if source is not None:
                                sources[operation.uid]=source
                                if count is None:
                                    result.typed_unknown.add(source)
                                    bound_values=list(operation.bounds)
                                    if code=='scf.while':
                                        bound_values += [v for region in operation.regions for term in region.operations
                                                         if term.opcode=='scf.condition' for v in term.operands[:1]]
                                    eligible=any(runtime_dependent(value) for value in bound_values)
                                    unknown.append((program,operation,source,eligible))
                                else:
                                    previous=result.known_counts.get(source,count)
                                    if previous==count and source not in conflicts:result.known_counts[source]=count
                                    else:result.known_counts.pop(source,None);conflicts.add(source)
                            if count==0:continue
                            child=evaluator.fork()
                            if operation.induction is not None and operation.bounds:
                                lower=known(evaluator.evaluate(operation.bounds[0]))
                                if lower is not None:child=child.fork({operation.induction.uid:lower})
                            for body in operation.regions:walk(body,child)
                        elif code=='scf.if':
                            condition=known(evaluator.evaluate(operation.operands[0])) if operation.operands else None
                            children=operation.regions if condition is None else operation.regions[0:1] if condition else operation.regions[1:2]
                            for child in children:walk(child,evaluator)
                for point,_ in domain_points(tuple(grid or (1,)),program,instance):
                    dims=tuple(grid or (1,))+(1,)*(3-len(grid or (1,)))
                    xyz=coordinates(point,dims)
                    walk(program.root,Evaluator(program,instance.get('sizes',{}),xyz,dims))
            self.verify(opened,contract)
        result.reads['ttgir']=sorted(opened & contract.keys())
        native=candidate.get('layers',{}).get('isa')
        if unknown and native and not native.get('error'):
            contract=self.guard(request,'isa')
            native_resolved=set()
            with read_guard(set(contract) | code, canonical=True) as opened:
                native_stages,_,_=_caller(self.native,native,request.get('instance',{}))
                for record,instance,grid in native_stages:
                    kernel=extract_kernel(record,instance);cfg=build_cfg(kernel.instructions)
                    for loop in cfg.loop_carried:
                        body=cfg.blocks[loop['latch']].instructions
                        source=location_key(body[-1].source_location) if body else None
                        if source is None or source not in result.typed_unknown:continue
                        if loop['header']==loop['latch'] and len(loop['blocks'])==1:
                            count=_native_count(cfg,loop)
                            if count is None:count=_source_count(kernel,cfg,loop)
                        else:count=physical_multiblock_count(cfg,loop)
                        if count is None:result.native_unknown.add(source)
                        else:native_resolved.add(source)
                self.verify(opened,contract)
            # Several physical loops may share one source line. Any bound
            # proof makes that source ambiguous for the both-unknown exception.
            result.native_unknown.difference_update(native_resolved)
            result.reads['isa']=sorted(opened & contract.keys())
        allowed=result.native_unknown & result.typed_unknown
        for program,operation,source,eligible in unknown:
            if eligible and source in allowed and source not in result.known_counts and source not in conflicts:
                result.permissions.setdefault(id(program),{})[operation.uid]=dict(
                    source=list(source),ttgir_iteration_count_known=False,
                    isa_iteration_count_known=False,both_layers_unknown=True)
                result.permitted_sources.add(source)
        result.identity=identity([sorted(result.known_counts.items()),sorted(allowed),key])
        for path,program,sources in records:
            result.record_contracts[path]=identity([
                sorted(result.permissions.get(id(program),{})),
                sorted((uid,result.known_counts.get(source)) for uid,source in sources.items())])
        self.cache[key]=result
        return result


def bind_native_counts(kernel,resolution):
    """Apply independently bound source iterations before pricing native work."""
    if resolution is None or not resolution.known_counts:return kernel
    from dataclasses import replace
    from .models.native.extract import parse_assembly,native_entry_body
    changed=False;loops=[]
    for loop in kernel.loops:
        source=location_key(loop.get('source_location'))
        count=resolution.known_counts.get(source)
        if loop.get('trip_count') is None and count is not None:
            loop=dict(loop,trip_count=count,iteration_proof='exact TTGIR scalar/caller bound, same compiler source location')
            changed=True
        loops.append(loop)
    if not changed:return kernel
    body,_=native_entry_body(Path(kernel.paths['amdgcn']).read_text())
    instructions,blocks,_=parse_assembly(body,loops)
    return replace(kernel,loops=loops,instructions=instructions,blocks=blocks)
