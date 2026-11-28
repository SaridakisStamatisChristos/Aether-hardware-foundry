"""Bounded unsigned bit-vector expression compiler. No execution of user Python."""
import ast
import operator
import random
from dataclasses import dataclass

OPS = {ast.Add: ('+',operator.add), ast.Sub: ('-',operator.sub), ast.Mult: ('*',operator.mul),
       ast.BitAnd: ('&',operator.and_), ast.BitOr: ('|',operator.or_), ast.BitXor: ('^',operator.xor)}

@dataclass(frozen=True)
class Node:
    op: str
    args: tuple

@dataclass(frozen=True)
class Circuit:
    width: int
    inputs: tuple
    nodes: tuple
    output: int

    @property
    def mask(self): return (1<<self.width)-1

    def evaluate(self, values):
        if set(values)!=set(self.inputs) or any(type(v) is not int or not 0<=v<=self.mask for v in values.values()):
            raise ValueError('input names or values invalid')
        out=[]
        fns={symbol:fn for symbol,fn in OPS.values()}
        for n in self.nodes:
            if n.op=='input': v=values[n.args[0]]
            elif n.op=='const': v=n.args[0]
            elif n.op=='~': v=~out[n.args[0]]
            elif n.op=='<<': v=out[n.args[0]]<<n.args[1]
            elif n.op=='>>': v=out[n.args[0]]>>n.args[1]
            else: v=fns[n.op](out[n.args[0]],out[n.args[1]])
            out.append(v&self.mask)
        return out[self.output]

    def verilog(self):
        w=self.width
        ports=[f'input wire [{w-1}:0] in_{name}' for name in self.inputs]+[f'output wire [{w-1}:0] result']
        lines=['module generated_circuit('+', '.join(ports)+');']
        for i,n in enumerate(self.nodes):
            if n.op=='input': expr='in_'+n.args[0]
            elif n.op=='const': expr=f"{w}'h{n.args[0]:x}"
            elif n.op=='~': expr=f'~n{n.args[0]}'
            elif n.op in ('<<','>>'): expr=f'n{n.args[0]} {n.op} {n.args[1]}'
            else: expr=f'n{n.args[0]} {n.op} n{n.args[1]}'
            lines.append(f'  wire [{w-1}:0] n{i} = {expr};')
        return '\n'.join(lines+[f'  assign result = n{self.output};','endmodule',''])

    def testbench(self, count=256, seed=20261128):
        if type(count) is not int or not 1<=count<=10000: raise ValueError('invalid vector count')
        rng=random.Random(seed); w=self.width
        lines=['`timescale 1ns/1ps','module tb_generated;']
        lines += [f'reg [{w-1}:0] in_{n};' for n in self.inputs]
        lines += [f'wire [{w-1}:0] result;', 'generated_circuit dut('+', '.join([f'.in_{n}(in_{n})' for n in self.inputs]+['.result(result)'])+');','initial begin']
        edge=[0,self.mask,1,self.mask>>1]
        for i in range(count):
            values={n:(edge[(i+j)%4] if i<4 else rng.getrandbits(w)) for j,n in enumerate(self.inputs)}
            lines += [f"  in_{n} = {w}'h{v:x};" for n,v in values.items()]
            lines.append(f"  #1; if (result !== {w}'h{self.evaluate(values):x}) $fatal(1, \"vector {i}\");")
        return '\n'.join(lines+[f'  $display("PASS {count} generated vectors"); $finish;','end','endmodule',''])


def compile_expression(source, width=16):
    if type(width) is not int or not 1<=width<=64: raise ValueError('width must be 1..64')
    if not isinstance(source,str) or not 1<=len(source)<=4096 or not source.isascii(): raise ValueError('invalid expression length or encoding')
    try: tree=ast.parse(source.strip(),mode='eval').body
    except (SyntaxError,RecursionError) as exc: raise ValueError('invalid expression') from exc
    nodes=[]; inputs=set(); seen={}; mask=(1<<width)-1
    def emit(node, depth=0):
        if depth>64: raise ValueError('expression too deep')
        def sub(n): return emit(n,depth+1)
        if isinstance(node,ast.Name):
            name=node.id
            if len(name)>32 or not name[0].isalpha() or not all(c.isalnum() or c=='_' for c in name): raise ValueError('invalid input name')
            inputs.add(name)
            if len(inputs)>16: raise ValueError('too many inputs')
            n=Node('input',(name,))
        elif isinstance(node,ast.Constant) and type(node.value) is int and 0<=node.value<=mask:
            n=Node('const',(node.value,))
        elif isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.Invert): n=Node('~',(sub(node.operand),))
        elif isinstance(node,ast.BinOp) and type(node.op) in OPS: n=Node(OPS[type(node.op)][0],(sub(node.left),sub(node.right)))
        elif isinstance(node,ast.BinOp) and isinstance(node.op,(ast.LShift,ast.RShift)):
            right=node.right
            if not isinstance(right,ast.Constant) or type(right.value) is not int or not 0<=right.value<width: raise ValueError('shift must be a constant in 0..width-1')
            n=Node('<<' if isinstance(node.op,ast.LShift) else '>>',(sub(node.left),right.value))
        else: raise ValueError('unsupported expression operation or constant')
        if n not in seen:
            if len(nodes)>=256: raise ValueError('too many circuit nodes')
            seen[n]=len(nodes); nodes.append(n)
        return seen[n]
    output=emit(tree)
    return Circuit(width,tuple(sorted(inputs)),tuple(nodes),output)


def main():
    import argparse
    from pathlib import Path
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('expression'); p.add_argument('--width',type=int,default=16); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--vectors',type=int,default=256)
    args=p.parse_args()
    c=compile_expression(args.expression,args.width)
    rtl,tb=c.verilog(),c.testbench(args.vectors)
    args.out.mkdir(parents=True,exist_ok=True)
    (args.out/'generated_circuit.sv').write_text(rtl,encoding='utf-8')
    (args.out/'tb_generated.sv').write_text(tb,encoding='utf-8')
    print(f'{len(c.nodes)} nodes, {len(c.inputs)} inputs, {c.width}-bit unsigned circuit; RTL not yet simulated')

if __name__=='__main__': main()
