"""Executable generalization contracts, including denominator attacks."""
import itertools
import unittest

from experiments import g05_competitive as g, g06_competitive as g06
from experiments import g07_competitive as g07, g08_generalization as h


class GeneralizationTests(unittest.TestCase):
    def test_frozen_corpus(self):
        self.assertEqual(h.CASES,h.corpus())
        self.assertNotEqual(h.CASES,h.corpus(h.GENERATOR_SEED+1))
        self.assertEqual(len(h.CASES),24)
        self.assertEqual(len(set(h.CASES.values())),24)
        previous=set(g.CASES.values())|set(g06.CASES.values())|set(g07.CASES.values())
        self.assertTrue(set(h.CASES.values()).isdisjoint(previous))
        for row in h.manifest()['cases']:
            self.assertEqual(row['packed_bits'],24)
            self.assertIn(row['width'],h.WIDTHS)
        self.assertEqual(h.PROFILE.bank_factory,g07.PROFILE.bank_factory)
        self.assertEqual(h.PROFILE.guarded_arms,g07.PROFILE.guarded_arms)
        self.assertEqual(h.PROFILE.cap,g07.PROFILE.cap)
        self.assertEqual(h.PROFILE.attempts,g07.PROFILE.attempts)
        self.assertTrue(set(h.PROFILE.train).isdisjoint(h.PROFILE.hold))
        for p in (g.G05,g06.PROFILE,g07.PROFILE):
            self.assertTrue(set(h.PROFILE.train+h.PROFILE.hold).isdisjoint(p.train+p.hold))
            self.assertTrue(set(h.PROFILE.vector_seeds).isdisjoint(p.vector_seeds))
            self.assertNotEqual(h.PROFILE.search_seed,p.search_seed)

    def test_banks_and_ablation(self):
        for case in h.CASES:
            base=g.circuit(case,h.PROFILE)
            for arm,guard in (('aether-hybrid','aether-hybrid-guard'),
                              ('aether-poly','aether-poly-guard')):
                with self.subTest(case=case,arm=arm):
                    bank,record=g.aether_bank(base,arm,h.PROFILE)
                    self.assertEqual((bank,record),g.aether_bank(base,guard,h.PROFILE))
                    self.assertLessEqual(len(bank),h.PROFILE.cap)
                    self.assertLessEqual(record['attempts'],h.PROFILE.attempts)
                    self.assertEqual(next(iter(bank)),g.digest_rtl(base.verilog()))
                    for c in bank.values():
                        self.assertEqual(c.inputs,base.inputs)
                        for values in itertools.product((0,1,base.mask),repeat=len(base.inputs)):
                            row=dict(zip(base.inputs,values))
                            self.assertEqual(c.evaluate(row),base.evaluate(row))

    def test_strata_no_missing_denominator_escape(self):
        empty=h.stratify([])
        self.assertEqual(empty['strata']['all']['expected'],48)
        primary='aether-poly-guard'
        rival='yosys-default'
        self.assertEqual(empty['strata']['all']['scores'][primary][rival]['missing'],48)
        self.assertEqual(empty['strata']['family/linear']['expected'],8)
        self.assertEqual(empty['strata']['width/12']['expected'],12)
        self.assertEqual(empty['paired_boards'][primary][rival],{'missing/missing':24})
        row={'case':'linear-0','board':g.BOARDS[0],
             'pairs':{a:{b:'equal' for b in h.ARMS if a!=b} for a in h.ARMS}}
        partial=h.stratify([row])
        score=partial['strata']['all']['scores'][primary][rival]
        self.assertEqual(score['missing'],47)
        self.assertEqual(score['equal'],1)
        self.assertEqual(sum(score.values()),48)
        self.assertEqual(partial['paired_boards'][primary][rival],
                         {'equal/missing':1,'missing/missing':23})
        with self.assertRaises(ValueError):
            h.stratify([row,row])
        with self.assertRaises(ValueError):
            h.stratify([{**row,'case':'not-declared'}])


if __name__=='__main__':
    unittest.main()
