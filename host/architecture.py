"""Bounded reduction-kernel compiler and cycle-accurate architecture models.

All external operands/results are raw unsigned bit patterns. Signed decoding,
exact accumulation and arithmetic right shift precede optional output wrapping.
No output backpressure: consumers must sample every asserted out_valid.
"""
from dataclasses import dataclass


def decode(x, width, signed):
    return x - (1 << width) if signed and x & (1 << (width-1)) else x


@dataclass(frozen=True)
class Kernel:
    kind: str = 'dot'
    width: int = 8
    length: int = 8
    signed: bool = True
    fraction: int = 0
    output_width: int | None = None
    coefficients: tuple = ()

    def __post_init__(self):
        if self.kind not in ('dot', 'squares', 'fir'):
            raise ValueError('unsupported kernel')
        if type(self.width) is not int or not 1 <= self.width <= 32:
            raise ValueError('width must be 1..32')
        if type(self.length) is not int or not 1 <= self.length <= 64:
            raise ValueError('length must be 1..64')
        if type(self.signed) is not bool or type(self.fraction) is not int or not 0 <= self.fraction < self.width:
            raise ValueError('invalid signedness/fraction')
        if self.output_width is not None and (type(self.output_width) is not int or not 1 <= self.output_width <= self.acc_width):
            raise ValueError('output width must be 1..accumulator width')
        if type(self.coefficients) is not tuple or (self.kind != 'fir' and self.coefficients):
            raise ValueError('invalid coefficients')
        if self.kind == 'fir' and (len(self.coefficients) != self.length or any(type(x) is not int or not self.minimum <= x <= self.maximum for x in self.coefficients)):
            raise ValueError('FIR coefficients must be representable scaled integers')

    @property
    def acc_width(self): return 2*self.width + (self.length-1).bit_length()
    @property
    def result_width(self): return self.acc_width if self.output_width is None else self.output_width
    @property
    def mask(self): return (1 << self.width)-1
    @property
    def minimum(self): return -(1 << (self.width-1)) if self.signed else 0
    @property
    def maximum(self): return (1 << (self.width-1))-1 if self.signed else self.mask
    @property
    def ports(self): return ('a','b') if self.kind == 'dot' else ('a',)

    def unpack(self, values):
        if not isinstance(values, dict) or set(values) != set(self.ports) or any(type(v) is not int or not 0 <= v < 1 << (self.width*self.length) for v in values.values()):
            raise ValueError('invalid packed input')
        return {p: tuple(decode((values[p] >> (i*self.width)) & self.mask, self.width, self.signed) for i in range(self.length)) for p in self.ports}

    def pack(self, lanes):
        if not isinstance(lanes, dict) or set(lanes) != set(self.ports) or any(not isinstance(v,(list,tuple)) or len(v)!=self.length or any(type(x) is not int or not self.minimum <= x <= self.maximum for x in v) for v in lanes.values()):
            raise ValueError('invalid lane values')
        return {p: sum((x & self.mask) << (i*self.width) for i,x in enumerate(lanes[p])) for p in self.ports}

    def terms(self, values):
        v = self.unpack(values)
        rhs = v['b'] if self.kind == 'dot' else v['a'] if self.kind == 'squares' else self.coefficients
        return tuple(a*b for a,b in zip(v['a'],rhs))

    def finish(self, total):
        return (total >> self.fraction) & ((1 << self.result_width)-1)

    def evaluate(self, values): return self.finish(sum(self.terms(values)))


@dataclass(frozen=True)
class Architecture:
    kernel: Kernel
    family: str = 'folded'
    lanes: int = 1

    def __post_init__(self):
        if not isinstance(self.kernel, Kernel) or self.family not in ('folded','tree') or type(self.lanes) is not int or not 1 <= self.lanes <= self.kernel.length or (self.family == 'tree' and self.lanes != self.kernel.length):
            raise ValueError('invalid architecture')

    @property
    def groups(self): return (self.kernel.length+self.lanes-1)//self.lanes
    @property
    def depth(self): return (self.kernel.length-1).bit_length()
    @property
    def latency(self): return self.groups if self.family == 'folded' else self.depth+1
    @property
    def interval(self): return self.groups+1 if self.family == 'folded' else 1
    @property
    def name(self): return f'{self.family}_{self.lanes}'

    def metrics(self):
        k = self.kernel
        if self.family == 'folded':
            registers = (k.width*k.length*len(k.ports) + k.acc_width + max(1,(self.groups-1).bit_length()) + 1)
            adders = self.lanes # lane reduction + accumulator
        else:
            count, registers = k.length, 0
            while True:
                registers += count*k.acc_width+1
                if count == 1: break
                count = (count+1)//2
            adders = k.length-1
        return {'multiplier_slots':self.lanes,'adder_slots':adders,'register_bits':registers+k.result_width+1,
                'latency_cycles':self.latency,'initiation_interval':self.interval}

    def verilog(self):
        k = self.kernel; w=k.width; aw=k.acc_width; ow=k.result_width
        sign = ' signed' if k.signed else ''
        lines=['module generated_kernel(', '  input wire clk, rst, in_valid,', '  output wire in_ready,']
        lines += [f'  input wire [{w*k.length-1}:0] in_{p},' for p in k.ports]
        lines += [f'  output reg [{ow-1}:0] result,', '  output reg out_valid', ');']
        def operand(p, idx, stored=False):
            return f'{"hold" if stored else "in"}_{p}[{idx*w} +: {w}]'
        def rhs(idx, stored=False):
            if k.kind == 'fir': return f"{w}'h{k.coefficients[idx] & k.mask:x}"
            return operand('b' if k.kind=='dot' else 'a',idx,stored)
        def product(i, a, b):
            # Explicit signed operands, product width, then sign/zero extension.
            lines.extend([f'  wire{sign} [{w-1}:0] ma{i} = {a};', f'  wire{sign} [{w-1}:0] mb{i} = {b};',
                          f'  wire{sign} [{2*w-1}:0] mp{i} = ma{i} * mb{i};',f'  wire{sign} [{aw-1}:0] term{i} = mp{i};'])
        def shifted(src): return f'$signed({src}) >>> {k.fraction}' if k.signed else f'{src} >> {k.fraction}'
        if self.family == 'folded':
            g=self.groups; gw=max(1,(g-1).bit_length())
            lines += [f'  reg [{w*k.length-1}:0] hold_{p};' for p in k.ports]
            lines += [f'  reg [{gw-1}:0] group_index;', '  reg busy;',f'  reg{sign} [{aw-1}:0] acc;', '  assign in_ready = !busy;']
            for i in range(self.lanes):
                lines += [f'  reg [{w-1}:0] la{i}, lb{i};', '  always @* begin', f"    la{i} = {w}'d0; lb{i} = {w}'d0;", '    case (group_index)']
                for j in range(g):
                    idx=j*self.lanes+i
                    if idx<k.length: lines.append(f"      {gw}'d{j}: begin la{i} = {operand('a',idx,True)}; lb{i} = {rhs(idx,True)}; end")
                lines += ['      default: begin end','    endcase','  end']
                product(i,f'la{i}',f'lb{i}')
            # A balanced tree for each chunk, with explicit fixed-width wires.
            level=[f'term{i}' for i in range(self.lanes)]; stage=0
            while len(level)>1:
                nxt=[]
                for i in range(0,len(level),2):
                    if i+1==len(level): nxt.append(level[i]); continue
                    name=f'chunk_{stage}_{i//2}'; lines.append(f'  wire{sign} [{aw-1}:0] {name} = {level[i]} + {level[i+1]};'); nxt.append(name)
                level=nxt; stage+=1
            lines += [f'  wire{sign} [{aw-1}:0] total = acc + {level[0]};', '  always @(posedge clk) begin', '    if (rst) begin', "      busy <= 0; group_index <= 0; acc <= 0; result <= 0; out_valid <= 0;"]
            lines += [f'      hold_{p} <= 0;' for p in k.ports]
            lines += ['    end else begin','      out_valid <= 0;', '      if (busy) begin', f"        if (group_index == {gw}'d{g-1}) begin",f'          result <= {shifted("total")}; out_valid <= 1; busy <= 0;', '        end else begin', "          group_index <= group_index + 1'b1; acc <= total;", '        end', '      end else if (in_valid) begin', '        busy <= 1; group_index <= 0; acc <= 0;']
            lines += [f'        hold_{p} <= in_{p};' for p in k.ports]
            lines += ['      end','    end','  end']
        else:
            for i in range(k.length): product(i,operand('a',i),rhs(i))
            counts=[k.length]
            while counts[-1]>1: counts.append((counts[-1]+1)//2)
            lines += ['  assign in_ready = 1\'b1;']
            for s,count in enumerate(counts):
                lines += [f'  reg valid_{s};']+[f'  reg{sign} [{aw-1}:0] stage_{s}_{i};' for i in range(count)]
            lines += ['  always @(posedge clk) begin','    if (rst) begin','      out_valid <= 0; result <= 0;']
            for s,count in enumerate(counts): lines += [f'      valid_{s} <= 0;']+[f'      stage_{s}_{i} <= 0;' for i in range(count)]
            lines += ['    end else begin','      valid_0 <= in_valid;']+[f'      stage_0_{i} <= term{i};' for i in range(k.length)]
            for s,count in enumerate(counts[1:],1):
                lines += [f'      valid_{s} <= valid_{s-1};']
                for i in range(count):
                    expr=f'stage_{s-1}_{i*2}'
                    if i*2+1<counts[s-1]: expr+=f' + stage_{s-1}_{i*2+1}'
                    lines.append(f'      stage_{s}_{i} <= {expr};')
            lines += [f'      out_valid <= valid_{len(counts)-1};',f'      if (valid_{len(counts)-1}) result <= {shifted(f"stage_{len(counts)-1}_0")};','    end','  end']
        return '\n'.join(lines+['endmodule',''])


class Machine:
    """Independent stage-level software model, step represents a rising edge."""
    def __init__(self, architecture):
        self.a=architecture; self.reset()

    def reset(self):
        self.pending=None; self.group=0; self.acc=0
        self.stages=[None]*(self.a.depth+1); self.result=0; self.out_valid=False

    @property
    def ready(self): return self.a.family=='tree' or self.pending is None

    def step(self, valid=False, values=None, reset=False):
        if reset:
            self.reset(); return False, self.result
        k=self.a.kernel; self.out_valid=False
        if self.a.family=='folded':
            if self.pending is not None:
                start=self.group*self.a.lanes
                self.acc+=sum(self.pending[start:start+self.a.lanes]); self.group+=1
                if self.group==self.a.groups:
                    self.result=k.finish(self.acc); self.out_valid=True; self.pending=None
            elif valid:
                self.pending=k.terms(values); self.group=0; self.acc=0
        else:
            last=self.stages[-1]
            if last is not None: self.result=k.finish(last[0]); self.out_valid=True
            next_stages=[k.terms(values) if valid else None]
            for v in self.stages[:-1]:
                next_stages.append(None if v is None else tuple(sum(v[i:i+2]) for i in range(0,len(v),2)))
            self.stages=next_stages
        return self.out_valid,self.result


def candidates(kernel):
    return tuple(Architecture(kernel,'folded',i) for i in range(1,kernel.length+1))+(Architecture(kernel,'tree',kernel.length),)


def pareto(architectures):
    """Minimize structural metrics; no claim about physical area or Fmax."""
    rows=[(a,tuple(a.metrics().values())) for a in architectures]
    return tuple(a for a,x in rows if not any(all(b<=c for b,c in zip(y,x)) and any(b<c for b,c in zip(y,x)) for _,y in rows))
