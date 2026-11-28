"""Preregistered v3.0 generalization experiment; no engine modifications.

Run with the same pinned toolchain as the standard research workflow.
A negative qualification is retained, never silently replaced or retuned.
"""
import json
from pathlib import Path
from host import campaign, laboratory, partition, recovery
from host.ledger import Ledger

ROOT=Path('build/generalization-experiment')
CONFIG=Path('examples/laboratory-generalization.json')
EXPECTED={'full-gowin':'hardware','mixed-ice':'mixed',
          'resource-reject':'hardware','cheap-control':'software'}


def sensitivity(raw):
    # The full expression has exactly two multiplies and one add.
    # An independent analytical cost oracle predicts the crossover.
    p=next(w['partition'] for w in raw['workloads'] if w['id']=='full-gowin')
    n=p['batch_size']
    hz=27_000_000; div=234
    wire=(220*div*10**9+hz-1)//hz
    service=(4*10**9+hz-1)//hz
    offload=(n+1)*(wire+service+p['host_call_ns'])
    points=[]
    for mult in (10,100_000,500_000,900_000,990_000,1_000_000,1_100_000,3_000_000):
        cfg={**p,'software_ns':{**p['software_ns'],'*':mult}}
        result=partition.plan(cfg)
        cpu=n*(2*mult+p['software_ns']['+'])
        expected='hardware' if offload<cpu else 'software'
        assert result['baseline']['estimated_batch_ns']==cpu
        assert result['choice']['mode']==expected
        assert result['choice']['estimated_batch_ns']==min(cpu,offload)
        points.append({'multiply_ns':mult,'cpu_ns':cpu,'offload_ns':offload,'mode':expected})
    assert points[0]['mode']=='software' and points[-1]['mode']=='hardware'
    return points


def main():
    raw=json.loads(CONFIG.read_text())
    laboratory.config(raw)
    ROOT.mkdir(parents=True,exist_ok=False)
    plans={w['id']:partition.plan(w['partition']) for w in raw['workloads']}
    assert {k:v['choice']['mode'] for k,v in plans.items()}==EXPECTED
    sweep=sensitivity(raw)
    recovery.atomic(ROOT/'preregistered-plans.json',{'plans':plans,'sensitivity':sweep})
    work=ROOT/'lab'; db=ROOT/'ledger.db'
    report,key=laboratory.run(raw,work,db)
    assert laboratory.run(raw,work,db,resume=True,verify_only=True)==(report,key)
    assert Ledger(db).verify(key)
    assert report['charged_attempt_trials']<=raw['max_attempt_trials']
    assert report['experiments']<=raw['max_experiments']
    assert all(campaign.verify(db,e['campaign_id']) for e in report['events'])
    partitions={}; evolution={}
    for i,e in enumerate(report['events']):
        phase=e['action']['phase']
        if phase not in ('partition','evolution'):
            continue
        name=e['action']['workload']
        folder=work/f'campaign-{i:03d}'
        cr=recovery.read(folder/'report.json')
        job=cr['jobs'][0]
        detail=recovery.read(folder/job['report']) if 'report' in job else None
        row={'status':e['status'],'summary':e['result'],'charged':e['charged_attempt_trials'],
             'campaign_id':e['campaign_id']}
        if phase=='partition':
            assert name not in partitions
            if detail is not None:
                assert detail['choice']['mode']==EXPECTED[name]
                row['measurement']=detail['qualification']['measurement'] if detail['qualification'] else None
                row['rejection']=detail.get('rejection')
                row['composition']=detail['composition']
            if e['status']=='pass':
                assert e['result']['mode']==EXPECTED[name]
            else:
                assert e['result']['mode'] is None
            partitions[name]=row
        else:
            assert name not in evolution
            assert partitions[name]['status']=='pass' and EXPECTED[name]!='software'
            if detail is not None:
                row.update(verdict=detail['verdict'],promoted=detail['promoted'],
                           baseline=detail['baseline'],training_choice=detail['training_choice'],
                           training_measurements={k:v['measurement'] for k,v in detail['training'].items()},
                           holdout_measurements={k:v['measurement'] for k,v in detail['holdout'].items()},
                           route_requests=detail['route_trials_observed'])
                if detail['verdict']!='confirmed_improvement':
                    assert detail['promoted'] is None
            evolution[name]=row
    summary={'laboratory_id':key,'stop_reason':report['stop_reason'],
             'experiments':report['experiments'],'charged_attempt_trials':report['charged_attempt_trials'],
             'budget':raw['max_attempt_trials'],'hypotheses':report['hypotheses'],
             'partitions':partitions,'evolution':evolution,'sensitivity':sweep,
             'verified_replay':True,'physical_validation':'not_run'}
    recovery.atomic(ROOT/'summary.json',summary)
    print(json.dumps(summary,indent=2,sort_keys=True),flush=True)
    # Distinguish incomplete coverage of the planned experiment from an honest
    # negative result. Do not require a circuit improvement to pass this gate.
    assert report['stop_reason']=='workload_frontier_exhausted'
    assert set(partitions)==set(EXPECTED)
    assert report['hypotheses'][0]['verdict']=='confirmed'
    assert partitions['cheap-control']['status']=='pass'
    assert partitions['resource-reject']['status']=='fail'
    assert partitions['resource-reject']['rejection']=='resource_budget'
    assert 'resource-reject' not in evolution and 'cheap-control' not in evolution
    for name in ('full-gowin','mixed-ice'):
        if partitions[name]['status']=='pass':
            assert name in evolution
    # These are the positive demonstration targets. Failing either is
    # meaningful evidence, not grounds for changing the preregistered inputs.
    assert all(partitions[n]['status']=='pass' for n in ('full-gowin','mixed-ice'))


if __name__=='__main__':
    main()
