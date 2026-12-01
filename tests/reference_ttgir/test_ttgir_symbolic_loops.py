from fractions import Fraction
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cost_model_ttgir.models.ttgir.model import Context
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler, TTGIRModel
from cost_model_ttgir.models.ttgir.ttgir_symbolic_loops import (
    MaxAffine, ProofGap, bound_contract, build_profile,
    integer_difference_range, maximum, MAX_TERMS,
)
from test_ttgir_hardware import PrimitiveFixture, ir, blocked, TMP


class SyntheticHardware(HardwareInference):
    """Synthetic equation fixtures only, never calibration or operator fitting."""
    def plan(self, op):
        contracts = {'arith.addf': (4, 1, 'VALU'), 'arith.mulf': (2, 1, 'VALU'),
                     'arith.divf': (12, 2, 'SFU')}
        if op.opcode in contracts:
            latency, service, family = contracts[op.opcode]
            return Plan(latency=latency, demand={family: service})
        return super().plan(op)


class BottleneckHardware(HardwareInference):
    # An equation counterexample: same loop body/tail/service, but the external
    # prefix puts different pressure on the resource that becomes dominant.
    def plan(self, op):
        contracts = {'arith.addf': (3, 100, 'VALU'), 'arith.mulf': (3, 10, 'SFU'),
                     'arith.divf': (12, 2, 'SFU')}
        if op.opcode in contracts:
            latency, service, family = contracts[op.opcode]
            return Plan(latency=latency, demand={family: service})
        return super().plan(op)


def bottleneck_program(prefix):
    return Reader(ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %range = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %unused = '''+prefix+''' %a, %b0 : f32
    scf.for %iv = %zero to %n step %one : i32 {
      %s = arith.divf %a, %b0 : f32
      %load = hcug.buffer_load %p[%range] : tensor<64xbf16, #b>
      scf.yield
    }
    tt.return''', blocked(), args='%p: !tt.ptr<bf16>, %n: i32, %a: f32, %b0: f32')).read()


def program(prefix='arith.divf', body='arith.addf', bound='%n', rename=False,
            epilogue='arith.addf', suffix='', layout=None):
    text = ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %seed = '''+prefix+''' %a, %b0 : f32
    %result = scf.for %iv = %zero to '''+bound+''' step %one iter_args(%carry = %seed) -> (f32) {
      %updated = '''+body+''' %carry, %b0 : f32
      scf.yield %updated : f32
    }
    %after = '''+epilogue+''' %result, %a : f32
'''+suffix+'''    tt.return''', layout or blocked(), args='%n: i32, %m: i32, %a: f32, %b0: f32')
    if rename:
        for old, new in (('%result', '%res'), ('%updated', '%next'), ('%carry', '%acc'),
                         ('%zero', '%c0'), ('%one', '%c1'), ('%b0', '%right'),
                         ('%a', '%left'), ('%n', '%end'), ('%m', '%other'), ('%iv', '%index')):
            text = text.replace(old, new)
    return Reader(text).read()


def scheduler(p, sizes=None):
    return IRDependencyScheduler(SyntheticHardware(p, PrimitiveFixture(), {'sizes': sizes or {}}))


def context(length=1):
    return Context(1, 1, length, 1, length, [], (1,))


class MaxAffineProofTests(unittest.TestCase):
    def test_exact_upper_hull_and_integer_extrema(self):
        baseline = maximum(MaxAffine.linear(1, 100), MaxAffine.linear(3, 0))
        candidate = MaxAffine.linear(2, 1)
        result = integer_difference_range(baseline, candidate)
        self.assertIsNone(result['minimum'])
        self.assertEqual(result['maximum'], -49)
        self.assertEqual(result['maximum_trip_count'], 51)

    def test_noninteger_breakpoint_checks_both_adjacent_integers(self):
        b = maximum(MaxAffine.linear(0, 5), MaxAffine.linear(2, 0))
        c = MaxAffine.linear(1, 0)
        result = integer_difference_range(b, c)
        self.assertEqual(result['maximum'], -3)
        self.assertEqual(result['maximum_trip_count'], 3)

    def test_arbitrarily_late_sign_reversal_is_not_missed(self):
        b = MaxAffine.constant(10**30)
        c = MaxAffine.linear(Fraction(1, 10**20), 0)
        result = integer_difference_range(b, c)
        self.assertEqual(result['minimum'], -10**30)
        self.assertIsNone(result['maximum'])
        self.assertEqual(result['asymptotic_slope'], Fraction(1, 10**20))

    def test_sum_of_maxima_preserves_all_service_switches(self):
        a = maximum(MaxAffine.linear(2, 1), 12)
        b = maximum(MaxAffine.linear(3, 0), 9)
        total = a+b.scale(Fraction(1, 3))
        for x in (0, 2, 3, 5, 6, 100):
            self.assertEqual(total.value(x), a.value(x)+b.value(x)/3)

    def test_budget_refuses_instead_of_dropping_terms(self):
        with self.assertRaisesRegex(ProofGap, 'budget'):
            MaxAffine((i, -i*i) for i in range(MAX_TERMS+1))
        with self.assertRaisesRegex(ProofGap, 'negative'):
            MaxAffine.constant(1).scale(-1)

    def test_exact_ranges_bound_deterministic_generated_equations(self):
        import random
        rng = random.Random(2026)
        for _ in range(100):
            b = MaxAffine((rng.randrange(8), rng.randrange(-100, 101)) for _ in range(6))
            c = MaxAffine((rng.randrange(8), rng.randrange(-100, 101)) for _ in range(6))
            result = integer_difference_range(b, c)
            for x in range(200):
                delta = c.value(x)-b.value(x)
                if result['minimum'] is not None:
                    self.assertGreaterEqual(delta, result['minimum'])
                if result['maximum'] is not None:
                    self.assertLessEqual(delta, result['maximum'])

    def test_hull_contains_only_nonnegative_domain_active_lines(self):
        expr = MaxAffine(((0, 10), (1, 20), (2, 1), (3, -50), (2, 0)))
        self.assertEqual(expr.terms, ((Fraction(1), Fraction(20)), (Fraction(2), Fraction(1)), (Fraction(3), Fraction(-50))))
        for x in (0, 10, 19, 50, 51, 100):
            self.assertEqual(expr.value(x), max(10, x+20, 2*x+1, 3*x-50))


class SymbolicLoopProfileTests(unittest.TestCase):
    def setUp(self):
        self.model = TTGIRModel(PrimitiveFixture(), assess_backend=False)


    def test_bound_identity_is_separate_from_body_layout_and_alpha_names(self):
        p, q = program(), program(body='arith.mulf', rename=True, layout=blocked(2))
        lp = next(o for o in p.operations if o.opcode == 'scf.for')
        lq = next(o for o in q.operations if o.opcode == 'scf.for')
        self.assertNotEqual(p.loop_semantic_key(lp), q.loop_semantic_key(lq))
        self.assertEqual(bound_contract(p, lp)['ssa_bound_sha256'], bound_contract(q, lq)['ssa_bound_sha256'])
        other = program(bound='%m'); lo = next(o for o in other.operations if o.opcode == 'scf.for')
        self.assertNotEqual(bound_contract(p, lp)['ssa_bound_sha256'], bound_contract(other, lo)['ssa_bound_sha256'])







    def test_symbolic_lift_matches_instantiated_scheduler_not_guessed_counts(self):
        p = program(); symbolic = build_profile(scheduler(p))
        self.assertEqual(symbolic.status, 'stationary_envelope_certified')
        for count in (0, 1, 2, 17, 1000000):
            numeric = scheduler(p, {'n': count}).schedule(p.root)
            state = symbolic.zero if count == 0 else symbolic.positive
            x = max(0, count-1)
            self.assertEqual(state.critical.value(x), numeric.critical)
            for key in set(state.demand) | set(numeric.demand):
                self.assertEqual(state.demand.get(key, MaxAffine()).value(x), numeric.demand.get(key, 0))
            for key in set(state.clock) | set(numeric.issue_clock):
                self.assertEqual(state.clock.get(key, MaxAffine()).value(x), numeric.issue_clock.get(key, 0))

    def test_issue_clock_constrains_independent_epilogue(self):
        text = ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    scf.for %iv = %zero to %n step %one : i32 {
      %x = arith.addf %a, %b0 : f32
      scf.yield
    }
    %after = arith.addf %a, %b0 : f32
    tt.return''', blocked(), args='%n: i32, %a: f32, %b0: f32')
        p = Reader(text).read(); symbolic = build_profile(scheduler(p))
        self.assertEqual(symbolic.status, 'stationary_envelope_certified')
        self.assertEqual(symbolic.obligations['true_raw_recurrence'], 0)
        self.assertEqual(symbolic.positive.clock['VALU'].value(19), 21)
        self.assertEqual(symbolic.positive.critical.value(19), 24)

    def test_loop_does_not_repeat_an_imported_unused_engine_clock(self):
        text = ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %unused = arith.divf %a, %b0 : f32
    scf.for %iv = %zero to %n step %one : i32 {
      %x = arith.addf %a, %b0 : f32
      scf.yield
    }
    tt.return''', blocked(), args='%n: i32, %a: f32, %b0: f32')
        p = Reader(text).read(); symbolic = build_profile(scheduler(p))
        self.assertEqual(symbolic.status, 'stationary_envelope_certified')
        for count in (0, 1, 2, 100):
            numeric = scheduler(p, {'n': count}).schedule(p.root)
            state = symbolic.zero if count == 0 else symbolic.positive
            self.assertEqual(numeric.issue_clock['SFU'], 2)
            self.assertEqual(state.clock['SFU'].value(max(0, count-1)), 2)
            self.assertEqual(state.critical.value(max(0, count-1)), numeric.critical)

    def test_nested_control_rejects_before_tracing_one_iteration(self):
        text = program().text.replace('      %updated = arith.addf %carry, %b0 : f32', '''      %updated = scf.for %j = %zero to %one step %one iter_args(%inner = %carry) -> (f32) {
        %tmp = arith.addf %inner, %b0 : f32
        scf.yield %tmp : f32
      }''')
        profile = build_profile(scheduler(Reader(text).read()))
        self.assertEqual(profile.status, 'unsupported')
        self.assertEqual(profile.reasons, ['nested_symbolic_control_not_certified'])

    def test_cross_carried_raw_recurrence_is_not_a_single_ii_proof(self):
        text = ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %r:2 = scf.for %iv = %zero to %n step %one iter_args(%c0 = %a, %c1 = %b0) -> (f32, f32) {
      %x = arith.addf %c1, %a : f32
      %y = arith.addf %c0, %b0 : f32
      scf.yield %x, %y : f32, f32
    }
    tt.return''', blocked(), args='%n: i32, %a: f32, %b0: f32')
        profile = build_profile(scheduler(Reader(text).read()))
        self.assertEqual(profile.reasons, ['cross_carried_raw_recurrence_not_diagonal'])

    def test_memory_mask_and_iteration_address_are_obligations(self):
        template = '''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    scf.for %iv = %zero to %n step %one : i32 {
MASK      %x = hcug.buffer_load %p[OFFSET]SUFFIX : tensor<64xbf16, #b>
      scf.yield
    }
    tt.return'''
        variants = [('%r', ', %mask', '', 'opaque_symbolic_memory_mask'),
                    ('%iv', '', '', 'iteration_dependent_memory_geometry'),
                    ('%r', '', '', None)]
        for offset, suffix, mask, reason in variants:
            text = ir(template.replace('MASK', mask).replace('OFFSET', offset).replace('SUFFIX', suffix), blocked(),
                      args='%p: !tt.ptr<bf16>, %n: i32, %mask: tensor<64xi1, #b>')
            profile = build_profile(scheduler(Reader(text).read()))
            if reason:
                self.assertEqual(profile.status, 'unsupported')
                self.assertTrue(profile.reasons[0].startswith(reason), profile.reasons)
            else:
                self.assertEqual(profile.status, 'stationary_envelope_certified', profile.reasons)

    def test_loop_store_feedback_never_gets_completion_extrapolation(self):
        text = ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    scf.for %iv = %zero to %n step %one : i32 {
      hcug.buffer_store %x, %p[%r] : tensor<64xbf16, #b>
      scf.yield
    }
    tt.return''', blocked(), args='%p: !tt.ptr<bf16>, %n: i32, %x: tensor<64xbf16, #b>')
        profile = build_profile(scheduler(Reader(text).read()))
        self.assertTrue(profile.reasons[0].startswith('iteration_memory_feedback_or_publication_not_certified'))

    def test_invariant_unknown_select_is_still_not_stationary_evidence(self):
        text = program().text.replace('%updated = arith.addf %carry, %b0 : f32', '%updated = arith.select %pred, %carry, %b0 : f32').replace('%n: i32,', '%pred: i1, %n: i32,')
        profile = build_profile(scheduler(Reader(text).read()))
        self.assertEqual(profile.reasons, ['opaque_symbolic_select_not_certified'])

    def test_invariant_load_preserves_prefix_memory_completion_and_exit_issue(self):
        text = ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    hcug.buffer_store %x, %p[%r] : tensor<64xbf16, #b>
    scf.for %iv = %zero to %n step %one : i32 {
      %loaded = hcug.buffer_load %p[%r] : tensor<64xbf16, #b>
      scf.yield
    }
    %after = hcug.buffer_load %p[%r] : tensor<64xbf16, #b>
    tt.return''', blocked(), args='%p: !tt.ptr<bf16>, %n: i32, %x: tensor<64xbf16, #b>')
        p = Reader(text).read(); profile = build_profile(scheduler(p))
        self.assertEqual(profile.status, 'stationary_envelope_certified', profile.reasons)
        self.assertTrue(profile.positive.store)
        for count in (0, 1, 4, 100):
            numeric = scheduler(p, {'n': count}).schedule(p.root)
            state = profile.zero if count == 0 else profile.positive
            self.assertEqual(state.critical.value(max(0, count-1)), numeric.critical)
            for key, (time, uid) in numeric.memory_store.items():
                self.assertEqual(state.store[key][0].value(max(0, count-1)), time)
                self.assertEqual(state.store[key][1], uid)
            for key, time in numeric.issue_clock.items():
                self.assertEqual(state.clock[key].value(max(0, count-1)), time)

    def test_reduction_bound_correspondence_uses_combiner_not_layout(self):
        text = ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %range = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %bound = "tt.reduce"(%range) ({
    ^bb0(%left: i32, %right: i32):
      %maximum = arith.maxsi %left, %right : i32
      tt.reduce.return %maximum : i32
    }) {axis = 0 : i32} : (tensor<64xi32, #b>) -> i32
    scf.for %iv = %zero to %bound step %one : i32 {
      scf.yield
    }
    tt.return''', blocked())
        p, q = Reader(text).read(), Reader(text.replace(blocked(), blocked(2)).replace('%range', '%index')).read()
        r = Reader(text.replace('arith.maxsi', 'arith.minsi')).read()
        def key(prog):
            return bound_contract(prog, next(o for o in prog.operations if o.opcode == 'scf.for'))['ssa_bound_sha256']
        self.assertEqual(key(p), key(q))
        self.assertNotEqual(key(p), key(r))








if __name__ == '__main__':
    unittest.main()
