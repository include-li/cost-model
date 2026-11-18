"""Freeze all 55 graph/IR pools without opening any performance result.

Only pool membership, source graph, ABI, compiler artifacts and transfer hashes
are read. Repair artifacts are selected by their explicit repair plan list,
never by their latency. Labels remain exclusively in the original archive.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prepare(source, output, remote):
    output.mkdir(parents=True, exist_ok=False)
    archive = output / 'pools.tar.gz'
    manifest = {}
    origins = {}
    inventory = []
    directories = sorted(path for path in (source / 'operators').iterdir() if path.is_dir())
    if len(directories) != 55:
        raise ValueError('Expected exactly 55 operators')
    with tarfile.open(archive, 'w:gz', compresslevel=3) as bundle:
        def add(name, payload, origin=None):
            digest = sha(payload)
            if name not in manifest:
                entry = tarfile.TarInfo(name)
                entry.size = len(payload)
                entry.mode = 0o600
                bundle.addfile(entry, io.BytesIO(payload))
                manifest[name] = digest
            elif manifest[name] != digest:
                raise ValueError('Conflicting prepared file')
            if origin:
                origins.setdefault(name, []).append(origin)
            return remote + '/' + name, digest

        producer, producer_hash = add('prepare55.py', Path(__file__).read_bytes())
        for directory in directories:
            operator = directory.name
            transfer = json.loads((directory / 'transfer-manifest.json').read_text())['files']
            repair = source / 'repairs/repair-600s/operators' / operator
            repaired = set()
            repair_transfer = {}
            if (repair / 'repair-spec.json').is_file():
                spec = json.loads((repair / 'repair-spec.json').read_text())
                repaired = set(spec['plan_ids'])
                repair_transfer = json.loads((repair / 'transfer-manifest.json').read_text())['files']
                if spec['source_manifest_sha256'] != sha((directory / 'transfer-manifest.json').read_bytes()):
                    raise ValueError('Repair source manifest mismatch: ' + operator)

            def verified(path, root, records):
                payload = path.read_bytes()
                relative = path.relative_to(root).as_posix()
                if relative not in records or sha(payload) != records[relative]['sha256']:
                    raise ValueError('Frozen artifact identity mismatch: ' + str(path))
                return payload

            pool = json.loads(verified(directory / 'pool.json', directory, transfer))
            if not pool['pool_complete']:
                raise ValueError('Incomplete frozen pool: ' + operator)
            plans = pool['candidate_plans']
            if {plan['id'] for plan in plans} != set(pool['complete_plan_stages']):
                raise ValueError('Frozen candidate membership mismatch')
            graph_bytes = verified(directory / 'operator-graph.json', directory, transfer)
            graph = json.loads(graph_bytes)
            graph_path, graph_hash = add('graphs/' + operator + '.json', graph_bytes)
            tensors = {row['name']: row for row in graph['tensors']}
            controls = {row['name']: row for row in graph['controls']}
            calls = {row['id']: row for row in graph['calls']}
            ordered = [name for name in graph['schedule'] if name in calls]
            base = dict(dialect='compiler_operator_graph.v1', operator_graph_id=graph_hash,
                source={'path': graph_path, 'sha256': graph_hash},
                producer={'path': producer, 'sha256': producer_hash},
                target=graph['target'], origin='explicit_aot_graph', decision_mode='compile_time',
                candidate_gpu_execution=False, has_tensor_payloads=False, operator_timings_used=False,
                prefix={}, schedule=graph['schedule'], buffers=graph['tensors'], controls=graph['controls'],
                fixed_effects=graph.get('fixed_effects', []))
            candidates = []
            contracts = {'ttgir': {graph_path: graph_hash, producer: producer_hash},
                         'isa': {graph_path: graph_hash, producer: producer_hash}}
            missing_isa = 0
            for plan in plans:
                pid = plan['id']
                assignments = dict(plan['assignments'])
                if set(assignments) != set(calls):
                    raise ValueError('Incomplete graph assignment')
                kernels = {'ttgir': [], 'isa': []}
                operations = []
                native_complete = True
                for callsite in ordered:
                    variant = assignments[callsite]
                    options = []
                    if pid in repaired:
                        options.append((repair / 'layouts' / pid / callsite, repair, repair_transfer))
                    options += [(directory / 'layouts' / pid / callsite, directory, transfer),
                                (directory / 'verified-ttgir' / variant, directory, transfer)]
                    folder, owner, receipts = next((folder, owner, records) for folder, owner, records in options
                                                   if all((folder / name).is_file() for name in
                                                          ('final.ttgir', 'compiler-metadata.json', 'kernel-abi.json')))
                    metadata = json.loads(verified(folder / 'compiler-metadata.json', owner, receipts))
                    abi = json.loads(verified(folder / 'kernel-abi.json', owner, receipts))
                    call = calls[callsite]
                    if metadata.get('layout_search_source_sha256') != call['specialization']:
                        raise ValueError('Source specialization mismatch')
                    arguments = []
                    for binding, formal in zip(sorted(call['arguments'], key=lambda row: row['index']), abi):
                        index = binding['index']
                        if index != formal['index']:
                            raise ValueError('Reordered ABI')
                        if binding.get('tensor') is not None:
                            tensor = tensors[binding['tensor']]
                            if not formal['type'].startswith('!tt.ptr<'):
                                raise ValueError('Pointer ABI mismatch')
                            arguments.append(dict(index=index, kind='tensor', buffer=tensor['name'],
                                **{key: tensor[key] for key in ('shape', 'strides', 'dtype', 'storage', 'offset')}))
                        elif binding.get('scalar') is not None:
                            control = controls[binding['scalar']]
                            arguments.append(dict(index=index, kind='scalar', value=control['value'],
                                source={'name': control['name'], 'kind': control['origin'], 'node': control['source_node']}))
                        else:
                            arguments.append(dict(index=index, kind='null'))
                    if len(arguments) != len(abi) or len(arguments) != len(call['arguments']):
                        raise ValueError('Incomplete ABI binding')
                    operations.append(dict(op='kernel_call', callsite=callsite, kernel_symbol=metadata['name'],
                        grid=call['grid'], grid_provenance=call['grid_provenance'], compiler_argument_bindings=arguments))
                    record = {}
                    for field, name in (('ttgir', 'final.ttgir'), ('llir', 'kernel.llir'),
                                        ('amdgcn', 'kernel.amdgcn'), ('metadata', 'compiler-metadata.json')):
                        file = folder / name
                        if not file.is_file():
                            native_complete = False
                            continue
                        payload = verified(file, owner, receipts)
                        suffix = file.suffix
                        target, digest = add('artifacts/' + sha(payload) + suffix, payload,
                                             file.relative_to(source).as_posix())
                        record[field] = target
                        contracts['isa'][target] = digest
                        if field == 'ttgir':
                            contracts['ttgir'][target] = digest
                    kernels['ttgir'].append({'ttgir': record['ttgir']})
                    kernels['isa'].append(record)
                caller = encoded(dict(base, operations=operations, launches=list(range(len(operations)))))
                path, digest = add('callers/' + sha(caller) + '.json', caller)
                layers = {'ttgir': dict(kernels=kernels['ttgir'], upper_ir=path)}
                contracts['ttgir'][path] = digest
                if native_complete:
                    layers['isa'] = dict(kernels=kernels['isa'], upper_ir=path)
                    contracts['isa'][path] = digest
                else:
                    missing_isa += 1
                    layers['isa'] = {'error': 'Frozen complete plan has no emitted ISA for every call'}
                candidates.append(dict(id=pid, layout_identity=pid, layers=layers))
            request = dict(schema='mix-request.v1', id=operator,
                instance={'sizes': {}, 'provenance': {'compiler_graph_id': graph_hash}},
                candidates=candidates, read_contract=contracts)
            path, digest = add('requests/' + operator + '.json', encoded(request))
            inventory.append(dict(operator=operator, request=path, request_sha256=digest,
                                  candidates=len(candidates), missing_isa=missing_isa, baseline_id=pool['baseline_id']))
            print(json.dumps(inventory[-1]), flush=True)
        add('index.json', encoded(inventory))
        add('manifest.json', encoded(manifest))
    (output / 'source-origins.json').write_bytes(encoded(origins))
    (output / 'index.json').write_bytes(encoded(inventory))
    (output / 'manifest.json').write_bytes(encoded(manifest))
    print(json.dumps({'archive_bytes': archive.stat().st_size, 'files': len(manifest),
                      'operators': len(inventory), 'candidates': sum(row['candidates'] for row in inventory)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--remote', required=True)
    args = parser.parse_args()
    prepare(args.source, args.output, args.remote)
