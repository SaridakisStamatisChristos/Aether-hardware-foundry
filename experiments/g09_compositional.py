"""Exact congruence certificate for carry-split rewrites in generated RTL.

Only admits the canonical Circuit Verilog grammar, round-tripped byte for byte
including the top-level miter. No matching arbitrary Verilog text fragments.
Each recognized full-width local rewrite is justified by an exact SMT lemma;
the normalized DAGs must share the same root under a common interner.
"""
import re

from experiments import g05_competitive as g, g04_wordproof as word
from host import campaign, coevolution_replay as replay, routed_evolution as routed
from host.circuit import Circuit, Node, compile_expression
from host.ir import COMMUTATIVE, validate


class Unsupported(ValueError):
    """Source is outside the deliberately narrow compositional proof grammar."""


def parse_module(text,name):
    lines=text.splitlines()
    if len(lines)<4 or lines[-1]!='endmodule':
        raise Unsupported('module boundary')
    head=re.fullmatch(r'module '+name+r'\((.*)\);',lines[0])
    if not head:
        raise Unsupported('module header')
    ports=head[1].split(', ')
    output=re.fullmatch(r'output wire \[(\d+):0\] result',ports[-1])
    if not output:
        raise Unsupported('output port')
    width=int(output[1])+1
    inputs=[]
    for port in ports[:-1]:
        p=re.fullmatch(r'input wire \[(\d+):0\] in_([A-Za-z][A-Za-z0-9_]{0,31})',port)
        if not p or int(p[1])+1!=width:
            raise Unsupported('input port')
        inputs.append(p[2])
    nodes=[]
    for line in lines[1:-2]:
        match=re.fullmatch(r'  wire \[(\d+):0\] n(\d+) = (.*);',line)
        if not match or int(match[1])+1!=width or int(match[2])!=len(nodes):
            raise Unsupported('noncanonical wire')
        rhs=match[3]
        if (m:=re.fullmatch(r'in_([A-Za-z][A-Za-z0-9_]{0,31})',rhs)):
            node=Node('input',(m[1],))
        elif (m:=re.fullmatch(r"(\d+)'h([0-9a-f]+)",rhs)):
            if int(m[1])!=width:
                raise Unsupported('constant width')
            node=Node('const',(int(m[2],16),))
        elif (m:=re.fullmatch(r'~n(\d+)',rhs)):
            node=Node('~',(int(m[1]),))
        elif (m:=re.fullmatch(r'n(\d+) (<<|>>) (\d+)',rhs)):
            node=Node(m[2],(int(m[1]),int(m[3])))
        elif (m:=re.fullmatch(r'n(\d+) ([+*\-&|^]) n(\d+)',rhs)):
            node=Node(m[2],(int(m[1]),int(m[3])))
        else:
            raise Unsupported('unsupported expression')
        nodes.append(node)
    root=re.fullmatch(r'  assign result = n(\d+);',lines[-2])
    if not root:
        raise Unsupported('output assignment')
    try:
        c=validate(Circuit(width,tuple(inputs),tuple(nodes),int(root[1])))
    except ValueError as exc:
        raise Unsupported('invalid typed SSA') from exc
    if c.verilog()!=text.replace('module '+name+'(','module generated_circuit(',1):
        raise Unsupported('module byte roundtrip mismatch')
    return c


def parse_miter(source):
    try:
        text=source.decode('ascii')
    except UnicodeError as exc:
        raise Unsupported('non-ASCII source') from exc
    modules=re.findall(r'(?ms)^module (?:gold|gate)\(.*?^endmodule\n',text)
    if len(modules)!=2:
        raise Unsupported('miter modules')
    a=parse_module(modules[0],'gold')
    b=parse_module(modules[1],'gate')
    if (a.width,a.inputs)!=(b.width,b.inputs) or g.miter(a,b)!=source:
        raise Unsupported('whole-miter byte roundtrip mismatch')
    return a,b


class Interner:
    def __init__(self,width):
        self.width=width
        self.entries=[]
        self.ids={}

    def emit(self,op,args):
        if op in COMMUTATIVE:
            args=tuple(sorted(args))
        key=(op,tuple(args))
        if key not in self.ids:
            self.ids[key]=len(self.entries)
            self.entries.append(key)
        return self.ids[key]

    def carry(self,a,b):
        if self.width<2:
            return None
        for x,y in ((a,b),(b,a)):
            xo,xa=self.entries[x]
            sh,sa=self.entries[y]
            if xo!='^' or sh!='<<' or sa[1]!=1:
                continue
            an,aa=self.entries[sa[0]]
            if an=='&' and xa==aa:
                return xa
        return None

    def normalize(self,c,label):
        if c.width!=self.width:
            raise ValueError('width mismatch')
        mapping=[]
        rewrites=[]
        for i,node in enumerate(c.nodes):
            op=node.op
            if op in ('input','const'):
                args=node.args
            elif op in ('<<','>>'):
                args=(mapping[node.args[0]],node.args[1])
            else:
                args=tuple(mapping[j] for j in node.args)
            if op=='+' and (pair:=self.carry(*args)) is not None:
                # The carry identity is exact in Z/(2**width). Replacing a
                # subterm by an equal subterm is sound for every admitted op,
                # including multiplication, shifts and Boolean operators.
                rewrites.append({'side':label,'node':i,'xor_and_operands':pair,
                                 'rule':'carry-split-to-add'})
                args=pair
            mapping.append(self.emit(op,args))
        return mapping[c.output],rewrites


def certificate(source):
    try:
        a,b=parse_miter(source)
    except Unsupported:
        return None
    terms=Interner(a.width)
    x,left=terms.normalize(a,'gold')
    y,right=terms.normalize(b,'gate')
    if x!=y or not left+right:
        return None
    return {'width':a.width,'inputs':a.inputs,'root':x,
            'terms':terms.entries,'rewrites':left+right,
            'miter_sha256':routed.sha(source)}


def lemma(width,wrong=False):
    a=compile_expression('a+b',width)
    shift=0 if wrong else 1
    b=compile_expression(f'(a^b)+((a&b)<<{shift})',width)
    return g.miter(a,b)


def verify(record,source,folder,solver):
    replay.equal(record['schema'],'g09-carry-congruence/1')
    replay.artifact(folder/'miter.sv',source)
    cert=certificate(source)
    if cert is None:
        raise ValueError('no valid congruence certificate')
    replay.equal(record['certificate'],cert)
    w=cert['width']
    bad=record['negative_lemma']
    good=record['lemma']
    # Preserve and check the exact full-width lemma and negative control.
    if word.verify(bad,lemma(w,True),folder/'negative-lemma',solver) or bad['result']!='sat':
        raise ValueError('invalid negative lemma evidence')
    proved=word.verify(good,lemma(w),folder/'lemma',solver)
    replay.equal(record['result'],'unsat' if proved else good['result'])
    return proved


def prove(source,folder,solver,timeout):
    cert=certificate(source)
    if cert is None:
        return None
    folder.mkdir()
    (folder/'miter.sv').write_bytes(source)
    w=cert['width']
    bad=word.prove(lemma(w,True),folder/'negative-lemma',timeout,solver)
    if bad['result']!='sat':
        raise ValueError('carry negative control did not refute')
    good=word.prove(lemma(w),folder/'lemma',timeout,solver)
    # A SAT local lemma would contradict the algebraic rule; fail closed.
    if good['result']=='sat':
        raise ValueError('carry identity refuted')
    record={'schema':'g09-carry-congruence/1','certificate':cert,
            'negative_lemma':bad,'lemma':good,'result':good['result']}
    campaign.write_json(folder/'certificate.json',record)
    verify(record,source,folder,solver)
    return record
