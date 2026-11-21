"""Retiming prefetch conversion uses the latch SSA proof, not operator names."""
import unittest
from types import SimpleNamespace as Box

from cost_model_mix.core.source_prefetch import layout_prefetch_body


def build(consumer=False, fence=False, wider_input=False):
    load = Box(uid=3, typ=4 if wider_input else 2)
    converted = Box(uid=4, typ=2)
    def op(uid,opcode,args=(),results=(),regions=()):
        return Box(uid=uid,opcode=opcode,operands=args,results=results,regions=regions,source_line=uid)
    tail = op(104,'scf.yield',(converted,))
    branch = (Box(operations=[op(204,'ttg.local_barrier')]),) if fence else ()
    ops = [op(100,'hcug.buffer_load',results=(load,)),op(101,'ttg.convert_layout',(load,),(converted,)),
           op(102,'arith.addf',(converted,) if consumer else (),regions=branch), tail]
    hw = Box(uses={4:2 if consumer else 1},layout=lambda n:Box(unique_extent=lambda _:n))
    return hw, Box(opcode='scf.for'), Box(uid=1,blocks={},operations=ops), tail


class LatchPrefetch(unittest.TestCase):
    def test_only_the_unconsumed_layout_move_is_sunk_not_the_load(self):
        args=build()
        body, lines=layout_prefetch_body(*args)
        self.assertEqual(lines,(101,))
        self.assertEqual([op.uid for op in body.operations],[100,102,101,104])
        self.assertEqual([op.uid for op in args[2].operations],[100,101,102,104])

    def test_current_consumer_fence_and_pressure_protect_the_early_position(self):
        for flags in ({'consumer':True}, {'fence':True}, {'wider_input':True}):
            params=build(**flags)
            self.assertEqual(layout_prefetch_body(*params),(params[2],()))
