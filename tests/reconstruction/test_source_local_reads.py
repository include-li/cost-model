"""L1 return credit only for complete, operand-proved local read coverage."""
import unittest

from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source import restore_cold_reads
from cost_model_ttgir.core.source_local_reads import LocalReadWindow, read_words
from cost_model_ttgir.models.ttgir.geometry import Expr


def request(line, predicate=True, storage='global:arg', words=(0, 4, 8, 12)):
    region = Region(storage, (((), 0, 16),), True)
    return read_words(region, ((4, tuple((0, (), o, predicate) for o in words)),), line)


class PublishedLocalReads(unittest.TestCase):
    def test_only_loads_with_data_dependency_finish_at_publication(self):
        cache = LocalReadWindow(4096)
        cache.observe(31, (), ('source-ir',), traffic=64, load=request(17))
        self.assertIsNone(cache.price(request(22)))
        cache.observe(32, ('different-ssa',), (), publish=True)
        self.assertIsNone(cache.price(request(22)))
        cache.observe(33, ('source-ir',), ('alias',))
        cache.observe(34, ('alias',), (), publish=True)
        self.assertEqual(cache.price(request(22))['source_read_lines'], [17])
        self.assertEqual(cache.price(request(22))['cu_prefix_bytes'], 64)

    def test_word_predicate_and_storage_must_match(self):
        equal, other = Expr.symbol('same'), Expr.symbol('other')
        cache = LocalReadWindow(4096)
        cache.observe(31, (), ('src',), load=request(17, equal), traffic=64)
        cache.observe(32, ('src',), (), publish=True)
        self.assertIsNotNone(cache.price(request(22, equal)))
        for p in (request(22, other), request(22, None), request(22), request(22, equal, 'global:other'),
                  request(22, equal, words=(16,))):
            self.assertIsNone(cache.price(p))

    def test_unknown_effect_or_budget_overrun_discards_proof(self):
        for effect in ({'unknown': True}, {'write': True}, {'traffic': 8192}):
            cache = LocalReadWindow(4096)
            cache.observe(31, (), ('src',), traffic=64, load=request(14))
            cache.observe(32, ('src',), (), publish=True)
            self.assertIsNotNone(cache.price(request(22)))
            cache.observe(33, (), (), **effect)
            self.assertIsNone(cache.price(request(22)))

    def test_reject_unproved_region_and_non_dword(self):
        with_partial_address = Region('global:input', (((), 0, 16),), False)
        x = ((0, (), 0, True),)
        self.assertIsNone(read_words(with_partial_address, ((4, x),), 4))
        self.assertIsNone(read_words(Region('global:?', (), True), ((4, x),), 4))
        self.assertIsNone(read_words(Region('global:input', (), True), ((16, x),), 4))

    def test_control_join_uses_worst_footprint_without_primed_words(self):
        window = LocalReadWindow.join_prefixes(4096, [64, 1200, 320])
        self.assertEqual(window.prefix, 1200)
        self.assertIsNone(window.price(request(22)))
        self.assertIsNone(LocalReadWindow.join_prefixes(4096, [64, None]))
        self.assertIsNone(LocalReadWindow.join_prefixes(4096, [64, 4097]))

    def test_private_traffic_fallback_keeps_same_work_and_cold_tail(self):
        w = Work(128., {'VMEM': 12., 'MEMORY_HBM': 1.}, (4,), (5,), cold_raw=450.)
        x, = restore_cold_reads([w])
        self.assertEqual(x.latency, 450.)
        self.assertIsNone(x.cold_raw)
        self.assertEqual(x.services, w.services)
        self.assertEqual(x.inputs, w.inputs)
        self.assertEqual(x.outputs, w.outputs)
