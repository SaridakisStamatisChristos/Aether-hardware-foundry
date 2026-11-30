"""Bounded equality saturation over homogeneous unsigned modular SSA.

Hash-consing, union-find and congruence rebuilding retain equivalence
classes. Extraction uses finite acyclic witnesses, not recursive descent
through potentially cyclic classes. The e-graph is NOT the final proof gate.
"""
from dataclasses import dataclass
from host.circuit import Circuit, Node
from host.ir import COMMUTATIVE, optimize, validate
from host import evolution, foundry

NODE_LIMIT=1024
MATCH_LIMIT=100000
PASS_LIMIT=12
TREE_LIMIT=1024
DEPTH_LIMIT=64


def rules(width):
    a,b,c='a','b','c'
    zero=('const',0); one=('const',1); ones=('const',(1<<width)-1)
    r=[
        ('add-zero',('+',a,zero),a),
        ('sub-zero',('-',a,zero),a),
        ('sub-self',('-',a,a),zero),
        ('mul-one',('*',a,one),a),
        ('mul-zero',('*',a,zero),zero),
        ('add-cancel',('+',('-',a,b),b),a),
        ('sub-cancel',('-',('+',a,b),b),a),
        ('and-zero',('&',a,zero),zero),
        ('and-ones',('&',a,ones),a),
        ('or-zero',('|',a,zero),a),
        ('or-ones',('|',a,ones),ones),
        ('xor-zero',('^',a,zero),a),
        ('xor-self',('^',a,a),zero),
        ('and-idem',('&',a,a),a),
        ('or-idem',('|',a,a),a),
        ('not-not',('~',('~',a)),a),
        ('and-complement',('&',a,('~',a)),zero),
        ('or-complement',('|',a,('~',a)),ones),
        ('xor-complement',('^',a,('~',a)),ones),
        ('xor-cancel',('^',('^',a,b),b),a),
        ('absorb-and',('&',a,('|',a,b)),a),
        ('absorb-or',('|',a,('&',a,b)),a),
        ('xor-ones',('^',a,ones),('~',a)),
        ('and-xor-factor',('^',('&',a,b),('&',a,c)),('&',a,('^',b,c))),
        ('demorgan-and',('~',('&',a,b)),('|',('~',a),('~',b))),
        ('demorgan-or',('~',('|',a,b)),('&',('~',a),('~',b))),
        ('demorgan-and-reverse',('|',('~',a),('~',b)),('~',('&',a,b))),
        ('demorgan-or-reverse',('&',('~',a),('~',b)),('~',('|',a,b))),
        ('factor-add',('+',('*',a,b),('*',a,c)),('*',a,('+',b,c))),
        ('factor-sub',('-',('*',a,b),('*',a,c)),('*',a,('-',b,c))),
        ('factor-or',('|',('&',a,b),('&',a,c)),('&',a,('|',b,c))),
        ('factor-and',('&',('|',a,b),('|',a,c)),('|',a,('&',b,c))),
        ('factor-complement',('|',('&',a,b),('&',a,('~',b))),a),
        ('factor-complement-dual',('&',('|',a,b),('|',a,('~',b))),a),
        ('sub-assoc',('-',('-',a,b),c),('-',a,('+',b,c))),
        ('sub-add',('+',('-',a,b),c),('-',('+',a,c),b)),
    ]
    if width>1:
        r.extend([
            ('double',('+',a,a),('<<',a,1)),
            ('carry-split',('+',a,b),('+',('^',a,b),('<<',('&',a,b),1))),
        ])
    # Expansion is allowed only after reducing rewrites have been considered.
    for op in ('+','*','&','|','^'):
        r.append(('associate-'+op,(op,(op,a,b),c),(op,a,(op,b,c))))
    r.extend([
        ('distribute-add',('*',a,('+',b,c)),('+',('*',a,b),('*',a,c))),
        ('distribute-sub',('*',a,('-',b,c)),('-',('*',a,b),('*',a,c))),
        ('distribute-or',('&',a,('|',b,c)),('|',('&',a,b),('&',a,c))),
        ('distribute-and',('|',a,('&',b,c)),('&',('|',a,b),('|',a,c))),
        ('distribute-xor',('&',a,('^',b,c)),('^',('&',a,b),('&',a,c))),
    ])
    return tuple(r)


class Limit(Exception):
    pass


def child_count(op):
    return 0 if op in ('input','const') else 1 if op in ('~','<<','>>') else 2


class Graph:
    def __init__(self,width,node_limit=NODE_LIMIT,match_limit=MATCH_LIMIT):
        if not 1<=width<=64 or not 1<=node_limit<=NODE_LIMIT or not 1<=match_limit<=MATCH_LIMIT:
            raise ValueError('invalid egraph limits')
        self.width=width
        self.node_limit=node_limit
        self.match_limit=match_limit
        self.parents=[]
        self.entries=[]
        self.memo={}
        self.groups={}
        self.matches=0
        self.unions=0

    def find(self,i):
        while self.parents[i]!=i:
            self.parents[i]=self.parents[self.parents[i]]
            i=self.parents[i]
        return i

    def canonical(self,op,args):
        n=child_count(op)
        args=tuple(self.find(i) for i in args[:n])+tuple(args[n:])
        return (op,tuple(sorted(args)) if op in COMMUTATIVE else args)

    def add(self,op,args):
        key=self.canonical(op,args)
        if key in self.memo:
            return self.find(self.memo[key])
        if len(self.entries)>=self.node_limit:
            raise Limit('nodes')
        i=len(self.entries)
        self.entries.append(key)
        self.parents.append(i)
        self.memo[key]=i
        return i

    def merge(self,a,b):
        a,b=self.find(a),self.find(b)
        if a==b:
            return False
        lo,hi=sorted((a,b))
        self.parents[hi]=lo
        self.unions+=1
        return True

    def rebuild(self):
        # Close congruence to a fixed point before matching or extraction.
        while True:
            table={}
            changed=False
            for i,(op,args) in enumerate(self.entries):
                key=self.canonical(op,args)
                if key in table:
                    changed=self.merge(i,table[key]) or changed
                else:
                    table[key]=i
            if not changed:
                break
        self.memo={self.canonical(op,args):self.find(i)
                   for i,(op,args) in enumerate(self.entries)}
        groups={}
        for key,i in self.memo.items():
            groups.setdefault(self.find(i),[]).append(key)
        self.groups={i:tuple(sorted(nodes)) for i,nodes in sorted(groups.items())}

    def import_circuit(self,c):
        validate(c)
        if c.width!=self.width:
            raise ValueError('width mismatch')
        mapping=[]
        for node in c.nodes:
            n=child_count(node.op)
            args=tuple(mapping[i] for i in node.args[:n])+node.args[n:]
            mapping.append(self.add(node.op,args))
        self.rebuild()
        return self.find(mapping[c.output])

    def tick(self):
        if self.matches>=self.match_limit:
            raise Limit('matches')
        self.matches+=1

    def match(self,pattern,cls,env):
        self.tick()
        cls=self.find(cls)
        if isinstance(pattern,str):
            if pattern not in env:
                yield {**env,pattern:cls}
            elif self.find(env[pattern])==cls:
                yield env
            return
        op,*args=pattern
        n=child_count(op)
        for node_op,node_args in self.groups.get(cls,()):
            self.tick()
            if op!=node_op or tuple(args[n:])!=node_args[n:]:
                continue
            orders=[node_args[:n]]
            if op in COMMUTATIVE and node_args[0]!=node_args[1]:
                orders.append(node_args[:n][::-1])
            for children in orders:
                states=[env]
                for sub,child in zip(args[:n],children):
                    states=[e for state in states for e in self.match(sub,child,state)]
                    if not states:
                        break
                yield from states

    def lookup(self,pattern,env,create):
        if isinstance(pattern,str):
            return self.find(env[pattern])
        op,*args=pattern
        n=child_count(op)
        children=[]
        for sub in args[:n]:
            found=self.lookup(sub,env,create)
            if found is None:
                return None
            children.append(found)
        args=tuple(children)+tuple(args[n:])
        if create:
            return self.add(op,args)
        key=self.canonical(op,args)
        return self.find(self.memo[key]) if key in self.memo else None

    def saturate(self,budget):
        if type(budget) is not int or not 0<=budget<=512:
            raise ValueError('invalid rewrite budget')
        attempts=0
        trace=[]
        reason='fixed-point'
        passes=0
        try:
            for _ in range(PASS_LIMIT):
                passes+=1
                before=self.unions
                for name,lhs,rhs in rules(self.width):
                    # Snapshot current classes; restart class membership at
                    # each rule after any rebuild. Stale IDs canonicalize.
                    for cls in tuple(self.groups):
                        root=self.find(cls)
                        # Match before mutation; bindings remain valid
                        # through subsequent union-find canonicalization.
                        bindings=list(self.match(lhs,root,{}))
                        seen=set()
                        for env in bindings:
                            root=self.find(root)
                            env={k:self.find(v) for k,v in env.items()}
                            binding=tuple(sorted(env.items()))
                            if binding in seen:
                                continue
                            seen.add(binding)
                            other=self.lookup(rhs,env,False)
                            if other is not None and self.find(other)==root:
                                continue
                            if attempts>=budget:
                                raise Limit('attempts')
                            attempts+=1
                            target=self.lookup(rhs,env,True)
                            self.merge(root,target)
                            trace.append({'rule':name,'root':root,'target':target,'binding':binding})
                            self.rebuild()
                if self.unions==before:
                    break
            else:
                reason='passes'
        except Limit as exc:
            reason=str(exc)
        self.rebuild()
        return {'attempts':attempts,'matches':self.matches,'nodes':len(self.entries),
                'classes':len(self.groups),'unions':self.unions,'passes':passes,
                'stop':reason,'trace':trace}


@dataclass(frozen=True)
class Witness:
    tree: tuple
    area: int
    depth: int
    size: int


def rank(w,objective):
    if objective=='area':
        return (w.area,w.depth,w.size,w.tree)
    if objective=='depth':
        return (w.depth,w.area,w.size,w.tree)
    if objective=='size':
        return (w.size,w.area,w.depth,w.tree)
    raise ValueError('invalid extraction objective')


def extract(graph,root,objective):
    # Positive witness size; bounded finite trees only. No e-class cycle can
    # create a recursive Python object or an ungrounded extracted expression.
    best={}
    for _ in range(DEPTH_LIMIT+1):
        changed=False
        for cls,nodes in graph.groups.items():
            for op,args in nodes:
                n=child_count(op)
                children=[best.get(graph.find(a)) for a in args[:n]]
                if any(c is None for c in children):
                    continue
                size=1+sum(c.size for c in children)
                depth=(1+max(c.depth for c in children)) if children else 0
                if size>TREE_LIMIT or depth>DEPTH_LIMIT:
                    continue
                local=(0 if op in ('input','const','<<','>>') else
                       graph.width**2 if op=='*' else
                       2*graph.width if op in ('+','-') else graph.width)
                w=Witness((op,*(c.tree for c in children),*args[n:]),
                          local+sum(c.area for c in children),depth,size)
                if cls not in best or rank(w,objective)<rank(best[cls],objective):
                    best[cls]=w
                    changed=True
        if not changed:
            break
    return best.get(graph.find(root))


def lower(base,tree):
    nodes=[]
    seen={}
    def emit(t):
        op,*args=t
        n=child_count(op)
        node=Node(op,tuple(emit(a) for a in args[:n])+tuple(args[n:]))
        if node not in seen:
            if len(nodes)>=256:
                raise Limit('extracted SSA nodes')
            seen[node]=len(nodes)
            nodes.append(node)
        return seen[node]
    root=emit(tree)
    return optimize(Circuit(base.width,base.inputs,tuple(nodes),root))


def bank(base,budget,seed,cap):
    validate(base)
    if type(cap) is not int or not 1<=cap<=4:
        raise ValueError('invalid candidate cap')
    graph=Graph(base.width)
    root=graph.import_circuit(base)
    report=graph.saturate(budget)
    candidates={}
    from experiments.g05_competitive import digest_rtl
    candidates[digest_rtl(base.verilog())]=base
    extracted=[]
    for objective in ('area','depth','size'):
        witness=extract(graph,root,objective)
        if witness is None:
            continue
        try:
            candidate=lower(base,witness.tree)
        except Limit:
            continue
        foundry.differential(base,candidate,seed=seed,samples=128)
        key=digest_rtl(candidate.verilog())
        extracted.append({'objective':objective,'key':key,'tree_area':witness.area,
                          'tree_depth':witness.depth,'tree_size':witness.size,
                          'dag_cost':evolution.cost(candidate)})
        if len(candidates)<cap:
            candidates.setdefault(key,candidate)
    report['extracted']=extracted
    return candidates,{'attempts':report['attempts'],'lineage':{'egraph':report}}
