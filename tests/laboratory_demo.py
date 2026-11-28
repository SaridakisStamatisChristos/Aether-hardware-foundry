"""Run a real autonomous laboratory, interrupt a qualified mixed attempt, resume."""
import json
import os
from pathlib import Path
import subprocess
import sys
from host import campaign, laboratory as lab, recovery
from host.ledger import Ledger


def interrupted(root,db,cfg):
    original=recovery.execute_attempt
    def cut(folder,job,number,fd):
        original(folder,job,number,fd)
        if job['kind']=='partition':
            # Real worker, RTL and routing have finished, but no attempt commit.
            os._exit(73)
    recovery.execute_attempt=cut
    lab.run(json.loads(Path(cfg).read_text()),root,db)
    raise AssertionError('partition interruption was not reached')


def main():
    root=Path('build/autonomous-laboratory-demo').resolve()
    root.mkdir(exist_ok=False)
    db=root/'ledger.db'; work=root/'lab'; cfg=Path('examples/laboratory.json').resolve()
    proc=subprocess.run([sys.executable,'-m','tests.laboratory_demo','interrupt',
                         str(work),str(db),str(cfg)],check=False)
    assert proc.returncode==73
    interrupted_attempt=work/'campaign-003/attempts/experiment/1'
    before=recovery.inventory(interrupted_attempt)
    assert (interrupted_attempt/'experiment/report.json').is_file()
    completed_before=[x['id'] for x in Ledger(db).list() if x['kind']=='campaign']
    assert len(completed_before)==3
    report,key=lab.run(json.loads(cfg.read_text()),work,db,resume=True)
    assert report['stop_reason']=='workload_frontier_exhausted'
    assert report['experiments']==6
    assert [e['action']['phase'] for e in report['events']]==[
        'root','lineage','lineage','partition','evolution','partition']
    assert all(e['status']=='pass' for e in report['events'])
    assert {e['campaign_id'] for e in report['events'][:3]}==set(completed_before)
    assert report['events'][3]['result']['mode']=='mixed'
    assert report['events'][4]['result']['verdict'] in ('confirmed_improvement','no_confirmed_improvement')
    assert report['events'][5]['result']['mode']=='software'
    assert report['hypotheses'][0]['seen_seeds']==[42,7,101]
    assert report['hypotheses'][0]['verdict']=='confirmed'
    assert report['charged_attempt_trials']==17
    assert report['charged_attempt_trials']<=report['max_attempt_trials']
    assert report['events'][3]['charged_attempt_trials']==4
    assert recovery.inventory(interrupted_attempt)==before
    assert Ledger(db).verify(key) and all(campaign.verify(db,e['campaign_id']) for e in report['events'])
    assert lab.run(json.loads(cfg.read_text()),work,db,resume=True,verify_only=True)==(report,key)
    recovery.atomic(root/'result.json',report)
    print(json.dumps({'laboratory_id':key,'experiments':report['experiments'],
        'charged_attempt_trials':report['charged_attempt_trials'],
        'max_attempt_trials':report['max_attempt_trials'],'stop_reason':report['stop_reason'],
        'phases':[e['action']['phase'] for e in report['events']],
        'hypothesis':report['hypotheses'][0]['verdict'],
        'partition':report['events'][3]['result'],
        'evolution':report['events'][4]['result'],
        'cpu_only_control':report['events'][5]['result']['mode'],
        'interrupted_partition_artifacts_preserved':True,'completed_campaigns_reused':True,
        'verified_replay':True,'physical_validation':'not_run'}))


if __name__=='__main__':
    if len(sys.argv)>1:
        assert sys.argv[1]=='interrupt'
        interrupted(*sys.argv[2:])
    else:
        main()
