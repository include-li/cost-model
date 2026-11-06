"""Bounded immutable LLVM text/CFG facts, independent of lane/pid bindings."""
from collections import defaultdict,deque
from functools import lru_cache
import re


@lru_cache(maxsize=8)
def structure(text):
    lines = tuple(raw.strip() for raw in text.splitlines())
    predecessors = defaultdict(set); block = 'entry'; first = None; in_switch = False
    for line in lines:
        label = re.match(r'^([-\w.$]+):', line)
        if label:
            block = label[1]; first = first or block; in_switch = False; continue
        if line.startswith(('br ', 'switch ', 'indirectbr ')) or in_switch:
            for target in re.findall(r'label\s+%([-\w.$]+)', line): predecessors[target].add(block)
            in_switch = line.startswith('switch ') or in_switch and not line.startswith(']')
    debug = {m[1]: m[2] for m in re.finditer(r'^!(\d+)\s*=\s*(.+)$', text, re.M)}
    return lines, {k: frozenset(v) for k, v in predecessors.items()}, first or 'entry', debug


@lru_cache(maxsize=8)
def value_lifetimes(text):
    """Last textual SSA use for this forward symbolic interpreter.

    Include definitions, branch/phi operands and all otherwise ignored lines.
    Backward definitions already have the interpreter's original opaque value;
    freeing a value only after its final textual reference does not strengthen
    that approximation. Pointer-root/descriptor/shared-memory facts have their
    own lifetime and are deliberately not freed here.
    """
    last={}
    for index,line in enumerate(structure(text)[0]):
        for value in re.findall(r'%[-\w.$]+',line):last[value]=index
    dead=defaultdict(list)
    for value,index in last.items():dead[index].append(value)
    return {index:tuple(values) for index,values in dead.items()}


@lru_cache(maxsize=8)
def shared_reaching_payloads(text):
    """May-reaching LDS stores for each load, including backedges.

    This is conservative memory reaching-defs, NOT textual dominance or type
    based aliasing. Every potentially reaching store is retained. Unknown
    call/control structure returns None (the original all-payload closure).
    """
    if len(re.findall(r'^define\b', text, re.M)) != 1 or re.search(r'\b(?:indirectbr|invoke|callbr)\b', text):
        return None
    for line in structure(text)[0]:
        if 'call ' in line and ('asm sideeffect' in line or re.search(r'call\b.*?@(?!llvm\.)', line)):
            return None
    blocks = defaultdict(list); edges = defaultdict(set); block = '__entry'; first = None
    ssa = r'%[-\w.$]+'
    for line in structure(text)[0]:
        label = re.match(r'^([-\w.$]+):', line)
        if label:
            if first is None:
                first = label[1]
                if not blocks[block] and not edges[block]: edges[block].add(first)
            block = label[1]
        edges[block].update(re.findall(r'label\s+%([-\w.$]+)', line))
        store = re.match(r'store\s+(.+?)\s+('+ssa+r'|-?\d+),\s+ptr\s+addrspace\(3\)\s+', line)
        if store: blocks[block].append(('store', tuple(re.findall(ssa, store[2]))))
        load = re.match(r'('+ssa+r')\s*=\s*load\s+.+?,\s+ptr\s+addrspace\(3\)\s+', line)
        if load: blocks[block].append(('load', load[1]))
    nodes = set(blocks) | set(edges) | {v for values in edges.values() for v in values}
    parents = {n: set() for n in nodes}
    for n, values in edges.items():
        for v in values: parents[v].add(n)
    generated = {n: {x for kind, payload in blocks[n] if kind == 'store' for x in payload} for n in nodes}
    outgoing = {n: set(generated[n]) for n in nodes}
    pending=deque(nodes);queued=set(nodes)
    while pending:
        n=pending.popleft();queued.discard(n)
        value = generated[n] | set().union(*(outgoing[p] for p in parents[n]))
        if value != outgoing[n]:
            outgoing[n]=value
            for successor in edges[n]:
                if successor not in queued:pending.append(successor);queued.add(successor)
    result = {}
    for n in nodes:
        reaching = set().union(*(outgoing[p] for p in parents[n]))
        for kind, payload in blocks[n]:
            if kind == 'store': reaching.update(payload)
            else: result[payload] = frozenset(reaching)
    return result
