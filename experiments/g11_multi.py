"""Experimental homogeneous multi-output typed SSA and shared extraction."""
from dataclasses import dataclass
from itertools import product
from host.circuit import Circuit, Node, compile_expression, OPS
from host.ir import COMMUTATIVE, refs, validate, optimize
from experiments import g10_egraph as eq

MAX_OUTPUTS=4
ATTEMPTS=48
CAP=4


@dataclass(frozen=True)
class Multi:
    width: int
    inputs: tuple
    nodes: tuple
    outputs: tuple

    @property
    def mask(self):
        return (1<<self.width)-1

    @property
    def result_width(self):
        return self.width*len(self.outputs)

    def validate(self):
        if not 2<=len(self.outputs)<=MAX_OUTPUTS or self.result_width>64:
            raise ValueError('invalid multi-output contract')
        for root in self.outputs:
            validate(Circuit(self.width,self.inputs,self.nodes,root))
        return self

    def evaluate_tuple(self,values):
        self.validate()
        if set(values)!=set(self.inputs) or any(type(v) is not int or not 0<=v<=self.mask for v in values.values()):
            raise ValueError('wrong inputs')
        out=[]
        fns={symbol:fn for symbol,fn in OPS.values()}
        for n in self.nodes:
            if n.op=='input':
                v=values[n.args[0]]
            elif n.op=='const':
                v=n.args[0]
            elif n.op=='~':
                v=~out[n.args[0]]
            elif n.op in ('<<','>>'):
                v=out[n.args[0]]<<n.args[1] if n.op=='<<' else out[n.args[0]]>>n.args[1]
            else:
                v=fns[n.op](out[n.args[0]],out[n.args[1]])
            out.append(v&self.mask)
        return tuple(out[i] for i in self.outputs)

    def evaluate(self,values):
        return sum(v<<(i*self.width) for i,v in enumerate(self.evaluate_tuple(values)))

    def verilog(self):
        self.validate()
        # Reuse the exact typed fixed-width wire emission of the single-root IR.
        raw=Circuit(self.width,self.inputs,self.nodes,self.outputs[0]).verilog()
        raw=raw.replace(f'output wire [{self.width-1}:0] result',
                        f'output wire [{self.result_width-1}:0] result',1)
        assignment='  assign result = {'+', '.join('n'+str(i) for i in reversed(self.outputs))+'};'
        return raw.replace(f'  assign result = n{self.outputs[0]};',assignment,1)


def assemble(circuits,shared):
    if not 2<=len(circuits)<=MAX_OUTPUTS:
        raise ValueError('wrong output count')
    width=circuits[0].width
    inputs=tuple(sorted({n for c in circuits for n in c.inputs}))
    nodes=[]; seen={}; outputs=[]
    for c in circuits:
        validate(c)
        if c.width!=width:
            raise ValueError('mixed lane widths')
        mapping=[]
        for n in c.nodes:
            args=tuple(mapping[j] for j in refs(n))
            if n.op in ('input','const'):
                args=n.args
            elif n.op in ('<<','>>'):
                args+=n.args[1:]
            if shared and n.op in COMMUTATIVE:
                args=tuple(sorted(args))
            node=Node(n.op,args)
            if not shared or node not in seen:
                if len(nodes)>=256:
                    raise ValueError('multi-output node budget')
                seen[node]=len(nodes)
                nodes.append(node)
            mapping.append(seen[node])
        outputs.append(mapping[c.output])
    return Multi(width,inputs,tuple(nodes),tuple(outputs)).validate()


def cost(c):
    depth=[]; area=0; count=0
    for n in c.nodes:
        children=refs(n)
        depth.append(1+max(depth[i] for i in children) if children else 0)
        if n.op not in ('input','const'):
            count+=1
            area+=0 if n.op in ('<<','>>') else c.width**2 if n.op=='*' else 2*c.width if n.op in ('+','-') else c.width
    return (area,max(depth[i] for i in c.outputs),count)


def alternatives(c,graph,root):
    options=[optimize(c)]
    for objective in ('area','depth','size'):
        witness=eq.extract(graph,root,objective)
        if witness is None:
            continue
        try:
            candidate=eq.lower(c,witness.tree)
        except eq.Limit:
            continue
        if candidate not in options:
            options.append(candidate)
    return options


def bank(circuits,mode):
    """Same 48 attempted rewrites per design, <=4 distinct RTL candidates.

    Independent saturation uses disjoint graphs and a deterministic budget
    split. Joint saturation uses one graph, all ordered roots, and one
    budget. Both evaluate the same bounded Cartesian extraction menu with
    shared DAG cost, so the ablation isolates shared saturation.
    """
    base=assemble(circuits,False)
    circuits=tuple(Circuit(c.width,base.inputs,c.nodes,c.output) for c in circuits)
    from experiments.g05_competitive import digest_rtl
    result={digest_rtl(base.verilog()):base}
    records=[]
    if mode=='shared-cse':
        candidate=assemble(tuple(optimize(c) for c in circuits),True)
        result.setdefault(digest_rtl(candidate.verilog()),candidate)
        return result,{'attempts':0,'lineage':{'mode':mode}}
    if mode=='joint-egraph':
        graph=eq.Graph(base.width)
        roots=[graph.import_circuit(c) for c in circuits]
        records.append(graph.saturate(ATTEMPTS))
        options=[alternatives(c,graph,root) for c,root in zip(circuits,roots)]
    elif mode=='independent-egraph':
        options=[]
        for i,c in enumerate(circuits):
            graph=eq.Graph(base.width)
            root=graph.import_circuit(c)
            limit=ATTEMPTS//len(circuits)+(i<ATTEMPTS%len(circuits))
            records.append(graph.saturate(limit))
            options.append(alternatives(c,graph,root))
    else:
        raise ValueError('unknown generator')
    # Preserve the union input contract even when a particular root loses
    # a dependency. Each original Circuit retains its own declared inputs.
    candidates={}
    evaluated=0
    for combo in product(*options):
        evaluated+=1
        try:
            candidate=assemble(combo,True)
        except ValueError:
            continue
        key=digest_rtl(candidate.verilog())
        candidates[key]=candidate
    assert evaluated<=4**MAX_OUTPUTS
    # Three objective orders, then fill remaining slots by area.
    for order in ((0,1,2),(1,0,2),(2,0,1),(0,1,2)):
        if len(result)>=CAP:
            break
        remaining=[k for k in candidates if k not in result]
        if remaining:
            key=min(remaining,key=lambda k:(tuple(cost(candidates[k])[i] for i in order),k))
            result[key]=candidates[key]
    attempts=sum(r['attempts'] for r in records)
    assert attempts<=ATTEMPTS and len(result)<=CAP
    return result,{'attempts':attempts,'lineage':{'mode':mode,'graphs':records,
            'extraction_combinations':evaluated,'unique_shared_dags':len(candidates),
            'costs':{k:cost(c) for k,c in result.items()}}}


def compile_outputs(width,expressions):
    return tuple(compile_expression(expr,width) for expr in expressions)
