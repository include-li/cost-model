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


class LoopEntryPrefetch(unittest.TestCase):
    def plan(self, extra='', double_use=False, wider_input=False):
        from cost_model_mix.core.source_prefetch import retime_loop_entries
        dtype = Box(shape=(16,32), bits=16, registers=4)
        source = Box(shape=dtype.shape, bits=dtype.bits, registers=8 if wider_input else 4)
        value = Box(uid=40, typ=source)
        cvted = Box(uid=41, typ=dtype)
        def op(uid, code, operands=(), results=(), **kw):
            return Box(uid=uid, opcode=code, operands=operands, results=results, regions=(),
                       source_line=uid, block='entry', **kw)
        a=op(10,'hcug.buffer_load',results=(value,));value.producer=a
        b=op(11,'ttg.convert_layout',(value,),(cvted,));cvted.producer=b
        c=op(13,'hcug.buffer_load'); d=op(14,'ttg.local_store')
        end=op(15,'scf.for',loop_arguments=(Box(initial=cvted),))
        orig = (a,b,*((op(12,extra),) if extra else ()),c,d,end)
        hw=Box(uses={41:2 if double_use else 1},layout=lambda t:Box(unique_extent=lambda _:t.registers))
        return orig, retime_loop_entries(hw, orig)

    def test_carried_conversion_sinks_and_keeps_each_memory_effect_order(self):
        old,(reordered,proof)=self.plan()
        self.assertEqual([x.uid for x in old],[10,11,13,14,15])
        self.assertEqual([x.uid for x in reordered],[10,13,14,11,15])
        self.assertEqual(proof,({'loop_line':15,'conversion_lines':[11]},))

    def test_cannot_move_across_explicit_fence_allocation_branch_or_use(self):
        for spec in [{'extra':x} for x in ('ttg.barrier','ttg.local_alloc','ttg.local_dealloc','scf.if','cf.br')]+[
                {'double_use':True},{'wider_input':True}]:
            old, result = self.plan(**spec)
            self.assertEqual(result,(old,()))
