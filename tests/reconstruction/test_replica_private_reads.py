"""Exact raw-buffer translation, not numeric identity at a representative PID."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.algebra import Loop, Work
from cost_model_ttgir.core.calendar import replay_streaming_device
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_grid import AccessWindow
from cost_model_ttgir.core.source_read_reuse import ReadScope
from cost_model_ttgir.core.source_relative_reads import PrivateReadFrame, PrivateReadProjection, repeat_token
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader


INVARIANTS = '''#b = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32} {
 tt.func public @k(%src: !tt.ptr<i32>) {
  %zero = arith.constant 0 : i32
  %step = arith.constant 64 : i32
  %end = arith.constant 128 : i32
  %row0 = arith.constant $stride : i32
  %hi = arith.constant dense<$limit> : tensor<64xi32, #b>
  %pid = tt.get_program_id x : i32
  %row = arith.muli %pid, %row0 : i32
  %tile = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
  %rows = tt.splat %row : i32 -> tensor<64xi32, #b>
'''
LOOP = '''  scf.for %idx = %zero to %end step %step : i32 {
    %iv = tt.splat %idx : i32 -> tensor<64xi32, #b>
    %col = arith.addi %tile, %iv : tensor<64xi32, #b>
    %on = arith.cmpi slt, %col, %hi : tensor<64xi32, #b>
    %offset = arith.addi %rows, %col : tensor<64xi32, #b>
    %data = hcug.buffer_load %src[%offset], %on : tensor<64xi32, #b>
    scf.yield
  }
'''


class TranslationProofTests(unittest.TestCase):
    def projections(self, stride=128, limit=128, *, pid=0, intervals=(0, 128, 64)):
        prelude = INVARIANTS.replace('$stride', str(stride)).replace('$limit', str(limit))
        ir = Reader(prelude + LOOP + LOOP + '\n tt.return\n }\n}').read()
        frame = PrivateReadFrame(AccessWindow(ir, {}, (16,)))
        result = []
        for op in (o for o in ir.operations if o.opcode == 'scf.for'):
            token = repeat_token(op, 0)
            child = frame.loop(op, intervals, 0, 1, 2, token)
            load = next(o for o in op.regions[0].operations if o.opcode == 'hcug.buffer_load')
            lo = pid * 4 * stride
            region = Region('global:source', (((), lo, lo + 256),), True)
            projection = child.project(load, region, (pid, 0, 0), 64) if child is not None else None
            result.append((token, projection))
        return result

    def test_sibling_loops_rebind_to_the_same_physical_slice(self):
        (a, left), (b, right) = self.projections(pid=7)
        self.assertNotEqual(a, b)
        self.assertIsNone(left.bind({}))
        self.assertEqual(left.bind({a: 1}), right.bind({b: 1}))
        self.assertNotEqual(left.bind({a: 1}), right.bind({b: 0}))
        self.assertEqual(left.bind({a: 1}), ('global:source', (((('program_id:0', 512),), 256, 512),)))

    def test_equal_at_pid_zero_does_not_prove_equal_for_the_cta_class(self):
        (a, left), _ = self.projections(stride=128)
        (b, right), _ = self.projections(stride=256)
        self.assertNotEqual(left.bind({a: 0}), right.bind({b: 0}))

    def test_nonzero_store_region_does_not_select_a_different_ssa_operand(self):
        text = INVARIANTS.replace('$stride', '128').replace('$limit', '128')
        body = LOOP.replace('    scf.yield',
            '    hcug.buffer_store %data, %src[%offset], %on : tensor<64xi32, #b>\n    scf.yield')
        program = Reader(text + body + '\n tt.return\n }\n}').read()
        loop = next(op for op in program.operations if op.opcode == 'scf.for')
        store = next(op for op in program.operations if op.opcode == 'hcug.buffer_store')
        token = repeat_token(loop, 0)
        f = PrivateReadFrame(AccessWindow(program, {}, (16,))).loop(loop, (0, 128, 64), 0, 1, 2, token)
        region = Region('global:source', (((), 3584, 3840),), True)
        self.assertIsNone(f.project(store, region, (7, 0, 0), 64))
        projection = f.project(store, region, (7, 0, 0), 64, capacity_only=True)
        self.assertEqual(projection.bind({token:1}), ('global:source', (((('program_id:0',512),),256,512),)))
        self.assertEqual(projection.line_bound(), 320)

    def test_partial_mask_overflow_or_nonmatching_loop_bound_declines(self):
        self.assertIsNone(self.projections(limit=127)[0][1])
        self.assertIsNone(self.projections(stride=1 << 30)[0][1])
        self.assertIsNone(self.projections(intervals=(0, 192, 64))[0][1])

    def test_exact_tail_mask_is_stable_across_pid_but_not_across_repeat(self):
        prelude = INVARIANTS.replace('$stride','128').replace('$limit','127')
        ir = Reader(prelude + LOOP + '\n tt.return\n }\n}').read()
        frame = PrivateReadFrame(AccessWindow(ir, {}, (16,)))
        loop = next(op for op in ir.operations if op.opcode == 'scf.for')
        load = next(op for op in ir.operations if op.opcode == 'hcug.buffer_load')
        token = repeat_token(loop, 1)
        child = frame.loop(loop, (0,128,64), 1, 1, 1, token)
        region = Region('global:source', (((), 3584+256, 3584+508),), True)
        self.assertFalse(child.mask_all(load.operands[2]))
        self.assertTrue(child.constant_in_actors(load.operands[2]))
        got = child.project(load, region, (7,0,0), 64)
        self.assertEqual(got.bind({}), ('global:source', (((('program_id:0',512),),256,512),)))
        self.assertEqual(got.spans[0][1:],(256,508))  # not the inactive element

    def test_project_never_assumes_a_pid_dependent_tail_is_invariant(self):
        prelude = INVARIANTS.replace('$stride','128').replace('$limit','127')
        ir = Reader(prelude + LOOP.replace('slt, %col,','slt, %offset,').replace(
            '    %on = arith.cmpi slt, %offset, %hi : tensor<64xi32, #b>\n'
            '    %offset = arith.addi %rows, %col : tensor<64xi32, #b>',
            '    %offset = arith.addi %rows, %col : tensor<64xi32, #b>\n'
            '    %on = arith.cmpi slt, %offset, %hi : tensor<64xi32, #b>') + '\n tt.return\n }\n}').read()
        frame = PrivateReadFrame(AccessWindow(ir, {}, (16,)))
        loop = next(op for op in ir.operations if op.opcode == 'scf.for')
        child = frame.loop(loop, (0,128,64), 1, 1, 1, repeat_token(loop,1))
        load = next(op for op in ir.operations if op.opcode == 'hcug.buffer_load')
        self.assertIsNone(child.project(load, Region('global:source',(((),256,508),),True), (0,0,0), 64))


class ReplayProjectionTests(unittest.TestCase):
    def replay(self, certified=True, different=False, capacity=4096, direct=False):
        def work(name, index, coeff):
            shape = (((('program_id:0', coeff),), 0, 64),)
            projection = PrivateReadProjection('global:a', shape, 64, ((index, 64),)) if certified else None
            return Work(8., {'MEMORY_HBM': 4.}, inputs=(name+'in',), outputs=(name+'out',), reads=True,
                        wire=Wire(64, 8., read_key=('numeric-example',), read_scope=ReadScope.CTA | ReadScope.ITERATION,
                                  private_projection=projection))
        a = Loop([work('a', 'i', 128)], 2, (('ain', 'start', 'aout', 'done-a'),), private_read_frame='i')
        b = Loop([work('b', 'j', 256 if different else 128)], 2,
                 (('bin', 'done-a', 'bout', 'done-b'),), private_read_frame='j')
        blocks = 1 if direct else 2
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 7):
            return replay_streaming_device([([a, b], 1.)], blocks, blocks, 1, read_capacity=capacity,
                                           l2_rate=1./64., expose_loops=True)

    def test_charge_each_replica_and_wait_for_last_fill_in_private_group(self):
        elapsed, proof = self.replay()
        self.assertGreaterEqual(elapsed, 24.)
        self.assertEqual(proof['identical_cu_replicas'], 2)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 16., 'MEMORY_L2': 4.})
        self.assertEqual(proof['replica_private_read_l2_bytes'], 256)
        self.assertEqual(proof['replica_read_footprint_bytes_saved'], 0)

    def test_direct_cta_can_reuse_a_completed_slice_in_a_different_loop(self):
        _, proof = self.replay(direct=True)
        self.assertNotIn('identical_cu_replicas', proof)
        self.assertEqual(proof['projected_private_read_l2_bytes'], 128)
        self.assertEqual(proof['replica_private_read_l2_bytes'], 0)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 8., 'MEMORY_L2': 2.})
        self.assertEqual(self.replay(certified=False, direct=True)[1]['private_read_l2_bytes'], 0)

    def test_wider_request_waits_for_all_narrow_covering_packets(self):
        def read(start, stop, output, waits=()):
            region = (((('program_id:0', 1024),), start, stop),)
            return Work(8., {'MEMORY_HBM': 4.}, inputs=waits, outputs=(output,), reads=True,
                        wire=Wire(stop - start, 8., read_key=('representative', start, stop),
                                  read_scope=ReadScope.CTA,
                                  private_projection=PrivateReadProjection('global:b', region, 64, ())))
        first = read(0, 64, 'left')
        second = read(64, 128, 'right', ('gate',))
        wide = read(0, 128, 'wide', ('left', 'right'))
        with patch('cost_model_ttgir.core.calendar._DEVICE_EVENT_BUDGET', 5):
            def replay(proof, *, capacity=4096):
                return replay_streaming_device([(proof,1.)], 2, 2, 1, read_capacity=capacity,
                                               l2_rate=1./64.)[1]
            ready = replay([first, second, wide])
            self.assertEqual(ready['replica_private_cover_l2_bytes'], 256)
            self.assertEqual(ready['device_port_work'], {'MEMORY_HBM': 16., 'MEMORY_L2': 4.})
            # Retaining the first half is not a witness for the whole.
            late = replay([first, Work(75., outputs=('gate',)), second, replace(wide, inputs=('left',))])
            self.assertLess(late['replica_private_cover_l2_bytes'], 256)
            blocked = replay([first, second, wide], capacity=255)
            self.assertEqual(blocked['replica_private_cover_l2_bytes'], 0)

    def test_unproved_or_over_capacity_private_reuse_never_receives_credit(self):
        for args in ({'certified':False}, {'different':True}, {'capacity':128}):
            with self.subTest(args=args):
                _, proof = self.replay(**args)
                self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 32.})
                self.assertEqual(proof.get('replica_private_read_l2_bytes', 0), 0)
