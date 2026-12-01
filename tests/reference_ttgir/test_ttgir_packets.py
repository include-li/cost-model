import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
from cost_model_ttgir.models.ttgir.ttgir_packets import RegisterPacketScheduler
from test_ttgir_hardware import PrimitiveFixture,ir,blocked

class RegisterPacketDependencyTests(unittest.TestCase):
    def example(self,view=False):
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256xbf16, #b>
    %y = arith.extf %x : tensor<256xbf16, #b> -> tensor<256xf32, #b>
    %c = arith.constant dense<2.0> : tensor<256xf32, #b>
    %z = arith.mulf %y, %c : tensor<256xf32, #b>
    hcug.buffer_store %z, %out[%r] : tensor<256xf32, #b>
    tt.return'''
        if view:
            body=body.replace('    %z = arith.mulf %y','    %alias = ttg.convert_layout %y : tensor<256xf32, #b> -> tensor<256xf32, #b>\n    %z = arith.mulf %alias')
        p=Reader(ir(body,blocked(1),args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %out: !tt.ptr<f32> {tt.divisibility = 16 : i32}')).read()
        h=HardwareInference(p,PrimitiveFixture());plans={op.uid:h.plan(op) for op in p.root.operations}
        return h,p,plans
    def test_components_pipeline_without_whole_tensor_barriers(self):
        h,p,plans=self.example();packet=RegisterPacketScheduler(h).build(p.root,plans).run();coarse=IRDependencyScheduler(h,component_scheduling=False).schedule(p.root)
        self.assertLess(packet.critical,coarse.critical)
        self.assertEqual(packet.demand,coarse.demand)
        self.assertGreater(packet.event_count,len(p.root.operations))
    def test_each_component_keeps_real_load_raw_latency(self):
        h,p,plans=self.example();scheduler=RegisterPacketScheduler(h).build(p.root,plans);result=scheduler.run()
        op=next(op for op in p.root.operations if op.opcode=='arith.mulf')
        events=[row for row in result.trace if row['operation']==op.uid]
        self.assertTrue(events)
        self.assertTrue(all(row['finish']>=108 for row in events))
    def test_register_relabeling_does_not_change_cost(self):
        h,p,plans=self.example();baseline=RegisterPacketScheduler(h).build(p.root,plans).run()
        q=Reader(p.text.replace('%y','%renamed').replace('@fixture','@unknown')).read();hq=HardwareInference(q,PrimitiveFixture());pq={op.uid:hq.plan(op) for op in q.root.operations}
        changed=RegisterPacketScheduler(hq).build(q.root,pq).run()
        self.assertEqual(baseline.critical,changed.critical);self.assertEqual(baseline.demand,changed.demand)
    def test_scalar_livein_ready_is_not_lost(self):
        h,p,plans=self.example();load=next(op for op in p.root.operations if op.opcode=='hcug.buffer_load')
        pointer=load.operands[0];a=RegisterPacketScheduler(h).build(p.root,plans).run();b=RegisterPacketScheduler(h).build(p.root,plans,initial={pointer.uid:50.}).run()
        delayed=[row for row in b.trace if row['operation']==load.uid]
        self.assertTrue(delayed);self.assertTrue(all(row['start']>=50. for row in delayed))
        self.assertGreater(b.critical,a.critical)
if __name__=='__main__':unittest.main()

class CompileSelectedComponentDependencyTests(unittest.TestCase):
    def test_static_select_does_not_wait_for_unused_slow_arm(self):
        from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
        text=ir('''    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<64xi32, #b>
    %true = arith.constant dense<true> : tensor<64xi1, #b>
    %one = arith.constant dense<1> : tensor<64xi32, #b>
    %s = arith.select %true, %one, %x : tensor<64xi32, #b>
    hcug.buffer_store %s, %out[%r] : tensor<64xi32, #b>
    tt.return''',blocked(1),args='%p: !tt.ptr<i32>, %out: !tt.ptr<i32>')
        p=Reader(text).read();h=HardwareInference(p,PrimitiveFixture());plans={o.uid:h.plan(o) for o in p.root.operations}
        # Keep an independently live slow arm in the graph to test the select
        # edge, even though normal DCE could remove that unused load entirely.
        load=next(o for o in p.root.operations if o.opcode=='hcug.buffer_load');plans[load.uid].latency=1000.
        result=RegisterPacketScheduler(h).build(p.root,plans).run();selected=next(o for o in p.root.operations if o.opcode=='arith.select')
        times=[row for row in result.trace if row['operation']==selected.uid]
        self.assertTrue(times);self.assertLess(max(row['finish'] for row in times),1000.)

class PacketIssueBoundaryTests(unittest.TestCase):
    def test_packet_region_imports_and_exports_physical_resource_clock(self):
        from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
        from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference,Plan
        from cost_model_ttgir.models.ttgir.ttgir_packets import RegisterPacketScheduler
        from test_ttgir_hardware import ir,blocked,PrimitiveFixture
        p=Reader(ir('''    %x = arith.addf %a, %b0 : f32
    tt.return''',blocked(),args='%a: f32, %b0: f32')).read();h=HardwareInference(p,PrimitiveFixture())
        plans={op.uid:h.plan(op) for op in p.root.operations}
        packets=RegisterPacketScheduler(h).build(p.root,plans,issue_clock={'VALU':100,'VMEM':200}).run()
        self.assertEqual(packets.critical,104);self.assertEqual(packets.issue_clock['VALU'],101)
        self.assertEqual(packets.issue_clock['VMEM'],200)
