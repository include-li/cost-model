"""Integer byte-offset windows for HCU raw buffer requests.

A clamp, mask or select can constrain a gather to a few lines even when no
individual lane address is known. All intervals below are signed i32 bit
patterns. Overflow, PHIs, memory contents and unsupported SSA stay unknown.
"""
from functools import lru_cache
import re

I32 = (-(1 << 31), (1 << 31) - 1)
MOD = 1 << 32
VALUE = r'(?:%[-\w.$]+|-?\d+)'


def signed(lo, hi):
    """Convert a mathematical interval modulo 2^32 without crossing the sign cut."""
    epoch = (lo - I32[0]) // MOD
    if (hi - I32[0]) // MOD != epoch:
        return I32
    return lo - epoch * MOD, hi - epoch * MOD


def unsigned(interval):
    lo, hi = interval
    if lo < 0 <= hi:
        return 0, MOD - 1
    return lo % MOD, hi % MOD


def interval(token, facts):
    if token.startswith('%'):
        return facts.get(token, I32)
    n = int(token)
    return signed(n, n)


def transfer(rhs, facts):
    cast = re.fullmatch(r'(sext|zext) i1 (?:%[-\w.$]+|true|false) to i32', rhs)
    if cast:
        return (-1, 0) if cast[1] == 'sext' else (0, 1)
    choice = re.fullmatch(rf'select i1 (?:%[-\w.$]+|true|false), i32 ({VALUE}), i32 ({VALUE})', rhs)
    if choice:
        a, b = (interval(v, facts) for v in choice.groups())
        return min(a[0], b[0]), max(a[1], b[1])
    clamp = re.fullmatch(rf'(?:tail )?call i32 @llvm\.([su])(min|max)\.i32\(i32 ({VALUE}), i32 ({VALUE})\)', rhs)
    if clamp:
        a, b = (interval(v, facts) for v in clamp.groups()[2:])
        if clamp[1] == 'u':
            a, b = unsigned(a), unsigned(b)
        op = min if clamp[2] == 'min' else max
        return signed(op(a[0], b[0]), op(a[1], b[1]))
    extend = re.fullmatch(rf'(zext|sext) i(8|16) {VALUE} to i32', rhs)
    if extend:
        bits = int(extend[2])
        return (0, (1 << bits)-1) if extend[1] == 'zext' else (-(1 << (bits-1)), (1 << (bits-1))-1)
    binary = re.fullmatch(rf'(add|sub|mul|and|or|xor|shl|lshr|urem|sdiv)(?: (?:nuw|nsw|exact))* i32 ({VALUE}), ({VALUE})', rhs)
    if not binary:
        return I32
    op, left, right = binary.groups()
    a, b = interval(left, facts), interval(right, facts)
    if op == 'add':
        return signed(a[0] + b[0], a[1] + b[1])
    if op == 'sub':
        return signed(a[0] - b[1], a[1] - b[0])
    if op == 'mul':
        ends = [x*y for x in a for y in b]
        return signed(min(ends), max(ends))
    if op in ('or', 'xor') and min(a[0], b[0]) >= 0:
        return 0, min(a[1]+b[1], (1 << max(a[1], b[1]).bit_length())-1)
    if b[0] != b[1]:
        return I32
    n = b[0]
    if op == 'and' and n >= 0:
        return 0, n
    if op == 'sdiv' and n > 0:
        return tuple((abs(x)//n if x >= 0 else -(abs(x)//n)) for x in a)
    if op == 'urem' and n > 0:
        return 0, n-1
    if op == 'shl' and 0 <= n < 32:
        return signed(a[0] << n, a[1] << n)
    if op == 'lshr' and 0 <= n < 32:
        lo, hi = unsigned(a)
        return signed(lo >> n, hi >> n)
    return I32


@lru_cache(maxsize=8)
def definitions(text, scalar_args=(), grid=(), waves=0):
    signature = re.search(r'^define[^\n]+', text, re.M)
    formals = set(re.findall(r'(?:[(,]\s*)i32(?:\s+[-\w]+)*\s+(%[-\w.$]+)\s*(?=[,)])', signature[0])) if signature else set()
    facts = {name: (v, v) for name, v in scalar_args if name in formals and I32[0] <= v <= I32[1]}
    if grid:
        grid = tuple(grid) + (1,) * (3-len(grid))
    defined = set(facts)
    choices, alignment = {}, {}
    if not re.search(r'@llvm\.amdgcn\.raw\.(?:ptr\.)?buffer\.', text) or len(re.findall(r'^define\b', text, re.M)) != 1:
        return facts, choices, alignment
    for line in text.splitlines():
        definition = re.match(r'\s*(%[-\w.$]+) = (.+)', line)
        if not definition:
            continue
        name, rhs = definition.groups()
        rhs = rhs.split(', !', 1)[0].strip()
        gid = re.fullmatch(r'(?:tail )?call i32 @llvm\.amdgcn\.workgroup\.id\.([xyz])\(\)', rhs)
        tid = re.fullmatch(r'(?:tail )?call i32 @llvm\.amdgcn\.workitem\.id\.x\(\)', rhs)
        freeze = re.fullmatch(rf'freeze i32 ({VALUE})', rhs)
        if gid and grid and 0 < grid['xyz'.index(gid[1])] <= I32[1]:
            result = (0, grid['xyz'.index(gid[1])]-1)
            defined.add(name)
        elif tid and waves:
            result = (0, 64 * waves - 1)
            defined.add(name)
        elif freeze and (freeze[1] in defined or not freeze[1].startswith('%')):
            result = interval(freeze[1], facts)
            defined.add(name)
        else:
            result = transfer(rhs, facts)
            # Freeze may choose ANY bit pattern for poison. Only propagate
            # definedness through total, unflagged operations with defined inputs.
            safe = re.fullmatch(rf'(add|sub|mul|and|or|xor|shl|lshr|sdiv) i32 ({VALUE}), ({VALUE})', rhs)
            if safe and all(v in defined or not v.startswith('%') for v in safe.groups()[1:]):
                lo, hi = interval(safe[3], facts)
                if (safe[1] in ('add','sub','mul','and','or','xor')
                    or safe[1] in ('shl','lshr') and 0 <= lo <= hi < 32
                    or safe[1] == 'sdiv' and lo > 0):
                    defined.add(name)
        shift = re.fullmatch(rf'shl(?: (?:nsw|nuw))* i32 {VALUE}, (\d+)', rhs)
        if shift and int(shift[1]) < 32:
            alignment[name] = 1 << int(shift[1])
        if result != I32:
            facts[name] = result
        choice = re.fullmatch(rf'select i1 (?:%[-\w.$]+|true|false), i32 ({VALUE}), i32 ({VALUE})', rhs)
        if choice:
            choices[name] = choice.groups()
    return facts, choices, alignment


def raw_window(offset, bound, width, definitions):
    """Inclusive possible starting offsets after descriptor OOB suppression."""
    token = re.fullmatch(rf'i32 ({VALUE})', offset.strip())
    if not token or bound is None or not 0 < bound < MOD:
        return None
    facts, choices, alignment = definitions
    value = token[1]
    arms = choices.get(value, (value,))
    possible = []
    for operand in arms:
        arm = interval(operand, facts)
        # A signed interval straddling zero has two unsigned pieces.
        lo, hi = arm
        parts = ((0, hi), (lo % MOD, MOD-1)) if lo < 0 <= hi else (unsigned(arm),)
        if alignment.get(operand, 1) < width and any(end + width > MOD for _, end in parts):
            # The existing descriptor proof excludes partially wrapping accesses.
            return None
        possible.extend((start, min(end, bound-1)) for start, end in parts if start < bound)
    if not possible:
        return None
    return min(a for a, _ in possible), max(b for _, b in possible)
