"""A ticket bank certificate comes from TTGIR, not an index distribution."""
import unittest
from unittest import mock

from cost_model_ttgir.models.ttgir.plan_reuse import PlanReuse
from cost_model_ttgir.models.ttgir.ttgir_atomic_ticket import prove_ticket_store
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from test_ttgir_hardware import blocked, ir, PrimitiveFixture


class TicketStoreProofTests(unittest.TestCase):
    def fixture(self, *, step=1, unmasked=False, reset=False, cap=8, layout_change=False,
                inner_uses_outer=False, release=None):
        layouts = blocked(w=2) + '''
#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>
#smem = #ttg.shared_memory'''
        body = f'''    %z = arith.constant 0 : i32
    %o = arith.constant 1 : i32
    %two = arith.constant 2 : i32
    %r = tt.make_range {{start = 0 : i32, end = 128 : i32}} : tensor<128xi32, #b>
    %x = hcug.buffer_load %input[%r] : tensor<128xi32, #b>
    %zero = arith.constant dense<0> : tensor<128xi32, #b>
    %inc = arith.constant dense<{step}> : tensor<128xi32, #b>
    %cap = arith.constant dense<{cap}> : tensor<128xi32, #b>
    %positive = arith.cmpi sge, %x, %zero : tensor<128xi32, #b>
    %in_range = arith.cmpi slt, %r, %cap : tensor<128xi32, #b>
    %active = arith.andi %positive, %in_range : tensor<128xi1, #b>
    %c = ttg.local_alloc : () -> !ttg.memdesc<1xi32, #s, #smem, mutable>
    %d = ttg.local_alloc : () -> !ttg.memdesc<8xi32, #s, #smem, mutable>
    %init = "tle.local_pointers"(%c, %z) : (!ttg.memdesc<1xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    tt.store %init, %z : !tt.ptr<i32, 3>
    %p = "tle.local_pointers"(%c, %zero) : (!ttg.memdesc<1xi32, #s, #smem, mutable>, tensor<128xi32, #b>) -> tensor<128x!tt.ptr<i32, 3>, #b>
    scf.for %i = %z to %two step %o : i32 {{
      %old = tt.atomic_rmw add, relaxed, cta, %p, %inc, %active : (tensor<128x!tt.ptr<i32, 3>, #b>, tensor<128xi32, #b>, tensor<128xi1, #b>) -> tensor<128xi32, #b>
      %valid = arith.cmpi slt, %old, %cap : tensor<128xi32, #b>
      %keep = arith.andi %active, %valid : tensor<128xi1, #b>
      %q = "tle.local_pointers"(%d, %old) : (!ttg.memdesc<8xi32, #s, #smem, mutable>, tensor<128xi32, #b>) -> tensor<128x!tt.ptr<i32, 3>, #b>
      tt.store %q, %x, {'%valid' if unmasked else '%keep'} : tensor<128x!tt.ptr<i32, 3>, #b>
{ '      tt.store %init, %z : !tt.ptr<i32, 3>' if reset else '' }
    }}
    tt.return'''
        if inner_uses_outer:
            key = '    scf.for %i = %z to %two step %o : i32 {'
            body = body.replace(key, '    scf.for %outer = %z to %two step %o : i32 {\n'
                                '      scf.for %i = %z to %outer step %o : i32 {')
            body = body.replace('    tt.return', '    }\n    tt.return')
        if release:
            drop = '    ttg.local_dealloc %c : !ttg.memdesc<1xi32, #s, #smem, mutable>\n'
            key = '    tt.return' if release == 'after' else '    scf.for %i'
            body = body.replace(key, drop + key)
        if layout_change:
            layouts += '\n' + blocked(s=2, w=2).replace('#b =', '#b2 =')
            old_store = '      tt.store %q, %x, %keep : tensor<128x!tt.ptr<i32, 3>, #b>'
            new_store = '''      %addr2 = ttg.convert_layout %q : tensor<128x!tt.ptr<i32, 3>, #b> -> tensor<128x!tt.ptr<i32, 3>, #b2>
      %data2 = ttg.convert_layout %x : tensor<128xi32, #b> -> tensor<128xi32, #b2>
      %active2 = ttg.convert_layout %active : tensor<128xi1, #b> -> tensor<128xi1, #b2>
      %valid2 = ttg.convert_layout %valid : tensor<128xi1, #b> -> tensor<128xi1, #b2>
      %mask2 = arith.andi %active2, %valid2 : tensor<128xi1, #b2>
      tt.store %addr2, %data2, %mask2 : tensor<128x!tt.ptr<i32, 3>, #b2>'''
            body = body.replace(old_store, new_store)
        p = Reader(ir(body, layouts, warps=2, args='%input: !tt.ptr<i32>')).read()
        return HardwareInference(p, PrimitiveFixture()), next(o for o in p.operations if o.opcode=='tt.store' and len(o.operands)==3)

    def test_derive_distinct_inbounds_tickets_from_one_dominating_counter(self):
        for layout_change in (False, True):
            with self.subTest(layout_change=layout_change):
                proof = prove_ticket_store(*self.fixture(layout_change=layout_change))
                self.assertIsNotNone(proof)
                self.assertEqual((proof.cap, proof.maximum_increments), (8, 256))

    def test_unknown_or_incorrect_lifetime_and_mask_keep_the_previous_price(self):
        for kwargs in ({'step':0}, {'step':-1}, {'unmasked':True}, {'reset':True}, {'cap':9}):
            with self.subTest(kwargs=kwargs):
                self.assertIsNone(prove_ticket_store(*self.fixture(**kwargs)))

    def test_counter_release_must_follow_its_last_use(self):
        self.assertIsNotNone(prove_ticket_store(*self.fixture(release='after')))
        self.assertIsNone(prove_ticket_store(*self.fixture(release='before')))

    def test_bound_is_lifetime_wide_not_a_sampled_nested_trip_count(self):
        hw, op = self.fixture(inner_uses_outer=True)
        # An evaluated frame may make this outer IV concrete. That does not
        # make the inner loop's bound constant across the allocation life.
        self.assertIsNone(prove_ticket_store(hw, op))

    def test_store_bank_certificate_is_never_taken_from_a_generic_plan_cache(self):
        hw, op = self.fixture()
        first, second = object(), object()
        with mock.patch.object(hw,'_build_plan',side_effect=(first,second)) as build:
            with mock.patch.object(PlanReuse,'frame',side_effect=AssertionError('stale counter lifetime cache')):
                self.assertIs(PlanReuse(hw,op).resolve(),first)
                self.assertIs(PlanReuse(hw,op).resolve(),second)
        self.assertEqual(build.call_count,2)
