"""Exact, request-scoped reuse of independently scored execution stages.

Caller validation and each candidate's hash firewall run BEFORE this cache. Keys
contain the full bound instance, not only shapes, and the complete declared file
closure of the kernel record. Repeated call occurrences still contribute in the
original order. No cross-stage cache-state simulation or new cost rule is added.
"""
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path
import pickle
from .storage import identity, read_bound_json as read_json


class StageScoreMemo:
    def __init__(self, capacity=64, max_entry_bytes=8 << 20, max_bytes=None):
        self.capacity = capacity
        self.max_entry_bytes = max_entry_bytes
        self.max_bytes = max_bytes
        self.bytes = 0
        self.entries = OrderedDict()
        self.shared_store = None
        self.evidence_handles = {}
        self.stats = dict(hits=0, misses=0, unscorable_hits=0, evictions=0)

    def clear(self):
        self.entries.clear()
        self.bytes = 0
        self.evidence_handles.clear()
        for key in self.stats: self.stats[key] = 0

    @contextmanager
    def activate(self, model, closure, conditions, *, unique=(), repeated=None):
        previous = getattr(model, '_stage_score_context', None)
        model._stage_score_context = (self, closure, conditions, unique, repeated)
        try:
            yield
        finally:
            model._stage_score_context = previous

    def resolve(self, key, compute):
        from .plan_inputs import Unscorable
        def compute_entry():
            try: return ('scored', compute())
            except Unscorable as error:
                return ('unscorable', (str(error), error.code, error.details))
        local_hit = key in self.entries
        shared_hit = False
        if local_hit:
            self.stats['hits'] += 1
            self.entries.move_to_end(key)
            entry = pickle.loads(self.entries[key])
        else:
            self.stats['misses'] += 1
            if self.shared_store is None:
                entry = compute_entry()
                payload = pickle.dumps(entry, protocol=5)
            else:
                entry, payload, shared_hit = self.shared_store.resolve(key, compute_entry)
                name = 'shared_hits' if shared_hit else 'shared_misses'
                self.stats[name] = self.stats.get(name, 0) + 1
            limit = self.max_entry_bytes if self.max_bytes is None else min(self.max_bytes, self.max_entry_bytes)
            if len(payload) <= limit:
                self.entries[key] = payload
                self.bytes += len(payload)
                while len(self.entries) > self.capacity or (self.max_bytes is not None and self.bytes > self.max_bytes):
                    _, old = self.entries.popitem(last=False)
                    self.bytes -= len(old)
                    self.stats['evictions'] += 1
        status, value = entry
        if status == 'unscorable':
            if local_hit or shared_hit: self.stats['unscorable_hits'] += 1
            # Occurrence-specific details are appended by the caller.
            raise Unscorable(*pickle.loads(pickle.dumps(value, protocol=5)))
        row = value[0] if isinstance(value, tuple) else value
        if isinstance(row, dict): self.evidence_handles[id(row)] = (row, key)
        return value


def _record_closure(record, closure):
    """Keep the kernel's reachable evidence, not unrelated candidate kernels."""
    found = {}
    def visit(value):
        if isinstance(value, dict):
            for child in value.values(): visit(child)
        elif isinstance(value, (tuple, list)):
            for child in value: visit(child)
        elif isinstance(value, str) and '\n' not in value:
            if value in closure:
                path = value
            elif '/' in value:
                try: path = str(Path(value).resolve())
                except (OSError, ValueError): return
            else:
                return
            if path in closure and path not in found:
                found[path] = closure[path]
                if Path(path).suffix == '.json': visit(read_json(path))
    visit(record)
    if record.get('amdgcn'):
        for name in ('kernel.py', 'kernel.source'):
            visit(str(Path(record['amdgcn']).parent / name))
    return found


def score_stage(model, record, instance, grid, layer, compute):
    context = getattr(model, '_stage_score_context', None)
    if context is None:
        return compute()
    memo, closure, conditions, unique, repeated = context
    if layer == 'ttgir' and (record.get('ttgir') in unique or
                             (repeated is not None and identity(record) not in repeated)):
        return compute()
    inputs = _record_closure(record, closure)
    # Calls outside the guarded Predictor path are never accepted as cacheable
    # evidence. An undeclared primary asset must still hit the normal firewall.
    if not inputs:
        return compute()
    from .execution import output_mode, selection_only
    iterations=getattr(model,'iteration_resolution',None)
    iteration_contract=iterations.record_contracts.get(record.get('ttgir'),'') if iterations is not None else ''
    key = identity((output_mode(), selection_only(), layer, record, instance, grid, inputs, conditions,
                    iteration_contract,
                    getattr(model, 'backend_scenario', None),
                    getattr(model, 'assess_backend', None)))
    return memo.resolve(key, compute)
