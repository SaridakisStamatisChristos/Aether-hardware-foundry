"""Adversarial rewrite, congruence, extraction and bounded-search contracts."""
import itertools
import unittest

from experiments import g10_egraph as e, g10_competitive as h
from experiments import g05_competitive as g, g08_generalization as prior
from host.circuit import compile_expression
from host import foundry, evolution


def expression(p):
    if isinstance(p,str):
        return p
    op,*args=p
    if op=='const':
        return str(args[0])
    if op=='~':
        return '(~'+expression(args[0])+')'
    if op in ('<<','>>'):
        return '('+expression(args[0])+op+str(args[1])+')'
    return '('+expression(args[0])+op+expression(args[1])+')'


class EGraphTests(unittest.TestCase):
    def test_every_rule_exhaustive(self):
        # Independently evaluate both sides for every assignment, widths 1..4.
        for width in range(1,5):
            for name,lhs,rhs in e.rules(width):
                a=compile_expression(expression(lhs),width)
                b=compile_expression(expression(rhs),width)
                inputs=sorted(set(a.inputs)|set(b.inputs))
                for values in itertools.product(range(1<<width),repeat=len(inputs)):
                    row=dict(zip(inputs,values))
                    self.assertEqual(a.evaluate({k:row[k] for k in a.inputs}),
                                     b.evaluate({k:row[k] for k in b.inputs}),
                                     (width,name,row))

    def test_congruence_rebuild_and_cycle(self):
        graph=e.Graph(8)
        a=graph.add('input',('a',))
        b=graph.add('input',('b',))
        zero=graph.add('const',(0,))
        x=graph.add('+',(a,zero))
        lhs=graph.add('*',(x,b))
        rhs=graph.add('*',(a,b))
        self.assertNotEqual(graph.find(lhs),graph.find(rhs))
        graph.merge(a,x)
        graph.rebuild()
        self.assertEqual(graph.find(lhs),graph.find(rhs))
        witness=e.extract(graph,lhs,'area')
        self.assertIsNotNone(witness)
        self.assertEqual(witness.tree[0],'*')
        self.assertEqual(witness.size,3)

    def test_composed_absorption(self):
        base=compile_expression('((a&b)|(a&~b))^c',8)
        bank,report=e.bank(base,48,17,4)
        self.assertLessEqual(report['attempts'],48)
        self.assertTrue(any(evolution.cost(c)<evolution.cost(base) for c in bank.values()))
        for candidate in bank.values():
            foundry.differential(base,candidate,seed=31,samples=1024)

    def test_bounds_and_determinism(self):
        base=compile_expression('(a+b)*(a+c)',8)
        graph=e.Graph(8,node_limit=8,match_limit=100000)
        root=graph.import_circuit(base)
        r=graph.saturate(48)
        self.assertLessEqual(r['nodes'],8)
        self.assertIsNotNone(e.extract(graph,root,'size'))
        graph=e.Graph(8,match_limit=1)
        root=graph.import_circuit(base)
        r=graph.saturate(48)
        self.assertEqual(r['stop'],'matches')
        self.assertEqual(r['matches'],1)
        self.assertIsNotNone(e.extract(graph,root,'area'))
        self.assertEqual(e.bank(base,0,9,4),e.bank(base,0,9,4))
        self.assertEqual(e.bank(base,48,9,4),e.bank(base,48,9,4))

    def test_corpus_and_bank_ablation(self):
        self.assertEqual(len(h.GENERATED),12)
        self.assertEqual(len(h.DIRECTED),4)
        self.assertTrue(set(h.CASES.values()).isdisjoint(prior.CASES.values()))
        self.assertEqual(len(set(h.CASES.values())),16)
        for name in h.CASES:
            base=g.circuit(name,h.PROFILE)
            self.assertEqual(base.width*len(base.inputs),24)
            bank,report=g.aether_bank(base,'aether-egraph',h.PROFILE)
            self.assertEqual((bank,report),g.aether_bank(base,'aether-egraph-guard',h.PROFILE))
            self.assertLessEqual(len(bank),4)
            self.assertLessEqual(report['attempts'],48)
            self.assertEqual(next(iter(bank)),g.digest_rtl(base.verilog()))
            stats=report['lineage']['egraph']
            self.assertLessEqual(stats['nodes'],e.NODE_LIMIT)
            self.assertLessEqual(stats['matches'],e.MATCH_LIMIT)
            for key,candidate in bank.items():
                self.assertEqual(key,g.digest_rtl(candidate.verilog()))
                self.assertEqual(candidate.inputs,base.inputs)
                foundry.differential(base,candidate,seed=251,samples=128)


if __name__=='__main__':
    unittest.main()
