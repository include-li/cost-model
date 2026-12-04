"""TTGIR cache qualifiers and immutable, address-free packet accounting."""
from dataclasses import dataclass
import re


MEMORY_OPS = frozenset(('tt.load', 'tt.store', 'hcug.buffer_load', 'hcug.buffer_store'))
_ATTRS = frozenset(('cache', 'cacheModifier', 'evict', 'evictionPolicy', 'volatile',
                    'isVolatile', 'is_volatile', 'glc', 'slc', 'dlc'))
_UNIT_FLAGS = frozenset(('volatile', 'isVolatile', 'is_volatile', 'glc', 'slc', 'dlc'))
# Tokenize names rather than searching operation text for substrings. SSA
# values, layout aliases, symbols, and string literal payloads are not flags.
_TOKENS = re.compile(r'[%@#][-\w.$]+(?:#\d+)?|"(?:\\.|[^"\\])*"|[\w.$-]+|[^\s]')


def cache_qualifiers(syntax):
    tokens = _TOKENS.findall(syntax)
    return tuple(sorted({name for index, token in enumerate(tokens)
                         if (name := token.strip('"')) in _ATTRS
                         and (tokens[index + 1:index + 2] == ['=']
                              or token == name and name in _UNIT_FLAGS)}))


def default_cache(op):
    """Only parsed TTGIR policy participates in measured default-buffer scenes."""
    return not op.attrs.get('memory_qualifiers')


@dataclass(frozen=True)
class VmemReturnGeometry:
    """The layout and request facts needed to reprice a completion."""

    opcode: str
    width: int
    condition: tuple | None
    waves: tuple
    issue_only: tuple
    issued: int
    phase_tail: float
    raw_buffer_admission: bool


@dataclass(frozen=True)
class PacketQuota:
    """Conservation proof for assigning all backing bytes to request events."""

    bytes: int
    by_packet: tuple[int, ...]

    @classmethod
    def certify(cls, request_bytes, quotas, packets, geometry, *, feasible_masks=False):
        rows = {g['register_group']: g for g in geometry if 'register_group' in g and 'waves' in g}
        if (not request_bytes or len(rows) != len(quotas) or len(quotas) != len(packets) or len(packets) <= 1
                or any(n is None or n < 0 for n in quotas) or sum(quotas) != request_bytes):
            return None
        for packet in packets:
            row = rows.get(packet['register_group'])
            if row is None or any(w.get('unknown_lanes') for w in row['waves']):
                return None
            unresolved = row.get('unknown_control') or any(w.get('unknown_control_lanes') for w in row['waves'])
            if unresolved and not (feasible_masks and row.get('address_ranges_complete')
                                   and 'runtime_mask_bound' in row):
                return None
        return cls(int(request_bytes), tuple(quotas))


@dataclass(frozen=True)
class AccessPackets:
    """Exact-frame storage-relative request addresses, not a cache-hit claim."""

    kind: str
    alignment: int
    # (vector width, ((wave, affine terms, byte offset, mask), ...))
    packets: tuple
