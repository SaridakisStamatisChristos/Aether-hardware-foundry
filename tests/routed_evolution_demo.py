"""Real pinned-tool evolutionary circuit comparison, no required speedup."""
import json
from pathlib import Path
from host import routed_evolution as r
from host.ledger import Ledger


def main():
    root=Path('build/routed-evolution').resolve()
    root.mkdir(exist_ok=False)
    p=json.loads(Path('examples/routed-evolution.json').read_text())
    report,key=r.build(p,root/'experiment',root/'ledger.db',execute=True)
    assert Ledger(root/'ledger.db').verify(key)
    assert report['status']=='pass' and report['comparison_ready']
    assert len(report['candidate_ids'])>=2
    assert all(x['stage']['status']=='pass' for x in report['equivalence'].values())
    assert all(x['qualified'] for x in report['training'].values())
    assert all(x['qualified'] for x in report['holdout'].values())
    assert report['route_trials_observed']<=report['route_trials_bound']
    baseline=report['baseline']; choice=report['training_choice']
    if report['promoted'] is not None:
        assert report['promoted']==choice!=baseline
        assert r.dominates(report['training'][choice],report['training'][baseline])
        assert r.dominates(report['holdout'][choice],report['holdout'][baseline])
    assert not set(p['training_seeds'])&set(p['holdout_seeds'])
    print(json.dumps({'experiment_id':key,'candidates':len(report['candidate_ids']),
        'actual_routed_trials':report['route_trials_observed'],'route_bound':report['route_trials_bound'],
        'verdict':report['verdict'],'baseline':baseline,'training_choice':choice,
        'promoted':report['promoted'],'training_measurements':{
            k:v['measurement'] for k,v in report['training'].items()},
        'holdout_measurements':{k:v['measurement'] for k,v in report['holdout'].items()}},
        sort_keys=True))


if __name__=='__main__':
    main()
