"""Register groups use true ready tokens without hiding any issue work."""
from unittest import TestCase

from cost_model_mix.core.algebra import Schedule, Work, work_totals
from cost_model_mix.core.calendar import live_in
from cost_model_mix.core.source_circuits import expose_component_circuit
from cost_model_mix.models.ttgir.ttgir_lowering import CircuitInstruction, ComponentCircuit


class RegisterPointwise(TestCase):
    def test_independent_register_groups_start_on_their_own_input_ready(self):
        circuit = ComponentCircuit((CircuitInstruction('VALU', 2., 3., ()),), 4, 0)
        old = Work(9., {'VALU':8.}, inputs=(1,), outputs=(2,), issue={'VALU':8.},
                   wave_services=(('VALU',0,8.),))
        fragments = ((2, ('first',), 'frag-first'), (2, ('second',), 'frag-second'))
        expansion = expose_component_circuit(old, 99, circuit, fragments=fragments)
        self.assertIsNotNone(expansion)
        self.assertEqual(work_totals(expansion.nodes), work_totals([old]))
        self.assertEqual(live_in(expansion.nodes)[0], {'first', 'second'})
        setup = [Work(7., outputs=('first',)), Work(17., outputs=('second',))]
        clock = Schedule().run([*setup,*expansion.nodes])
        ready = lambda v:max(clock.values[v].values())
        self.assertEqual(ready('frag-first'), 12.)
        self.assertEqual(ready('frag-second'), 22.)
        self.assertEqual(ready(2), 22.)

    def test_incomplete_partition_does_not_lose_a_component(self):
        circuit = ComponentCircuit((CircuitInstruction('VALU', 2., 3., ()),), 4, 0)
        old = Work(9., {'VALU':8.}, inputs=(1,), outputs=(2,), issue={'VALU':8.},
                   wave_services=(('VALU',0,8.),))
        self.assertIsNone(expose_component_circuit(old, 99, circuit, fragments=((3, (1,), 12),)))

    def test_combined_wave_and_register_proof_does_not_merge_operand_clocks(self):
        from cost_model_mix.core.source_register_pointwise import wave_component_packets
        circuit = ComponentCircuit((CircuitInstruction('VALU', 2., 3., ()),), 4, 0)
        old = Work(9., {'VALU':8.}, inputs=(1,), outputs=(2,), issue={'VALU':8.},
                   wave_services=(('VALU',0,8.),('VALU',1,8.)))
        groups = ((2, ('input0',), 'first'), (2, ('input1',), 'second'))
        group = wave_component_packets(old, 20, circuit, groups, 2, {'input0'})
        self.assertIsNotNone(group)
        self.assertEqual(live_in(group.nodes)[0], {'input1', ('wave-value','input0',0), ('wave-value','input0',1)})
        self.assertEqual(work_totals(group.nodes), work_totals([old]))
        by_wave = {n.logical_wave for n in group.nodes if n.services}
        self.assertEqual(by_wave, {0,1})
        self.assertIn(('wave-value','first',0), tuple(v for n in group.nodes for v in n.outputs))
        self.assertEqual(group.nodes[-1].outputs, (2,))

    def test_component_wave_release_does_not_wait_for_sibling_vgpr(self):
        from dataclasses import replace
        from cost_model_mix.core.source_circuits import wave_local_circuit
        from cost_model_mix.core.source_device_packets import expose_packets
        ops = (CircuitInstruction('VALU', 1., 2., ()), CircuitInstruction('SFU', 2., 5., (0,)))
        circuit = ComponentCircuit(ops, 1, 1)
        work = Work(7., {'VALU':2.,'SFU':4.}, (1,), (2,), issue={'VALU':1.,'SFU':2.},
                    wave_services=(('VALU',0,1.),('VALU',1,1.),('SFU',0,2.),('SFU',1,2.)))
        old = expose_component_circuit(work, 6, circuit)
        self.assertIsNotNone(old)
        staged = wave_local_circuit(replace(work, device_expansion=old), 6, circuit, 2, {1})
        self.assertIsNotNone(staged)
        whole = replace(work, device_expansion=staged)
        expanded, _ = expose_packets([([whole],1.)], include_waves=False)
        self.assertEqual(tuple(expanded[0][0]), old.nodes)
        self.assertEqual(work_totals(staged.nodes), work_totals([whole]))
        preceding = [Work(10., outputs=(('wave-value',1,0),)), Work(150., outputs=(('wave-value',1,1),))]
        clock = Schedule().run([*preceding,*staged.nodes])
        ready = lambda v:max(clock.values[v].values())
        self.assertEqual(ready(('wave-value',2,0)), 17.)
        self.assertEqual(ready(('wave-value',2,1)), 157.)
        self.assertEqual(ready(2), 157.)

    def test_lane_shuffle_keeps_independent_index_and_joins_original_lgkm_report(self):
        from dataclasses import replace
        from cost_model_mix.core.algebra import proved_expansion
        from cost_model_mix.core.source_circuits import wave_local_shuffle
        from cost_model_mix.core.source_device_packets import expose_packets
        index = Work(4., {'VALU':2.}, outputs=('byte-index',), issue={'VALU':1.},
                     wave_services=(('VALU',0,1.),('VALU',1,1.)))
        ds = Work(30., {'LGKM':2.}, inputs=(1,'byte-index'), outputs=(2,), request='lgkm',
                  issue={'LGKM':1.}, wave_services=(('LGKM',0,1.),('LGKM',1,1.)))
        parent = Work(34., {'VALU':2.,'LGKM':2.}, (1,), (2,), request='lgkm',
                      issue={'VALU':1.,'LGKM':1.},wave_services=(*index.wave_services,*ds.wave_services))
        full = replace(parent, device_expansion=proved_expansion(parent, [index,ds], 'shuffle_byte_index'))
        wave = wave_local_shuffle(full, 4, 2, {1})
        self.assertIsNotNone(wave)
        self.assertEqual(work_totals(wave.nodes),work_totals([parent]))
        self.assertEqual([w.request for w in wave.nodes], ['','','','','lgkm'])
        self.assertEqual(live_in(wave.nodes)[0], {('wave-value',1,0),('wave-value',1,1)})
        admitted, _ = expose_packets([([replace(parent,device_expansion=wave)],1.)], include_waves=False)
        self.assertEqual(tuple(admitted[0][0]), (index,ds))
        inputs = [Work(1.,outputs=(('wave-value',1,0),)), Work(90.,outputs=(('wave-value',1,1),))]
        state = Schedule().run([*inputs,*wave.nodes])
        self.assertLess(max(state.values[('wave-value',2,0)].values()), 90.)
        self.assertEqual(max(state.values[2].values()), 120.)

    def test_base_change_uses_the_sfu_on_the_correct_side_of_the_scale(self):
        from types import SimpleNamespace as NS
        from cost_model_mix.models.ttgir.ttgir_hardware import Plan
        from cost_model_mix.models.ttgir.ttgir_lowering import base_changed_transcendental
        def primitive(op, kind, width, waves, notes):
            res = kind.upper()
            return Plan(latency=3., demand={res:2.}, lookups=[{'primitive':op,'price':{'resource':res,'interval':2.},
                                                          'inferred_instructions_per_wave':1.}])
        hw=NS(primitive=primitive)
        exp=base_changed_transcendental(hw,2,1,'math.exp')
        log=base_changed_transcendental(hw,2,1,'math.log')
        self.assertEqual([(v.resource,v.parents) for v in exp.component_circuit.instructions], [('VALU',()),('SFU',(0,))])
        self.assertEqual([(v.resource,v.parents) for v in log.component_circuit.instructions], [('SFU',()),('VALU',(0,))])
        self.assertEqual(exp.demand,log.demand)
        self.assertFalse(exp.fixed_wave_math or log.fixed_wave_math)
