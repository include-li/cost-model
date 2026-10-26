#!/usr/bin/env python3
"""Audit native-only code against the saved checkpoint without executing old code.

This is an AST/kernel audit, NOT a fresh full-pool quality run. Namespace and
class relocation are normalized. Caller checks and TTGIR extraction are listed
separately as structural adapters, not asserted byte-identical.
"""
import argparse
import ast
import copy
from pathlib import Path
import tarfile

from cost_model_mix.storage import digest, read_json, write_json

ROOT = Path(__file__).resolve().parents[1]
SAVED = 'native-ranking-v1-20261026-89p0243'


def definitions(tree):
    out = {}
    def walk(nodes, prefix=''):
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[prefix+node.name] = node
            elif isinstance(node, ast.ClassDef):
                walk(node.body, prefix+node.name+'.')
    walk(tree.body)
    return out


def signature(node):
    # Relocation is the only normalization of executable numeric statements.
    return ast.dump(node, include_attributes=False).replace("independent-score supports mix, ttgir-only, isa-only; references remain pairwise", "native ranking supports only mix, ttgir-only, isa-only").replace('models.isa_reference', 'models.native').replace("module='ranking_scoring'", "module='scoring'")



class TTGIRSpecialization(ast.NodeTransformer):
    """Statically take only the saved layer='ttgir' branches, never run them."""
    def visit_Name(self, node):
        if node.id == 'layer':
            return ast.copy_location(ast.Constant('ttgir'), node)
        if node.id == '_score_stage':
            node.id = '_ttgir_stage'
        return node

    def visit_Compare(self, node):
        node = self.generic_visit(node)
        if len(node.ops) != 1 or not isinstance(node.left, ast.Constant):
            return node
        right = node.comparators[0]
        if isinstance(right, ast.Constant):
            if isinstance(node.ops[0], ast.Eq): return ast.Constant(node.left.value == right.value)
            if isinstance(node.ops[0], ast.NotEq): return ast.Constant(node.left.value != right.value)
        if isinstance(right, ast.Tuple) and all(isinstance(x, ast.Constant) for x in right.elts):
            if isinstance(node.ops[0], ast.NotIn):
                return ast.Constant(node.left.value not in [x.value for x in right.elts])
        return node

    def visit_If(self, node):
        node = self.generic_visit(node)
        return (node.body if node.test.value else node.orelse) if isinstance(node.test, ast.Constant) else node

    def visit_IfExp(self, node):
        node = self.generic_visit(node)
        return (node.body if node.test.value else node.orelse) if isinstance(node.test, ast.Constant) else node

    def visit_Call(self, node):
        node = self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id == '_ttgir_stage':
            node.args = node.args[:-1]
        return node


def specialized_ttgir(node, name):
    node = copy.deepcopy(node)
    node.name = name
    node.args.args = node.args.args[:-1]
    node = TTGIRSpecialization().visit(node)
    return ast.fix_missing_locations(node)

def audit():
    index = read_json(ROOT/'validation/checkpoints'/ (SAVED+'.json'))
    archive = Path(index['source_archive']['path'])
    if digest(archive) != index['source_archive']['sha256']:
        raise ValueError('Saved source archive changed')
    with tarfile.open(archive) as tar:
        old = {name.removeprefix('workspace/src/cost_model_mix/'): tar.extractfile(name).read().decode()
               for name in tar.getnames() if name.startswith('workspace/src/cost_model_mix/') and name.endswith('.py')}
    package = ROOT/'src/cost_model_mix'
    checked, failures, adapters, constants = [], [], [], []
    targets = list((package/'models').rglob('*.py'))
    targets += [package/name for name in ('native_ranking.py', 'native_expansion.py', 'native_recurrence.py',
                                         'launch_projection.py', 'selection.py', 'scoring.py')]
    for path in sorted(targets):
        rel = str(path.relative_to(package))
        previous = rel.replace('models/native/', 'models/isa_reference/')
        current_tree = ast.parse(path.read_text())
        previous_tree = ast.parse(old[previous])
        earlier = definitions(previous_tree)
        for name, node in definitions(current_tree).items():
            key = name.replace('NativeModel.', 'DifferentialModel.').replace('TTGIRBaseModel.', 'DifferentialModel.').replace('TTGIRModel.', 'TTGIRDifferentialModel.')
            if name.endswith('.check_caller'):
                adapters.append(rel+':'+name)
                continue
            if rel == 'scoring.py' and name in ('_caller', 'score_plan'):
                adapters.append(rel+':'+name)
                continue
            if rel == 'scoring.py' and name in ('_ttgir_stage', '_ttgir_plan'):
                before = specialized_ttgir(earlier['_score_stage' if name == '_ttgir_stage' else 'score_plan'], name)
            elif rel == 'scoring.py' and name == '_native_stage':
                before = definitions(ast.parse(old['ranking_scoring.py']))[name]
            else:
                before = earlier.get(key)
            if before is None or signature(before) != signature(node):
                failures.append(rel+':'+name)
            else:
                checked.append(rel+':'+name)
        # Preserve module-level prices, budgets, layout constants, dataclasses
        # and class-level version constants, not only method bodies.
        def assignments(tree):
            out = {}
            def walk(nodes, prefix=''):
                for node in nodes:
                    if isinstance(node, (ast.Assign, ast.AnnAssign)):
                        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                        for target in targets:
                            out[prefix+ast.unparse(target)] = signature(node)
                    elif isinstance(node, ast.ClassDef):
                        normalized = node.name.replace('NativeModel', 'DifferentialModel').replace('TTGIRBaseModel', 'DifferentialModel').replace('TTGIRModel', 'TTGIRDifferentialModel')
                        walk(node.body, prefix+normalized+'.')
            walk(tree.body)
            return out
        previous_values = assignments(previous_tree)
        for name, value in assignments(current_tree).items():
            if value != previous_values.get(name):
                failures.append(rel+':constant:'+name)
            else:
                constants.append(rel+':'+name)
    current_api = definitions(ast.parse((package/'api.py').read_text()))
    saved_api = definitions(ast.parse(old['api.py']))
    saved_native_api = definitions(ast.parse(old['ranking_api.py']))
    for name, before in [('_score_candidate', saved_native_api['RankingPredictor._native_score_candidate']),
                         ('_notify_score_event', saved_api['Predictor._notify_score_event'])]:
        before = copy.deepcopy(before)
        before.name = name
        if signature(current_api['Predictor.'+name]) != signature(before):
            failures.append('api.py:Predictor.'+name)
        else:
            checked.append('api.py:Predictor.'+name)
    retired = ['bounds.py', 'evidence_cache.py', 'primitive_ranges.py', 'ranking.py', 'ranking_scoring.py',
               'models/isa', 'models/isa_reference', 'models/native/conditional.py', 'models/native/output.py',
               'models/ttgir/conditional.py', 'models/ttgir/ttgir_common_loop_interval.py', 'benchmark/evaluate.py']
    for rel in retired:
        if (package/rel).exists():
            failures.append('retired runtime exists: '+rel)
    forbidden = {'compare_kernels', 'compare_witness', 'stream_delta', 'changed_stage', 'check_upper',
                 'compare_profiles', 'aggregate_comparisons', 'safe_common_prefix'}
    for path in package.rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and (node.name in forbidden or 'DifferentialModel' in node.name):
                failures.append('retired definition: '+str(path.relative_to(package))+':'+node.name)
    if failures:
        raise ValueError('Native-only kernel audit failed: '+repr(failures))
    return {'schema': 'native-only-kernel-audit.v1', 'status': 'passed', 'saved_version': SAVED,
            'saved_source_sha256': index['source_archive']['sha256'], 'numeric_functions_checked': len(checked),
            'numeric_functions': checked, 'constants_checked': len(constants), 'constants': constants,
            'structural_adapters_not_claimed_identical': adapters,
            'retired_runtime_paths_absent': retired, 'live_quality_rerun': False,
            'current_source_hashes': {str(p.relative_to(ROOT)): digest(p) for p in package.rglob('*.py')}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    if Path(args.output).exists():
        parser.error('Immutable audit output already exists')
    result = audit()
    write_json(args.output, result)
    print('status=passed numeric_functions='+str(result['numeric_functions_checked'])+
          ' constants='+str(result['constants_checked'])+'; not a live quality rerun')
