"""Machine decision facts, independent of optional geometry explanations.

Human-readable kinds remain stable in exported evidence. Only this boundary
maps legacy records to semantic categories; selection consumes explicit fields.
"""
from dataclasses import dataclass, field


RUNTIME_ESTIMATE_KINDS = frozenset((
    'runtime-data loop bound', 'runtime-data branch probability',
    'runtime-data predicate prior', 'runtime-data LDS atomic routing estimate',
    'runtime-data structural address/value abstraction',
    'runtime-data nonlinear SSA abstraction'))  # Legacy spelling remains readable.
LOOP_SUMMARY_KIND = 'bounded_loop_phase_summary'


@dataclass
class DecisionFacts:
    approximations: list = field(default_factory=list)
    dpp_eligible: bool = False
    runtime_estimates: bool = False
    loop_summaries: bool = False

    def add(self, item, line=None):
        item = dict(item)
        if line is not None: item.setdefault('ttgir_line', line)
        self.approximations.append(item)
        kind = item.get('kind')
        self.runtime_estimates |= kind in RUNTIME_ESTIMATE_KINDS
        self.loop_summaries |= kind == LOOP_SUMMARY_KIND

    def collect(self, geometry, line=None):
        for row in geometry:
            occurrence = row.get('ttgir_line', line)
            if 'analysis_approximation' in row:
                self.add(row['analysis_approximation'], occurrence)
            if 'runtime_mask_estimate' in row:
                self.add({'kind': 'runtime-data predicate prior', **row['runtime_mask_estimate']}, occurrence)
            backend = row.get('backend_choice', {})
            self.dpp_eligible |= backend.get('kind') == 'dpp_combiner_fusion' and backend.get('eligible_steps', 0) > 0
        return self

    def merge(self, other):
        self.approximations.extend(other.approximations)
        self.dpp_eligible |= other.dpp_eligible
        self.runtime_estimates |= other.runtime_estimates
        self.loop_summaries |= other.loop_summaries

    def semantics(self):
        return {'runtime_data_estimates': self.runtime_estimates,
                'loop_phase_summaries': self.loop_summaries}


def uses_runtime_estimates(row):
    semantics = row.get('analysis_semantics')
    if semantics is not None:
        return bool(semantics.get('runtime_data_estimates'))
    # Compatibility for saved v1 scores and direct selection API callers.
    return any(item.get('kind') in RUNTIME_ESTIMATE_KINDS
               for item in row.get('analysis_approximations', ()))


def merge_semantics(rows):
    return {'runtime_data_estimates': any(uses_runtime_estimates(row) for row in rows),
            'loop_phase_summaries': any(row.get('analysis_semantics', {}).get('loop_phase_summaries', False)
                                        for row in rows)}
