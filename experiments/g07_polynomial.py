"""Bounded modular polynomial rewriting, experimental only.

An atom is the original SSA node of an input or a non-ring operation.
Expansion uses coefficients modulo 2**width, never integer division or
a right-shift identity. Repeated terms and DAG paths retain multiplicity.
"""
from collections import Counter

from host import evolution, foundry, coevolution as co
from host.ir import validate, optimize

MAX_TERMS=32
MAX_DEGREE=6
MAX_PRODUCTS=1024
MAX_SITES=12


class ExpansionLimit(ValueError):
    pass


def normalized(items,mask):
    result={}
    for monomial,coefficient in items:
        if len(monomial)>MAX_DEGREE:
            raise ExpansionLimit('degree')
        result[monomial]=(result.get(monomial,0)+coefficient)&mask
        if not result[monomial]:
            del result[monomial]
        if len(result)>MAX_TERMS:
            raise ExpansionLimit('terms')
    return result


def polynomials(c):
    validate(c)
    rows=[]
    for i,n in enumerate(c.nodes):
        try:
            if n.op=='const':
                p={():n.args[0]} if n.args[0] else {}
            elif n.op in ('+','-','*','<<'):
                a=rows[n.args[0]]
                b=None if n.op=='<<' else rows[n.args[1]]
                if a is None or (n.op!='<<' and b is None):
                    raise ExpansionLimit('unexpanded child')
                if n.op in ('+','-'):
                    sign=1 if n.op=='+' else -1
                    p=normalized((*a.items(),*((m,sign*k) for m,k in b.items())),c.mask)
                elif n.op=='<<':
                    p=normalized(((m,k<<n.args[1]) for m,k in a.items()),c.mask)
                else:
                    if len(a)*len(b)>MAX_PRODUCTS:
                        raise ExpansionLimit('products')
                    p=normalized(((tuple(sorted(m+t)),k*v)
                                  for m,k in a.items() for t,v in b.items()),c.mask)
            else:
                p={(i,):1}
        except ExpansionLimit:
            p=None
        rows.append(p)
    return rows


def balanced(op,items):
    if not items:
        return ('const',0)
    if len(items)==1:
        return items[0]
    m=len(items)//2
    return (op,balanced(op,items[:m]),balanced(op,items[m:]))


def coefficient(monomial,k,mask):
    if not monomial:
        return ('const',k)
    prod=balanced('*',list(monomial))
    if k==1:
        return prod
    if k>mask//2+1:
        magnitude=(mask+1-k)
        term=prod if magnitude==1 else ('*',('const',magnitude),prod)
        return ('-',('const',0),term)
    return ('*',('const',k),prod)


def horner(p,mask,reverse=False):
    """Factor repeated atoms, recursively partitioning monomials."""
    if not p:
        return ('const',0)
    if len(p)==1:
        m,k=next(iter(p.items()))
        return coefficient(m,k,mask)
    counts=Counter(a for m in p for a in set(m))
    shared=[a for a,n in counts.items() if n>1]
    if not shared:
        return balanced('+',[coefficient(m,k,mask) for m,k in sorted(p.items())])
    atom=min(shared,key=lambda a:(-counts[a],-a if reverse else a))
    with_atom={}
    rest={}
    for m,k in sorted(p.items()):
        if atom in m:
            reduced=list(m)
            reduced.remove(atom)
            with_atom[tuple(reduced)]=k
        else:
            rest[m]=k
    factored=('*',atom,horner(with_atom,mask,reverse))
    return ('+',factored,horner(rest,mask,reverse)) if rest else factored


def square(p,mask):
    """Recognize x²+2xy+y² (or x²−2xy+y²) exactly in the residue ring."""
    if mask<3 or len(p)!=3:
        return None
    diagonal=sorted(m[0] for m,k in p.items()
                    if len(m)==2 and m[0]==m[1] and k==1)
    if len(diagonal)!=2:
        return None
    a,b=diagonal
    cross=p.get((a,b))
    if cross not in (2,(-2)&mask):
        return None
    inner=('+' if cross==2 else '-',a,b)
    return ('*',inner,inner)


def direct_bank(base,incumbent,budget,seed):
    """At most budget charged site/recipe evaluations; deterministic order."""
    validate(incumbent)
    polys=polynomials(incumbent)
    entries={}
    records={}
    attempts=0
    # Prefer the output and later nodes, never expand past fixed bounds.
    for site in reversed(range(len(incumbent.nodes))):
        if attempts>=budget:
            break
        if incumbent.nodes[site].op not in ('+','-','*','<<'):
            continue
        p=polys[site]
        if p is None:
            attempts+=1
            continue
        candidates=[('square',square(p,incumbent.mask)),
                    ('horner-low',horner(p,incumbent.mask)),
                    ('horner-high',horner(p,incumbent.mask,True))]
        for name,recipe in candidates:
            if attempts>=budget:
                break
            attempts+=1
            if recipe is None:
                continue
            try:
                c=evolution.mutate(incumbent,site,recipe)
            except ValueError:
                continue
            co.check_interface(base,c)
            foundry.differential(base,c,seed=seed,samples=128)
            if evolution.cost(c)>=evolution.cost(incumbent):
                continue
            key=evolution.signature(c)
            if key not in entries:
                entries[key]=c
                records[key]={'site':site,'rule':name,'cost':evolution.cost(c),
                              'parent':evolution.signature(incumbent)}
    order=sorted(entries,key=lambda k:(evolution.cost(entries[k]),k))
    return [entries[k] for k in order],records,attempts
