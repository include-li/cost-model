"""Single-candidate compiler caller/ABI adapter; contains no ranking or prices."""
from __future__ import annotations
import copy
import math
from pathlib import Path
import re
from .models.static_memory import written_bases
from .models.ttgir.safety import UnsupportedTarget
from .storage import read_bound_json as read_json, digest, identity
DIALECT = 'compiler_operator_graph.v1'


def comparison_proof(proof):
    """Project verified compiler attestations without their storage locations."""
    return {key: {name: value for name, value in entry.items() if name != 'path'}
            if key in ('source', 'producer') else entry for key, entry in proof.items()}


def validate_spec(spec, instance, symbol_for):
    try:
        return _validate_spec(spec, instance, symbol_for)
    except UnsupportedTarget as error:
        return str(error)


def _validate_spec(spec, instance, symbol_for):
    """Validate one actual compiler graph, without manufacturing an opponent."""
    try:
        caller=read_json(spec['upper_ir']);records=spec['kernels']
        if caller.get('dialect') != DIALECT:return 'Mixed compiler caller dialects'
        if caller.get('target') != {'arch':'gfx936','wave_size':64}:
            raise UnsupportedTarget('Uncalibrated compiler caller target')
        if caller.get('origin') not in ('compiler_region','explicit_aot_graph'):return 'Unknown compiler input origin'
        if caller.get('candidate_gpu_execution') is not False or caller.get('operator_timings_used') is not False:return 'Dynamic candidate/performance evidence is forbidden'
        if caller.get('has_tensor_payloads') is not False:return 'Tensor payloads are not caller metadata'
        if instance.get('provenance',{}).get('compiler_graph_id') != caller['operator_graph_id']:return 'Compiler graph identity differs'
        mode=caller.get('decision_mode');prefix=caller.get('prefix',{})
        if mode not in ('compile_time','prefix_conditioned'):return 'Unknown compiler decision mode'
        if mode=='compile_time' and prefix.get('executed_once'):return 'Compile-time caller executed a prefix'
        if mode=='prefix_conditioned' and (prefix.get('executed_once') is not True or prefix.get('layout_invariant') is not True):return 'Unattested common prefix'
        for field in ('source','producer'):
            proof=caller[field]
            if digest(proof['path'])!=proof['sha256']:return 'Compiler caller closure changed: '+field
        graph=read_json(caller['source']['path'])
        operations=caller['operations'];ids=[op['callsite'] for op in operations]
        if caller['launches']!=list(range(len(operations))) or len(operations)!=len(records):return 'Every kernel occurrence must be present'
        fixed=caller.get('fixed_effects',[]);fixed_ids=[x['id'] for x in fixed];schedule=caller['schedule']
        if len(set(ids+fixed_ids))!=len(ids+fixed_ids) or len(set(schedule))!=len(schedule) or set(schedule)!=set(ids+fixed_ids):return 'Incomplete compiler execution schedule'
        if [x for x in schedule if x in set(ids)]!=ids:return 'Reordered compiler calls'
        if graph.get('schedule')!=schedule or graph.get('fixed_effects')!=fixed or graph.get('tensors')!=caller['buffers'] or graph.get('controls',[])!=caller['controls']:return 'Caller differs from source graph'
        graph_calls=graph.get('calls',[])
        if len(graph_calls)!=len(operations):return 'Source graph launch coverage differs'
        buffers={b['name']:b for b in caller['buffers']};controls={c['name']:c for c in caller['controls']}
        if len(buffers)!=len(caller['buffers']) or len(controls)!=len(caller['controls']):return 'Duplicate graph binding'
        from .models.static_memory import Initializer,integer_dtype
        for name,fact in instance.get('source_constant_buffers',{}).items():
            if name not in buffers:return 'Unbound source initializer buffer'
            Initializer.parse(fact)
            buffer=buffers[name]
            if list(fact['shape'])!=buffer['shape'] or integer_dtype(fact['dtype'])!=integer_dtype(buffer['dtype']):return 'Source initializer dtype/shape differs from ABI'
            if list(fact.get('strides',[]))!=buffer['strides'] or fact.get('offset')!=buffer['offset']:return 'Source initializer view differs from ABI'
            stride=1
            for extent,actual in reversed(list(zip(buffer['shape'],buffer['strides']))):
                if extent>1 and actual!=stride:return 'Only contiguous source initializer views are supported'
                stride*=max(1,extent)
        for b in buffers.values():
            if len(b['shape'])!=len(b['strides']) or any(type(x) is not int or x<0 for x in b['shape']) or any(type(x) is not int for x in b['strides']):return 'Invalid buffer metadata'
        for effect in fixed:
            if effect.get('layout_invariant') is not True or not effect.get('source_provenance'):return 'Fixed effect lacks source/invariance proof'
            if not set(effect['reads']+effect['writes'])<=set(buffers):return 'Unbound fixed-effect storage'
        for record,op,call in zip(records,operations,graph_calls):
            if op['callsite']!=call['id'] or op['grid']!=call['grid'] or op['grid_provenance']!=call['grid_provenance'] or call.get('stream')!='serial0':return 'Compiler invocation/source differs'
            if op['kernel_symbol']!=symbol_for(record):return 'Compiler caller/kernel symbol mismatch'
            if len(op['grid'])!=3 or any(type(x) is not int or x<0 for x in op['grid']):return 'Invalid launch extent'
            args=op['compiler_argument_bindings'];bindings=sorted(call['arguments'],key=lambda x:x['index'])
            if [a['index'] for a in args]!=list(range(len(args))) or len(args)!=len(bindings):return 'Incomplete ABI binding'
            for arg,binding in zip(args,bindings):
                if arg['index']!=binding['index']:return 'Reordered ABI port'
                if arg['kind']=='tensor':
                    if arg['buffer']!=binding['tensor'] or arg['buffer'] not in buffers:return 'Unknown argument buffer'
                    b=buffers[arg['buffer']]
                    if any(arg[k]!=b[k] for k in ('shape','strides','dtype','storage','offset')):return 'Tensor binding differs from source graph'
                elif arg['kind']=='scalar':
                    c=controls[binding['scalar']]
                    if arg['value']!=c['value'] or arg['source']!={'name':c['name'],'kind':c['origin'],'node':c['source_node']}:return 'Control scalar differs from source graph'
                    if type(arg['value']) not in (int,float,bool) or not math.isfinite(arg['value']):return 'Invalid control scalar'
                elif arg['kind']!='null' or binding.get('null_pointer') is not True:return 'Unknown ABI kind'
        return None
    except UnsupportedTarget:
        raise
    except (KeyError,TypeError,ValueError,OSError) as error:return 'Invalid compiler operator graph: '+str(error)


def _written_storage(program, record, launch):
    if program is None:
        if not record.get('ttgir'):
            return {'*'}
        from .models.ttgir.ttgir_ir import Reader
        program = Reader(Path(record['ttgir']).read_text()).read()
    bindings = {arg.name.lstrip('%'): binding.get('storage', '*')
                for arg, binding in zip(program.arguments, launch['compiler_argument_bindings'])}
    return {bindings.get(base, '*') for base in written_bases(program)}


def stages(model,spec,instance):
    upper=read_json(spec['upper_ir'])
    symbol_for=(lambda r:model.program(r).symbol) if hasattr(model,'program') else (lambda r:read_json(r['metadata'])['name'])
    reason=_validate_spec(spec,instance,symbol_for)
    if reason:raise ValueError(reason)
    fixed = upper.get('fixed_effects', [])
    effects = {effect['id']: effect for effect in fixed}
    storage = {buffer['name']: buffer['storage'] for buffer in upper['buffers']}
    calls = iter(zip(spec['kernels'], upper['operations']))
    remaining = instance.get('source_constant_buffers', {})
    result = []
    for site in upper['schedule']:
        if site in effects:
            written = {storage[name] for name in effects[site]['writes']}
            remaining = {name: fact for name, fact in remaining.items() if storage[name] not in written}
            continue

        record, launch = next(calls)  # validate_spec proved the kernel subsequence.
        program = model.program(record) if hasattr(model, 'program') else None
        if remaining and all(launch['grid']):
            # A fact must hold throughout this kernel as well as on entry.
            # The existing analysis has no intra-kernel store/load ordering proof.
            written = _written_storage(program, record, launch)
            remaining = {name: fact for name, fact in remaining.items()
                         if '*' not in written and storage[name] not in written}

        current = dict(instance, source_constant_buffers=remaining) if instance.get('source_constant_buffers') else instance
        bound = bind_ttgir(current, launch, program) if program is not None else bind_isa(current, launch, record)
        result.append((record, bound, launch['grid']))
    terms=[]
    if fixed:
        proof={k:upper[k] for k in ('operator_graph_id','source','producer','schedule','buffers','controls','fixed_effects','prefix')}
        terms=[{'kind':'source_proven_common_work','identity':identity(proof),'proof':proof,
            'interpretation':'source-bound layout-invariant fixed work; unpriced additive term, not zero'}]
    return result,terms,['verified compiler caller; source launch order and serial default stream; no inter-stage cache-state simulation']


def _derived(instance, bindings, names):
    if len(bindings) != len(names): raise ValueError('Compiler ABI/public binding count differs')
    derived = copy.deepcopy(instance)
    for argument, name in zip(bindings, names):
        name = name.lstrip('%')
        if argument['kind'] == 'tensor':
            derived.setdefault('tensor_shapes', {})[name] = {
                'shape': argument['shape'], 'dtype': argument['dtype'],
                'source': 'verified compiler/AOT buffer graph'}
            derived.setdefault('provenance', {}).setdefault('compiler_buffer_bindings', {})[name] = {
                'buffer': argument['buffer'], 'storage': argument['storage'],
                'strides': argument['strides'], 'offset': argument['offset']}
            fact=instance.get('source_constant_buffers',{}).get(argument['buffer'])
            if fact is not None:derived.setdefault('constant_arguments',{})[name]=fact
        elif argument['kind'] == 'scalar':
            derived.setdefault('sizes', {})[name] = argument['value']
            derived.setdefault('provenance', {}).setdefault('compiler_scalar_bindings', {})[name] = argument['source']
        elif argument['kind'] == 'null':
            derived.setdefault('sizes', {})[name] = 0
    return derived


def bind_ttgir(instance, launch, program):
    return _derived(instance, launch['compiler_argument_bindings'], [arg.name for arg in program.arguments])


def llvm_public_names(text, symbol, public_count):
    match = re.search(r'\bdefine\s+amdgpu_kernel\s+void\s+@' + re.escape(symbol) + r'\(', text)
    if not match: raise ValueError('Missing actual native kernel ABI')
    start = match.end(); depth = 1; end = start
    while end < len(text) and depth:
        if text[end] == '(': depth += 1
        elif text[end] == ')': depth -= 1
        end += 1
    if depth: raise ValueError('Unterminated LLVM kernel signature')
    args = []; current = []; nested = 0
    for character in text[start:end - 1]:
        if character in '([{<': nested += 1
        elif character in ')]}>': nested -= 1
        if character == ',' and nested == 0:
            args.append(''.join(current)); current = []
        else: current.append(character)
    if current: args.append(''.join(current))
    # The HCU FuncOpToLLVM/launcher ABI appends global_scratch and
    # profile_scratch. This is a compiler ABI contract, not a kernel-name guess.
    if len(args) != public_count + 2 or any('ptr' not in arg for arg in args[public_count:]):
        raise ValueError('Unsupported implicit HCU native argument expansion')
    names = []
    for argument in args[:public_count]:
        found = re.findall(r'%[-\w.$]+', argument)
        if not found: raise ValueError('Unnamed native public argument')
        names.append(found[-1].lstrip('%'))
    return names


def bind_isa(instance, launch, record):
    metadata = read_json(record['metadata']) if record.get('metadata') else record.get('compiler_metadata', {})
    symbol = metadata.get('name')
    if not symbol or not record.get('llir'): raise ValueError('Native ABI binding needs actual LLVM and compiler metadata')
    names = llvm_public_names(Path(record['llir']).read_text(), symbol,
                              len(launch['compiler_argument_bindings']))
    derived = _derived(instance, launch['compiler_argument_bindings'], names)
    if record.get('ttgir'):
        from .models.native.extract import parse_arguments
        formals = parse_arguments(Path(record['ttgir']).read_text())
        if len(formals) != len(names):
            raise ValueError('Public TTGIR/native ABI correspondence changed')
        derived = _derived(derived, launch['compiler_argument_bindings'], [formal['name'] for formal in formals])
    return derived
