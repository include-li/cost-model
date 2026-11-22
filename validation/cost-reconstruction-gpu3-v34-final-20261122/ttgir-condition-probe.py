import json
from pathlib import Path
from cost_model_mix._resources import prediction_config
from cost_model_mix.core.hardware import Hardware
from cost_model_mix.core.source import Inference
from cost_model_mix.models.ttgir.calibration import Calibration
from cost_model_mix.models.ttgir.ttgir_ir import Reader
from cost_model_mix.models.bw1000_gpu3 import NAME

text='''#b = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [4], order = [0]}>
module attributes {"ttg.num-warps" = 4 : i32, "ttg.threads-per-warp" = 64 : i32, ttg.target = "hip:gfx936"} {
 tt.func public @probe(%p: !tt.ptr<i16>, %q: !tt.ptr<i32>) {
    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %s = tt.load %q : !tt.ptr<i32>
    %a = hcug.buffer_load %p[%r] : tensor<256xi16, #b>
    %c = hcug.buffer_load %p[%r] cacheModifier = .cg : tensor<256xi16, #b>
    tt.return
 }
}'''
p=Reader(text).read()
cal=Hardware(Calibration(Path(prediction_config()['calibration_root'])),'ttgir')
hw=Inference(p,cal)
ops=[op for op in p.operations if op.opcode in ('tt.load','hcug.buffer_load')]
result=[]
for op in ops:
    plan=hw.memory(op)
    result.append(dict(op=op.text,lookups=plan.lookups,counter=plan.counter))
assert result[0]['counter']=='lgkm' and 'same_address_waves=4' in result[0]['lookups'][0]['price']['source']
assert result[1]['lookups'][0]['price']['latency']==592 and NAME in result[1]['lookups'][0]['price']['source']
assert all(NAME not in row['price']['source'] for row in result[2]['lookups'])
for row in result:
    print(json.dumps(dict(op=row['op'],counter=row['counter'],price=row['lookups'][0]['price'])))
