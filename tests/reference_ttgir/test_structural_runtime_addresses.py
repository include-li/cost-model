"""Structural facts/prior boundaries, independent of operator timings."""
import unittest
from dataclasses import asdict
from unittest import mock

from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader, Pointer,Evaluator
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.runtime_facts import SSAValueBinding
from cost_model_ttgir.models.ttgir.abstract_addresses import evaluate,AddressAnalysis
from cost_model_ttgir.models.ttgir.runtime_geometry import memory_key, memory_prior, PriorSignature
from cost_model_ttgir.models.ttgir.runtime_estimates import coordinate_axes
from cost_model_ttgir.models.ttgir.predicate_estimates import compile_literal
from cost_model_ttgir.models.ttgir.expression_reuse import logical_fact_key,LogicalFacts,pure_compile_graph,share_compile_analysis
from test_ttgir_hardware import ir, blocked, PrimitiveFixture
from cost_model_ttgir.execution import execution_scope,mechanism_facts


BODY = '''    %data = tt.load %flag : !tt.ptr<i32>
    %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #b>
    %broadcast = tt.splat %data : i32 -> tensor<128xi32, #b>
    %scale = arith.constant dense<32> : tensor<128xi32, #b>
    %scaled = arith.muli %broadcast, %scale : tensor<128xi32, #b>
    %offset = arith.addi %scaled, %r : tensor<128xi32, #b>
    %base = tt.splat %p : !tt.ptr<i32> -> tensor<128x!tt.ptr<i32>, #b>
    %pointer = tt.addptr %base, %offset : tensor<128x!tt.ptr<i32>, #b>, tensor<128xi32, #b>
    %result = tt.load %pointer : tensor<128x!tt.ptr<i32>, #b>
    tt.store %pointer, %result : tensor<128x!tt.ptr<i32>, #b>
    tt.return'''


def hardware(body=BODY):
    p = Reader(ir(body, blocked(2), args='%p: !tt.ptr<i32> {tt.divisibility = 16 : i32}, %flag: !tt.ptr<i32>, %n: i32')).read()
    p.analysis_policy = dict(DEFAULT_POLICY)
    h = HardwareInference(p, PrimitiveFixture(), {'sizes': {'n': 8}})
    h.mechanism_facts = {}
    return h


def named(h, name):
    return next(v for v in h.p.values.values() if v.name == '%' + name)


class StructuralAddresses(unittest.TestCase):
    def test_symbolic_narrowing_keeps_only_aligned_within_group_lanes(self):
        body = """    %payload = tt.load %flag : !tt.ptr<i32>
    %wide = arith.extsi %payload : i32 to i64
    %multiple = arith.constant 16 : i64
    %base = arith.muli %wide, %multiple : i64
    %indices = tt.make_range {start = 0 : i32, end = 32 : i32} : tensor<32xi32, #b>
    %range = arith.extsi %indices : tensor<32xi32, #b> to tensor<32xi64, #b>
    %start = tt.splat %base : i64 -> tensor<32xi64, #b>
    %offset = arith.addi %start, %range : tensor<32xi64, #b>
    %narrow = arith.trunci %offset : tensor<32xi64, #b> to tensor<32xi8, #b>
    tt.return"""
        hw = hardware(body)
        narrow = named(hw, 'narrow')
        first, last, next_group = [evaluate(hw.eval, narrow, (i,)) for i in (0, 15, 16)]
        self.assertEqual(last.plus(first.times(-1)).known(), 15)
        self.assertIsNone(next_group.plus(first.times(-1)).known())

    def conversion_hardware(self,calibration=None,element='i32',extra=False):
        layouts=blocked(1,4)+'\n'+blocked(4,4).replace('#b =','#d =',1)
        body=('    %unused = arith.constant 7 : i32\n' if extra else '')+'''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %data = hcug.buffer_load %p[%r] : tensor<256xELEMENT, #b>
    %converted = ttg.convert_layout %data : tensor<256xELEMENT, #b> -> tensor<256xELEMENT, #d>
    %again = ttg.convert_layout %data : tensor<256xELEMENT, #b> -> tensor<256xELEMENT, #d>
    tt.return'''
        p=Reader(ir(body.replace('ELEMENT',element),layouts,warps=4,args='%p: !tt.ptr<'+element+'>')).read()
        p.analysis_policy=dict(DEFAULT_POLICY);h=HardwareInference(p,calibration or PrimitiveFixture());h.mechanism_facts={}
        return h

    def test_conversion_mechanism_reuses_types_across_distinct_ssa_ops(self):
        h=self.conversion_hardware();first=h.plan(named(h,'converted').producer)
        with mock.patch.object(h,'conversion',side_effect=AssertionError('equivalent conversion repriced')):
            second=h.plan(named(h,'again').producer)
        self.assertEqual(asdict(first),asdict(second))
        second.demand['LGKM']=-1;self.assertNotEqual(first.demand,second.demand)

    def test_request_conversion_cache_crosses_program_ids_but_not_requests(self):
        cal=PrimitiveFixture();first_h=self.conversion_hardware(cal);second_h=self.conversion_hardware(cal,extra=True)
        self.assertNotEqual(named(first_h,'converted').uid,named(second_h,'converted').uid)
        with execution_scope('fast'):
            first=first_h.plan(named(first_h,'converted').producer)
            with mock.patch.object(second_h,'conversion',side_effect=AssertionError('same physical mechanism rebuilt')):
                second=second_h.plan(named(second_h,'converted').producer)
            self.assertEqual(asdict(first),asdict(second));self.assertTrue(mechanism_facts())
        self.assertIsNone(mechanism_facts())
        third=self.conversion_hardware(cal,extra=True)
        with execution_scope('evidence'),mock.patch.object(third,'conversion',wraps=third.conversion) as build:
            third.plan(named(third,'converted').producer)
            self.assertEqual(build.call_count,1)

    def test_physical_cache_pins_dtype_and_calibration_owner(self):
        first=self.conversion_hardware();different_type=self.conversion_hardware(first.cal,element='i16')
        different_calibration=self.conversion_hardware()
        with execution_scope('fast'):
            first.plan(named(first,'converted').producer)
            for h in (different_type,different_calibration):
                with mock.patch.object(h,'conversion',wraps=h.conversion) as build:
                    h.plan(named(h,'converted').producer);self.assertEqual(build.call_count,1)

    def test_narrow_conversion_uses_store_b16_and_load_u16(self):
        h=self.conversion_hardware(element='i16');plan=h.plan(named(h,'converted').producer)
        self.assertFalse(plan.unknown)
        keys={row['primitive'] for row in plan.lookups}
        self.assertIn('ds_write_b16',keys);self.assertIn('ds_read_u16',keys)
        self.assertNotIn('ds_write_u16',keys)

    def test_scoped_loop_arguments_with_equal_names_are_distinct_unknowns(self):
        body='''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %two = arith.constant 2 : i32
    %first = scf.for %i = %zero to %two step %one iter_args(%acc = %zero) -> (i32) : i32 {
      %next = arith.addi %acc, %one : i32
      scf.yield %next : i32
    }
    %second = scf.for %i = %zero to %two step %one iter_args(%acc = %one) -> (i32) : i32 {
      %next = arith.addi %acc, %one : i32
      scf.yield %next : i32
    }
    tt.return'''
        p=Reader(ir(body,blocked())).read();p.analysis_policy=dict(DEFAULT_POLICY)
        loops=[op for op in p.operations if op.opcode=='scf.for'];e=Evaluator(p,symbolic_runtime=True)
        first=e.evaluate(loops[0].loop_arguments[0]);second=e.evaluate(loops[1].loop_arguments[0])
        self.assertNotEqual(first,second);self.assertIsNone(first.known());self.assertIsNone(second.known())

    def test_loop_compile_proofs_are_shared_while_runtime_frames_stay_distinct(self):
        body=BODY.replace('    tt.return','''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    scf.for %i = %zero to %n step %one : i32 {
      scf.yield
    }
    %pid = tt.get_program_id x : i32
    tt.return''')
        h=hardware(body);self.assertTrue(share_compile_analysis(h.p))
        h.compiler_component_groups(named(h,'broadcast'))
        second=HardwareInference(h.p,PrimitiveFixture(),{'sizes':{'n':24}},pid=(2,0,0),grid=(3,))
        self.assertIs(h.symbolic,second.symbolic);self.assertIs(h.component_group_cache,second.component_group_cache)
        self.assertIsNot(h.eval,second.eval)
        self.assertEqual(h.eval.evaluate(named(h,'pid')),0);self.assertEqual(second.eval.evaluate(named(h,'pid')),2)
        self.assertIsNone(second.symbolic.evaluate(named(h,'pid')).known())

    def test_invalid_pure_cycle_is_not_admitted_for_compile_reuse(self):
        p=Reader(ir(BODY,blocked(2),args='%p: !tt.ptr<i32>, %flag: !tt.ptr<i32>, %n: i32')).read()
        values={v.name:v for v in p.values.values()}
        values['%scaled'].producer.operands[0]=values['%offset']
        p.analysis_policy=dict(DEFAULT_POLICY)
        self.assertFalse(pure_compile_graph(p));self.assertFalse(share_compile_analysis(p))

    def test_scalar_payload_broadcast_has_an_exact_coordinate_constancy_proof(self):
        h=hardware()
        with mock.patch.object(h.symbolic,'evaluate',side_effect=AssertionError('uniformity must not read a scalar payload')):
            self.assertEqual(h.compiler_component_groups(named(h,'broadcast')),1)

    def test_row_payload_broadcast_register_classes_need_only_representatives(self):
        layouts='''#b = #ttg.blocked<{sizePerThread = [1, 4], threadsPerWarp = [64, 1], warpsPerCTA = [1, 1], order = [1, 0]}>
#row = #ttg.slice<{dim = 1, parent = #b}>'''
        body='''    %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #row>
    %base = tt.splat %p : !tt.ptr<i32> -> tensor<128x!tt.ptr<i32>, #row>
    %ptr = tt.addptr %base, %r : tensor<128x!tt.ptr<i32>, #row>, tensor<128xi32, #row>
    %data = tt.load %ptr : tensor<128x!tt.ptr<i32>, #row>
    %expanded = tt.expand_dims %data {axis = 1 : i32} : tensor<128xi32, #row> -> tensor<128x1xi32, #b>
    %broadcast = tt.broadcast %expanded : tensor<128x1xi32, #b> -> tensor<128x4xi32, #b>
    tt.return'''
        p=Reader(ir(body,layouts,args='%p: !tt.ptr<i32>')).read();p.analysis_policy=dict(DEFAULT_POLICY)
        h=HardwareInference(p,PrimitiveFixture());value=named(h,'broadcast');calls=[];original=AddressAnalysis.evaluate
        def evaluate_node(owner,source,c=()):
            if source.uid==value.uid:calls.append(c)
            return original(owner,source,c)
        with mock.patch.object(AddressAnalysis,'evaluate',new=evaluate_node):
            self.assertEqual(h.compiler_component_groups(value),2)
        self.assertEqual(len(calls),2)

    def test_poison_has_no_emitted_instruction_and_is_not_a_numeric_zero(self):
        h=hardware('''    %poison = ub.poison : i32
    tt.return''')
        value=named(h,'poison');plan=h.plan(value.producer)
        self.assertFalse(plan.unknown);self.assertFalse(plan.demand)
        self.assertIsNone(h.eval.evaluate(value).known())

    def test_known_if_result_does_not_inherit_unknown_dead_arm(self):
        h=hardware('''    %true = arith.constant true : i1
    %known = arith.constant 32 : i32
    %data = tt.load %flag : !tt.ptr<i32>
    %result = scf.if %true -> (i32) {
      scf.yield %known : i32
    } else {
      scf.yield %data : i32
    }
    tt.return''')
        self.assertEqual(compile_literal(h.symbolic,named(h,'result')),32)

    def test_coordinate_cache_eviction_retains_uniform_payload_class(self):
        h=hardware();data=named(h,'data');pointer=named(h,'pointer');calls=[]
        original=AddressAnalysis._compile
        def compile_node(owner,value):
            compute=original(owner,value)
            if value.uid!=data.uid:return compute
            def uniform(c):calls.append(c);return compute(c)
            return uniform
        with mock.patch('cost_model_ttgir.models.ttgir.abstract_addresses.MAX_COORDINATES',8),mock.patch.object(AddressAnalysis,'_compile',new=compile_node):
            for lane in range(128):evaluate(h.eval,pointer,(lane,))
        self.assertEqual(len(calls),1)

    def test_nonlinear_unavailable_bin_does_not_build_its_numeric_producers(self):
        body=BODY.replace('    %offset =', '''    %shift = arith.constant dense<5> : tensor<128xi32, #b>
    %bin = arith.shrui %scaled, %shift : tensor<128xi32, #b>
    %offset =''')
        h=hardware(body);value=named(h,'bin');forbidden={named(h,'scaled').uid,named(h,'data').uid}
        original=AddressAnalysis.node
        def node(owner,source):
            if source.uid in forbidden:raise AssertionError('nonlinear bin expanded unavailable producers')
            return original(owner,source)
        # This bin's source has five proved zero low bits, so a quotient
        # identity is legitimate. A non-power divisor exercises the data cut.
        value.producer.opcode='arith.divui'
        value.producer.operands[1].producer.attrs['literal']='dense<7>'
        with mock.patch.object(AddressAnalysis,'node',new=node):
            result=evaluate(h.eval,value,(19,))
        self.assertIsNone(result.known())

    def test_integer_proof_variation_is_separate_from_payload_variation(self):
        body='''    %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #b>
    %base = tt.splat %flag : !tt.ptr<i32> -> tensor<128x!tt.ptr<i32>, #b>
    %pointer = tt.addptr %base, %r : tensor<128x!tt.ptr<i32>, #b>, tensor<128xi32, #b>
    %data = tt.load %pointer : tensor<128x!tt.ptr<i32>, #b>
    %mask = arith.constant dense<31> : tensor<128xi32, #b>
    %bin = arith.andi %data, %mask : tensor<128xi32, #b>
    tt.return'''
        h=hardware(body);value=named(h,'bin');facts=h.eval.compile_facts
        self.assertEqual(coordinate_axes(value,h.p),frozenset({0}))
        self.assertEqual(facts.fact_axes(value),frozenset())
        for lane in (0,1,63,127):
            fact=facts.get(value,(lane,));self.assertEqual((fact.lower,fact.upper),(0,31))
            self.assertEqual(facts.get(named(h,'r'),(lane,)).exact,lane)

    def test_unavailable_predicate_is_not_a_compile_constant(self):
        body=BODY.replace('    %result =', '''    %zero = arith.constant dense<0> : tensor<128xi32, #b>
    %one = arith.constant dense<1> : tensor<128xi32, #b>
    %predicate = arith.cmpi ne, %broadcast, %zero : tensor<128xi32, #b>
    %selected = arith.select %predicate, %one, %zero : tensor<128xi1, #b>, tensor<128xi32, #b>
    %result =''')
        h=hardware(body)
        self.assertIsNone(compile_literal(h.symbolic,named(h,'selected'),(7,)))

    def test_known_runtime_zero_is_retained_without_compiler_specialization(self):
        body=BODY.replace('%scale = arith.constant dense<32> : tensor<128xi32, #b>',
                          '%scale = tt.splat %n : i32 -> tensor<128xi32, #b>')
        h=hardware(body);h.eval.sizes['n']=0
        self.assertEqual(evaluate(h.eval,named(h,'pointer'),(45,)).offset.known(),45)
        self.assertTrue(h.plan(named(h,'scaled').producer).demand)

    def test_layouts_share_only_logical_facts_and_keep_distinct_memory_widths(self):
        programs=[Reader(ir(BODY,blocked(size),args='%p: !tt.ptr<i32> {tt.divisibility = 16 : i32}, %flag: !tt.ptr<i32>, %n: i32')).read() for size in (1,2)]
        self.assertEqual(logical_fact_key(programs[0]),logical_fact_key(programs[1]))
        family=LogicalFacts();widths=[]
        for program in programs:
            program.analysis_policy=dict(DEFAULT_POLICY);program.logical_facts=family
            h=HardwareInference(program,PrimitiveFixture());h.plan(named(h,'scaled').producer)
            self.assertIs(h.eval.compile_facts.cache,family.integer)
            self.assertIs(h.demand.cache,family.demand)
            widths.append(h.plan(named(h,'result').producer).geometry[0]['width'])
        self.assertEqual(widths,[4,8])
        changed=Reader(ir(BODY.replace('dense<32>','dense<64>'),blocked(1),args='%p: !tt.ptr<i32> {tt.divisibility = 16 : i32}, %flag: !tt.ptr<i32>, %n: i32')).read()
        self.assertNotEqual(logical_fact_key(programs[0]),logical_fact_key(changed))

    def test_aligned_uniform_runtime_address_shift_rebinds_absolute_geometry(self):
        body=BODY.replace('%scaled, %r','%scaled, %extra').replace('    %offset =',
            '    %extra = tt.splat %n : i32 -> tensor<128xi32, #b>\n    %offset =')
        h=hardware(body);op=named(h,'result').producer
        first_key,first_origin=memory_prior(h,op);first=h.plan(op)
        h.eval.sizes['n']=24
        second_key,second_origin=memory_prior(h,op)
        self.assertEqual(first_key,second_key);self.assertEqual(second_origin-first_origin,64)
        with mock.patch.object(h,'_plan',side_effect=AssertionError('aligned prior repriced')):second=h.plan(op)
        self.assertEqual(first.demand,second.demand)
        self.assertEqual(second.geometry[0]['waves'][0]['offset_min']-first.geometry[0]['waves'][0]['offset_min'],64)

    def test_two_dimensional_broadcast_keeps_row_and_column_offsets(self):
        layouts='''#b = #ttg.blocked<{sizePerThread = [1, 2], threadsPerWarp = [16, 4], warpsPerCTA = [1, 1], order = [1, 0]}>
#row = #ttg.slice<{dim = 1, parent = #b}>
#col = #ttg.slice<{dim = 0, parent = #b}>'''
        body='''    %row = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #row>
    %col = tt.make_range {start = 0 : i32, end = 4 : i32} : tensor<4xi32, #col>
    %rows = tt.expand_dims %row {axis = 1 : i32} : tensor<128xi32, #row> -> tensor<128x1xi32, #b>
    %cols = tt.expand_dims %col {axis = 0 : i32} : tensor<4xi32, #col> -> tensor<1x4xi32, #b>
    %rr = tt.broadcast %rows : tensor<128x1xi32, #b> -> tensor<128x4xi32, #b>
    %cc = tt.broadcast %cols : tensor<1x4xi32, #b> -> tensor<128x4xi32, #b>
    %four = arith.constant dense<4> : tensor<128x4xi32, #b>
    %scaled = arith.muli %rr, %four : tensor<128x4xi32, #b>
    %linear = arith.addi %scaled, %cc : tensor<128x4xi32, #b>
    %data = tt.load %flag : !tt.ptr<i32>
    %broadcast = tt.splat %data : i32 -> tensor<128x4xi32, #b>
    %offset = arith.addi %broadcast, %linear : tensor<128x4xi32, #b>
    %base = tt.splat %p : !tt.ptr<i32> -> tensor<128x4x!tt.ptr<i32>, #b>
    %pointer = tt.addptr %base, %offset : tensor<128x4x!tt.ptr<i32>, #b>, tensor<128x4xi32, #b>
    tt.return'''
        p=Reader(ir(body,layouts,args='%flag: !tt.ptr<i32>, %p: !tt.ptr<i32>')).read()
        p.analysis_policy=dict(DEFAULT_POLICY);h=HardwareInference(p,PrimitiveFixture())
        first=evaluate(h.eval,named(h,'pointer'),(0,0))
        second=evaluate(h.eval,named(h,'pointer'),(1,3))
        self.assertEqual(second.offset,first.offset.plus(7))

    def test_coordinate_proof_sees_tensor_loop_backedge_before_hardware_setup(self):
        body='''    %zero = arith.constant 0 : i32
    %two = arith.constant 2 : i32
    %one = arith.constant 1 : i32
    %initial = arith.constant dense<0> : tensor<128xi32, #b>
    %result = scf.for %iv = %zero to %two step %one iter_args(%acc = %initial) -> (tensor<128xi32, #b>) : i32 {
      %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #b>
      %next = arith.addi %acc, %r : tensor<128xi32, #b>
      scf.yield %next : tensor<128xi32, #b>
    }
    tt.return'''
        p=Reader(ir(body,blocked(2))).read();p.analysis_policy=dict(DEFAULT_POLICY)
        carry=next(v for v in p.values.values() if v.name=='%acc')
        self.assertEqual(coordinate_axes(carry,p),frozenset({0}))

    def test_shaped_shared_descriptor_is_consumed_as_a_scalar_handle(self):
        body='''    %data = tt.load %flag : !tt.ptr<i32>
    %memory = ttg.local_alloc : () -> !ttg.memdesc<128xi32, #s, #smem, mutable>
    %pointer = "tle.local_pointers"(%memory, %data) : (!ttg.memdesc<128xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    %result = tt.load %pointer : !tt.ptr<i32, 3>
    tt.return'''
        layouts=blocked()+'\n#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>\n#smem = #ttg.shared_memory'
        p=Reader(ir(body,layouts,args='%flag: !tt.ptr<i32>')).read()
        p.analysis_policy=dict(DEFAULT_POLICY);h=HardwareInference(p,PrimitiveFixture())
        pointer=evaluate(h.eval,named(h,'pointer'))
        self.assertEqual(pointer.address_space,3)
        self.assertEqual(pointer.base,'shared:'+str(named(h,'memory').uid))
        plan=h.plan(named(h,'result').producer)
        self.assertEqual(plan.memory_base,pointer.base)
        self.assertTrue(plan.demand)

    def test_payload_graph_is_cut_while_stride_and_broadcast_are_retained(self):
        h = hardware(); pointer = named(h, 'pointer'); original = h.eval._value
        def strict(value, coordinate):
            if value.producer and value.producer.opcode in ('tt.load', 'arith.muli', 'arith.addi'):
                raise AssertionError('address analysis expanded a numerical data DAG')
            return original(value, coordinate)
        with mock.patch.object(h.eval, '_value', side_effect=strict):
            first = evaluate(h.eval, pointer, (0,))
            second = evaluate(h.eval, pointer, (1,))
        self.assertIsInstance(first, Pointer)
        self.assertEqual(second.offset, first.offset.plus(1))
        self.assertTrue(all(coefficient % 32 == 0 for _, coefficient in first.offset.terms))

    def test_compile_proven_zero_is_preserved(self):
        h = hardware(BODY.replace('dense<32>', 'dense<0>'))
        with mock.patch.object(h.eval, 'opaque', side_effect=AssertionError('payload expansion')):
            pointer = evaluate(h.eval, named(h, 'pointer'), (17,))
        self.assertEqual(pointer.offset.known(), 17)

    def test_masked_off_payload_uses_its_real_fallback(self):
        h = hardware('''    %r = tt.make_range {start = 0 : i32, end = 128 : i32} : tensor<128xi32, #b>
    %limit = arith.constant dense<4> : tensor<128xi32, #b>
    %zero = arith.constant dense<0> : tensor<128xi32, #b>
    %mask = arith.cmpi slt, %r, %limit : tensor<128xi32, #b>
    %base = tt.splat %flag : !tt.ptr<i32> -> tensor<128x!tt.ptr<i32>, #b>
    %input = tt.addptr %base, %r : tensor<128x!tt.ptr<i32>, #b>, tensor<128xi32, #b>
    %data = tt.load %input, %mask, %zero : tensor<128x!tt.ptr<i32>, #b>
    tt.return''')
        self.assertIsNone(evaluate(h.eval, named(h, 'data'), (1,)).known())
        self.assertEqual(evaluate(h.eval, named(h, 'data'), (7,)), 0)

    def test_known_scalar_changes_invalidate_address_structure(self):
        body = BODY.replace('%scaled, %r', '%scaled, %extra').replace('    %offset =',
            '    %extra = tt.splat %n : i32 -> tensor<128xi32, #b>\n    %offset =')
        h = hardware(body); pointer = named(h, 'pointer')
        first = evaluate(h.eval, pointer, (0,))
        op = named(h, 'result').producer; before = memory_key(h, op)
        h.eval.sizes['n'] = 25
        second = evaluate(h.eval, pointer, (0,)); after = memory_key(h, op)
        self.assertEqual(second.offset.const - first.offset.const, 17)
        self.assertNotEqual(before, after)

    def test_snapshot_keeps_its_original_frame_without_expanding_payload(self):
        h = hardware(); pointer = named(h, 'pointer')
        captured = SSAValueBinding(h.eval, pointer)
        child = h.eval.fork({pointer.uid: captured}, ((999, 1),))
        with mock.patch.object(h.eval, 'opaque', side_effect=AssertionError('numerical payload')):
            first = evaluate(h.eval, pointer, (9,))
            second = evaluate(child, pointer, (9,))
        self.assertEqual(first, second)

    def test_missing_ordinary_scalar_does_not_receive_a_data_prior(self):
        h = hardware('''    %pointer = tt.addptr %p, %n : !tt.ptr<i32>, i32
    tt.return''')
        h.eval.sizes.clear()
        pointer = evaluate(h.eval, named(h, 'pointer'))
        self.assertIsNone(pointer.offset.known())
        self.assertTrue(any(name == 'formal:n' for name, _ in pointer.offset.terms))
        self.assertFalse(h.eval.runtime_value_approximations)

    def test_prior_reuses_geometry_across_epochs_but_returns_fresh_plan(self):
        h = hardware(); op = named(h, 'result').producer
        first_hw = h.runtime_context({}, ((999, 0),))
        second_hw = h.runtime_context({}, ((999, 1),))
        pointer = named(h, 'pointer')
        self.assertNotEqual(evaluate(first_hw.eval, pointer, (0,)), evaluate(second_hw.eval, pointer, (0,)))
        self.assertEqual(memory_key(first_hw, op), memory_key(second_hw, op))
        first = first_hw.plan(op)
        with mock.patch.object(second_hw, '_plan', side_effect=AssertionError('same prior expanded twice')):
            second = second_hw.plan(op)
        self.assertEqual(first.demand, second.demand)
        second.demand['VMEM'] = -1
        self.assertNotEqual(first.demand, second.demand)
        self.assertEqual(second.memory_base, first.memory_base)

    def test_unknown_variable_incidence_survives_prior_normalization(self):
        h = hardware(); data = named(h, 'data')
        other = h.eval.fork(evaluation_epoch=((999, 1),))
        signature = PriorSignature()
        first = signature.value(h.eval, data)
        self.assertEqual(first, signature.value(h.eval, data))
        self.assertNotEqual(first, signature.value(other, data))

    def test_known_mask_bound_prevents_prior_reuse(self):
        body = BODY.replace('    %result =', '''    %limit = tt.splat %n : i32 -> tensor<128xi32, #b>
    %mask = arith.cmpi slt, %r, %limit : tensor<128xi32, #b>
    %result =''').replace('tt.load %pointer :', 'tt.load %pointer, %mask :')
        h = hardware(body); op = named(h, 'result').producer
        before = memory_key(h, op)
        h.eval.sizes['n'] = 1
        self.assertNotEqual(before, memory_key(h, op))

    def test_static_arithmetic_pricing_is_reused_across_iterations(self):
        h = hardware(); op = named(h, 'scaled').producer
        first = h.plan(op)
        self.assertTrue(first.demand)
        child = h.runtime_context({}, ((999, 3),))
        with mock.patch.object(child, '_plan', side_effect=AssertionError('compile mechanism repriced')):
            second = child.plan(op)
        self.assertEqual(first.demand, second.demand)
        self.assertIsNot(first.demand, second.demand)

    def test_strict_policy_keeps_strict_evaluator(self):
        h = hardware(); h.eval.analysis_policy = {}
        pointer = named(h, 'pointer')
        with mock.patch.object(h.eval, 'evaluate', return_value='strict'):
            self.assertEqual(evaluate(h.eval, pointer, (1,)), 'strict')
