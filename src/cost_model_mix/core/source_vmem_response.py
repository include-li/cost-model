"""Bind RAW prices only for proved, default-cache plain buffer requests.

Transport time and result-return time are separate. No price is inferred
for a missing L2 width or different address form.
"""
from math import isfinite
from functools import lru_cache

from ..models.bw1000_gpu3 import NAME as GPU3_CONTRACT
from ..models.ttgir.abstract_addresses import evaluate as address_value
from ..models.ttgir.memory_access import default_cache
from ..models.ttgir.ttgir_ir import Expr
from ..models.ttgir.wide_reply_calibration import WIDTHS as WIDE_DEFAULT_WIDTHS


PLAIN_BUFFER = 'gfx936_buffer_nosampler_default'
_NARROW_OFFEN = {'buffer_load_ushort': 2, 'buffer_load_sshort': 2, 'buffer_load_sbyte': 1}
_WIDE_OFFEN = {opcode:width for width,opcode in WIDE_DEFAULT_WIDTHS.items()}


@lru_cache(maxsize=16)
def _l2_dword(calibration):
    try:
        price = calibration.vmem('buffer_load_dword', 4, 'L2', False, 'default', 'offen')
    except ValueError:
        return None
    if price.evidence != 'measured' or "'L2'" not in price.source or not isfinite(price.latency):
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
            if (price.evidence != 'measured' or not price.source.startswith(GPU3_CONTRACT + ':')
                    or not price.source.endswith(f":{opcode}:offen:default:cache={level!r}")
                    or not isfinite(price.latency)):
                return None
            prices.append((price.latency, price.source))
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
    source = price.get('source', '')
    if price.get('evidence') != 'measured' or price.get('latency') != raw or "'HBM'" not in source:
        return PLAIN_BUFFER, None
    try:
        if opcode == 'buffer_load_dword' and "'offen'" in source and "'default'" in source:
            hot = _l2_dword(hw.cal)
        elif opcode in _NARROW_OFFEN:
            pair = _narrow_reply(hw.cal, opcode)
            hot = pair[1][0] if pair is not None and pair[0] == (raw, source) else None
        elif opcode in _WIDE_OFFEN:
            width = _WIDE_OFFEN[opcode]
            same_scene = str(('buffer', [width], 'HBM', 'default', 'offen', 'direct_pointer_chase'))
            pair = getattr(hw.cal, 'buffer_wide_default_reply', {}).get(width)
            hot = (pair.warm if pair is not None and source == 'buffer_global/load_latency.csv:'+same_scene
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




def local_packet_reply_envelope(hw, packet, issuing):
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
    return warm + packet.get('phase_completion_delta', 0.) if warm is not None else None


def wave_cold_delivery(hw, op, packet, spans, issuing, transport_ticks):
    """Use a matched warm RAW point as the cold post-fill delivery scenario.

    We cannot divide a warm RAW point into lookup/return subparts. Retain
    the whole warm point on the delivery leg and also keep the full cold
    idle RAW bound from the issue. This overlaps queue wait with decode and
    lookup, without allowing a cold consumer to run before physical fill.
    """
    if (op.opcode != 'hcug.buffer_load' or hw.p.target != 'hip:gfx936' or hw.p.wave_size != 64
            or not default_cache(op) or not spans or sum(hi-lo for lo, hi in spans) <= packet['width']):
        return None  # no exact divergent byte offsets at this wave
    rows = [row for row in packet['plan'].lookups if row['kind'] == 'vmem_load']
    if (len(rows) != 1 or rows[0]['issued_waves'] != issuing
            or rows[0]['inferred_instructions_per_wave'] != 1):
        return None
    cold = packet.get('transfer_latency', packet['plan'].latency)
    probe_raw = packet.get('calibrated_raw', cold)
    _, warm = _reply_price(hw, rows[0], probe_raw)
    if warm is None:
        return None
    delivery = warm + packet.get('phase_completion_delta', 0.)
    # When the port is idle, both assumptions must still reproduce the
    # matched cold point. No unsupported width/protocol extrapolation.
    return delivery if delivery + transport_ticks <= cold else None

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
