import itertools
import unittest

from experiments import g05_competitive as g
from host import evolution
from host.circuit import compile_expression


class BenchmarkTests(unittest.TestCase):
    def test_banks(self):
        for case in g.CASES:
            base=g.circuit(case)
            for arm in ('aether-bfs','aether-hybrid'):
                bank,record=g.aether_bank(base,arm)
                self.assertEqual((bank,record),g.aether_bank(base,arm))
                self.assertEqual(next(iter(bank)),g.digest_rtl(base.verilog()))
                self.assertLessEqual(len(bank),g.CAP)
                self.assertLessEqual(record['attempts'],g.ATTEMPTS)
                for key,c in bank.items():
                    self.assertEqual(key,g.digest_rtl(c.verilog()))
                    self.assertEqual(c.inputs,base.inputs)
                    for values in itertools.product((0,1,base.mask),repeat=len(base.inputs)):
                        row=dict(zip(base.inputs,values))
                        self.assertEqual(c.evaluate(row),base.evaluate(row))

    def test_miter(self):
        base=g.circuit('rectangle')
        bank,_=g.aether_bank(base,'aether-hybrid')
        for c in bank.values():
            source=g.miter(base,c).decode()
            self.assertIn('module gold(',source)
            self.assertIn('module gate(',source)
            self.assertIn('assign mismatch=(x!=y)',source)
        with self.assertRaises(ValueError):
            g.renamed(base.verilog()+'\nmodule extra; endmodule','gate')
        with self.assertRaises(ValueError):
            g.miter(base,compile_expression('a+b',6))

    def test_no_holdout_selection(self):
        def row(n,f):
            return {'qualified':True,'measurement':{'resources':{'LC':{'used':n,'available':100}},
                    'min_fmax_mhz':f}}
        train={'base':row(10,20),'candidate':row(8,21)}
        self.assertEqual(g.choose({'keys':['base','candidate']},train,'base'),'candidate')
        train['candidate']={'qualified':False}
        self.assertIsNone(g.choose({'keys':['base','candidate']},train,'base'))
        self.assertEqual(g.relation(row(8,19),row(10,20)),'tradeoff')
        self.assertEqual(g.relation(row(8,21),row(10,20)),'win')
        self.assertEqual(g.relation(row(10,20),row(8,21)),'loss')
        self.assertEqual(g.relation(row(10,20),row(10,20)),'equal')
        self.assertEqual(g.relation(None,row(10,20)),'incomplete')

    def test_holdout_and_budget(self):
        self.assertTrue(set(g.TRAIN).isdisjoint(g.HOLD))
        self.assertEqual(len(g.CASES)*len(g.BOARDS),24)
        self.assertEqual(len(g.ARMS),5)


if __name__=='__main__':
    unittest.main()
