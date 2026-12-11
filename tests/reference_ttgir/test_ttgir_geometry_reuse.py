import unittest
from dataclasses import asdict
from unittest.mock import patch
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_ttgir.models.ttgir.affine_memory import affine_memory
from cost_model_ttgir.models.ttgir.geometry import Expr
from cost_model_ttgir.models.ttgir.geometry_reuse import clone_summary,translation_key,interval
from cost_model_ttgir.models.ttgir.ttgir_wave_lines import WaveLines, wave_admissions
from test_ttgir_hardware import ir,blocked,PrimitiveFixture

BODY='''    %pid = tt.get_program_id x : i32
    %block = arith.constant 256 : i32
    %total = arith.constant 1024 : i32
    %base = arith.muli %pid, %block : i32
    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %b = tt.splat %base : i32 -> tensor<256xi32, #b>
    %idx = arith.addi %b, %r : tensor<256xi32, #b>
    %n = tt.splat %total : i32 -> tensor<256xi32, #b>
    %mask = arith.cmpi slt, %idx, %n : tensor<256xi32, #b>
    %pointers = tt.splat %p : !tt.ptr<bf16> -> tensor<256x!tt.ptr<bf16>, #b>
    %ptr = tt.addptr %pointers, %idx : tensor<256x!tt.ptr<bf16>, #b>, tensor<256xi32, #b>
    %v = tt.load %ptr, %mask : tensor<256x!tt.ptr<bf16>, #b>
    tt.return'''


class GeometryReuseTests(unittest.TestCase):
    def test_affine_waves_preserve_prefix_mask_alignment_and_store_owners(self):
        body = BODY.replace('256', '32').replace('1024', '51')
        body = body.replace('    tt.return', '''    tt.store %ptr, %v, %mask : tensor<32x!tt.ptr<bf16>, #b>
    tt.return''')
        body = body.replace('%base = arith.muli %pid, %block', '%base = arith.subi %block, %pid')
        program = Reader(ir(body, blocked(2, 2), warps=2)).read()
        calibration = PrimitiveFixture()
        calibration.packet_geometry = True
        for op in (op for op in program.operations if op.opcode in ('tt.load', 'tt.store')):
            hw = HardwareInference(program, calibration, pid=(1, 0, 0), grid=(2, 1, 1))
            typ, pointers, mask, _, _ = hw._memory_spec(op)
            proof = affine_memory(hw, typ, pointers, mask, hw.layout(typ))
            self.assertIsNotNone(proof)
            self.assertEqual(proof.base_bytes.known(), 62)
            fast = hw.memory(op)
            with patch('cost_model_ttgir.models.ttgir.affine_memory.affine_memory', return_value=None):
                reference = hw.memory(op)
            self.assertEqual(asdict(fast), asdict(reference))
            self.assertEqual(fast.geometry[0]['waves'][0]['offset_min'], 62)
            if op.opcode == 'tt.store':
                stores = sum(row['vector_elements'] * sum(wave['active_lanes'] for wave in row['waves'])
                             for row in fast.geometry if 'waves' in row)
                self.assertEqual(stores, 20)

    def test_wrapping_coordinate_addition_keeps_lane_address_analysis(self):
        body = BODY.replace('%base = arith.muli %pid, %block : i32', '%base = arith.constant 2147483647 : i32')
        program = Reader(ir(body, blocked())).read()
        hw = HardwareInference(program, PrimitiveFixture())
        load = next(op for op in program.operations if op.opcode == 'tt.load')
        typ, pointers, _, _, _ = hw._memory_spec(load)
        self.assertIsNone(affine_memory(hw, typ, pointers, None, hw.layout(typ)))

    def test_affine_waves_keep_all_symbolic_base_phases(self):
        body = BODY.replace('%base = arith.muli %pid, %block', '%base = arith.addi %pid, %block')
        program = Reader(ir(body.replace('tt.load %ptr, %mask', 'tt.load %ptr'), blocked())).read()
        load = next(op for op in program.operations if op.opcode == 'tt.load')
        hw = HardwareInference(program, PrimitiveFixture(), pid=(Expr.symbol('program_id:0'), 0, 0), grid=(2, 1, 1))
        typ, pointers, _, _, _ = hw._memory_spec(load)
        proof = affine_memory(hw, typ, pointers, None, hw.layout(typ))
        self.assertEqual(proof.granule, 2)
        fast = hw.memory(load)
        with patch('cost_model_ttgir.models.ttgir.affine_memory.affine_memory', return_value=None):
            reference = hw.memory(load)
        self.assertEqual(asdict(fast), asdict(reference))
        self.assertEqual(fast.geometry[0]['waves'][0]['lines'], 3)

    def test_aligned_translation_rebinds_all_absolute_geometry(self):
        p=Reader(ir(BODY,blocked())).read();cal=PrimitiveFixture();cache={}
        load=next(op for op in p.operations if op.opcode=='tt.load')
        for pid in (0,3,1,2):
            h=HardwareInference(p,cal,pid=(pid,0,0),grid=(4,));h.analysis_facts=cache
            fresh=HardwareInference(p,cal,pid=(pid,0,0),grid=(4,))
            self.assertIsNotNone(translation_key(h,load))
            self.assertEqual(asdict(h.plan(load)),asdict(fresh.plan(load)))
        self.assertEqual(len(cache),1)

    def test_reused_packet_moves_absolute_wave_addresses_but_not_service(self):
        source = WaveLines((('row', 512),), (((0, 64),), ((64, 128),), ()), (1, 1, 0), 16)
        row = {'waves': [{'offset_min': 0}, {'offset_min': 64}, {}],
               'address_ranges': [{'terms': source.terms, 'lower': 0, 'upper': 128}]}
        packet = {'plan': Plan(demand={'VMEM': 2}, geometry=[row]), 'wave_line_spans': source}
        original = Plan(geometry=[row], issue_packets=[packet])
        translated = clone_summary(original, 5120)
        moved, = translated.issue_packets
        self.assertEqual(moved['wave_line_spans'].spans, (((5120, 5184),), ((5184, 5248),), ()))
        self.assertEqual(moved['wave_line_spans'].terms, source.terms)
        self.assertEqual(moved['plan'].geometry[0]['address_ranges'], [
            {'terms': source.terms, 'lower': 5120, 'upper': 5248}])
        self.assertEqual(moved['plan'].demand, packet['plan'].demand)
        self.assertEqual(wave_admissions(moved['wave_line_spans'], 192), wave_admissions(source, 192))
        self.assertEqual(clone_summary(translated, -5120).issue_packets[0]['wave_line_spans'], source)
        self.assertIs(original.issue_packets[0]['wave_line_spans'], source)
        self.assertIsNone(clone_summary(original, 16).issue_packets[0]['wave_line_spans'])
        self.assertIsNone(clone_summary(original, -64).issue_packets[0]['wave_line_spans'])

    def test_partial_tail_cannot_reuse_full_domain_mask(self):
        p=Reader(ir(BODY,blocked())).read();load=next(op for op in p.operations if op.opcode=='tt.load')
        h=HardwareInference(p,PrimitiveFixture(),pid=(0,0,0),grid=(5,))
        self.assertIsNone(translation_key(h,load))
        mask=next(v for v in p.values.values() if v.name=='%mask')
        self.assertEqual(interval(h,mask),(0,1))

    def test_different_byte_alignment_does_not_share_summary(self):
        p=Reader(ir(BODY.replace('%base = arith.muli %pid, %block : i32','%base = arith.addi %pid, %pid : i32'),blocked())).read()
        load=next(op for op in p.operations if op.opcode=='tt.load');cal=PrimitiveFixture();cache={}
        keys=[]
        for pid in (0,1):
            h=HardwareInference(p,cal,pid=(pid,0,0),grid=(4,));h.analysis_facts=cache
            keys.append(translation_key(h,load)[0]);h.plan(load)
        self.assertNotEqual(*keys);self.assertEqual(len(cache),2)

    def test_epoch_and_bound_context_never_use_unbound_plan_facts(self):
        p=Reader(ir(BODY,blocked())).read();load=next(op for op in p.operations if op.opcode=='tt.load')
        h=HardwareInference(p,PrimitiveFixture(),grid=(4,));h.analysis_facts={}
        h.eval.evaluation_epoch=((5,3),);h.plan(load)
        self.assertEqual(h.analysis_facts,{})
