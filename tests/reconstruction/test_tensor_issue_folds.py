"""TTGIR-only proofs for bitwise lane exchange, tensor masks and one-wave views."""
from collections import defaultdict
from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.source_mask_controls import prove_tensor_mask_folds
from cost_model_ttgir.core.source_peer_exchange import prove_peer_exchanges
from cost_model_ttgir.core.source_reduce_frontier import one_wave_repack
from cost_model_ttgir.models.ttgir.linear_layout import LinearLayout
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
from cost_model_ttgir.models.ttgir.ttgir_issue_scope import assign_work
from cost_model_ttgir.models.ttgir.ttgir_ir import Evaluator, Reader


HEAD='''#b = #ttg.blocked<{sizePerThread = [1, 1], threadsPerWarp = [2, 32], warpsPerCTA = [1, 1], order = [0, 1]}>
#r = #ttg.slice<{dim = 0, parent = #b}>
module attributes {"ttg.num-warps" = 1 : i32, ttg.target = "hip:gfx936"} {
 tt.func public @k(%x: tensor<2x2xi32, #b>, %y: tensor<2x2xi32, #b>) {
'''


class FakeHardware:
    def __init__(self,body):
        self.p=Reader(HEAD+body+'\n tt.return\n }\n}').read()
        self.symbolic=Evaluator(self.p,{})
        users=defaultdict(list)
        for op in self.p.operations:
            for i,v in enumerate(op.operands): users[v.uid].append((op,i))
        self.demand=SimpleNamespace(users=users)

    def layout(self,typ):
        return LinearLayout(typ.shape,((),((1,0),(0,1)),(),()))

    def primitive(self,key,kind,count,width=0,waves=None,**kwargs):
        port='SALU' if kind=='salu' else 'VALU'
        n=waves or 1
        p=Plan(latency=4.,demand={port:4.*count*n},lookups=[dict(primitive=key,kind=kind,
            inferred_instructions_per_wave=count,issued_waves=n)])
        assign_work(p,{w:1. for w in range(n)})
        return p

    def plan(self,op):
        if op.opcode=='tt.reduce':
            return self.primitive('v_mov_b32_dpp','shuffle',1).add(self.primitive('v_xor_b32','valu',1))
        return self.primitive('v_cmp_ne_u32','valu',1)


MASK='''
  %lt = arith.cmpi ult, %x, %y : tensor<2x2xi32, #b>
  %lt32 = arith.extui %lt : tensor<2x2xi1, #b> to tensor<2x2xi32, #b>
  %r = tt.make_range {start = 0 : i32, end = 2 : i32} : tensor<2xi32, #r>
  %v = tt.expand_dims %r {axis = 0 : i32} : tensor<2xi32, #r> -> tensor<1x2xi32, #b>
  %all = tt.broadcast %v : tensor<1x2xi32, #b> -> tensor<2x2xi32, #b>
  %flag = arith.cmpi ne, %lt32, %all : tensor<2x2xi32, #b>
  %out = arith.select %flag, %x, %y : tensor<2x2xi1, #b>, tensor<2x2xi32, #b>
'''

PEER='''
  %both = "tt.reduce"(%x) <{axis = 0 : i32}> ({
  ^bb0(%a: i32, %b: i32):
    %fold = arith.xori %a, %b : i32
    tt.reduce.return %fold : i32
  }) : (tensor<2x2xi32, #b>) -> tensor<2xi32, #r>
  %single = tt.expand_dims %both {axis = 0 : i32} : tensor<2xi32, #r> -> tensor<1x2xi32, #b>
  %duplicate = tt.broadcast %single : tensor<1x2xi32, #b> -> tensor<2x2xi32, #b>
  %peer = arith.xori %x, %duplicate : tensor<2x2xi32, #b>
'''


class TensorIssueFolds(unittest.TestCase):
    def test_keeps_integer_lane_selector_but_combines_after_its_compare(self):
        hw=FakeHardware(MASK)
        ops={op.results[0].name:op for op in hw.p.operations if op.results}
        plans=prove_tensor_mask_folds(hw)
        self.assertFalse(plans[ops['%lt32'].uid].demand)
        compare=plans[ops['%flag'].uid]
        self.assertEqual([r['primitive'] for r in compare.lookups],['v_cmp_ne_u32','s_xor_b64'])
        self.assertEqual(len(compare.ordered_phases),2)
        self.assertEqual(compare.wave_demand,{('VALU',0):4.,('SALU',0):4.})

    def test_escaping_integer_and_unbounded_lane_value_are_not_folded(self):
        escaped=MASK+'\n  %use = arith.addi %lt32, %y : tensor<2x2xi32, #b>'
        self.assertEqual(prove_tensor_mask_folds(FakeHardware(escaped)),{})
        self.assertEqual(prove_tensor_mask_folds(FakeHardware(MASK.replace('%lt32, %all','%lt32, %y'))),{})

    def test_peer_motion_is_kept_but_the_two_xor_combines_go_away(self):
        hw=FakeHardware(PEER)
        ops={op.results[0].name:op for op in hw.p.operations if op.results}
        plans=prove_peer_exchanges(hw)
        self.assertEqual([r['primitive'] for r in plans[ops['%both'].uid].lookups],['v_mov_b32_dpp'])
        self.assertFalse(plans[ops['%peer'].uid].demand)
        self.assertEqual(prove_peer_exchanges(FakeHardware(PEER.replace('arith.xori %x, %duplicate',
                                                                     'arith.xori %y, %duplicate'))),{})
        hw.layout=lambda ty:LinearLayout(ty.shape,((),((1,1),(0,1)),(),()))
        self.assertEqual(prove_peer_exchanges(hw),{})

    def test_single_wave_repack_keeps_unpacked_slot_order_across_lane_labels(self):
        a=SimpleNamespace(element='f32',shape=(16,),layout='a')
        b=SimpleNamespace(element='f32',shape=(16,),layout='b')
        op=SimpleNamespace(opcode='tt.reshape',operands=(SimpleNamespace(uid=1,typ=a),),
                           results=(SimpleNamespace(uid=2,typ=b),))
        work=Work(0.,inputs=(1,),outputs=(2,),source_lowering=(op,Plan()))
        layouts={'a':LinearLayout((16,),(((1,),(2,)),((4,),(8,)),(),())),
                 'b':LinearLayout((16,),(((1,),(2,)),((8,),(4,)),(),()))}
        hw=SimpleNamespace(p=SimpleNamespace(warps=1),layout=lambda t:layouts[t.layout])
        self.assertEqual(one_wave_repack(hw,work),(0,1,2,3))
        self.assertIsNone(one_wave_repack(hw,replace(work,latency=1.)))
        hw.p.warps=2
        self.assertIsNone(one_wave_repack(hw,work))
