"""G05: add one direct-factor candidate to a bounded existing BFS bank."""
import argparse
from pathlib import Path

from experiments import g03_search as g03, g04_rectangle as g04
from host import coevolution as co, evolution

ROOT=Path(__file__).resolve().parents[1]
CASES={
    'ice-2x2': (1,'a*b+d*c+a*c+d*b',24,'hardware'),
    'gowin-2x3': (0,'(a*b+d*c+a*c+d*b+a*e+d*e)^(f+5)',30,'mixed'),
    'ice-mixed-fresh': (1,'(a*b+d*c+a*c+d*b)^(e+9)',24,'mixed'),
    'gowin-control': (0,'a*11+b*3',12,'hardware'),
}
POLICY=dict(training_seeds=[101,131],holdout_seeds=[223,257],
            candidate_cap=4,route_budget=12,search_seed=31007,
            search_budget=48,vector_seed=7109,holdout_vector_seed=8101)


def configuration(case):
    import json
    i,expression,bits,mode=CASES[case]
    cfg=json.loads((ROOT/'examples/laboratory-generalization.json').read_text())
    p=dict(cfg['workloads'][i]['partition'],expression=expression,width=6,
           max_packed_bits=bits,seeds=[31,37],training_vector_seed=1701,
           holdout_vector_seed=1702)
    return p,mode


def hybrid_bank(core,incumbent,q):
    # Scan the original typed DAG once, then spend only the remaining
    # mutation-attempt budget. One reserved direct candidate at most.
    direct,dl,scan=g04.direct_bank(core,incumbent,q)
    baseline=evolution.signature(incumbent)
    remaining=q['search_budget']-scan
    if remaining:
        bfs,bl,attempts=co.candidate_bank(core,incumbent,dict(q,search_budget=remaining))
    else:
        bfs,bl,attempts={baseline:incumbent},{baseline:dl[baseline]},0
    selected={baseline:incumbent}
    lineage=dict(bl)
    chosen=next((k for k in direct if k!=baseline),None)
    if chosen is not None:
        selected[chosen]=direct[chosen]
        lineage[chosen]=dl[chosen]
    for k,c in bfs.items():
        if len(selected)>=q['candidate_cap']:
            break
        if k not in selected:
            selected[k]=c
    assert scan+attempts<=q['search_budget']
    return selected,lineage,scan+attempts


def banks(core,incumbent,q):
    result={'breadth_first':co.candidate_bank(core,incumbent,q),
            'hybrid':hybrid_bank(core,incumbent,q)}
    baseline=evolution.signature(incumbent)
    for cs,lineage,attempts in result.values():
        assert next(iter(cs))==baseline
        assert len(cs)<=q['candidate_cap'] and attempts<=q['search_budget']
        for k,c in cs.items():
            co.check_interface(core,c)
            assert k==evolution.signature(c)
            visited=set()
            while k is not None:
                assert k not in visited
                visited.add(k)
                k=lineage[k]['parent']
    return result


def compare(arms,holdout):
    result=g03.compare({'breadth_first':arms['breadth_first'],
                        'best_first':arms['hybrid']},holdout)
    return 'hybrid_dominates' if result=='best_first_dominates' else result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('case',choices=CASES)
    args=parser.parse_args()
    g04.run(args.case,ROOT/'build'/'G05'/args.case,
            configuration_fn=configuration,policy=POLICY,banks_fn=banks,
            comparison_fn=compare,direct_arm='hybrid',
            require_direct=args.case!='gowin-control',
            extra_scripts=('experiments/g05_hybrid.py',))


if __name__=='__main__':
    main()
