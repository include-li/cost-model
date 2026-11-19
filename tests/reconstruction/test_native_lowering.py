"""Actual encoded address segments and implicit accumulator dependencies."""
import json
from types import SimpleNamespace
import unittest

from cost_model_mix.core.algebra import Work,Schedule
from cost_model_mix.core.machine import full_width_packets, instruction_memory
from cost_model_mix.core.memory import Region
from cost_model_mix.models.bank_conflicts import phase_bound
from cost_model_mix.models.native.extract import parse_assembly
from cost_model_mix.models.native.native_lds import native_lds_geometry


HEADER=''' .amdgcn_target "amdgcn-amd-amdhsa--gfx936:xnack-"
 .amdhsa_system_vgpr_workitem_id 0
'''


def native(body):
    text=HEADER+body;instructions=parse_assembly(text,[])[0]
    rows,proof=native_lds_geometry(text,instructions,1)
    return instructions,rows,proof


class NativeLoweringFacts(unittest.TestCase):
    def calibration(self):
        row={'phase_groups':json.dumps([list(range(32)),list(range(32,64))]),'width_bytes':4}
        return SimpleNamespace(rows=lambda name,**conditions:[row] if conditions.get('instruction') in ('ds_read_b32','ds_write_b32') else [])

    def test_wave_uniform_global_address_does_not_require_debug_match(self):
        from cost_model_mix.models.native.native_lds import native_address_geometry
        body = ('v_mov_b32 v17, 0\n'
                'global_load_dword v9, v17, s[0:1]\n'
                'global_load_dword v10, v6, s[0:1]\ns_endpgm')
        inst = parse_assembly(body, [])[0]
        asm = '.amdgcn_target "amdgcn-amd-amdhsa--gfx936"\n.amdhsa_system_vgpr_workitem_id 0\n' + body
        _, rows, _ = native_address_geometry(asm, inst, 1)
        w, = rows[1]['waves']
        self.assertEqual(w['active_lanes'], 64)
        self.assertLessEqual(w['lines'], 2)  # SGPR base alignment is unknown.
        self.assertNotIn(2, rows)

    def test_ttgir_low_word_proof_is_closed_under_multiply_not_shift(self):
        from cost_model_mix.models.ttgir.scalar_memory import low_word_load
        from cost_model_mix.models.ttgir.ttgir_ir import Reader
        from collections import defaultdict
        for operator, expected in (('muli', True), ('shrui', False)):
            program = Reader('module attributes {"ttg.num-warps" = 1 : i32} {\n'
                             'tt.func public @k(%ptr: !tt.ptr<i64>, %r: i64) {\n'
                             '%x = tt.load %ptr : !tt.ptr<i64>\n'
                             f'%p = arith.{operator} %x, %r : i64\n'
                             '%q = arith.trunci %p : i64 to i32\n'
                             'tt.return\n}\n}').read()
            graph = defaultdict(list)
            for op in program.operations:
                for i, value in enumerate(op.operands):
                    graph[value.uid].append((op, i))
            load = next(op for op in program.operations if op.opcode == 'tt.load')
            self.assertEqual(low_word_load(load, graph), expected)

    def test_ttgir_smem_entry_proof_stops_at_a_possible_clobber(self):
        from cost_model_mix.models.ttgir.scalar_memory import entry_scalar_loads
        from cost_model_mix.models.ttgir.ttgir_ir import Reader
        program = Reader('module attributes {"ttg.num-warps" = 1 : i32} {\n'
                         'tt.func public @k(%ptr: !tt.ptr<f32>, %i: i32, %value: f32) {\n'
                         '%p = tt.addptr %ptr, %i : !tt.ptr<f32>, i32\n'
                         '%before = tt.load %p : !tt.ptr<f32>\n'
                         'tt.store %ptr, %value : !tt.ptr<f32>\n'
                         '%after = tt.load %p : !tt.ptr<f32>\n'
                         'tt.return\n}\n}').read()
        before, after = (op for op in program.operations if op.opcode == 'tt.load')
        self.assertEqual(entry_scalar_loads(program, lambda v: v.argument), {before.uid})
        self.assertNotIn(after.uid, entry_scalar_loads(program, lambda v: v.argument))
        self.assertEqual(entry_scalar_loads(program, lambda _: False), set())

    def test_smem_uses_scalar_registers_and_lgkm_counter(self):
        load, wait, use = parse_assembly('s_load_dwordx16 s[8:23], s[0:1], 0x0\n'
                                         's_waitcnt lgkmcnt(0)\n'
                                         's_add_u32 s5, s22, 1', [])[0]
        self.assertEqual((load.kind, load.width), ('smem_load', 64))
        self.assertEqual(load.uses, ('s0', 's1'))
        self.assertEqual(wait.deps, (load.index,))
        self.assertIn(load.index, use.deps)

    def test_dual_offsets_use_element_size_and_st64_scaling(self):
        for suffix,offsets in (('b32',[8,68]),('st64_b32',[512,4352]),
                               ('b64',[16,136]),('st64_b64',[1024,8704])):
            opcode='ds_read2'+('_' if suffix.startswith('b') else '')+suffix
            instructions,rows,proof=native('v_lshlrev_b32 v4,2,v0\n'+opcode+' v[1:4],v4 offset0:2 offset1:17\ns_endpgm')
            row=next(iter(rows.values()))
            self.assertEqual(row['dual_byte_offsets'],offsets)
            self.assertNotIn('lds_lane_offsets',row)
            self.assertEqual([part['lds_lane_offsets'][0]['constant'] for part in row['lds_segments']],offsets)
            self.assertEqual(proof['native_access_count'],1)

    def test_dual_bank_degree_keeps_real_conflicts_and_common_rotations(self):
        for shift,expected in ((2,1),(7,32)):
            for operation in ('read','write'):
                opcode='ds_'+operation+'2st64_b32'
                operands='v[1:2],v4' if operation=='read' else 'v4,v1,v2'
                _,rows,_=native(f'v_lshlrev_b32 v4,{shift},v0\n{opcode} {operands} offset1:4\ns_endpgm')
                result=phase_bound(self.calibration(),opcode,next(iter(rows.values())),write_broadcast=operation=='write')
                self.assertEqual(result['factor'],expected)
                self.assertEqual(result['evidence'],'dual_address_word_phase_envelope')

    def test_unknown_dual_address_does_not_become_conflict_free(self):
        _,rows,_=native('buffer_load_dword v4,v0,s[0:3],0 offen\nds_read2st64_b32 v[1:2],v4 offset1:4\ns_endpgm')
        self.assertEqual(rows,{})
        self.assertEqual(phase_bound(self.calibration(),'ds_read2st64_b32',None)['factor'],64)

    def test_memory_hazards_keep_two_noncontiguous_ranges(self):
        instructions,rows,_=native('v_lshlrev_b32 v4,2,v0\nds_write2st64_b32 v4,v1,v2 offset1:4\ns_endpgm')
        inst=next(inst for inst in instructions if inst.kind=='lds_store')
        memory=instruction_memory(inst,None,rows[inst.index],{})
        self.assertTrue(memory.complete)
        self.assertFalse(memory.overlaps(Region('shared:native_LDS',(((),512,516),),True)))
        self.assertTrue(memory.overlaps(Region('shared:native_LDS',(((),1024,1028),),True)))

    def test_counter_sharing_is_not_a_memory_alias(self):
        inst=parse_assembly('ds_bpermute_b32 v0,v1,v2',[])[0][0]
        self.assertEqual(instruction_memory(inst,None,None,{}),'')

    def test_vcc_sgpr_carry_and_exec_are_distinct_native_dependencies(self):
        text = """v_cmp_gt_u32_e64 s[4:5], v1, v2
v_cndmask_b32_e64 v0, v1, v2, s[4:5]
v_cmp_gt_u32_e32 vcc, v1, v2
v_cndmask_b32_e32 v0, v1, v2
v_add_co_u32_e64 v0, s[4:5], v1, v2
v_addc_co_u32_e64 v0, vcc, v1, v2, s[4:5]
v_cmpx_gt_u32_e64 s[2:3], v1, v2
s_xor_b32 s7, s3, s4
s_endpgm"""
        inst, _, _ = parse_assembly(text, [])
        self.assertEqual(inst[0].defs, ('s4', 's5'))
        self.assertEqual(set(inst[1].uses), {'v1', 'v2', 's4', 's5', 'exec'})
        self.assertEqual(inst[2].defs, ('vcc',))
        self.assertIn('vcc', inst[3].uses)
        self.assertEqual(inst[4].defs, ('v0', 's4', 's5'))
        self.assertNotIn('s4', inst[4].uses)
        self.assertEqual(inst[5].defs, ('v0', 'vcc'))
        self.assertIn('s4', inst[5].uses)
        self.assertIn('exec', inst[6].defs)
        self.assertIn('scc', inst[7].defs)

    def test_independent_packet_owners_do_not_share_one_fifo(self):
        from cost_model_mix.models.memory_service import packet_frontier
        ready = [0., 0.]
        early = packet_frontier(ready, {0: 1.}, 30., {('VMEM', 0): 8.})
        parallel = packet_frontier(ready, {1: 1.}, 30., {('VMEM', 1): 5.})
        same_wave = packet_frontier(ready, {0: 1.}, 30., {('VMEM', 0): 2.})
        self.assertEqual((early, parallel, same_wave, ready), (30., 30., 38., [10., 5.]))

    def test_native_channel_prices_full_and_tail_launch_classes_separately(self):
        from cost_model_mix.core.machine import memory_packet_work
        from cost_model_mix.models.memory_geometry import merge_domain_geometry
        from cost_model_mix.models.native.memory_alignment import MemoryGeometryIndex

        class Channel:
            def bound(self, size, *args, full_packets):
                return 'MEMORY_HBM', size / (4 if full_packets else 2), {'channel_condition': str(full_packets)}

        scene = lambda lanes, lines: {'kind': 'vmem_load', 'width': 8, 'base': '%p',
                                      'waves': [{'active_lanes': lanes, 'lines': lines, 'phase32_lines': lines}]}
        full, tail = scene(64, 8), scene(32, 4)
        geom, = merge_domain_geometry([([full], .75, 0), ([tail], .25, 1)])
        self.assertEqual(geom['waves'][0]['active_lanes'], 56.)
        self.assertEqual(len(geom['packet_domains']), 2)
        self.assertNotIn('packet_domains', MemoryGeometryIndex.bound([geom, full]))
        hardware = SimpleNamespace(device={'wave_size': 64}, memory_service_contract=Channel(),
                                   topology=lambda width, store, lanes, lines, **kw: {'factor': float(lanes == 32) + 1.})
        inst = SimpleNamespace(kind='vmem_load', opcode='buffer_load_dwordx2', width=8)
        total, peak, raw, size, service, issue, _ = memory_packet_work(
            hardware, inst, geom['waves'], 1, 'HBM', SimpleNamespace(active_compute_units_estimate=1), geom)
        self.assertEqual((total, peak, raw, size), (1.25, 2., 2., 448.))
        self.assertEqual((service['MEMORY_HBM'], issue['MEMORY_HBM']), (128., 128.))

    def test_source_packet_service_does_not_merge_uncompleted_requests(self):
        from cost_model_mix.models.memory_service import PacketTraffic
        traffic = PacketTraffic()
        complete = {'active_lanes': 64, 'lines': 8, 'phase32_lines': 8}
        self.assertTrue(traffic.add([complete], 8, 1))
        self.assertTrue(traffic.add([complete], 8, 1))
        self.assertEqual(traffic.quantities(compulsory=512), {True: 1024.})
        self.assertEqual(traffic.quantities(compulsory=1088), {True: 1024., False: 64.})

    def test_source_runtime_contiguity_cannot_restore_lost_compiler_axis_info(self):
        from cost_model_mix.models.ttgir.ttgir_hardware import pessimistic_axis_info

        def value(opcode, *operands, text=''):
            return SimpleNamespace(producer=SimpleNamespace(opcode=opcode, operands=operands, text=text))

        joined = value('tt.join')
        reshaped = value('tt.reshape', joined)
        truncated = value('arith.trunci', reshaped)
        self.assertTrue(pessimistic_axis_info(truncated, 'tt.contiguity'))
        self.assertTrue(pessimistic_axis_info(reshaped, 'tt.constancy'))
        self.assertFalse(pessimistic_axis_info(value('arith.addi', reshaped), 'tt.contiguity'))
        self.assertFalse(pessimistic_axis_info(value('tt.reshape', joined, text='tt.contiguity=4'), 'tt.contiguity'))

    def test_backing_channel_condition_requires_proved_full_packets(self):
        wave = {'active_lanes': 64, 'lines': 16, 'phase32_lines': 16}
        self.assertTrue(full_width_packets([wave, wave], 64, 16, 2))
        self.assertFalse(full_width_packets([wave, dict(wave, active_lanes=48)], 64, 16, 2))
        self.assertFalse(full_width_packets([wave, dict(wave, phase32_lines=17)], 64, 16, 2))
        self.assertFalse(full_width_packets([wave], 64, 16, 2))
        self.assertFalse(full_width_packets(None, 64, 16, 1))

    def test_implicit_fmac_matches_explicit_accumulator_dependencies(self):
        def clocks(opcode):
            assembly='\n'.join((opcode+' v0,v1,v2'+(',v0' if opcode=='v_fma_f32' else '')) for _ in range(16))
            instructions=parse_assembly(assembly,[])[0]
            self.assertTrue(all('v0' in inst.uses for inst in instructions))
            work=[Work(4.,{'VALU':1.},inst.uses,inst.defs,in_order=True) for inst in instructions]
            return max(Schedule().run(work).finish.values())
        for opcode in ('v_mac_f32','v_fmac_f32','v_fma_f32'):
            self.assertEqual(clocks(opcode),64.)


if __name__=='__main__':
    unittest.main()
