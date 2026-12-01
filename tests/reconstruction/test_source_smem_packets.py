from collections import Counter
from types import SimpleNamespace as NS
import unittest

from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_smem_packets import combine_entry_smem
from cost_model_ttgir.models.ttgir.geometry import Expr
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Pointer


def fixture(offsets, alignment=64):
    operations = [NS(uid=i, opcode='tt.load', operands=(i,)) for i in range(len(offsets))]
    pointers = [Pointer('in', Expr(offset, (('pid', 16),))) for offset in offsets]
    storage = Region('global:in')
    nodes = [Work(50., {'SALU': 1.}, ('address'+str(i),), ('result'+str(i),), reads=True,
                  memory=storage, request='lgkm', source=i, source_operation=i) for i in range(len(offsets))]
    def price(opcode, kind, **kwargs):
        return Plan(latency=70., demand={'SALU': 1.}, lookups=[{'price': {'evidence': 'measured_single_request_scene'}}])
    hw = NS(p=NS(warps=1, root=NS(operations=operations)), primitive=price,
            entry_smem_sites={op.uid for op in operations}, arguments={'in': NS(alignment=alignment)},
            symbolic=NS(evaluate=pointers.__getitem__))
    evidence = {'instructions': Counter(s_load_dword=len(offsets)), 'primitives': {'s_load_dword'}}
    def replay(hw, op, plan, inputs, outputs):
        return Work(plan.latency, plan.demand, inputs, outputs, memory=storage, reads=plan.reads, request='lgkm')
    return hw, nodes, evidence, replay


class EntrySMEM(unittest.TestCase):
    def test_adjacent_16_words_share_one_completion_and_alias(self):
        hw, nodes, evidence, replay = fixture(range(16), alignment=4)
        (wide,) = combine_entry_smem(hw, nodes, evidence, replay)
        self.assertEqual(wide.outputs, tuple(x.outputs[0] for x in nodes))
        self.assertEqual(wide.inputs, nodes[0].inputs)
        self.assertEqual(wide.memory, nodes[0].memory)
        self.assertEqual(wide.latency, 70.)
        self.assertEqual(evidence['entry_smem_packets'][0]['primitive'], 's_load_dwordx16')

    def test_hole_alignment_live_uses_and_writes_are_not_crossed(self):
        for offsets, alignment in [((0, 2), 64), ((0, 1), 2)]:
            hw, nodes, ev, replay = fixture(offsets, alignment)
            self.assertIs(combine_entry_smem(hw, nodes, ev, replay), nodes)
        for effect in [Work(1., inputs=('result0',)), Work(1., writes=True)]:
            hw, nodes, ev, replay = fixture(range(2))
            nodes.insert(1, effect)
            self.assertIs(combine_entry_smem(hw, nodes, ev, replay), nodes)

    def test_unused_pointer_scaffolding_is_removed_only_after_rewiring(self):
        hw, nodes, ev, replay = fixture(range(2), alignment=4)
        address = Work(5., {'SALU': 2.}, ('base', 'index1'), ('address1',), source_operation=99)
        hw.p.root.operations.insert(1, NS(uid=99, opcode='tt.addptr'))
        nodes.insert(1, address)
        (wide,) = combine_entry_smem(hw, nodes, ev, replay)
        self.assertEqual(wide.inputs, ('address0',))
        self.assertEqual(ev['entry_smem_removed_address_instructions'], 1)
        use = Work(0., inputs=('address1',), outputs=('other',))
        result = combine_entry_smem(hw, [*nodes, use], ev, replay)
        self.assertIn(address, result)
