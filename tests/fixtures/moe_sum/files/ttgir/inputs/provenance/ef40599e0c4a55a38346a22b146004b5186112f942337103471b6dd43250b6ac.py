"""Compile a reviewed Python operator caller using shape-only tensor proxies.

The actual host control/launch code is executed over symbolic inputs; GPU bodies
are never executed. No capture, hand callgraph or tensor operand values are used.
Input strides remain symbolic. New allocations have API-guaranteed contiguity.
Only safe, non-I/O operator host functions are admitted by an AST allowlist.
"""
import ast,hashlib,json,types,contextlib,__future__,math,functools,enum
from pathlib import Path
class Scalar:
    def __init__(self,reference):self.reference=reference
    def __repr__(self):return self.reference
    def __int__(self):raise TypeError('Runtime scalar value unavailable to compiler')
    def __bool__(self):raise TypeError('Data-dependent branch cannot be compiled as a constant')
class DerivedStride(int):
    """Runtime-free stride derived by the actual source allocator/view contract."""
    def __new__(cls,value,origin):
        obj=int.__new__(cls,value);obj.origin=origin;return obj
class TraceTensor:
    def __init__(self,trace,shape,dtype,name,allocation=False,strides=None,contiguous_contract=False):
        self.trace=trace;self.shape=tuple(shape);self.dtype=dtype;self.name=name;self.ndim=len(shape);self.device=types.SimpleNamespace(type='symbolic');self.is_cuda=True;self.allocation=allocation
        self.known_contiguous=allocation or contiguous_contract;self.strides=tuple(strides) if strides is not None else None
        self.stride_origin='source allocator' if allocation else 'source entry assert contiguity contract' if contiguous_contract else 'source view/slice propagation' if strides is not None else 'unavailable runtime input strides'
        if self.strides is not None and all(isinstance(v,int) for v in self.strides):
            expected=1;packed=[]
            for n in reversed(self.shape):packed.insert(0,expected);expected*=n
            self.known_contiguous=tuple(packed)==self.strides
    def stride(self,axis=None):
        if axis is None:return tuple(self.stride(i) for i in range(self.ndim))
        axis=axis%self.ndim
        if self.strides is not None:
            v=self.strides[axis]
            return DerivedStride(v,{'tensor':self.name,'axis':axis,'derivation':self.stride_origin}) if isinstance(v,int) else v
        if self.known_contiguous:
            result=math.prod(self.shape[axis+1:]);return DerivedStride(result,{'tensor':self.name,'axis':axis,'derivation':self.stride_origin})
        return Scalar('stride('+self.name+','+str(axis)+')')
    def numel(self):return math.prod(self.shape)
    def is_contiguous(self):return True if self.known_contiguous else Scalar('is_contiguous('+self.name+')')
    def size(self,axis=None):return self.shape if axis is None else self.shape[axis]
    def dim(self):return self.ndim
    def reshape(self,*shape):
        if len(shape)==1 and isinstance(shape[0],(tuple,list)):shape=tuple(shape[0])
        shape=list(shape)
        if shape.count(-1)>1:raise ValueError('Multiple inferred dimensions')
        if -1 in shape:
            known=math.prod(x for x in shape if x!=-1)
            if known<=0 or self.numel()%known:raise ValueError('Invalid inferred view dimension')
            shape[shape.index(-1)]=self.numel()//known
        if math.prod(shape)!=self.numel():raise ValueError('View element count mismatch')
        same=tuple(shape)==self.shape
        strides=self.stride() if same else None
        kind='buffer.view' if self.known_contiguous or same else 'buffer.reshape'
        return self.trace.alias(self,shape,kind,strides=strides,contiguous=self.known_contiguous)
    view=reshape
    def __getitem__(self,index):
        indices=index if isinstance(index,tuple) else (index,);shape=[];strides=[]
        for i,n in enumerate(self.shape):
            x=indices[i] if i<len(indices) else slice(None)
            if isinstance(x,slice):
                first,last,step=x.indices(n);shape.append(len(range(first,last,step)));stride=self.stride(i)
                strides.append(stride if step==1 else stride*step if isinstance(stride,int) else Scalar('('+stride.reference+'*'+str(step)+')'))
            elif isinstance(x,int):
                if not -n<=x<n:raise IndexError('Tensor index outside shape')
            else:raise TypeError('Data-dependent indexing is unavailable to caller compiler')
        return self.trace.alias(self,shape,'buffer.slice',repr(index),strides=strides)
class TorchProxy:
    Tensor=TraceTensor
    def __init__(self,trace):
        self.trace=trace
        for name in ('float16','bfloat16','float32','float64','uint8','int32','int64','float8_e4m3fn','float8_e5m2','int8','bool','float'):setattr(self,name,name)
    def empty(self,shape,device=None,dtype=None):return self.trace.allocate([shape] if isinstance(shape,int) else shape,dtype or 'float32','empty')
    def zeros(self,shape,device=None,dtype=None):return self.trace.allocate([shape] if isinstance(shape,int) else shape,dtype or 'float32','zeros')
    def empty_like(self,value):
        tensor=self.trace.allocate(value.shape,value.dtype,'empty_like')
        # PyTorch's default is preserve_format, not unconditional packed
        # contiguity. Without the source input's layout contract, retain that
        # dependence rather than fabricating concrete output strides.
        if not value.known_contiguous:
            tensor.known_contiguous=False;tensor.stride_origin='unresolved preserve_format layout'
            self.trace.operations[-1]['layout_dependency']=value.name
            self.trace.operations[-1]['contiguity']='not guaranteed: preserve_format or packed for non-dense input'
        return tensor
class KernelProxy:
    def __init__(self,trace,name):self.trace=trace;self.name=name
    def __call__(self,*args,**kwargs):
        origin=self.trace.function_sources.get(self.name,{})
        if not origin.get('pointwise_dynamic') or 'out0' not in kwargs:raise TypeError('Direct GPU call needs actual pointwise compiler lowering and explicit output shape')
        self.trace.operations.append({'op':'host.opaque_gpu_effect','callee':self.name,**origin,'arguments':[self.trace.serialize(x) for x in args],'keywords':{k:self.trace.serialize(v) for k,v in kwargs.items()},'reason':'Actual source pointwise_dynamic call; machine lowering absent. Only cancellable against an identical source/physical argument projection.'})
        return kwargs['out0']
    def __getitem__(self,grid):
        def launch(*args,**kwargs):
            resolved=grid(dict(self.trace.kernel_metadata.get(self.name,{}),**kwargs)) if callable(grid) else grid
            self.trace.operations.append({'op':'gpu.launch','kernel_symbol':self.name,'grid':list(resolved) if isinstance(resolved,(list,tuple)) else [resolved],'arguments':[self.trace.serialize(x) for x in args],'keywords':{k:self.trace.serialize(v) for k,v in kwargs.items()},'argument_derivations':{str(i):v.origin for i,v in enumerate(args) if isinstance(v,DerivedStride)},'ordinal':len(self.trace.launches)})
            self.trace.launches.append(len(self.trace.operations)-1)
        return launch
class CallerCompiler:
    FORBIDDEN={'open','eval','exec','compile','__import__','getattr','setattr','delattr','globals','locals'}
    BAD_ATTRIBUTES={'write_text','write_bytes','unlink','rmdir','mkdir','system','popen','run','check_output','read_text','read_bytes'}
    def __init__(self,source):self.source=Path(source).resolve();self.text=self.source.read_text();self.operations=[];self.launches=[];self.counter=0;self.kernel_metadata={};self.loader_bindings=[]
    def serialize(self,v):
        if isinstance(v,TraceTensor):return {'value':v.name,'shape':list(v.shape),'dtype':v.dtype}
        if isinstance(v,Scalar):return {'symbolic':v.reference}
        if isinstance(v,(list,tuple)):return [self.serialize(x) for x in v]
        if isinstance(v,(str,int,float,bool)) or v is None:return v
        raise TypeError('Unsupported host value '+type(v).__name__)
    def allocate(self,shape,dtype,kind):
        self.counter+=1;name='%allocation'+str(self.counter);t=TraceTensor(self,shape,dtype,name,True);self.operations.append({'op':'buffer.allocate','result':name,'shape':list(shape),'dtype':dtype,'allocator':kind});return t
    def alias(self,source,shape,kind,index=None,strides=None,contiguous=False):
        self.counter+=1;name='%view'+str(self.counter)
        self.operations.append({'op':kind,'source':source.name,'result':name,'shape':list(shape),'index':index})
        tensor=TraceTensor(self,shape,source.dtype,name,False,strides=strides,contiguous_contract=contiguous);tensor.stride_origin='source view/slice propagation';return tensor
    def module_loader(self,node):
        # Recognize only the actual archived importlib GPU-module loader idiom.
        # Resolve its PATH expression automatically, never a hand symbol table.
        rets=[x for x in ast.walk(node) if isinstance(x,ast.Return)]
        paths=[x for x in node.body if isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='path' for t in x.targets)]
        if len(paths)!=1 or len(rets)!=1 or not isinstance(rets[0].value,ast.Attribute) or rets[0].value.attr!='KERNEL':return None
        if 'spec_from_file_location' not in ast.unparse(node) or not node.args.args:return None
        expr=paths[0].value;allowed=(ast.Expression,ast.BinOp,ast.Div,ast.Name,ast.Load,ast.JoinedStr,ast.FormattedValue,ast.Constant)
        if any(not isinstance(x,allowed) for x in ast.walk(expr)):return None
        if any(isinstance(x,ast.Name) and x.id not in {'_ROOT',node.args.args[0].arg} for x in ast.walk(expr)):return None
        def resolve(value):
            path=eval(compile(ast.Expression(expr),str(self.source),'eval'),{'__builtins__':{},'_ROOT':self.source.parent,node.args.args[0].arg:value}).resolve()
            if path.parent!=self.source.parent:raise ValueError('Module loader escaped source directory')
            tree=ast.parse(path.read_text());symbols={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)};aliases=[]
            for n in tree.body:
                if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='KERNEL' for t in n.targets) and isinstance(n.value,ast.Name):aliases.append(n.value.id)
            if len(aliases)!=1 or aliases[0] not in symbols:raise ValueError('No exact static KERNEL alias')
            if not any('jit' in ast.unparse(d) for d in symbols[aliases[0]].decorator_list):raise ValueError('Loaded KERNEL is not a GPU JIT function')
            self.loader_bindings.append({'loader':node.name,'source':str(path),'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'kernel_symbol':aliases[0]})
            return KernelProxy(self,aliases[0])
        return resolve
    def compile(self,entry,arguments,compiler_constants=None,kernel_metadata=None,dependency_sources=None,intrinsics=None):
        self.kernel_metadata=kernel_metadata or {};self.dependency_sources=[];self.last_result=None;self.function_sources={}
        tree=ast.parse(self.text)
        for node in tree.body:
            if isinstance(node,(ast.FunctionDef,ast.ClassDef)):node._caller_source=str(self.source)
        defs=[];gpu=[];constants=compiler_constants or {};intrinsics=intrinsics or {}
        extra=[]
        for filename in dependency_sources or []:
            path=Path(filename).resolve();text=path.read_text();nodes=ast.parse(text).body
            for node in nodes:
                if isinstance(node,(ast.FunctionDef,ast.ClassDef)):node._caller_source=str(path)
            extra.extend(nodes)
            self.dependency_sources.append({'source':str(path),'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
        tree.body=extra+tree.body
        def static_bool(n):
            if isinstance(n,ast.Name) and n.id in constants:return constants[n.id] if isinstance(constants[n.id],bool) else None
            if isinstance(n,ast.Constant) and isinstance(n.value,bool):return n.value
            if isinstance(n,ast.BoolOp):
                vals=[static_bool(x) for x in n.values]
                if isinstance(n.op,ast.And):return False if False in vals else True if all(x is True for x in vals) else None
                return True if True in vals else False if all(x is False for x in vals) else None
            if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.Not):
                v=static_bool(n.operand);return not v if v is not None else None
            return None
        class Partial(ast.NodeTransformer):
            def visit_If(self,node):
                v=static_bool(node.test)
                if v is not None:
                    return [self.visit(x) for x in (node.body if v else node.orelse)]
                return self.generic_visit(node)
        tree=Partial().visit(tree);ast.fix_missing_locations(tree)
        functions={x.name:x for x in tree.body if isinstance(x,ast.FunctionDef)}
        for name,node in functions.items():
            source=Path(getattr(node,'_caller_source',str(self.source)))
            self.function_sources[name]={'source':str(source),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'function_ast_sha256':hashlib.sha256(ast.dump(node).encode()).hexdigest(),'pointwise_dynamic':any('pointwise_dynamic' in ast.unparse(d) for d in node.decorator_list)}
        loaders={name:self.module_loader(node) for name,node in functions.items()};loaders={n:f for n,f in loaders.items() if f is not None}
        reachable={entry};todo=[entry]
        while todo:
            name=todo.pop();node=functions.get(name)
            if node is None or name in loaders or name in intrinsics:continue
            for call in (x for x in ast.walk(node) if isinstance(x,ast.Call) and isinstance(x.func,ast.Name)):
                child=call.func.id
                if child in functions and child not in reachable:
                    reachable.add(child)
                    if not any('jit' in ast.unparse(d) for d in functions[child].decorator_list):todo.append(child)
        for node in tree.body:
            if not isinstance(node,ast.FunctionDef):continue
            jit=any('jit' in ast.unparse(x) for x in node.decorator_list)
            if jit:gpu.append(node.name);continue
            if node.name not in reachable or node.name in loaders or node.name in intrinsics:continue
            # Admit host functions with no file/process access or hidden dynamic
            # evaluation; preserve the original function body and conditions.
            for call in (x for x in ast.walk(node) if isinstance(x,ast.Call)):
                if isinstance(call.func,ast.Name) and call.func.id in self.FORBIDDEN:raise ValueError('Unsafe host intrinsic: '+call.func.id)
                if isinstance(call.func,ast.Attribute) and call.func.attr in self.BAD_ATTRIBUTES:raise ValueError('Host I/O/process operation not admitted: '+call.func.attr)
            node.decorator_list=[];defs.append(node)
        torch=TorchProxy(self)
        namespace={'torch':torch,'triton':types.SimpleNamespace(cdiv=lambda x,y:(x+y-1)//y,next_power_of_2=lambda x:1<<(x-1).bit_length()),'torch_device_fn':types.SimpleNamespace(device=lambda device:contextlib.nullcontext()),'__builtins__':{'ValueError':ValueError,'TypeError':TypeError,'RuntimeError':RuntimeError,'float':float,'int':int,'bool':bool,'min':min,'max':max,'range':range,'len':len,'tuple':tuple,'list':list},'math':types.SimpleNamespace(prod=math.prod),'functools':types.SimpleNamespace(partial=functools.partial),'tl':types.SimpleNamespace(float32='float32',float16='float16',bfloat16='bfloat16')}
        namespace['logger']=types.SimpleNamespace(debug=lambda *a,**k:None)
        namespace.update(compiler_constants or {})
        namespace.update(loaders);namespace.update(intrinsics)
        # Pure declarative dict/list constants are part of the actual source.
        # Do not execute module initializers, imports or arbitrary calls.
        pure=(ast.Dict,ast.Tuple,ast.List,ast.Constant,ast.Name,ast.Load,ast.Attribute,ast.UnaryOp,ast.USub)
        for node in tree.body:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and isinstance(node.value,(ast.Dict,ast.Tuple,ast.List)) and all(isinstance(x,pure) for x in ast.walk(node.value)):
                try:namespace[node.targets[0].id]=eval(compile(ast.Expression(node.value),str(self.source),'eval'),namespace)
                except NameError:pass

        for name in gpu:namespace[name]=KernelProxy(self,name)
        # Source assertions are retained as explicit compile contracts. Do not
        # turn unavailable runtime contiguity/stride values into fake booleans.
        compiler=self
        entry_contracts=[node.test for node in functions[entry].body if isinstance(node,ast.Assert)]
        class Contracts(ast.NodeTransformer):
            def visit_Assert(self,node):
                compiler.operations.append({'op':'host.contract','source_expression':ast.unparse(node.test),'line':node.lineno})
                return ast.copy_location(ast.Pass(),node)
        defs=[Contracts().visit(node) for node in defs]
        # Enum classes contain pure declarations and are evaluated from the
        # actual dependency source (e.g. activation shape contracts).
        classes=[node for node in tree.body if isinstance(node,ast.ClassDef) and any(isinstance(base,ast.Name) and base.id=='Enum' for base in node.bases)]
        if classes:
            namespace['Enum']=enum.Enum;namespace['__name__']='symbolic_caller_module'
            namespace['__builtins__'].update(__build_class__=__build_class__,property=property,classmethod=classmethod,staticmethod=staticmethod,str=str)
        module=ast.Module(body=classes+defs,type_ignores=[]);ast.fix_missing_locations(module)
        exec(compile(module,str(self.source),'exec',flags=__future__.annotations.compiler_flag),namespace)
        params={}
        def mandatory_contiguity(node):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='is_contiguous' and isinstance(node.func.value,ast.Name):return {node.func.value.id}
            if isinstance(node,ast.BoolOp) and isinstance(node.op,ast.And):return set().union(*(mandatory_contiguity(x) for x in node.values))
            return set()
        # Only unconditional source entry asserts are mandatory contracts;
        # conditional helper guards or runtime observations are not assumed.
        required=set()
        for test in entry_contracts:required.update(mandatory_contiguity(test))
        for name,value in arguments.items():
            if isinstance(value,dict) and 'shape' in value:params[name]=TraceTensor(self,value['shape'],value['dtype'],'%argument:'+name,contiguous_contract=name in required)
            else:params[name]=value
        self.last_result=namespace[entry](**params)
        return {'dialect':'symbolic_python_caller.v1','producer':str(Path(__file__).resolve()),'producer_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'source':str(self.source),'source_sha256':hashlib.sha256(self.source.read_bytes()).hexdigest(),'entry':entry,'input_shapes':{k:{'shape':v['shape'],'dtype':v['dtype']} for k,v in arguments.items() if isinstance(v,dict) and 'shape' in v},'operations':self.operations,'launches':self.launches,'compiler_constants':compiler_constants or {},'kernel_metadata':kernel_metadata or {},'automatic_module_bindings':self.loader_bindings,'dependency_sources':self.dependency_sources,'compiler_intrinsic_names':sorted(intrinsics),'gpu_body_execution':False,'tensor_values_available':False,'handwritten_callgraph':False}
