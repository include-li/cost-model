"""Ordered, bounded TTGIR result streams backed by owned CPU processes."""
from collections import Counter
from contextlib import contextmanager
from multiprocessing.connection import Connection, wait
import os
from pathlib import Path
import pickle
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import current_thread, main_thread
import time

from ._resources import PACKAGE_ROOT
from .ttgir_snapshots import freeze_model, freeze_request
from .ttgir_worker import model_snapshot, request_scores


_STAGE_MEMO_BYTES = 64 << 20
_SLOT_RESERVE = 512 << 20  # Conservative private working-set estimate, not a replay budget.
_IPC_ERROR = (OSError, EOFError, pickle.UnpicklingError)


def _admit(jobs):
    slots = min(jobs, len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else os.cpu_count() or 1)
    mount = Path('/sys/fs/cgroup')
    try:
        path = next(line[3:] for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::'))
    except (OSError, StopIteration):
        return slots
    group = mount / path.lstrip('/')
    if not group.is_dir():
        group = mount
    for directory in (group, *group.parents):
        if not directory.is_relative_to(mount):
            break
        try:
            quota, period = (directory / 'cpu.max').read_text().split()
            if quota != 'max':
                slots = min(slots, max(1, int(quota) // int(period)))
        except FileNotFoundError:
            pass  # This controller may not be delegated to the cgroup.
        try:
            ceiling = (directory / 'memory.max').read_text().strip()
            if ceiling != 'max':
                available = int(ceiling) - int((directory / 'memory.current').read_text())
                slots = min(slots, max(0, available // _SLOT_RESERVE))
        except FileNotFoundError:
            pass
    return slots


class _Process:
    def __init__(self, model_root):
        local, remote = socket.socketpair()
        with local, remote:
            env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(PACKAGE_ROOT.parent), *sys.path]))
            self.process = subprocess.Popen(
                [sys.executable, '-B', '-m', 'cost_model_mix.ttgir_worker', str(model_root),
                 str(remote.fileno()), str(os.getpid())], pass_fds=(remote.fileno(),), env=env)
            self.connection = Connection(local.detach())

    def close(self):
        self.connection.close()
        self.process.kill()  # Active speculation is disposable; no shared mutable model state.
        self.process.wait()


def _failure(code, message, status='failed'):
    return {'layer': 'ttgir', 'score': None, 'status': 'unscorable', 'execution_status': status,
            'reason_code': code, 'reason': message, 'analysis_invoked': False, 'analysis_source': 'ttgir-executor'}


class _Rows:
    def __init__(self, executor, root, tasks, slots, options, deadline, inline):
        self.executor, self.root, self.tasks = executor, root, tasks
        self.slots, self.options, self.deadline, self.inline = slots, options, deadline, inline
        self.cursor = 0
        self.references = Counter(tasks)
        self.remaining = self.references.copy()
        self.pending = {}  # Process -> ordinal, at most one task per process.
        self.running = set()  # Set of unique packed tasks in flight.
        self.bound = set()
        self.results = {}
        self.failures = Counter()
        self.attempts = self.peak = 0

    def _timeout(self):
        return None if self.deadline is None else max(0., self.deadline - time.monotonic())

    def _lost(self, worker, task, error):
        if worker is not None:
            self.bound.discard(worker)
            self.executor.retire(worker)
        self.failures[task] += 1
        if self.failures[task] >= 2:
            self.results[task] = _failure('worker_failure', str(error) or 'TTGIR worker exited without a score')

    def _fill(self):
        # The window includes both in-flight and out-of-order completed rows.
        for ordinal in range(self.cursor, min(len(self.tasks), self.cursor + 2 * self.slots)):
            if len(self.pending) >= self.slots or self._timeout() == 0.:
                return
            task = self.tasks[ordinal]
            if task in self.running or task in self.results:
                continue
            worker = None
            try:
                worker = self.executor.idle_worker(self.pending)
                if worker not in self.bound:
                    worker.connection.send(self.options)
                    self.bound.add(worker)
                self.attempts += 1
                worker.connection.send(ordinal)
            except _IPC_ERROR as exc:
                self._lost(worker, task, exc)
            else:
                self.running.add(task)
                self.pending[worker] = ordinal
                self.peak = max(self.peak, len(self.pending))

    def _collect(self):
        owners = {worker.connection: worker for worker in self.pending}
        for connection in wait(list(owners), self._timeout()):
            worker = owners[connection]
            ordinal = self.pending.pop(worker)
            task = self.tasks[ordinal]
            self.running.remove(task)
            try:
                returned, frame = connection.recv()
                if returned != ordinal:
                    raise OSError('Out-of-sequence TTGIR worker response')
            except (*_IPC_ERROR, ValueError, TypeError) as exc:
                self._lost(worker, task, exc)
            else:
                self.results[task] = frame

    def take(self, candidate, _layer):
        task = self.tasks[self.cursor]
        while task not in self.results:
            if not self.slots:
                return _failure('worker_resources_unavailable', 'Not enough memory to admit a TTGIR worker')
            if self._timeout() == 0.:
                return _failure('execution_timeout', 'TTGIR request deadline expired', 'timed_out')
            if self.inline is not None:
                self.attempts += 1
                self.peak = 1
                row = self.inline(self.cursor, candidate['id'])
                self.results[task] = row if self.references[task] == 1 else pickle.dumps(row, protocol=5)
                break
            self._fill()
            if task not in self.results and self.pending:
                self._collect()
        frame = self.results[task]
        try:
            if isinstance(frame, dict):
                row = frame
            elif isinstance(frame, str):
                with (self.root / frame).open('rb') as stream:
                    row = pickle.load(stream)
            else:
                row = pickle.loads(frame)
        except _IPC_ERROR as exc:
            return _failure('worker_failure', str(exc))
        if self.remaining[task] < self.references[task]:
            row.update(cache_hit=True, analysis_invoked=False, analysis_source='request-score-reuse',
                       analysis_seconds=0., stage_reuse={})
        self.cursor += 1
        self.remaining[task] -= 1
        if not self.remaining[task]:
            del self.results[task]
            if isinstance(frame, str):
                (self.root / frame).unlink()
        return row

    def close(self):
        # An early stop never waits for an expensive, unrequested suffix.
        for worker in self.pending:
            self.bound.remove(worker)
            self.executor.retire(worker)
        for worker in self.bound:
            try:
                worker.connection.send(None)
            except _IPC_ERROR:
                self.executor.retire(worker)
        for worker in self.bound.intersection(self.executor.workers):
            try:
                if wait([worker.connection], 1.):
                    if worker.connection.recv() is not None:
                        self.executor.retire(worker)
                else:
                    self.executor.retire(worker)
            except _IPC_ERROR:
                self.executor.retire(worker)


class TTGIRExecutor:
    """Owned by one Predictor. Idle workers retain calibration, not requests."""
    def __init__(self):
        self.workers = []
        self.snapshot = None
        self.model_key = None

    def idle_worker(self, pending):
        for worker in self.workers:
            if worker not in pending:
                return worker
        worker = _Process(Path(self.snapshot.name))
        self.workers.append(worker)
        return worker

    def retire(self, worker):
        self.workers.remove(worker)
        worker.close()

    def close(self):
        for worker in self.workers[:]:
            self.retire(worker)
        if self.snapshot is not None:
            self.snapshot.cleanup()
            self.snapshot = None
        self.model_key = None

    def _load_model(self, predictor):
        settings, calibration = model_snapshot(predictor)
        cls, options, metadata, budgets = settings
        key = (cls, options, metadata['code_hash'], metadata['config'], metadata['_calibration_fingerprints'], budgets)
        # Freeze the identity too: it must not change by reference if the
        # caller later edits a runtime policy or timeout on the Predictor.
        key = pickle.dumps(key, protocol=5)
        if key != self.model_key:
            self.close()
            self.snapshot = TemporaryDirectory(prefix='ttgir-model-')
            freeze_model(Path(self.snapshot.name), settings, calibration)
            self.model_key = key

    @contextmanager
    def open(self, predictor, request, jobs, mode, compact, deadline):
        with TemporaryDirectory(prefix='ttgir-request-') as private:
            root = Path(private)
            contract = {str(Path(p).resolve()): h for p, h in request.get('read_contract', {}).get('ttgir', {}).items()}
            tasks = freeze_request(root, request, contract)
            requested = min(jobs, len(set(tasks)))
            slots = _admit(requested)
            budget = predictor.config.get('analysis_timeouts_by_layer', {}).get(
                'ttgir', predictor.config.get('analysis_timeout_seconds'))
            inline = slots == 1 and deadline is None and (budget is None or current_thread() is main_thread())
            if not inline or slots < requested:
                for worker in self.workers[slots:]:
                    self.retire(worker)
            if not inline and slots:
                self._load_model(predictor)
            options = (root, mode, compact, _STAGE_MEMO_BYTES // max(slots, 1))
            if inline:
                with request_scores(predictor, *options) as score:
                    yield _Rows(self, root, tasks, slots, options, deadline, score)
            else:
                rows = _Rows(self, root, tasks, slots, options, deadline, None)
                try:
                    yield rows
                finally:
                    rows.close()
