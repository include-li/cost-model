"""Frozen source metadata controls must not become runtime guesses."""
import unittest

from cost_model_mix.core.source import POLICY, check_control
from cost_model_mix.models.grid_domain import launch_classes
from cost_model_mix.models.static_memory import StaticMemory
from cost_model_mix.models.ttgir.ttgir_integer_loops import resolve
from cost_model_mix.models.ttgir.ttgir_ir import Evaluator, Reader
from cost_model_mix.plan_inputs import Unscorable


def fact(values):
    return {'shape': [len(values)], 'dtype': 'i32', 'strides': [1], 'offset': 0,
            'initializer': {'kind': 'literal', 'values': values},
            'source_proof': {'kind': 'source_initializer.v1', 'source_sha256': 'a'*64,
                             'tensor_payload_read': False, 'source_node': 'synthetic initializer:1'}}


class SourceIntegerControls(unittest.TestCase):
    def test_carried_cursor_uses_previous_inner_loop_result(self):
        text = '''module attributes {"ttg.num-warps" = 1 : i32} {
          tt.func public @nested(%ends: !tt.ptr<i32>) {
            %z = arith.constant 0 : i32
            %one = arith.constant 1 : i32
            %two = arith.constant 2 : i32
            %r = scf.for %group = %z to %two step %one iter_args(%prev = %z) -> (i32) {
              %address = tt.addptr %ends, %group : !tt.ptr<i32>, i32
              %end = tt.load %address : !tt.ptr<i32>
              %delta = arith.subi %end, %prev : i32
              %next = scf.for %iv = %z to %delta step %one iter_args(%cursor = %prev) -> (i32) {
                %inc = arith.addi %cursor, %one : i32
                scf.yield %inc : i32
              }
              scf.yield %next : i32
            }
            tt.return
          }
        }'''
        p = Reader(text).read()
        p.analysis_policy = dict(POLICY)
        buffers = {'ends': fact([2, 5])}
        instance = {'constant_arguments': buffers}
        grid = (1, 1, 1)
        check_control(p, instance, grid)
        with self.assertRaises(Unscorable):
            check_control(p, {}, grid)
        ev = Evaluator(p, pid=(0, 0, 0), grid=grid, static_memory=StaticMemory(buffers))
        outer, inner = [op for op in p.operations if op.opcode == 'scf.for']
        series = resolve(ev, outer, *ev.loop_count(outer))
        self.assertEqual(series.final, (5,))
        self.assertEqual([ev.fork(bindings).loop_count(inner)[0] for bindings in series.states], [2, 3])

    def test_periodic_initializer_classes_are_covered_and_value_keyed(self):
        text = '''module attributes {"ttg.num-warps" = 1 : i32} {
          tt.func public @periodic(%lengths: !tt.ptr<i32>) {
            %pid = tt.get_program_id x : i32
            %p = tt.addptr %lengths, %pid : !tt.ptr<i32>, i32
            %n = tt.load %p : !tt.ptr<i32>
            %z = arith.constant 0 : i32
            %one = arith.constant 1 : i32
            %some = arith.cmpi sgt, %n, %z : i32
            scf.if %some {
              scf.for %iv = %z to %n step %one : i32 {
                scf.yield
              }
            }
            tt.return
          }
        }'''
        p = Reader(text).read()
        p.analysis_policy = dict(POLICY)
        for period, values in ((2, [2, 5]), (3, [2, 7, 3])):
            classes = launch_classes((12, 1, 1), p, {'constant_arguments': {'lengths': fact(values*(12//period))}})
            self.assertEqual([(row.point, row.cardinality) for row in classes], [(i, 12//period) for i in range(period)])
