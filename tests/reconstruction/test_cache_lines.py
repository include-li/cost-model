"""Cache reuse proofs use addresses and completion, never allocation guesses."""
from types import SimpleNamespace
import unittest

from cost_model_mix.core.hardware import CacheReuse
from cost_model_mix.core.memory import Region, cache_covers
from cost_model_mix.core.machine import cache_address
from cost_model_mix.models.native.extract import parse_assembly


def region(start,end,terms=(),storage='global:allocation'):
    return Region(storage,((terms,start,end),),True)


def key(start,end,*,alignment=16,terms=(),epoch=('same',),mask=None):
    return region(start,end,terms),mask,epoch,alignment


class CacheLineFacts(unittest.TestCase):
    def cache(self):
        return CacheReuse(SimpleNamespace(cache_knees={'platform_ends':[64,1024]}))

    def test_neighboring_bytes_reuse_only_after_completion(self):
        reuse=self.cache();first=key(0,4);next_word=key(4,8)
        reuse.touch(first,64)
        self.assertEqual(reuse.scene(next_word),'HBM')
        reuse.complete()
        self.assertEqual(reuse.scene(next_word),'L2')

    def test_subline_alignment_is_not_full_cache_line_alignment(self):
        self.assertFalse(cache_covers(region(16,20),[(region(12,16),16)]))
        self.assertFalse(cache_covers(region(4,8),[(region(0,4),4)]))
        self.assertTrue(cache_covers(region(16,20),[(region(12,16),64)]))

    def test_common_affine_translation_keeps_only_proved_alignment(self):
        aligned=(('common',64),);unaligned=(('common',2),)
        self.assertTrue(cache_covers(region(4,8,aligned),[(region(0,4,aligned),16)]))
        self.assertFalse(cache_covers(region(4,8,unaligned),[(region(0,4,unaligned),16)]))

    def test_partial_coverage_is_not_a_probabilistic_cache_hit(self):
        reuse=self.cache();reuse.touch(key(0,4),64);reuse.complete()
        self.assertEqual(reuse.scene(key(0,20)),'HBM')
        reuse.touch(key(16,20),64);reuse.complete()
        self.assertEqual(reuse.scene(key(0,20)),'L2')

    def test_epoch_mask_and_storage_are_not_interchangeable(self):
        reuse=self.cache();reuse.touch(key(0,4),64);reuse.complete()
        self.assertEqual(reuse.scene(key(4,8,epoch=('different',))),'HBM')
        self.assertEqual(reuse.scene(key(4,8,mask=7)),'HBM')
        self.assertFalse(cache_covers(region(4,8,storage='global:other'),[(region(0,4),16)]))

    def test_capacity_expiry_and_possible_same_line_write_invalidate(self):
        reuse=self.cache();reuse.touch(key(0,4),64);reuse.complete()
        reuse.touch(key(4,8),64,True)
        self.assertEqual(reuse.scene(key(0,4)),'HBM')
        reuse.touch(key(0,4),64);reuse.complete();reuse.touch(None,1024)
        self.assertEqual(reuse.scene(key(4,8)),'HBM')

    def test_far_disjoint_write_keeps_a_completed_line(self):
        reuse=self.cache();reuse.touch(key(0,4),64);reuse.complete()
        reuse.touch(key(128,132),64,True)
        self.assertEqual(reuse.scene(key(4,8)),'L2')

    def test_native_width_slices_need_no_launch_union_or_alignment(self):
        instructions,_,_=parse_assembly('''global_load_dwordx4 v[0:3], v[4:5], off
global_load_dword v6, v[4:5], off offset:4''',[])
        first=cache_address(instructions[0],{});second=cache_address(instructions[1],{})
        reuse=self.cache();reuse.touch(first,64);reuse.complete()
        self.assertEqual(reuse.scene(second),'L2')
        self.assertEqual(reuse.scene(cache_address(instructions[1],{'v4':1})),'HBM')
        self.assertEqual(reuse.scene(cache_address(instructions[1],{'exec':1})),'HBM')

    def test_unknown_native_alignment_does_not_cover_adjacent_requests(self):
        instructions,_,_=parse_assembly('''global_load_dword v0, v[4:5], off
global_load_dword v1, v[4:5], off offset:4''',[])
        reuse=self.cache();reuse.touch(cache_address(instructions[0],{}),64);reuse.complete()
        self.assertEqual(reuse.scene(cache_address(instructions[1],{})),'HBM')


if __name__=='__main__':
    unittest.main()
