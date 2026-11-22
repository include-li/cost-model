"""Proof-specific plan reuse, independent of hardware pricing and scheduling.

Lookup order is physical mechanism, local mechanism, memory certificate,
unbound program context, then an exact runtime frame. Each probe retains its
own certificate domain. Only cache mechanics and plan materialization are shared.
"""
from collections import OrderedDict
from dataclasses import dataclass

from ...execution import mechanism_facts, memory_facts
from .geometry_reuse import clone_summary
from .address_forms import geometry_translation


COMPILE_MECHANISMS = frozenset((
    'ttg.convert_layout', 'tt.reduce', 'tt.scan', 'tt.dot', 'tle.exclusive_cumsum',
    'gpu.barrier', 'tt.addptr', 'tle.local_pointers', 'tt.make_range',
    'tt.get_program_id', 'tt.get_num_programs', 'tt.fp_to_fp', 'tt.clampf'))
MEMORY_OPERATIONS = frozenset((
    'tt.load', 'tt.store', 'tt.atomic_rmw', 'hcug.buffer_load',
    'hcug.buffer_store', 'hcug.buffer_atomic_rmw', 'ttg.local_load',
    'ttg.local_store', 'ttg.local_alloc'))


def compile_mechanism(opcode):
    return opcode in COMPILE_MECHANISMS or opcode.startswith(('arith.', 'math.'))


def physical_mechanism_key(hw, op):
    common = (hw.p.target, hw.p.wave_size, hw.p.warps)
    if op.opcode == 'ttg.convert_layout' and op.operands and op.results:
        source, dest = op.operands[0].typ, op.results[0].typ
        return ('conversion', common, source.element, dest.element,
                hw.layout(source), hw.layout(dest))
    if op.opcode == 'tle.exclusive_cumsum' and op.operands:
        typ = op.operands[0].typ
        if len(typ.shape) == 1 and typ.shape[0] > 0 and typ.element in ('i32', 'f32') and op.attrs.get('axis', 0) == 0:
            return ('exclusive_cumsum', common, typ.element, hw.layout(typ),
                    op.attrs.get('reverse', False),
                    tuple((v.typ.shape, v.typ.element, v.typ.storage) for v in op.results))
    if op.opcode == 'gpu.barrier':
        return 'barrier', common
    if op.opcode == 'tt.reduce' and op.operands and op.results:
        from .expression_reuse import physical_type_key
        combiner = tuple((inner.opcode, tuple(v.typ.element for v in inner.operands),
                          tuple(v.typ.element for v in inner.results), repr(sorted(inner.attrs.items())))
                         for region in op.regions for inner in region.operations)
        return ('reduction', common, hw.backend_scenario, op.attrs.get('axis', 0),
                tuple(physical_type_key(hw.p, v.typ) for v in (*op.operands, *op.results)), combiner)
    return None


@dataclass(frozen=True)
class PlanTemplate:
    plan: object
    warnings: tuple

    def instantiate(self, hw, op, origin=None, previous_origin=None, base=None):
        delta = origin - previous_origin if origin is not None else 0
        rebase = (self.plan.memory_base, base) if base is not None and base != self.plan.memory_base else None
        plan = clone_summary(self.plan, delta, memory_base=rebase)
        # Physical summaries contain no current operation location. Rebind
        # diagnostic occurrence fields alongside allocation/address bindings.
        rows = []
        for row in plan.geometry:
            if 'backend_choice' in row:
                row = dict(row, backend_choice=dict(row['backend_choice'], ttgir_line=op.source_line))
            if 'runtime_atomic_summary' in row:
                row = dict(row, runtime_atomic_summary=dict(row['runtime_atomic_summary'], layout=hw._memory_spec(op)[0].layout))
            rows.append(row)
        plan.geometry = rows
        hw.warnings.extend(self.warnings)
        return plan


@dataclass
class Probe:
    cache: object
    key: object
    origin: object = None
    base: object = None
    capacity: object = None
    stats: object = None
    require_priced: bool = False
    require_atomic_summary: bool = False

    def lookup(self, hw, op):
        entry = self.cache.get(self.key)
        if entry is None:
            if self.stats is not None: self.stats['misses'] += 1
            return None
        template, previous_origin = entry
        if isinstance(self.cache, OrderedDict): self.cache.move_to_end(self.key)
        if self.stats is not None: self.stats['hits'] += 1
        return template.instantiate(hw, op, self.origin, previous_origin, self.base)

    def publish(self, template):
        if self.require_priced and template.plan.unknown:
            return
        if self.require_atomic_summary and not any('runtime_atomic_summary' in row for row in template.plan.geometry):
            return
        self.cache[self.key] = template, self.origin
        if self.capacity is not None:
            while len(self.cache) > self.capacity:
                self.cache.popitem(last=False)
                if self.stats is not None: self.stats['evictions'] = self.stats.get('evictions', 0) + 1
        if self.stats is not None and self.capacity == 2048:
            self.stats['peak_entries'] = max(self.stats.get('peak_entries', 0), len(self.cache))


class PlanReuse:
    def __init__(self, hw, op):
        self.hw, self.op = hw, op
        self.mechanisms = getattr(hw, 'mechanism_facts', getattr(hw, 'analysis_facts', None))
        self.probes = []
        self.static = False
        self.memory_certificate = None

    def probe(self, probe):
        plan = probe.lookup(self.hw, self.op)
        if plan is None: self.probes.append(probe)
        return plan

    def mechanism(self):
        hw, op = self.hw, self.op
        if not compile_mechanism(op.opcode): return None
        shared = mechanism_facts()
        if shared is None and self.mechanisms is None: return None
        physical = physical_mechanism_key(hw, op)
        stats = None
        if physical is not None:
            stats = getattr(hw.p, 'physical_mechanism_stats', None)
            if stats is None:
                stats = {'hits': 0, 'misses': 0}
                hw.p.physical_mechanism_stats = stats
            try: hash(hw.cal)
            except TypeError: shared = None
            if shared is not None:
                physical = hw.cal, physical
                plan = self.probe(Probe(shared, physical, capacity=1024, stats=stats, require_priced=True))
                if plan is not None: return plan
        if self.mechanisms is not None:
            local = physical if physical is not None else op.uid
            key = ('compile-mechanism', id(hw.p), local, hw.backend_scenario if op.opcode == 'tt.reduce' else None)
            self.static = True
            return self.probe(Probe(self.mechanisms, key))
        return None

    def memory(self):
        hw, op = self.hw, self.op
        if self.mechanisms is None or compile_mechanism(op.opcode): return None
        from .runtime_geometry import memory_certificate
        certificate = memory_certificate(hw, op)
        if certificate is None: return None
        self.memory_certificate = certificate
        stats = getattr(hw.p, 'runtime_geometry_stats', None)
        if stats is None:
            stats = {'hits': 0, 'misses': 0, 'evictions': 0}
            hw.p.runtime_geometry_stats = stats
        shared = memory_facts()
        try: hash(hw.cal)
        except TypeError: shared = None
        key = certificate.key
        if shared is not None: key = hw.cal, key
        else: shared = self.mechanisms.setdefault(('runtime-memory-priors',), OrderedDict())
        return self.probe(Probe(shared, key, certificate.origin, certificate.base, 2048,
                                stats, require_atomic_summary=certificate.atomic_summary_only))

    def candidate(self):
        hw, op = self.hw, self.op
        cache = getattr(hw, 'analysis_facts', None)
        if cache is None or hw.eval.bindings or hw.eval.evaluation_epoch: return None
        dynamic = op.opcode in MEMORY_OPERATIONS
        context = (repr(hw.instance), hw.eval.pid, hw.eval.grid) if dynamic else None
        translation = geometry_translation(hw, op) if dynamic else None
        if translation is not None:
            context = ('aligned-vmem-translation', repr(hw.instance), hw.eval.grid, translation.key)
        key = id(hw.p), op.uid, hw.backend_scenario if op.opcode == 'tt.reduce' else None, context
        return self.probe(Probe(cache, key, translation.origin if translation else None))

    def frame(self):
        hw, op = self.hw, self.op
        runtime = getattr(hw, 'runtime_facts', None) if not self.static else None
        if runtime is None: return None
        translation = geometry_translation(hw, op, runtime)
        if translation is not None:
            key = op.uid, None, ('translation', translation.key, repr(hw.instance), hw.eval.grid)
        elif runtime.share_witnesses and all(runtime.certified(hw.eval, v) for v in op.operands):
            key = op.uid, hw.backend_scenario if op.opcode == 'tt.reduce' else None, ('frame', runtime.frame(hw.eval))
        else: return None
        return self.probe(Probe(runtime.plans, key, translation.origin if translation else None,
                                capacity=runtime.MAX_PLANS))

    def resolve(self):
        if self.op.opcode == 'tt.store':
            from .ttgir_atomic_ticket import ticket_candidate
            if ticket_candidate(self.op) is not None:
                # This proof depends on a counter initializer and scalar
                # trip counts outside the store's immediate operand slice.
                # None of the existing frame/translation keys records that
                # lifetime. Rebuild both bank price and proof together.
                return self.hw._build_plan(self.op)
        # Probe precedence is explicit; no per-coordinate generic dispatch.
        for route in (self.mechanism, self.memory, self.candidate, self.frame):
            plan = route()
            if plan is not None: return plan
        warning_start = len(self.hw.warnings)
        plan = self.hw._build_plan(self.op)
        certificate = self.memory_certificate
        if certificate is not None and certificate.approximate:
            plan.geometry.append({'analysis_approximation': {
                'kind': 'structural runtime-memory prior',
                'known_parameters_and_masks_in_key': True, 'unknown_variable_incidence_retained': True,
                'aligned_uniform_address_translation': certificate.origin is not None,
                'complete_memory_SSA_slice_or_certified_prior_law_in_key': True,
                'payload_values_and_execution_times_reused': False, 'fresh_dependencies_and_memory_effects': True}})
        if self.probes:
            template = PlanTemplate(clone_summary(plan), tuple(self.hw.warnings[warning_start:]))
            for probe in self.probes: probe.publish(template)
        return plan
