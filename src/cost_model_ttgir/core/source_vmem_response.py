"""Bind RAW prices only for proved, default-cache plain buffer requests.

Transport time and result-return time are separate. No price is inferred
for a missing L2 width or different address form.
"""
from math import isfinite
from functools import lru_cache

from ..models.ttgir.calibration import VmemMeasurement
from ..models.ttgir.abstract_addresses import evaluate as address_value
from ..models.ttgir.memory_access import default_cache
from ..models.ttgir.ttgir_ir import Expr
from ..models.ttgir.wide_reply_calibration import WIDTHS as WIDE_DEFAULT_WIDTHS
from ..models.memory_service import packet_factors, packet_frontier


PLAIN_BUFFER = 'gfx936_buffer_nosampler_default'
PLAIN_GLOBAL_SCALAR = 'gfx936_global_nosampler_scalar_default'
ORDERED_RAW_REPORTS = (PLAIN_BUFFER, PLAIN_GLOBAL_SCALAR)
_NARROW_OFFEN = {'buffer_load_ushort': 2, 'buffer_load_sshort': 2, 'buffer_load_sbyte': 1}
_LOCAL_NARROW_OFFEN = {'buffer_load_ubyte': 1, 'buffer_load_ushort': 2}
_WIDE_OFFEN = {opcode:width for width,opcode in WIDE_DEFAULT_WIDTHS.items()}


def priced_return(hw, plan, scene):
    """Replay the same packet RAW frontier with a qualified cache return.

    The packet geometry and address setup belong to the bound access. The
    backing service and publication dependencies survive unchanged. The
    scene can affect the admission span used to time sibling packets.
    """
    if plan.unknown or not plan.issue_packets:
        return None
    ready = [0.] * hw.p.warps
    longest, source = 0., None
    for index, packet in enumerate(plan.issue_packets):
        request = packet.get('return_geometry')
        if request is None:
            # The only VMEM packet without this geometry is an issue-only OOB
            # request. It cannot witness a complete measured cache return.
            return None
        count = request.issued + len(request.issue_only)
        price = hw.primitive_price(request.opcode, 'vmem_load', request.width, count, scene,
                                   memory_condition=request.condition)
        if price is None or price.evidence != 'measured' or repr(scene) not in price.source:
            return None
        if source is None:
            source = price.source
        setup = packet.get('address_setup')
        latency = (setup.latency if setup is not None else 0.) + (price.latency + request.phase_tail)
        if not request.waves:
            interval = max((row['price']['interval'] for row in setup.lookups), default=0.) if setup is not None else 0.
            finish = latency + index * max(price.interval, interval)
        else:
            owners = {wave: 1. for wave, row in enumerate(request.waves) if row['active_lanes']}
            factors = packet_factors(hw.cal, width=request.width, store=False, waves=request.waves, cache=scene,
                                     path='buffer' if request.opcode.startswith('buffer') else 'global',
                                     admission=hw.cal.raw_buffer_admission if request.raw_buffer_admission else None)
            factors.update(dict.fromkeys(request.issue_only, 1.))
            work = dict(setup.wave_demand) if setup is not None else {}
            admission = price.interval * count / count
            work.update({(price.resource, wave): admission * factor for wave, factor in factors.items()})
            finish = packet_frontier(ready, owners, latency, work, issue_only=request.issue_only)
        longest = max(longest, finish)
    return longest, source


@lru_cache(maxsize=16)
def _l2_dword(calibration):
    try:
        price = calibration.vmem('buffer_load_dword', 4, 'L2', False, 'default', 'offen')
    except ValueError:
        return None
    if price.evidence != 'measured' or getattr(price, 'measurement', None) != VmemMeasurement(
            'buffer_load_dword', 4, 'L2', 'default', 'offen', 'direct_pointer_chase') or not isfinite(price.latency):
        return None
    return price.latency



@lru_cache(maxsize=64)
def _narrow_reply(calibration, opcode):
    """Use only the exact independently qualified GPU3 pair for this opcode."""
    width = _NARROW_OFFEN[opcode]
    table = getattr(calibration, 'gpu3_narrow', {})
    if not all((opcode, width, 'offen', level) in table for level in ('HBM', 'L2')):
        return None
    prices = []
    try:
        for level in ('HBM', 'L2'):
            price = calibration.vmem(opcode, width, level, False, 'default', 'offen')
            if (price.evidence != 'measured' or getattr(price, 'measurement', None) != VmemMeasurement(
                    opcode, width, level, 'default', 'offen', 'single_request_completion')
                    or not isfinite(price.latency)):
                return None
            prices.append((price.latency, price.measurement))
    except ValueError:
        return None
    return tuple(prices)

def _whole_raw_row(hw, packet):
    if packet.get('retained_oob'):
        return None  # no address-space traffic or cache latency for this report
    priced = [r for r in packet['plan'].lookups if r.get('kind') == 'vmem_load']
    if (len(priced) != 1 or not priced[0]['primitive'].startswith('buffer_load_')
            or priced[0].get('issued_waves') != hw.p.warps or priced[0].get('inferred_instructions_per_wave') != 1):
        return None
    return priced[0]


def _reply_price(hw, row, raw):
    price, opcode = row['price'], row['primitive']
    scene = price.get('measurement')
    if price.get('evidence') != 'measured' or price.get('latency') != raw or scene is None:
        return PLAIN_BUFFER, None
    try:
        if opcode == 'buffer_load_dword' and scene == VmemMeasurement(
                opcode, 4, 'HBM', 'default', 'offen', 'direct_pointer_chase'):
            hot = _l2_dword(hw.cal)
        elif opcode in _NARROW_OFFEN:
            pair = _narrow_reply(hw.cal, opcode)
            hot = pair[1][0] if pair is not None and pair[0] == (raw, scene) else None
        elif opcode in _WIDE_OFFEN:
            width = _WIDE_OFFEN[opcode]
            same_scene = VmemMeasurement(opcode, width, 'HBM', 'default', 'offen', 'direct_pointer_chase')
            pair = getattr(hw.cal, 'buffer_wide_default_reply', {}).get(width)
            hot = (pair.warm if pair is not None and scene == same_scene
                   and pair.backing_range[0] <= raw <= pair.backing_range[1] else None)
        else:
            hot = None
    except TypeError:  # synthetic unhashable adapters don't qualify
        hot = None
    return PLAIN_BUFFER, hot if hot is not None and 0. < hot < raw else None


def buffer_reply(hw, op, packet, raw, *, proved_offsets):
    """One same-family instruction per logical wave and optional L2 tail."""
    if (op.opcode != 'hcug.buffer_load' or getattr(hw.p, 'wave_size', 0) != 64
            or getattr(hw.p, 'target', '') != 'hip:gfx936'
            or not default_cache(op) or not proved_offsets):
        return '', None
    row = _whole_raw_row(hw, packet)
    return _reply_price(hw, row, raw) if row is not None else ('', None)




def local_packet_reply_envelope(hw, packet, issuing, *, phase_tail=None):
    """Use an independently matched warm RAW envelope of the same opcode.

    This is a local response scenario, not a hit probability or an OOB
    latency measurement. The caller must separately prove no new backing
    fill for this packet, and preserve any earlier data and wave reports.
    """
    rows = [row for row in packet['plan'].lookups if row['kind'] == 'vmem_load']
    if (len(rows) != 1 or rows[0]['issued_waves'] != issuing
            or rows[0]['inferred_instructions_per_wave'] != 1):
        return None
    cold = packet.get('transfer_latency', packet['plan'].latency)
    raw = packet.get('calibrated_raw', cold)
    _, warm = _reply_price(hw, rows[0], raw)
    phase = packet.get('phase_completion_delta', 0.) if phase_tail is None else phase_tail
    return warm + phase if warm is not None else None


@lru_cache(maxsize=64)
def _narrow_l1_reply(calibration, opcode):
    width = _LOCAL_NARROW_OFFEN[opcode]
    try:
        price = calibration.vmem(opcode, width, 'L1', False, 'default', 'offen')
    except ValueError:
        return None
    measured = VmemMeasurement(opcode, width, 'L1', 'default', 'offen', 'dependent_delta_chain')
    if (price.evidence == 'measured' and getattr(price, 'measurement', None) == measured
            and isfinite(price.latency) and price.latency > 0.):
        return price.latency
    return None


def same_packet_l1_reply(hw, packet):
    """Match the exact local completion envelope for an already shared packet."""
    if packet.get('width') not in (1, 2):
        return None
    row = _whole_raw_row(hw, packet)
    if row is None or _LOCAL_NARROW_OFFEN.get(row['primitive']) != packet['width']:
        return None
    try:
        local = _narrow_l1_reply(hw.cal, row['primitive'])
    except TypeError:
        return None
    return None if local is None else local + packet.get('phase_completion_delta', 0.)


def measured_wave_l2_reply(hw, op, packet, spans, issuing, *, phase_tail=None):
    """Match one raw instruction with exact divergent offsets and a warm point."""
    if (op.opcode != 'hcug.buffer_load' or hw.p.target != 'hip:gfx936' or hw.p.wave_size != 64
            or not default_cache(op) or not spans or sum(hi-lo for lo,hi in spans) <= packet['width']):
        return None
    return local_packet_reply_envelope(hw, packet, issuing, phase_tail=phase_tail)


def masked_cohort_replies(hw, op, plan):
    """Match delivery for a bounded packet while leaving EXEC unknown."""
    replies = []
    for packet in plan.issue_packets:
        lines = packet.get('feasible_wave_lines') or packet.get('wave_line_spans')
        if packet.get('conditional_line_spans') and lines is not None and all(lines.spans):
            replies.append(measured_wave_l2_reply(hw, op, packet, lines.spans[0], len(lines.spans)))
        else:
            replies.append(None)
    return tuple(replies)


@lru_cache(maxsize=16)
def _scalar_global_ushort_pair(calibration):
    """The independent GPU3 default-cache envelope over both native modes."""
    opcode, width, modes = 'global_load_ushort', 2, ('vgpr64', 'sgpr_vgpr')
    table = getattr(calibration, 'gpu3_narrow', {})
    if any((opcode, width, mode, level) not in table
           for mode in modes for level in ('HBM', 'L2')):
        return None
    pair = []
    for level in ('HBM', 'L2'):
        price = calibration.vmem(opcode, width, level, False, 'default', modes)
        if (getattr(price, 'measurement', None) != VmemMeasurement(
                opcode, width, level, 'default', modes, 'single_request_completion')
                or not isfinite(price.latency)):
            return None
        pair.append(price)
    return tuple(pair) if 0. < pair[1].latency < pair[0].latency else None


def scalar_global_reply(hw, op, plan):
    """A whole-group scalar global load with one calibrated no-sampler report.

    The cache identity and actual arrival are checked separately in replay.
    TTGIR need not predict the register allocator's address mode: both
    feasible modes must have matching independently measured endpoints.
    """
    from ..models.ttgir.scalar_memory import plain_load

    if (getattr(hw.p, 'target', '') != 'hip:gfx936' or getattr(hw.p, 'wave_size', 0) != 64
            or not plain_load(op) or op.results[0].typ.bytes != 2
            or op.operands[0].typ.address_space != 1 or op.operands[0].typ.shape
            or len(plan.issue_packets) != 1 or len(plan.lookups) != 1):
        return '', None
    row, = plan.lookups
    if (row.get('kind') != 'vmem_load' or row.get('primitive') != 'global_load_ushort'
            or row.get('issued_waves') != hw.p.warps or row.get('inferred_instructions_per_wave') != 1):
        return '', None
    try:
        pair = _scalar_global_ushort_pair(hw.cal)
    except (ValueError, TypeError):
        return '', None
    price = row['price']
    if (pair is None or price.get('measurement') != pair[0].measurement or price.get('latency') != pair[0].latency
            or plan.latency != pair[0].latency):
        return '', None
    return PLAIN_GLOBAL_SCALAR, pair[1].latency


def buffer_replies(hw, op, plan):
    """Bind offset variation in the live frame, not a translated cached plan.

    A relative byte count or an approximate runtime-memory prior is not a
    proof of simultaneously enabled divergent offsets. Evaluate the same
    raw-buffer offset operand and lane coordinates as the source emitter;
    never read the array payload or bind a candidate backend artifact.
    """
    if (op.opcode != 'hcug.buffer_load' or getattr(hw.p, 'target', '') != 'hip:gfx936'
            or getattr(hw.p, 'wave_size', 0) != 64 or not default_cache(op)
            or not plan.issue_packets or hw.p.warps <= 0 or getattr(hw.cal, 'contract', None) is None):
        return ()
    typ, (_, offset), mask, _, _ = hw._memory_spec(op)
    if offset is None or not typ.shape:
        return ()
    rows = tuple(_whole_raw_row(hw, packet) for packet in plan.issue_packets)
    if not any(rows):
        # Appearance of distinct addresses cannot turn a partial native
        # wave group into an ordered whole-wave reply. Skip the repeated
        # lane/SSA walk for groups that cannot affect the clock.
        return (('', None),) * len(rows)
    layout = hw.layout(typ)
    known_bytes = {}
    affine_frame = getattr(hw, 'private_read_frame', None)
    # The emitted mask-select instruction still exists, even if every lane
    # is enabled in the bound launch. Do not mistake caller sizes for CSE.
    all_enabled = mask is None or (affine_frame is not None and affine_frame.mask_all(mask))

    def enabled_offset(coord):
        if coord not in known_bytes:
            known_bytes[coord] = None
            if not all_enabled and hw.symbolic.compile_facts.get(mask, coord).exact != 1:
                return None
            value = address_value(hw.eval, offset, coord)
            if type(value) is int:
                value = Expr(value)
            if isinstance(value, Expr) and type(value.const) is int and all(type(n) is int for _, n in value.terms):
                known_bytes[coord] = value.terms, (value.const * typ.bytes) & 0xffffffff
        return known_bytes[coord]

    def differs(reg, wave):
        seen = {}
        for lane in range(64):
            coordinate = layout.apply(reg, lane, wave)
            if any(i >= n for i, n in zip(coordinate, typ.shape)):
                continue
            affine = enabled_offset(coordinate)
            if affine is not None:
                terms, byte = affine
                if seen.setdefault(terms, byte) != byte:
                    return True
        return False

    def priced(packet, row):
        if row is None or not all(differs(packet['register_group'], w) for w in range(hw.p.warps)):
            return '', None
        raw = packet.get('calibrated_raw', packet.get('transfer_latency', packet['plan'].latency))
        report, hot = _reply_price(hw, row, raw)
        return report, (hot + packet.get('phase_completion_delta', 0.)) if hot is not None else None

    return tuple(priced(packet, row) for packet, row in zip(plan.issue_packets, rows))
