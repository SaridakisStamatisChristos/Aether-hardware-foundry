"""Actual typed-IR budget, lineage and equivalence checks."""
import itertools
import unittest
from unittest.mock import patch

from experiments import g04_rectangle as g04, g05_hybrid as g05
from host import coevolution as co, evolution
from host.circuit import compile_expression
from host.ir import optimize


class HybridTests(unittest.TestCase):
    def test_fixed_cases(self):
        for case in g05.CASES:
            p,mode=g05.configuration(case)
            binding,base,core,residual,hole,incumbent=co.contract(p)
            self.assertEqual(binding['placement']['mode'],mode)
            q,bound=co.policy(g05.POLICY,p)
            self.assertEqual(bound,12)
            a=g05.banks(core,incumbent,q)
            self.assertEqual(a,g05.banks(core,incumbent,q))
            self.assertEqual(a['breadth_first'],co.candidate_bank(core,incumbent,q))
            cs,ls,attempts=a['hybrid']
            direct=[k for k in cs if ls[k]['rule']=='rectangle_factor']
            self.assertEqual(len(direct),0 if case=='gowin-control' else 1)
            self.assertLessEqual(len(cs),4)
            self.assertLessEqual(attempts,48)
            tr,ho=co.corpora(base,core,p,q)
            self.assertTrue({v['packed'] for v in co.projected(base,core,tr)}.isdisjoint(
                v['packed'] for v in co.projected(base,core,ho)))

    def test_budget_accounting(self):
        core=compile_expression('a*b+d*c+a*c+d*b',3)
        incumbent=optimize(core)
        q=dict(g05.POLICY,search_budget=3)
        with patch.object(co,'candidate_bank',wraps=co.candidate_bank) as bfs:
            cs,ls,attempts=g05.hybrid_bank(core,incumbent,q)
            bfs.assert_not_called()
        self.assertEqual(attempts,3)
        self.assertEqual(len(cs),2)
        q=dict(q,search_budget=4)
        with patch.object(co,'candidate_bank',wraps=co.candidate_bank) as bfs:
            cs,ls,attempts=g05.hybrid_bank(core,incumbent,q)
            self.assertEqual(bfs.call_args.args[2]['search_budget'],1)
        self.assertLessEqual(attempts,4)
        for c in cs.values():
            for values in itertools.product(range(8),repeat=4):
                row=dict(zip(core.inputs,values))
                self.assertEqual(core.evaluate(row),c.evaluate(row))

    def test_control_no_match_and_exhaustion(self):
        core=compile_expression('a*b+a*c+a*3',3)
        incumbent=optimize(core)
        q=dict(g05.POLICY,search_budget=1)
        cs,ls,attempts=g05.hybrid_bank(core,incumbent,q)
        self.assertEqual(list(cs),[evolution.signature(incumbent)])
        self.assertEqual(attempts,1)
        self.assertEqual(ls[evolution.signature(incumbent)]['rule'],'incumbent')


if __name__=='__main__':
    unittest.main()
