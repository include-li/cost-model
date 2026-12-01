import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_masks import MaskConstancy
from test_ttgir_hardware import blocked,ir,PrimitiveFixture


def program(divisor=1,scalar=False,predicate='slt',offset=0):
    arg='%n: i32 {tt.divisibility = '+str(divisor)+' : i32}, %p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %out: !tt.ptr<bf16>'
    code='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %limit = tt.splat %n : i32 -> tensor<256xi32, #b>
'''
    if offset:
        code+='    %shift = arith.constant dense<'+str(offset)+'> : tensor<256xi32, #b>\n    %r0 = arith.addi %r, %shift : tensor<256xi32, #b>\n'
    source='%r0' if offset else '%r'
    code+='    %mask = arith.cmpi '+predicate+', '+source+', %limit : tensor<256xi32, #b>\n'
    code+='''    %x = hcug.buffer_load %p[%r], %mask : tensor<256xbf16, #b>
    hcug.buffer_store %x, %out[%r], %mask : tensor<256xbf16, #b>
    tt.return'''
    return Reader(ir(code,blocked(4),args=arg)).read()


class CompileMaskProofTests(unittest.TestCase):
    def mask(self,p):return next(o.results[0] for o in p.operations if o.opcode=='arith.cmpi')

    def test_equal_none_does_not_prove_equal_predicates(self):
        p=program();h=HardwareInference(p,PrimitiveFixture());m=self.mask(p)
        self.assertFalse(h.mask_constancy.same(m,[(0,),(1,),(2,),(3,)]))
        plan=h.plan(next(o for o in p.operations if o.opcode=='hcug.buffer_load'))
        self.assertEqual(plan.geometry[0]['vector_elements'],1)

    def test_declared_runtime_dimension_never_specializes_vector_mask(self):
        p=program();h=HardwareInference(p,PrimitiveFixture(),{'sizes':{'n':256}});m=self.mask(p)
        self.assertFalse(h.mask_constancy.same(m,[(0,),(1,),(2,),(3,)]))
        plan=h.plan(next(o for o in p.operations if o.opcode=='hcug.buffer_load'))
        self.assertEqual(plan.geometry[0]['vector_elements'],1)

    def test_compile_congruence_keeps_certified_wide_requests(self):
        p=program(16);h=HardwareInference(p,PrimitiveFixture());m=self.mask(p)
        self.assertTrue(h.mask_constancy.same(m,[(0,),(1,),(2,),(3,)]))
        plan=h.plan(next(o for o in p.operations if o.opcode=='hcug.buffer_load'))
        self.assertEqual(plan.geometry[0]['vector_elements'],4)

    def test_boundary_crossing_group_is_never_constancy_proof(self):
        p=program(4);h=HardwareInference(p,PrimitiveFixture());m=self.mask(p)
        self.assertFalse(h.mask_constancy.same(m,[(3,),(4,)]))

    def test_strict_and_non_strict_comparisons_have_different_cells(self):
        p=program(4,predicate='sle');h=HardwareInference(p,PrimitiveFixture());m=self.mask(p)
        self.assertFalse(h.mask_constancy.same(m,[(0,),(1,)]))
        self.assertTrue(h.mask_constancy.same(m,[(1,),(2,),(3,),(4,)]))

    def test_eq_ne_only_collapse_groups_with_no_reachable_rhs_value(self):
        for predicate in ('eq','ne'):
            p=program(8,predicate=predicate);h=HardwareInference(p,PrimitiveFixture());m=self.mask(p)
            self.assertTrue(h.mask_constancy.same(m,[(1,),(2,),(3,)]))
            self.assertFalse(h.mask_constancy.same(m,[(0,),(1,),(2,)]))

    def test_modulus_proof_matches_exhaustive_signed_and_unsigned_values(self):
        for predicate in ('slt','sle','sgt','sge','ult','ule','ugt','uge','eq','ne'):
            p=program(8,predicate=predicate);h=HardwareInference(p,PrimitiveFixture());m=self.mask(p)
            for start in range(16):
                coords=[(i,) for i in range(start,start+4)]
                if h.mask_constancy.same(m,coords):
                    for n in range(-32,40,8):
                        values=[]
                        for (x,) in coords:
                            a=x;b=n
                            if predicate.startswith('u'):a&=(1<<32)-1;b&=(1<<32)-1
                            relation=predicate.lstrip('su')
                            result={'lt':a<b,'le':a<=b,'gt':a>b,'ge':a>=b,'eq':a==b,'ne':a!=b}[relation]
                            values.append(result)
                        self.assertEqual(len(set(values)),1,(predicate,coords,n))


class MaskEvidenceTests(unittest.TestCase):
    def test_all_active_scene_preserves_unknown_control(self):
        p=program();h=HardwareInference(p,PrimitiveFixture());plan=h.plan(next(o for o in p.operations if o.opcode=='hcug.buffer_load'))
        self.assertTrue(all(g['unknown_control'] for g in plan.geometry))
        self.assertTrue(all(not g['mask_evidence']['exact_in_this_bound_context'] for g in plan.geometry))
        self.assertTrue(all(g['mask_evidence']['scene']=='all_active_for_unresolved_predicate_components' for g in plan.geometry))
        self.assertGreater(plan.demand['VMEM'],0)

    def test_context_binding_resolves_activity_without_erasing_compile_uncertainty(self):
        p=program();h=HardwareInference(p,PrimitiveFixture(),{'sizes':{'n':255}});plan=h.plan(next(o for o in p.operations if o.opcode=='hcug.buffer_load'))
        self.assertTrue(all(not g['unknown_control'] for g in plan.geometry))
        self.assertTrue(all(g['mask_evidence']['exact_in_this_bound_context'] for g in plan.geometry))
        self.assertTrue(all(g['mask_evidence']['compile_counts']['unresolved']>0 for g in plan.geometry))

    def test_uniform_scalar_unknown_mask_is_equal_not_known_active(self):
        p=Reader(ir('''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %mask = tt.splat %flag : i1 -> tensor<256xi1, #b>
    %x = hcug.buffer_load %p[%r], %mask : tensor<256xbf16, #b>
    tt.return''',blocked(4),args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %flag: i1')).read()
        h=HardwareInference(p,PrimitiveFixture());plan=h.plan(next(o for o in p.operations if o.opcode=='hcug.buffer_load'))
        self.assertEqual(plan.geometry[0]['vector_elements'],4)
        self.assertTrue(plan.geometry[0]['unknown_control'])


if __name__=='__main__':unittest.main()
