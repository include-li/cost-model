"""Frozen source metadata controls must not become runtime guesses."""
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.algebra import Loop, Schedule, Work
from cost_model_ttgir.core.source import POLICY, check_control
from cost_model_ttgir.core.source_fixed_control import LoopVisits, loop_segments, specialize_control_paths
from cost_model_ttgir.execution import execution_scope
from cost_model_ttgir.models.grid_domain import DomainFacts, domain_points, domain_scenes, launch_classes
from cost_model_ttgir.models.static_memory import StaticMemory
from cost_model_ttgir.models.ttgir.ttgir_integer_loops import resolve
from cost_model_ttgir.models.ttgir.ttgir_ir import Evaluator, Reader
from cost_model_ttgir.plan_inputs import Unscorable


def fact(values):
    return {'shape': [len(values)], 'dtype': 'i32', 'strides': [1], 'offset': 0,
            'initializer': {'kind': 'literal', 'values': values},
            'source_proof': {'kind': 'source_initializer.v1', 'source_sha256': 'a'*64,
                             'tensor_payload_read': False, 'source_node': 'synthetic initializer:1'}}


class SourceIntegerControls(unittest.TestCase):
    def test_unbound_upper_proof_rebinds_line_and_checks_control_memory_and_launch(self):
        source = """module {
  tt.func public @kernel(%ends: !tt.ptr<i32>, %out: !tt.ptr<i32>) {
    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %grid = tt.get_num_programs x : i32
    %guard = arith.cmpi sgt, %grid, %one : i32
    scf.if %guard {
      %stop = tt.load %ends : !tt.ptr<i32>
      scf.for %i = %zero to %stop step %one : i32 {
        scf.yield
      }
      scf.yield
    }
    tt.store %out, %one : !tt.ptr<i32>
    tt.return
  }
}"""
        bindings = {'ends': {'storage': 'input'}, 'out': {'storage': 'output'}}
        instance = {'provenance': {'compiler_buffer_bindings': bindings}}
        shifted = Reader('\n' + source).read()
        grid = (2, 1, 1)
        with execution_scope('fast') as session:
            with self.assertRaises(Unscorable) as original:
                check_control(Reader(source).read(), instance, grid)
            with patch.object(Evaluator, 'loop_count', side_effect=AssertionError('proof missed')):
                with self.assertRaises(Unscorable) as rebound:
                    check_control(shifted, instance, grid)
            self.assertEqual(rebound.exception.code, original.exception.code)
            self.assertEqual(rebound.exception.details['line'], original.exception.details['line'] + 1)
            self.assertEqual(len(session.control_failures), 1)
            self.assertIsNone(check_control(shifted, instance, (1, 1, 1)))
            self.assertIsNone(check_control(Reader(source.replace('cmpi sgt', 'cmpi sle')).read(), instance, grid))
            initialized = dict(instance, constant_arguments={'ends': fact([4])})
            self.assertIsNone(check_control(shifted, initialized, grid))
            changed_writer = Reader(source.replace('tt.store %out', 'tt.store %ends')).read()
            with patch.object(Evaluator, 'loop_count', autospec=True, side_effect=Evaluator.loop_count) as count:
                with self.assertRaises(Unscorable):
                    check_control(changed_writer, instance, grid)
                count.assert_called_once()
            self.assertEqual(len(session.control_failures), 1)

    def test_while_uses_forwarded_ports_and_the_final_before_value(self):
        from cost_model_ttgir.models.ttgir.ttgir_while import analyze_while

        program = Reader("""module {
  tt.func public @kernel(%limit: i32) {
    %one = arith.constant 1 : i32
    %two = arith.constant 2 : i32
    %result = scf.while (%step = %one, %i = %one) : (i32, i32) -> i32 {
      %next = arith.addi %i, %step : i32
      %cond = arith.cmpi slt, %i, %limit : i32
      scf.condition(%cond) %next : i32
    } do {
    ^bb0(%body: i32):
      scf.yield %two, %body : i32, i32
    }
    tt.return
  }
}""").read()
        loop = next(op for op in program.operations if op.opcode == 'scf.while')
        for limit, starts, result in ((7, [1, 2, 4, 6, 8], 10), (1, [1], 2)):
            evaluator = Evaluator(program, {'limit': limit})
            plan, _ = analyze_while(evaluator, loop)
            self.assertEqual([state[loop.loop_arguments[1].uid] for state in plan.states], starts)
            self.assertEqual(evaluator.loop_count(loop)[0], len(starts) - 1)
            self.assertEqual(evaluator.evaluate(loop.results[0]), result)

    def test_while_closed_form_checks_direction_invariance_and_wrap(self):
        source = """module {
  tt.func public @kernel(%limit: i32, %step: i32) {
    %start = arith.constant START : TYPE
    %one = arith.constant STEP : TYPE
    %stop = arith.constant STOP : TYPE
    %result = scf.while (%i = %start) : (TYPE) -> TYPE {
      %cond = arith.cmpi PRED, %i, %stop : TYPE
      scf.condition(%cond) %i : TYPE
    } do {
    ^bb0(%body: TYPE):
      %next = UPDATE %body, %one : TYPE
      scf.yield %next : TYPE
    }
    tt.return
  }
}"""
        cases = [
            ('i32', 301, 3, 1, 'sge', 'arith.subi', 101, -2),
            ('i32', 0, 1, 300, 'slt', 'arith.addi', 300, 300),
            ('i32', 1, 1, 16, 'slt', 'arith.addi', 15, 16),
            ('i32', 1, 1, 300, 'slt', 'arith.muli', None, None),
            ('i8', 120, 16, 127, 'slt', 'arith.addi', None, None),
        ]
        for kind, start, step, stop, predicate, update, count, result in cases:
            with self.subTest(kind=kind, start=start, update=update):
                text = source
                for token, value in zip(('TYPE', 'START', 'STEP', 'STOP', 'PRED', 'UPDATE'),
                                        (kind, start, step, stop, predicate, update)):
                    text = text.replace(token, str(value))
                program = Reader(text).read()
                loop = next(op for op in program.operations if op.opcode == 'scf.while')
                evaluator = Evaluator(program)
                self.assertEqual(evaluator.loop_count(loop)[0], count)
                if count is not None:
                    from cost_model_ttgir.models.ttgir.ttgir_ir import known
                    self.assertEqual(known(evaluator.evaluate(loop.results[0])), result)

    def test_carried_cursor_uses_previous_inner_loop_result(self):
        text = '''module attributes {"ttg.num-warps" = 1 : i32} {
          tt.func public @nested(%ends: !tt.ptr<i32>) {
            %z = arith.constant 0 : i32
            %one = arith.constant 1 : i32
            %two = arith.constant 2 : i32
            %pid = tt.get_program_id x : i32
            %base = arith.muli %pid, %two : i32
            %r = scf.for %group = %z to %two step %one iter_args(%prev = %z) -> (i32) {
              %index = arith.addi %base, %group : i32
              %address = tt.addptr %ends, %index : !tt.ptr<i32>, i32
              %end = tt.load %address : !tt.ptr<i32>
              %delta = arith.subi %end, %prev : i32
              %large = arith.cmpi sgt, %delta, %one : i32
              scf.if %large {
                scf.yield
              }
              %first = arith.cmpi eq, %delta, %two : i32
              scf.if %first {
                scf.yield
              }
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
        buffers = {'ends': fact([2, 5, 3, 7])}
        instance = {'constant_arguments': buffers}
        grid = (2, 1, 1)
        certificate = check_control(p, instance, grid)
        branch, mixed = [op for op in p.operations if op.opcode == 'scf.if']
        self.assertEqual(certificate.branches, {branch.uid: True})
        self.assertEqual(certificate.visits[mixed.uid], 4)
        self.assertFalse(certificate.paths)
        with self.assertRaises(Unscorable):
            check_control(p, {}, grid)
        ev = Evaluator(p, pid=(0, 0, 0), grid=grid, static_memory=StaticMemory(buffers))
        outer, inner = [op for op in p.operations if op.opcode == 'scf.for']
        series = resolve(ev, outer, *ev.loop_count(outer))
        self.assertEqual(series.final, (5,))
        self.assertEqual([ev.fork(bindings).loop_count(inner)[0] for bindings in series.states], [2, 3])

        fixed = check_control(p, {'constant_arguments': {'ends': fact([3, 7, 5, 8])}}, grid)
        self.assertEqual(len(fixed.paths), 2)
        self.assertEqual(fixed.visits[inner.uid], 4)
        inner_count, _ = fixed.loops[inner.uid]
        with execution_scope('fast') as session:
            variants = [Reader(code).read() for code in (text, text.replace('= 1 : i32', '= 4 : i32', 1)
                         .replace('%pid =', '%dead = arith.constant 0 : i32\n            %pid =', 1))]
            for variant in variants:
                variant.analysis_policy = dict(POLICY)
                proof = check_control(variant, {'constant_arguments': {'ends': fact([3, 7, 5, 8])}}, grid)
                loops = [op for op in variant.operations if op.opcode == 'scf.for']
                self.assertEqual(proof.loops[loops[-1].uid][0], inner_count)
                self.assertEqual(proof.visits[loops[-1].uid], 4)
            self.assertEqual(len(session.controls), 1)
            variant = variants[-1]
            self.assertEqual(check_control(variant, instance, grid).branches,
                             {next(op.uid for op in variant.operations if op.opcode == 'scf.if'): True})
            self.assertEqual(len(session.controls), 2)
        body = [Work(2., inputs=(2,), outputs=(3,))]
        nested = Loop(body, inner_count, ((2, 1, 3, 4),), control_site=inner.uid)
        envelope = [Work(1., outputs=(0,)), Loop([nested], 2, ((1, 0, 4, 5),), control_site=outer.uid)]
        paths = specialize_control_paths(envelope, fixed.paths)

        def ready(nodes):
            return max(Schedule().run(nodes).values[5].values())

        self.assertEqual([ready(nodes) for nodes, _ in paths], [15., 17.])
        self.assertEqual(ready(envelope), 21.)
        self.assertIsNone(specialize_control_paths(envelope[1].body, fixed.paths))

    def test_steady_loop_keeps_entry_exit_and_middle_clock_state(self):
        counts = (0, 1, 2, 1, 2, 1, 2, 4)
        visits = tuple((LoopVisits(1, ((count, ((),)),) if count else ()),) for count in counts)
        segments = loop_segments(visits)
        self.assertEqual([(repeat, len(cycle)) for repeat, cycle in segments], [(1, 1), (3, 2), (1, 1)])
        self.assertEqual(tuple(child for repeat, cycle in segments for _ in range(repeat) for child in cycle), visits)

        inner = Loop([Work(2., inputs=(2,), outputs=(3,))], 4, ((2, 1, 3, 4),), control_site=1)
        original = [Work(1., outputs=(0,)), Loop([inner], 8, ((1, 0, 4, 5),), control_site=0)]
        (compressed, _), = specialize_control_paths(original, {(LoopVisits(0, segments),): 16})
        (explicit, _), = specialize_control_paths(
            original, {(LoopVisits(0, tuple((1, (visit,)) for visit in visits)),): 16})
        self.assertEqual(Schedule().run(compressed).values[5], Schedule().run(explicit).values[5])
        self.assertEqual(max(Schedule().run(compressed).values[5].values()), 27.)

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

    def test_periodic_initializer_preserves_fixed_task_coordinates(self):
        p = Reader('''module attributes {"ttg.num-warps" = 1 : i32} {
          tt.func public @two_tasks(%lengths: !tt.ptr<i32>) {
            %x = tt.get_program_id x : i32
            %y = tt.get_program_id y : i32
            %six = arith.constant 6 : i32
            %base = arith.muli %y, %six : i32
            %slot = arith.addi %base, %x : i32
            %p = tt.addptr %lengths, %slot : !tt.ptr<i32>, i32
            %length = tt.load %p : !tt.ptr<i32>
            tt.return
          }
        }''').read()
        p.analysis_policy = dict(POLICY)
        value = next(v for v in p.values.values() if v.name == '%length')
        instance = {'constant_arguments': {'lengths': fact([2]*6 + [5, 7]*3)}}
        for task, expected in ((0, (2, 2, 1)), (1, (5, 7, 2))):
            scene = DomainFacts(p, instance, (6, 2, 1), fixed=((1, task),))
            bounds = scene.form(value)
            self.assertEqual((bounds.lower, bounds.upper, scene.periods[0]), expected)

    def test_nonlinear_fixed_case_falls_back_to_all_ctas_not_a_sample(self):
        p = Reader('''module attributes {"ttg.num-warps" = 1 : i32} {
          tt.func public @nonlinear(%lengths: !tt.ptr<i32>) {
            %x = tt.get_program_id x : i32
            %square = arith.muli %x, %x : i32
            %ptr = tt.addptr %lengths, %square : !tt.ptr<i32>, i32
            %n = tt.load %ptr : !tt.ptr<i32>
            %test = arith.cmpi slt, %square, %n : i32
            tt.return
          }
        }''').read()
        p.analysis_policy = dict(POLICY)
        grid = (3, 1, 1)
        instance = {'constant_arguments': {'lengths': fact([1, 2, 3, 4, 5])}}
        self.assertEqual(domain_scenes(grid, p, instance), (None,))
        self.assertEqual(domain_scenes(grid, p, {}, finite_fallback=True), (None,))
        rows = domain_scenes(grid, p, instance, finite_fallback=True)
        self.assertEqual([(r.point, r.cardinality, r.fixed_control) for r in rows], [(i, 1, ()) for i in range(3)])
        self.assertEqual(domain_points(grid, p, instance, finite_fallback=True), [(i, 1/3) for i in range(3)])
