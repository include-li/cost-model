"""Conditioned independent prices; no operator timing or fitted coefficients."""
import math
import re
from dataclasses import replace
from functools import lru_cache
from statistics import median
from ..models.ttgir.calibration import Calibration as SourceCalibration, Price
from ..models.native.calibration import Calibration as MachineCalibration
from ..models.memory_service import MemoryService
from ..models.resource_scopes import service_capacity
from ..models.ttgir.safety import InputError


class Hardware:
    price_feasible_memory = True
    packet_geometry = True
    def __init__(self, calibration, layer):
        self.base = calibration
        self.layer = layer
        self.primitive_prices = {}
        self.memory_service_contract = Bandwidth(self)

    def __getattr__(self, name):
        return getattr(self.base, name)

    def price(self, inst, cache='HBM', conflict=1, atomic_unique_addresses=None):
        if inst.kind.startswith('scratch'):
            return self.vmem(inst.opcode, inst.width, cache, inst.kind.endswith('store'))
        # Calling the table adapter with this view routes memory/barrier lookup
        # through the strict methods below. Arithmetic lowering remains shared.
        cls = SourceCalibration if self.layer == 'ttgir' else MachineCalibration
        kwargs = dict(cache=cache, conflict=conflict)
        if self.layer == 'isa':
            kwargs['atomic_unique_addresses'] = atomic_unique_addresses
        return cls.price(self, inst, **kwargs)

    def lds(self, opcode, width, conflict=1):
        price = self.base.lds(opcode, width, conflict)
        # The native/source tables expose issue and completed-burst work as
        # different metrics. Do not overwrite the LGKM enqueue resource.
        return replace(price, service_resource='LDS_MEMORY') if price.service_interval is not None else price

    def vmem(self, opcode, width, cache='HBM', store=False, policy='default', address_mode='offen'):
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
                     evidence=evidence,notes=notes)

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
        refs = [row for row in rows if row['pattern'] == 'contiguous'
                and float(row['active_lanes']) == 64 and float(row['lane_stride']) == width
                and float(row['base_mod_64']) == 0]
        exact = [row for row in rows if float(row['active_lanes']) == active_lanes
                 and float(row['lines_touched']) == lines
                 and float(row['phase32_lines_touched']) == phase]
        if refs and exact:
            factor = max(self.number(row, 'issue_median') for row in exact) / median(
                self.number(row, 'issue_median') for row in refs)
            source = 'buffer_global/topology_summary.csv:exact geometry'
        else:
            factor = max(1., phase / max(1., math.ceil(32 * width / 64) * 2)) if active_lanes else 0.
            source = 'address-derived phase transactions / aligned full-wave transaction cohort'
        return {'factor': factor, 'source': source, 'requested_lines': lines,
                'requested_phase32_lines': phase, 'path': path,
                'evidence': 'measured_exact_geometry' if exact and refs else 'serialized_transaction_cohorts'}

    def barrier(self, waves):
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
        key = (op, 'HBM' if op == 'store' else cache)
        row = self.conditions.get((*key, opcode))
        condition = 'exact_opcode' if row is not None else 'conservative_unmatched_width'
        if row is None and full_packets and opcode and re.fullmatch(r'buffer_' + op + r'_dword(?:x[24])?', opcode):
            # Buffer and global address generation are separately priced.
            # Compose full aligned packets with the same-width channel, without promoting
            # an alias to a measured condition of the buffer opcode itself.
            row = self.conditions.get((*key, 'global_' + opcode[7:]))
            if row is not None:
                condition = 'same_width_backing_channel'
        if row is None:
            # A byte-channel service can be composed with an independently
            # priced request frontend. Preserve the slowest measured channel
            # service for the direction/level when this width is unmeasured.
            available = [value for condition, value in self.conditions.items() if condition[:2] == key]
            if not available or self.ticks_per_ns is None:
                raise InputError('Missing independent memory channel: ' + str((opcode, key)))
            row = min(available, key=lambda value: value['GBps'])
        ticks = byte_count * active_cus * self.ticks_per_ns / row['GBps']
        return 'MEMORY_' + key[1], ticks, {
            'source': 'global_cache_lds/current/global_bandwidth.csv',
            'requested_instruction': opcode, 'measured_instruction': row['instruction'],
            'opcode_condition_matched': condition == 'exact_opcode', 'channel_condition': condition,
            'requested_or_line_bytes': byte_count, 'cache_level': key[1],
            'measured_GBps': row['GBps'], 'calibrated_timer_ticks_per_ns': self.ticks_per_ns,
            'physical_channel_lower_ticks': ticks,
            'contract': 'Measured byte service plus separate request issue; no extra additive memory latency.'}


def residency(hardware, resource):
    waves = resource['num_waves']
    registers = math.ceil(max(1, resource['vgpr']) / hardware['allocation_granule_vgpr']) * hardware['allocation_granule_vgpr']
    limits = [hardware['max_blocks_per_cu'], hardware['max_waves_per_cu'] // waves,
              hardware['vgpr_words_per_cu'] // (registers * waves * hardware['wave_size'])]
    if resource['shared_bytes']:
        limits.append(hardware['lds_bytes_per_cu'] // resource['shared_bytes'])
    return int(min(limits))


def normalized_services(plan, waves, *, wave_limits=True):
    result = {key: value / service_capacity(key, waves) for key, value in plan.demand.items()}
    for key, value in getattr(plan, 'conditional_demand', {}).items():
        result[key] = result.get(key, 0.) + value / service_capacity(key, waves)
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
