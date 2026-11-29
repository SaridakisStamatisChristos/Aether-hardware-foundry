"""Fast real-IR tests; no mocked FPGA performance."""
import itertools
import unittest

from experiments import g03_search as g
from host import coevolution as co, evolution, routed_evolution as routed
from host.circuit import compile_expression
from host.ir import optimize


class SearchTests(unittest.TestCase):
    def test_contracts_and_determinism(self):
        for case in g.CASES:
            p,mode=g.configuration(case)
            binding,base,core,residual,hole,incumbent=co.contract(p)
            self.assertEqual(binding['placement']['mode'],mode)
            q,bound=co.policy(g.POLICY,p)
            self.assertEqual(bound,12)
            a=g.banks(core,incumbent,q)
            self.assertEqual(a,g.banks(core,incumbent,q))
            self.assertEqual(a['breadth_first'],co.candidate_bank(core,incumbent,q))
            for candidates,lineage,attempts in a.values():
                for key in candidates:
                    visited=set()
                    while key is not None:
                        self.assertNotIn(key,visited)
                        visited.add(key)
                        key=lineage[key]['parent']
            train,hold=co.corpora(base,core,p,q)
            self.assertTrue(set(x['packed'] for x in co.projected(base,core,train)).isdisjoint(
                x['packed'] for x in co.projected(base,core,hold)))

    def test_exhaustive_small_width(self):
        for expression in ('a*13+b*13','a*b+a*c+a*7','(a^b)+(a&b)','(a+b)*(a+b)'):
            core=compile_expression(expression,4)
            for candidates,_,_ in g.banks(core,optimize(core),g.POLICY).values():
                for c in candidates.values():
                    for values in itertools.product(range(16),repeat=len(core.inputs)):
                        row=dict(zip(core.inputs,values))
                        self.assertEqual(c.evaluate(row),core.evaluate(row))

    def test_selection_never_promotes_failure(self):
        p,_=g.configuration('ice-known')
        def row(n,f):
            return {'qualified':True,'measurement':{'resources':{'ICESTORM_LC':
                {'used':n,'available':5280}},'min_fmax_mhz':f}}
        train={'base':row(700,30),'child':row(600,31)}
        self.assertEqual(g.decide(train,'base',p)['choice'],'child')
        self.assertEqual(g.verdict('child','base',train,p),'confirmed_improvement')
        self.assertEqual(g.verdict('child','base',{'base':row(700,30),'child':row(600,29)},p),
                         'no_confirmed_improvement')
        self.assertEqual(g.verdict('child','base',{'base':row(700,30),'child':{'qualified':False}},p),
                         'qualification_failed')
        self.assertEqual(g.decide({'base':train['base'],'child':{'qualified':False}},'base',p)['choice'],None)
        self.assertEqual(g.compare({'breadth_first':{'verdict':'no_confirmed_improvement','effective_choice':'base'},
                                   'best_first':{'verdict':'confirmed_improvement','effective_choice':'child'}},train),
                         'best_first_dominates')


if __name__=='__main__':
    unittest.main()
