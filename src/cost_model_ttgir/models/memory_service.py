"""Measured memory-channel service, separate from frontend issue and RAW tail.

Opcode stream conditions and per-direction byte service are separate.
Tick/ns conversion comes from paired columns, never operator timings.
"""
from collections import defaultdict
from dataclasses import dataclass
import math
from statistics import median


@dataclass(frozen=True)
class BackingCharge:
    """One priced byte count, not an instruction count or a RAW clock."""

    port: str
    bytes: int | float
    conditional: bool = False


class MemoryService:
    def __init__(self,calibration):
        self.calibration=calibration;self.peaks={};self.conditions={};self.ticks_per_ns=None
        if not hasattr(calibration,'rows') or not hasattr(calibration,'number'):return
        rows=calibration.rows('buffer_global/multiwave_summary.csv')
        ratios=[]
        for row in rows:
            ticks=calibration.number(row,'per_wave_total_ticks_per_request')
            if ticks is None:ticks=calibration.number(row,'per_wave_total_cycles_per_request')
            ns=calibration.number(row,'per_wave_total_ticks_per_request_ns_calibrated')
            if ns is None:ns=calibration.number(row,'per_wave_total_cycles_per_request_ns_calibrated')
            if ticks is not None and ns is not None and ticks>0 and ns>0:ratios.append(ticks/ns)
        if not ratios:return
        self.ticks_per_ns=median(ratios)
        for row in calibration.rows('global_cache_lds/current/global_bandwidth.csv'):
            rate=calibration.number(row,'GBps_median')
            if rate is not None and rate>0:
                key=(row['op'],row['level'])
                condition=(*key,row['instruction'])
                if condition in self.conditions:raise ValueError('Ambiguous opcode bandwidth condition')
                self.conditions[condition]=dict(GBps=rate,instruction=row['instruction'])
                if key not in self.peaks or rate>self.peaks[key]['GBps']:
                    self.peaks[key]=dict(GBps=rate,instruction=row['instruction'])

    def bound(self,byte_count,op,cache,active_cus,opcode=None):
        if self.ticks_per_ns is None or byte_count<=0:return None
        key=(op,'HBM' if op=='store' else cache)
        row=self.conditions.get((*key,opcode))
        matched=row is not None
        if row is None:row=self.peaks.get(key)
        if row is None:return None
        # A width-conditioned stream rate is measured on a sustained pure
        # stream of that single width. A real kernel mixes widths, requests
        # and compute, so the knowable channel point is the measured physical
        # byte-channel ceiling; the sustained same-width condition is kept as
        # a disclosed feasible scenario, never as the mixed-kernel point.
        peak=self.peaks[key]
        per_cu_ticks=byte_count*self.ticks_per_ns/peak['GBps']
        ticks=per_cu_ticks*active_cus
        scenario=(byte_count*active_cus*self.ticks_per_ns/row['GBps'])-ticks if matched and row['GBps']<peak['GBps'] else 0.
        return 'MEMORY_'+key[1],ticks,dict(
            source='global_cache_lds/current/global_bandwidth.csv',
            measured_peak_instruction=peak['instruction'], reference_GBps=peak['GBps'],cache_level=key[1],
            requested_instruction=opcode,opcode_condition_matched=matched,
            operation=op,requested_or_line_bytes=byte_count,active_compute_units=active_cus,
            calibrated_timer_ticks_per_ns=self.ticks_per_ns,measured_GBps=row['GBps'],
            channel_scope='device_shared',
            per_active_cu_service_ticks=per_cu_ticks,
            channel_service_ticks=ticks,
            service_ticks_per_active_CU=per_cu_ticks,
            sustained_single_width_scenario_ticks=scenario,
            physical_channel_lower_ticks=ticks,  # legacy consumer; not a bound on elapsed time
            contract=('Fastest independently measured stream for this direction/cache level, used as a common byte-service reference; '
                      'the exact opcode sustained-stream condition is retained as an explicit '
                      'slower scenario for pure-stream kernels, not as the mixed-width point'
                      if matched else 'Fastest measured stream reference only; bound only by the measured channel ceiling; no width-specific throughput claim'))


def service(calibration):
    current=getattr(calibration,'memory_service_contract',None)
    if current is None:
        current=MemoryService(calibration);calibration.memory_service_contract=current
    return current


def active_compute_units(calibration,grid):
    units=calibration.device.get('compute_units') if hasattr(calibration,'device') else None
    return min(float(units),float(math.prod(grid))) if units and grid else None


class Traffic:
    """Union load lines within one SSA access, retain store payload bytes.

    Lanes whose active bit comes from runtime data cannot be counted as known
    traffic, yet their bytes are feasible. They feed the conditional quantity:
    the execution envelope keeps them as an explicit feasible upper side while
    the service point stays on the compile-proven lane set.
    """

    def __init__(self,store=False,alignment=1):
        self.store=store;self.alignment=math.gcd(max(1,int(alignment)),64)
        self.lines=defaultdict(set);self.bytes=set();self.unknown=0
        self.conditional_lines=defaultdict(set);self.conditional_bytes=set();self.conditional_unknown=0
        self._seen = set()

    def _record(self,lane_store,lane_lines,offset,width):
        # Loads fetch and stores dirty whole 64-byte lines at the channel;
        # both directions are line-granular, never payload-byte-granular.
        key=tuple(offset.terms)
        if 0 < width <= 64:
            line, byte = divmod(offset.const, 64)
            first, second, third = (key, line), (key, line + 1), (key, line + 2)
            first_boundary = 64 - byte
            last_boundary = first_boundary - width + 1
            # At most two consecutive lines are touched in any residue.
            # Reuse the line keys across all residues for this address.
            for residue in range(0, 64, self.alignment):
                lines = lane_lines[residue]
                if residue < first_boundary:
                    lines.add(first)
                    if residue >= last_boundary:
                        lines.add(second)
                else:
                    lines.add(second)
                    if residue >= last_boundary + 64:
                        lines.add(third)
            return
        for residue in range(0,64,self.alignment):
            first=(offset.const+residue)//64;last=(offset.const+residue+width-1)//64
            lane_lines[residue].update((key,line) for line in range(first,last+1))

    def add(self,offsets,active,width,conditional=()):
        for index,(offset,on) in enumerate(zip(offsets,active)):
            if not on:continue
            runtime=index < len(conditional) and conditional[index]
            if offset is None:
                if runtime:self.conditional_unknown+=64
                else:self.unknown+=64
                continue
            key = bool(runtime), offset.const, tuple(offset.terms), width
            if key in self._seen:
                continue
            self._seen.add(key)
            if runtime:self._record(self.conditional_bytes,self.conditional_lines,offset,width)
            else:self._record(self.bytes,self.lines,offset,width)

    def footprint_counts(self):
        """The current line-union bytes for every admissible base phase."""
        return tuple((residue, self.unknown + 64 * len(self.lines.get(residue, ())))
                     for residue in range(0, 64, self.alignment))

    @staticmethod
    def _quantity(store,unknown,bytes_set,lines):
        return unknown+64*max(map(len,lines.values()),default=0)

    @property
    def quantity(self):
        return self._quantity(self.store,self.unknown,self.bytes,self.lines)

    @property
    def conditional_quantity(self):
        # A runtime lane may touch lines already covered by compile-proven
        # lanes; the dense union minus the known union is the honest feasible
        # increment, never a second copy of known traffic.
        dense=self._quantity(self.store,self.unknown+self.conditional_unknown,
                             self.bytes|self.conditional_bytes,
                             {residue:self.lines[residue]|self.conditional_lines[residue]
                              for residue in set(self.lines)|set(self.conditional_lines)})
        return max(0.,dense-self.quantity)


def full_width_packets(waves, wave_size, width, issued):
    """Full-width backing-channel condition; do not infer it from opcode."""
    if waves is None or not issued:
        return False
    active = [wave for wave in waves if wave['active_lanes']]
    transfers = wave_size * width / 64
    return len(active) == issued and all(
        wave['active_lanes'] == wave_size and wave['lines'] == transfers
        and wave.get('phase32_lines') == transfers
        and not wave.get('unknown_lanes') and not wave.get('unknown_control_lanes')
        for wave in active)


def packet_factors(calibration, *, width, store, waves, cache, path, admission=None):
    """Price each participating wave before aggregating its physical request."""
    factors = {}
    for wave, row in enumerate(waves):
        lanes, lines = row['active_lanes'], row['lines']
        if not lanes:
            continue
        phases = row.get('phase32_lines', lines)
        factors[wave] = (admission(width, lanes, lines, cache, phases, store=store) if admission is not None else
                         calibration.topology(width, store, lanes, lines, cache=cache,
                                              phase32_lines=phases, path=path)['factor'])
    return factors


def packet_frontier(ready, owners, latency, issue_demand, *, issue_only=()):
    """Advance issued waves, with a data-response tail only on useful ones."""
    if not owners:
        return 0.
    arrival = max(ready[wave] for wave in owners)
    for wave in owners:
        ready[wave] += max((value for (key, index), value in issue_demand.items() if index == wave), default=0.)
    finish = arrival + latency
    for wave in issue_only:
        ready[wave] += max((value for (key, index), value in issue_demand.items() if index == wave), default=0.)
        finish = max(finish, ready[wave])
    return finish


class PacketTraffic:
    """Per-op backing work of distinct lowered packets, not a footprint.

    Line unions are maintained independently by Traffic to describe compulsory
    coverage. Repeated requests may still fill/drain; caller-proved cache
    completion, not set equality within an SSA op, chooses the cache scene.
    """
    def __init__(self):
        self.bytes = defaultdict(float)

    def add(self, waves, width, issued, *, wave_size=64, unknown=False):
        matched = not unknown and full_width_packets(waves, wave_size, width, issued)
        self.bytes[matched] += 64 * sum(wave['lines'] for wave in waves)
        return matched

    def quantities(self, compulsory):
        # The line proof for a fully unknown base can be wider than the
        # register-relative packet count; never promote that difference.
        quantities = dict(self.bytes)
        missing = max(0., compulsory - sum(quantities.values()))
        if missing:
            quantities[False] = quantities.get(False, 0.) + missing
        return quantities


def bounded_access_footprint(traffic, request_bytes, blocks, cache_bytes):
    """Lines of one cacheable access, at a common legal base phase.

    A launch-wide window bounds the lines that may fill or become dirty
    in this access. Request lines still reserve their VMEM service.
    Unresolved addresses and different affine origins retain the
    per-request backing scenario.
    """
    if traffic.unknown or traffic.conditional_unknown or traffic.conditional_lines:
        return None
    footprint = traffic.quantity
    if not (0 < footprint < request_bytes and 0 < blocks and blocks * footprint <= cache_bytes):
        return None
    lines = traffic.lines[0]
    terms, _ = next(iter(lines))
    if any(step % traffic.alignment for _, step in terms) or any(key != terms for key, _ in lines):
        return None
    return footprint


def attach(plan,calibration,quantity,op,cache,active_cus,opcode=None,conditional_quantity=0., *, full_packets=False):
    if active_cus is None:return
    channel=service(calibration)
    result=(channel.bound(quantity,op,cache,active_cus,opcode,full_packets=True) if full_packets
            else channel.bound(quantity,op,cache,active_cus,opcode))
    if result is None:return
    resource,work,proof=result
    plan.demand[resource]=plan.demand.get(resource,0.)+work
    plan.backing_charges += (BackingCharge(resource, quantity),)
    removable=max(0.,work-proof['physical_channel_lower_ticks'])
    if removable and hasattr(plan,'eliminable_demand'):
        plan.eliminable_demand[resource]=plan.eliminable_demand.get(resource,0.)+removable
    if conditional_quantity>0.:
        conditional=service(calibration).bound(conditional_quantity,op,cache,active_cus,opcode)
        if conditional is not None:
            _,conditional_work,conditional_proof=conditional
            if hasattr(plan,'conditional_demand'):
                plan.conditional_demand[conditional[0]]=plan.conditional_demand.get(conditional[0],0.)+conditional_work
            plan.backing_charges += (BackingCharge(conditional[0], conditional_quantity, True),)
            conditional_proof['contract']=('Runtime-data-dependent active lanes are feasible traffic; kept as an explicit '
                'upper-side envelope term, not a known service point')
            plan.geometry.append({'memory_conditional_service':conditional_proof})
    # This bounds channel occupation. The original instruction latency still
    # describes RAW completion; charging another additive latency double counts.
    plan.geometry.append({'memory_service_contract':proof})
