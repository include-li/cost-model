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

    def test_disjoint_store_admits_packet_on_the_own_wave_value(self):
        from types import SimpleNamespace as NS
        from cost_model_mix.core.memory import Region
        from cost_model_mix.core.source_cache_replay import Wire
        from cost_model_mix.core.source_store_frontier import store_frontier
        from cost_model_mix.models.memory_service import BackingCharge
        from cost_model_mix.models.ttgir.ttgir_hardware import Plan
        from cost_model_mix.models.ttgir.ttgir_wave_lines import WaveLines
        t = NS(shape=(256,),layout='#blocked')
        op = NS(uid=3, operands=(NS(typ=t),NS(typ=t)), opcode='hcug.buffer_store', attrs={})
        hardware = NS(p=NS(warps=2), service_waves=2.)
        plan = Plan(packet_quota=NS(by_packet=(192,192)))
        for i in range(2):
            origin=i*512
            part=Plan(latency=18., demand={'VMEM':4.}, issue_demand={'VMEM':4.},
                      wave_demand={('VMEM',0):2.,('VMEM',1):2.})
            plan.issue_packets.append(dict(register_group=i,vector_elements=1,plan=part,
                wave_line_spans=WaveLines((),(((origin,origin+64),),((origin+64,origin+128),)),(1,1),16)))
            plan.geometry.append(dict(waves=[{},{}], register_group=i, address_ranges_complete=True,
                                      address_ranges=[dict(terms=(),lower=origin,upper=origin+128)]))
        memory = Region('global:out', (((),0,128),((),512,640)),True)
        work = Work(18., {'VMEM':4.,'MEMORY_HBM':12.}, (1,2), writes=True, memory=memory,
                    source_lowering=(op,plan), wire=Wire(384,18.), backing_charges=(BackingCharge('MEMORY_HBM',384),))
        groups = {(0,):'r0', (1,):'r1'}
        ready = store_frontier(hardware, work, groups, None, lambda *args: {'VMEM':2.}, ready_by_wave={'r0','r1'})
        self.assertIsNotNone(ready)
        paths = [n for n in ready.nodes if n.services.get('VMEM')]
        self.assertEqual({n.inputs[0] for n in paths}, {('wave-value',r,w) for r in groups.values() for w in range(2)})
        self.assertEqual(sum(n.wire.bytes for n in ready.nodes if n.wire), 384)
        self.assertEqual([n.memory for n in ready.nodes if n.writes], [memory,memory])
