import itertools
import unittest
from dataclasses import replace

from experiments import g11_multi as m, g11_competitive as h
from host.circuit import compile_expression
from host import routed_evolution as r


class MultiTests(unittest.TestCase):
    def test_packing_order_and_duplicate_roots(self):
        circuits=m.compile_outputs(4,('a+b','a-b','a+b'))
        base=m.assemble(circuits,False)
        shared=m.assemble(circuits,True)
        self.assertEqual(shared.outputs[0],shared.outputs[2])
        self.assertLess(len(shared.nodes),len(base.nodes))
        self.assertEqual(shared.evaluate_tuple({'a':3,'b':5}),(8,14,8))
        self.assertEqual(shared.evaluate({'a':3,'b':5}),0x8e8)
        self.assertIn('output wire [11:0] result',shared.verilog())
        self.assertIn('output reg [11:0] result',h.kernel(shared))
        self.assertEqual(h.miter(base,shared).count(b'assign mismatch=(x!=y);'),1)
        self.assertIn(b'wire [11:0] x,y;',h.miter(base,shared))
        with self.assertRaises(ValueError):
            h.miter(base,m.assemble(circuits[:2],True))
        with self.assertRaises(ValueError):
            replace(shared,outputs=(0,999)).validate()

    def test_all_banks_and_lane_controls(self):
        for case in h.CASES:
            circuits,base=h.circuit(case)
            self.assertEqual(base.width*len(base.inputs),24)
            for mode in h.ARMS[4:]:
                bank,record=m.bank(circuits,mode)
                self.assertEqual((bank,record),m.bank(circuits,mode))
                self.assertLessEqual(len(bank),m.CAP)
                self.assertLessEqual(record['attempts'],m.ATTEMPTS)
                for c in bank.values():
                    self.assertEqual(h.interface(c),h.interface(base))
                    for values in itertools.product((0,1,base.mask),repeat=len(base.inputs)):
                        row=dict(zip(base.inputs,values))
                        expected=tuple(x.evaluate({k:row[k] for k in x.inputs}) for x in circuits)
                        self.assertEqual(c.evaluate_tuple(row),expected)
            for i in range(len(circuits)):
                wrong=h.wrong_output(case,i)
                row=dict.fromkeys(base.inputs,0)
                original=base.evaluate_tuple(row)
                actual=wrong.evaluate_tuple(row)
                self.assertEqual(actual,tuple((v+1)&base.mask if j==i else v
                                              for j,v in enumerate(original)))

    def test_wrapper_contract(self):
        _,base=h.circuit('matrix-rows')
        for board in h.g.BOARDS:
            common,identity=r.common_sources(base,board,kernel_factory=h.kernel,result_width=base.result_width)
            self.assertIn(b'wire [23:0] kernel_result;',common['kernel_serial_top.sv'])
            self.assertIn(b'wire [23:0] value;',h.kernel(base).encode())
            rows=r.vectors(base,17)
            fixture=r.fixture(base,rows,identity,board)
            self.assertIn(b'PASS expression UART',fixture)
            for row in rows:
                self.assertIn(f"64'h{row['expected']:x}".encode(),fixture)


if __name__=='__main__':
    unittest.main()
