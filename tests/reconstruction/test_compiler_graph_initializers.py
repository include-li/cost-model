import json
import tempfile
import unittest
from pathlib import Path

from cost_model_mix._resources import prediction_config
from cost_model_mix.api import Predictor
from cost_model_mix.storage import digest

from test_artifact_semantics import request_for, score
from test_static_memory import fact


READ = '''tt.func public @read(%ptr: !tt.ptr<i32>) {
  %n = tt.load %ptr : !tt.ptr<i32>
  %zero = arith.constant 0 : i32
  %one = arith.constant 1 : i32
  scf.for %i = %zero to %n step %one : i32 {
    scf.yield
  }
  tt.return
}
'''
WRITE = '''tt.func public @write(%other: !tt.ptr<i32>) {
  %value = arith.constant 7 : i32
  tt.store %other, %value : !tt.ptr<i32>
  tt.return
}
'''


def graph_request(root, schedule, alias, writer_grid=1):
    paths = []
    def save(name, content):
        path = root / name
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        paths.append(path)
        return str(path)

    producer = save('producer.py', '# test graph exporter\n')
    proof = {'path': producer, 'sha256': digest(producer)}
    buffers = [dict(name=name, storage=storage, shape=[1], strides=[1], dtype='i32', offset=0)
               for name, storage in [('n', 's0'), ('other', 's0' if alias else 's1')]]
    fixed = []
    calls, operations, records = [], [], []
    for site in schedule:
        if site == 'fixed':
            fixed.append(dict(id=site, reads=[], writes=['other'], layout_invariant=True,
                              source_provenance='test graph fixed write'))
            continue
        reader = site == 'read'
        buffer = buffers[0 if reader else 1]
        grid = [1 if reader else writer_grid, 1, 1]
        records.append({'ttgir': save(site+'.ttgir', READ if reader else WRITE)})
        calls.append(dict(id=site, grid=grid, grid_provenance='source', stream='serial0',
                          arguments=[{'index': 0, 'tensor': buffer['name']}]))
        arg = dict(buffer=buffer['name'], index=0, kind='tensor',
                   **{k: v for k, v in buffer.items() if k != 'name'})
        operations.append(dict(callsite=site, grid=grid, grid_provenance='source', kernel_symbol=site,
                               compiler_argument_bindings=[arg]))
    graph = save('graph.json', dict(schedule=schedule, tensors=buffers, calls=calls, controls=[], fixed_effects=fixed))
    caller = save('caller.json', dict(dialect='compiler_operator_graph.v1', target={'arch':'gfx936','wave_size':64},
                  decision_mode='compile_time', origin='explicit_aot_graph', prefix={}, candidate_gpu_execution=False,
                  operator_timings_used=False, has_tensor_payloads=False, operator_graph_id='graph',
                  source={'path': graph, 'sha256': digest(graph)}, producer=proof, buffers=buffers, controls=[],
                  fixed_effects=fixed, schedule=schedule, operations=operations, launches=list(range(len(calls)))))
    facts = save('facts.json', dict(schema='source-initializer-facts.v1', tensor_payload_read=False,
                 gpu_execution=False, operator_timings_used=False, compiler_graph_id='graph',
                 producer=proof, buffers={'n': fact(2, shape=(1,))}))
    req = request_for(records[0], *paths)
    req['input_facts'] = facts
    req['instance']['provenance'] = {'compiler_graph_id': 'graph'}
    req['candidates'][0]['layers']['ttgir'] = {'kernels': records, 'upper_ir': caller}
    return req


class CompilerInitializers(unittest.TestCase):
    def test_only_executed_writes_to_the_same_storage_invalidate_loop_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            predictor = Predictor(prediction_config())
            for writer in ('fixed', 'write'):
                cases = [([writer, 'read'], True, 1, False), (['read', writer], True, 1, True),
                         ([writer, 'read'], False, 1, True)]
                if writer == 'write':
                    cases.append(([writer, 'read'], True, 0, True))
                for schedule, alias, grid, known in cases:
                    with self.subTest(schedule=schedule, alias=alias, grid=grid):
                        row = score(predictor, graph_request(Path(directory), schedule, alias, grid))
                        if known:
                            self.assertEqual(row['status'], 'scored', row.get('reason'))
                            stage = next(s for s in row['stages'] if s.get('loops'))
                            self.assertEqual([loop['count'] for loop in stage['loops']], [2])
                        else:
                            self.assertEqual(row['reason_code'], 'runtime_data_dependent_control', row.get('reason'))
