import unittest
from cost_model_ttgir.execution import (RequestAnalysisSession, execution_scope,
    output_scope, mechanism_facts, memory_facts, packet_facts, evidence_enabled)
from cost_model_ttgir.decision_facts import DecisionFacts, uses_runtime_estimates


class RequestSessions(unittest.TestCase):
    def test_successive_scorer_tasks_share_request_but_not_output_mode(self):
        session=RequestAnalysisSession()
        with execution_scope('fast',session=session):
            mechanism_facts()['physical']='summary'
            memory_facts()['memory']='proof'
            packet_facts()['packet']='topology'
            with output_scope('evidence'):
                self.assertTrue(evidence_enabled())
                self.assertIs(mechanism_facts(),session.mechanisms)
        self.assertIsNone(mechanism_facts())
        with execution_scope('evidence',session=session):
            self.assertEqual(mechanism_facts()['physical'],'summary')
            self.assertEqual(session.sizes(),{'mechanisms':1,'memory':1,'packets':1})
        session.clear()
        self.assertEqual(sum(session.sizes().values()),0)

    def test_owned_session_is_released_on_failure_and_requests_are_isolated(self):
        with self.assertRaisesRegex(RuntimeError,'cancelled'):
            with execution_scope('fast') as first:
                mechanism_facts()['key']='first'
                raise RuntimeError('cancelled')
        self.assertEqual(sum(first.sizes().values()),0)
        self.assertIsNone(memory_facts())
        with execution_scope('fast'):
            self.assertEqual(mechanism_facts(),{})


class DecisionContract(unittest.TestCase):
    def test_explicit_semantics_does_not_depend_on_diagnostic_spelling(self):
        self.assertTrue(uses_runtime_estimates({'analysis_semantics':{'runtime_data_estimates':True}}))
        self.assertFalse(uses_runtime_estimates({'analysis_semantics':{'runtime_data_estimates':False},
            'analysis_approximations':[{'kind':'runtime-data loop bound'}]}))

    def test_structural_estimate_and_nested_source_location_survive(self):
        facts=DecisionFacts().collect([{'analysis_approximation':{
            'kind':'runtime-data structural address/value abstraction','ttgir_line':47}}])
        self.assertTrue(facts.runtime_bounds)
        self.assertFalse(facts.runtime_estimates)
        self.assertEqual(facts.approximations[0]['ttgir_line'],47)
        self.assertFalse(uses_runtime_estimates({'analysis_approximations':facts.approximations}))

    def test_reuse_certificate_is_not_a_runtime_estimation_policy(self):
        facts=DecisionFacts().collect([{'analysis_approximation':{'kind':'structural runtime-memory prior'}}])
        self.assertFalse(facts.runtime_estimates)
