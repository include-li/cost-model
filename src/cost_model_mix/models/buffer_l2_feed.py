"""BW1000 raw-buffer L2 stream evidence, separate from byte-channel prices."""
from dataclasses import dataclass
import json
import math
from statistics import median


AUDIT = 'provenance/bandwidth-launch-audit.json'
WIDTHS = frozenset((2, 4, 8, 16))


@dataclass(frozen=True)
class BufferL2Feed:
    """A device-wide sustained, complete-wave raw-buffer read condition."""

    width: int
    payload_GBps: float

    def wave_ticks(self, ticks_per_ns):
        return 64 * self.width * ticks_per_ns / self.payload_GBps


def _measured_sample(batch, width):
    """Use only the same-launch primary batches, never the archived 320 CTA test."""
    config = batch['configuration']
    size = 160 * 256 * 4096 * width
    if (config != {'blocks': ['160'], 'threads': ['256'], 'iterations': ['4096'],
                   'requested_bytes': [str(size)]} or batch['rows'] != 15):
        raise ValueError('Raw-buffer L2 sample launch mismatch')
    rate, elapsed = batch['median_GBps'], batch['median_event_ms']
    if (type(rate) not in (int, float) or type(elapsed) not in (int, float)
            or not all(math.isfinite(n) and n > 0 for n in (rate, elapsed))
            or not math.isclose(rate, size / (elapsed * 1e6), rel_tol=1e-4)):
        raise ValueError('Invalid raw-buffer L2 throughput sample')
    return rate


def load(root, hashes, device, error):
    """Bind request-feed service from an already hash-verified primitive audit."""
    if AUDIT not in hashes or (device.get('wave_size'), device.get('compute_units')) != (64, 80):
        return {}
    data = json.loads((root / AUDIT).read_text())
    if data.get('status') != 'pass_mismatch_explicitly_identified' or data.get('errors') != []:
        raise error('Invalid raw-buffer bandwidth audit')
    result = {}
    for row in data['cases']:
        cond = row['conditions']
        if (cond['path'], cond['op'], cond['level'], cond['method']) != (
                'buffer', 'load', 'L2', 'single_request_per_thread'):
            continue
        width = int(cond['width_bytes'])
        batches = row['new_primary_batches']
        if width not in WIDTHS or width in result or len({b['sha256'] for b in batches}) != len(batches) or len(batches) != 3:
            raise error('Missing or duplicate independent raw-buffer L2 conditions')
        try:
            rates = [_measured_sample(b, width) for b in batches]
        except ValueError as exc:
            raise error(str(exc)) from exc
        result[width] = BufferL2Feed(width, median(rates))
    if result.keys() != WIDTHS:
        raise error('Incomplete raw-buffer L2 calibration')
    return result
