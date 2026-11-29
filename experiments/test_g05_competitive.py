import itertools
import unittest
import copy
from pathlib import Path
import subprocess
import tempfile

from experiments import g05_competitive as g, g05_exhaustive as ex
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

    def test_exact_gate_checker(self):
        def gate(op,inputs,out):
            return {'type':op,'parameters':{},
                    'port_directions':{**{p:'input' for p in inputs},'Y':'output'},
                    'connections':{**{p:[b] for p,b in inputs.items()},'Y':[out]}}
        # Mismatch on exactly one of 2**24 input assignments: all bits high.
        # A sampled checker or incomplete high-word traversal would miss it.
        ports={'in_a':{'direction':'input','bits':list(range(2,26))},
               'mismatch':{'direction':'output','bits':[48]}}
        cells={}
        prev=2
        for i,b in enumerate(range(3,26),start=26):
            cells[str(i)]=gate('$_AND_',{'A':prev,'B':b},i)
            prev=i
        data={'modules':{'miter':{'ports':ports,'cells':cells}}}
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)
            def run(d,expected,rc):
                (p/'check.cpp').write_bytes(ex.generate(d,24,('a',)))
                subprocess.run(ex.COMPILE,cwd=p,check=True,capture_output=True)
                # Exercise the actual production proof launcher from outside cwd.
                self.assertNotEqual(Path.cwd(),p)
                stage=ex.execute_checker(p,30)
                self.assertEqual(stage['returncode'],rc)
                self.assertEqual(stage['status'],'pass' if rc==0 else 'fail')
                self.assertEqual((p/'enumerate.log').read_bytes(),expected)
                self.assertEqual(ex.outcome(stage,p,1<<24),
                                 'equivalent' if rc==0 else 'counterexample')
            run(data,b'FAIL mismatch at 16777215\n',1)
            good=copy.deepcopy(data)
            good['modules']['miter']['ports']['mismatch']['bits']=['0']
            run(good,b'PASS exhaustive 16777216\n',0)
            for mutation in ('unknown','undriven','duplicate','cycle','state','wrong-port'):
                bad=copy.deepcopy(data); mod=bad['modules']['miter']
                if mutation=='unknown':
                    mod['cells']['26']['connections']['A']=['x']
                elif mutation=='undriven':
                    mod['cells']['26']['connections']['A']=[9999]
                elif mutation=='duplicate':
                    mod['cells']['27']['connections']['Y']=[26]
                elif mutation=='cycle':
                    mod['cells']['26']['connections']['A']=[48]
                elif mutation=='state':
                    mod['cells']['26']['type']='$_DFF_P_'
                else:
                    mod['ports']['in_a']['direction']='output'
                with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                    ex.generate(bad,24,('a',))
        with self.assertRaises(ValueError):
            ex.generate(data,25,('a',))

    def test_checker_launcher_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)
            self.assertEqual(ex.execute_checker(p,1)['status'],'unavailable')
            (p/'check').write_text('#!/bin/sh\nexit 0\n')
            (p/'check').chmod(0o644)
            self.assertEqual(ex.execute_checker(p,1)['status'],'unavailable')
            (p/'check').chmod(0o755)
            stage=ex.execute_checker(p,1)
            self.assertEqual(stage['status'],'pass')
            # Exit zero alone does not establish a proof.
            with self.assertRaises(ValueError):
                ex.outcome(stage,p,1)
            (p/'check').unlink()
            (p/'check').symlink_to('/bin/true')
            self.assertEqual(ex.execute_checker(p,1)['status'],'unavailable')

    def test_all_gate_semantics(self):
        # Exhaust the small truth tables of every admitted primitive.
        import itertools
        for op,(pins,expr) in ex.OPS.items():
            n=len(pins)
            ports={'in_a':{'direction':'input','bits':list(range(2,2+n))},
                   'mismatch':{'direction':'output','bits':[9]}}
            cell={'type':op,'parameters':{},
                  'port_directions':{**{p:'input' for p in pins},'Y':'output'},
                  'connections':{**{p:[2+i] for i,p in enumerate(pins)},'Y':[9]}}
            data={'modules':{'miter':{'ports':ports,'cells':{'g':cell}}}}
            # Check every assignment separately via the generated all-input
            # checker with a constant mask on the output comparison.
            # The first mismatch is independently obtained from truth values.
            def truth(v):
                a=v[0]; b=v[1] if n>1 else 0
                return {'$_NOT_':not a,'$_BUF_':a,'$_AND_':a and b,
                        '$_OR_':a or b,'$_XOR_':a!=b,'$_XNOR_':a==b,
                        '$_NAND_':not(a and b),'$_NOR_':not(a or b),
                        '$_ANDNOT_':a and not b,'$_ORNOT_':a or not b,
                        '$_MUX_': b if n==3 and v[2] else a}[op]
            first=next(i for i in range(1<<n) if truth([(i>>j)&1 for j in range(n)]))
            with tempfile.TemporaryDirectory() as directory:
                p=Path(directory)
                (p/'check.cpp').write_bytes(ex.generate(data,n,('a',)))
                subprocess.run(ex.COMPILE,cwd=p,check=True,capture_output=True)
                r=subprocess.run(ex.EXEC,cwd=p,capture_output=True,timeout=30)
                self.assertEqual(r.returncode,1)
                self.assertEqual(r.stdout,f'FAIL mismatch at {first}\n'.encode())


if __name__=='__main__':
    unittest.main()
