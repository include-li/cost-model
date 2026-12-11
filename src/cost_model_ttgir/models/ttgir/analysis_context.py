"""Owners for immutable-program proofs and versioned evaluator-frame facts.

Logical values, compiler integer proofs and physical ownership stay distinct.
This module owns their lifetime, not their numerical transfer functions.
"""
from dataclasses import dataclass, field


@dataclass
class ProgramFacts:
    compile_analyses: dict = field(default_factory=dict)
    compile_stats: dict = field(default_factory=lambda: {'builds': 0, 'reuses': 0})
    proof_stats: dict = field(default_factory=dict)
    constancy: dict = field(default_factory=dict)
    selection: dict = field(default_factory=dict)
    identities: dict = field(default_factory=dict)
    packet_ownership: dict = field(default_factory=dict)
    conversions: dict = field(default_factory=dict)
    integer: object = None


def program_facts(program):
    facts = getattr(program, 'analysis_context', None)
    if facts is None:
        facts = ProgramFacts()
        program.analysis_context = facts
        # Stable diagnostic names are kept for existing evidence readers.
        program.compile_analysis_stats = facts.compile_stats
        program.compile_proof_stats = facts.proof_stats
    return facts


@dataclass
class FrameFacts:
    version: tuple
    intervals: dict = field(default_factory=dict)
    address_forms: dict = field(default_factory=dict)
    while_iterations: dict = field(default_factory=dict)
    predicate_identities: dict = field(default_factory=dict)
    predicates: object = None
    addresses: object = None


def frame_facts(evaluator):
    version = (evaluator.bindings.version, evaluator.sizes.version,
               evaluator.evaluation_epoch, evaluator.pid, evaluator.grid,
               evaluator.symbolic_runtime,getattr(getattr(evaluator,'static_memory',None),'identity',None))
    facts = getattr(evaluator, 'frame_facts', None)
    if facts is None or facts.version != version:
        facts = FrameFacts(version)
        evaluator.frame_facts = facts
    return facts
