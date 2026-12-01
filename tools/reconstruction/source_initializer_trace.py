"""Trace source integer initializers on meta tensors, without device data.

This is input preparation, not a predictor or an operator timing model. Any
unavailable value stays unknown. Mutable operations invalidate previous facts.
"""
import copy
import hashlib
import inspect
import math
import operator
from pathlib import Path
from types import SimpleNamespace

import torch
from torch.utils._python_dispatch import TorchDispatchMode


def tensors(value):
    if isinstance(value,torch.Tensor):yield value
    elif isinstance(value,(tuple,list)):
        for item in value:yield from tensors(item)
    elif isinstance(value,dict):
        for item in value.values():yield from tensors(item)


class InitializerTrace(TorchDispatchMode):
    def __init__(self,source_roots):
        super().__init__();self.source_roots=tuple(Path(p).resolve() for p in source_roots)
        self.records={};self.keep=[];self.sources={}

    def proof(self):
        frame=inspect.currentframe().f_back
        while frame:
            path=Path(frame.f_code.co_filename)
            if path.is_file() and any(path.resolve().is_relative_to(root) for root in self.source_roots):
                path=path.resolve()
                if str(path) not in self.sources:self.sources[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
                digest=self.sources[str(path)]
                return {'kind':'source_initializer.v1','source_sha256':digest,
                        'source_node':str(path)+':'+str(frame.f_lineno),'tensor_payload_read':False}
            frame=frame.f_back
        raise ValueError('Initializer has no source-construction provenance')

    def put(self,tensor,initializer,proof=None):
        if tensor.device.type!='meta':raise ValueError('Only metadata tensors may be traced')
        if tensor.dtype not in (torch.int32,torch.int64) or not tensor.is_contiguous():return
        from cost_model_ttgir.models.static_memory import Initializer
        record={'shape':list(tensor.shape),'strides':list(tensor.stride()),'offset':tensor.storage_offset(),
                'dtype':str(tensor.dtype),'initializer':copy.deepcopy(initializer),'source_proof':proof or self.proof()}
        Initializer.parse(record)
        self.records[tensor.untyped_storage()._cdata]=(tensor.storage_offset(),tensor.numel(),record)
        self.keep.append(tensor)

    def get(self,tensor):
        if not isinstance(tensor,torch.Tensor) or tensor.device.type!='meta' or not tensor.is_contiguous():return None
        entry=self.records.get(tensor.untyped_storage()._cdata)
        if entry is None:return None
        start,count,old=entry
        if str(tensor.dtype)!=old['dtype']:return None
        offset=tensor.storage_offset()-start;size=tensor.numel()
        if offset<0 or offset+size>count:return None
        record=copy.deepcopy(old)
        record.update(shape=list(tensor.shape),strides=list(tensor.stride()),offset=tensor.storage_offset())
        init=record['initializer']
        if init['kind']=='affine':init['start']+=offset*init['step']
        elif init['kind']=='literal':init['values']=init['values'][offset:offset+size]
        return record

    @staticmethod
    def values(record):
        if record is None:return None
        size=math.prod(record['shape'])
        if size>4096:return None
        init=record['initializer']
        if init['kind']=='fill':return [init['value']]*size
        if init['kind']=='affine':return [init['start']+index*init['step'] for index in range(size)]
        return list(init['values'])

    def transformed(self,proof,operation):
        result=copy.deepcopy(proof)
        result.setdefault('source_transforms',[]).append({'operation':operation,'source':self.proof()})
        return result

    def __torch_dispatch__(self,func,types,args=(),kwargs=None):
        kwargs=dict(kwargs or {});name=func._schema.name
        if any(value.device.type!='meta' for value in tensors((args,kwargs))):
            raise ValueError('Source metadata trace cannot inspect a real tensor')
        if 'device' in kwargs:kwargs['device']=torch.device('meta')
        source=self.get(args[0]) if args and isinstance(args[0],torch.Tensor) else None
        if name=='aten::_local_scalar_dense':
            values=self.values(source)
            if values is None or len(values)!=1:raise ValueError('Host control needs unavailable tensor contents')
            return values[0]
        copied=self.get(args[1]) if name=='aten::copy_' and len(args)>1 else None
        for index,argument in enumerate(func._schema.arguments):
            if argument.alias_info is not None and argument.alias_info.is_write:
                target=args[index] if index<len(args) else kwargs.get(argument.name)
                for tensor in tensors(target):self.records.pop(tensor.untyped_storage()._cdata,None)
        result=func(*args,**kwargs)
        if any(value.device.type!='meta' for value in tensors(result)):
            raise ValueError('Metadata trace attempted a non-meta result')
        if isinstance(result,torch.Tensor):
            if name=='aten::zero_':self.put(result,{'kind':'fill','value':0})
            elif name=='aten::fill_' and len(args)>1 and type(args[1]) in (int,bool):
                self.put(result,{'kind':'fill','value':int(args[1])})
            elif name=='aten::copy_' and copied and (copied['initializer']['kind']=='fill' or copied['shape']==list(result.shape)):
                self.put(result,copied['initializer'],self.transformed(copied['source_proof'],name))
            elif name in ('aten::clone','aten::_to_copy') and source and source['shape']==list(result.shape):
                try:self.put(result,source['initializer'],self.transformed(source['source_proof'],name))
                except ValueError:pass  # Unsupported integer conversion is not a constant fact.
            elif name in ('aten::add', 'aten::sub', 'aten::rsub', 'aten::mul', 'aten::remainder', 'aten::maximum') and len(args)==2:
                # Replay only exact, size-bounded integer constructors on source facts.
                # Real payloads, broadcasting, and integer overflow do not produce proofs.
                if result.dtype in (torch.int32, torch.int64) and result.numel() <= 4096 and kwargs.get('alpha',1) == 1:
                    rows=[]; proofs=[]
                    for arg in args:
                        if type(arg) is int:
                            rows.append([arg] * result.numel())
                        elif isinstance(arg,torch.Tensor) and arg.shape==result.shape:
                            record=self.get(arg); values=self.values(record)
                            if values is None:break
                            rows.append(values);proofs.append(record['source_proof'])
                        else:break
                    if len(rows)==2 and proofs:
                        combine={'aten::add':operator.add, 'aten::sub':operator.sub, 'aten::rsub':lambda a,b:b-a, 'aten::mul':operator.mul,
                                 'aten::remainder':operator.mod, 'aten::maximum':max}[name]
                        try:
                            proof=self.transformed(proofs[0],name)
                            if len(proofs)==2:proof['second_source']=proofs[1]
                            self.put(result,{'kind':'literal','values':[combine(a,b) for a,b in zip(*rows)]},proof)
                        except (ValueError,ZeroDivisionError):pass
            elif name=='aten::cumsum' and source and len(source['shape'])==1:
                values=self.values(source)
                if values is not None:
                    from itertools import accumulate
                    self.put(result,{'kind':'literal','values':list(accumulate(values))},self.transformed(source['source_proof'],name))
            elif name=='aten::cat' and args and isinstance(args[0],(tuple,list)) and all(t.ndim==1 for t in args[0]):
                records=[self.get(t) for t in args[0]];values=[self.values(record) for record in records]
                if values and all(row is not None for row in values) and sum(map(len,values))<=4096:
                    self.put(result,{'kind':'literal','values':[value for row in values for value in row]})
        return result


class MetaTorch:
    constructors={'empty','zeros','ones','full','tensor','arange','rand','randn','randint','randperm','empty_strided',
                  'empty_like','zeros_like','ones_like','full_like','randn_like','rand_like','as_tensor'}
    def __init__(self,trace):self.trace=trace
    def __getattr__(self,name):
        if name=='Tensor':return torch.Tensor
        if name=='manual_seed':return lambda *a,**kw:None
        if name=='Generator':return lambda **kw:SimpleNamespace(manual_seed=lambda *a:None)
        if name=='cuda':raise ValueError('CUDA execution is outside source metadata construction')
        value=getattr(torch,name)
        if name not in self.constructors:return value
        def construct(*args,**kwargs):
            kwargs=dict(kwargs);kwargs.pop('generator',None);kwargs['device']='meta';initializer=None
            if name in ('tensor','as_tensor'):
                def flatten(item):
                    if type(item) in (int,bool,float):return (),[int(item) if type(item) is bool else item]
                    if isinstance(item,(tuple,list)):
                        parts=[flatten(child) for child in item]
                        if parts and any(shape!=parts[0][0] for shape,_ in parts):raise ValueError('Ragged source literal')
                        return (len(parts),)+(parts[0][0] if parts else ()),[v for _,row in parts for v in row]
                    raise ValueError('Only source integer literals may form a tensor fact')
                if isinstance(args[0],torch.Tensor):
                    result=torch.empty_like(args[0],**kwargs);source=self.trace.get(args[0])
                    if source:self.trace.put(result,source['initializer'],source['source_proof'])
                    return result
                shape,values=flatten(args[0]);integers=all(type(value) is int for value in values)
                kwargs.setdefault('dtype',torch.int64 if integers and values else torch.float32)
                result=torch.empty(shape,**kwargs)
                if integers and len(values)<=4096:initializer={'kind':'literal','values':values}
            else:
                result=value(*args,**kwargs)
                if name.startswith('zeros'):initializer={'kind':'fill','value':0}
                elif name.startswith('ones'):initializer={'kind':'fill','value':1}
                elif name.startswith('full') and len(args)>1 and type(args[1]) in (int,bool):initializer={'kind':'fill','value':int(args[1])}
                elif name=='arange' and all(type(v) is int for v in args):
                    start=0 if len(args)==1 else args[0];step=args[2] if len(args)>2 else 1
                    initializer={'kind':'affine','start':start,'step':step}
            if initializer is not None:self.trace.put(result,initializer)
            return result
        return construct
