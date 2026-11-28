"""Exact interval-width reduction and canonical signed-digit FIR lowering.

Only tree architectures are rewritten. The external numerical and cycle contract
is unchanged; register counts are structural, not post-mapping resource counts.
"""
from dataclasses import dataclass
from host.architecture import Architecture, decode


def bits(lo, hi, signed):
    if signed:
        return max(1, hi.bit_length()+1, (~lo).bit_length()+1)
    if lo < 0: raise ValueError('negative unsigned range')
    return max(1, hi.bit_length())


def digits(value):
    """Nonadjacent signed-digit representation, least significant digit first."""
    sign = -1 if value < 0 else 1
    n = abs(value); shift = 0; out = []
    while n:
        if n & 1:
            d = 2 - (n % 4)
            out.append((shift, sign*d)); n -= d
        n >>= 1; shift += 1
    return tuple(out)


def ranges(k):
    lo, hi = k.minimum, k.maximum
    if k.kind == 'dot':
        endpoints = (lo*lo, lo*hi, hi*hi)
        level = [(min(endpoints), max(endpoints))]*k.length
    elif k.kind == 'squares':
        level = [(0,max(lo*lo,hi*hi))]*k.length
    else:
        level = [(min(lo*c,hi*c),max(lo*c,hi*c)) for c in k.coefficients]
    levels = [tuple(level)]
    while len(level)>1:
        level=[(sum(x[0] for x in level[i:i+2]),sum(x[1] for x in level[i:i+2])) for i in range(0,len(level),2)]
        levels.append(tuple(level))
    return tuple(levels)


@dataclass(frozen=True)
class CompactTree(Architecture):
    def __post_init__(self):
        super().__post_init__()
        if self.family != 'tree': raise ValueError('compact implementation requires tree')

    @property
    def name(self): return 'compact_tree_'+str(self.lanes)

    @property
    def widths(self):
        return tuple(tuple(bits(lo,hi,self.kernel.signed) for lo,hi in level) for level in ranges(self.kernel))

    def metrics(self):
        m=super().metrics(); k=self.kernel; widths=self.widths
        m['register_bits']=sum(sum(level)+1 for level in widths)+k.result_width+1
        if k.kind=='fir':
            m['multiplier_slots']=0
            # Count explicit binary +/- in generated shift-add expression, including
            # subtraction from zero for a negative leading term.
            m['adder_slots']+=sum(len(ds)-int(bool(ds) and ds[0][1]>0) for ds in map(digits,k.coefficients))
        return m

    def verilog(self):
        k=self.kernel; w=k.width; ow=k.result_width; widths=self.widths
        sign=' signed' if k.signed else ''
        lines=['module generated_kernel(', '  input wire clk, rst, in_valid,', '  output wire in_ready,']
        lines += [f'  input wire [{w*k.length-1}:0] in_{p},' for p in k.ports]
        lines += [f'  output reg [{ow-1}:0] result,', '  output reg out_valid', ');', "  assign in_ready = 1'b1;"]
        for i,pw in enumerate(widths[0]):
            lines.append(f'  wire{sign} [{w-1}:0] x{i} = in_a[{i*w} +: {w}];')
            if k.kind=='fir':
                # Modular arithmetic at the exact product width: widen before shift;
                # all intermediate wraps cancel modulo 2**pw, final product fits.
                lines.append(f'  wire{sign} [{pw-1}:0] ext{i} = x{i};')
                expr=f"{pw}'d0"
                ds=digits(k.coefficients[i])
                for j,(s,d) in enumerate(ds):
                    term=f'(ext{i} << {s})'
                    if j==0 and d>0: expr=term
                    else: expr=f'({expr} {"+" if d>0 else "-"} {term})'
            else:
                if k.kind=='dot': lines.append(f'  wire{sign} [{w-1}:0] y{i} = in_b[{i*w} +: {w}];')
                expr=f'x{i} * '+(f'y{i}' if k.kind=='dot' else f'x{i}')
            lines.append(f'  wire{sign} [{pw-1}:0] term{i} = {expr};')
        for s,level in enumerate(widths):
            lines.append(f'  reg valid_{s};')
            for i,b in enumerate(level):
                lines.append(f'  reg{sign} [{b-1}:0] stage_{s}_{i};')
                if s:
                    # Explicitly extend both operands to target width before addition.
                    for j in range(2*i,min(2*i+2,len(widths[s-1]))):
                        lines.append(f'  wire{sign} [{b-1}:0] add_{s}_{j} = stage_{s-1}_{j};')
        last=len(widths)-1; final_width=widths[-1][0]
        shift='>>>' if k.signed else '>>'
        lines += [f'  wire{sign} [{final_width-1}:0] shifted = stage_{last}_0 {shift} {k.fraction};',
                  f'  wire{sign} [{ow-1}:0] final_result = shifted;', '  always @(posedge clk) begin', '    if (rst) begin', '      out_valid <= 0; result <= 0;']
        for s,level in enumerate(widths):
            lines += [f'      valid_{s} <= 0;']+[f'      stage_{s}_{i} <= 0;' for i in range(len(level))]
        lines += ['    end else begin','      valid_0 <= in_valid;']+[f'      stage_0_{i} <= term{i};' for i in range(k.length)]
        for s,level in enumerate(widths[1:],1):
            lines.append(f'      valid_{s} <= valid_{s-1};')
            for i in range(len(level)):
                expr=' + '.join(f'add_{s}_{j}' for j in range(2*i,min(2*i+2,len(widths[s-1]))))
                lines.append(f'      stage_{s}_{i} <= {expr};')
        lines += [f'      out_valid <= valid_{last};',f'      if (valid_{last}) result <= final_result;', '    end','  end','endmodule','']
        return '\n'.join(lines)

    def evaluate_bits(self, values):
        """Separate finite-width arithmetic model of the generated datapath."""
        k=self.kernel; inp=k.unpack(values); widths=self.widths
        def wrap(v,w): return decode(v & ((1<<w)-1),w,k.signed)
        level=[]
        for i,w in enumerate(widths[0]):
            x=inp['a'][i]
            if k.kind=='fir':
                v=0
                for s,d in digits(k.coefficients[i]): v=wrap(v+d*(wrap(x,w)<<s),w)
            else: v=x*(inp['b'][i] if k.kind=='dot' else x)
            level.append(wrap(v,w))
        for ws in widths[1:]: level=[wrap(sum(level[2*i:2*i+2]),w) for i,w in enumerate(ws)]
        return k.finish(level[0])
