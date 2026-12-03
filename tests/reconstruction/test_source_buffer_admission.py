"""Raw-buffer admission and transaction service are separate endpoints."""
from dataclasses import replace
import unittest
from types import SimpleNamespace

from cost_model_ttgir.core.hardware import Hardware
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_access import _line_union, price_buffer_cohort
from cost_model_ttgir.models.memory_service import BackingCharge, PacketTraffic, packet_factors
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan


class BufferAdmission(unittest.TestCase):
    def test_raw_scatter_keeps_all_backing_lines_but_admits_one_wave_instruction(self):
        hw = object.__new__(Hardware)
        hw.topology = lambda *a, **k: {'factor': 32., 'evidence': 'serialized_transaction_cohorts'}
        waves = [{'active_lanes': 64, 'lines': 64, 'phase32_lines': 64},
                 {'active_lanes': 0, 'lines': 0, 'phase32_lines': 0}]
        kwargs = dict(width=2, store=False, waves=waves, cache='HBM', path='buffer')
        self.assertEqual(packet_factors(hw, **kwargs), {0: 32.})
        self.assertEqual(packet_factors(hw, **kwargs, admission=hw.raw_buffer_admission), {0: 1.})
        self.assertEqual(packet_factors(hw, **dict(kwargs, store=True),
                                        admission=hw.raw_buffer_admission), {0: 1.})
        traffic = PacketTraffic()
        traffic.add(waves, 2, 1, unknown=True)
        self.assertEqual(traffic.quantities(0), {False: 4096})

    def test_condition_matched_enqueue_measurement_is_preserved(self):
        hw = object.__new__(Hardware)
        hw.topology = lambda *a, **k: {'factor': .97, 'evidence': 'measured_exact_geometry'}
        self.assertEqual(hw.raw_buffer_admission(4, 64, 64, 'HBM', 64), .97)

    def test_phase_drain_uses_only_equal_line_equal_count_rows(self):
        hw = object.__new__(Hardware)
        hw.number = lambda row, key: float(row[key])
        rows = [{'pattern': 'contiguous', 'phase32_lines_touched': '2', 'instructions': '16',
                 'total_median': '1310', 'drain_median': '576'},
                {'pattern': 'permuted', 'phase32_lines_touched': '4', 'instructions': '32',
                 'total_median': '1310', 'drain_median': '576'},
                {'pattern': 'permuted', 'phase32_lines_touched': '4', 'instructions': '16',
                 'total_median': '1372', 'drain_median': '674'}]
        hw.rows = lambda _, **kw: rows if (kw['width_bytes'], kw['lines_touched'], kw['op']) == (2, 2, 'load') else []
        self.assertEqual(hw.raw_buffer_phase_tail(2, 2, 4), 62 / 16)
        self.assertEqual(hw.raw_buffer_phase_tail(2, 2, 2), 0.)
        self.assertEqual(hw.raw_buffer_phase_tail(4, 2, 4), 0.)
        self.assertEqual(hw.raw_buffer_phase_tail(2, 2, 4, store=True), 0.)

    def test_independent_affine_families_do_not_share_unproved_phase(self):
        self.assertEqual(_line_union([((), 0, 32), ((), 16, 48)], 64), 64)
        self.assertEqual(_line_union([((), 0, 32), ((('pid', 128),), 0, 32)], 64), 128)
        self.assertEqual(_line_union([((('pid', 16),), 0, 40)], 64), 128)

    def test_cohort_line_fill_changes_only_transport(self):
        def service(count, direction, level, units, primitive):
            return 'MEMORY_' + level, count / 64, {'physical_channel_lower_ticks': count / 64}

        hw = SimpleNamespace(buffer_cohort_capacity=64, p=SimpleNamespace(warps=4), active_cus=1,
            instance={'provenance': {'compiler_buffer_bindings': {'input': {'storage': 'device-input'}}}},
            arguments={'input': SimpleNamespace(alignment=64)},
            cal=SimpleNamespace(memory_service_contract=SimpleNamespace(bound=service)))
        op = SimpleNamespace(opcode='hcug.buffer_load', attrs={})
        geometry = [{'waves': [{'active_lanes': 16}] * 4, 'address_ranges': [{'terms': (), 'lower': 8 * group,
                     'upper': 8 * (group + 1)}], 'register_group': group, 'unknown_control': True} for group in (0, 1)]
        plan = Plan(latency=440., demand={'VMEM': 8., 'MEMORY_HBM': 8.}, memory_base='input', reads=True,
                    lookups=[{'kind': 'vmem_load', 'primitive': 'buffer_load_dword'}], geometry=geometry,
                    issue_packets=[{'register_group': r} for r in (0, 1)],
                    backing_charges=(BackingCharge('MEMORY_HBM', 512),))
        region = Region('global:device-input', (((), 0, 16),), True)
        priced = price_buffer_cohort(hw, op, plan, region, 4)
        self.assertEqual(priced.backing_charges, (BackingCharge('MEMORY_HBM', 64), BackingCharge('MEMORY_L2', 64)))
        self.assertEqual(priced.latency, plan.latency)
        self.assertEqual(priced.demand['VMEM'], plan.demand['VMEM'])
        self.assertIs(priced.issue_packets, plan.issue_packets)
        # BF16 elements in a wide emitted packet are still eligible; it is
        # the actual request width, not the element width, that matters.
        self.assertEqual(price_buffer_cohort(hw, op, plan, region, 2).backing_charges,
                         priced.backing_charges)
        for primitive in ('buffer_load_ubyte', 'buffer_load_sbyte', 'buffer_load_ushort', 'buffer_load_sshort'):
            with self.subTest(primitive=primitive):
                narrow = replace(plan, lookups=[{'kind': 'vmem_load', 'primitive': primitive}])
                self.assertIs(price_buffer_cohort(hw, op, narrow, region, 2), narrow)
        self.assertIs(price_buffer_cohort(hw, op, plan, Region(region.storage, region.spans, False), 4), plan)
        hw.buffer_cohort_capacity = 32
        self.assertIs(price_buffer_cohort(hw, op, plan, region, 4), plan)

    def test_narrow_wave_reuse_preserves_feasible_mask_and_cold_return(self):
        def service(count, direction, level, units, primitive):
            return 'MEMORY_' + level, count / 64, {'physical_channel_lower_ticks': count / 64}

        hw = SimpleNamespace(buffer_cohort_capacity=64, active_cus=1,
            instance={'provenance': {'compiler_buffer_bindings': {'input': {'storage': 'input'}}}},
            arguments={'input': SimpleNamespace(alignment=64)},
            cal=SimpleNamespace(memory_service_contract=SimpleNamespace(bound=service)))
        op = SimpleNamespace(opcode='hcug.buffer_load', attrs={})
        geometry = [
            {'waves': [{'active_lanes': 1}] * 4, 'register_group': group, 'unknown_control': True,
             'runtime_mask_bound': {'upper_activation': 'all non-excluded owners'},
             'address_ranges_complete': True,
             'address_ranges': [{'terms': (), 'lower': address, 'upper': address + 8}]}
            for group, address in enumerate((0, 128))
        ]
        plan = Plan(latency=440., demand={'VMEM': 8., 'MEMORY_HBM': 8.}, memory_base='input', reads=True,
                    lookups=[{'kind': 'vmem_load', 'primitive': 'buffer_load_ushort'}], geometry=geometry,
                    issue_packets=[{'register_group': 0}, {'register_group': 1}],
                    backing_charges=(BackingCharge('MEMORY_HBM', 512),))
        region = Region('global:input', (((), 0, 8), ((), 128, 136)), True)
        priced = price_buffer_cohort(hw, op, plan, region, 2)
        self.assertEqual(priced.backing_charges, (BackingCharge('MEMORY_HBM', 128),))
        self.assertEqual(priced.latency, 440.)
        self.assertEqual(priced.demand['VMEM'], 8.)
        self.assertIs(priced.issue_packets, plan.issue_packets)
        self.assertEqual(priced.packet_quota.by_packet, (64, 64))

        # A second register request may have a different predicate and
        # cannot use the first as evidence of a completed line fill.
        overlapping = replace(plan, geometry=[geometry[0], dict(geometry[1], address_ranges=geometry[0]['address_ranges'])])
        separate = price_buffer_cohort(hw, op, overlapping, Region(region.storage, (((), 0, 8),), True), 2)
        self.assertEqual(separate.backing_charges, (BackingCharge('MEMORY_HBM', 128),))
        self.assertEqual(separate.packet_quota.by_packet, (64, 64))
        self.assertIsNone(separate.mixed_cohort_quota)

        shared = replace(overlapping, issue_packets=[
            dict(packet, conditional_line_spans=(((), 0, 8, (0,)),))
            for packet in overlapping.issue_packets
        ])
        shared_region = Region(region.storage, (((), 0, 8),), True)
        reused = price_buffer_cohort(hw, op, shared, shared_region, 2)
        self.assertEqual(reused.backing_charges, (BackingCharge('MEMORY_HBM', 64), BackingCharge('MEMORY_L2', 64)))
        self.assertEqual(reused.mixed_cohort_quota, ((64, 0, (), False), (0, 64, (0,), True)))
        distinct = replace(shared, issue_packets=[shared.issue_packets[0],
                           dict(shared.issue_packets[1], conditional_line_spans=(((), 0, 8, (1,)),))])
        self.assertEqual(price_buffer_cohort(hw, op, distinct, shared_region, 2).backing_charges,
                         separate.backing_charges)

    def test_single_wave_register_packets_keep_their_issue_but_reuse_proved_lines(self):
        def service(count, direction, level, units, primitive):
            return 'MEMORY_' + level, count / 64, {'physical_channel_lower_ticks': count / 64}

        hw = SimpleNamespace(buffer_cohort_capacity=64, p=SimpleNamespace(warps=1), active_cus=1,
            instance={'provenance': {'compiler_buffer_bindings': {'input': {'storage': 'device-input'}}}},
            arguments={'input': SimpleNamespace(alignment=64)},
            cal=SimpleNamespace(memory_service_contract=SimpleNamespace(bound=service)))
        op = SimpleNamespace(opcode='hcug.buffer_load', attrs={})
        geometry = [dict(waves=[{'active_lanes':1}], register_group=r, address_ranges_complete=True,
                         address_ranges=[{'terms': (), 'lower': 4*r, 'upper': 4*(r+1)}]) for r in range(16)]
        plan = Plan(latency=440., demand={'VMEM':32., 'MEMORY_HBM':16.}, memory_base='input', reads=True,
                    lookups=[{'kind':'vmem_load', 'primitive':'buffer_load_dword'}], geometry=geometry,
                    issue_packets=[{'register_group':r} for r in range(16)],
                    backing_charges=(BackingCharge('MEMORY_HBM', 1024),))
        region = Region('global:device-input', (((), 0, 64),), True)
        priced = price_buffer_cohort(hw, op, plan, region, 4)
        self.assertEqual(priced.backing_charges, (BackingCharge('MEMORY_HBM', 64), BackingCharge('MEMORY_L2', 960)))
        self.assertEqual(priced.mixed_cohort_quota, ((64, 0, (), False),) + ((0, 64, (0,), True),)*15)
        self.assertEqual(priced.latency, plan.latency)
        self.assertEqual(priced.demand['VMEM'], plan.demand['VMEM'])
        self.assertIs(priced.issue_packets, plan.issue_packets)
        geometry[0]['unknown_control'] = True
        self.assertIs(price_buffer_cohort(hw, op, plan, region, 4), plan)
