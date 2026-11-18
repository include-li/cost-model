"""Source initializer contracts are distinct from observed tensor payloads."""
import copy
import unittest

from cost_model_mix.inputs import validate_request,InputError
from cost_model_mix.models.static_memory import StaticMemory,Initializer,pointer_roots,written_bases,uniform_trip_count
from cost_model_mix.models.ttgir.ttgir_ir import Reader,Evaluator,known
from cost_model_mix.models.ttgir.abstract_addresses import evaluate
from cost_model_mix.models.ttgir.geometry import Expr
from cost_model_mix.models.ttgir.scalar_literals import comparison_literal
from cost_model_mix.models.native.geometry import LaneAnalyzer
from cost_model_mix.models.native.extract import parse_loops
from cost_model_mix.models.grid_domain import coordinates
from cost_model_mix.core.source import check_control


def fact(value,shape=(8,)):
    return {'shape':list(shape),'dtype':'i32','strides':[1],'offset':0,
            'initializer':{'kind':'fill','value':value},
            'source_proof':{'kind':'source_initializer.v1','tensor_payload_read':False,
                            'source_sha256':'a'*64,'source_node':'synthetic initializer:1'}}


LOOP='''module attributes {"ttg.num-warps" = 1 : i32} {
tt.func public @test(%lengths: !tt.ptr<i32>) {
  %request = tt.get_program_id x : i32
  %worker = tt.get_program_id y : i32
  %pointer = tt.addptr %lengths, %request : !tt.ptr<i32>, i32
  %end = tt.load %pointer : !tt.ptr<i32>
  %step = arith.constant 128 : i32
  scf.for %iv = %worker to %end step %step : i32 {
    scf.yield
  }
  tt.return
}
}'''


class StaticInputFacts(unittest.TestCase):
    def test_source_proof_and_dtype_are_mandatory(self):
        for change in ({'source_proof':{}},{'dtype':'f32'},{'initializer':{'kind':'fill','value':1<<32}}):
            row=fact(7);row.update(change)
            with self.assertRaises(ValueError):Initializer.parse(row)
        row=fact(7);row['source_proof']['tensor_payload_read']=True
        with self.assertRaises(ValueError):Initializer.parse(row)

    def test_literals_and_affine_initializers_do_not_guess_indices(self):
        row=fact(0,shape=(4,));row['initializer']={'kind':'literal','values':[0,4,8,12]}
        initializer=Initializer.parse(row);index=Expr.symbol('index')
        self.assertEqual(initializer.read(index,{'index':(0,3)}),index.times(4))
        self.assertIsNone(initializer.read(index,{'index':(0,4)}))
        row['initializer']['values']=[0,7,8,12];initializer=Initializer.parse(row)
        self.assertEqual(initializer.read(1,{}),7)
        self.assertIsNone(initializer.read(index,{'index':(0,3)}))

    def test_initializer_identity_invalidates_both_value_and_address_caches(self):
        program=Reader(LOOP).read();load=next(op.results[0] for op in program.operations if op.opcode=='tt.load')
        ev=Evaluator(program,pid=(2,0,0),grid=(8,128,1),static_memory=StaticMemory({'lengths':fact(7)}))
        self.assertEqual(known(ev.evaluate(load)),7)
        self.assertEqual(known(evaluate(ev,load)),7)
        ev.static_memory=StaticMemory({'lengths':fact(9)})
        self.assertEqual(known(ev.evaluate(load)),9)
        self.assertEqual(known(evaluate(ev,load)),9)
        self.assertEqual(known(ev.fork().evaluate(load)),9)

    def test_whole_launch_trip_count_not_pid_zero_sampling(self):
        program=Reader(LOOP).read();op=next(op for op in program.operations if op.opcode=='scf.for')
        memory=StaticMemory({'lengths':fact(1024)})
        ev=Evaluator(program,pid=coordinates(None,(8,128)),grid=(8,128),static_memory=memory)
        self.assertEqual(uniform_trip_count(ev,op)[0],8)
        ev.static_memory=StaticMemory({'lengths':fact(1000)})
        self.assertIsNone(uniform_trip_count(ev,op)[0])
        rows=parse_loops(LOOP,{},constant_arguments={'lengths':fact(1024)},grid=(8,128))
        self.assertEqual(rows[0]['trip_count'],8)
        check_control(program,{'constant_arguments':{'lengths':fact(1024)}},(8,128))

    def test_native_constant_load_is_still_a_memory_access(self):
        text='''define void @test(ptr %lengths) {
entry:
  %pid = call i32 @llvm.amdgcn.workgroup.id.x()
  %pointer = getelementptr i32, ptr %lengths, i32 %pid
  %length = load i32, ptr %pointer
  ret void
}'''
        analyzer=LaneAnalyzer(text,program_ids=(2,0,0),grid_shape=(8,1,1),static_memory=StaticMemory({'lengths':fact(1024)}))
        rows=analyzer.run()
        self.assertEqual(len(rows),1);self.assertEqual(rows[0].kind,'vmem_load')
        self.assertEqual(analyzer.values['%length'][0].known(),1024)
        self.assertEqual(analyzer.control_values['%length'][0].known(),1024)

    def test_carried_pointer_origins_keep_every_possible_storage(self):
        program=Reader('''module attributes {"ttg.num-warps" = 1 : i32} {
tt.func public @test(%p: !tt.ptr<i32>, %q: !tt.ptr<i32>, %flag: i1) {
  %zero = arith.constant 0 : i32
  %one = arith.constant 1 : i32
  %end = arith.constant 2 : i32
  %result = scf.for %iv = %zero to %end step %one iter_args(%carry = %p) -> (!tt.ptr<i32>) {
    %next = arith.select %flag, %carry, %q : !tt.ptr<i32>
    tt.store %carry, %zero : !tt.ptr<i32>
    scf.yield %next : !tt.ptr<i32>
  }
  tt.return
}
}''').read()
        loop=next(op for op in program.operations if op.opcode=='scf.for')
        self.assertEqual(pointer_roots(program,loop.loop_arguments[0]),{'p','q'})
        selected=next(op.results[0] for op in program.operations if op.opcode=='arith.select')
        self.assertEqual(pointer_roots(program,selected),{'p','q'})
        self.assertEqual(written_bases(program),{'p','q'})

    def test_shared_store_is_not_a_global_initializer_write(self):
        program=Reader('''module attributes {"ttg.num-warps" = 1 : i32} {
tt.func public @test(%shared: !tt.ptr<i32, 3>) {
 %zero = arith.constant 0 : i32
 tt.store %shared, %zero : !tt.ptr<i32, 3>
 tt.return
}
}''').read()
        self.assertEqual(written_bases(program),set())

    def test_known_integer_comparison_respects_signedness(self):
        self.assertEqual(comparison_literal('ult',-1,0,32),0)
        self.assertEqual(comparison_literal('slt',0xffffffff,0,32),1)
        self.assertEqual(comparison_literal('eq',-1,0xffffffff,32),1)

    def test_raw_internal_values_cannot_bypass_the_artifact_boundary(self):
        request={'schema':'mix-request.v1','id':'test','instance':{'constant_arguments':{'lengths':fact(7)}},
                 'candidates':[{'id':'a','layout_identity':'a','layers':{}}],'read_contract':{}}
        with self.assertRaises(InputError):validate_request(request)


if __name__=='__main__':
    unittest.main()
