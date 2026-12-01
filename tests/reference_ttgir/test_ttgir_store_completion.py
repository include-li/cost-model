import unittest
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.ttgir_memory_contracts import store_completion_price
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import PrimitiveFixture,ir,blocked

class DrainFixture(PrimitiveFixture):
    def rows(self,table,**conditions):
        if table=='buffer_global/issue_batches.csv' and conditions=={'path':'buffer','op':'store','width_bytes':4,'n':1}:
            return [{'path':'buffer','op':'store','instruction':'buffer_store_dword','width_bytes':'4','n':'1','drain_median':'300','issue_batch_median':'16','total_batch_median':'316'}]
        return []

class StoreCompletionContractTests(unittest.TestCase):
    def test_amortized_batch_throughput_is_not_drain_latency(self):
        old=Price(18,4,'VMEM','N32 total/N');new,proof=store_completion_price(DrainFixture(),old,'buffer_store_dword',4)
        self.assertEqual(new.latency,300);self.assertEqual(new.interval,4);self.assertEqual(proof['batch_requests'],1)
    def test_does_not_pool_global_and_buffer_or_widths(self):
        old=Price(18,4,'VMEM','N32 total/N')
        for opcode,width in (('global_store_dword',4),('buffer_store_dwordx2',8)):
            new,proof=store_completion_price(DrainFixture(),old,opcode,width)
            self.assertIs(new,old);self.assertIsNone(proof)
    def test_multiple_independent_stores_share_one_tail(self):
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = arith.constant dense<1> : tensor<256xi32, #b>
    hcug.buffer_store %x, %out[%r] : tensor<256xi32, #b>
    tt.return'''
        h=HardwareInference(Reader(ir(body,blocked(),args='%out: !tt.ptr<i32> {tt.divisibility = 16 : i32}')).read(),DrainFixture())
        p=h.plan(next(op for op in h.p.operations if op.opcode=='hcug.buffer_store'))
        self.assertEqual(len(p.lookups),4);self.assertEqual(p.latency,303)
        self.assertLess(p.latency,4*300)
    def test_independent_issue_work_is_unchanged(self):
        old=Price(18,4,'VMEM','N32 total/N');new,_=store_completion_price(DrainFixture(),old,'buffer_store_dword',4)
        self.assertEqual(old.interval*8,new.interval*8)
