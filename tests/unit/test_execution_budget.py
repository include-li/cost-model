"""Execution cancellation remains separate from insufficient model evidence."""
import time
import unittest
from cost_model_ttgir.budget import AnalysisTimeout, analysis_budget


class ExecutionBudgetTests(unittest.TestCase):
    def test_budget_cannot_be_swallowed_by_model_exception_handler(self):
        with self.assertRaises(AnalysisTimeout):
            with analysis_budget(.01):
                try:
                    time.sleep(.1)
                except Exception:
                    self.fail('Model handler swallowed the execution deadline')

    def test_unlimited_default_does_not_install_an_implicit_deadline(self):
        import signal
        before = signal.getitimer(signal.ITIMER_REAL)
        with analysis_budget(None):
            self.assertEqual(signal.getitimer(signal.ITIMER_REAL), before)


if __name__ == '__main__':
    unittest.main()
