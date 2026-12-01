import unittest

from cost_model_ttgir.core.algebra import Flow, Schedule, Work
from cost_model_ttgir.core.hardware_contract import GFX936
from cost_model_ttgir.models.resource_scopes import issue_capacity, resource_scope, service_capacity


class HardwareContractTests(unittest.TestCase):
    def test_gfx936_domains_are_explicit(self):
        self.assertEqual((GFX936.wave_size, GFX936.simd_per_cu), (64, 4))
        self.assertEqual(GFX936.timer_unit, 'clock64_timer_tick')
        self.assertFalse(GFX936.cycle_equivalence_proven)
        self.assertEqual(GFX936.counter_limit('vmem'), 63)
        self.assertEqual(GFX936.counter_limit('lgkm'), 15)
        self.assertEqual(issue_capacity('VALU', 8), 4.)
        self.assertEqual(service_capacity('LDS_MEMORY', 8), 1.)
        self.assertEqual(service_capacity('MEMORY_HBM', 8), 1.)
        self.assertEqual(resource_scope('VALU'), 'simd_issue')
        self.assertEqual(resource_scope('LDS_MEMORY'), 'cu_or_device_shared')

    def test_barrier_does_not_implicitly_drain_vmem(self):
        load = Work(100., {'MEMORY_HBM': 20.}, issue={'MEMORY_HBM': 10.},
                    completion={'MEMORY_HBM': 10.}, request='vmem', in_order=True)
        barrier = Work(1., barrier=True, in_order=True, gate=True)
        state = Schedule().run([load, barrier])
        self.assertEqual(max(state.control.values()), 1.)

    def test_explicit_vmem_wait_drains_before_barrier(self):
        load = Work(100., {'MEMORY_HBM': 20.}, issue={'MEMORY_HBM': 10.},
                    completion={'MEMORY_HBM': 10.}, request='vmem', in_order=True)
        wait = Work(0., waits=(('vmem', 0),), in_order=True, gate=True)
        barrier = Work(1., barrier=True, in_order=True, gate=True)
        state = Schedule().run([load, wait, barrier])
        self.assertGreaterEqual(max(state.control.values()), 100.)

    def test_lgkm_wait_encoding_is_clamped_to_gfx9_four_bits(self):
        request = Work(1., {'LDS_MEMORY': 1.}, request='lgkm', in_order=True)
        state = Schedule().run([request, Work(0., waits=(('lgkm', 99),), in_order=True, gate=True)])
        self.assertEqual(state.limits['lgkm'], 15)

    def test_execution_events_keep_issue_and_completion_visible(self):
        load = Work(1., {'MEMORY_HBM': 20.}, issue={'MEMORY_HBM': 10.},
                    completion={'MEMORY_HBM': 10.}, request='vmem')
        state = Schedule(trace_events=True).run([load])
        self.assertEqual(len(state.execution_events), 1)
        event = state.execution_events[0]
        self.assertEqual(event.scope, 'device_shared')
        self.assertNotEqual(event.issue_end, event.completion)

    def test_reconvergent_control_does_not_duplicate_diagnostics(self):
        blocks = [(0, [Work(1., {'VALU': 1.})], ())]
        for i in range(1, 25, 3):
            blocks.extend(((i, [Work(1., {'VALU': 1.})], (i - 1,)),
                           (i + 1, [Work(1., {'VALU': 1.})], (i - 1,)),
                           (i + 2, [], (i, i + 1))))
        nodes = [Flow(tuple(blocks))]
        ordinary = Schedule().run(nodes)
        diagnostic = Schedule(trace_events=True).run(nodes)
        self.assertIsNone(ordinary.execution_events)
        self.assertEqual(len(diagnostic.execution_events), 17)
        self.assertEqual(ordinary.finish, diagnostic.finish)


if __name__ == '__main__':
    unittest.main()
