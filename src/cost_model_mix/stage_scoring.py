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
from .storage import identity, read_json


class StageScoreMemo:
    def __init__(self, capacity=64, max_entry_bytes=8 << 20):
        self.capacity = capacity
        self.max_entry_bytes = max_entry_bytes
        self.entries = OrderedDict()
        self.stats = dict(hits=0, misses=0, unscorable_hits=0, evictions=0)

    def clear(self):
        self.entries.clear()
        for key in self.stats: self.stats[key] = 0

    @contextmanager
    def activate(self, model, closure, conditions):
        previous = getattr(model, '_stage_score_context', None)
        model._stage_score_context = (self, closure, conditions)
        try:
            yield
        finally:
            model._stage_score_context = previous

    def resolve(self, key, compute):
        from .scoring import Unscorable
        if key in self.entries:
            self.stats['hits'] += 1
            self.entries.move_to_end(key)
            status, value = pickle.loads(self.entries[key])
            if status == 'unscorable':
                self.stats['unscorable_hits'] += 1
                raise Unscorable(*value)
            return value
        self.stats['misses'] += 1
        try:
            result = compute()
            entry = ('scored', result)
        except Unscorable as error:
            # Do not retain the exception: callers append occurrence-specific
            # failed_stage_index/completed_stages to its mutable details.
            entry = ('unscorable', (str(error), error.code, error.details))
            result = None
        payload = pickle.dumps(entry, protocol=5)
        if len(payload) <= self.max_entry_bytes:
            self.entries[key] = payload
            while len(self.entries) > self.capacity:
                self.entries.popitem(last=False)
                self.stats['evictions'] += 1
        if entry[0] == 'unscorable':
            raise Unscorable(*pickle.loads(payload)[1])
        return result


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
    memo, closure, conditions = context
    inputs = _record_closure(record, closure)
    # Calls outside the guarded Predictor path are never accepted as cacheable
    # evidence. An undeclared primary asset must still hit the normal firewall.
    if not inputs:
        return compute()
    key = identity((layer, record, instance, grid, inputs, conditions,
                    getattr(model, 'backend_scenario', None),
                    getattr(model, 'assess_backend', None)))
    return memo.resolve(key, compute)
