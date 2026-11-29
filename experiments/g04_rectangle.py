"""G04: a single algebraic rewrite versus the existing evolutionary search."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from experiments import g03_search as g03, g04_wordproof as wordproof
from host import board, campaign, coevolution as co, coevolution_replay as replay
from host import evolution, foundry, partition, recovery, routed_evolution as routed
from host.circuit import Circuit, Node
from host.ir import validate

ROOT=Path(__file__).resolve().parents[1]
CASES={
    'ice-2x2': (1,'a*b+d*c+a*c+d*b',24,'hardware'),
    'gowin-2x3': (0,'(a*b+d*c+a*c+d*b+a*e+d*e)^(f+5)',30,'mixed'),
}
POLICY=dict(training_seeds=[61,83],holdout_seeds=[181,211],
            candidate_cap=4,route_budget=12,search_seed=23071,
            search_budget=48,vector_seed=5103,holdout_vector_seed=6107)
MAX_TERMS=16


def configuration(case):
    i,expression,bits,mode=CASES[case]
    cfg=json.loads((ROOT/'examples/laboratory-generalization.json').read_text())
    p=dict(cfg['workloads'][i]['partition'],expression=expression,width=6,
           max_packed_bits=bits,seeds=[31,37],training_vector_seed=1501,
           holdout_vector_seed=1502)
    return p,mode


def balanced(terms):
    if len(terms)==1:
        return terms[0]
    middle=len(terms)//2
    return ('+',balanced(terms[:middle]),balanced(terms[middle:]))


def rectangle(c,site):
    """Recognize a complete simple bipartite graph of multiplication operands.

    Flatten only addition, count each occurrence (including shared DAG paths),
    and reject duplicates, self-loops, nonproducts and oversized expansions.
    Operand node IDs are opaque: no assumptions about their internal operations.
    """
    pending=[site]
    edges=set()
    while pending:
        if len(pending)+len(edges)>MAX_TERMS:
            return None
        n=c.nodes[pending.pop()]
        if n.op=='+':
            pending.extend(n.args)
        elif n.op=='*':
            a,b=sorted(n.args)
            if a==b or (a,b) in edges:
                return None
            edges.add((a,b))
        else:
            return None
    if len(edges)<4:
        return None
    graph={}
    for a,b in sorted(edges):
        graph.setdefault(a,set()).add(b)
        graph.setdefault(b,set()).add(a)
    root=min(graph)
    colors={root:0}
    queue=[root]
    for a in queue:
        for b in sorted(graph[a]):
            if b in colors:
                if colors[a]==colors[b]:
                    return None
            else:
                colors[b]=1-colors[a]
                queue.append(b)
    if len(colors)!=len(graph):
        return None
    left=sorted(a for a in colors if colors[a]==0)
    right=sorted(a for a in colors if colors[a]==1)
    if min(len(left),len(right))<2 or len(edges)!=len(left)*len(right):
        return None
    if any(tuple(sorted((a,b))) not in edges for a in left for b in right):
        return None
    return ('*',balanced(left),balanced(right))


def direct_bank(core,incumbent,q):
    """One-step typed rewrite; no evolutionary frontier or extra controller."""
    validate(incumbent)
    baseline=evolution.signature(incumbent)
    entries={baseline:incumbent}
    lineage={baseline:{'parent':None,'rule':'incumbent'}}
    attempts=0
    for site,n in enumerate(incumbent.nodes):
        if n.op!='+' or attempts>=q['search_budget']:
            continue
        attempts+=1
        recipe=rectangle(incumbent,site)
        if recipe is None:
            continue
        try:
            candidate=evolution.mutate(incumbent,site,recipe)
        except ValueError:
            continue
        co.check_interface(core,candidate)
        foundry.differential(core,candidate,seed=q['search_seed'],samples=128)
        key=evolution.signature(candidate)
        if key not in entries:
            entries[key]=candidate
            lineage[key]={'parent':baseline,'rule':'rectangle_factor','site':site}
    keys=sorted((k for k in entries if k!=baseline),key=lambda k:(evolution.cost(entries[k]),k))
    selected=[baseline,*keys[:q['candidate_cap']-1]]
    return {k:entries[k] for k in selected},lineage,attempts


def banks(core,incumbent,q):
    results={'breadth_first':co.candidate_bank(core,incumbent,q),
             'rectangle':direct_bank(core,incumbent,q)}
    baseline=evolution.signature(incumbent)
    for candidates,lineage,attempts in results.values():
        assert 1<=len(candidates)<=q['candidate_cap']
        assert attempts<=q['search_budget']
        assert next(iter(candidates))==baseline
        for key,candidate in candidates.items():
            co.check_interface(core,candidate)
            assert key==evolution.signature(candidate)
    return results


def compare(arms,holdout):
    # Reuse the already-tested outcome semantics without changing G03.
    result=g03.compare({'breadth_first':arms['breadth_first'],
                        'best_first':arms['rectangle']},holdout)
    return 'rectangle_dominates' if result=='best_first_dominates' else result


def run(case,out,*,configuration_fn=configuration,policy=POLICY,banks_fn=banks,
        comparison_fn=compare,direct_arm='rectangle',require_direct=True,extra_scripts=()):
    raw,mode=configuration_fn(case)
    p,_=partition.config(raw)
    binding,base,core,residual,hole,incumbent=co.contract(p)
    assert binding['placement']['mode']==mode
    q,bound=co.policy(policy,p)
    baseline=binding['incumbent']
    train,hold=co.corpora(base,core,p,q)
    tr,ho=co.projected(base,core,train),co.projected(base,core,hold)
    assert {v['packed'] for v in tr}.isdisjoint(v['packed'] for v in ho)
    methods=banks_fn(core,incumbent,q)
    direct_keys={k for k in methods[direct_arm][0] if
                 methods[direct_arm][1][k]['rule']=='rectangle_factor'}
    if require_direct:
        assert direct_keys
    union={}
    for candidates,_,_ in methods.values():
        for key,candidate in candidates.items():
            if key in union:
                assert union[key]==candidate
            union[key]=candidate
    out.mkdir(parents=True,exist_ok=False)
    sources,tools=campaign.source_manifest(),recovery.tool_identity(True)
    scripts={name:routed.sha((ROOT/name).read_bytes()) for name in
             ('experiments/g03_search.py','experiments/g04_rectangle.py','experiments/g04_wordproof.py',*extra_scripts)}
    common,ident=routed.common_sources(core,p['board'])
    solver=wordproof.identity()
    report={'case':case,'binding':binding,'policy':q,'baseline':baseline,
            'scripts':scripts,'sources':sources,'toolchain':tools,'word_solver':solver,
            'fixed_wrapper_sha256':{k:routed.sha(v) for k,v in common.items()},
            'wrapper_identity':ident,'train_vectors':train,'holdout_vectors':hold,
            'candidate_ir':{k:asdict(c) for k,c in union.items()},
            'banks':{n:{'candidates':list(cs),'lineage':ls,'attempts':a}
                     for n,(cs,ls,a) in methods.items()}}
    campaign.write_json(out/'preregistered-bank.json',report)
    # Real negative controls for BOTH exact HDL miter forms, before any routing.
    # This candidate differs by one modulo 2**width on every input.
    exemplar=union[sorted(direct_keys)[0] if direct_keys else baseline]
    nodes=exemplar.nodes+(Node('const',(1,)),Node('+',(exemplar.output,len(exemplar.nodes))))
    wrong=validate(Circuit(exemplar.width,exemplar.inputs,nodes,len(nodes)-1))
    negative=out/'negative-control'
    negative.mkdir()
    controls={}
    for name,source in (
        ('cone',foundry.miter(core,wrong).encode()),
        ('composition',partition.composed_miter(base,wrong,residual,hole).encode()),
    ):
        proof=wordproof.prove(source,negative/name,p['timeout'],solver)
        assert proof['result']=='sat',('negative-control did not produce SAT',name)
        assert not wordproof.verify(proof,source,negative/name,solver)
        controls[name]=proof
    report['negative_controls']=controls
    campaign.write_json(out/'negative-control.json',controls)
    proofs={}; training={}; holdout={}
    for k,c in union.items():
        folder=out/k
        folder.mkdir()
        if k in direct_keys:
            # Same original full-width miters, different proof backend.
            # No conditions on inputs and no replacement of proof by sampling.
            cone_src=foundry.miter(core,c).encode()
            composition_src=partition.composed_miter(base,c,residual,hole).encode()
            proof=wordproof.prove(cone_src,folder/'equivalence-word',p['timeout'],solver)
            assert wordproof.verify(proof,cone_src,folder/'equivalence-word',solver),('cone proof',k)
            composition=wordproof.prove(composition_src,folder/'composition-word',p['timeout'],solver)
            assert wordproof.verify(composition,composition_src,folder/'composition-word',solver),('composition proof',k)
            proofs[k]={'backend':'yosys-z3-word','cone':proof,'composition':composition}
            print(case,'word proofs UNSAT',k[:12],flush=True)
        else:
            proof=routed.verify_core(core,c,folder/'equivalence',True,p['timeout'])
            composition=co.composition(base,c,residual,hole,folder,p['timeout'])
            proofs[k]={'backend':'yosys-minisat','cone':proof,'composition':composition}
            assert replay.sat(proof['stage'],folder/'equivalence','equivalence','miter.sv')
            assert replay.composition(composition,folder,base,c,residual,hole)
        partition.verify_software(base,c,residual,hole,train)
        training[k]=routed.evaluate(core,c,folder/'training',p,q['training_seeds'],tr,common,ident,True)
        replay.evaluate(training[k],folder/'training',core,c,p,q['training_seeds'],tr,common,ident)
        print(case,'training',k[:12],training[k]['measurement'],flush=True)
    frozen={n:g03.decide({k:training[k] for k in cs},baseline,p) for n,(cs,_,_) in methods.items()}
    campaign.write_json(out/'frozen.json',frozen)
    keys={baseline}|{r['choice'] for r in frozen.values() if r['choice'] is not None}
    for k in sorted(keys):
        c=union[k]
        partition.verify_software(base,c,residual,hole,hold)
        folder=out/k/'holdout'
        holdout[k]=routed.evaluate(core,c,folder,p,q['holdout_seeds'],ho,common,ident,True)
        replay.evaluate(holdout[k],folder,core,c,p,q['holdout_seeds'],ho,common,ident)
    arms={}
    for n,(cs,_,attempts) in methods.items():
        chosen=frozen[n]['choice']
        result=g03.verdict(chosen,baseline,holdout,p)
        charged=len(cs)*len(q['training_seeds'])+len({baseline,chosen}-{None})*len(q['holdout_seeds'])
        assert charged<=bound==12
        effective=chosen if result=='confirmed_improvement' else baseline
        arms[n]={**frozen[n],'verdict':result,'effective_choice':effective,
                 'holdout_measurement':holdout[effective]['measurement'],
                 'frozen_choice_holdout':None if chosen is None else holdout[chosen]['measurement'],
                 'search_attempts':attempts,'logical_routes':charged}
    observed=sum(len(r['trials']) for r in [*training.values(),*holdout.values()])
    assert observed<=sum(a['logical_routes'] for a in arms.values())<=24
    assert sources==campaign.source_manifest()
    assert solver==wordproof.identity()
    assert campaign.canonical(tools)==campaign.canonical(recovery.tool_identity(True))
    assert scripts=={name:routed.sha((ROOT/name).read_bytes()) for name in scripts}
    report.update(proofs=proofs,training=training,holdout=holdout,arms=arms,
                  comparison=comparison_fn(arms,holdout),observed_unique_trials=observed,
                  logical_bound_per_arm=bound,baseline_holdout=holdout[baseline]['measurement'],
                  physical_validation='not_run',deployment_authorized=False)
    campaign.write_json(out/'summary.json',report)
    print(json.dumps({k:report[k] for k in ('case','arms','comparison',
          'observed_unique_trials','baseline_holdout')},indent=2),flush=True)
    return report


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('case',choices=CASES)
    args=parser.parse_args()
    run(args.case,ROOT/'build'/'G04'/args.case)


if __name__=='__main__':
    main()
