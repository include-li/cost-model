"""An L2 repeat can enqueue before the sibling's cold fill."""
from types import SimpleNamespace as NS
from unittest import TestCase

from cost_model_ttgir.core.algebra import Schedule, Work, work_totals
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_access import mixed_register_cohort
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_device_packets import expand_mixed_cohort
from cost_model_ttgir.core.source_wave_memory import mixed_wave_release
from cost_model_ttgir.models.memory_service import BackingCharge


class MixedRegisterCohort(TestCase):
    def test_bill_and_return_require_the_actual_earlier_line(self):
        packets = [{'register_group':0, 'plan':NS(latency=20.)}, {'register_group':1, 'plan':NS(latency=16.)}]
        rows = [{'register_group':i, 'waves':[{}], 'address_ranges_complete':True,
                 'address_ranges':[{'terms':(), 'lower':0, 'upper':64}]} for i in range(2)]
        plan = NS(issue_packets=packets, geometry=rows)
        plan.mixed_cohort_quota = mixed_register_cohort(plan, {0:64,1:64}, 64, 64, 0)
        self.assertEqual(plan.mixed_cohort_quota, ((64,0,(),False), (0,64,(0,),True)))
        a = Region('global:a', (((), 0, 64),), True)
        services = {'VMEM':4., 'MEMORY_HBM':6., 'MEMORY_L2':4.}
        parent = Work(20., services, (1,), (2,), memory=a, reads=True,
                      cache_fill_then_reuse=True, wire=Wire(128, 20., port_bytes=(('MEMORY_HBM',64),('MEMORY_L2',64))),
                      backing_charges=(BackingCharge('MEMORY_HBM',64), BackingCharge('MEMORY_L2',64)))
        charges = [({'VMEM':2.}, {'VMEM':2.})] * 2
        shape = expand_mixed_cohort(parent, NS(uid=20), plan, charges)
        self.assertIsNotNone(shape)
        self.assertEqual(work_totals([parent]), work_totals(shape.nodes))
        store = Work(0., inputs=(), outputs=(3,), memory=a, writes=True)
        state = Schedule().run([*shape.nodes, store])
        at = lambda label: max(state.values[label].values())
        self.assertEqual(at(('cohort-enqueued',20,1)), 4.)
        self.assertEqual(at(('cohort-reply',20,0)), 20.)
        self.assertEqual(at(('cohort-l2-delivery',20,1)), 24.)
        self.assertEqual(at(2), 24.)
        self.assertEqual(at(3), 24.)
        overlapped = expand_mixed_cohort(parent, NS(uid=20), plan, charges, l2_replies=(8., 8.))
        self.assertEqual(overlapped.nodes[0].wire.cold_delivery_ticks, 8.)
        repeat_reply = next(w for w in overlapped.nodes if w.outputs == (('cohort-reply', 20, 1),))
        self.assertEqual(repeat_reply.latency, 8.)
        self.assertEqual(max(Schedule().run(overlapped.nodes).values[2].values()), 24.)

        for packet in packets:
            packet.update(conditional_line_spans=True, feasible_wave_lines=True)
        op = NS(uid=20)
        owners = (('VMEM', 0, 1.), ('VMEM', 1, 1.))
        parent.device_expansion = expand_mixed_cohort(parent, op, plan, charges,
                                                      wave_claims=(owners, owners), l2_replies=(8., 8.))
        release = mixed_wave_release(NS(p=NS(warps=2)), parent, op, plan)
        self.assertIsNotNone(release)
        wave = release.admit(parent, (1,))
        self.assertEqual(work_totals([parent]), work_totals(wave.nodes))
        self.assertEqual(wave.nodes[-1].inputs, (('wave-value', 2, 0), ('wave-value', 2, 1)))
        self.assertEqual([w.inputs for w in wave.nodes if w.logical_wave == 1 and w.reads],
                         [(('wave-value', 1, 1),)] * 2)

    def test_unproved_phase_cannot_assign_warm_bytes(self):
        packets = [{'register_group':0}, {'register_group':1}]
        rows = [{'register_group':i, 'waves':[{}], 'address_ranges_complete':True,
                 'address_ranges':[{'terms':(), 'lower':64*i, 'upper':64*i+64}]} for i in range(2)]
        plan = NS(issue_packets=packets, geometry=rows)
        self.assertIsNone(mixed_register_cohort(plan, {0:128,1:64}, 128, 64, 0))

    def test_affine_stride_refines_possible_abi_phases(self):
        # PID*32 permits phase 32 even though the base is aligned to 64.
        # There are two first fills in that phase, not only one in phase 0.
        packets = [{'register_group':0}, {'register_group':1}]
        spans = ((0,32), (32,48))
        rows = [dict(register_group=r, waves=[{}], address_ranges_complete=True,
                     address_ranges=[{'terms':(('program_id:0', 32),), 'lower':lo, 'upper':hi}])
                for r, (lo, hi) in enumerate(spans)]
        plan = NS(issue_packets=packets, geometry=rows)
        self.assertEqual(mixed_register_cohort(plan, {0:64,1:64}, 128, 64, 0),
                         ((64, 0, (), False), (64, 0, (0,), False)))
