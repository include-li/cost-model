from hashlib import sha256
from pathlib import Path
import unittest

from cost_model_mix.core.algebra import Work
from cost_model_mix.core.source_stream_feed import apply_feed
from cost_model_mix.models.ttgir.vmem_strided_feed import load_strided_feed


class StreamFeed(unittest.TestCase):
    def test_qualified_feed_replaces_only_its_port_and_conserves_packets(self):
        proof={'ticks':12.}
        a=Work(500., {'MEMORY_HBM':16.,'VMEM':8.}, reads=True, stream_feed=proof,
               issue={'MEMORY_HBM':16.,'VMEM':8.}, completion={'MEMORY_HBM':16.},
               device_packets=(Work(450., {'MEMORY_HBM':9.}, reads=True),
                               Work(450., {'MEMORY_HBM':7.}, reads=True)))
        b=Work(1., {'MEMORY_HBM':1.}, writes=True)
        domains=[([a,b],1.)]
        [(nodes,_)], used = apply_feed(domains)
        self.assertEqual(nodes[0].services,{'MEMORY_HBM':12.,'VMEM':8.})
        self.assertEqual(sum(p.services['MEMORY_HBM'] for p in nodes[0].device_packets),12.)
        self.assertEqual(nodes[0].completion,a.completion)
        self.assertEqual(nodes[0].latency,a.latency)
        self.assertIs(nodes[1],b)
        self.assertEqual(used['original_ticks_per_cta_range'],[16.,16.])
        miss=[([a,b],.99),([Work(450., {'MEMORY_HBM':16.}, reads=True),b],.01)]
        self.assertEqual(apply_feed(miss),(miss,None))

    def test_committed_independent_feeds_verify_for_gfx936(self):
        root=Path(__file__).resolve().parents[2]/'data/prepared/reference/ttgir/calibration/vmem_strided_feed'
        digest=lambda p:sha256(p.read_bytes()).hexdigest()
        table=load_strided_feed(root,{'gcnArchName':'gfx936'},{},digest,ValueError)
        self.assertEqual(len(table),48)
        self.assertEqual(load_strided_feed(root,{'gcnArchName':'gfx942'},{},digest,ValueError),{})
        self.assertLess(table[4096,0,4,8],table[4096,0,1,16])
