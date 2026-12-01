import multiprocessing
from pathlib import Path
import tempfile
import time
import unittest
from cost_model_ttgir.shared_stages import SharedStageStore
from cost_model_ttgir.inputs import read_guard,InputError
from cost_model_ttgir.budget import AnalysisTimeout


def shared_compute(root,counter,queue):
    store=SharedStageStore(root)
    def compute():
        with counter.get_lock():counter.value+=1
        time.sleep(.05)
        return ('scored',{'score':7.})
    queue.put(store.resolve('a'*64,compute)[0])


def independent_stage(root, key, barrier):
    def compute():
        barrier.wait(timeout=3)
        return ('scored', {'score': 7.})
    SharedStageStore(root).resolve(key, compute)


class SharedStageTests(unittest.TestCase):
    def test_process_single_flight_and_private_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx=multiprocessing.get_context('fork');counter=ctx.Value('i',0);queue=ctx.Queue()
            processes=[ctx.Process(target=shared_compute,args=(tmp,counter,queue)) for _ in range(4)]
            for p in processes:p.start()
            for p in processes:p.join(10);self.assertEqual(p.exitcode,0)
            self.assertEqual(counter.value,1)
            for _ in processes:self.assertEqual(queue.get(timeout=1),('scored',{'score':7.}))
            queue.close()
    def test_same_prefix_does_not_serialize_different_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = multiprocessing.get_context('fork')
            barrier = ctx.Barrier(2)
            tasks = [ctx.Process(target=independent_stage, args=(tmp, 'ab' + c * 62, barrier)) for c in ('1', '2')]
            for task in tasks:
                task.start()
            for task in tasks:
                task.join(10)
            self.assertEqual([task.exitcode for task in tasks], [0, 0])

    def test_compute_is_still_under_input_firewall(self):
        with tempfile.TemporaryDirectory() as tmp:
            secret=Path(tmp)/'secret';secret.write_text('forbidden')
            store=SharedStageStore(Path(tmp)/'cache')
            with read_guard([]):
                with self.assertRaises(InputError):store.resolve('b'*64,lambda:secret.read_text())
                value=store.resolve('c'*64,lambda:('scored',{'score':3.}))[0]
            self.assertEqual(value[1]['score'],3.)
    def test_errors_never_poison_store_and_payload_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=SharedStageStore(tmp)
            for error in (AnalysisTimeout('cancelled'),RuntimeError('failed')):
                with self.assertRaises(type(error)):store.resolve('d'*64,lambda:(_ for _ in ()).throw(error))
            store.resolve('d'*64,lambda:('scored',{'score':2.}))
            path=Path(tmp)/('d'*64+'.stage');path.write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError,'integrity'):store.resolve('d'*64,lambda:None)
    def test_budget_does_not_change_returned_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=SharedStageStore(tmp,max_bytes=0)
            self.assertEqual(store.resolve('e'*64,lambda:('scored',{'score':1.}))[0][1]['score'],1.)
            self.assertFalse(list(Path(tmp).glob('*.stage')))


    def test_incompressible_entry_cannot_exceed_reader_wire_limit(self):
        import pickle
        from unittest.mock import patch
        entry=('scored',{'score':1.})
        with tempfile.TemporaryDirectory() as tmp:
            store=SharedStageStore(tmp,max_entry_bytes=100)
            with patch('cost_model_ttgir.shared_stages.zlib.compress',return_value=b'x'*101):
                actual,payload,hit=store.resolve('f'*64,lambda:entry)
            self.assertEqual(actual,entry);self.assertFalse(hit)
            self.assertEqual(pickle.loads(payload),entry)
            self.assertFalse(list(Path(tmp).glob('*.stage')))
