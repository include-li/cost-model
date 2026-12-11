import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader,Evaluator,known
from cost_model_ttgir.models.ttgir.ttgir_facts import CompilerIntegerFacts
from test_ttgir_hardware import ir,blocked
from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.models.ttgir.runtime_estimates import prepare_dependencies
from cost_model_ttgir.models.ttgir.predicate_estimates import compile_literal,uniform_compile_literal

class CompileVisibleIntegerFactTests(unittest.TestCase):
    def test_unavailable_bounds_are_coordinate_invariant_even_when_congruence_varies(self):
        extra='''      %zeroes = arith.constant dense<0> : tensor<8xi32, #b>
      %payload = hcug.buffer_load %p[%r] : tensor<8xi32, #b>
      %unknown = arith.addi %idx, %payload : tensor<8xi32, #b>
      %signed = arith.cmpi slt, %unknown, %bound : tensor<8xi32, #b>
      %unsigned = arith.cmpi ult, %unknown, %zeroes : tensor<8xi32, #b>
      %cancel = arith.subi %unknown, %unknown : tensor<8xi32, #b>
      %annihilated = arith.muli %unknown, %zeroes : tensor<8xi32, #b>
'''
        p,v=self.loop(end='%n',body_extra=extra);p.analysis_policy=dict(DEFAULT_POLICY);prepare_dependencies(p)
        e=Evaluator(p,symbolic_runtime=True);facts=e.compile_facts
        self.assertTrue(facts.fact_axes(v['%idx']))
        self.assertTrue(facts.no_coordinate_bounds(v['%idx']))
        self.assertTrue(facts.no_coordinate_bounds(v['%unknown']))
        self.assertEqual(uniform_compile_literal(e,v['%signed']),(True,None))
        # An ordinary missing loop endpoint does not become a data prior.
        self.assertEqual(uniform_compile_literal(e,v['%mask']),(False,None))
        self.assertFalse(facts.no_coordinate_bounds(v['%cancel']))
        self.assertFalse(facts.no_coordinate_bounds(v['%annihilated']))
        for c in range(8):
            fact=facts.get(v['%unknown'],(c,))
            self.assertIsNone(fact.lower);self.assertIsNone(fact.upper)
            self.assertIsNone(facts.get(v['%signed'],(c,)).exact)
            self.assertIsNone(compile_literal(e,v['%signed'],(c,)))
            # Preserve the existing unsigned proof's conservatism when the
            # signed interval crosses or lacks a known sign boundary.
            self.assertIsNone(compile_literal(e,v['%unsigned'],(c,)))
            self.assertEqual(compile_literal(e,v['%cancel'],(c,)),0)
            self.assertEqual(compile_literal(e,v['%annihilated'],(c,)),0)
        known,values=self.loop();known.analysis_policy=dict(DEFAULT_POLICY)
        self.assertFalse(Evaluator(known).compile_facts.no_coordinate_bounds(values['%idx']))

    def loop(self,end='%end',limit=64,step=8,args_extra='',body_extra=''):
        body='''    %zero = arith.constant 0 : i32
    %step = arith.constant '''+str(step)+''' : i32
    %end = arith.constant '''+str(limit)+''' : i32
    %bit = arith.constant 1 : i32
    %r = tt.make_range {start = 0 : i32, end = 8 : i32} : tensor<8xi32, #b>
    %bound = arith.constant dense<'''+str(limit)+'''> : tensor<8xi32, #b>
    scf.for %i = %zero to '''+end+''' step %step : i32 {
      %s = tt.splat %i : i32 -> tensor<8xi32, #b>
      %idx = arith.addi %s, %r : tensor<8xi32, #b>
      %mask = arith.cmpi slt, %idx, %bound : tensor<8xi32, #b>
      %parity = arith.andi %i, %bit : i32
'''+body_extra+'''      scf.yield
    }
    tt.return'''
        p=Reader(ir(body,blocked(),args='%p: !tt.ptr<i32>, %n: i32'+args_extra)).read()
        values={v.name:v for v in p.values.values()};return p,values
    def test_full_static_tiles_prove_all_mask_components_true(self):
        p,v=self.loop();e=Evaluator(p,symbolic_runtime=True)
        for c in range(8):self.assertEqual(e.evaluate(v['%mask'],(c,)),1)
        f=e.compile_facts.get(v['%idx'],(7,));self.assertEqual((f.lower,f.upper),(7,63))
    def test_unknown_loop_bound_keeps_induction_low_bits(self):
        p,v=self.loop(end='%n');e=Evaluator(p,{'n':64},symbolic_runtime=True)
        self.assertEqual(e.evaluate(v['%parity']),0)
        self.assertIsNone(known(e.evaluate(v['%mask'],(7,))))
        self.assertIsNone(e.compile_facts.get(v['%i']).upper)
    def test_partial_last_tile_is_not_proven_mask_free(self):
        p,v=self.loop(limit=62);e=Evaluator(p,symbolic_runtime=True)
        self.assertIsNone(known(e.evaluate(v['%mask'],(7,))))
        self.assertEqual(e.evaluate(v['%mask'],(0,)),1)
    def test_stride_one_does_not_have_false_even_parity_fact(self):
        p,v=self.loop(step=1);e=Evaluator(p,symbolic_runtime=True)
        self.assertIsNone(known(e.evaluate(v['%parity'])))
    def test_true_entry_divisibility_is_not_a_runtime_value(self):
        p=Reader(ir('''    %fifteen = arith.constant 15 : i32
    %bits = arith.andi %stride, %fifteen : i32
    tt.return''',blocked(),args='%stride: i32 {tt.divisibility = 16 : i32}')).read()
        result=next(o for o in p.operations if o.opcode=='arith.andi').results[0]
        self.assertEqual(Evaluator(p,symbolic_runtime=True).evaluate(result),0)
    def test_unknown_carried_value_is_not_its_initial_literal(self):
        p=Reader(ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %eight = arith.constant 8 : i32
    %x = scf.for %i = %zero to %eight step %one iter_args(%carry = %zero) -> (i32) {
      %y = arith.addi %carry, %i : i32
      scf.yield %y : i32
    }
    tt.return''',blocked())).read()
        carry=next(o for o in p.operations if o.opcode=='scf.for').loop_arguments[0]
        self.assertIsNone(CompilerIntegerFacts(p).get(carry).exact)
    def test_signed_wrap_invalidates_range_proof(self):
        p=Reader(ir('''    %near = arith.constant 2147483640 : i32
    %max = arith.constant 2147483647 : i32
    %one = arith.constant 1 : i32
    %eight = arith.constant 8 : i32
    scf.for %i = %near to %max step %one : i32 {
      %x = arith.addi %i, %eight : i32
      scf.yield
    }
    tt.return''',blocked())).read();v=next(o for o in p.operations if o.opcode=='arith.addi').results[0]
        f=CompilerIntegerFacts(p).get(v);self.assertIsNone(f.upper);self.assertIsNone(f.lower)
    def test_i1_one_stays_true_not_signed_minus_one(self):
        p=Reader(ir('''    %true = arith.constant true : i1
    %false = arith.constant false : i1
    %x = arith.ori %true, %false : i1
    tt.return''',blocked())).read();v=next(o for o in p.operations if o.opcode=='arith.ori').results[0]
        self.assertEqual(CompilerIntegerFacts(p).get(v).exact,1)
    def test_scalar_to_syntax_retains_destination_width(self):
        p=Reader(ir('''    %x = arith.constant 1 : i32
    %y = arith.extsi %x : i32 to i64
    tt.return''',blocked())).read()
        self.assertEqual(next(o for o in p.operations if o.opcode=='arith.extsi').results[0].typ.element,'i64')

class ConcreteIntegerSemantics(unittest.TestCase):
    def test_integer_cast_agrees_for_values_addresses_and_masks(self):
        from cost_model_ttgir.models.ttgir.abstract_addresses import evaluate
        from cost_model_ttgir.models.ttgir.predicate_estimates import evaluator_estimates

        program = Reader(ir("""
    %range = tt.make_range {start = 0 : i32, end = 8 : i32} : tensor<8xi32, #b>
    %base = tt.splat %n : i32 -> tensor<8xi32, #b>
    %indices = arith.addi %base, %range : tensor<8xi32, #b>
    %narrow = arith.trunci %indices : tensor<8xi32, #b> to tensor<8xi8, #b>
    %offsets = arith.extui %narrow : tensor<8xi8, #b> to tensor<8xi32, #b>
    %limit = arith.constant dense<4> : tensor<8xi32, #b>
    %mask = arith.cmpi ult, %offsets, %limit : tensor<8xi32, #b>
    %pointers = tt.splat %p : !tt.ptr<i32> -> tensor<8x!tt.ptr<i32>, #b>
    %ptr = tt.addptr %pointers, %offsets : tensor<8x!tt.ptr<i32>, #b>, tensor<8xi32, #b>
    tt.return""", blocked(), args='%p: !tt.ptr<i32>, %n: i32')).read()
        program.analysis_policy = dict(DEFAULT_POLICY)
        prepare_dependencies(program)
        ev = Evaluator(program, {'n': 254})
        values = {v.name: v for v in program.values.values()}
        predicate = evaluator_estimates(ev)
        for lane, offset in enumerate((254, 255, 0, 1, 2, 3, 4, 5)):
            coordinate = (lane,)
            self.assertEqual(ev.evaluate(values['%offsets'], coordinate), offset)
            self.assertEqual(evaluate(ev, values['%ptr'], coordinate).offset.known(), offset)
            self.assertEqual(predicate.literal(values['%mask'], coordinate), int(offset < 4))

    def test_signed_unsigned_and_wide_integer_equations(self):
        program = Reader(ir("""
    %one = arith.constant true : i1
    %signed = arith.extsi %one : i1 to i32
    %unsigned = arith.extui %one : i1 to i32
    %narrow = arith.trunci %wide : i64 to i8
    %widen = arith.extsi %narrow : i8 to i64
    %two = arith.constant 2 : i64
    %q = arith.divsi %wide, %two : i64
    %r = arith.remsi %wide, %two : i64
    %uq = arith.divui %wide, %two : i64
    tt.return""", blocked(), args='%wide: i64')).read()
        wide = -(2 ** 54 + 3)
        evaluator = Evaluator(program, {'wide': wide})
        values = {v.name: v for v in program.values.values()}
        expected = {'%signed': -1, '%unsigned': 1, '%widen': -3, '%q': -(2 ** 53 + 1),
                    '%r': -1, '%uq': ((1 << 64) + wide) // 2}
        for name, value in expected.items():
            self.assertEqual(evaluator.evaluate(values[name]), value)

    def test_for_count_is_exact_and_rejects_wraparound(self):
        program = Reader(ir("""
    %start = arith.constant 0 : i64
    %step = arith.constant 1 : i64
    scf.for %i = %start to %n step %step : i64 {
      scf.yield
    }
    %near = arith.constant 125 : i8
    %max = arith.constant 127 : i8
    %skip = arith.constant 3 : i8
    scf.for %j = %near to %max step %skip : i8 {
      scf.yield
    }
    %low = arith.constant -3 : i8
    %high = arith.constant -1 : i8
    %one = arith.constant 1 : i8
    scf.for unsigned %k = %low to %high step %one : i8 {
      scf.yield
    }
    tt.return""", blocked(), args='%n: i64')).read()
        evaluator = Evaluator(program, {'n': 2 ** 53 + 1})
        loops = [op for op in program.operations if op.opcode == 'scf.for']
        self.assertEqual([evaluator.loop_count(op)[0] for op in loops], [2 ** 53 + 1, None, 2])
        self.assertEqual(loops[0].induction.typ.bits, 64)


if __name__=='__main__':unittest.main()

class StaticLoopPredicateHardwareTests(unittest.TestCase):
    def hardware(self,bound='%end',limit=64):
        from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
        from test_ttgir_hardware import PrimitiveFixture
        p,v=CompileVisibleIntegerFactTests().loop(end=bound,limit=limit,body_extra='''      %loaded = hcug.buffer_load %p[%idx], %mask : tensor<8xi32, #b>
      %one = arith.constant dense<1> : tensor<8xi32, #b>
      %positive = arith.select %mask, %loaded, %one : tensor<8xi32, #b>
      hcug.buffer_store %positive, %p[%idx], %mask : tensor<8xi32, #b>
''')
        return HardwareInference(p,PrimitiveFixture(),{'sizes':{'n':64}}),p,v
    def test_full_static_loop_tile_eliminates_oob_address_predication(self):
        h,p,v=self.hardware();op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        self.assertFalse(any(row['primitive']=='v_cndmask_b32' for row in h.plan(op).lookups))
    def test_full_tile_select_is_register_renaming_not_hardware_select(self):
        h,p,v=self.hardware();op=next(o for o in p.operations if o.opcode=='arith.select')
        self.assertEqual(h.plan(op).demand,{})
        self.assertIn('compile-proven',h.plan(op).reason)
    def test_runtime_bound_does_not_eliminate_predicate(self):
        h,p,v=self.hardware(bound='%n');op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        self.assertTrue(any(row['primitive']=='v_cndmask_b32' for row in h.plan(op).lookups))
    def test_incomplete_static_tile_keeps_boundary_predicate(self):
        h,p,v=self.hardware(limit=62);op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        self.assertTrue(any(row['primitive']=='v_cndmask_b32' for row in h.plan(op).lookups))


class IntegerInterpretationBoundaryTests(unittest.TestCase):
    def fact(self,operation,args='%input: i32'):
        program=Reader(ir(operation+'\n    tt.return',blocked(),args=args)).read()
        value=next(v for v in program.values.values() if v.name=='%result')
        return CompilerIntegerFacts(program).get(value)

    def test_unsigned_division_uses_unsigned_dividend(self):
        fact=self.fact("""    %a = arith.constant -1 : i32
    %b = arith.constant 2 : i32
    %result = arith.divui %a, %b : i32""")
        self.assertEqual(fact.exact,2147483647)

    def test_unsigned_remainder_uses_unsigned_dividend(self):
        fact=self.fact("""    %a = arith.constant -1 : i32
    %b = arith.constant 10 : i32
    %result = arith.remui %a, %b : i32""")
        self.assertEqual(fact.exact,5)

    def test_unsigned_shift_uses_bitvector_not_signed_interval(self):
        fact=self.fact("""    %a = arith.constant -8 : i32
    %b = arith.constant 2 : i32
    %result = arith.shrui %a, %b : i32""")
        self.assertEqual(fact.exact,1073741822)

    def test_undefined_shift_cannot_prove_a_value(self):
        fact=self.fact("""    %a = arith.constant 10 : i32
    %b = arith.constant 32 : i32
    %result = arith.shrui %a, %b : i32""")
        self.assertIsNone(fact.exact)

    def test_sign_bit_and_does_not_prove_nonnegative(self):
        fact=self.fact("""    %sign = arith.constant -2147483648 : i32
    %result = arith.andi %input, %sign : i32""")
        self.assertEqual((fact.lower,fact.upper),(-2147483648,0))

    def test_unknown_unsigned_division_has_nonnegative_output_for_divisor_two(self):
        fact=self.fact("""    %two = arith.constant 2 : i32
    %result = arith.divui %input, %two : i32""")
        self.assertEqual((fact.lower,fact.upper),(0,2147483647))

    def test_sign_extension_of_i1_true_is_minus_one(self):
        fact=self.fact("""    %true = arith.constant true : i1
    %result = arith.extsi %true : i1 to i32""")
        self.assertEqual(fact.exact,-1)

    def test_zero_extension_of_negative_literal(self):
        fact=self.fact("""    %minus_one = arith.constant -1 : i8
    %result = arith.extui %minus_one : i8 to i32""")
        self.assertEqual(fact.exact,255)

    def test_unsigned_integer_literal_is_normalized(self):
        fact=self.fact('    %result = arith.constant 4294967295 : i32')
        self.assertEqual(fact.exact,-1)
