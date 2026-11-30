import itertools
import unittest

from experiments import g05_competitive as g, g07_competitive as p, g09_wide as h
from experiments import g04_wordproof as word


class WideTests(unittest.TestCase):
    def test_domain_and_frozen_banks(self):
        self.assertEqual(len(h.WIDE),18)
        self.assertEqual(len(h.ROUTE),3)
        self.assertEqual(h.PROFILE.bank_factory,p.PROFILE.bank_factory)
        self.assertEqual(h.PROFILE.attempts,p.PROFILE.attempts)
        self.assertEqual(h.PROFILE.cap,p.PROFILE.cap)
        self.assertEqual(set(h.PROFILE.external),{'yosys-rtl'})
        for name in h.WIDE:
            c=h.circuit(name)
            self.assertEqual(len(c.inputs),4)
            self.assertEqual(c.width*len(c.inputs),4*c.width)
            self.assertIn(c.width,h.WIDTHS)
            self.assertGreater(c.width*len(c.inputs),24)
            for arm,guard in (('aether-hybrid','aether-hybrid-guard'),
                              ('aether-poly','aether-poly-guard')):
                bank,record=g.aether_bank(c,arm,h.PROFILE)
                self.assertEqual((bank,record),g.aether_bank(c,guard,h.PROFILE))
                self.assertLessEqual(len(bank),h.PROFILE.cap)
                self.assertLessEqual(record['attempts'],h.PROFILE.attempts)
                for b in bank.values():
                    for values in itertools.product((0,1,c.mask),repeat=len(c.inputs)):
                        row=dict(zip(c.inputs,values))
                        self.assertEqual(c.evaluate(row),b.evaluate(row))
        for name in h.ROUTE:
            c=h.circuit(name)
            self.assertEqual(c.width*len(c.inputs),32)
            self.assertEqual(c,g.circuit(name,h.ROUTE_PROFILE))

    def test_exact_alternate_query(self):
        export=(b'; yosys-smt2-module miter\n; yosys-smt2-output mismatch 1\n'
                b'(define-fun |miter_n mismatch| ((s |miter_s|)) Bool false)\n')
        query=h.alternate_query(export)
        self.assertTrue(query.startswith(export))
        self.assertIn(b'(assert (|miter_n mismatch| g04_state))',query)
        self.assertIn(b'(check-sat-using (then simplify solve-eqs bit-blast sat))',query)
        self.assertEqual(query.count(b'(assert '),1)
        self.assertNotEqual(query,word.query(export))
        with self.assertRaises(ValueError):
            h.alternate_query(b'wrong')

if __name__=='__main__':
    unittest.main()
