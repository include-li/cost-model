#!/usr/bin/env python3
"""Copy the reference runtime closure without changing any reference checkout."""
from pathlib import Path
import ast, hashlib, json, shutil
ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT.parent

def sha(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda: f.read(1048576), b''): h.update(b)
    return h.hexdigest()

def main():
    records = []
    for layer, seeds in [('ttgir', ['ttgir_model', 'ttgir_inputs', 'calibration']), ('isa', ['model', 'calibration', 'output'])]:
        source = BASE / ('cost-model-' + layer)
        package = source / 'src/cost_model_op'
        target = ROOT / 'src/cost_model_mix/models' / layer
        assets = ROOT / 'data/prepared/reference' / layer
        target.mkdir(parents=True, exist_ok=True)
        needed = set(seeds); queue = list(seeds)
        while queue:
            module = queue.pop()
            tree = ast.parse((package / (module + '.py')).read_text())
            for n in ast.walk(tree):
                if isinstance(n, ast.ImportFrom) and n.level == 1 and n.module:
                    dependency = n.module.split('.')[0]
                    if (package / (dependency + '.py')).is_file() and dependency not in needed:
                        needed.add(dependency); queue.append(dependency)
        for name in sorted(needed | {'__init__'}):
            original = package / (name + '.py'); dest = target / original.name
            text = original.read_text()
            asset_expr = f"(Path(__file__).resolve().parents[4]/'data/prepared/reference/{layer}')"
            text = text.replace('Path(__file__).resolve().parents[2]', asset_expr)
            text = text.replace('cost_model_op.', f'cost_model_mix.models.{layer}.')
            dest.write_text(text)
            records.append({'mix_path': str(dest.relative_to(ROOT)), 'source': str(original),
                            'source_sha256': sha(original), 'migrated_sha256': sha(dest),
                            'modification': 'namespace and copied asset-root relocation; algorithm unchanged'})
        names = ['hardware_profile.json', 'device_profile.json', 'sfu_measurements.json',
                 'division_measurements.json', 'iflag_measurements.json', 'atomic_measurements.json']
        names += ['ttgir_atomic_burst_887246_v2.json'] if layer == 'ttgir' else [
            'native_primitive_measurements.json', 'valu_native_measurements.json', 'lds_native_burst_prices.json']
        for name in names:
            original = source / 'calibration' / name; dest = assets / 'calibration' / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if name != 'lds_native_burst_prices.json':
                shutil.copyfile(original, dest)
            else:
                data = json.loads(original.read_text())
                for key in ('evidence', 'producer', 'analyzer', 'protocol', 'phase_audit', 'measurement_source',
                            'raw_control', 'raw_control_measurements', 'opcode_inventory'):
                    if key not in data: continue
                    dep = Path(data[key]); dep = dep if dep.is_absolute() else source / dep
                    copied = assets / dep.relative_to(source)
                    copied.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(dep, copied)
                    if sha(copied) != data[key + '_sha256']: raise ValueError('Reference proof drift: ' + str(dep))
                    data[key] = str(copied)
                    records.append({'mix_path': str(copied.relative_to(ROOT)), 'source': str(dep),
                                    'source_sha256': sha(dep), 'migrated_sha256': sha(copied), 'modification': 'byte-identical runtime proof asset'})
                for opcode, entry in data['ops'].items():
                    profiles = entry.get('bank_profiles', {str(entry.get('bank_conflict', 1)): entry})
                    for profile in profiles.values():
                        for key in ('source', 'native_asm', 'raw_source'):
                            if key not in profile: continue
                            dep = Path(profile[key]); dep = dep if dep.is_absolute() else source / dep
                            copied = assets / dep.relative_to(source)
                            copied.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(dep, copied)
                            if sha(copied) != profile[key + '_sha256']: raise ValueError('Primitive source drift: ' + str(dep))
                            profile[key] = str(copied)
                            records.append({'mix_path': str(copied.relative_to(ROOT)), 'source': str(dep),
                                            'source_sha256': sha(dep), 'migrated_sha256': sha(copied), 'modification': 'byte-identical native primitive sample/ISA proof'})
                dest.write_text(json.dumps(data, indent=2) + '\n')
            records.append({'mix_path': str(dest.relative_to(ROOT)), 'source': str(original),
                            'source_sha256': sha(original), 'migrated_sha256': sha(dest), 'modification': 'copied primitive asset; proof paths relocated where required'})
    (ROOT / 'src/cost_model_mix/__init__.py').write_text('"""Independent evidence-gated Layout comparator."""\n__version__ = "0.1.0"\n')
    (ROOT / 'src/cost_model_mix/models/__init__.py').write_text('"""Copied and independently adapted reference algorithms."""\n')
    # Preserve the source evaluator's typed statistical adapters, not its old scorecard.
    original = BASE / 'cost-model-isa/tools/evaluate.py'
    tree = ast.parse(original.read_text()); lines = original.read_text().splitlines()
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name != 'main']
    dest = ROOT / 'src/cost_model_mix/benchmark/truth_adapters.py'
    dest.write_text('"""Independent hard81 statistical adapters; never imported by prediction."""\n'
                    'import json, math, random, statistics\nfrom pathlib import Path\n\n' +
                    '\n\n'.join('\n'.join(lines[n.lineno-1:n.end_lineno]) for n in functions) + '\n')
    records.append({'mix_path': str(dest.relative_to(ROOT)), 'source': str(original), 'source_sha256': sha(original),
                    'migrated_sha256': sha(dest), 'modification': 'copied statistical adapters only; main and historical scorecard omitted'})
    # Data preparation is allowed to read the reference projects; prediction is not.
    original = BASE / 'cost-model-isa/tools/freeze_inputs.py'
    text = original.read_text().replace('from cost_model_op.safety import allowed_path,sha256',
                                       'from .storage import allowed_path, sha256')
    dest = ROOT / 'src/cost_model_mix/benchmark/native_freezer.py'; dest.write_text(text)
    records.append({'mix_path': str(dest.relative_to(ROOT)), 'source': str(original), 'source_sha256': sha(original),
                    'migrated_sha256': sha(dest), 'modification': 'data-preparation-only import relocation'})
    (ROOT / 'docs/source-map.json').write_text(json.dumps({'schema': 'mix-source-map.v1', 'records': records}, indent=2) + '\n')
    print(json.dumps({'copied_records': len(records), 'model_python_files': len(list((ROOT/'src/cost_model_mix/models').rglob('*.py')))}))
if __name__ == '__main__': main()
