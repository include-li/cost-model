"""Diagnostic counterexamples against the unchanged r7 model (CPU only)."""
import itertools
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from cost_model_mix.core.algebra import Work, Schedule, kernel_cost
from cost_model_mix.core.source import CarriedValue, check_control
from cost_model_mix.core.hardware import normalized_services
from cost_model_mix.core.machine import score_stage
from cost_model_mix.models.ttgir.ttgir_ir import Pointer, Reader
from cost_model_mix.models.ttgir.geometry import Expr
from cost_model_mix.models.memory_geometry import wave_geometry
from cost_model_mix.models.stream_cost import Phase, resident_stream
from cost_model_mix.models.native.calibration import Price
from cost_model_mix.models.resources import context


def carried_address():
    evaluator = SimpleNamespace(evaluate=lambda value, coord: Pointer('p', Expr(coord[0]), 4, 1))
    carried = CarriedValue(evaluator, SimpleNamespace(uid=1))
    actual = [carried.resolve((lane,)).offset.times(4) for lane in range(64)]
    proven = [Expr(lane).plus(Expr.symbol('iteration').times(128)).times(4) for lane in range(64)]
    analyze = lambda offsets: wave_geometry(offsets, [True]*64, 4, 64, 64, lambda x: x)[0]
    return {'r7_carried': analyze(actual), 'known_common_stride': analyze(proven),
            'r7_lane_difference': actual[1].plus(actual[0].times(-1)).key(),
            'proven_lane_difference': proven[1].plus(proven[0].times(-1)).key()}


def allocation_hazards():
    grouped = [Work(100., {'memory': 1.}, memory='allocation', writes=True) for _ in range(2)]
    disjoint = [Work(100., {'memory': 1.}, memory='allocation:range'+str(index), writes=True) for index in range(2)]
    return {'same_storage_key_cost': max(Schedule().run(grouped).finish.values()),
            'proved_disjoint_ranges_cost': max(Schedule().run(disjoint).finish.values()),
            'independent_issue_and_drain_cost': 101.}


def occupancy_scope():
    plan = SimpleNamespace(demand={'VALU': 4.}, wave_demand={('VALU', 0): 4.},
                           wave_unknown_peak={}, conditional_demand={})
    service = normalized_services(plan, 1)['VALU']
    return {'source_one_wave_CTA_service': service,
            'same_work_four_resident_waves_device_service': 4. / 4.,
            'source_four_CTA_service': 4 * service,
            'four_SIMD_total_service': 4.}


def native_block_wait():
    device = dict(compute_units=80, allocation_granule_vgpr=4, max_blocks_per_cu=16,
                  max_waves_per_cu=40, vgpr_words_per_cu=196608, wave_size=64, lds_bytes_per_cu=65536)
    def price(inst, **kwargs):
        if inst.kind == 'vmem_store':
            return Price(100., 1., 'VMEM', 'synthetic dependency contract')
        if inst.kind == 'valu':
            return Price(5., 1., 'VALU', 'synthetic dependency contract')
        return Price(0., 0., 'CONTROL', 'zero control overhead to isolate the boundary')
    cal = SimpleNamespace(device=device, price=price, cache_knees={'platform_ends':[64,1024]},
                          topology=lambda *a, **kw: {'factor':1.},
                          memory_service_contract=SimpleNamespace(bound=lambda *a, **kw:None))
    model = SimpleNamespace(cal=cal, context=lambda kernel, instance, grid: context(cal, kernel, instance, grid),
                            memory_geometry=lambda *args: [])
    out = {}
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root/'kernel.ttgir').write_text('module attributes {"ttg.num-warps" = 1 : i32} {}')
        (root/'metadata.json').write_text(json.dumps({'name':'probe','num_warps':1,'shared':0}))
        for name, branch in [('straight',''),('block_boundary','s_branch .LBB0_1\n.LBB0_1:\n')]:
            (root/'kernel.amdgcn').write_text('global_store_dword v[0:1], v2, off\n'+branch+
                                            's_waitcnt vmcnt(0)\nv_add_f32 v3, v4, v5\ns_endpgm\n')
            record={'ttgir':str(root/'kernel.ttgir'),'amdgcn':str(root/'kernel.amdgcn'),
                    'metadata':str(root/'metadata.json')}
            result = score_stage(model, record, {}, (1,1,1))
            out[name] = result['score']
    out['required_by_store_wait_compute'] = 105.
    return out


def round_order():
    worst = None
    monotonic = None
    for a, b, c in itertools.product((1., 4., 16.), repeat=3):
        for resources in itertools.product(('a','b'), repeat=3):
            rows = [{'tail': latency, 'services': {resource: 1.}}
                    for latency, resource in zip((a,b,c),resources)]
            for blocks in (3,5,8):
                value=kernel_cost(rows,blocks,2)
                event=resident_stream([Phase(r['tail'],r['services']) for r in rows],blocks,2)
                if worst is None or value/event>worst['ratio']:
                    worst={'phases':rows,'blocks':blocks,'r7':value,'event_calendar':event,'ratio':value/event}
                more=kernel_cost(rows,blocks,3)
                if more>value and (monotonic is None or more/value>monotonic['ratio']):
                    monotonic={'phases':rows,'blocks':blocks,'resident2':value,'resident3':more,'ratio':more/value}
    return {'largest_round_order_difference':worst,'more_residency_slower':monotonic}


def unreachable_control():
    program = Reader('''module attributes {"ttg.num-warps" = 4 : i32} {
tt.func public @kernel(%ptr: !tt.ptr<i32>) {
  %never = arith.constant false
  cf.cond_br %never, ^dead, ^exit
^dead:
  %x = tt.load %ptr : !tt.ptr<i32>
  %zero = arith.constant 0 : i32
  %pred = arith.cmpi sgt, %x, %zero : i32
  cf.cond_br %pred, ^exit, ^exit
^exit:
  tt.return
}
}''').read()
    try:
        check_control(program, {}, (1,1,1))
        return {'operator_stopped': False}
    except Exception as error:
        return {'operator_stopped': True, 'reason_code': getattr(error, 'code', None),
                'reason': str(error), 'expected': 'The payload-dependent block is statically unreachable'}


def main():
    results={}
    for name, function in [('carried_address',carried_address),('allocation_hazards',allocation_hazards),
                           ('occupancy_scope',occupancy_scope),('native_block_wait',native_block_wait),
                           ('round_order',round_order),('unreachable_control',unreachable_control)]:
        try:
            results[name]=function()
        except Exception as error:
            results[name]={'error':type(error).__name__,'message':str(error)}
    print(json.dumps(results,sort_keys=True))


if __name__=='__main__':
    main()
