"""Explicit execution budgets for prediction analysis.

A missing budget is unlimited.  A timeout is an execution-incomplete state,
not evidence that the original model could not decide.
"""
from contextlib import contextmanager
import signal
import threading


class BudgetUnavailable(ValueError):
    """The requested execution deadline cannot be installed in this context."""


class AnalysisTimeout(BaseException):
    """Execution cancellation that cannot be swallowed as model evidence."""


@contextmanager
def analysis_budget(seconds):
    if seconds is None or seconds <= 0:
        yield
        return
    if threading.current_thread() is not threading.main_thread():
        raise BudgetUnavailable('Timed prediction requires a process main thread')
    previous = signal.getsignal(signal.SIGALRM)
    previous_timer = signal.getitimer(signal.ITIMER_REAL)

    def timeout(_signum, _frame):
        raise AnalysisTimeout('Analysis exceeded the explicit time budget')

    signal.signal(signal.SIGALRM, timeout)
    signal.setitimer(signal.ITIMER_REAL, float(seconds))
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        if previous_timer[0]:
            signal.setitimer(signal.ITIMER_REAL, *previous_timer)
