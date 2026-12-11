import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader, Evaluator, parse_type, IRType, Pointer, known


LAYOUT = '#b = #ttg.blocked<{sizePerThread = [2], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>'

def program(body,args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %n: i32'):
    return Reader(LAYOUT+'\nmodule attributes {"ttg.num-warps" = 1 : i32, "ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"} {\n  tt.func public @test('+args+') {\n'+body+'\n  }\n}\n').read()


class TTGIRReaderTests(unittest.TestCase):
    def test_nested_type(self):
        t = parse_type('tensor<16x32x!tt.ptr<bf16, 3>, #ttg.slice<{dim = 0, parent = #b}>>')
        self.assertEqual(t.shape,(16,32)); self.assertEqual(t.bits,64)
        self.assertEqual(t.pointee,'bf16'); self.assertEqual(t.loaded().bits,16)

    def test_shared_type_spelling_resolves_module_local_layout(self):
        first = program('    tt.return', args='%x: tensor<128xi32, #b>')
        second = Reader(first.text.replace('sizePerThread = [2]', 'sizePerThread = [1]')).read()
        typ = first.arguments[0].typ
        self.assertIs(typ, second.arguments[0].typ)
        self.assertEqual(first.layouts.linear(typ.shape, typ.layout).apply(lane=1), (2,))
        self.assertEqual(second.layouts.linear(typ.shape, typ.layout).apply(lane=1), (1,))

    def test_tensor_addresses_and_mask(self):
        p = program('''    %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #b>
    %n0 = tt.splat %n : i32 -> tensor<128xi32, #b>
    %mask = arith.cmpi slt, %r, %n0 : tensor<128xi32, #b>
    %p0 = tt.splat %p : !tt.ptr<bf16> -> tensor<128x!tt.ptr<bf16>, #b>
    %addr = tt.addptr %p0, %r : tensor<128x!tt.ptr<bf16>, #b>, tensor<128xi32, #b>
    %x = tt.load %addr, %mask : tensor<128x!tt.ptr<bf16>, #b>
    tt.return''')
        e = Evaluator(p,{'n':63}); nodes = {v.name:v for v in p.values.values()}
        self.assertEqual(e.evaluate(nodes['%mask'],(62,)),1)
        self.assertEqual(e.evaluate(nodes['%mask'],(63,)),0)
        pointer = e.evaluate(nodes['%addr'],(5,)); self.assertIsInstance(pointer,Pointer)
        self.assertEqual(pointer.offset.known(),5)
        self.assertEqual(nodes['%x'].typ.element,'bf16')
        self.assertEqual(e.evaluate(nodes['%x'],(5,)),e.evaluate(nodes['%x'],(5,)))

    def test_loaded_index_equality_and_affine_offsets(self):
        p = program('''    %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #b>
    %i = hcug.buffer_load %index[%r] : tensor<128xi32, #b>
    %c = arith.constant dense<4> : tensor<128xi32, #b>
    %m = arith.muli %i, %c : tensor<128xi32, #b>
    %o = arith.addi %m, %r : tensor<128xi32, #b>
    tt.return''','%index: !tt.ptr<i32>')
        e = Evaluator(p); values = {v.name:v for v in p.values.values()}
        x = e.evaluate(values['%o'],(5,)); self.assertEqual(x.const,5)
        self.assertEqual(x.terms[0][1],4)
        self.assertNotEqual(e.evaluate(values['%i'],(5,)),e.evaluate(values['%i'],(6,)))

    def test_nested_region_shadowing(self):
        p = program('''    %c0 = arith.constant 0 : i32
    %c1 = arith.constant 1 : i32
    %c4 = arith.constant 4 : i32
    %x = scf.for %iv = %c0 to %c4 step %c1 iter_args(%acc = %c0) -> (i32) {
      %0 = arith.addi %acc, %iv : i32
      scf.yield %0 : i32
    }
    %0 = arith.addi %x, %c1 : i32
    tt.return''')
        loop = next(o for o in p.operations if o.opcode == 'scf.for')
        self.assertEqual(Evaluator(p).loop_count(loop)[0],4)
        inner = loop.regions[0].operations[0].results[0]
        outer = p.root.operations[-2].results[0]
        self.assertEqual(inner.name,outer.name); self.assertNotEqual(inner.uid,outer.uid)
        self.assertIs(p.root.operations[-2].operands[0],loop.results[0])

    def test_reduce_closing_line_type(self):
        p = program('''    %x = arith.constant dense<1.0> : tensor<128xf32, #b>
    %s = "tt.reduce"(%x) <{axis = 0 : i32}> ({
    ^bb0(%a: f32, %b0: f32):
      %r = arith.addf %a, %b0 : f32
      tt.reduce.return %r : f32
    }) : (tensor<128xf32, #b>) -> f32
    tt.return''')
        op = next(o for o in p.operations if o.opcode == 'tt.reduce')
        self.assertEqual(op.results[0].typ,IRType((),'f32'))
        self.assertEqual(len(op.regions[0].arguments),2)
        self.assertEqual(op.attrs['axis'],0)

    def test_tuple_region_results_keep_scalar_and_tensor_positions(self):
        p = program('''    %b0 = arith.constant true : i1
    %x:2 = scf.if %b0 -> (i32, tensor<128xf32, #b>) {
      %a = arith.constant 1 : i32
      %t = arith.constant dense<1.0> : tensor<128xf32, #b>
      scf.yield %a, %t : i32, tensor<128xf32, #b>
    } else {
      %a = arith.constant 2 : i32
      %t = arith.constant dense<2.0> : tensor<128xf32, #b>
      scf.yield %a, %t : i32, tensor<128xf32, #b>
    }
    %r = arith.addi %x#0, %x#0 : i32
    tt.return''')
        op = next(o for o in p.operations if o.opcode == 'scf.if')
        self.assertEqual([v.typ.element for v in op.results],['i32','f32'])
        self.assertEqual(op.results[1].typ.shape,(128,)); self.assertEqual(len(op.regions),2)
        self.assertIs(p.root.operations[-2].operands[0],op.results[0])

    def test_reshape_coordinates_not_register_order(self):
        p = program('''    %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #b>
    %t = tt.reshape %r : tensor<128xi32, #b> -> tensor<32x4xi32, #ttg.blocked<{sizePerThread = [1,2], threadsPerWarp = [32,2], warpsPerCTA = [1,1], order = [1,0]}>>
    tt.return''')
        self.assertEqual(Evaluator(p).evaluate(p.root.operations[1].results[0],(7,2)),30)

    def test_nested_scf_attributes_with_quoted_delimiters(self):
        from cost_model_ttgir.models.ttgir.ttgir_ir import UnsupportedSyntax

        text = """    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    scf.for %i = %zero to %n step %one : i32 {
      scf.for %j = %zero to %n step %one : i32 {
        scf.yield
      } {cfg = {label = "slot }, [", stages = array<i32: 1, 2>}} loc("inner")
      scf.yield
    } {tt.num_stages = 4 : i32, tt.disallow_acc_multi_buffer} loc(fused["outer", "scope"])
    tt.return"""
        ir = program(text)
        outer, inner = [op for op in ir.operations if op.opcode == 'scf.for']
        self.assertEqual(outer.attrs['tt.num_stages'], 4)
        self.assertIs(outer.attrs['tt.disallow_acc_multi_buffer'], True)
        self.assertEqual(inner.attrs['cfg'], '{label = "slot }, [", stages = array<i32: 1, 2>}')
        self.assertEqual(Evaluator(ir, {'n': 8}).loop_count(outer)[0], 8)
        with self.assertRaisesRegex(UnsupportedSyntax, r'TTGIR line \d+: unread end of scf.for'):
            program(text.replace('loc("inner")', 'loc("inner") bad'))
        with self.assertRaisesRegex(UnsupportedSyntax, r'TTGIR line \d+: invalid scf.for trailer'):
            program(text.replace('stages = array<i32: 1, 2>}}', 'stages = array<i32: 1, 2>}'))

    def test_symbolic_loop_not_filename_binding(self):
        p = program('''    %c0 = arith.constant 0 : i32
    %c1 = arith.constant 1 : i32
    scf.for %iv = %c0 to %n step %c1 : i32 {
      scf.yield
    }
    tt.return''')
        loop = next(o for o in p.operations if o.opcode == 'scf.for')
        self.assertIsNone(Evaluator(p).loop_count(loop)[0])
        self.assertEqual(Evaluator(p,{'n':9}).loop_count(loop)[0],9)

    def test_unknown_runtime_predicate_remains_unknown(self):
        p = program('''    %c0 = arith.constant 0 : i32
    %pred = arith.cmpi sgt, %n, %c0 : i32
    tt.return''')
        self.assertIsNone(known(Evaluator(p).evaluate(p.root.operations[1].results[0])))

    def test_module_configuration_from_ir(self):
        p = program('    tt.return')
        self.assertEqual((p.warps,p.wave_size,p.target),(1,64,'hip:gfx936'))

    def test_semantic_key_ignores_ssa_and_function_names(self):
        p = program('''    %c = arith.constant 1 : i32
    %a = arith.addi %n, %c : i32
    tt.return''')
        q = Reader(p.text.replace('@test','@not_a_winner').replace('%c','%constant').replace('%a','%foo')).read()
        self.assertEqual(p.semantic_key(),q.semantic_key())


if __name__ == '__main__': unittest.main()

class RegionResultEvaluationTests(unittest.TestCase):
    def sample(self):
        return program('''    %zero = arith.constant 0 : i32
    %two = arith.constant 2 : i32
    %four = arith.constant 4 : i32
    %pred = arith.cmpi sgt, %n, %zero : i32
    %out:2 = scf.if %pred -> (i32, i32) {
      scf.yield %two, %four : i32, i32
    } else {
      scf.yield %four, %four : i32, i32
    }
    tt.return''')
    def test_known_branch_returns_yielded_values(self):
        p=self.sample();op=next(o for o in p.operations if o.opcode=='scf.if')
        self.assertEqual(Evaluator(p,{'n':1}).evaluate(op.results[0]),2)
        self.assertEqual(Evaluator(p,{'n':0}).evaluate(op.results[0]),4)
        self.assertEqual(Evaluator(p,{'n':1}).evaluate(op.results[1]),4)
    def test_unknown_branch_preserves_identical_yield_fact(self):
        p=self.sample();op=next(o for o in p.operations if o.opcode=='scf.if')
        self.assertIsNone(known(Evaluator(p).evaluate(op.results[0])))
        self.assertEqual(Evaluator(p).evaluate(op.results[1]),4)
    def test_runtime_dimensions_not_folded_in_symbolic_mode(self):
        p=self.sample();op=next(o for o in p.operations if o.opcode=='scf.if')
        self.assertIsNone(known(Evaluator(p,{'n':1},symbolic_runtime=True).evaluate(op.results[0])))

class MaskedLoadValueTests(unittest.TestCase):
    def test_inactive_buffer_components_use_explicit_other(self):
        p=program('''    %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #b>
    %limit = arith.constant dense<64> : tensor<128xi32, #b>
    %mask = arith.cmpi slt, %r, %limit : tensor<128xi32, #b>
    %other = arith.constant dense<7> : tensor<128xbf16, #b>
    %x = hcug.buffer_load %p[%r], %mask, %other : tensor<128xbf16, #b>
    tt.return''')
        v=next(o for o in p.operations if o.opcode=='hcug.buffer_load').results[0];e=Evaluator(p,symbolic_runtime=True)
        self.assertEqual(e.evaluate(v,(100,)),7)
        self.assertIsNone(known(e.evaluate(v,(10,))))
    def test_inactive_pointer_load_defaults_to_zero(self):
        p=program('''    %false = arith.constant false : i1
    %x = tt.load %p, %false : !tt.ptr<bf16>
    tt.return''')
        v=next(o for o in p.operations if o.opcode=='tt.load').results[0]
        self.assertEqual(Evaluator(p).evaluate(v),0)
    def test_runtime_mask_is_not_a_constant_for_symbolic_inference(self):
        p=program('''    %zero = arith.constant 0 : i32
    %mask = arith.cmpi sgt, %n, %zero : i32
    %x = tt.load %p, %mask : !tt.ptr<bf16>
    tt.return''')
        v=next(o for o in p.operations if o.opcode=='tt.load').results[0]
        self.assertEqual(Evaluator(p,{'n':0}).evaluate(v),0)
        self.assertIsNone(known(Evaluator(p,{'n':0},symbolic_runtime=True).evaluate(v)))


class RoundingModeVisibilityTests(unittest.TestCase):
    def test_rounding_modes_are_preserved_in_the_semantic_identity(self):
        from test_ttgir_hardware import ir,blocked
        body="""    %x = arith.constant dense<1.0> : tensor<256xf32, #b>
    %q = tt.fp_to_fp %x, rounding = rtne : tensor<256xf32, #b> -> tensor<256xf8E4M3FN, #b>
    tt.return"""
        a=Reader(ir(body,blocked())).read();b=Reader(ir(body.replace('rtne','rtz'),blocked())).read()
        self.assertEqual(next(o for o in a.operations if o.opcode=='tt.fp_to_fp').attrs['rounding'],'rtne')
        self.assertNotEqual(a.semantic_key(),b.semantic_key())
