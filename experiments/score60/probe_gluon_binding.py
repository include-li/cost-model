"""CPU-only Blocked/Slice IR round trip. No operator codegen, GPU or timings."""
from non_matrix_gluon_bridge import install
report=install()
from triton._C.libtriton import ir,gluon_ir
from triton.experimental.gluon.language._semantic import GluonSemantic
from triton.experimental.gluon.language import BlockedLayout,SliceLayout
context=ir.context();ir.load_dialects(context)
if hasattr(gluon_ir,'load_dialects'):gluon_ir.load_dialects(context)
builder=gluon_ir.GluonOpBuilder(context)
module=builder.create_module()
prototype=builder.get_function_ty([],[])
function=builder.get_or_insert_function(module,'non_matrix_binding_probe',prototype,'public',False)
block=function.add_entry_block();builder.set_insertion_point_to_start(block)
semantic=GluonSemantic(builder)
layout=BlockedLayout([1,1],[1,64],[1,4],[1,0])
row=semantic.arange(0,4,SliceLayout(1,layout))
expanded=semantic.expand_dims(row,1)
observed=builder.get_gluon_layout_from_tensor(expanded.handle)
assert observed==layout,(observed,layout)
builder.ret([])
print('CPU-only Blocked/Slice roundtrip passed; GPU kernels launched=0; operator configurations attempted=0')
print(report)
