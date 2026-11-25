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
