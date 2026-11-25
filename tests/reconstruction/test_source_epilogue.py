"""Only pure preparation can overlap a compiler-generated output fence."""
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from cost_model_mix.core.algebra import Work, work_totals
from cost_model_mix.core.hardware_contract import GFX936
from cost_model_mix.core.memory import Region
from cost_model_mix.core.source_epilogue import schedule_store_preparation


def fixture():
    ty = NS(bits=32, shape=(64,), layout='#register', element='f32', storage='register')
    x = NS(uid=1, typ=ty, producer=None)
    cvt = NS(uid=2, opcode='ttg.convert_layout', operands=(x,))
    converted = NS(uid=3, typ=ty, producer=cvt)
    cvt.results = (converted,)
    store0 = NS(uid=4, opcode='hcug.buffer_store', operands=(converted,))
    pure = NS(uid=5, opcode='arith.truncf', operands=(x,))
    other = NS(uid=6, typ=ty, producer=pure)
    pure.results = (other,)
    store1 = NS(uid=7, opcode='hcug.buffer_store', operands=(other,))
    operations = [cvt, store0, pure, store1]
    hw = NS(p=NS(root=NS(operations=operations, blocks=()), arguments=(x,)),
            cal=NS(contract=GFX936), plan=lambda op:NS(temporary_registers=(0,0)))
    a, b = Region('global:a', (((),0,64),),True), Region('global:b', (((),0,64),),True)
    nodes = [Work(40., {'LGKM':1., 'LDS_MEMORY':4.}, (1,), ('issue',), source_operation=2),
             Work(18., inputs=('issue',), outputs=('published',), barrier=True, gate=True,
                  waits=(('lgkm',0),), barrier_scope='lds_publication', source_operation=2),
             Work(52., {'LGKM':1., 'LDS_MEMORY':4.}, ('published',), (3,), source_operation=2),
             Work(50., {'VMEM':2.}, (3,), writes=True, memory=a, source_operation=4),
             Work(12., {'VALU':8.}, (1,), (6,), source_operation=5),
             Work(50., {'VMEM':2.}, (6,), writes=True, memory=b, source_operation=7)]
    estimate = dict(num_waves=16, vgpr=32, vgpr_upper=32, shared_bytes=2048)
    return hw, nodes, estimate


class StorePreparation(TestCase):
    @patch('cost_model_mix.core.source_epilogue.register_words', return_value=4)
    def test_pure_prepare_moves_but_wait_and_stores_keep_original_order(self, unused):
        hw, nodes, estimate = fixture()
        evidence = {}
        prepared = schedule_store_preparation(hw, nodes, estimate, 2, evidence)
        self.assertEqual(prepared, [nodes[0], nodes[4], *nodes[1:4], nodes[5]])
        self.assertEqual(work_totals(prepared), work_totals(nodes))
        self.assertEqual(evidence['epilogue_store_preparation']['extra_vgpr_upper'], 4)

    @patch('cost_model_mix.core.source_epilogue.register_words', return_value=4)
    def test_true_data_edge_and_residency_pressure_both_prevent_motion(self, unused):
        hw, nodes, estimate = fixture()
        dependent = [*nodes[:4], replace(nodes[4], inputs=(3,)), nodes[5]]
        self.assertIs(schedule_store_preparation(hw, dependent, estimate, 2, {}), dependent)
        high = dict(estimate, vgpr=96, vgpr_upper=96)
        self.assertIs(schedule_store_preparation(hw, nodes, high, 2, {}), nodes)

    @patch('cost_model_mix.core.source_epilogue.register_words', return_value=4)
    def test_second_publication_can_prepare_a_value_from_the_first_exchange(self, unused):
        hw, nodes, estimate = fixture()
        second = NS(uid=8, opcode='ttg.convert_layout')
        hw.p.root.operations.append(second)
        begin = replace(nodes[0], source_operation=8, inputs=(1,), outputs=('sent8',))
        publish = replace(nodes[1], source_operation=8, inputs=('sent8',), outputs=('published8',))
        received = replace(nodes[2], source_operation=8,inputs=('published8',),outputs=(9,))
        prepare = replace(nodes[4], inputs=(3,))
        body = [*nodes[:3], begin,publish,received,nodes[3],prepare,nodes[5]]
        evidence = {}
        output = schedule_store_preparation(hw,body,estimate,2,evidence)
        self.assertEqual(output,[*nodes[:3],begin,prepare,publish,received,nodes[3],nodes[5]])
        self.assertEqual(evidence['epilogue_store_preparation']['publication_windows'],1)
        self.assertEqual(work_totals(body),work_totals(output))

    @patch('cost_model_mix.core.source_epilogue.register_words', return_value=4)
    def test_opaque_register_math_is_not_a_caller_memory_fence(self, unused):
        hw, nodes, estimate = fixture()
        div = NS(uid=8, opcode='arith.divf')
        hw.p.root.operations.append(div)
        math = Work(90., {'SFU':4.,'VALU':2.}, (3,), (8,), source_operation=8)
        body = [*nodes[:3], math,*nodes[3:]]
        pure = schedule_store_preparation(hw, body, estimate, 2, {})
        self.assertEqual(pure, [nodes[0],nodes[4],*nodes[1:3],math,nodes[3],nodes[5]])
        # A real fence (as opposed to opaque register arithmetic) still
        # prevents the whole epilogue motion across it.
        body = [*nodes[:3],replace(math,gate=True),*nodes[3:]]
        self.assertIs(schedule_store_preparation(hw, body, estimate, 2, {}),body)
