"""Packetized fair service at an aggregate HBM transport endpoint.

A TTGIR request event can stand for many cacheline transfers from one CU.
Treating a whole event as one FIFO entry makes that CU own the front of the
chip-wide queue until every line of its burst has drained. The address hash,
channel selection and exact DRAM controller arbitration are not available.
Use per-CU in-order queue heads and virtual finish tags to approximate
sharing of the measured byte port, without modeling a guessed bank map or
adding a scheduler event for each line. Service is still charged in full.
"""
from collections import defaultdict, deque
import heapq
from itertools import count


class FairMemoryQueue:
    """Schedule heads, not arbitrary loads within the same issuing CU.

    A cold head can join a published/in-flight L2 fill instead of crossing
    HBM. Resolving such a head must not spend HBM work or advance its tag.
    """
    def __init__(self, source, work):
        self.source = source
        self.work = work
        self.pending = defaultdict(deque)
        self.finish = {}
        self.floor = 0.
        self.heap = []
        self.next_id = count()
        self.head = None
        self.size = 0

    def __bool__(self):
        return self.size > 0

    def _push(self, cu):
        item = self.pending[cu][0]
        tag = max(self.finish.get(cu, 0.), self.floor) + self.work(item)
        heapq.heappush(self.heap, (tag, next(self.next_id), cu))

    def append(self, item):
        cu = self.source(item)
        row = self.pending[cu]
        unqueued = not row and (self.head is None or self.head[0] != cu)
        row.append(item)
        self.size += 1
        if unqueued:
            self._push(cu)

    def appendleft(self, item):
        cu = self.source(item)
        if self.head is None or self.head[0] != cu:
            raise ValueError('Only the selected HBM head can retry its arbitration')
        self.pending[cu].appendleft(item)
        self.size += 1

    def popleft(self):
        if self.head is not None:
            raise ValueError('Previous HBM head was not resolved')
        tag, _, cu = heapq.heappop(self.heap)
        self.head = cu, tag
        self.size -= 1
        return self.pending[cu].popleft()

    def resolve(self, served):
        if self.head is None:
            raise ValueError('No outstanding HBM head')
        cu, tag = self.head
        self.head = None
        if served:
            self.floor = max(self.floor, tag)
            self.finish[cu] = tag
        if self.pending[cu]:
            self._push(cu)


class ConcurrentIngress:
    """Equal bandwidth among ready issuing-CU heads, in aggregate port ticks.

    Time advances at 1 / active weight in virtual service units. Uniform
    clients have unit weight; a replica group has its physical CU weight
    and submits the same work units per constituent CU. Flights
    are not permuted within a CU. This yields the fluid-service clock without
    creating an event per cacheline or guessing any DRAM bank geometry.
    """

    def __init__(self, weights=None):
        self.time = self.progress = 0.
        self.heads = []
        self.clients = {}
        self.weights = weights
        self.active_weight = 0
        self.sequence = count()
        self.finishes_at = float('inf')

    def __bool__(self):
        return bool(self.heads)

    def next_completion(self):
        return self.finishes_at

    def _update_completion(self):
        # Only these transport mutations can change the next physical
        # completion. Local VALU/LDS events merely peek the same clock.
        self.finishes_at = (self.time + max(0., self.heads[0][0] - self.progress) * self.active_weight
                            if self.heads else float('inf'))

    def _push(self, issuer, amount):
        heapq.heappush(self.heads, (self.progress + amount, next(self.sequence), issuer))

    def enqueue(self, now, issuer, amount, value):
        if amount <= 0. or now < self.time or now > self.finishes_at:
            raise ValueError('Transport must admit positive work before its next completion')
        if self.heads:
            self.progress += (now - self.time) / self.active_weight
        else:
            self.progress = 0.  # no service credit across idle intervals
        self.time = now
        queue = self.clients.get(issuer)
        if queue is None:
            self.active_weight += 1 if self.weights is None else self.weights[issuer]
            self.clients[issuer] = deque(((amount, value),))
            self._push(issuer, amount)
        else:
            queue.append((amount, value))
        self._update_completion()

    def complete(self):
        self.time = self.finishes_at
        self.progress, _, issuer = heapq.heappop(self.heads)
        queue = self.clients[issuer]
        _, value = queue.popleft()
        if queue:
            self._push(issuer, queue[0][0])
        else:
            del self.clients[issuer]
            self.active_weight -= 1 if self.weights is None else self.weights[issuer]
        self._update_completion()
        return self.time, value
