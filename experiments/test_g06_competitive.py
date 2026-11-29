import itertools
import unittest

from experiments import g05_competitive as g, g06_competitive as h
from experiments import g05_exhaustive as ex


class FreshProfileTests(unittest.TestCase):
    def test_profile_and_disjoint_seeds(self):
        p=h.PROFILE
        self.assertEqual(len(p.cases),16)
        self.assertEqual(len(p.arms),6)
        self.assertTrue(set(p.cases.values()).isdisjoint(g.CASES.values()))
        self.assertTrue(set(p.train+p.hold).isdisjoint(g.TRAIN+g.HOLD))
        self.assertTrue(set(p.train).isdisjoint(p.hold))
        self.assertTrue(set(p.vector_seeds).isdisjoint(g.VECTOR_SEEDS))
        self.assertNotEqual(p.search_seed,g.SEARCH_SEED)
        self.assertEqual(p.cap,g.CAP)
        self.assertEqual(p.attempts,g.ATTEMPTS)
        self.assertEqual(p.exhaustive_first,('berkeley-abc','abc-resyn'))
        self.assertEqual(g.G05.exhaustive_first,())
        for case in p.cases:
            c=g.circuit(case,p)
            self.assertLessEqual(c.width*len(c.inputs),ex.MAX_BITS)
            self.assertIn(c.width,(4,6,8,12))

    def test_fresh_banks(self):
        for case in h.CASES:
            base=g.circuit(case,h.PROFILE)
            for arm in ('aether-bfs','aether-hybrid'):
                with self.subTest(case=case,arm=arm):
                    bank,record=g.aether_bank(base,arm,h.PROFILE)
                    self.assertEqual((bank,record),g.aether_bank(base,arm,h.PROFILE))
                    self.assertEqual(next(iter(bank)),g.digest_rtl(base.verilog()))
                    self.assertLessEqual(len(bank),h.PROFILE.cap)
                    self.assertLessEqual(record['attempts'],h.PROFILE.attempts)
                    for key,c in bank.items():
                        self.assertEqual(key,g.digest_rtl(c.verilog()))
                        self.assertEqual(c.inputs,base.inputs)
                        for values in itertools.product((0,1,base.mask),repeat=len(base.inputs)):
                            row=dict(zip(base.inputs,values))
                            self.assertEqual(c.evaluate(row),base.evaluate(row))

    def test_g05_defaults_unchanged(self):
        for case in g.CASES:
            base=g.circuit(case)
            for arm in ('aether-bfs','aether-hybrid'):
                self.assertEqual(g.aether_bank(base,arm),g.aether_bank(base,arm,g.G05))
        self.assertEqual(g.G05.arms,g.ARMS)
        self.assertEqual(g.G05.train,g.TRAIN)
        self.assertEqual(g.G05.hold,g.HOLD)


if __name__=='__main__':
    unittest.main()
