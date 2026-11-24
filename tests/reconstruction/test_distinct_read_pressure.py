"""Deduplicate complete known line sets without weakening the fill clock."""
import unittest

from cost_model_mix.core.source_cache_replay import DistinctReadPressure, ReadResidency


class TinyPressure(DistinctReadPressure):
    BLOCK_EVENTS = 4


class DistinctPressureTests(unittest.TestCase):
    def test_retains_maximum_size_of_same_proved_set(self):
        p=TinyPressure()
        first=p.mark()
        for key,n in (('a',64),('b',128),('a',192),('a',128)):
            p.admit(key,n)
        self.assertEqual(p.duplicates_since(first),192)
        self.assertEqual(p.mark(),1)
        self.assertEqual(p.duplicates_since(1),0)

    def test_partial_interval_blocks_never_erase_a_real_interferer(self):
        p=TinyPressure()
        p.admit('same',64)
        middle=p.mark()
        for _ in range(3):p.admit('same',64)
        self.assertEqual(p.duplicates_since(middle),0)
        for _ in range(3):p.admit('same',64)
        self.assertEqual(p.duplicates_since(middle),0)
        p.admit('same',64)
        self.assertEqual(p.duplicates_since(middle),192)

    def test_unknowns_and_different_private_ctas_do_not_share_capacity_identity(self):
        p=TinyPressure()
        for tag in ((0,'packet'),(1,'packet'),None,None):
            p.admit(tag,64)
        self.assertEqual(p.duplicates_since(0),0)

    def test_reuse_relaxed_only_after_completed_fill_within_distinct_pressure(self):
        p=TinyPressure()
        ro=ReadResidency(256,p)
        ro.admit('target',0.,0,20.,False)
        for tag in ('target','other','other','other'):
            p.admit(tag,64)
        self.assertFalse(ro.covers('target',19.,256,64))
        self.assertTrue(ro.covers('target',20.,256,64))
        self.assertEqual(ro.deduplicated_checks,1)
        ro.forget(['target'])
        self.assertFalse(ro.covers('target',20.,256,64))
        self.assertNotIn('target',ro.pressure_marks)
