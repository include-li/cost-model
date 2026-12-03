"""Differential contracts for removing work, not for changing TTGIR prices."""
import math
import random
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cost_model_ttgir.core.algebra import Flow, Loop, Work
from cost_model_ttgir.core.calendar import (ReplayPreparation, Timeline, dispatch_units,
    independent_single_cta, launch_classes, packet_graphs, prepare_cu_replay, replay_cohort, serial_graph_bound)
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.memory import EffectClocks, Region, alias_clocks
from cost_model_ttgir.core.resident_bound import cu_refill_is_bounded, cu_resident_is_bounded, refill_envelope
from cost_model_ttgir.core.source_launch import price_launch
from cost_model_ttgir.core.source_wave_frontier import WaveExpansion
from cost_model_ttgir.execution import RequestAnalysisSession, execution_scope, replay_result
from cost_model_ttgir.models.memory_geometry import _relative_line_bound


class ShapeParity(unittest.TestCase):
    def test_compact_wave_rebinding_keeps_independent_clocks(self):
        sources = [Work(3., outputs=('early',)), Work(9., outputs=('late',))]
        pairs = (('early', 'wave0'), ('late', 'wave1'))
        compact = Work(0., inputs=('early', 'late'), outputs=('wave0', 'wave1', 'whole'),
                       clock_transfers=tuple(((src,), dst, None) for src, dst in pairs))
        original = [*(Work(0., inputs=(src,), outputs=(dst,)) for src, dst in pairs),
                    Work(0., inputs=('wave0', 'wave1'), outputs=('whole',))]
        for rewrite in ([compact], original):
            timeline = Timeline(sources + rewrite)
            self.assertEqual([max(timeline.values[name].values()) for name in ('wave0', 'wave1', 'whole')],
                             [3., 9., 9.])

    def test_batched_vmem_reports_keep_their_own_wave_order(self):
        place = WavePlacement(4, 2, 2.)
        prefix = [Work(9., outputs=('prior',), logical_wave=0, wave_vmem_reply=True),
                  Work(2., outputs=('local',)), Work(4., outputs=('fill',))]
        inputs = ('local', 'fill')
        reports = ((inputs, 'wave0', 0), (inputs, 'wave1', 1))
        batch = Work(0., inputs=inputs, outputs=('wave0', 'wave1'), clock_transfers=reports)
        original = [Work(0., inputs=src, outputs=(dst,), logical_wave=wave, wave_vmem_reply=True)
                    for src, dst, wave in reports]
        for rewrite in ([batch], original):
            timeline = Timeline(prefix + rewrite, placement=place)
            self.assertEqual([max(timeline.values[name].values()) for name in ('wave0', 'wave1')], [9., 4.])

    def test_structure_matches_materialized_timeline(self):
        place = WavePlacement(4, 2, 4.)
        issue = Work(3., {'VALU': 2., 'MEMORY_HBM': 8.}, (), (7,),
                     wave_services=(('VALU', 0, 1.), ('VALU', 1, 1.)))
        wait = Work(2., {'LDS_MEMORY': 3.}, (7,), (8,), issue={'LDS_MEMORY': 3.})
        inner = Loop([issue, wait], 2, (), None)
        outer = Loop([inner], 3, (), None)
        flow = Flow((('entry', [outer], ()), ('left', [issue], ('entry',)),
                     ('right', [wait], ('entry',)), ('exit', [wait], ('left', 'right'))))
        cases = ([issue, wait], [Loop([flow], 0, (), None), issue], [outer, outer], [flow])
        with patch('cost_model_ttgir.core.calendar._LOOP_WORK_BUDGET', 28):
            for expose in (False, True):
                prep = ReplayPreparation(place, expose)
                for nodes in cases:
                    for refine in (False, True):
                        shape = prep.describe(nodes, refine)
                        for device in (False, True):
                            timeline = Timeline(nodes, expose_loops=expose, refinement=refine,
                                                placement=place, device_queue=device)
                            self.assertEqual((shape.opaque, shape.expanded_iterations),
                                             (timeline.opaque, timeline.expanded_iterations))
                            self.assertEqual(shape.dispatch_units, dispatch_units(timeline.graph(compact=True)))

    def test_rejected_proposals_never_compile_or_materialize_waves(self):
        work = Work(3., {'VALU': 8.}, (1,), (2,))
        recipe = WaveExpansion(work, 8, frozenset(), {'VALU': 1.}, {'VALU': 1.},
                               {'VALU': 1.}, None, None, False, -1)
        self.assertTrue(recipe.certified())
        prep = ReplayPreparation(WavePlacement(4, 8, 4.), True)
        reference = prep.proposal([([work], 1.)])
        proposals = [('packets_and_waves', [([recipe], 1.)]),
                     ('packets', [([Loop([recipe], 9000, (), None)], 1.)])]
        with patch('cost_model_ttgir.core.calendar.Timeline', side_effect=AssertionError('unnecessary build')):
            chosen, detail, reasons = packet_graphs(reference, proposals, lambda sizes: max(sizes) <= 6)
        self.assertIs(chosen, reference)
        self.assertEqual(detail, 'whole')
        self.assertEqual(reasons, {'packets_and_waves': 'detail exceeded fixed dispatch replay budget',
                                   'packets': 'packet scope has no explicit event order'})
        self.assertNotIn('nodes', vars(recipe))
        expected = Timeline(list(recipe.nodes), placement=prep.placement).graph(compact=True)
        self.assertEqual(prep.proposal(proposals[0][1], refinement=True).compile()[1], [expected])

    def test_cold_local_execution_is_lazy_and_exact(self):
        nodes = [Work(3., {'VALU': 2.}, (), (11,)), Work(2., {'VALU': 1.}, (11,), ())]
        place = WavePlacement(4, 1, 1.)
        with patch('cost_model_ttgir.core.calendar.Timeline', side_effect=AssertionError('premature compile')):
            score, proof = prepare_cu_replay([(nodes, 1.)], 9, 2, placement=place)
        self.assertEqual(proof['mode'], 'port_events')
        self.assertEqual(proof['representative_cu_ctas_by_launch_class'], [9])
        full = score()
        self.assertEqual(float(full).hex(), float(score(-1.)).hex())
        self.assertIsNone(score(1.e6))

    def test_unused_launch_classes_do_not_build_timelines_or_change_replay_order(self):
        place = WavePlacement(4, 2, 1.)
        flow = Flow((('left', [Work(3., {'VALU': 2.})], ()),
                     ('right', [Work(4., {'MATRIX': 3.})], ())))
        bodies = [[flow, Work(float(i), {'VALU': float(i+1)})] for i in range(20)]
        weights = [1.] * len(bodies)
        reference = [Timeline(body, placement=place).graph(compact=True) for body in bodies]
        expected, counts = replay_cohort(reference, weights, 3, 2, placement=place)
        with patch('cost_model_ttgir.core.calendar.Timeline', wraps=Timeline) as build:
            score, proof = prepare_cu_replay(list(zip(bodies, weights)), 3, 2, placement=place)
            build.assert_not_called()
            self.assertEqual(float(score()).hex(), float(expected).hex())
            self.assertEqual(build.call_count, sum(bool(count) for count in counts))
        self.assertEqual(proof['representative_cu_ctas_by_launch_class'], counts)

    def test_ordered_resident_bound_skips_the_cold_graph(self):
        place = WavePlacement(4, 2, 1.)
        nodes = [Work(20., {'VALU': 8.}, (i,) if i else (), (i + 1,),
                      wave_services=(('VALU', 0, 4.), ('VALU', 1, 4.))) for i in range(24)]
        domains = [(nodes, 1.)]
        reference, _ = prepare_cu_replay(domains, 2, 2, placement=place)
        ceiling = math.ceil(reference()) + 1
        with patch.object(Timeline, 'graph', side_effect=AssertionError('unnecessary cold graph')):
            bounded, _ = prepare_cu_replay(domains, 2, 2, placement=place)
            self.assertIsNone(bounded(ceiling))
        with patch('cost_model_ttgir.core.calendar.cu_resident_is_bounded') as bound:
            refill, _ = prepare_cu_replay(domains, 3, 2, placement=place)
            refill(1.e6)
            bound.assert_not_called()

    def test_resident_bound_counts_only_overlapping_rotated_ports(self):
        timeline = Timeline([])
        timeline.events = [({}, ()), ({0: 0.}, ((('VALU', 0), 8.), ('LDS_MEMORY', 2.))),
                           ({1: .25}, ())]
        place = WavePlacement(4, 2, 1.)
        graph = timeline.graph(compact=True)
        reference, _ = replay_cohort([graph], [1.], 2, 2, placement=place)
        self.assertEqual(reference, 10.)
        self.assertTrue(cu_resident_is_bounded([timeline], (0, 0), place, 10.))
        self.assertFalse(cu_resident_is_bounded([timeline], (0, 0), place, math.nextafter(10., 0.)))
        timeline.events = [({}, ()), ({0: 0.}, (('LDS_MEMORY', 9.),)),
                           ({0: 1.}, (('LDS_MEMORY', 7.),)), ({1: .3, 2: .2}, ())]
        self.assertFalse(cu_resident_is_bounded([timeline], (0, 0), place, 100.))

    def test_resident_bound_covers_rounded_contraction_and_coadmission(self):
        rng = random.Random(18617)
        for trial in range(48):
            timelines = []
            for _ in range(2):
                timeline = Timeline([])
                events = [({}, ())]
                last = {}
                for _ in range(rng.randint(5, 14)):
                    ports = rng.sample((('VALU', 0), ('VALU', 1), 'LDS_MEMORY'), rng.randint(1, 2))
                    index = len(events)
                    heads = {last.get(p, 0): rng.choice((0., .117, .3, 2.1)) for p in ports}
                    events.append((heads, ()))
                    events.append(({index: rng.choice((0., .133, 1.375))},
                                   tuple((p, rng.choice((.01, .7, 1., 4.25))) for p in ports)))
                    last.update((p, index + 1) for p in ports)
                events.append(({i: .2 for i in range(1, len(events))}, ()))
                timeline.events = events
                timelines.append(timeline)
            place = WavePlacement(4, rng.randint(1, 4), 1.)
            weights = tuple(rng.randint(1, 4) for _ in timelines)
            blocks = rng.randint(2, 4)
            graphs = [timeline.graph(compact=True) for timeline in timelines]
            reference, _ = replay_cohort(graphs, weights, blocks, blocks, placement=place)
            classes = tuple(launch_classes(weights, blocks))
            self.assertTrue(cu_resident_is_bounded(timelines, classes, place, 1.e5), trial)
            self.assertFalse(cu_resident_is_bounded(timelines, classes, place, math.nextafter(reference, 0.)), trial)

    def test_refill_bound_proves_overlap_without_compiling_every_cta_copy(self):
        dom = [([Work(1000., outputs=('value',))], 1.)]
        run, proof = prepare_cu_replay(dom, 26, 4)
        self.assertEqual(run(), 7000.)
        with patch('cost_model_ttgir.core.calendar.ReplayGraph.compile', side_effect=AssertionError('unneeded graph')):
            self.assertIsNone(run(7300.))
        self.assertIsNone(run(7100.))
        self.assertIn('after CTA retirement', proof['refill_upper_bound_used'])
        self.assertEqual(run(6900.), 7000.)
        self.assertNotIn('refill_upper_bound_used', proof)

    def test_busy_and_idle_bound_does_not_omit_refill_or_tail_time(self):
        rng = random.Random(193610)
        for _ in range(56):
            timelines = []
            for _ in range(2):
                timeline = Timeline([])
                timeline.events = [({}, ())]
                for i in range(1, 10):
                    parents = rng.sample(range(i), k=min(i, rng.randint(1, 3)))
                    resources = rng.sample(('VALU', 'LGKM', 'VMEM'), k=rng.randint(0, 2))
                    timeline.events.append(({p: rng.choice((0., .1, .333, 2., 8.)) for p in parents},
                                            tuple((key, rng.choice((.01, .3, .931, 3.))) for key in resources)))
                timeline.events.append(({p: 1.3 for p in range(1, 10)}, ()))
                timelines.append(timeline)
            graph = [t.graph(compact=True) for t in timelines]
            resident = rng.randint(1, 4)
            timed = []
            batches = []
            for repeat in (rng.randint(1, 3), 1):
                counts = tuple(rng.randint(1, 7) for _ in timelines)
                score, actual_counts = replay_cohort(graph, counts, sum(counts), resident)
                self.assertEqual(counts, tuple(actual_counts))
                ceiling = math.nextafter(score, 0.)
                envelope = refill_envelope(timelines, counts, ceiling)
                if envelope is not None:
                    exact, _ = replay_cohort(graph, counts, sum(counts), resident, certificate=(envelope, ceiling))
                    self.assertEqual(score.hex(), exact.hex())
                timed.append(repeat * score)
                batches.append((counts, repeat))
            self.assertFalse(cu_refill_is_bounded(timelines, batches, resident, math.nextafter(sum(timed), 0.)))
            self.assertTrue(cu_refill_is_bounded(timelines, batches, resident, 10000.))

    def test_subtract_only_already_committed_port_reservations(self):
        timeline = Timeline([Work(20., {'VALU': 3.}, outputs=('value',))])
        graph = timeline.graph(compact=True)
        envelope = refill_envelope((timeline,), (4,), 100.)
        self.assertIsNotNone(envelope)
        row = envelope.consume_table((graph,), (4,))[0]
        self.assertEqual(sum(row), envelope.busy[0])
        changed = graph[:2] + ([() for _ in graph[2]],)
        self.assertIsNone(envelope.consume_table((changed,), (4,)))
        # An already-issued reservation cannot be discarded if its tail
        # still extends over the certificate. The unissued budget is zero.
        self.assertFalse(envelope.bounds_at_retirement((0,), 1, 15., 40., 30., unissued=0))
        self.assertTrue(envelope.bounds_at_retirement((0,), 1, 15., 40., 42., unissued=0))

    def test_contextual_clock_bound_is_not_a_cached_point_score(self):
        session = RequestAnalysisSession()
        with execution_scope('fast', session=session, selection_only=True):
            self.assertIsNone(replay_result('cu', ('graph',), lambda: None))
            self.assertEqual(replay_result('cu', ('graph',), lambda: 40.), 40.)
            self.assertEqual(replay_result('cu', ('graph',), lambda: 45.), 40.)

    def test_single_cta_fast_solver_refuses_a_real_collision(self):
        for overlap in (False, True):
            n1 = Work(3., {'VALU': 2.}, (), (11,), logical_wave=0, wave_services=(('VALU', 0, 2.),))
            n2 = Work(2., {'VALU': 1.}, () if overlap else (11,), (), logical_wave=1,
                      wave_services=(('VALU', 1, 1.),))
            place = WavePlacement(1, 2, 1.)
            graph = Timeline([n1, n2], placement=place).graph(compact=True)
            old = replay_cohort([graph], [1.], 1, 1, placement=place)[0]
            self.assertGreaterEqual(serial_graph_bound(graph), old)
            if overlap:
                self.assertIsNone(independent_single_cta(graph))
            else:
                self.assertEqual(independent_single_cta(graph), old)

    def test_existing_joint_replacement_can_skip_cold_clock_in_compact_only(self):
        local = Mock(return_value=19.)
        cal = SimpleNamespace(cache_knees={})
        device = dict(mode='streaming_device_ports', scheduled_ctas=4, expanded_iterations=3,
                      l2_response_retimed_reads=1, stationary_read_l2_bytes=64, device_port_work={'MEMORY_L2': 2.})
        plan = dict(mode='port_events', opaque_control_scopes=0, expanded_iterations=3)
        domains = [([Work(2., {'MEMORY_HBM': 1.})], 1.)]
        with patch('cost_model_ttgir.core.source_launch.prepare_cu_replay', side_effect=lambda *a, **k: (local, dict(plan))), \
                patch('cost_model_ttgir.core.source_launch.device_stream', return_value=(13., device)):
            with execution_scope('fast', selection_only=True):
                self.assertEqual(price_launch(cal, domains, (4,), 2, 1, None, allow_feed=False)[1], 13.)
                local.assert_not_called()
            with execution_scope('evidence'):
                score = price_launch(cal, domains, (4,), 2, 1, None, allow_feed=False)
                self.assertEqual(score[1], 13.)
                self.assertEqual(score[3]['pre_response_cold_local_ticks'], 19.)
                local.assert_called_once_with()

    def test_event_budget_preserves_cold_ingress_pressure_during_refills(self):
        cal = SimpleNamespace(cache_knees={})
        domains = [([Work(2., {'MEMORY_HBM': 1.})], .5),
                   ([Work(3., {'MEMORY_HBM': 2.})], .5)]
        prepare = Mock(return_value=(lambda: 70., {'mode': 'port_events'}))
        with patch('cost_model_ttgir.core.source_launch.prepare_cu_replay', prepare), \
                patch('cost_model_ttgir.core.source_launch.device_stream',
                      return_value=(None, {'reason_code': 'event_budget'})):
            _, score, _, proof = price_launch(cal, domains, (40,), 4, 2, None,
                                              allow_feed=False, fair_hbm_ingress=True)
        self.assertEqual(prepare.call_args.kwargs['preparation'].hbm_scale, 4)
        self.assertEqual(proof['replay_choice']['hbm_service_scene'], 'sustained per-CU share')
        self.assertEqual(proof['grid_memory_service_ticks']['MEMORY_HBM'], 60.)
        self.assertEqual(score, 70.)

    def test_a_matched_cold_return_uses_the_joint_calendar_with_refill(self):
        local = Mock(return_value=19.)
        cal = SimpleNamespace(cache_knees={})
        device = dict(mode='streaming_device_ports', scheduled_ctas=4, expanded_iterations=3,
                      replay_graph_detail='packets_and_waves', overlapped_cold_read_responses=1,
                      stationary_read_l2_bytes=64, device_port_work={'MEMORY_HBM': 4.})
        plan = dict(mode='port_events', opaque_control_scopes=0, expanded_iterations=3,
                    replay_graph_detail='packets_and_waves')
        domains = [([Work(2., {'MEMORY_HBM': 1.})], 1.)]
        with patch('cost_model_ttgir.core.source_launch.prepare_cu_replay', side_effect=lambda *a, **k: (local, dict(plan))), \
                patch('cost_model_ttgir.core.source_launch.device_stream', return_value=(13., device)):
            with execution_scope('fast', selection_only=True):
                self.assertEqual(price_launch(cal, domains, (4,), 2, 2, None, allow_feed=False)[1], 13.)
                local.assert_not_called()
            with execution_scope('evidence'):
                _, score, _, proof = price_launch(cal, domains, (4,), 2, 2, None, allow_feed=False)
                self.assertEqual(score, 13.)
                self.assertEqual(proof['pre_response_cold_local_ticks'], 19.)
            with execution_scope('fast', selection_only=True):
                local.reset_mock()
                self.assertEqual(price_launch(cal, domains, (4,), 2, 1, None, allow_feed=False)[1], 13.)
                local.assert_not_called()
                for key, value in (('mode', 'replicated_device_ports'), ('scheduled_ctas', 2),
                                   ('replay_graph_detail', 'packets'), ('expanded_iterations', 2),
                                   ('overlapped_cold_read_responses', 0)):
                    with self.subTest(key=key), patch.dict(device, {key: value}):
                        self.assertEqual(price_launch(cal, domains, (4,), 2, 2, None, allow_feed=False)[1], 19.)

    def test_replay_reuse_does_not_share_mutable_state(self):
        session = RequestAnalysisSession()
        compute = Mock(return_value=(4., {'counts': {'load': 1}}))
        with execution_scope('fast', session=session):
            first = replay_result('device', ('same geometry and queues',), compute)
            first[1]['counts']['load'] = 99
            self.assertEqual(replay_result('device', ('same geometry and queues',), compute)[1]['counts']['load'], 1)
            compute.assert_called_once_with()
            replay_result('device', ('different addresses',), compute)
            self.assertEqual(compute.call_count, 2)


class SpatialParity(unittest.TestCase):
    def test_index_matches_cartesian_alias_and_effect_order(self):
        rng = random.Random(34219)
        terms = ((), (('a', 2),), (('b', -1),))
        regions = [Region(rng.choice(('global:a', 'global:b', 'global:?', 'shared:a', 'shared:?')),
                          tuple((rng.choice(terms), n, n + rng.randrange(0, 14))
                                for n in (rng.randrange(-24, 24) for _ in range(rng.randrange(5)))),
                          bool(rng.randrange(2))) for _ in range(80)]

        def old(left, right):
            if left.storage.split(':', 1)[0] != right.storage.split(':', 1)[0]:
                return False
            if left.storage != right.storage:
                return left.storage.endswith(':?') or right.storage.endswith(':?')
            if not left.complete or not right.complete:
                return True
            return any(a != b or not (hi <= start or end <= lo)
                       for a, lo, hi in left.spans for b, start, end in right.spans)

        effects = EffectClocks()
        refs = {}
        for i, region in enumerate(regions):
            effects[region] = refs[region] = i
            if i % 5 == 0:
                effects.pop(regions[i // 2], None)
                refs.pop(regions[i // 2], None)
        aliases = {}
        for a in regions:
            self.assertEqual(list(alias_clocks(effects, a, aliases)), [v for r, v in refs.items() if old(r, a)])
            for b in regions:
                self.assertEqual(a.overlaps(b), old(a, b))

    def test_line_changes_at_critical_residues_match_exhaustive_counts(self):
        rng = random.Random(77)
        for _ in range(350):
            offsets = tuple(sorted(rng.randrange(-170, 400) for _ in range(rng.randrange(1, 30))))
            line, grain, width = 64, rng.choice((1, 2, 4, 8, 16, 32, 64)), rng.randrange(1, 90)
            explicit = max(len({line_number for offset in offsets
                               for line_number in range((offset + phase) // line,
                                                        (offset + phase + width - 1) // line + 1)})
                           for phase in range(0, line, grain))
            self.assertEqual(_relative_line_bound(grain, offsets, width, line), explicit)
