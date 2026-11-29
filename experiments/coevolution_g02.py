"""G02-A: preregistered standalone real-tool cone qualification, not release acceptance."""
import json
from pathlib import Path

from host import campaign, coevolution, partition

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = dict(training_seeds=[41,67], holdout_seeds=[149], candidate_cap=4,
                route_budget=10, search_seed=813, search_budget=48,
                vector_seed=514, holdout_vector_seed=619)


def main():
    out = ROOT/'build'/'coevolution-G02'
    out.mkdir(parents=True, exist_ok=False)
    db = out/'ledger.sqlite'
    config = json.loads((ROOT/'examples'/'laboratory-generalization.json').read_text())
    summary = []
    for work in config['workloads']:
        name = work['id']
        raw = dict(work['partition'], seeds=[31,37], training_vector_seed=911,
                   holdout_vector_seed=912)
        parent, key = partition.build(raw,out/(name+'-parent'),db,execute=True)
        result = coevolution.run(raw,SETTINGS,out/(name+'-replacement'),db,key)
        summary.append({'workload':name,'parent':key,'parent_status':parent['status'],
                        'parent_mode':parent['choice']['mode'],'parent_routes':parent['route_trials_observed'],
                        'result':result})
        campaign.write_json(out/'summary.json',summary)
        if name in ('full-gowin','mixed-ice'):
            assert parent['status']=='pass'
            assert parent['choice']['mode']==('hardware' if name=='full-gowin' else 'mixed')
            assert result['verdict'] in ('confirmed_improvement','no_confirmed_improvement')
            assert result['route_trials_observed']<=result['route_trials_bound']==10
            assert result['binding']['lanes']==(['a','b'] if name=='full-gowin' else ['a','b','c'])
            assert all(p['cone']['stage']['status']==p['composition']['stage']['status']=='pass'
                       for p in result['proofs'].values())
        else:
            assert result['verdict']=='not_admitted' and result['route_trials_observed']==0
            assert not (out/(name+'-replacement')).exists()
            if name=='resource-reject':
                assert parent['rejection']=='resource_budget'
            else:
                assert parent['status']=='pass' and parent['choice']['mode']=='software'
        print(name, result['verdict'], 'observed routes', result['route_trials_observed'],flush=True)
    print('G02-A digital qualification completed; no physical validation or deployment authorization',flush=True)


if __name__=='__main__':
    main()
