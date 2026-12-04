import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader,Evaluator
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import ir,blocked,PrimitiveFixture

class CompilerComponentCSETests(unittest.TestCase):
    def hardware(self,body,args='%p: !tt.ptr<i32>, %out: !tt.ptr<i32>, %n: i32',sizes=None):
        program=Reader(ir(body,blocked(),args=args)).read()
        return HardwareInference(program,PrimitiveFixture(),{'sizes':sizes or {}})

    def value(self,hardware,name):
        return next(value for value in hardware.p.values.values() if value.name==name)

    def quotient_body(self):
        return """    %zero = arith.constant 0 : i32
    %end = arith.constant 1024 : i32
    %step = arith.constant 256 : i32
    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %divisor = arith.constant dense<128> : tensor<256xi32, #b>
    scf.for %i = %zero to %end step %step : i32 {
      %s = tt.splat %i : i32 -> tensor<256xi32, #b>
      %idx = arith.addi %s, %r : tensor<256xi32, #b>
      %q = arith.divsi %idx, %divisor : tensor<256xi32, #b>
      %ptr = tt.splat %p : !tt.ptr<i32> -> tensor<256x!tt.ptr<i32>, #b>
      %addresses = tt.addptr %ptr, %q : tensor<256x!tt.ptr<i32>, #b>, tensor<256xi32, #b>
      %data = tt.load %addresses : tensor<256x!tt.ptr<i32>, #b>
      %float = arith.uitofp %data : tensor<256xi32, #b> to tensor<256xf32, #b>
      %exp = math.exp2 %float : tensor<256xf32, #b>
      scf.yield
    }
    tt.return"""

    def test_congruence_proves_quotient_register_equivalence(self):
        h=self.hardware(self.quotient_body());q=self.value(h,'%q')
        self.assertEqual(h.compiler_component_groups(q),2)
        e=h.symbolic
        self.assertEqual(e.evaluate(q,(0,)),e.evaluate(q,(64,)))
        self.assertNotEqual(e.evaluate(q,(64,)),e.evaluate(q,(128,)))

    def test_pure_loaded_value_and_math_keep_proven_component_equivalence(self):
        h=self.hardware(self.quotient_body())
        self.assertEqual(h.compiler_component_groups(self.value(h,'%data')),2)
        self.assertEqual(h.compiler_component_groups(self.value(h,'%exp')),2)

    def test_wide_global_gep_reuses_address_components(self):
        body = '''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %n0 = tt.splat %n : i32 -> tensor<256xi32, #b>
    %offset = arith.addi %n0, %r : tensor<256xi32, #b>
    %base = tt.splat %p : !tt.ptr<i32> -> tensor<256x!tt.ptr<i32>, #b>
    %address = tt.addptr %base, %offset : tensor<256x!tt.ptr<i32>, #b>, tensor<256xi32, #b>
    %data = tt.load %address : tensor<256x!tt.ptr<i32>, #b>
    hcug.buffer_store %data, %out[%r] : tensor<256xi32, #b>
    tt.return'''
        for offset, expected in (
                ('%offset', ['v_ashrrev_i32', 'v_lshlrev_b64', 'v_add_co_u32', 'v_addc_co_u32']),
                ('%r', ['v_add_u32'])):
            with self.subTest(offset=offset):
                h = self.hardware(body.replace('%base, %offset', f'%base, {offset}'), sizes={'n': 1024})
                address = self.value(h, '%address').producer
                plan = h.plan(address)
                self.assertEqual([row['primitive'] for row in plan.lookups], expected)
                if offset == '%offset':
                    self.assertEqual([row['inferred_instructions_per_wave'] for row in plan.lookups], [1.] * 4)
                    load = self.value(h, '%data').producer
                    self.assertTrue(all(row['primitive'] not in expected for row in h.plan(load).lookups))

    def test_dynamic_signed_loop_bound_does_not_prove_nonnegative_dividend(self):
        body=self.quotient_body().replace('to %end step','to %n step')
        h=self.hardware(body,sizes={'n':1024})
        self.assertEqual(h.compiler_component_groups(self.value(h,'%q')),4)

    def test_only_first_two_lanes_equal_is_not_a_cse_proof(self):
        h=self.hardware("""    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %mask = arith.constant dense<63> : tensor<256xi32, #b>
    %two = arith.constant dense<2> : tensor<256xi32, #b>
    %zero = arith.constant dense<0> : tensor<256xi32, #b>
    %lane = arith.andi %r, %mask : tensor<256xi32, #b>
    %first = arith.cmpi slt, %lane, %two : tensor<256xi32, #b>
    %base = tt.splat %p : !tt.ptr<i32> -> tensor<256x!tt.ptr<i32>, #b>
    %ptr = tt.addptr %base, %r : tensor<256x!tt.ptr<i32>, #b>, tensor<256xi32, #b>
    %data = tt.load %ptr : tensor<256x!tt.ptr<i32>, #b>
    %x = arith.select %first, %zero, %data : tensor<256xi1, #b>, tensor<256xi32, #b>
    tt.return""")
        self.assertEqual(h.physical_groups(self.value(h,'%x')),4)

    def test_separate_load_events_are_not_the_same_pure_value(self):
        h=self.hardware("""    %a = tt.load %p : !tt.ptr<i32>
    %b0 = tt.load %p : !tt.ptr<i32>
    tt.return""")
        self.assertNotEqual(h.symbolic.evaluate(self.value(h,'%a')),h.symbolic.evaluate(self.value(h,'%b0')))

    def test_runtime_power_two_divisor_is_not_compile_time_strength_reduced(self):
        h=self.hardware("""    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %den = tt.splat %n : i32 -> tensor<256xi32, #b>
    %q = arith.divui %r, %den : tensor<256xi32, #b>
    hcug.buffer_store %q, %out[%r] : tensor<256xi32, #b>
    tt.return""",sizes={'n':128})
        p=h.plan(self.value(h,'%q').producer)
        self.assertIn('SFU',p.demand)
        self.assertTrue(any(row['primitive']=='v_rcp_iflag_f32' for row in p.lookups))
