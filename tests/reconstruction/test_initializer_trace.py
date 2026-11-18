"""Metadata-only constructor tracing must never observe unknown payloads."""
from pathlib import Path
import sys
import unittest

import torch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools/reconstruction'))
from source_initializer_trace import InitializerTrace,MetaTorch


class InitializerTracing(unittest.TestCase):
    def tracing(self):
        trace=InitializerTrace((Path(__file__).parent,))
        return trace,MetaTorch(trace)

    def test_fill_view_and_partial_mutation_do_not_claim_unwritten_storage(self):
        trace,meta=self.tracing()
        with trace:
            tensor=meta.full((8,),7,dtype=torch.int32)
            view=tensor[2:6]
            self.assertEqual(trace.get(view)['initializer'],{'kind':'fill','value':7})
            view.fill_(9)
            self.assertIsNone(trace.get(tensor))
            self.assertEqual(trace.get(view)['initializer'],{'kind':'fill','value':9})
            self.assertEqual(view.device.type,'meta')

    def test_unknown_writes_and_random_constructors_have_no_constant_fact(self):
        trace,meta=self.tracing()
        with trace:
            tensor=meta.zeros((8,),dtype=torch.int32)
            tensor.add_(meta.empty_like(tensor))
            self.assertIsNone(trace.get(tensor))
            self.assertIsNone(trace.get(meta.randint(0,8,(8,),dtype=torch.int32)))
            self.assertIsNone(trace.get(meta.randperm(8)))

    def test_literal_cast_and_prefix_are_source_computations(self):
        trace,meta=self.tracing()
        with trace:
            tensor=meta.tensor([0,4,8],dtype=torch.int32)
            self.assertEqual(int(tensor[1]),4)
            converted=tensor.to(torch.int64)
            self.assertEqual(trace.values(trace.get(converted)),[0,4,8])
            self.assertEqual(trace.values(trace.get(converted.cumsum(0))),[0,4,12])

    def test_unknown_scalar_and_real_tensor_are_rejected(self):
        trace,meta=self.tracing()
        real=torch.tensor([1],device='cpu')
        with trace:
            with self.assertRaises(ValueError):int(meta.randint(0,8,(),dtype=torch.int32))
            with self.assertRaises(ValueError):real.add(1)

    def test_float_constructor_is_metadata_not_an_integer_fact(self):
        trace,meta=self.tracing()
        with trace:
            tensor=meta.tensor(0.1,dtype=torch.float32)
            self.assertEqual(tensor.device.type,'meta')
            self.assertIsNone(trace.get(tensor))


if __name__=='__main__':unittest.main()
