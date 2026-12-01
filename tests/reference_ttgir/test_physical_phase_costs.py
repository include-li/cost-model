import unittest
from types import SimpleNamespace

from cost_model_ttgir.models.resource_scopes import service_capacity
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_lds_requests import independent_phase, issuing_waves
from cost_model_ttgir.models.ttgir.ttgir_lowering import bf16_narrow
from cost_model_ttgir.models.ttgir.model import Context, Region
from cost_model_ttgir.scoring import region_cost
from test_ttgir_hardware import PrimitiveFixture, blocked, ir


class PhysicalPhaseCostTests(unittest.TestCase):
    def hardware(self, body='    tt.return', waves=4):
        return HardwareInference(Reader(ir(body, blocked(w=waves), waves)).read(), PrimitiveFixture())

    def request(self, hw, owners, kind='lds_load'):
        plan=hw.primitive('ds_read_b32' if kind=='lds_load' else 'ds_write_b32', kind, 1, 4, waves=len(owners))
        plan.geometry=[{'width':4, 'bank_conflict':{'factor':1},
                        'waves':[{'active_lanes':64 if i in owners else 0} for i in range(hw.p.warps)]}]
        return plan

    def test_independent_reads_share_one_completion_tail(self):
        hw=self.hardware()
        requests=[self.request(hw,(0,1)) for _ in range(8)]
        burst=independent_phase(hw,requests)
        self.assertEqual(burst.latency,27)
        self.assertEqual(burst.demand['LGKM'],16)
        self.assertEqual(set(burst.wave_demand),{('LGKM',0),('LGKM',1)})
        self.assertEqual(len(burst.geometry),9)

    def test_disjoint_owners_do_not_share_an_issue_fifo(self):
        hw=self.hardware()
        plan=independent_phase(hw,[self.request(hw,(0,)),self.request(hw,(1,))])
        self.assertEqual(plan.latency,20)
        self.assertEqual(plan.wave_demand,{('LGKM',0):1.,('LGKM',1):1.})

    def test_overlapping_owners_retain_issue_order(self):
        hw=self.hardware()
        plan=independent_phase(hw,[self.request(hw,(0,1)),self.request(hw,(1,2))])
        self.assertEqual(plan.latency,21)

    def test_owner_activity_from_shared_exchange_offsets(self):
        rows=[{'active':i>=128} for i in range(256)]
        self.assertEqual(issuing_waves({'lds_lane_offsets':rows},4),(2,3))

    def test_sfu_wave_interval_and_shared_atomic_have_distinct_scope(self):
        self.assertEqual(service_capacity('SFU',8),4)
        self.assertEqual(service_capacity('SFU',1),1)
        self.assertEqual(service_capacity('LDS_ATOMIC_SHARED',8),1)
        self.assertEqual(service_capacity('SYNC',8),1)

    def test_bf16_circuit_keeps_scalar_work_and_dependency_graph(self):
        hw=self.hardware()
        plan=bf16_narrow(hw,8,4)
        self.assertEqual(plan.demand['VALU'],160)
        circuit=plan.geometry[0]['circuit']
        self.assertEqual(circuit[0]['depends_on'],[])
        self.assertEqual(circuit[1]['depends_on'],[])
        self.assertEqual(circuit[3]['depends_on'],[0,2])
        self.assertIsNotNone(plan.component_latency)

    def test_constant_power_of_two_division_avoids_reciprocal(self):
        for divisor,expected in [('4.0','v_mul_f32'),('3.0','v_div_scale_f32')]:
            hw=self.hardware('''    %x = tt.load %p : !tt.ptr<bf16>
    %f = arith.extf %x : bf16 to f32
    %d = arith.constant '''+divisor+''' : f32
    %y = arith.divf %f, %d : f32
    tt.return''')
            plan=hw.plan(next(op for op in hw.p.operations if op.opcode=='arith.divf'))
            self.assertEqual(plan.lookups[0]['primitive'],expected)

    def test_stream_service_cannot_exceed_resident_cta_lifetime(self):
        region=Region('fixture',{}, {'VALU':4},100,0,{},[],[],[])
        context=Context(4,2,16,8,1280,[])
        model=SimpleNamespace(_service_capacity=lambda *args:4)
        cost,details=region_cost(model,region,context)
        self.assertEqual(details['service'],50)
        self.assertEqual(cost,100+15*50)


if __name__=='__main__':
    unittest.main()
