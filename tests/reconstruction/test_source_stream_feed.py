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

    def test_unresolved_width_is_not_used_as_a_narrow_ranking_advantage(self):
        from cost_model_mix.models.ttgir.vmem_strided_feed import PITCHES, PHASES, WAVES, WIDTHS, REPEATS, feed_resolution
        data={(pitch, phase, w, b, repeat): float(w*10+b+repeat) for pitch in PITCHES for phase in PHASES
              for w in WAVES for b in WIDTHS for repeat in range(REPEATS)}
        separated=feed_resolution(data)
        self.assertLess(separated[4096,0,4,8],separated[4096,0,4,16])
        # The shapes overlap at one possible phase; don't infer dominance
        # even in the other phases from the isolated feed runs.
        data[4096,48,4,8,6]=56.
        unresolved=feed_resolution(data)
        self.assertEqual(unresolved[4096,0,4,8],unresolved[4096,0,4,16])
        self.assertLess(unresolved[4096,0,1,8],unresolved[4096,0,4,8])

    def test_certified_feed_requires_a_complete_joint_device_replay(self):
        from unittest.mock import patch
        from cost_model_mix.core.source_stream_feed import replay_feed
        a=Work(1000., {'MEMORY_HBM':20.}, reads=True, stream_feed={'ticks':5.})
        domains=[([a],1.)]
        with patch('cost_model_mix.core.source_stream_feed.device_stream',return_value=(None,{'reason':'budget'})):
            self.assertEqual(replay_feed(domains,8192,80,10),(domains,None,None))
        with patch('cost_model_mix.core.source_stream_feed.device_stream',return_value=(12.,{'mode':'streaming'})) as replay:
            updated, proof, schedule=replay_feed(domains,8192,80,10)
            self.assertEqual(updated[0][0][0].services,{'MEMORY_HBM':5.})
            self.assertEqual(proof['original_ticks_per_cta_range'],[20.,20.])
            self.assertEqual(schedule[0],12.)
            replay.assert_called_once_with(updated,8192,80,10)
