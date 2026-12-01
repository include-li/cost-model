import itertools
import unittest
from cost_model_ttgir.models.ttgir.linear_layout import LayoutRegistry, LinearLayout, encoding_fields, split_top
from cost_model_ttgir.models.ttgir.safety import InputError


class LinearOwnershipTests(unittest.TestCase):
    def test_xor_register_basis_preserves_the_complete_tensor(self):
        # An independent bijection invariant, not an expected score: mixing
        # output bit 6 into register bit 8 still covers all 512 coordinates.
        text='#ttg.linear<{register = [[1],[320]], lane = [[2],[4],[8],[16],[32],[64]], warp = [[128]], block = []}>'
        layout=LayoutRegistry().linear((512,),text)
        coordinates=[layout.apply(reg,lane,warp)[0]
                     for reg,lane,warp in itertools.product(range(layout.extent('register')),range(64),range(2))]
        self.assertEqual(len(coordinates),512)
        self.assertEqual(set(coordinates),set(range(512)))
        self.assertEqual(len(set(coordinates)),len(coordinates))
        for coordinate in range(512):
            self.assertEqual(layout.apply(*layout.inverse((coordinate,))),(coordinate,))

    def test_xor_codomain_extension_keeps_existing_owners(self):
        text='#ttg.linear<{register = [[1],[48]], lane = [[2],[4],[8],[16]], warp = [], block = []}>'
        layout=LayoutRegistry().linear((128,),text)
        self.assertEqual({layout.apply(reg,lane)[0]
                          for reg,lane in itertools.product(range(layout.extent('register')),range(16))},set(range(128)))

    def blocked(self, s=(1,), l=(64,), w=(1,), order=None):
        order = order or list(range(len(s)-1,-1,-1))
        return '#ttg.blocked<{sizePerThread = '+str(list(s))+', threadsPerWarp = '+str(list(l))+', warpsPerCTA = '+str(list(w))+', order = '+str(order)+'}>'

    def test_blocked_vector_vs_interleave(self):
        r = LayoutRegistry()
        a = r.linear((256,),self.blocked((1,)))
        b = r.linear((256,),self.blocked((4,)))
        self.assertEqual(a.apply(register=1,lane=2),(66,))
        self.assertEqual(b.apply(register=1,lane=2),(9,))
        self.assertEqual(a.contiguous_registers(),1)
        self.assertEqual(b.contiguous_registers(),4)
        self.assertEqual(a.conversion_to(b)['kind'],'wave')

    def test_inverse_roundtrip(self):
        layout = LayoutRegistry().linear((32,128), self.blocked((2,4),(8,8),(2,2)))
        for reg,lane,warp in itertools.product(range(layout.extent('register')),range(64),range(4)):
            p = layout.apply(reg,lane,warp)
            inv = layout.inverse(p)
            self.assertIsNotNone(inv)
            self.assertEqual(layout.apply(*inv),p)

    def test_fixed_replica_owner(self):
        l = LayoutRegistry().linear((16,),self.blocked())
        self.assertEqual(l.unique_extent('lane'),16)
        self.assertEqual(l.inverse((3,),fixed={'lane':35,'warp':0}), (0,35,0,0))
        self.assertIsNone(l.inverse((3,),fixed={'lane':34}))
        self.assertFalse(l.canonical_owner(lane=35))
        self.assertTrue(l.canonical_owner(lane=3))

    def test_identity_no_exchange(self):
        l = LayoutRegistry().linear((256,),self.blocked((4,)))
        self.assertEqual(l.conversion_to(l)['kind'],'register')

    def test_warp_exchange(self):
        r = LayoutRegistry()
        a = r.linear((128,128), self.blocked((1,1),(8,8),(4,1)))
        b = r.linear((128,128), self.blocked((1,1),(8,8),(1,4)))
        self.assertEqual(a.conversion_to(b)['kind'],'workgroup')
        self.assertEqual(b.conversion_to(a)['kind'],'workgroup')

    def test_small_shape_removes_fictitious_warp_exchange(self):
        r = LayoutRegistry()
        a = r.linear((8,8), self.blocked((1,1),(8,8),(4,1)))
        b = r.linear((8,8), self.blocked((1,1),(8,8),(1,4)))
        self.assertEqual(a.conversion_to(b)['kind'],'register')
        self.assertEqual(a.unique_extent('warp'),1)

    def test_explicit_linear_zero_register_bases(self):
        r = LayoutRegistry('#a = #ttg.linear<{register = [[0], [0]], lane = [[1], [2], [4], [0], [0], [0]], warp = [], block = []}>')
        l = r.linear((8,),'#a')
        self.assertEqual(l.extent('register'),4)
        self.assertEqual(l.unique_extent('register'),1)
        self.assertEqual(l.rank(),3)

    def test_slice_preserves_replication_but_drops_register_zeros(self):
        r = LayoutRegistry('#b = '+self.blocked((2,2),(8,8),(2,2)))
        l = r.linear((16,), '#ttg.slice<{dim = 0, parent = #b}>')
        self.assertEqual(l.extent('register'),2)
        self.assertEqual(l.apply(register=1,lane=9,warp=3),(3,))
        self.assertEqual(l.unique_extent('warp'),1)

    def test_hcu_mmac_is_not_amd_mfma(self):
        r = LayoutRegistry()
        mmac = r.linear((16,16),'#ttg.amd_mfma<{version = 3, warpsPerCTA = [1,1], instrShape = [16,16,16], isTransposed = false, mmacLayout = 1}>')
        amd = r.linear((16,16),'#ttg.amd_mfma<{version = 3, warpsPerCTA = [1,1], instrShape = [16,16,16], isTransposed = false, mmacLayout = 0}>')
        self.assertEqual(mmac.apply(register=1,lane=1),(1,4))
        self.assertEqual(amd.apply(register=1,lane=1),(1,1))
        self.assertNotEqual(mmac.bases,amd.bases)
        self.assertEqual(mmac.rank(),8)

    def test_matrix_wave_replication_is_preserved(self):
        l = LayoutRegistry().linear((16,512),'#ttg.amd_mfma<{version = 3, warpsPerCTA = [8,1], instrShape = [16,16,16], mmacLayout = 1}>')
        self.assertEqual(l.extent('warp'),8)
        self.assertEqual(l.unique_extent('warp'),1)
        self.assertEqual(l.apply(warp=7),l.apply(warp=0))
        self.assertEqual(l.extent('register'),128)

    def test_dot_warp_bit_order(self):
        r = LayoutRegistry('#m = #ttg.amd_mfma<{version = 3, warpsPerCTA = [2,2], instrShape = [16,16,16], mmacLayout = 1}>')
        a = r.linear((32,32),'#ttg.dot_op<{opIdx = 0, parent = #m, kWidth = 4}>')
        b = r.linear((32,32),'#ttg.dot_op<{opIdx = 1, parent = #m, kWidth = 4}>')
        self.assertEqual(a.apply(warp=0),a.apply(warp=1))
        self.assertNotEqual(a.apply(warp=0),a.apply(warp=2))
        self.assertNotEqual(b.apply(warp=0),b.apply(warp=1))
        self.assertEqual(b.apply(warp=0),b.apply(warp=2))

    def test_shared_swizzle(self):
        r = LayoutRegistry()
        raw = '#ttg.swizzled_shared<{vec = 4, perPhase = 1, maxPhase = 8, order = [1,0]}>'
        offsets = [r.shared_offset((32,32),raw,(row,col)) for row in range(32) for col in range(32)]
        self.assertEqual(len(set(offsets)),1024)
        self.assertEqual(r.shared_offset((32,32),raw,(1,0)),36)

    def test_field_parser_nested_parent(self):
        text = '#ttg.slice<{dim = 1, parent = '+self.blocked((1,2),(8,8),(1,4))+'}>'
        fields = encoding_fields(text)
        self.assertEqual(fields['dim'],1)
        self.assertTrue(fields['parent'].startswith('#ttg.blocked'))
        self.assertEqual(len(split_top('a = [[1,0],[0,1]], parent = #x<{dim = 1}>')),2)

    def test_unknown_encoding_fails_loudly(self):
        with self.assertRaises(InputError): LayoutRegistry().linear((128,),'#ttg.unknown<{}>')


if __name__ == '__main__': unittest.main()

class InverseSolverReuseTests(unittest.TestCase):
    def test_rhs_changes_reuse_free_axis_elimination(self):
        from cost_model_ttgir.models.ttgir.linear_layout import LayoutRegistry,_inverse_axes_solver
        r=LayoutRegistry('#b = #ttg.blocked<{sizePerThread = [2], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>')
        layout=r.linear((128,),'#b');_inverse_axes_solver.cache_clear()
        for lane in range(64):
            owner=layout.inverse(layout.apply(register=1,lane=lane),fixed={'lane':lane,'warp':0})
            self.assertIsNotNone(owner);self.assertEqual(owner[0],1)
        info=_inverse_axes_solver.cache_info()
        self.assertEqual(info.misses,1);self.assertGreaterEqual(info.hits,63)


class ExplicitLinearShapeTests(unittest.TestCase):
    def encoding(self,register,lane=(),warp=()):
        return '#ttg.linear<{register = '+str(list(register))+', lane = '+str(list(lane))+', warp = '+str(list(warp))+', block = []}>'

    def test_shrink_removes_newly_broadcast_registers(self):
        registry=LayoutRegistry()
        raw=self.encoding([[1,0],[0,0],[2,0],[4,0]],[[0,1],[0,2]],[[0,4]])
        fitted=registry.linear((2,4),raw)
        self.assertEqual(fitted.bases[0],((1,0),(0,0)))
        self.assertEqual(fitted.extent('register'),4)
        self.assertEqual(fitted.unique_extent('register'),2)
        self.assertEqual(fitted.bases[2],((0,0),))
        self.assertEqual(fitted.extent('warp'),2)

    def test_extend_uses_register_order_not_default_or_lane_order(self):
        raw=self.encoding([[1,0]],[[0,1]])
        fitted=LayoutRegistry().linear((8,8),raw)
        self.assertEqual(fitted.bases[0],((1,0),(2,0),(4,0),(0,2),(0,4)))
        self.assertEqual(fitted.order(),(0,1))

    def test_no_register_order_falls_back_minor_to_major(self):
        raw=self.encoding([],[[1,0],[2,0],[0,1]])
        fitted=LayoutRegistry().linear((8,8),raw)
        self.assertEqual(fitted.bases[0],((0,2),(0,4),(4,0)))
        self.assertEqual(fitted.order(),(1,0))

    def test_shape_change_reuses_encoding_not_old_register_cardinality(self):
        registry=LayoutRegistry()
        raw=self.encoding([[4,0],[8,0],[16,0],[32,0]],[[0,1],[0,2],[0,4],[0,8],[1,0],[2,0]])
        large=registry.linear((64,16),raw);small=registry.linear((16,64),raw)
        self.assertEqual(large.bases[0],((4,0),(8,0),(16,0),(32,0)))
        self.assertEqual(small.bases[0],((4,0),(8,0),(0,16),(0,32)))
        for coordinate in ((0,0),(15,63),(9,45)):
            owner=small.inverse(coordinate);self.assertIsNotNone(owner);self.assertEqual(small.apply(*owner),coordinate)
