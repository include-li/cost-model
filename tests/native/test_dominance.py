"""Independent dominator definition, including cycles and unreachable edges."""
import random
import unittest
from cost_model_mix.models.native.cfg import Block,dominance


def graph(successors):
    blocks=[Block(i,[],list(children),[]) for i,children in enumerate(successors)]
    for block in blocks:
        for child in block.successors:blocks[child].predecessors.append(block.id)
    return blocks


def reference(blocks):
    reached=set();stack=[0]
    while stack:
        node=stack.pop()
        if node in reached:continue
        reached.add(node);stack.extend(blocks[node].successors)
    result={node:({0} if node==0 else set(reached)) for node in reached}
    changed=True
    while changed:
        changed=False
        for node in sorted(reached-{0}):
            parents=[result[p] for p in blocks[node].predecessors if p in reached]
            value={node}|set.intersection(*parents)
            if value!=result[node]:result[node]=value;changed=True
    return result


class DominanceTests(unittest.TestCase):
    def check_graph(self,blocks):
        expected=reference(blocks);parents,enter,leave=dominance(blocks)
        self.assertEqual(set(parents),set(expected))
        for node,ancestors in expected.items():
            actual={node};parent=node
            while parent!=0:parent=parents[parent];actual.add(parent)
            self.assertEqual(actual,ancestors)
            for other in expected:
                self.assertEqual(enter[other]<=enter[node]<leave[other],other in ancestors)

    def test_small_cyclic_graphs_match_the_set_definition(self):
        rng=random.Random(64931)
        for size in (1,2,8,24):
            for _ in range(12):
                successors=[set([i+1]) if i+1<size else set() for i in range(size)]
                for _ in range(size*2):successors[rng.randrange(size)].add(rng.randrange(size))
                self.check_graph(graph(successors))

    def test_unreachable_predecessors_do_not_change_dominance(self):
        self.check_graph(graph([[1],[3],[1],[],[2]]))

    def test_long_straight_line_retains_only_immediate_parents(self):
        size=10000
        blocks=graph([[i+1] if i+1<size else [] for i in range(size)])
        parents,enter,leave=dominance(blocks)
        self.assertEqual(len(parents),size)
        self.assertTrue(all(parents[i]==i-1 for i in range(1,size)))
        self.assertEqual(leave[0],size)
        self.assertEqual(enter[size-1],size-1)
