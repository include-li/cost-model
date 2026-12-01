import itertools
import unittest
from cost_model_ttgir.models.ttgir.linear_layout import LayoutRegistry
from cost_model_ttgir.models.ttgir.ttgir_swizzle import shared_exchange_map,segment_basis,complement,remove_register_broadcasts

class GenericSharedMapTests(unittest.TestCase):
    def blocked(self,s,l,w,order):
        return '#ttg.blocked<{sizePerThread = '+str(s)+', threadsPerWarp = '+str(l)+', warpsPerCTA = '+str(w)+', order = '+str(order)+'}>'
    def pair(self):
        r=LayoutRegistry();a=r.linear((32,32),self.blocked([2,1],[8,8],[2,1],[0,1]));b=r.linear((32,32),self.blocked([1,2],[8,8],[1,2],[1,0]));return a,b
    def test_map_is_bijective_with_repetition_coordinates(self):
        a,b=self.pair();m=shared_exchange_map(a,b,32);coordinates=set()
        for i,j in itertools.product(range(32),repeat=2):coordinates.add(m.address(a,(i,j)))
        self.assertEqual(len(coordinates),1024)
        self.assertEqual(m.tile_elements*m.repetition_count,1024)
    def test_shared_register_bases_vectorize_without_global_contiguity(self):
        r=LayoutRegistry('#a = #ttg.linear<{register = [[4,0],[8,0]], lane = [[1,0],[2,0],[0,1],[0,2],[0,4],[0,8]], warp = [[16,0]], block = []}>\n#b = #ttg.linear<{register = [[4,0],[8,0]], lane = [[1,0],[2,0],[0,1],[0,2],[0,4],[16,0]], warp = [[0,8]], block = []}>')
        a,b=r.linear((32,16),'#a'),r.linear((32,16),'#b');m=shared_exchange_map(a,b,32)
        self.assertEqual(a.contiguous_registers(),1)
        self.assertGreaterEqual(m.direction_vector(a),4);self.assertGreaterEqual(m.direction_vector(b),4)
    def test_src_dst_address_identity_preserves_data(self):
        a,b=self.pair();m=shared_exchange_map(a,b,16)
        for reg,lane,warp in itertools.product(range(a.extent('register')),range(64),range(2)):
            logical=a.apply(reg,lane,warp);owner=b.inverse(logical)
            self.assertIsNotNone(owner);self.assertEqual(m.address(a,logical),m.address(b,b.apply(*owner)))
    def test_source_and_destination_geometry_are_real_offsets(self):
        a,b=self.pair();m=shared_exchange_map(a,b,32)
        g=m.geometry(a,0,m.direction_vector(a),2)
        self.assertEqual(len(g['lds_lane_offsets']),128)
        self.assertTrue(all(row['constant']%4==0 for row in g['lds_lane_offsets']))
        self.assertFalse(any(row['unknown'] for row in g['lds_lane_offsets']))
    def test_scratch_requests_keep_duplicate_lanes_and_waves(self):
        r = LayoutRegistry(
            '#a = #ttg.linear<{register = [], lane = [[1,0],[0,1],[0,2],[0,4],[0,8],[0,0]], '
            'warp = [[2,0],[0,0]], block = []}>\n'
            '#b = #ttg.linear<{register = [], lane = [[2,0],[0,1],[0,2],[0,4],[0,8],[0,0]], '
            'warp = [[1,0],[0,0]], block = []}>')
        a, b = (r.linear((4, 16), key) for key in ('#a', '#b'))
        m = shared_exchange_map(a, b, 16)
        for layout in (a, b):
            with self.subTest(layout=layout):
                g = m.geometry(layout, 0, 1, 4)['lds_lane_offsets']
                self.assertEqual(sum(row['active'] for row in g), 256)
                self.assertEqual(len({row['constant'] for row in g}), 64)
                self.assertEqual(g[:128], g[128:])
                self.assertEqual(sum(layout.canonical_owner(0, lane, wave)
                                     for lane in range(64) for wave in range(4)), 64)

    def test_repeated_register_subspace_reuses_scratch(self):
        r=LayoutRegistry();a=r.linear((256,256),self.blocked([2,2],[8,8],[2,2],[1,0]));b=r.linear((256,256),self.blocked([2,2],[8,8],[2,2],[0,1]))
        m=shared_exchange_map(a,b,32)
        self.assertGreater(m.repetition_count,1)
        self.assertLess(m.scratch_bytes,256*256*4)
    def test_zero_register_broadcasts_do_not_inflate_scratch(self):
        r=LayoutRegistry('#a = #ttg.linear<{register = [[0],[64]], lane = [[1],[2],[4],[8],[16],[32]], warp = [], block = []}>')
        a=r.linear((128,),'#a');trim=remove_register_broadcasts(a)
        self.assertEqual(trim.extent('register'),2);self.assertEqual(trim.rank(),a.rank())
    def test_complement_uses_low_pivot_columns(self):
        self.assertEqual(complement([1^4],3),[2,4])
        self.assertEqual(complement([1,2],3),[4])
if __name__=='__main__':unittest.main()
