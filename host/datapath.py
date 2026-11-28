"""Output-observable modular reduction trees with zero pruning and width ordering."""
from dataclasses import dataclass
from functools import cached_property
from host.architecture import Architecture, decode
from host.precision import CompactTree, bits, digits, ranges


@dataclass(frozen=True)
class Node:
    lo: int
    hi: int
    children: tuple


@dataclass(frozen=True)
class DatapathTree(CompactTree):
    order: str = 'source'

    def __post_init__(self):
        super().__post_init__()
        if self.order not in ('source', 'width'):
            raise ValueError('invalid datapath order')

    @property
    def name(self):
        return f'datapath_{self.order}_{self.lanes}'

    @property
    def modulus_width(self):
        k = self.kernel
        return min(k.acc_width, k.fraction + k.result_width)

    def node_width(self, node):
        if node.lo == node.hi == 0: return 1
        return min(self.modulus_width, bits(node.lo, node.hi, self.kernel.signed))

    @cached_property
    def layout(self):
        # A leaf records the original lane; internal nodes index the prior level.
        first = tuple(Node(lo, hi, (i,)) for i,(lo,hi) in enumerate(ranges(self.kernel)[0]) if lo or hi)
        if not first:
            first = (Node(0,0,(0,)),)
        levels = [first]
        # Preserve the original depth even for sparse kernels. A singleton is
        # forwarded through any remaining stages, keeping the public schedule.
        for _ in range(self.depth):
            prev = levels[-1]
            order = list(range(len(prev)))
            if self.order == 'width':
                order.sort(key=lambda i:(self.node_width(prev[i]),i))
            groups = [tuple(order[i:i+2]) for i in range(0,len(order),2)]
            levels.append(tuple(Node(sum(prev[i].lo for i in g),sum(prev[i].hi for i in g),g) for g in groups))
        return tuple(levels)

    @property
    def widths(self):
        return tuple(tuple(self.node_width(n) for n in level) for level in self.layout)

    def metrics(self):
        k = self.kernel
        m = Architecture.metrics(self)
        leaves = self.layout[0]
        m['register_bits'] = sum(sum(level)+1 for level in self.widths)+k.result_width+1
        m['adder_slots'] = sum(len(n.children)-1 for level in self.layout[1:] for n in level)
        m['multiplier_slots'] = sum(bool(n.lo or n.hi) for n in leaves) if k.kind!='fir' else 0
        if k.kind == 'fir':
            m['adder_slots'] += sum(len(ds)-int(bool(ds) and ds[0][1]>0) for ds in (digits(k.coefficients[n.children[0]]) for n in leaves))
        return m

    def evaluate_bits(self, values):
        k = self.kernel
        terms = k.terms(values)
        def wrap(v, n):
            w = self.node_width(n)
            return decode(v & ((1<<w)-1),w,k.signed)
        level = [wrap(terms[n.children[0]],n) for n in self.layout[0]]
        for nodes in self.layout[1:]:
            level = [wrap(sum(level[j] for j in n.children),n) for n in nodes]
        return k.finish(level[0])

    def verilog(self):
        k = self.kernel; w = k.width; ow = k.result_width
        sign = ' signed' if k.signed else ''
        lines = ['module generated_kernel(', '  input wire clk, rst, in_valid,', '  output wire in_ready,']
        lines += [f'  input wire [{w*k.length-1}:0] in_{p},' for p in k.ports]
        lines += [f'  output reg [{ow-1}:0] result,','  output reg out_valid',');',"  assign in_ready = 1'b1;"]
        for i,n in enumerate(self.layout[0]):
            lane = n.children[0]; pw = self.node_width(n)
            if not (n.lo or n.hi):
                expr = f"{pw}'d0"
            else:
                lines.append(f'  wire{sign} [{w-1}:0] x{i} = in_a[{lane*w} +: {w}];')
                if k.kind == 'fir':
                    lines.append(f'  wire{sign} [{pw-1}:0] ext{i} = x{i};')
                    expr = f"{pw}'d0"
                    for j,(s,d) in enumerate(digits(k.coefficients[lane])):
                        term = f'(ext{i} << {s})'
                        expr = term if j==0 and d>0 else f'({expr} {"+" if d>0 else "-"} {term})'
                else:
                    if k.kind == 'dot':
                        lines.append(f'  wire{sign} [{w-1}:0] y{i} = in_b[{lane*w} +: {w}];')
                    expr = f'x{i} * '+(f'y{i}' if k.kind=='dot' else f'x{i}')
            lines.append(f'  wire{sign} [{pw-1}:0] term{i} = {expr};')
        for s,level in enumerate(self.layout):
            lines.append(f'  reg valid_{s};')
            for i,n in enumerate(level):
                b = self.node_width(n)
                lines.append(f'  reg{sign} [{b-1}:0] stage_{s}_{i};')
                if s:
                    for j in n.children:
                        lines.append(f'  wire{sign} [{b-1}:0] add_{s}_{i}_{j} = stage_{s-1}_{j};')
        last = self.depth; final_width = self.widths[-1][0]
        shift = '>>>' if k.signed else '>>'
        lines += [f'  wire{sign} [{final_width-1}:0] shifted = stage_{last}_0 {shift} {k.fraction};',
                  f'  wire{sign} [{ow-1}:0] final_result = shifted;',
                  '  always @(posedge clk) begin','    if (rst) begin','      out_valid <= 0; result <= 0;']
        # Payload registers are unobservable while valid=0. Flush control and
        # the visible output on reset, but do not reset internal data registers.
        for s in range(last+1): lines.append(f'      valid_{s} <= 0;')
        lines += ['    end else begin','      valid_0 <= in_valid;']
        lines += [f'      stage_0_{i} <= term{i};' for i in range(len(self.layout[0]))]
        for s,level in enumerate(self.layout[1:],1):
            lines.append(f'      valid_{s} <= valid_{s-1};')
            for i,n in enumerate(level):
                expr = ' + '.join(f'add_{s}_{i}_{j}' for j in n.children)
                lines.append(f'      stage_{s}_{i} <= {expr};')
        lines += [f'      out_valid <= valid_{last};',f'      if (valid_{last}) result <= final_result;',
                  '    end','  end','endmodule','']
        return '\n'.join(lines)


def equivalence_sources(a):
    """Full-width independent RTL reference and transaction-aligned SAT miter."""
    k = a.kernel; w = k.width*k.length; ow = k.result_width
    reference = Architecture(k,'tree',k.length).verilog().replace('module generated_kernel(', 'module reference_kernel(',1)
    ports = ', '.join(f'input wire [{w-1}:0] in_{p}' for p in k.ports)
    common = ', '.join(['.clk(clk)', '.rst(rst)', '.in_valid(in_valid)']+[f'.in_{p}(in_{p})' for p in k.ports])
    miter = f"""module equivalence(input wire clk, rst, in_valid, {ports}, output wire same);
 wire ready_a, ready_b, valid_a, valid_b;
 wire [{ow-1}:0] result_a,result_b;
 generated_kernel candidate({common}, .in_ready(ready_a), .out_valid(valid_a), .result(result_a));
 reference_kernel oracle({common}, .in_ready(ready_b), .out_valid(valid_b), .result(result_b));
 assign same = (ready_a==ready_b) && (valid_a==valid_b) && (result_a==result_b);
endmodule
"""
    return {'reference_kernel.sv': reference.encode(), 'equivalence.sv': miter.encode()}


def equivalence_command(a):
    # SAT step 1 asserts reset; state before the reset edge is not observable.
    # All later inputs (including reset) remain unconstrained.
    steps = 2*a.latency+4
    return ['yosys','-p',f'read_verilog -sv kernel.sv reference_kernel.sv equivalence.sv; hierarchy -check -top equivalence; proc; flatten; opt; sat -seq {steps} -set-at 1 rst 1 -prove-skip 1 -prove same 1 -verify']
