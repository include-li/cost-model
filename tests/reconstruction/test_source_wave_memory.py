"""Raw-buffer wave admissions conserve bytes, aliases and whole SSA."""
from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.algebra import Schedule, Work, WorkExpansion, work_totals
from cost_model_ttgir.core.calendar import replay
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_device_packets import expand_memory, packet_variants
from cost_model_ttgir.core.source_wave_frontier import expose_wave_frontiers
from cost_model_ttgir.core.source_wave_memory import bind_wave_memory, cohort_wave_release, prepare_wave_load, prepare_wave_store
from cost_model_ttgir.models.memory_service import BackingCharge
from cost_model_ttgir.models.ttgir.geometry import Expr
from cost_model_ttgir.models.ttgir.ttgir_buffer_oob import masked_load_issue_waves, masked_vaddr_diverges
from cost_model_ttgir.models.ttgir.ttgir_wave_lines import (
    WaveLines, WaveRequests, bind_wave_lines, wave_admissions, wave_store_groups,
)


def fixture():
    wave_proof = WaveLines((), (((0, 64),), ((64, 128),)), (1, 1), 16)
    typ = NS(bytes=4, shape=(128,), layout='#plain')
    arg = NS(typ=typ, uid=2)
    op = NS(results=(NS(typ=typ, uid=1),), operands=(arg,), uid=3, opcode='hcug.buffer_load')
    hw = NS(p=NS(warps=2, operations=(op,)), instance={})
    packet = dict(wave_line_spans=wave_proof, plan=NS(latency=200.), address_setup=NS(latency=4.),
                  transfer_latency=200.)
    plan = NS(issue_packets=[packet], memory_base='a')
    work = Work(204., {'VMEM': 2., 'VALU': 3., 'MEMORY_HBM': 12.}, (2,), (1,),
                memory=Region('global:a', (((), 0, 128),), True), reads=True, wire=Wire(192, 204.),
                backing_charges=(BackingCharge('MEMORY_HBM', 192),), source_operation=3,
                wave_services=(('VMEM', 0, 2.), ('VMEM', 1, 2.), ('VALU', 0, 3.), ('VALU', 1, 3.)))
    return hw, op, work, plan


class WaveMemory(unittest.TestCase):
    def test_wave_broadcast_uses_the_original_ordered_fill(self):
        from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER

        hw, op, work, plan = fixture()
        hw.buffer_cohort_capacity = 64
        packet, = plan.issue_packets
        packet['wave_line_spans'] = WaveLines((), (((0, 64),), ((0, 64),)), (1, 1), 64)
        wire = Wire(64, 200., read_key='same', immutable_l2_bytes=64).with_buffer_reply(PLAIN_BUFFER, 70., 12.)
        work = replace(work, wire=wire, backing_charges=(BackingCharge('MEMORY_HBM', 64),))
        release = prepare_wave_load(hw, work, op, plan, 64)
        self.assertIsNotNone(release)
        parts = release.admit(work, ()).nodes
        _, owner, _, peer, joined, _ = parts
        self.assertIs(owner.wire, wire)
        self.assertEqual(peer.latency, 70.)
        self.assertEqual(joined.inputs, (peer.outputs[0], owner.outputs[0]))
        self.assertEqual(work_totals(parts), work_totals([work]))

    def test_narrow_same_packet_l1_reply_still_waits_for_owner(self):
        from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER
        from cost_model_ttgir.models.ttgir.calibration import VmemMeasurement

        class Table:
            def vmem(self, opcode, width, cache, store, policy, mode):
                measurement = VmemMeasurement(opcode, width, cache, policy, mode, 'dependent_delta_chain')
                return NS(evidence='measured', measurement=measurement, latency=40.)

        hw, op, work, plan = fixture()
        hw.cal = Table()
        hw.p.target, hw.p.wave_size = 'hip:gfx936', 64
        op.attrs = {}
        hw.buffer_cohort_capacity = 64
        packet, = plan.issue_packets
        packet['wave_line_spans'] = WaveLines((), (((0, 64),), ((0, 64),)), (1, 1), 64)
        packet['width'] = 2
        packet['plan'].lookups = [dict(kind='vmem_load', primitive='buffer_load_ushort', issued_waves=2,
                                       inferred_instructions_per_wave=1, price={})]
        wire = Wire(64, 200., read_key='same', immutable_l2_bytes=64).with_buffer_reply(PLAIN_BUFFER, 70., 12.)
        work = replace(work, wire=wire, backing_charges=(BackingCharge('MEMORY_HBM', 64),))
        release = prepare_wave_load(hw, work, op, plan, 64)
        parts = release.admit(work, ()).nodes
        _, owner, _, peer, joined, _ = parts
        self.assertEqual(peer.latency, 40.)
        self.assertIs(owner.wire, wire)
        self.assertEqual(joined.inputs, (peer.outputs[0], owner.outputs[0]))
        self.assertEqual(work_totals(parts), work_totals([work]))

    def test_repeat_packets_keep_both_wave_and_register_readiness(self):
        hw, op, work, plan = fixture()
        packet, = plan.issue_packets
        lines = replace(packet['wave_line_spans'], feasible_mask=True)
        plan.issue_packets = [
            dict(packet, register_group=i, vector_elements=1, wave_line_spans=lines, feasible_wave_lines=lines)
            for i in range(2)
        ]
        plan.packet_quota = NS(by_packet=(192, 192))
        compute = {'VMEM': 2., 'VALU': 3.}
        service = dict(compute, MEMORY_HBM=12.)
        work = replace(work, services={k:2*v for k,v in service.items()}, wire=Wire(384, 204.),
                       backing_charges=(BackingCharge('MEMORY_HBM', 384),),
                       wave_services=tuple((p,w,2*v) for p,w,v in work.wave_services))
        address = tuple(
            Work(4., {'VALU':3.}, (2,), (('address', i),), issue={'VALU':3.},
                 wave_services=(('VALU',0,3.),('VALU',1,3.))) for i in range(2)
        )
        work.device_expansion = expand_memory(work, op, plan, [(compute, compute)]*2,
                                              wave_claims=(fixture()[2].wave_services,)*2, address_setup=address)
        release = cohort_wave_release(hw, work, op, plan, 16)
        self.assertIsNotNone(release)
        self.assertIs(release.fallback, work.device_expansion)
        parts = release.admit(work, (2,)).nodes
        self.assertEqual(parts[-1].outputs, (1,))
        self.assertEqual(parts[-2].outputs, (('wave-value', 1, 1),))
        self.assertEqual(len(parts[-2].inputs), 2)
        self.assertEqual(work_totals(parts), work_totals([work]))
        self.assertTrue(all(p.wire.read_key is None for p in parts if p.wire))
        self.assertEqual(sum(p.wire.bytes for p in parts if p.wire), 384)

    def test_worst_common_phase_charges_shared_line_once(self):
        proof = WaveLines((), (((0, 64),), ((64, 128),), ((0, 64),), ()), (1, 1, 1, 0), 16)
        admitted, depends, bounds, covered = wave_admissions(proof, 192)
        self.assertEqual(admitted, (128, 64, 0, 0))
        self.assertEqual(depends, ((), (0,), (0,), ()))
        self.assertEqual(bounds, (128, 128, 128, 0))
        self.assertEqual(covered, {2})
        self.assertIsNone(wave_admissions(proof, 128))

    def test_enumerated_addresses_keep_uniform_symbolic_origin(self):
        offsets = [Expr(i, (('pid', 512),)) for i in range(0, 512, 4)]
        geometry = [{'unknown_lanes': 0, 'active_lanes': 64, 'lines': 4}] * 2
        shape = bind_wave_lines(offsets, [True]*128, 4, geometry, 16)
        self.assertEqual(shape.spans, (((0, 256),), ((256, 512),)))
        self.assertIsNone(bind_wave_lines(offsets[:-1] + [Expr(508)], [True]*128, 4, geometry, 16))

    def test_start_and_response_are_distinct_and_alias_effect_is_retained(self):
        hw, op, work, plan = fixture()
        release = prepare_wave_load(hw, work, op, plan, 16)
        self.assertIsNotNone(release)
        parts = release.admit(work, (2,)).nodes
        addr0, mem0, addr1, mem1, returned1, whole = parts
        self.assertEqual(addr0.inputs, (('wave-value', 2, 0),))
        self.assertEqual(addr1.inputs, (('wave-value', 2, 1),))
        self.assertEqual(mem1.inputs, addr1.outputs)
        self.assertEqual(returned1.inputs, (mem1.outputs[0], mem0.outputs[0]))
        self.assertEqual(whole.outputs, work.outputs)
        self.assertEqual([n.wire.bytes for n in (mem0, mem1)], [128, 64])
        self.assertTrue(all(n.memory == work.memory and n.reads for n in (mem0, mem1)))
        self.assertEqual(work_totals([work]), work_totals(parts))

    def test_indirect_requests_own_their_returns_but_not_residency(self):
        hw, op, work, plan = fixture()
        rows = [dict(lines=n, unknown_lanes=0, active_lanes=64) for n in (1, 2)]
        requests = WaveRequests.from_geometry(rows)
        packet, = plan.issue_packets
        packet.pop('wave_line_spans')
        packet['wave_request_lines'] = requests

        hw.source_operand_frontiers = True
        release = bind_wave_memory(hw, work, op, plan, 16).wave_memory_release
        self.assertIsNotNone(release)
        parts = release.admit(work, (2,)).nodes
        addr0, mem0, addr1, mem1, whole = parts
        self.assertEqual((addr0.inputs, addr1.inputs),
                         ((('wave-value', 2, 0),), (('wave-value', 2, 1),)))
        self.assertEqual((mem0.inputs, mem1.inputs), (addr0.outputs, addr1.outputs))
        self.assertEqual([m.wire.bytes for m in (mem0, mem1)], [64, 128])
        self.assertEqual([m.latency for m in (mem0, mem1)], [200., 200.])
        self.assertTrue(all(m.memory == work.memory and m.wire.read_key is None
                            and m.wire.l2_reply_ticks is None and m.wire.cold_delivery_ticks is None
                            for m in (mem0, mem1)))
        self.assertEqual(whole.inputs, mem0.outputs + mem1.outputs)
        self.assertEqual(work_totals([work]), work_totals(parts))

        # Do not split a compulsory union, drop a stronger proof, or guess
        # a line count / OOB reply for a missing address or issuer.
        self.assertIsNone(requests.admit(128))
        keyed = replace(work, wire=replace(work.wire, read_key='certified'))
        self.assertIsNone(prepare_wave_load(hw, keyed, op, plan, 16))
        self.assertIsNone(WaveRequests.from_geometry([rows[0], dict(rows[1], unknown_lanes=1)]))
        self.assertIsNone(WaveRequests.from_geometry([rows[0], dict(rows[1], active_lanes=0, lines=0)]))

    def test_measured_phase_drain_belongs_to_its_own_wave(self):
        hw, op, work, plan = fixture()
        packet, = plan.issue_packets
        packet.update(calibrated_raw=190., phase_completion_delta=10.,
                      wave_phase_completion_deltas=(0., 10.))
        release = prepare_wave_load(hw, work, op, plan, 16)
        mem0, mem1 = [node for node in release.parts if node.reads]
        self.assertEqual((mem0.latency, mem1.latency), (190., 200.))
        self.assertEqual((mem0.wire.tail, mem1.wire.tail), (190., 200.))
        self.assertEqual(work_totals([work]), work_totals(release.parts))

    def test_cached_plane_translation_cannot_reuse_an_unrelated_fill(self):
        from cost_model_ttgir.core.source_read_reuse import ReadScope
        from cost_model_ttgir.models.ttgir.geometry_reuse import clone_summary
        from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan

        hw, op, work, synthetic = fixture()
        hw.immutable_read_scopes = {op.uid: ReadScope.CTA}
        packet, = synthetic.issue_packets
        plan = Plan(memory_base='a', issue_packets=[dict(packet, plan=Plan(latency=200.),
                                                        address_setup=Plan(latency=4.))])
        work = replace(work, wire=replace(work.wire, read_key='complete parent', read_scope=ReadScope.CTA))
        def keys(node, p):
            release = prepare_wave_load(hw, node, op, p, 16)
            return {part.wire.read_key for part in release.parts if part.wire and part.wire.read_key is not None}

        before = keys(work, plan)
        newer = clone_summary(plan, 5120)
        shifted_work = replace(work, memory=Region('global:a', (((), 5120, 5248),), True))
        after = keys(shifted_work, newer)
        self.assertEqual(before, {('global:a', (((), 0, 64),))})
        self.assertEqual(after, {('global:a', (((), 5120, 5184),))})
        self.assertTrue(before.isdisjoint(after))

    def test_small_workgroup_propagates_the_refinement_and_can_withdraw_it(self):
        hw, op, work, plan = fixture()
        grouped = WorkExpansion('vmem_requests', (Work(2., inputs=(2,), outputs=('packet',)),
                                                   Work(3., inputs=('packet',), outputs=(1,))))
        work = replace(work, device_expansion=grouped)
        release = prepare_wave_load(hw, work, op, plan, 16)
        load = replace(work, wave_memory_release=release)
        value = NS(uid=4, typ=op.results[0].typ)
        consume = NS(uid=4, opcode='arith.addf', operands=op.results, results=(value,))
        hw.p.operations += (consume,)
        compute = Work(4., {'VALU': 2.}, (1,), (4,), source_operation=4,
                       issue={'VALU': 2.}, wave_services=(('VALU', 0, 1.), ('VALU', 1, 1.)))
        nodes = expose_wave_frontiers(hw, [load, compute], [], 4)
        self.assertEqual([n.device_expansion.kind for n in nodes], ['wave_local', 'wave_local'])
        expanded, fallback, _, _ = packet_variants([(nodes, 1.)])
        self.assertIn(('wave-value', 1, 0), {v for n in expanded[0][0] for v in n.inputs})
        self.assertEqual(fallback[0][0], [*grouped.nodes, nodes[1]])

    def test_store_shared_line_waits_for_all_contributors(self):
        hw, op, work, plan = fixture()
        work = replace(work, reads=False, writes=True, outputs=())
        op.opcode = 'hcug.buffer_store'
        release = prepare_wave_store(hw, work, op, plan)
        self.assertIsNotNone(release)
        parts = release.admit(work, (2,)).nodes
        drains = {n.inputs: n.wire.bytes for n in parts if n.wire is not None}
        i0, i1 = [('store-wave-issued', op.uid, w) for w in range(2)]
        self.assertEqual(drains, {(i0,): 64, (i0, i1): 64, (i1,): 64})
        self.assertTrue(all(n.latency == 0. for n in parts if n.wire is not None))
        ack = [n for n in parts if n.outputs and n.outputs[0][0] == 'store-wave-ack']
        self.assertEqual([(n.inputs, n.latency) for n in ack], [((i0,), 198.), ((i1,), 198.)])
        self.assertEqual(work_totals([work]), work_totals(parts))
        self.assertEqual([n.memory for n in parts if n.writes], [work.memory, work.memory])
        # Holding one wave's VGPR live-in must block only that wave and
        # shared lines, while an overlapping reader still sees whole store.
        old_read = Work(75., memory=work.memory, reads=True)
        later_input = Work(100., outputs=(('wave-value', 2, 1),))
        subsequent = Work(0., outputs=('observed',), memory=work.memory, reads=True)
        cal = Schedule(trace_events=True)
        cal.run([old_read, later_input, *parts, subsequent])
        events = [x for x in cal.execution_events if x.resource == 'VMEM']
        self.assertEqual([x.start for x in events], [75., 100.])
        self.assertGreaterEqual(max(cal.values['observed'].values()), 300.)

    def test_overlapping_byte_writers_are_not_independent(self):
        proof = WaveLines((), (((0, 32),), ((16, 64),)), (1, 1), 16)
        self.assertIsNone(wave_store_groups(proof, 128))


class MaskedLoadTimeline(unittest.TestCase):
    def test_exact_runtime_mask_but_no_compile_time_elimination(self):
        hw = NS(p=NS(warps=3,wave_size=64,target='hip:gfx936'))
        op = NS(opcode='hcug.buffer_load', operands=(None, None, None), attrs={})
        bound = ['known_true']*64 + ['known_false']*128
        compiled = ['unresolved']*128 + ['known_false']*64
        self.assertEqual(masked_load_issue_waves(hw, op, 2, bound, compiled), (1,))
        bound[67] = 'unresolved'
        self.assertFalse(masked_load_issue_waves(hw, op, 2, bound, compiled))
        self.assertFalse(masked_load_issue_waves(hw, op, 2, bound[:-1], compiled))

    @patch('cost_model_ttgir.core.source_wave_memory.local_packet_reply_envelope', return_value=55.)
    def test_masked_reply_has_no_foreign_wave_or_backing_link(self, envelope):
        hw, op, work, plan = fixture()
        hw.p.warps = 3
        q = plan.issue_packets[0]
        q['wave_line_spans'] = WaveLines((), (((0,64),), ((64,128),), ()), (1,1,0), 16)
        q['oob_load_issue_waves'] = (2,)
        work = replace(work, services={'VMEM':3.,'VALU':4.5,'MEMORY_HBM':12.},
                       wave_services=(*work.wave_services,('VMEM',2,2.),('VALU',2,3.)))
        release = prepare_wave_load(hw, work, op, plan, 16)
        self.assertIsNotNone(release)
        pieces = release.admit(work, ()).nodes
        zero, = [p for p in pieces if p.oob_buffer_report]
        self.assertEqual(zero.inputs, (('vmem-wave-address',3,2),))
        self.assertEqual(zero.outputs, (('wave-value',1,2),))
        self.assertFalse(zero.reads or zero.memory or zero.backing_charges)
        self.assertEqual(zero.latency, 55.)
        self.assertEqual(sum(p.wire.bytes for p in pieces if p.wire), 192)
        self.assertEqual(work_totals([work]), work_totals(pieces))
        envelope.assert_called_once_with(hw, q, 3)

    def test_equal_addresses_still_diverge_from_the_oob_sentinel(self):
        offsets = [Expr(8)] * 64
        active = [True] + [False] * 63
        mask = ['known_true'] + ['known_false'] * 63
        self.assertTrue(masked_vaddr_diverges(offsets, active, mask))
        self.assertFalse(masked_vaddr_diverges(offsets, active, ['known_true'] + ['unresolved'] * 63))
        self.assertFalse(masked_vaddr_diverges(offsets, active, ['known_true'] + ['excluded_owner_or_shape'] * 63))
        self.assertFalse(masked_vaddr_diverges([Expr(1 << 31)] * 64, active, mask))

    @patch('cost_model_ttgir.core.source_wave_memory.local_packet_reply_envelope', return_value=None)
    def test_unpriced_local_zero_return_keeps_the_old_raw_clock(self, _):
        hw, op, work, plan = fixture()
        hw.p.warps = 3
        q = plan.issue_packets[0]
        q['wave_line_spans'] = WaveLines((), (((0,64),), ((64,128),), ()), (1,1,0), 16)
        q['oob_load_issue_waves'] = (2,)
        work = replace(work, wave_services=(*work.wave_services, ('VMEM',2,2.), ('VALU',2,3.)))
        release = prepare_wave_load(hw, work, op, plan, 16)
        parts = release.admit(work, ()).nodes
        result, = [p for p in parts if p.oob_buffer_report]
        self.assertEqual(result.latency, q['transfer_latency'])
        self.assertFalse(result.wire or result.backing_charges)
        self.assertEqual(work_totals([work]), work_totals(parts))

    def test_only_older_vmem_on_the_same_wave_orders_zero_result(self):
        def late(wave):
            return Work(120., {'VMEM':2.}, issue={'VMEM':2.}, counter='vmem',
                        logical_wave=wave, wave_services=(('VMEM',wave,2.),))
        masked = Work(30., {'VMEM':2.}, outputs=('zero',), issue={'VMEM':2.}, counter='vmem',
                      logical_wave=0, wave_services=(('VMEM',0,2.),), oob_buffer_report=True)
        use = Work(40., {'VALU':1.}, inputs=('zero',), logical_wave=0,
                   wave_services=(('VALU',0,1.),))
        p = WavePlacement(4,2,2.)
        same, _ = replay([([late(0), masked, use], 1.)], 1, 1, placement=p)
        sibling, _ = replay([([late(1), masked, use], 1.)], 1, 1, placement=p)
        self.assertEqual(same, 160.)
        self.assertEqual(sibling, 120.)

    @patch('cost_model_ttgir.core.source_wave_memory.local_packet_reply_envelope', return_value=55.)
    def test_same_cta_duplicate_retains_send_and_actual_fill_join(self, envelope):
        hw, op, work, plan = fixture()
        hw.buffer_cohort_capacity = 8192
        q = plan.issue_packets[0]
        q['wave_line_spans'] = WaveLines((), (((0,64),), ((0,64),)), (1,1), 64)
        work = replace(work, wire=Wire(64,204.), backing_charges=(BackingCharge('MEMORY_HBM',64),))
        release = prepare_wave_load(hw, work, op, plan, 64)
        pieces = release.admit(work, ()).nodes
        local, joined = [n for n in pieces if n.wave_vmem_reply]
        self.assertEqual(local.latency, 55.)
        self.assertFalse(local.backing_charges)
        self.assertIn(('wave-value',1,0), joined.inputs)
        self.assertIn(('vmem-wave-response',3,1), joined.inputs)
        self.assertEqual(joined.outputs, (('wave-value',1,1),))
        self.assertEqual(sum(n.wire.bytes for n in pieces if n.wire),64)
        envelope.assert_called_once_with(hw, q, 2)

    def test_nested_wave_parts_preserve_two_original_register_exports(self):
        from cost_model_ttgir.core.source_wave_memory import split_register_packet_waves
        hw, op, work, plan = fixture()
        p = plan.issue_packets[0]
        p['register_group'] = 0
        p['vector_elements'] = 2
        plan.issue_packets.append(dict(p, register_group=2))
        plan.packet_quota = object()
        seeds = [replace(work, outputs=(('device-packet',op.uid,i),),
                         services={'VMEM':2.,'MEMORY_HBM':12.}, wave_services=(('VMEM',0,2.),('VMEM',1,2.)))
                 for i in range(2)]
        old = WorkExpansion('vmem_requests', tuple(seeds) + (
            Work(0., inputs=tuple(p.outputs[0] for p in seeds), outputs=work.outputs),))
        full = replace(work, services={'VMEM':4.,'MEMORY_HBM':24.}, wire=Wire(384,204.),
                       backing_charges=(BackingCharge('MEMORY_HBM',384),), device_expansion=old)
        split = split_register_packet_waves(hw, full, op, plan, 16)
        self.assertIsNotNone(split)
        names = {v for part in split.nodes for v in part.outputs}
        self.assertTrue(all(('wave-value',s.outputs[0],0) in names and s.outputs[0] in names for s in seeds))
        self.assertEqual(work_totals(split.nodes), work_totals(old.nodes))


class ScalarWaveReport(unittest.TestCase):
    def test_exact_scalar_bill_per_wave_keeps_all_cold_requests(self):
        from cost_model_ttgir.core.calendar import replay_streaming_device
        from cost_model_ttgir.core.source_read_reuse import ReadScope
        from cost_model_ttgir.core.source_vmem_response import PLAIN_GLOBAL_SCALAR
        from cost_model_ttgir.core.source_wave_memory import prepare_scalar_wave_load

        hw = NS(p=NS(warps=2))
        wire = Wire(128, 100., report_kind=PLAIN_GLOBAL_SCALAR, read_key='line',
                    read_scope=ReadScope.CTA, l2_reply_ticks=20.)
        root = Work(100., {'VMEM':2., 'MEMORY_HBM':4.}, (0,), (1,),
                    memory=Region('global:a', (((),0,2),), True), reads=True, wire=wire,
                    backing_charges=(BackingCharge('MEMORY_HBM',128),),
                    issue={'VMEM':1., 'MEMORY_HBM':4.}, completion={'MEMORY_HBM':4.},
                    wave_services=(('VMEM',0,1.), ('VMEM',1,1.)))
        proof = prepare_scalar_wave_load(hw, root)
        parts = proof.admit(root, {0}).nodes
        self.assertEqual([p.outputs[0] for p in parts[:-1]], [('wave-value',1,0), ('wave-value',1,1)])
        self.assertEqual([p.inputs for p in parts[:-1]], [(('wave-value',0,0),), (('wave-value',0,1),)])
        self.assertEqual([p.wire.bytes for p in parts[:-1]], [64,64])
        self.assertEqual(work_totals(parts), work_totals([root]))
        self.assertEqual(parts[-1].outputs, (1,))
        self.assertEqual(parts[-1].inputs, tuple(p.outputs[0] for p in parts[:-1]))

        follow = replace(root, inputs=(1,), outputs=(2,))
        local = proof.admit(root, ()).nodes
        later = prepare_scalar_wave_load(hw, follow).admit(follow, {1}).nodes
        _, history = replay_streaming_device([([*local,*later],1.)], 1,1,1,
                    placement=WavePlacement(4,2,2.), read_capacity=4096, l2_rate=1./64.)
        self.assertEqual(history['device_port_work'], {'MEMORY_HBM':4., 'MEMORY_L2':2.})
        self.assertEqual(history['l2_response_retimed_reads'], 2)
        self.assertIsNone(prepare_scalar_wave_load(hw, replace(root, wire=replace(wire, bytes=64))))
        self.assertIsNone(prepare_scalar_wave_load(hw, replace(root, wave_services=root.wave_services[:1])))
