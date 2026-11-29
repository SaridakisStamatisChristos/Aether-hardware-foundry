"""G02-B: fixed G02-A policy replication through autonomous durable recovery."""
import json
import os
from pathlib import Path
import subprocess
import sys

from host import campaign, laboratory, recovery, coevolution_replay
from host.ledger import Ledger

ROOT=Path('build/coevolution-G02-recovery').resolve()
CONFIG=Path('examples/laboratory-coevolution.json').resolve()


def interrupt(root,db,cfg):
    original=recovery.execute_attempt
    def cut(folder,job,n,fd):
        original(folder,job,n,fd)
        if job['kind']=='coevolution' and job['params']['partition']['board']=='icebreaker_usb':
            os._exit(73)
    recovery.execute_attempt=cut
    laboratory.run(json.loads(Path(cfg).read_text()),root,db)
    raise AssertionError('mixed cone interruption not reached')


def main():
    ROOT.mkdir(parents=True,exist_ok=False)
    work=ROOT/'lab'; db=ROOT/'ledger.db'
    raw=json.loads(CONFIG.read_text())
    proc=subprocess.run([sys.executable,'-m','experiments.coevolution_g02_recovery',
        'interrupt',str(work),str(db),str(CONFIG)],check=False)
    assert proc.returncode==73
    ledger=Ledger(db)
    completed={r['id'] for r in ledger.list() if r['kind']=='campaign'}
    partials=list(work.glob('campaign-*/attempts/experiment/1/experiment/report.json'))
    interrupted=[p for p in partials if p.parent.parent.parent.parent.parent.name not in
                 {Path(r['folder']).name for r in ledger.list() if r['kind']=='campaign'}]
    assert len(interrupted)==1
    partial=interrupted[0]
    attempt=partial.parent.parent
    before=recovery.inventory(attempt)
    old=recovery.read(partial)
    assert old['schema']=='aether-cone-coevolution/1'
    report,key=laboratory.run(raw,work,db,resume=True)
    assert report['stop_reason']=='workload_frontier_exhausted'
    assert report['charged_attempt_trials']==42
    assert report['experiments']==9
    assert completed<= {e['campaign_id'] for e in report['events']}
    assert recovery.inventory(attempt)==before
    assert ledger.verify(key)
    assert all(campaign.verify(db,e['campaign_id']) for e in report['events'])
    assert laboratory.run(raw,work,db,resume=True,verify_only=True)==(report,key)
    rows={}
    for i,e in enumerate(report['events']):
        if e['action']['phase'] not in ('partition','coevolution'):
            continue
        name=e['action']['workload']
        rows.setdefault(name,{})
        rows[name][e['action']['phase']]=e['result']
        if e['action']['phase']=='coevolution':
            assert e['status']=='pass'
            detail,folder=coevolution_replay.sealed(db,e['campaign_id'])
            rows[name]['evidence']={'verdict':detail['verdict'],'selected':detail['promoted'],
                'cut':detail['binding']['cut'],'lanes':detail['binding']['lanes'],
                'baseline':detail['baseline'],'training_choice':detail['training_choice'],
                'training':{k:v['measurement'] for k,v in detail['training'].items()},
                'holdout':{k:v['measurement'] for k,v in detail['holdout'].items()},
                'modeled_batch_ns':detail['modeled_batch_ns'],
                'route_trials_observed':detail['route_trials_observed'],
                'charged':e['charged_attempt_trials'],'deployment':detail['deployment']}
            if name=='mixed-ice':
                assert e['charged_attempt_trials']==20
                for field in ('binding_sha256','candidate_ids','training_choice','promoted',
                              'verdict','deployment','route_trials_observed'):
                    assert detail[field]==old[field]
    assert rows['full-gowin']['partition']['mode']=='hardware'
    assert rows['mixed-ice']['partition']['mode']=='mixed'
    assert 'coevolution' not in rows['cheap-control'] and 'coevolution' not in rows['resource-reject']
    assert rows['cheap-control']['partition']['mode']=='software'
    assert rows['resource-reject']['partition']['mode'] is None
    summary={'laboratory_id':key,'charged_attempt_trials':report['charged_attempt_trials'],
             'experiments':report['experiments'],'workloads':rows,
             'interrupted_artifacts_preserved':True,'completed_campaigns_reused':True,
             'verified_replay':True,'physical_validation':'not_run'}
    recovery.atomic(ROOT/'summary.json',summary)
    print(json.dumps(summary,indent=2,sort_keys=True),flush=True)


if __name__=='__main__':
    if len(sys.argv)>1:
        assert sys.argv[1]=='interrupt'
        interrupt(*sys.argv[2:])
    else:
        main()
