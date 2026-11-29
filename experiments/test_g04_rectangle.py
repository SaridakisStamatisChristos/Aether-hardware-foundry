"""Independent exhaustive small-width checks; no fake routing measurements."""
import itertools
import unittest

from experiments import g04_rectangle as g
from host import coevolution as co, evolution
from host.circuit import compile_expression
from host.ir import optimize, metrics


class RectangleTests(unittest.TestCase):
    def candidate(self,expr,width=3):
        c=optimize(compile_expression(expr,width))
        recipe=g.rectangle(c,c.output)
        self.assertIsNotNone(recipe)
        return c,evolution.mutate(c,c.output,recipe)

    def test_exact_rectangles(self):
        for expression,expected in [
            ('a*b+d*c+a*c+d*b',4),
            ('a*b+d*c+a*c+d*b+a*e+d*e',6),
            ('(a^1)*b+d*c+(a^1)*c+d*b',4),
            ('a*b+a*c+d*b+d*c',4),
            ('c*d+b*a+c*a+b*d',4),
        ]:
            with self.subTest(expression=expression):
                c,child=self.candidate(expression)
                self.assertEqual(metrics(c)['operation_counts']['*'],expected)
                self.assertEqual(metrics(child)['operation_counts']['*'],1)
                self.assertEqual(c.inputs,child.inputs)
                for values in itertools.product(range(8),repeat=len(c.inputs)):
                    row=dict(zip(c.inputs,values))
                    self.assertEqual(c.evaluate(row),child.evaluate(row))

    def test_incomplete_duplicate_and_nonadditive(self):
        for expression in (
            'a*b+a*c+d*b',                    # missing edge
            'a*b+a*c+d*b+d*c+a*b',            # duplicate occurrence
            '(a*b+a*c+d*b+d*c)+(a*b+a*c+d*b+d*c)', # shared DAG multiplicity
            'a*b+b*c+c*a+d*b',                # odd cycle
            'a*a+a*b+c*a+c*b',                # self loop
            'a*b+a*c+d*e+d*f',                # disconnected graph
            'a*b+a*c+a*d+a*e',                # already covered by simple factor
            '(a*b+a*c)^(d*b+d*c)',            # XOR is not addition
            'a*b+a*c+d*b-d*c',                # no signed rewrite
            'a*b+a*c+d*b+d*c+1',              # nonproduct summand
        ):
            with self.subTest(expression=expression):
                c=optimize(compile_expression(expression,6))
                self.assertIsNone(g.rectangle(c,c.output))

    def test_flatten_bound(self):
        expr='a*b+d*c+a*c+d*b'
        for _ in range(6):
            expr=f'({expr})+({expr})'
        # Avoid oversized source and exercise the shared-DAG expansion bound.
        c=optimize(compile_expression(expr,6))
        self.assertIsNone(g.rectangle(c,c.output))

    def test_fixed_campaigns(self):
        for name in g.CASES:
            p,mode=g.configuration(name)
            binding,base,core,residual,hole,incumbent=co.contract(p)
            self.assertEqual(binding['placement']['mode'],mode)
            q,bound=co.policy(g.POLICY,p)
            self.assertEqual(bound,12)
            banks=g.banks(core,incumbent,q)
            self.assertEqual(banks,g.banks(core,incumbent,q))
            self.assertEqual(banks['breadth_first'],co.candidate_bank(core,incumbent,q))
            candidates,lineage,attempts=banks['rectangle']
            self.assertGreater(len(candidates),1)
            self.assertLessEqual(attempts,q['search_budget'])
            self.assertLessEqual(len(candidates),q['candidate_cap'])
            self.assertTrue(any(metrics(c)['operation_counts'].get('*',0)==1
                                for c in candidates.values()))
            self.assertEqual(next(iter(candidates)),binding['incumbent'])


if __name__=='__main__':
    unittest.main()
