import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_ir import Evaluator
from cost_model_ttgir.models.ttgir.ttgir_demand import ElementDemand
from test_ttgir_hardware import PrimitiveFixture,ir,blocked


class StaticComponentDemandTests(unittest.TestCase):
    def long_chain(self,live):
        body=['    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>',
              '    %input = hcug.buffer_load %p[%r] : tensor<64xbf16, #b>']
        previous='%input'
        for index in range(4096):
            name='%v'+str(index)
            body.append('    '+name+' = math.exp2 '+previous+' : tensor<64xbf16, #b>')
            previous=name
        if live:body.append('    hcug.buffer_store '+previous+', %out[%r] : tensor<64xbf16, #b>')
        body.append('    tt.return')
        program=Reader(ir('\n'.join(body),blocked())).read()
        return program,ElementDemand(program,Evaluator(program,symbolic_runtime=True))

    def test_thousands_of_live_ssa_uses_do_not_require_python_recursion(self):
        program,demand=self.long_chain(True)
        source=next(v for v in program.values.values() if v.name=='%input')
        self.assertTrue(demand.needed(source,(17,)))

    def test_thousands_of_dead_ssa_uses_remain_unused(self):
        program,demand=self.long_chain(False)
        source=next(v for v in program.values.values() if v.name=='%input')
        self.assertFalse(demand.needed(source,(17,)))

    def test_use_cycle_keeps_conservative_carried_demand(self):
        program,_=self.long_chain(False)
        first=next(op for op in program.operations if op.opcode=='math.exp2')
        last=next(v for v in program.values.values() if v.name=='%v4095')
        first.operands=[last]
        demand=ElementDemand(program,Evaluator(program,symbolic_runtime=True))
        self.assertTrue(demand.needed(first.results[0],(17,)))

    def text(self,size,runtime=False):
        condition = '%n' if runtime else '%limit'
        scalar = ', %n: i32' if runtime else ''
        body = '''    %r = tt.make_range {start = 0 : i32, end = 512 : i32} : tensor<512xi32, #b>
    %input = hcug.buffer_load %p[%r] : tensor<512xbf16, #b>
    %x = arith.extf %input : tensor<512xbf16, #b> -> tensor<512xf32, #b>
    %exp = math.exp2 %x : tensor<512xf32, #b>
    %limit = arith.constant dense<448> : tensor<512xi32, #b>
'''
        if runtime: body += '    %n0 = tt.splat %n : i32 -> tensor<512xi32, #b>\n'; condition = '%n0'
        body += '''    %mask = arith.cmpi sge, %r, '''+condition+''' : tensor<512xi32, #b>
    %y = arith.select %mask, %exp, %x : tensor<512xf32, #b>
    %z = arith.truncf %y : tensor<512xf32, #b> -> tensor<512xbf16, #b>
    hcug.buffer_store %z, %out[%r] : tensor<512xbf16, #b>
    tt.return'''
        return ir(body,blocked(size),args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %out: !tt.ptr<bf16> {tt.divisibility = 16 : i32}'+scalar)

    def test_static_select_prunes_whole_unused_register_components(self):
        for size,groups in ((8,8),(4,4)):
            p = Reader(self.text(size)).read(); hw = HardwareInference(p,PrimitiveFixture())
            op = next(o for o in p.operations if o.opcode == 'math.exp2'); plan = hw.plan(op)
            self.assertEqual(plan.lookups[0]['inferred_instructions_per_wave'],groups)
            # Full output conversion is still demanded for all 512 elements.
            trunc = next(o for o in p.operations if o.opcode == 'arith.truncf')
            self.assertEqual(hw.plan(trunc).lookups[0]['inferred_instructions_per_wave'],8)

    def test_runtime_instance_value_does_not_enable_compiler_dce(self):
        p = Reader(self.text(4,runtime=True)).read(); hw = HardwareInference(p,PrimitiveFixture(),{'sizes':{'n':448}})
        op = next(o for o in p.operations if o.opcode == 'math.exp2')
        self.assertEqual(hw.plan(op).lookups[0]['inferred_instructions_per_wave'],8)

    def test_unused_pure_computation_has_no_instructions(self):
        p = Reader(self.text(4).replace('    %mask =','    %unused = math.log2 %x : tensor<512xf32, #b>\n    %mask =')).read()
        hw = HardwareInference(p,PrimitiveFixture()); op = next(o for o in p.operations if o.opcode == 'math.log2')
        self.assertEqual(hw.plan(op).demand,{})

    def test_reshape_and_split_route_element_demand(self):
        p = Reader(self.text(4).replace('    %exp = math.exp2 %x : tensor<512xf32, #b>', '''    %view = tt.reshape %x : tensor<512xf32, #b> -> tensor<256x2xf32, #ttg.blocked<{sizePerThread = [2,2], threadsPerWarp = [64,1], warpsPerCTA = [1,1], order = [1,0]}>>
    %a, %b0 = tt.split %view : tensor<256x2xf32, #ttg.blocked<{sizePerThread = [2,2], threadsPerWarp = [64,1], warpsPerCTA = [1,1], order = [1,0]}>> -> tensor<256xf32, #ttg.slice<{dim = 1, parent = #ttg.blocked<{sizePerThread = [2,2], threadsPerWarp = [64,1], warpsPerCTA = [1,1], order = [1,0]}>}>>
    %exp = math.exp2 %x : tensor<512xf32, #b>''')).read()
        hw = HardwareInference(p,PrimitiveFixture()); split = next(o for o in p.operations if o.opcode == 'tt.split')
        # Unused split outputs do not manufacture demand for the source view.
        self.assertFalse(hw.demand.needed(split.results[0],(0,)))
        self.assertFalse(hw.demand.needed(split.results[1],(0,)))

    def test_uniform_integer_scalar_has_scalar_resource(self):
        p = Reader(ir('''    %c = arith.constant 128 : i32
    %pid = tt.get_program_id x : i32
    %n0 = arith.divsi %pid, %c : i32
    %ptr = tt.addptr %out, %n0 : !tt.ptr<bf16>, i32
    %x = arith.constant 1.0 : bf16
    tt.store %ptr, %x : !tt.ptr<bf16>
    tt.return''',blocked())).read()
        hw = HardwareInference(p,PrimitiveFixture()); op = next(o for o in p.operations if o.opcode == 'arith.divsi')
        self.assertEqual(hw.plan(op).lookups[0]['kind'],'salu')


if __name__ == '__main__': unittest.main()

class ReductionLoweringPolicyTests(unittest.TestCase):
    def reduction(self,s=1,layout=None,extent=512):
        body='''    %x = arith.constant dense<1.0> : tensor<'''+str(extent)+'''xf32, #b>
    %y = "tt.reduce"(%x) <{axis = 0 : i32}> ({
    ^bb0(%a: f32, %b0: f32):
      %r = arith.addf %a, %b0 : f32
      tt.reduce.return %r : f32
    }) : (tensor<'''+str(extent)+'''xf32, #b>) -> f32
    %z = arith.truncf %y : f32 -> bf16
    tt.store %out, %z : !tt.ptr<bf16>
    tt.return'''
        p=Reader(ir(body,layout or blocked(s))).read(); hw=HardwareInference(p,PrimitiveFixture())
        return hw.plan(next(o for o in p.operations if o.opcode=='tt.reduce'))

    def test_xor_high_bits_use_lgkm_not_dpp(self):
        # A partial reduction whose active axis starts at physical lane bit
        # 1 exercises XOR16/32. A full 64-lane single combiner now follows
        # TargetInfo::warpReduce's DPP fast path, not generic shuffleXor.
        layout='#b = #ttg.linear<{register = [], lane = [[0],[1],[2],[4],[8],[16]], warp = [], block = []}>'
        plan=self.reduction(layout=layout,extent=32)
        keys=[row['primitive'] for row in plan.lookups]
        self.assertIn('ds_bpermute_b32',keys)
        self.assertIn('ds_swizzle_b32',keys)
        self.assertIn('v_mov_b32_dpp',keys)

    def test_register_reduction_has_linear_accumulator_recurrence(self):
        plan=self.reduction(s=8,extent=512)
        first=plan.lookups[0]
        self.assertEqual(first['inferred_instructions_per_wave'],7)
        self.assertIn('serial recurrence',first['notes'])
        # Seven dependent adds must not be charged as a three-level tree.
        self.assertGreaterEqual(plan.latency,7*first['price']['latency'])

class BufferPredicationTests(unittest.TestCase):
    def masked(self,size,mask):
        body='''    %r = tt.make_range {start = 0 : i32, end = 512 : i32} : tensor<512xi32, #b>
    %bound = arith.constant dense<448> : tensor<512xi32, #b>
    %m = arith.cmpi sge, %r, %bound : tensor<512xi32, #b>
    %x = hcug.buffer_load %p[%r]'''+(', %m' if mask else '')+''' : tensor<512xbf16, #b>
    hcug.buffer_store %x, %out[%r] : tensor<512xbf16, #b>
    tt.return'''
        p=Reader(ir(body,blocked(size))).read();hw=HardwareInference(p,PrimitiveFixture())
        return hw.plan(next(op for op in p.operations if op.opcode=='hcug.buffer_load'))

    def test_masked_buffer_requests_have_oob_offset_select(self):
        for size in (4,8):
            plan=self.masked(size,True)
            selects=[row for row in plan.lookups if row['primitive']=='v_cndmask_b32']
            self.assertTrue(selects)
            self.assertEqual(len(selects),sum(row['kind']=='vmem_load' for row in plan.lookups))

    def test_unmasked_buffer_has_no_synthetic_predicate_work(self):
        plan=self.masked(4,False)
        self.assertNotIn('v_cndmask_b32',[row['primitive'] for row in plan.lookups])
