import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from cost_model_mix.launch_projection import validate_ttgir_launch_projection
from cost_model_mix.native_recurrence import prove_native_recurrences, RecurrenceNotProven
from cost_model_mix.models.isa_reference.extract import Kernel, parse_assembly
from cost_model_mix.models.isa_reference.cfg import build_cfg


class SourceLaunchProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        files = {}
        for name in ('source', 'producer', 'ttgir', 'projection_producer'):
            p = root / name
            p.write_text(name)
            files[name] = str(p)
        self.files = files
        sha = lambda k: hashlib.sha256(Path(files[k]).read_bytes()).hexdigest()
        self.ir = {'dialect': 'source_launch_geometry.v1',
            'scope': 'single_native_launch_extent_not_full_callgraph',
            'handwritten_callgraph': False, 'operator_timing_used': False,
            'gpu_body_execution': False, 'tensor_values_available': False,
            'source': files['source'], 'source_sha256': sha('source'),
            'producer': files['producer'], 'producer_sha256': sha('producer'),
            'scalar_ssa_slice': [{'source_expression': '(rows,)'}],
            'source_callback_proof': {'source_entry': 'launch'},
            'input_bindings': {'cfg': {'rows': 5}},
            'native_artifact_sha256': {'ttgir': sha('ttgir')},
            'ttgir_projection': {'producer': files['projection_producer'],
                'producer_sha256': sha('projection_producer'),
                'backend_payloads_available_to_predictor': False, 'operator_measurements_read': False},
            'operations': [{'op': 'gpu.launch', 'kernel_symbol': 'affine', 'grid': [5], 'ordinal': 0}],
            'launches': [0]}
        self.record = {'ttgir': files['ttgir']}

    def validate(self, ir=None):
        return validate_ttgir_launch_projection(ir or self.ir, [self.record], {'sizes': {'rows': 5}}, 'affine_123')

    def test_valid_existing_dialect_without_native_payloads(self):
        self.assertIsNone(self.validate())
        self.assertEqual(self.ir['dialect'], 'source_launch_geometry.v1')

    def test_timing_and_tensor_execution_are_never_accepted(self):
        for key in ('operator_timing_used', 'tensor_values_available', 'gpu_body_execution', 'handwritten_callgraph'):
            ir = copy.deepcopy(self.ir); ir[key] = True
            self.assertIsNotNone(self.validate(ir))

    def test_provenance_tamper_and_ttgir_tamper(self):
        for key in ('source', 'producer', 'ttgir', 'projection_producer'):
            p = Path(self.files[key]); original = p.read_text(); p.write_text('tampered')
            self.assertIsNotNone(self.validate()); p.write_text(original)

    def test_grid_symbol_instance_and_stage_coverage(self):
        mutations = [lambda x: x['operations'][0].update(grid=[True]),
            lambda x: x['operations'][0].update(kernel_symbol='unrelated'),
            lambda x: x['input_bindings']['cfg'].update(rows=6),
            lambda x: x.update(launches=[]),
            lambda x: x['operations'].append({'op': 'host.opaque_gpu_effect'})]
        for mutate in mutations:
            ir = copy.deepcopy(self.ir); mutate(ir); self.assertIsNotNone(self.validate(ir))

    def test_unknown_control_and_omitted_work_not_silently_summed(self):
        ir = copy.deepcopy(self.ir); ir['source_callback_proof']['control_guards'] = ['dynamic_flag']
        self.assertIsNotNone(self.validate(ir))
        ir = copy.deepcopy(self.ir); ir['automatic_scope_projection'] = {'serial_default_stream_required': True}
        self.assertIsNotNone(self.validate(ir))


class NativeRecurrenceProofTests(unittest.TestCase):
    def kernel(self, init='s_mov_b32 s0, 0', update='s_add_i32 s0, s0, 1',
               compare='s_cmp_lt_i32 s0, 4', branch='s_cbranch_scc1', extra='', loops=None):
        source = f'''.LBB0_0:
 {init}
 s_branch .LBB0_1
.LBB0_1:
 v_add_f32 v0, v0, v1
 {update}
 {compare}
 {extra}
 {branch} .LBB0_1
.LBB0_2:
 s_endpgm
'''
        ins, blocks, intervals = parse_assembly(source, [])
        return Kernel({}, {}, {}, [], loops or [], ins, blocks, {}, {}, [])

    def prove(self, kernel):
        return prove_native_recurrences(kernel, build_cfg(kernel.instructions))

    def test_constant_induction_updates_copy_not_original(self):
        k = self.kernel(); updated, proofs = self.prove(k)
        self.assertEqual(proofs[0]['repetitions'], 4)
        self.assertEqual({i.loop_weight for i in k.instructions}, {1.0})
        loop = build_cfg(updated.instructions).loop_carried[0]
        body = build_cfg(updated.instructions).blocks[loop['header']].instructions
        self.assertEqual({i.loop_weight for i in body}, {4.0})

    def test_decrement_and_inverse_branch(self):
        _, proof = self.prove(self.kernel(init='s_mov_b32 s0, 8', update='s_add_i32 s0, s0, -2',
            compare='s_cmp_eq_u32 s0, 0', branch='s_cbranch_scc0'))
        self.assertEqual(proof[0]['repetitions'], 4)

    def test_data_dependent_initial_or_exit_remains_unknown(self):
        for k in (self.kernel(init='s_load_dword s0, s[2:3], 0'), self.kernel(compare='s_cmp_lt_i32 s0, s8')):
            with self.assertRaises(RecurrenceNotProven): self.prove(k)

    def test_late_scc_clobber_is_not_a_loop_bound(self):
        with self.assertRaises(RecurrenceNotProven):
            self.prove(self.kernel(extra='s_and_b32 s8, s8, 1'))

    def test_multiple_counter_writes_are_not_inferred(self):
        with self.assertRaises(RecurrenceNotProven):
            self.prove(self.kernel(update='s_add_i32 s0, s0, 1\n s_add_i32 s0, s0, 1'))

    def test_no_exit_and_overflow_are_not_finite_loops(self):
        for k in (self.kernel(compare='s_cmp_lt_i32 s0, 100000'),
                  self.kernel(init='s_mov_b32 s0, 2147483647', compare='s_cmp_lg_i32 s0, 0')):
            with self.assertRaises(RecurrenceNotProven): self.prove(k)

    def test_source_unknown_eliminated_loop_does_not_poison_physical_bound(self):
        _, proof = self.prove(self.kernel(loops=[{'trip_count': None, 'source_location': None}]))
        self.assertEqual(proof[0]['repetitions'], 4)

    def test_multi_block_loop_stays_unknown(self):
        k = self.kernel()
        k.instructions[2].block = '.LBB0_1a'
        # An explicit second block within the recurrence, not a renamed ID.
        ins, blocks, _ = parse_assembly('''.LBB0_0:
 s_mov_b32 s0, 0
 s_branch .LBB0_1
.LBB0_1:
 s_add_i32 s0, s0, 1
 s_branch .LBB0_2
.LBB0_2:
 s_cmp_lt_i32 s0, 4
 s_cbranch_scc1 .LBB0_1
 s_endpgm
''', [])
        k.instructions = ins; k.blocks = blocks
        with self.assertRaises(RecurrenceNotProven): self.prove(k)

    def test_acyclic_native_code_needs_no_source_loop_count(self):
        k = self.kernel(); k.instructions = k.instructions[:2]
        # Drop the forward branch target rather than create invalid CFG input.
        k.instructions = k.instructions[:1]
        updated, proof = self.prove(k)
        self.assertEqual(proof, [])

class CompleteNativeBodyTests(unittest.TestCase):
    def test_nonzero_launch_without_native_body_is_not_zero_cost(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from cost_model_mix.scoring import score_plan, Unscorable
        from cost_model_mix.models.isa_reference.model import Context
        empty = Kernel({}, {}, {}, [], [], [], {}, {}, {}, [])
        model = SimpleNamespace(context=lambda *args: Context(4,4,1,4,1,[]))
        with patch('cost_model_mix.scoring.extract_kernel', return_value=empty):
            with self.assertRaises(Unscorable) as caught:
                score_plan(model, {'kernels': [{'amdgcn': 'synthetic'}]}, {}, 'isa')
        self.assertEqual(caught.exception.code, 'missing_native_body')

    def test_implicit_scc_clobber_does_not_use_partial_extractor_defs(self):
        helper = NativeRecurrenceProofTests()
        for opcode in ('s_and_b32', 's_or_b32', 's_xor_b32', 's_lshl_b32'):
            with self.assertRaises(RecurrenceNotProven):
                helper.prove(helper.kernel(extra=opcode+' s8, s8, 1'))


if __name__ == '__main__':
    unittest.main()
