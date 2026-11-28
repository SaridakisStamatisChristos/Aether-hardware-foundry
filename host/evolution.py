"""Bounded reproducible evolutionary search over unsigned modular circuit DAGs.

Every distinct offspring is checked against the original baseline. Search costs
are structural proxies; external promotion requires simulation, SAT and synthesis.
"""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import random
from host.circuit import Circuit, Node, compile_expression
from host.ir import optimize, validate, refs, metrics, COMMUTATIVE
from host.foundry import differential, miter, run_tool, netlist_metrics
from host.precision import digits
from host.benchmark import digest


def signature(c):
    return digest(asdict(c))


def cost(c):
    m=metrics(c); counts=m['operation_counts']
    # Fixed shifts are wiring; widths and multiplication dominate this proxy.
    area=sum(n*(c.width*c.width if op=='*' else c.width*2 if op in ('+','-') else c.width)
             for op,n in counts.items() if op not in ('input','const','<<','>>'))
    return (area,m['logic_depth'],m['operators'])


def front(rows):
    """Return nondominated records; equal costs retain distinct genotypes."""
    return [r for r in rows if not any(all(x<=y for x,y in zip(s['cost'],r['cost'])) and s['cost']!=r['cost'] for s in rows)]


def recipes(c):
    """Yield (site, rule, expression recipe); int leaves refer to old nodes.

    All identities are over Z/(2**width), or pointwise bitwise identities.
    No reassociation of shifts with arithmetic or non-associative subtraction.
    """
    for i,n in enumerate(c.nodes):
        if n.op not in ('+','-','*','&','|','^','~'): continue
        a=n.args[0]; b=n.args[-1]; na=c.nodes[a]; nb=c.nodes[b]
        if n.op=='*':
            for x,k in ((a,nb),(b,na)):
                if k.op!='const' or k.args[0]<2: continue
                v=k.args[0]; ts=[(j,d) for j,d in digits(v) if j<c.width]
                acc=('const',0)
                for j,d in ts:
                    term=x if not j else ('<<',x,j)
                    acc=('+' if d>0 else '-',acc,term)
                yield i,'constant_signed_digit',acc
        if n.op in ('+','*','&','|','^'):
            for left,right in ((na,b),(nb,a)):
                if left.op==n.op:
                    u,v=left.args
                    yield i,'reassociate',(n.op,u,(n.op,v,right))
                    yield i,'reassociate',(n.op,v,(n.op,u,right))
        # Factor common multiplicand; OR/AND distributivity also holds.
        outer=n.op
        inner='*' if outer in ('+','-') else '&' if outer=='|' else '|' if outer=='&' else None
        if inner and na.op==nb.op==inner:
            for x in sorted(set(na.args)&set(nb.args)):
                u=na.args[1] if na.args[0]==x else na.args[0]
                v=nb.args[1] if nb.args[0]==x else nb.args[0]
                yield i,'factor',(inner,x,(outer,u,v))
        if n.op=='*':
            for left,right in ((na,b),(nb,a)):
                if left.op in ('+','-'):
                    u,v=left.args
                    yield i,'distribute',(left.op,('*',u,right),('*',v,right))
        if n.op=='~' and na.op in ('&','|'):
            u,v=na.args
            yield i,'de_morgan',('|' if na.op=='&' else '&',('~',u),('~',v))
        if n.op in ('&','|') and na.op==nb.op=='~':
            yield i,'de_morgan',('~',('|' if n.op=='&' else '&',na.args[0],nb.args[0]))
        if n.op=='+' and a==b and c.width>1:
            yield i,'double_to_shift',('<<',a,1)


def mutate(c,site,recipe):
    validate(c)
    nodes=[]; mapping={}; seen={}
    def emit(op,args):
        node=Node(op,tuple(args))
        if node not in seen:
            if len(nodes)>=256: raise ValueError('mutation node budget')
            seen[node]=len(nodes); nodes.append(node)
        return seen[node]
    def lower(r):
        if type(r) is int: return mapping[r]
        op,*args=r
        if op=='const': return emit(op,args)
        if op in ('<<','>>'): return emit(op,(lower(args[0]),args[1]))
        return emit(op,[lower(x) for x in args])
    for i,n in enumerate(c.nodes):
        if i==site: mapping[i]=lower(recipe); continue
        args=[mapping[j] for j in refs(n)]
        if n.op in ('input','const'): args=list(n.args)
        elif n.op in ('<<','>>'): args.append(n.args[1])
        mapping[i]=emit(n.op,args)
    return optimize(Circuit(c.width,c.inputs,tuple(nodes),mapping[c.output]))


def extended_recipes(c):
    """Additional typed modular identities; opt-in to preserve legacy search."""
    yield from recipes(c)
    for i,n in enumerate(c.nodes):
        if n.op=='+':
            a,b=n.args
            if c.width==1:
                yield i,'carry_split',('^',a,b)
            else:
                yield i,'carry_split',('+',('^',a,b),('<<',('&',a,b),1))
        elif n.op=='^':
            a,b=n.args
            yield i,'xor_boolean',('&',('|',a,b),('~',('&',a,b)))
        elif n.op=='-':
            a,b=n.args
            yield i,'twos_complement',('+',('+',a,('~',b)),('const',1))


def search(expression,width,*,seed=42,generations=8,population=8,budget=128,samples=128,extended=False):
    if type(extended) is not bool: raise ValueError('invalid extended search flag')
    for v,limit in ((generations,32),(population,32),(budget,512),(samples,2048)):
        if type(v) is not int or not 1<=v<=limit: raise ValueError('invalid search budget')
    if type(seed) is not int: raise ValueError('seed must be integer')
    base=validate(compile_expression(expression,width)); initial=optimize(base)
    rng=random.Random(seed); entries={}; rejected=[]; attempts=0
    def admit(c,parent,rule,gen):
        key=signature(c)
        if key in entries: return
        proof=differential(base,c,seed=seed,samples=samples)
        entries[key]=(c,{'id':key,'parent':parent,'rule':rule,'generation':gen,'cost':list(cost(c)),
                         'metrics':metrics(c),'software':proof,'ir':json.loads(json.dumps(asdict(c)))})
    admit(initial,None,'initial',0)
    pop=list(entries)
    for gen in range(1,generations+1):
        if attempts>=budget: break
        parents=list(pop); rng.shuffle(parents)
        before=len(entries)
        for p in parents:
            c=entries[p][0]; moves=list(extended_recipes(c) if extended else recipes(c)); rng.shuffle(moves)
            for site,rule,recipe in moves:
                if attempts>=budget: break
                attempts+=1
                try: child=mutate(c,site,recipe)
                except ValueError as exc:
                    rejected.append({'parent':p,'rule':rule,'reason':str(exc)}); continue
                # Differential mismatch deliberately aborts the whole run.
                admit(child,p,rule,gen)
        rows=[r for _,r in entries.values()]; elite=sorted(front(rows),key=lambda r:(r['cost'],r['id']))
        others=sorted((r for r in rows if r not in elite),key=lambda r:(r['cost'],r['id']))
        # Keep some non-front diversity, so local minima can be escaped.
        keep=max(1,population//2); rest=elite[keep:]+others; rng.shuffle(rest)
        pop=[r['id'] for r in (elite[:keep]+rest)[:population]]
        if len(entries)==before: break
    rows=[r for _,r in entries.values()]; pareto=sorted(front(rows),key=lambda r:(r['cost'],r['id']))
    report={'schema':1,'expression':expression,'width':width,'seed':seed,'settings':{'generations':generations,'population':population,'budget':budget,'samples':samples},
            'baseline_sha256':signature(base),'baseline_cost':list(cost(base)),'initial_cost':list(cost(initial)),'attempts':attempts,'rejected':rejected,'candidates':rows,
            'pareto':[r['id'] for r in pareto],'structural_choice':pareto[0]['id'],'basis':'structural proxy, not FPGA area/timing'}
    if extended: report['settings']['extended']=True
    return base,entries,report


def build(expression,width,out,*,execute=False,timeout=120,**kwargs):
    if type(timeout) is not int or not 1<=timeout<=3600: raise ValueError('invalid timeout')
    base,entries,report=search(expression,width,**kwargs)
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=False)
    # Export all nondominated candidates (at most eight by deterministic rank),
    # plus initial comparator. Never promote an unverified external candidate.
    ids=list(dict.fromkeys([next(iter(entries)),*report['pareto'][:8]])); results=[]
    for key in ids:
        c,row=entries[key]; folder=out/key; folder.mkdir()
        files={'generated_circuit.sv':c.verilog(),'tb_generated.sv':base.testbench(256),'miter.sv':miter(base,c)}
        for n,s in files.items(): (folder/n).write_bytes(s.encode('utf-8'))
        stages={s:{'status':'not_run'} for s in ('compile','simulate','equivalence','synthesize')}
        if execute:
            stages['compile']=run_tool(folder,'iverilog',['-g2012','-s','tb_generated','-o','sim','generated_circuit.sv','tb_generated.sv'],timeout)
            if stages['compile']['status']=='pass': stages['simulate']=run_tool(folder,'vvp',['sim'],timeout)
            stages['equivalence']=run_tool(folder,'yosys',['-p','read_verilog -sv miter.sv; hierarchy -check -top miter; proc; flatten; opt; sat -verify -prove mismatch 0 -show-inputs'],timeout)
            log=stages['equivalence'].get('log')
            if log: (folder/log).rename(folder/'equivalence.log'); stages['equivalence']['log']='equivalence.log'
            stages['synthesize']=run_tool(folder,'yosys',['-p','read_verilog -sv generated_circuit.sv; synth -top generated_circuit; check -assert; write_json netlist.json'],timeout)
            if stages['synthesize']['status']=='pass':
                try: stages['synthesize']['netlist']=netlist_metrics(folder/'netlist.json')
                except (OSError,ValueError,TypeError,KeyError) as exc: stages['synthesize'].update(status='error',error=str(exc))
        results.append({'id':key,'stages':stages,'sha256':{n:hashlib.sha256((folder/n).read_bytes()).hexdigest() for n in files}})
    report['exports']=results
    verified=[r for r in results if all(s['status']=='pass' for s in r['stages'].values())]
    report['synthesis_choice']=min(verified,key=lambda r:(r['stages']['synthesize']['netlist']['cells'],entries[r['id']][1]['cost'],r['id']))['id'] if verified else None
    (out/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    return report


def _replay(folder):
    """Re-execute search and compare the recorded deterministic search state and exported HDL."""
    folder=Path(folder).resolve(); original=json.loads((folder/'report.json').read_text(encoding='utf-8'))
    base,entries,expected=search(original['expression'],original['width'],seed=original['seed'],**original['settings'])
    if any(original.get(k)!=v for k,v in expected.items()): return False
    ids=list(dict.fromkeys([next(iter(entries)),*expected['pareto'][:8]]))
    if [r['id'] for r in original['exports']]!=ids: return False
    for row in original['exports']:
        key=row['id']; c=entries[key][0]
        files={'generated_circuit.sv':c.verilog(),'tb_generated.sv':base.testbench(256),'miter.sv':miter(base,c)}
        if set(row['sha256'])!=set(files): return False
        for name,src in files.items():
            value=hashlib.sha256(src.encode()).hexdigest()
            if row['sha256'][name]!=value or hashlib.sha256((folder/key/name).read_bytes()).hexdigest()!=value: return False
    return True


def replay(folder):
    """Fail closed on corrupt or missing replay evidence."""
    try: return _replay(folder)
    except (OSError,ValueError,TypeError,KeyError,AttributeError): return False
