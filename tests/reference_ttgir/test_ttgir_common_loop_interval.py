import json
from fractions import Fraction
from pathlib import Path
import random
import tempfile
import unittest
from unittest import mock

from cost_model_mix.models.ttgir.model import Context
from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_mix.models.ttgir.ttgir_ir import Reader
from cost_model_mix.models.ttgir.ttgir_model import IRDependencyScheduler, TTGIRDifferentialModel
from cost_model_mix.models.ttgir.ttgir_common_loop_interval import (
    Tropical, join, compare_common_loop_intervals, prefix_and_suffix,
    suffix_transfer,
)
from cost_model_mix.models.ttgir.ttgir_symbolic_loops import aggregate_comparisons
from test_ttgir_hardware import PrimitiveFixture, blocked, ir, TMP
from test_ttgir_symbolic_loops import SyntheticHardware, BottleneckHardware, bottleneck_program


def program(extra=True, prefix='', alias=False, mask=False, alignment=16):
    suffix = '    %x = arith.addf %a, %b0 : f32\n'
    if extra:
        suffix += '    %y = arith.mulf %x, %b0 : f32\n'
    if alias:
        suffix += '    %read = tt.load %out : !tt.ptr<bf16>\n'
    text = ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %payload = arith.constant 1 : bf16
'''+prefix+'''    scf.for %iv = %zero to %n step %one : i32 {
      %ptr = tt.addptr %out, %iv : !tt.ptr<bf16>, i32
      tt.store %ptr, %payload'''+(', %pred' if mask else '')+''' : !tt.ptr<bf16>
      scf.yield
    }
'''+suffix+'''    tt.return''', blocked(), args='%out: !tt.ptr<bf16> {tt.divisibility = '+str(alignment)+' : i32}, %n: i32, %a: f32, %b0: f32, %pred: i1')
    return Reader(text).read()


def scheduler(p, count=None, pid=(0, 0, 0)):
    return IRDependencyScheduler(SyntheticHardware(p, PrimitiveFixture(), {'sizes': {} if count is None else {'n': count}}, pid, (1,)))


def context(length=8):
    return Context(1, 1, length, 1, 1, [], (1,))


class TropicalBoundTests(unittest.TestCase):
    def test_max_plus_support_difference_bounds_all_shared_inputs(self):
        b = join(Tropical.variable('tail'), Tropical.variable('V').delay(4), Tropical.constant(10))
        c = join(Tropical.variable('tail'), Tropical.variable('V').delay(6), Tropical.constant(15))
        deltas = [c.offsets[k]-b.offsets[k] for k in b.offsets]
        self.assertEqual((min(deltas), max(deltas)), (0, 5))
        for v, tail in ((0, 0), (0, 100), (50, 50), (10**30, 10**30+100)):
            inputs = {'V': v, 'tail': tail, 'constant_zero': 0}
            bv = max(inputs[k]+value for k, value in b.offsets.items())
            cv = max(inputs[k]+value for k, value in c.offsets.items())
            self.assertLessEqual(cv-bv, max(deltas)); self.assertGreaterEqual(cv-bv, min(deltas))

    def test_redundant_boundary_support_requires_drain(self):
        expr = join(Tropical.variable('tail'), Tropical.variable('unused'))
        self.assertEqual(expr.offsets, {'tail': 0, 'unused': 0})
        for value, tail in ((0, 0), (4, 5), (10**30, 10**30)):
            self.assertEqual(max(tail, value), tail)


class CommonLoopIntervalTests(unittest.TestCase):
    def setUp(self):
        self.model = TTGIRDifferentialModel(PrimitiveFixture(), assess_backend=False)

    def proof(self, p=None, q=None, length=8):
        return compare_common_loop_intervals(self.model, [(scheduler(p or program(False)), 1)],
                                            [(scheduler(q or program(True)), 1)], context(length), context(length))

    def test_common_uniform_store_loop_has_all_count_context_interval(self):
        proof = self.proof()
        self.assertTrue(proof['interval_certified'], proof)
        self.assertEqual(proof['minimum']['value'], 0)
        self.assertGreater(proof['maximum']['value'], 0)
        self.assertFalse(proof['runtime_trip_count_supplied'])
        self.assertTrue(proof['obligations'][0]['zero_and_positive_counts_included'])

    def test_zero_and_large_instantiated_counts_stay_within_proved_interval(self):
        p, q = program(False), program(True); proof = self.proof(p, q)
        from cost_model_mix.models.ttgir.model import Region
        for count in (0, 1, 2, 19, 1000000):
            states = [scheduler(pr, count).schedule(pr.root) for pr in (p, q)]
            regions = [Region('', {}, s.demand, s.critical, 0, s.unknown, [], [], []) for s in states]
            delta, _ = self.model.stream_delta(*regions, context(), context())
            self.assertGreaterEqual(delta, proof['minimum']['value'])
            self.assertLessEqual(delta, proof['maximum']['value'])

    def test_a_a_interval_is_exactly_zero(self):
        proof = self.proof(program(False), program(False))
        self.assertTrue(proof['interval_certified'])
        self.assertEqual(proof['minimum']['value'], 0)
        self.assertEqual(proof['maximum']['value'], 0)

    def test_swap_interval_is_negative_inverse(self):
        ab = self.proof(); ba = self.proof(program(True), program(False))
        self.assertEqual(ab['minimum']['value'], -ba['maximum']['value'])
        self.assertEqual(ab['maximum']['value'], -ba['minimum']['value'])

    def test_alpha_renaming_preserves_interval_not_names(self):
        p = program(False); q = program(True)
        text = q.text.replace('%out', '%dest').replace('%payload', '%value').replace('%iv', '%i').replace('%n', '%count')
        renamed = self.proof(p, Reader(text).read())
        ordinary = self.proof(p, q)
        self.assertTrue(renamed['interval_certified'], renamed)
        self.assertEqual(renamed['minimum'], ordinary['minimum'])
        self.assertEqual(renamed['maximum'], ordinary['maximum'])

    def test_suffix_alias_of_common_loop_output_refuses(self):
        proof = self.proof(q=program(True, alias=True))
        self.assertFalse(proof['interval_certified'])
        self.assertEqual(proof['reason'], 'common_interval_suffix_aliases_loop_write')

    def test_masked_loop_store_is_not_assumed_uniform(self):
        proof = self.proof(program(False, mask=True), program(True, mask=True))
        self.assertEqual(proof['reason'], 'common_interval_non_uniform_store_geometry')

    def test_unaligned_loop_scalar_store_refuses(self):
        proof = self.proof(program(False, alignment=1), program(True, alignment=1))
        self.assertEqual(proof['reason'], 'common_interval_unaligned_scalar_store')

    def test_differently_priced_or_semantic_prefix_refuses(self):
        p = program(False, prefix='    %prefix = arith.addf %a, %b0 : f32\n')
        q = program(True, prefix='    %prefix = arith.mulf %a, %b0 : f32\n')
        proof = self.proof(p, q)
        self.assertFalse(proof['interval_certified'])
        self.assertEqual(proof['reason'], 'common_interval_actual_prefix_loop_contracts_differ')

    def test_equal_keys_resource_counterexample_is_still_rejected(self):
        p, q = bottleneck_program('arith.addf'), bottleneck_program('arith.mulf')
        bs = IRDependencyScheduler(BottleneckHardware(p, PrimitiveFixture()))
        cs = IRDependencyScheduler(BottleneckHardware(q, PrimitiveFixture()))
        proof = compare_common_loop_intervals(self.model, [(bs, 1)], [(cs, 1)], context(32), context(32))
        self.assertFalse(proof['interval_certified'])

    def test_long_unused_prefix_engine_is_not_translated_by_common_loop(self):
        class LongPrefix(SyntheticHardware):
            def plan(self, op):
                if op.opcode == 'arith.divf':
                    return Plan(latency=200, demand={'SFU': 200})
                return super().plan(op)
        p = program(False, prefix='    %unused = arith.divf %a, %b0 : f32\n')
        q = program(True, prefix='    %unused = arith.divf %a, %b0 : f32\n')
        bs = IRDependencyScheduler(LongPrefix(p, PrimitiveFixture()))
        cs = IRDependencyScheduler(LongPrefix(q, PrimitiveFixture()))
        proof = compare_common_loop_intervals(self.model, [(bs, 1)], [(cs, 1)], context(), context())
        self.assertTrue(proof['interval_certified'], proof)
        for count in (0, 1, 100):
            numeric = IRDependencyScheduler(LongPrefix(p, PrimitiveFixture(), {'sizes': {'n': count}})).schedule(p.root)
            self.assertEqual(numeric.issue_clock['SFU'], 200)

    def test_mismatched_pid_domains_are_not_coupled(self):
        bs, cs = scheduler(program(False)), scheduler(program(True), pid=(1, 0, 0))
        proof = compare_common_loop_intervals(self.model, [(bs, 1)], [(cs, 1)], context(), context())
        self.assertFalse(proof['interval_certified'])
        self.assertIn('coordinates', proof['reason'])

    def test_multiple_independent_program_counts_need_no_fake_count_equality(self):
        p, q = program(False), program(True)
        bs = [(scheduler(p, pid=(i, 0, 0)), .5) for i in (0, 1)]
        cs = [(scheduler(q, pid=(i, 0, 0)), .5) for i in (0, 1)]
        proof = compare_common_loop_intervals(self.model, bs, cs, context(), context())
        self.assertTrue(proof['interval_certified'], proof)
        self.assertFalse(proof['count_equality_across_program_ids_assumed'])
        self.assertEqual(len(proof['obligations']), 2)

    def test_suffix_transfer_matches_coarse_schedule_at_actual_boundary(self):
        p = program(True); sch = scheduler(p)
        _, before, suffix, _, _, _ = prefix_and_suffix(sch)
        families = set(before.issue_clock)
        for op in suffix:
            families.update(sch.plan(op).demand)
        transfer, _ = suffix_transfer(sch, before, suffix, families)
        rng = random.Random(24)
        for _ in range(30):
            clocks = {key: rng.randrange(10000) for key in families}
            wave_clocks={(key,wave):rng.randrange(10000) for key in families for wave in range(sch.hw.p.warps)}
            tail = max(list(clocks.values())+list(wave_clocks.values()), default=0)+rng.randrange(100)
            values = {'constant_zero': 0, 'boundary_tail': tail, **{'issue:'+key: time for key, time in clocks.items()},
                      **{'wave_issue:'+key[0]+':'+str(key[1]):time for key,time in wave_clocks.items()}}
            predicted = max(values[key]+offset for key, offset in transfer.offsets.items())
            from cost_model_mix.models.ttgir.ttgir_model import Schedule
            from types import SimpleNamespace
            coarse = IRDependencyScheduler(sch.hw, component_scheduling=False)
            region = SimpleNamespace(operations=suffix, arguments=[], blocks={'suffix': suffix})
            numeric = coarse.schedule(region, initial=before.ready, initial_state=Schedule(issue_clock=clocks,wave_clock=wave_clocks))
            self.assertEqual(predicted, max(tail, numeric.critical))

    def test_case_sum_requires_interval_domination_not_one_count_label(self):
        proof = self.proof()
        stage = {'delta': 0, 'discharged_symbolic_loop_gaps': {'common': 0}, 'common_loop_contextual_interval': proof}
        good = aggregate_comparisons([{'delta': -1000}, stage])
        self.assertTrue(good['prediction_usable'])
        self.assertLess(good['maximum']['value'], 0)
        not_proven = aggregate_comparisons([{'delta': -1}, stage])
        self.assertFalse(not_proven['prediction_usable'])


class CommonIntervalIntegrationTests(unittest.TestCase):
    def test_interval_without_complete_case_strictness_is_not_directional(self):
        TMP.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=TMP) as tmp:
            a, b = Path(tmp)/'a.ttgir', Path(tmp)/'b.ttgir'
            a.write_text(program(False).text); b.write_text(program(True).text)
            case = {'baseline': {'kernels': [{'ttgir': str(a)}]}, 'candidate': {'kernels': [{'ttgir': str(b)}]},
                    'instance': {'sizes': {'declared': 1}}}
            with mock.patch('cost_model_mix.models.ttgir.ttgir_model.HardwareInference', SyntheticHardware):
                result = TTGIRDifferentialModel(PrimitiveFixture(), assess_backend=False).compare(case)
        self.assertEqual(result['result'], 'insufficient_evidence')
        diff = result['kernel_differences'][0]
        self.assertTrue(diff['common_loop_contextual_interval']['interval_certified'])
        self.assertFalse(result['symbolic_loop_case_certificate']['prediction_usable'])
        self.assertEqual(result['symbolic_loop_case_certificate']['minimum']['value'], 0)



if __name__ == '__main__':
    unittest.main()
