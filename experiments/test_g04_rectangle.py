"""Independent exhaustive small-width checks; no fake routing measurements."""
import itertools
import unittest
from pathlib import Path
import tempfile

from experiments import g04_rectangle as g, g04_wordproof as wordproof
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

    def test_wordproof_query_and_fail_closed(self):
        exported=(b'; yosys-smt2-module miter\n; yosys-smt2-output mismatch 1\n'
                  b'(declare-sort |miter_s| 0)\n'
                  b'(define-fun |miter_n mismatch| ((state |miter_s|)) Bool false)\n')
        formula=wordproof.query(exported)
        self.assertEqual(formula,exported+wordproof.QUERY)
        self.assertIn(b'(assert (|miter_n mismatch| g04_state))',formula)
        self.assertNotIn(b'(assert (not',formula)
        for malformed in (b'',exported.replace(b'mismatch 1',b'mismatch 2'),
                          exported.replace(b'define-fun',b'declare-fun')):
            with self.assertRaises(ValueError):
                wordproof.query(malformed)
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            stage={'status':'pass','returncode':0,'argv':wordproof.SOLVE,'log':'solver.log'}
            for output in (b'unsat\n',b'sat\n',b'unknown\n'):
                (folder/'solver.log').write_bytes(output)
                self.assertEqual(wordproof.result(stage,folder),output.strip().decode())
            for output in (b'',b'error\nunsat\n',b'sat\nunsat\n'):
                (folder/'solver.log').write_bytes(output)
                with self.assertRaises(ValueError):
                    wordproof.result(stage,folder)
            self.assertEqual(wordproof.result(dict(stage,status='timeout'),folder),'timeout')
            source=b'actual miter'
            (folder/'miter.sv').write_bytes(source)
            (folder/'elaborated.smt2').write_bytes(exported)
            (folder/'proof.smt2').write_bytes(formula)
            (folder/'export.log').write_text('export completed')
            (folder/'solver.log').write_text('unsat\n')
            from host import routed_evolution as routed
            identity={'version':'fixture'}
            proof={'schema':'g04-word-proof/1','miter_sha256':routed.sha(source),
                   'elaboration_sha256':routed.sha(exported),'query_sha256':routed.sha(formula),
                   'solver_identity':identity,'export':{'status':'pass','argv':wordproof.EXPORT,
                       'returncode':0,'log':'export.log'},'solver':stage,'result':'unsat'}
            self.assertTrue(wordproof.verify(proof,source,folder,identity))
            (folder/'proof.smt2').write_bytes(formula+b'\n')
            with self.assertRaises(ValueError):
                wordproof.verify(proof,source,folder,identity)
            (folder/'proof.smt2').write_bytes(formula)
            (folder/'solver.log').write_text('sat\n')
            with self.assertRaises(ValueError):
                wordproof.verify(proof,source,folder,identity)
            proof['result']='sat'
            self.assertFalse(wordproof.verify(proof,source,folder,identity))


if __name__=='__main__':
    unittest.main()
