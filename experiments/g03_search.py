"""G03: compare search order, not new infrastructure or deployment."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import random

from host import board, campaign, coevolution as co, coevolution_replay as replay
from host import evolution, foundry, partition, recovery, routed_evolution as routed
from host.ir import validate

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    'gowin-known': (0, 'a*13+b*13', 16, 'hardware'),
    'ice-known': (1, '(a*b+a*c)^(d+3)', 24, 'mixed'),
    'gowin-fresh': (0, '(a*19+b*19)^(c+5)', 16, 'mixed'),
    'ice-fresh': (1, 'a*b+a*c+a*7', 24, 'hardware'),
}
POLICY = dict(training_seeds=[53,79], holdout_seeds=[173,197],
              candidate_cap=4, route_budget=12, search_seed=12037,
              search_budget=48, vector_seed=4051, holdout_vector_seed=6089)


def configuration(case):
    i,expression,bits,mode=CASES[case]
    cfg=json.loads((ROOT/'examples/laboratory-generalization.json').read_text())
    p=dict(cfg['workloads'][i]['partition'], expression=expression,
           max_packed_bits=bits, seeds=[31,37], training_vector_seed=911,
           holdout_vector_seed=912)
    return p, mode


def best_first(core,incumbent,q):
    """Same mutations, attempt cap, differential checks and diversity rule as BFS.

    Only frontier order changes; ties use insertion order, not timing.
    """
    rng=random.Random(q['search_seed'])
    baseline=evolution.signature(incumbent)
    entries={baseline:incumbent}
    lineage={baseline:{'parent':None,'rule':'incumbent'}}
    frontier=[baseline]
    attempts=0
    while frontier and attempts<q['search_budget']:
        key=min(frontier,key=lambda k:evolution.cost(entries[k]))
        frontier.remove(key)
        moves=list(evolution.extended_recipes(entries[key]))
        rng.shuffle(moves)
        for site,rule,recipe in moves:
            if attempts>=q['search_budget']:
                break
            attempts+=1
            try:
                child=evolution.mutate(entries[key],site,recipe)
            except ValueError:
                continue
            validate(child)
            foundry.differential(core,child,seed=q['search_seed'],samples=128)
            child_key=evolution.signature(child)
            if child_key not in entries:
                entries[child_key]=child
                lineage[child_key]={'parent':key,'rule':rule}
                frontier.append(child_key)
    keys=sorted((k for k in entries if k!=baseline),
                key=lambda k:(evolution.cost(entries[k]),k))
    selected=[baseline]
    rules=set()
    for key in keys:
        rule=lineage[key]['rule']
        if rule not in rules and len(selected)<q['candidate_cap']:
            selected.append(key)
            rules.add(rule)
    for key in keys:
        if key not in selected and len(selected)<q['candidate_cap']:
            selected.append(key)
    return {k:entries[k] for k in selected},lineage,attempts


def banks(core,incumbent,q):
    results={}
    for name,method in [('breadth_first',co.candidate_bank),('best_first',best_first)]:
        candidates,lineage,attempts=method(core,incumbent,q)
        assert 1<=len(candidates)<=q['candidate_cap']
        assert attempts<=q['search_budget']
        assert next(iter(candidates))==evolution.signature(incumbent)
        for k,c in candidates.items():
            co.check_interface(core,c)
            assert k==evolution.signature(c)
        results[name]=(candidates,lineage,attempts)
    return results


def decide(training,baseline,p):
    front,choice=routed.select(training,baseline)
    if choice is not None and not all(co.within(training[k],p) for k in (baseline,choice)):
        choice=None
    return {'front':front,'choice':choice}


def verdict(choice,baseline,holdout,p):
    if choice is None or not all(co.within(holdout[k],p) for k in {baseline,choice}):
        return 'qualification_failed'
    if choice!=baseline and routed.dominates(holdout[choice],holdout[baseline]):
        return 'confirmed_improvement'
    return 'no_confirmed_improvement'


def compare(arms,holdout):
    """Compare only independently confirmed candidates, not training winners."""
    a,b=arms['breadth_first'],arms['best_first']
    if 'qualification_failed' in (a['verdict'],b['verdict']):
        return 'incomplete'
    ka,kb=a['effective_choice'],b['effective_choice']
    if ka==kb:
        return 'same_design'
    if routed.dominates(holdout[kb],holdout[ka]):
        return 'best_first_dominates'
    if routed.dominates(holdout[ka],holdout[kb]):
        return 'breadth_first_dominates'
    if routed.objective(holdout[ka])==routed.objective(holdout[kb]):
        return 'equal_metrics'
    return 'incomparable_tradeoff'


def run(case,out):
    raw,mode=configuration(case)
    p,_=partition.config(raw)
    binding,base,core,residual,hole,incumbent=co.contract(p)
    assert binding['placement']['mode']==mode
    q,bound=co.policy(POLICY,p)
    baseline=binding['incumbent']
    train,hold=co.corpora(base,core,p,q)
    assert set(v['packed'] for v in co.projected(base,core,train)).isdisjoint(
        v['packed'] for v in co.projected(base,core,hold))
    methods=banks(core,incumbent,q)
    union={}
    for candidates,_,_ in methods.values():
        for k,c in candidates.items():
            if k in union: assert union[k]==c
            union[k]=c
    out.mkdir(parents=True,exist_ok=False)
    sources,tools=campaign.source_manifest(),recovery.tool_identity(True)
    # Identical wrapper identity and bytes for EVERY candidate, including the
    # conventional optimized-IR/Yosys baseline. No bitstream is for deployment.
    common,ident=routed.common_sources(core,p['board'])
    proofs={}; training={}; holdout={}
    preflight={'case':case,'binding':binding,'policy':q,'baseline':baseline,
               'fixed_wrapper_sha256':{k:routed.sha(v) for k,v in common.items()},
               'wrapper_identity':ident,'source_manifest':sources,'toolchain':tools,
               'candidate_ir':{k:asdict(c) for k,c in union.items()},
               'banks':{n:{'candidates':list(cs),'lineage':ls,'attempts':a}
                        for n,(cs,ls,a) in methods.items()},
               'train_vectors':train,'holdout_vectors':hold}
    campaign.write_json(out/'preregistered-bank.json',preflight)
    for k,c in union.items():
        folder=out/k
        folder.mkdir()
        proof=routed.verify_core(core,c,folder/'equivalence',True,p['timeout'])
        composition=co.composition(base,c,residual,hole,folder,p['timeout'])
        proofs[k]={'cone':proof,'composition':composition}
        # A proof failure is an integrity failure, not a removable loser.
        assert replay.sat(proof['stage'],folder/'equivalence','equivalence','miter.sv')
        assert replay.composition(composition,folder,base,c,residual,hole)
        partition.verify_software(base,c,residual,hole,train+hold)
        training[k]=routed.evaluate(core,c,folder/'training',p,q['training_seeds'],
                                   co.projected(base,core,train),common,ident,True)
        replay.evaluate(training[k],folder/'training',core,c,p,q['training_seeds'],
                        co.projected(base,core,train),common,ident)
        print(case,'training',k[:12],training[k]['measurement'],flush=True)
    frozen={n:decide({k:training[k] for k in cs},baseline,p)
            for n,(cs,_,_) in methods.items()}
    campaign.write_json(out/'frozen.json',frozen)
    # Only the two frozen choices and shared incumbent enter holdout.
    keys={baseline}|{x['choice'] for x in frozen.values() if x['choice'] is not None}
    for k in sorted(keys):
        c=union[k]; folder=out/k
        holdout[k]=routed.evaluate(core,c,folder/'holdout',p,q['holdout_seeds'],
                                  co.projected(base,core,hold),common,ident,True)
        replay.evaluate(holdout[k],folder/'holdout',core,c,p,q['holdout_seeds'],
                        co.projected(base,core,hold),common,ident)
    arms={}
    for n,(cs,_,attempts) in methods.items():
        chosen=frozen[n]['choice']
        result=verdict(chosen,baseline,holdout,p)
        charged=len(cs)*len(q['training_seeds'])+len({baseline,chosen}-{None})*len(q['holdout_seeds'])
        assert charged<=bound==12
        effective=chosen if result=='confirmed_improvement' else baseline
        arms[n]={**frozen[n],'verdict':result,'effective_choice':effective,
                 'holdout_measurement':holdout[effective]['measurement'],
                 'mutation_attempts':attempts,'logical_routes':charged}
    observed=sum(len(r['trials']) for r in [*training.values(),*holdout.values()])
    assert observed<=sum(a['logical_routes'] for a in arms.values())<=24
    assert sources==campaign.source_manifest()
    assert campaign.canonical(tools)==campaign.canonical(recovery.tool_identity(True))
    summary={**preflight,'proofs':proofs,'training':training,'holdout':holdout,
             'arms':arms,'comparison':compare(arms,holdout),
             'observed_unique_trials':observed,'logical_bound_per_arm':bound,
             'baseline_holdout':holdout[baseline]['measurement'],
             'physical_validation':'not_run','deployment_authorized':False}
    campaign.write_json(out/'summary.json',summary)
    print(json.dumps({k:summary[k] for k in ('case','arms','comparison',
          'observed_unique_trials','baseline_holdout')},indent=2),flush=True)
    return summary


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('case',choices=CASES)
    args=parser.parse_args()
    run(args.case,ROOT/'build'/'G03'/args.case)


if __name__=='__main__':
    main()
