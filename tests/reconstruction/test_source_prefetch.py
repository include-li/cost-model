"""Retiming prefetch conversion uses the latch SSA proof, not operator names."""
import unittest
from types import SimpleNamespace as Box

from cost_model_ttgir.core.source_prefetch import layout_prefetch_body


def build(consumer=False, fence=False, wider_input=False):
    dtype = Box(shape=(64,), bits=16, registers=2)
    load = Box(uid=3, typ=Box(shape=dtype.shape, bits=dtype.bits, registers=4 if wider_input else 2))
    converted = Box(uid=4, typ=dtype)
    def op(uid,opcode,args=(),results=(),regions=()):
        return Box(uid=uid,opcode=opcode,operands=args,results=results,regions=regions,source_line=uid,block='entry')
    tail = op(104,'scf.yield',(converted,))
    branch = (Box(operations=[op(204,'ttg.local_barrier')]),) if fence else ()
    ops = [op(100,'hcug.buffer_load',results=(load,)),op(101,'ttg.convert_layout',(load,),(converted,)),
           op(102,'arith.addf',(converted,) if consumer else (),regions=branch), tail]
    load.producer, converted.producer = ops[:2]
    hw = Box(uses={4:2 if consumer else 1},layout=lambda t:Box(unique_extent=lambda _:t.registers))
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

    def test_latch_obeys_allocation_and_control_boundaries_like_entry(self):
        for code in ('ttg.local_alloc', 'ttg.local_dealloc', 'scf.if', 'tt.call'):
            hw, loop, body, term = build()
            body.operations[-2].opcode = code
            self.assertEqual(layout_prefetch_body(hw, loop, body, term), (body, ()))

    def test_shared_load_is_not_a_global_prefetch(self):
        hw, loop, body, term = build()
        load = body.operations[0]
        load.opcode = 'tt.load'
        load.operands = (Box(typ=Box(address_space=3)),)
        self.assertEqual(layout_prefetch_body(hw, loop, body, term), (body, ()))


class LoopEntryPrefetch(unittest.TestCase):
    def plan(self, extra='', double_use=False, wider_input=False):
        from cost_model_ttgir.core.source_prefetch import retime_loop_entries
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


class EntryAddressPrefetch(unittest.TestCase):
    def plan(self, *, crossed=None, escapes=False, no_slack=False, last_input=False, earlier_address_use=False, register_limit=None):
        from collections import Counter
        from unittest.mock import patch
        from cost_model_ttgir.core.source_prefetch import retime_entry_addresses

        index = Box(shape=(64,), element='i32', pointer=False)
        scalar = Box(shape=(), element='i32', pointer=False)
        ds = Box(uid=50, typ=scalar)
        initial = Box(uid=51, typ=index)
        after = Box(uid=52, typ=index)
        mask = Box(uid=53, typ=index)
        ptr = Box(uid=54, typ=Box(address_space=1))
        def node(uid, code, args=(), outputs=()):
            return Box(uid=uid, opcode=code, operands=args, results=outputs, block='entry',
                       regions=(), source_line=uid)
        ops = [node(1, 'arith.constant', outputs=(ds,)),
               node(2, 'tt.make_range', outputs=(initial,)),
               node(3, 'tt.make_range', outputs=(after,)),
               node(4, 'arith.cmpi', (after, ds if not last_input else initial), (mask,)),
               node(5, 'hcug.buffer_load', (ptr, initial))]
        if crossed:
            ops.append(node(6, crossed))
        if earlier_address_use:
            ops.append(node(8, 'hcug.buffer_load', (ptr, after)))
        ops.append(node(7, 'hcug.buffer_load', (ptr, after, mask)))
        ct = Counter(v.uid for op in ops for v in op.operands)
        if escapes:
            ct[mask.uid] += 1
        hw = Box(p=None, uses=ct, plan=lambda _: Box(temporary_registers=(0,0)),
                 cal=Box(contract=Box(balanced_occupancy=lambda r: 1 if no_slack or (
                     register_limit is not None and r['vgpr'] > register_limit) else 4)))
        with patch('cost_model_ttgir.models.ttgir.ttgir_hardware.register_words', return_value=2):
            return ops, retime_entry_addresses(hw, ops, {'vgpr':15}, 2)

    def test_only_late_address_slice_moves_after_first_memory(self):
        old,(ordered, lines, _) = self.plan()
        self.assertEqual([n.uid for n in old], [1,2,3,4,5,7])
        self.assertEqual([n.uid for n in ordered], [1,2,5,3,4,7])
        self.assertEqual(lines, (3,4))

    def test_move_to_distinct_consumers_or_to_before_the_conversion(self):
        _, (ordered, lines, _) = self.plan(earlier_address_use=True)
        self.assertEqual([n.uid for n in ordered], [1,2,5,3,8,4,7])
        self.assertEqual(lines, (3,4))
        _, (ordered, lines, _) = self.plan(crossed='ttg.convert_layout')
        self.assertEqual([n.uid for n in ordered], [1,2,5,3,4,6,7])
        self.assertEqual(lines, (3,4))

    def test_memory_scope_use_and_pressure_fallback(self):
        for flags in ({'crossed':'gpu.barrier'}, {'escapes':True}, {'no_slack':True},
                      {'last_input':True, 'no_slack':True}):
            with self.subTest(flags=flags):
                old, result = self.plan(**flags)
                self.assertEqual(result, (old, (), 0))

    def test_an_extended_input_is_charged_and_can_use_available_slots(self):
        _, (ordered, lines, _) = self.plan(last_input=True, register_limit=21)
        self.assertEqual([n.uid for n in ordered], [1,2,5,3,4,7])
        self.assertEqual(lines, (3,4))
        old, blocked = self.plan(last_input=True, register_limit=20)
        self.assertEqual(blocked, (old, (), 0))


class EntryReadWindow(unittest.TestCase):
    def plan(self, *, load_dependent=False, boundary=None, pressure_limit=None, escape_mask=False):
        from collections import Counter
        from unittest.mock import patch
        from cost_model_ttgir.core.source_prefetch import retime_entry_addresses

        index = Box(shape=(64,), element='i32', pointer=False)
        f32 = Box(shape=(64,), element='f32', pointer=False)
        ptr = Box(uid=51, typ=Box(address_space=1))
        base, mask, a, b, y, shift, addr = [Box(uid=i, typ=typ) for i,typ in enumerate(
            (index,index,index,index,f32,index,index), 60)]
        def node(uid, code, args=(), outputs=()):
            return Box(uid=uid, opcode=code, operands=args, results=outputs, block='entry',
                       regions=(), source_line=uid)
        ops = [node(1, 'tt.make_range', outputs=(base,)),
               node(2, 'arith.cmpi', (base, base), (mask,)),
               node(3, 'hcug.buffer_load', (ptr, base), (a,)),
               node(4, 'hcug.buffer_load', (ptr, base), (b,)),
               node(5, 'arith.extf', (a,), (y,))]
        if boundary:
            ops.append(node(6, boundary))
        ops += [node(7, 'arith.addi', (b if load_dependent else base, base), (shift,)),
                node(8, 'arith.muli', (shift, base), (addr,)),
                node(9, 'hcug.buffer_store', (y, ptr, addr, mask))]
        counts = Counter(v.uid for op in ops for v in op.operands)
        if escape_mask:
            counts[mask.uid] += 1
        calls = []
        def occupancy(estimate):
            calls.append(estimate['vgpr'])
            return 1 if pressure_limit is not None and estimate['vgpr'] > pressure_limit else 4
        hw = Box(p=Box(arguments=(ptr,)), uses=counts,
                 plan=lambda _: Box(temporary_registers=(0, 0)),
                 cal=Box(contract=Box(balanced_occupancy=occupancy)))
        with patch('cost_model_ttgir.models.ttgir.ttgir_hardware.register_words', return_value=2):
            return ops, retime_entry_addresses(hw, ops, {'vgpr':15}, 2), calls

    def test_only_independent_writeback_preparation_moves_into_read_window(self):
        before, (after, lines, _), _ = self.plan()
        self.assertEqual([o.uid for o in after], [1,3,4,2,7,8,5,9])
        self.assertEqual(lines, (2,7,8))
        self.assertEqual([o.uid for o in before if o.opcode.startswith('hcug.')],
                         [o.uid for o in after if o.opcode.startswith('hcug.')])

    def test_wait_for_loaded_operand_keeps_its_address_outside_the_window(self):
        _, (after, lines, _), _ = self.plan(load_dependent=True)
        self.assertEqual([o.uid for o in after], [1,3,4,2,5,7,8,9])
        self.assertEqual(lines, (2,))

    def test_reject_unseen_uses_and_do_not_hoist_across_scratch(self):
        for boundary in ('ttg.convert_layout', 'gpu.barrier'):
            with self.subTest(boundary=boundary):
                _, (after, _, _), _ = self.plan(boundary=boundary)
                ids = [o.uid for o in after]
                self.assertLess(ids.index(6), ids.index(7))
                self.assertLess(ids.index(6), ids.index(8))
        _, (after, lines, _), _ = self.plan(escape_mask=True)
        self.assertEqual([o.uid for o in after], [1,2,3,4,7,8,5,9])
        self.assertEqual(lines, (7,8))

    def test_pressure_veto_preserves_existing_sink_order(self):
        _, (after, lines, extra), calls = self.plan(pressure_limit=19)
        self.assertEqual([o.uid for o in after], [1,3,4,5,7,8,2,9])
        self.assertEqual(lines, (2,))
        self.assertEqual(extra, 4)
        self.assertGreater(calls[0], calls[-1])


class EntryIndependentScalarRead(unittest.TestCase):
    def plan(self, *, middle=None, dependent=False, bound=True, reserved=0):
        from unittest.mock import patch
        from cost_model_ttgir.core.source_prefetch import retime_entry_scalar_read

        tensor = Box(shape=(64,), element='f16', pointer=False)
        scalar = Box(shape=(), element='i32', pointer=False, address_space=0)
        ptr = Box(shape=(), element='pointer', pointer=True, address_space=1)
        def value(uid, typ):
            return Box(uid=uid, typ=typ, producer=None)
        def node(uid, code, args=(), outputs=()):
            op = Box(uid=uid, opcode=code, operands=args, results=outputs, block='entry', regions=(),
                     source_line=uid, text=code, attrs={})
            for v in outputs:
                v.producer = op
            return op
        pid, offset, ptr_value, loaded, data = (value(i,t) for i,t in enumerate((scalar,scalar,ptr,scalar,tensor)))
        ops = [node(10,'tt.get_program_id',outputs=(pid,)),
               node(11,'arith.addi',(pid,)), node(12,'hcug.buffer_load',(value(9,ptr),),(data,))]
        if middle:
            ops.append(node(13,middle))
        ops.extend((node(14,'arith.muli',(data if dependent else pid,),(offset,)),
                    node(15,'tt.addptr',(value(8,ptr),offset),(ptr_value,)),node(16,'tt.load',(ptr_value,),(loaded,))))
        hw = Box(immutable_read_scopes={16:0} if bound else {}, scalar_uniform=lambda _:True,
                 p=None,plan=lambda _:Box(temporary_registers=(0,0)),
                 cal=Box(contract=Box(balanced_occupancy=lambda facts: 4 if facts['vgpr'] <= 21 else 1)))
        with patch('cost_model_ttgir.models.ttgir.ttgir_hardware.register_words', return_value=2):
            return ops, retime_entry_scalar_read(hw, ops, {'vgpr':15}, 2, reserved=reserved)

    def test_independent_scalar_slice_starts_before_tensor_issues(self):
        old, (ordered, moved) = self.plan()
        self.assertEqual([op.uid for op in old], [10,11,12,14,15,16])
        self.assertEqual([op.uid for op in ordered], [10,14,15,16,11,12])
        self.assertEqual(moved, (14,15,16))

    def test_memory_and_pressure_proofs_are_required(self):
        for flags in ({'middle':'hcug.buffer_store'}, {'middle':'gpu.barrier'},
                      {'middle':'ttg.convert_layout'}, {'dependent':True}, {'bound':False}, {'reserved':1}):
            with self.subTest(flags=flags):
                old, result = self.plan(**flags)
                self.assertEqual(result, (old, ()))
