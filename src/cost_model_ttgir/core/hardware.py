"""Conditioned independent prices; no operator timing or fitted coefficients."""
import math
from dataclasses import replace
from functools import lru_cache
from statistics import median
from ..models.ttgir.calibration import Calibration as SourceCalibration, Price, VmemMeasurement
from ..models.memory_service import MemoryService
from ..models.lds_wave_cohorts import matching_wave_cohort
from ..models import bw1000_supplement as supplement
from ..models import bw1000_gpu3 as gpu3
from ..models.resource_scopes import service_capacity
from ..models.ttgir.safety import InputError
from .hardware_contract import HardwareContract


def _lds_service_scope(price):
    if price is None or price.service_interval is None:
        return price
    return replace(price, service_resource='LDS_MEMORY', service_scope='cu_shared')


class Hardware:
    price_feasible_memory = True
    packet_geometry = True
    def __init__(self, calibration):
        self.base = calibration
        self.primitive_prices = {}
        self.memory_service_contract = Bandwidth(self)
        self.contract = HardwareContract.from_device(getattr(calibration, 'device', {}))
        timer = self.memory_service_contract.ticks_per_ns
        self.buffer_l2_wave_feed_ticks = ({width: profile.wave_ticks(timer)
                                          for width, profile in getattr(calibration, 'buffer_l2_feed', {}).items()}
                                         if timer else {})

    def __getattr__(self, name):
        return getattr(self.base, name)

    def price(self, inst, cache='HBM', conflict=1):
        if inst.kind.startswith('scratch'):
            return self.vmem(inst.opcode, inst.width, cache, inst.kind.endswith('store'))
        # Calling the table adapter with this view routes memory/barrier lookup
        # through the strict methods below. Arithmetic lowering remains shared.
        price = SourceCalibration.price(self, inst, cache=cache, conflict=conflict)
        if (inst.opcode == 'v_pk_mul_f32' and price is not None
                and not price.source.endswith('lane_local/lane_summary.csv:v_pk_mul_f32')):
            # No opcode-specific packed multiply probe is in the frozen
            # table. Same FP32 packed issue family; use the larger of the
            # calibrated packed-add and one scalar FP32 multiply endpoints.
            add, mul = self.lane('v_pk_add_f32'), self.lane('v_mul_f32')
            if add.source.endswith('lane_local/lane_summary.csv:v_pk_add_f32'):
                return Price(max(add.latency, mul.latency), max(add.interval, mul.interval), 'VALU',
                             add.source + ':packed_fp32_multiply', evidence='mechanism_derived',
                             notes='Packed VOP3P FP32 issue witness, not measured multiply latency.')
        if inst.kind in ('lds_load', 'lds_store'):
            return _lds_service_scope(price)
        return price

    def lds(self, opcode, width, conflict=1):
        price = self.base.lds(opcode, width, conflict)
        # The native/source tables expose issue and completed-burst work as
        # different metrics. Do not overwrite the LGKM enqueue resource.
        return _lds_service_scope(price)

    @lru_cache(maxsize=1024)
    def source_lds_wave_cohort(self, opcode, phases, waves):
        raw = getattr(self.base, 'independent_calibration', None)
        return matching_wave_cohort(getattr(raw, 'lds_wave_cohorts', {}), opcode, phases, waves)

    def source_lds_short_read(self, opcode, degree):
        raw = getattr(self.base, 'independent_calibration', None)
        return getattr(raw, 'lds_wave_cohorts', {}).get((opcode, degree))

    def source_lds_price(self, inst, phases):
        """Service of a static wave packet, decomposed into bank phases.

        Calibration measures homogeneous, full-wave bank degrees. A wave's
        service is the sum of its phases, not its worst phase repeated at all
        lanes. Interpolate inside the measured degree brackets; above the
        last bracket account for extra bank rounds, not another enqueue and
        another entire RAW/wait sequence for each round.
        """
        peak = max(phases)
        base = self.price(inst, conflict=1)
        if base is None or base.service_interval is None:
            return self.price(inst, conflict=max(1, peak))
        if all(degree == 1 for degree in phases):
            return base
        # This curve is present only for condition-matched independent LDS
        # probes, not arbitrary width-family fallbacks.
        raw = getattr(getattr(self.base, 'independent_calibration', None), 'native_lds', {})
        profiles = raw.get(inst.opcode, {}).get('bank_profiles', {})
        if not all(str(n) in profiles for n in (1, 2, 4, 8)):
            return self.price(inst, conflict=max(1, peak))
        # Noise cannot imply that an added bank round reduces service/RAW.
        points = [(0, 0., 0.)]
        for degree in (1, 2, 4, 8):
            row = self.price(inst, conflict=degree)
            points.append((degree, max(row.service_interval, points[-1][1]),
                           max(row.latency, points[-1][2])))

        def cost(degree, column):
            a, b = next(((a, b) for a, b in zip(points, points[1:])
                         if a[0] <= degree <= b[0]), tuple(points[-2:]))
            return a[column] + (degree - a[0]) * (b[column] - a[column]) / (b[0] - a[0])

        service = math.fsum(cost(degree, 1) for degree in phases) / len(phases)
        # Fixed instruction return overhead plus the larger independently
        # observed RAW or service increments of the occupied phases.
        latency = base.latency + max(0., service - base.service_interval,
            math.fsum(cost(n, 2) - base.latency for n in phases if n) / len(phases))
        anchor = next(n for n in (1, 2, 4, 8, math.inf) if n >= peak)
        issue = self.price(inst, conflict=min(8, anchor))
        return replace(issue, latency=latency, service_interval=service,
                       source=base.source + ':wave-bank-phases',
                       evidence='condition_matched_phase_service_model',
                       notes='Independent homogeneous BW1000 bank profiles, summed over active phases; '
                             'no repeated enqueue/RAW for high bank degree. Heterogeneous phases are modeled, not measured.')

    def vmem(self, opcode, width, cache='HBM', store=False, policy='default', address_mode='offen'):
        if not store:
            price = supplement.narrow_price(self, Price, opcode, width, cache, policy, address_mode)
            if price is None:
                price = gpu3.narrow_price(self, Price, opcode, width, cache, policy, address_mode)
                if price is not None:
                    modes = address_mode if isinstance(address_mode, tuple) else (address_mode,)
                    level = cache if all((opcode, width, mode, cache) in self.gpu3_narrow for mode in modes) else 'HBM'
                    return replace(price, measurement=VmemMeasurement(opcode, width, level, policy, address_mode,
                                                                      'single_request_completion'))
            if price is not None:
                return price
        address_mode = supplement.legacy_address_mode(address_mode)
        path = 'buffer' if opcode.startswith(('buffer', 'scratch')) else 'global'
        op = 'store' if store else 'load'
        rows = self.rows('buffer_global/issue_summary.csv', path=path, op=op, width_bytes=width)
        if not rows:
            raise InputError('Missing independent memory issue: ' + str((opcode, path, width)))
        issue = median(self.number(row, 'issue_interval_cycles') for row in rows)
        evidence='measured'
        notes='Matched request issue and completion; service bandwidth is a separate resource.'
        if store:
            rows = self.rows('buffer_global/issue_batches.csv', path=path, op=op, width_bytes=width, n=1)
            if not rows:
                raise InputError('Missing single-request store completion: ' + opcode)
            latency = max(self.number(row, 'drain_median') for row in rows)
            source = 'buffer_global/issue_batches.csv:N=1:' + opcode
        else:
            method = 'dependent_delta_chain' if width < 4 else 'direct_pointer_chase'
            rows=[];family=False;completion_cache=cache
            for level in dict.fromkeys((cache,'HBM')):
                candidates=self.rows('buffer_global/load_latency.csv',path=path,state=level,
                                     policy=policy,address_mode=address_mode)
                candidates=[row for row in candidates if row.get('method')==method]
                rows=[row for row in candidates if int(row['width_bytes'])==width]
                family=False
                if not rows and width in (1,2):
                    # Scalar byte/short loads have one 32-bit destination and
                    # the same VMEM completion class (LLVM FLATInstructions.td).
                    # Keep the independently measured request width; only the
                    # unmeasured completion uses the maximum same-path member.
                    rows=[row for row in candidates if int(row['width_bytes']) in (1,2)]
                    family=bool(rows)
                if rows:completion_cache=level;break
            if not rows:
                raise InputError('Missing independent load completion: ' + str((opcode, cache, policy, address_mode, method)))
            latency = (max if family else median)(self.number(row, 'median') for row in rows)
            measured_widths=sorted({int(row['width_bytes']) for row in rows})
            source = 'buffer_global/load_latency.csv:' + str((path,measured_widths,completion_cache,policy,address_mode,method))
            if family or completion_cache!=cache:
                evidence='mechanism_derived'
                notes+=' Requested width='+str(width)+', cache='+cache+'. '
                if family:notes+='Scalar-subword completion class upper member; not an exact-width measurement. '
                if completion_cache!=cache:notes+='Same-policy HBM completion upper bound; proved cache traffic is priced separately. '
        return Price(max(latency, issue), issue, 'VMEM', source,
                     evidence=evidence,notes=notes, measurement=(VmemMeasurement(opcode, width, completion_cache, policy,
                         address_mode, method) if not store and not family else None))

    @lru_cache(maxsize=2048)
    def topology(self, width, store=False, active_lanes=64, lines=None, cache='HBM',
                 pattern=None, phase32_lines=None, path=None):
        # Transactions consume the same measured frontend service quantum.
        # An exact topology point can be used; otherwise split into aligned
        # full-wave transaction cohorts. Never choose a nearest geometry row.
        lines = max(0., lines if lines is not None else math.ceil(width * active_lanes / 64))
        phase = phase32_lines if phase32_lines is not None else lines
        conditions = dict(path=path, op='store' if store else 'load', width_bytes=width, state=cache)
        rows = self.rows('buffer_global/topology_summary.csv', **conditions)
        rows.extend(row for row in getattr(self, 'enqueue_topology', ())
                    if all(row[key] == value for key, value in conditions.items()))
        refs = [row for row in rows if row['pattern'] == 'contiguous'
                and float(row['active_lanes']) == 64 and float(row['lane_stride']) == width
                and float(row['base_mod_64']) == 0]
        exact = [row for row in rows if float(row['active_lanes']) == active_lanes
                 and float(row['lines_touched']) == lines
                 and float(row['phase32_lines_touched']) == phase]
        if refs and exact:
            factor = max(self.number(row, 'issue_median') for row in exact) / median(
                self.number(row, 'issue_median') for row in refs)
            source = '+'.join(sorted({row.get('source', 'buffer_global/topology_summary.csv') for row in exact})) + ':exact geometry'
        else:
            factor = max(1., phase / max(1., math.ceil(32 * width / 64) * 2)) if active_lanes else 0.
            source = 'address-derived phase transactions / aligned full-wave transaction cohort'
        return {'factor': factor, 'source': source, 'requested_lines': lines,
                'requested_phase32_lines': phase, 'path': path,
                'evidence': 'measured_exact_geometry' if exact and refs else 'serialized_transaction_cohorts'}

    def raw_buffer_admission(self, width, active_lanes, lines, cache, phase32_lines, *, store=False):
        """Front-of-wave enqueue only; line service and RAW live elsewhere.

        The measured 16-instruction raw-buffer batches keep essentially the
        same enqueue span when phase transactions increase. Their drained
        span does not stay constant. Do not serialize hypothetical aligned
        instructions on the SIMD's issue FIFO to price an unmeasured line
        geometry. The packet still incurs the original transfer and return
        costs in the TTGIR device and dependency calendars.
        """
        evidence = self.topology(width, store, active_lanes, lines, cache,
                                 phase32_lines=phase32_lines, path='buffer')
        if evidence['evidence'] == 'measured_exact_geometry':
            return evidence['factor']
        return 1. if active_lanes else 0.

    @lru_cache(maxsize=512)
    def raw_buffer_phase_tail(self, width, lines, phases, *, store=False):
        """Bounded per-request drain increment at equal byte footprint.

        A matched 16-instruction L2 batch isolates the remaining scatter
        phase work after the same count of raw requests is admitted. Use the
        smaller of total-time and drain differences, amortized over the
        observed batch. Keep direction, width and line geometry matched.
        """
        if phases <= lines:
            return 0.
        rows = self.rows('buffer_global/topology_summary.csv', path='buffer', op='store' if store else 'load',
                         state='L2', width_bytes=width, active_lanes=64, lines_touched=lines,
                         base_mod_64=0)
        aligned = [r for r in rows if r['pattern'] == 'contiguous'
                   and int(r['phase32_lines_touched']) < phases]
        extra = []
        for test in rows:
            if int(test['phase32_lines_touched']) != phases:
                continue
            count = int(test['instructions'])
            if count <= 0:
                continue
            for match in aligned:
                if int(match['instructions']) != count:
                    continue
                total, baseline_total = self.number(test, 'total_median'), self.number(match, 'total_median')
                drain, baseline_drain = self.number(test, 'drain_median'), self.number(match, 'drain_median')
                if None not in (total, baseline_total, drain, baseline_drain):
                    extra.append(max(0., min(total - baseline_total, drain - baseline_drain)) / count)
        return min(extra, default=0.)

    def barrier(self, waves):
        price = supplement.barrier_price(self, Price, waves)
        if price is not None:
            return price
        rows = self.rows('barrier_waitcnt/current/barrier_base.csv', waves=waves)
        if not rows:
            raise InputError('Missing independent barrier wave count: ' + str(waves))
        value = median(self.number(row, 'net_cycles_per_barrier') for row in rows)
        return Price(max(0., value), 0., 'SYNC', 'barrier_waitcnt/current/barrier_base.csv:waves=' + str(waves))

    def phase_conflict(self,opcode,geometry):
        from ..models.bank_conflicts import phase_bound
        # HCU ConvertLayoutOpToLLVM explicitly allows same-warp writes to
        # identical shared addresses without a bank stall. Distinct byte
        # addresses remain separate, including narrow partial-word stores.
        return phase_bound(self,opcode,geometry,write_broadcast=opcode.startswith('ds_write'))


class Bandwidth(MemoryService):
    def bound(self, byte_count, op, cache, active_cus, opcode=None, *, full_packets=False):
        if byte_count <= 0:
            return None
        result = super().bound(byte_count, op, cache, active_cus, opcode)
        if result is None:
            raise InputError('Missing independent memory channel: ' + str((opcode, op, cache)))
        family, ticks, proof = result
        proof.update(channel_condition='independent_byte_service_reference', full_aligned_packets=full_packets)
        return family, ticks, proof


def residency(hardware, resource):
    contract = hardware if isinstance(hardware, HardwareContract) else HardwareContract.from_device(hardware)
    return contract.occupancy(resource)


def normalized_services(plan, waves, *, wave_limits=True, contract=None):
    capacity = contract.service_capacity if contract is not None else service_capacity
    result = {key: value / capacity(key, waves) for key, value in plan.demand.items()}
    for key, value in getattr(plan, 'conditional_demand', {}).items():
        result[key] = result.get(key, 0.) + value / capacity(key, waves)
    # Per-wave issue cannot be accelerated by idle waves in the same CTA.
    if wave_limits:
        for (resource, _), value in getattr(plan, 'wave_demand', {}).items():
            result[resource] = max(result.get(resource, 0.), value)
        for resource, value in getattr(plan, 'wave_unknown_peak', {}).items():
            result[resource] = max(result.get(resource, 0.), value)
    return result


class CacheReuse:
    """Completed address/line coverage with bounded reuse distance.

    Capacity is the independently observed L2 service plateau. The byte clock
    includes all intervening traffic, scaled over the complete grid, rather
    than just an allocation size. Unknown writes invalidate the proof. Spatial
    coverage uses only proved alignment; partial coverage is not a hit prior.
    """
    def __init__(self, calibration):
        ends = calibration.cache_knees.get('platform_ends', [])
        self.capacity = ends[1] if len(ends) > 1 else 0
        self.bytes = 0
        self.loads = {}
        self.completed = set()

    def scene(self, key):
        previous = self.loads.get(key)
        if key in self.completed and previous is not None and self.bytes - previous <= self.capacity:
            return 'L2'
        from .memory import Region,cache_covers
        if isinstance(key,tuple) and len(key)==4 and isinstance(key[0],Region) and key[1] is None:
            completed=[(other[0],other[3]) for other in self.completed if other in self.loads
                       and isinstance(other,tuple) and len(other)==4 and isinstance(other[0],Region)
                       and other[1] is None and other[2]==key[2] and self.bytes-self.loads[other]<=self.capacity]
            if cache_covers(key[0],completed):return 'L2'
        return 'HBM'

    def touch(self, key, byte_count, writes=False):
        self.bytes += byte_count
        if writes:
            from .memory import Region,cache_may_share_line
            target=key[0] if isinstance(key,tuple) and key and isinstance(key[0],Region) else None
            remove=[old for old in self.loads if target is None or not isinstance(old,tuple)
                    or not isinstance(old[0],Region) or cache_may_share_line(old[0],target)]
            for old in remove:self.loads.pop(old,None);self.completed.discard(old)
        elif key is not None:
            self.loads[key] = self.bytes - byte_count
        expired = [key for key, before in self.loads.items() if self.bytes - before > self.capacity]
        for key in expired:
            self.loads.pop(key)
            self.completed.discard(key)

    def complete(self, keys=None):
        self.completed.update(self.loads if keys is None else (key for key in keys if key in self.loads))


def memory_identity(base, instance, shared=False):
    if base.startswith('shared:'):
        return base
    bindings = instance.get('provenance', {}).get('compiler_buffer_bindings', {})
    binding = bindings.get(base.lstrip('%'), {})
    return ('shared:' if shared else 'global:') + str(binding.get('storage', base or '?'))
