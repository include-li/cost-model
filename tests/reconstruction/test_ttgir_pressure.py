"""Simulated packed register lifetime independently of any operator labels."""
import unittest
from types import SimpleNamespace

from cost_model_ttgir.core.hardware_contract import GFX936
from cost_model_ttgir.core.source import scalar_narrow_load
from cost_model_ttgir.models.ttgir.ttgir_pressure import (
    SpillEvent, captured_loop_indices, packed_register_trace, pressure_trace, width_adjusted_trace,
)


class TTGIRPressure(unittest.TestCase):
    def test_cta_wave_capacity_respects_the_simd_register_file(self):
        self.assertEqual(GFX936.single_cta_vgpr_capacity(8), 256)
        self.assertEqual(GFX936.single_cta_vgpr_capacity(16), 192)

    def test_hoisted_index_reloads_when_consumed_after_eviction(self):
        accesses = [(10, (), (2,)), (11, (2,), ()), (12, (1,), ())]
        trace = packed_register_trace(accesses, {1: 3, 2: 3}, 4, resident_indices={1: 3})
        self.assertEqual(trace, {12: SpillEvent(reloads=((1, 2),))})

    def test_spilled_index_words_keep_their_backing_at_each_use(self):
        accesses = [(10, (1,), ()), (11, (1,), ())]
        trace = packed_register_trace(accesses, {1: 3}, 4, resident_indices={1: 1})
        self.assertEqual(trace, {10: SpillEvent(reloads=((1, 2),)), 11: SpillEvent(reloads=((1, 2),))})

    def test_captured_index_table_only_charges_regions_that_use_it(self):
        typ = SimpleNamespace(shape=(128,), pointer=False, element='i64', bits=64, storage='register')
        index, alias, other = (SimpleNamespace(uid=uid, typ=typ) for uid in range(1, 4))

        def op(uid, opcode, operands=(), results=(), regions=()):
            return SimpleNamespace(uid=uid, opcode=opcode, operands=operands, results=results, regions=regions)

        def region(*operations):
            return SimpleNamespace(blocks={}, arguments=(), operations=operations)

        index.producer = op(10, 'arith.muli', results=(index,))
        view = op(11, 'tt.broadcast', operands=(index,), results=(alias,))
        use = op(12, 'tt.load', operands=(alias,))
        sibling = region(op(13, 'tt.load', results=(other,)), op(14, 'tt.store', operands=(other,)))
        program = SimpleNamespace(values={value.uid: value for value in (index, alias, other)},
                                  root=region(index.producer, op(15, 'scf.for', regions=(region(view, use),)),
                                              op(16, 'scf.for', regions=(sibling,))))
        root = lambda uid: index.uid if uid == alias.uid else uid
        free_alias = lambda operation: operation.opcode == 'tt.broadcast'
        self.assertEqual(list(captured_loop_indices(program, root, free_alias)), [index])
        trace = pressure_trace(program, root, {1: 3, 3: 4}, 4, free_alias, index_slots={1: (3, 1)})
        self.assertEqual(trace, {use.uid: SpillEvent(reloads=((1, 2),))})

    def test_independent_ushort_lds_destinations_are_full_registers(self):
        value = SimpleNamespace(typ=SimpleNamespace(shape=(64,), bytes=2))
        op = SimpleNamespace(opcode='ttg.local_load', results=(value,))
        narrow = {'primitive': 'ds_read_u16', 'kind': 'lds_load'}
        packed = {'primitive': 'ds_read_b64', 'kind': 'lds_load'}
        self.assertTrue(scalar_narrow_load(op, SimpleNamespace(lookups=[narrow])))
        self.assertFalse(scalar_narrow_load(op, SimpleNamespace(lookups=[narrow, packed])))

    def test_definitions_only_spill_the_excess_with_a_later_use(self):
        ops = [(10, (), (1,)), (11, (), (2,)), (12, (2,), ()), (13, (1,), ())]
        self.assertEqual(packed_register_trace(ops, {1:3, 2:3}, 4), {
            11: SpillEvent(after=((1, 2),)), 13: SpillEvent(reloads=((1, 2),))})
        self.assertEqual(packed_register_trace(ops, {1:3, 2:3}, 6), {})

    def test_read_only_backing_is_not_written_twice(self):
        ops = [(10, (), (1,)), (11, (), (2,)), (12, (2,), ()), (13, (1,), ()),
               (14, (), (3,)), (15, (3,), ()), (16, (1,), ())]
        self.assertEqual(packed_register_trace(ops, {1:3, 2:3, 3:3}, 4), {
            11: SpillEvent(after=((1, 2),)), 13: SpillEvent(reloads=((1, 2),)),
            16: SpillEvent(reloads=((1, 2),))})

    def test_unused_virtual_result_does_not_use_slots(self):
        self.assertEqual(packed_register_trace([(1, (), (5,))], {5:100}, 4), {})

    def test_exchange_payload_is_tracked_across_its_later_use(self):
        typ = SimpleNamespace(shape=(256,), pointer=False, element='bf16', storage='register')
        a, b, c = [SimpleNamespace(uid=i, typ=typ) for i in range(1,4)]
        def op(uid, opcode, args, defs):
            return SimpleNamespace(uid=uid, opcode=opcode, operands=args, results=defs, regions=())
        program = SimpleNamespace(root=SimpleNamespace(blocks={},operations=[
            op(10, 'tt.load', (), (a,)), op(11, 'ttg.convert_layout', (a,), (b,)),
            op(12, 'tt.load', (), (c,)), op(13, 'tt.store', (c,), ()), op(14, 'tt.store', (b,), ())]))
        self.assertEqual(pressure_trace(program,lambda x:x,{1:3,2:3,3:3},4,lambda _:False), {
            12: SpillEvent(after=((2,2),)), 14: SpillEvent(reloads=((2,2),))})
        self.assertEqual(pressure_trace(program,lambda x:1 if x==2 else x,{1:3,3:3},4,lambda op:op.uid==11), {
            12: SpillEvent(after=((1,2),)), 14: SpillEvent(reloads=((1,2),))})

    def test_loaded_index_transform_remains_real_even_if_source_dies(self):
        typ=SimpleNamespace(shape=(256,),pointer=False,element='i32',storage='register')
        a,b,c,d=[SimpleNamespace(uid=i,typ=typ) for i in range(1,5)]
        def op(uid,opc,args,defs):
            return SimpleNamespace(uid=uid,opcode=opc,operands=args,results=defs,regions=())
        program=SimpleNamespace(root=SimpleNamespace(blocks={},operations=[
            op(10,'tt.make_range',(),(d,)),op(11,'tt.load',(),(a,)),
            op(12,'arith.select',(a,d),(b,)),op(13,'tt.load',(),(c,)),
            op(14,'tt.store',(c,),()),op(15,'tt.store',(b,d),())]))
        self.assertEqual(pressure_trace(program,lambda x:x,{1:3,2:3,3:3,4:40},4,lambda _:False), {
            13: SpillEvent(after=((2,2),)),15: SpillEvent(reloads=((2,2),))})

    def test_scalar_load_results_do_not_fit_two_per_vgpr_in_the_unpacked_witness(self):
        typ=SimpleNamespace(shape=(4,),pointer=False,element='bf16',storage='register')
        a,b=[SimpleNamespace(uid=n,typ=typ) for n in (1,2)]
        def op(uid,opc,args,defs):
            return SimpleNamespace(uid=uid,opcode=opc,operands=args,results=defs,regions=())
        p=SimpleNamespace(root=SimpleNamespace(blocks={},operations=[
            op(10,'hcug.buffer_load',(),(a,)),op(11,'hcug.buffer_load',(),(b,)),
            op(12,'tt.store',(b,),()),op(13,'tt.store',(a,),())]))
        recipe=({1:1,2:2},{1:2,2:2},{1:4,2:4},frozenset(),{})
        self.assertEqual(width_adjusted_trace(p,recipe,[],4), {})
        self.assertEqual(width_adjusted_trace(p,recipe,[1],4),{
            11:SpillEvent(after=((1,2),)),13:SpillEvent(reloads=((1,2),))})

    def test_loop_carry_competes_with_packed_operands_in_its_body(self):
        typ = SimpleNamespace(shape=(256,), pointer=False, element='bf16', storage='register')
        carry, left, right = (SimpleNamespace(uid=i, typ=typ) for i in range(1, 4))
        operations = [
            SimpleNamespace(uid=10, opcode='ttg.local_load', operands=(), results=(left,), regions=()),
            SimpleNamespace(uid=11, opcode='ttg.local_load', operands=(), results=(right,), regions=()),
            SimpleNamespace(uid=12, opcode='tt.dot', operands=(left, right, carry), results=(carry,), regions=()),
            SimpleNamespace(uid=13, opcode='scf.yield', operands=(carry,), results=(), regions=()),
        ]
        body = SimpleNamespace(arguments=(carry,), blocks={}, operations=operations)
        loop = SimpleNamespace(opcode='scf.for', regions=(body,))
        program = SimpleNamespace(root=SimpleNamespace(blocks={}, operations=(loop,)))
        self.assertEqual(pressure_trace(program, lambda x: x, {1: 4, 2: 2, 3: 2}, 6, lambda _: False), {
            11: SpillEvent(after=((3, 2),)), 12: SpillEvent(reloads=((3, 2),))})

    def test_child_frame_includes_materialized_inputs_read_from_parent(self):
        typ = SimpleNamespace(shape=(256,), pointer=False, element='bf16', storage='register')
        parent_value, child_value = (SimpleNamespace(uid=i, typ=typ) for i in (1, 2))
        parent_load = SimpleNamespace(uid=10, opcode='tt.load', operands=(), results=(parent_value,), regions=())
        body = [
            SimpleNamespace(uid=12, opcode='tt.load', operands=(), results=(child_value,), regions=()),
            SimpleNamespace(uid=13, opcode='tt.store', operands=(child_value,), results=(), regions=()),
            SimpleNamespace(uid=14, opcode='tt.store', operands=(parent_value,), results=(), regions=()),
        ]
        branch = SimpleNamespace(uid=11, opcode='scf.if', regions=(SimpleNamespace(blocks={}, operations=body),))
        program = SimpleNamespace(root=SimpleNamespace(blocks={}, operations=(parent_load, branch)),
                                  operations=[parent_load, branch, *body])
        self.assertEqual(pressure_trace(program, lambda x: x, {1: 4, 2: 4}, 6, lambda _: False), {
            12: SpillEvent(after=((1, 2),)), 14: SpillEvent(reloads=((1, 2),))})
