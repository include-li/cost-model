"""Machine decision facts, independent of optional geometry explanations.

Human-readable kinds remain stable in exported evidence. Only this boundary
maps legacy records to semantic categories; selection consumes explicit fields.
"""
from dataclasses import dataclass, field


RUNTIME_ESTIMATE_KINDS = frozenset(('runtime-data loop bound',))
RUNTIME_BOUND_KINDS = frozenset((
    'runtime-data branch feasibility bound','runtime-data predicate feasibility bound',
    'symbolic launch domain bound',
    'runtime-data LDS atomic service bound','runtime-data structural address/value abstraction',
    'runtime-data nonlinear SSA abstraction'))
LOOP_SUMMARY_KIND = 'bounded_loop_phase_summary'


@dataclass
class DecisionFacts:
    approximations: list = field(default_factory=list)
    dpp_eligible: bool = False
    runtime_estimates: bool = False
    loop_summaries: bool = False
    runtime_bounds: bool = False
    backend_uncertainty: bool = False
    unmatched_memory_service: bool = False

    def add(self, item, line=None):
        item = dict(item)
        if line is not None: item.setdefault('ttgir_line', line)
        self.approximations.append(item)
        kind = item.get('kind')
        self.runtime_estimates |= kind in RUNTIME_ESTIMATE_KINDS
        self.runtime_bounds |= kind in RUNTIME_BOUND_KINDS
        self.loop_summaries |= kind == LOOP_SUMMARY_KIND

    def collect(self, geometry, line=None):
        phase_seen=set()
        for row in geometry:
            occurrence = row.get('ttgir_line', line)
            for item in row.get('domain_analysis_approximations',()):self.add(item,occurrence)
            if 'analysis_approximation' in row:
                self.add(row['analysis_approximation'], occurrence)
            if 'runtime_mask_bound' in row:
                self.add(row['runtime_mask_bound'],occurrence)
            for key in ('lds_phase','bank_conflict'):
                phase=row.get(key,{})
                if isinstance(phase,dict) and phase.get('narrow_phase_directly_measured') is False:
                    identity=occurrence,phase.get('phase_model_source_opcode')
                    if identity in phase_seen:continue
                    phase_seen.add(identity)
                    self.add({'kind':'narrow LDS word-bank phase family estimate',
                              'phase_model_source_opcode':phase.get('phase_model_source_opcode'),
                              'exact_narrow_phase_certificate':False},occurrence)
            backend = row.get('backend_choice', {})
            self.backend_uncertainty |= backend.get('kind')=='single_use_fp32_fma'
            memory=row.get('memory_service_contract',{})
            self.unmatched_memory_service |= memory.get('opcode_condition_matched') is False
            self.dpp_eligible |= backend.get('kind') == 'dpp_combiner_fusion' and backend.get('eligible_steps', 0) > 0
        return self

    def merge(self, other):
        self.approximations.extend(other.approximations)
        self.dpp_eligible |= other.dpp_eligible
        self.runtime_estimates |= other.runtime_estimates
        self.loop_summaries |= other.loop_summaries
        self.runtime_bounds |= other.runtime_bounds
        self.backend_uncertainty |= other.backend_uncertainty
        self.unmatched_memory_service |= other.unmatched_memory_service

    def semantics(self):
        return {'runtime_data_estimates': self.runtime_estimates,
                'loop_phase_summaries': self.loop_summaries,
                'runtime_data_bounds':self.runtime_bounds,
                'backend_uncertainty':self.backend_uncertainty,
                'unmatched_memory_service':self.unmatched_memory_service}


def uses_runtime_estimates(row):
    semantics = row.get('analysis_semantics')
    if semantics is not None:
        return bool(semantics.get('runtime_data_estimates'))
    # Compatibility for saved v1 scores and direct selection API callers.
    return any(item.get('kind') in RUNTIME_ESTIMATE_KINDS
               for item in row.get('analysis_approximations', ()))


def merge_semantics(rows):
    return {'runtime_data_estimates': any(uses_runtime_estimates(row) for row in rows),
            'runtime_data_bounds':any(row.get('analysis_semantics',{}).get('runtime_data_bounds',False) for row in rows),
            'backend_uncertainty':any(row.get('analysis_semantics',{}).get('backend_uncertainty',False) for row in rows),
            'unmatched_memory_service':any(row.get('analysis_semantics',{}).get('unmatched_memory_service',False) for row in rows),
            'loop_phase_summaries': any(row.get('analysis_semantics', {}).get('loop_phase_summaries', False)
                                        for row in rows)}
