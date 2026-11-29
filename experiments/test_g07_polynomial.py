import itertools
import unittest

from experiments import g05_competitive as g, g07_competitive as h, g07_polynomial as p
from host.circuit import compile_expression
from host.ir import optimize
from host import evolution


class PolynomialTests(unittest.TestCase):
    def test_exact_small_domains(self):
        cases=['a*a+a*b+b*a+b*b','a*a+b*b-a*b-b*a',
               'a*b+a*b-a*c-a*c','(a^b)*(a^b)+(a^b)*c',
               '(a>>1)*b+(a>>1)*c','(a*b)<<1','a*a*a+a*a*b',
               'a*b-a*b','a*a+a*3+1','(a+b)*(a+b)']
        for w in (2,3,4):
            for expr in cases:
                base=compile_expression(expr,w)
                inc=optimize(base)
                polys=p.polynomials(inc)
                for i,poly in enumerate(polys):
                    if poly is None or inc.nodes[i].op not in ('+','-','*','<<'):
                        continue
                    recipes=[p.horner(poly,inc.mask),p.horner(poly,inc.mask,True),p.square(poly,inc.mask)]
                    for recipe in filter(lambda x:x is not None,recipes):
                        candidate=evolution.mutate(inc,i,recipe)
                        for values in itertools.product(range(1<<w),repeat=len(base.inputs)):
                            row=dict(zip(base.inputs,values))
                            self.assertEqual(candidate.evaluate(row),base.evaluate(row),(expr,w,i,recipe,row))

    def test_square_and_bounds(self):
        base=compile_expression('a*a+a*b+b*a+b*b',8)
        inc=optimize(base)
        recipe=p.square(p.polynomials(inc)[inc.output],inc.mask)
        self.assertIsNotNone(recipe)
        c=evolution.mutate(inc,inc.output,recipe)
        self.assertEqual(sum(n.op=='*' for n in c.nodes),1)
        high=optimize(compile_expression('a*a*a*a*a*a*a',8))
        self.assertIsNone(p.polynomials(high)[high.output])
        self.assertEqual(p.normalized([((0,),255),((0,),1)],255),{})
        with self.assertRaises(p.ExpansionLimit):
            p.normalized([((i,),1) for i in range(33)],255)

    def test_banks_and_ablation(self):
        for case in h.CASES:
            base=g.circuit(case,h.PROFILE)
            plain=g.aether_bank(base,'aether-hybrid',h.PROFILE)
            self.assertEqual(plain,g.aether_bank(base,'aether-hybrid-guard',h.PROFILE))
            a=g.aether_bank(base,'aether-poly',h.PROFILE)
            self.assertEqual(a,g.aether_bank(base,'aether-poly-guard',h.PROFILE))
            self.assertEqual(a,g.aether_bank(base,'aether-poly',h.PROFILE))
            self.assertLessEqual(len(a[0]),h.PROFILE.cap)
            self.assertLessEqual(a[1]['attempts'],h.PROFILE.attempts)
            self.assertEqual(next(iter(a[0])),g.digest_rtl(base.verilog()))
            self.assertLessEqual(base.width*len(base.inputs),24)

    def test_guard_does_not_consult_holdout(self):
        def row(n,f1,f2):
            return {'qualified':True,'measurement':{'resources':{'LC':{'used':n,'available':100}},
                    'min_fmax_mhz':min(f1,f2)},'trials':[
                    {'seed':419,'timing':{'fmax':{'clk':{'achieved':f1}}}},
                    {'seed':443,'timing':{'fmax':{'clk':{'achieved':f2}}}}]}
        train={'base':row(10,40,45),'small':row(8,40.1,46),
               'seed-loss':row(7,42,44),'robust':row(9,41,46)}
        arm={'keys':list(train)}
        self.assertEqual(g.choose(arm,train,'base'),'seed-loss')
        self.assertEqual(g.choose(arm,train,'base',True),'robust')
        train['robust']={'qualified':False}
        self.assertIsNone(g.choose(arm,train,'base',True))
        self.assertEqual(g.choose({'keys':['base','small']},train,'base',True),'base')


if __name__=='__main__':
    unittest.main()
