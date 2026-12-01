import unittest

from cost_model_ttgir.core.algebra import Schedule, Work, work_totals
from cost_model_ttgir.core.source_circuits import expose_component_circuit
from cost_model_ttgir.models.ttgir.ttgir_lowering import CircuitInstruction, ComponentCircuit


class ComponentCircuitTests(unittest.TestCase):
    def test_other_components_issue_while_the_first_waits_for_its_raw(self):
        circuit = ComponentCircuit((CircuitInstruction('SFU', 1., 8., ()),
                                    CircuitInstruction('VALU', 2., 3., (0,))), 2, 1)
        work = Work(22., {'SFU': 2., 'VALU': 4.}, outputs=('converted',),
                    issue={'SFU': 2., 'VALU': 4.},
                    wave_services=(('SFU', 0, 2.), ('VALU', 0, 4.)))
        expanded = expose_component_circuit(work, 7, circuit)
        self.assertIsNotNone(expanded)
        trace = Schedule(trace_events=True).run(expanded.nodes)
        self.assertEqual(work_totals(expanded.nodes), work.services)
        self.assertEqual([(e.resource, e.start, e.completion) for e in trace.execution_events],
                         [('SFU', 0., 8.), ('SFU', 1., 9.), ('VALU', 8., 11.), ('VALU', 10., 13.)])
        self.assertEqual(max(trace.values['converted'].values()), 13.)

    def test_unequal_wave_counts_cannot_supply_whole_component_packets(self):
        circuit = ComponentCircuit((CircuitInstruction('VALU', 2., 7., ()),), 2, 0)
        work = Work(10., {'VALU': 4.}, outputs=('converted',), issue={'VALU': 4.},
                    wave_services=(('VALU', 0, 4.), ('VALU', 1, 3.)))
        self.assertIsNone(expose_component_circuit(work, 7, circuit))
