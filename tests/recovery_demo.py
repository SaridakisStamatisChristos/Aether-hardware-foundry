"""Real pinned-tool recovery demonstration: terminate after real job output, before journaling."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from host import campaign, recovery, adaptive
from host.ledger import Ledger


def child(plan_path, root, ledger):
    original=recovery.execute_attempt
    def cut(out,job,number,fd):
        original(out,job,number,fd)
        if job['id']=='second':
            # Real worker exited successfully; controller dies before manifest commit.
            os._exit(73)
    recovery.execute_attempt=cut
    recovery.run(json.loads(plan_path.read_text()),root,ledger,execute=True)
    raise AssertionError('interruption not reached')


def main():
    root=Path('build/recovery-demo').resolve()
    root.mkdir(exist_ok=False)
    ledger=root/'ledger.db'
    plan_path=root/'plan.json'
    job={'kind':'portable','params':{'target':'fir','boards':['icebreaker_usb'],'seeds':[42]}}
    plan={'schema':campaign.SCHEMA,'limits':{'max_trials':2,'timeout':600,'workers':1},
          'jobs':[{'id':'first',**job},{'id':'second',**job,'depends_on':['first']}]}
    recovery.atomic(plan_path,plan)
    out=root/'resumed'
    p=subprocess.run([sys.executable,'-m','tests.recovery_demo','child',str(plan_path),str(out),str(ledger)])
    assert p.returncode==73, p.returncode
    assert not Ledger(ledger).list()
    journal=recovery.load(out)
    assert [e['state'] for e in journal['jobs']]==['pass','running']
    completed=recovery.inventory(out/'attempts/first/1')
    abandoned=recovery.inventory(out/'attempts/second/1')
    assert (out/'attempts/second/1/result.json').is_file()
    report,key=recovery.run(plan,out,ledger,execute=True,resume=True)
    assert report['status']=='pass' and campaign.verify(ledger,key)
    assert recovery.inventory(out/'attempts/first/1')==completed
    assert recovery.inventory(out/'attempts/second/1')==abandoned
    journal=recovery.load(out)
    assert [a['state'] for a in journal['jobs'][0]['attempts']]==['completed']
    assert [a['state'] for a in journal['jobs'][1]['attempts']]==['interrupted','completed']
    assert report['recovery']['charged_route_trials']==3
    clean,clean_key=campaign.run(plan,root/'clean',ledger,execute=True)
    assert clean['status']==report['status']=='pass' and campaign.verify(ledger,clean_key)
    for x,y in zip(clean['jobs'],report['jobs'],strict=True):
        assert (x['id'],x['kind'],x['status'])==(y['id'],y['kind'],y['status'])
        a=json.loads((root/'clean'/x['report']).read_text())
        b=json.loads((out/y['report']).read_text())
        assert a['all_requested_qualified']==b['all_requested_qualified'] is True
        assert a['target']==b['target'] and a['seeds']==b['seeds']
        for aa,bb in zip(a['boards'],b['boards'],strict=True):
            assert aa['board']==bb['board'] and aa['qualified']==bb['qualified'] is True
            assert aa['measurement']==bb['measurement']
    assert recovery.run(plan,out,ledger,execute=True,resume=True)==(report,key)
    proposal=adaptive.derive(ledger,key,budget=2,pool=[42,7])
    assert proposal['status']=='planned' and proposal['routing_trials_bound']==2
    assert all(j['params']['seeds']==[7] for j in proposal['plan']['jobs'])
    oracle=adaptive.derive(ledger,clean_key,budget=2,pool=[42,7])
    assert proposal['plan']==oracle['plan'] and proposal['decisions']==oracle['decisions']
    assert all(row['decision']=='schedule' for row in proposal['decisions'])
    print(json.dumps({'recovery_campaign_id':key,'clean_campaign_id':clean_key,
                      'actual_recovery_attempts':3,'logical_trials':2,
                      'completed_job_reused':True,'interrupted_artifacts_preserved':True,
                      'semantic_outcome_matches':True},sort_keys=True))


if __name__=='__main__':
    if len(sys.argv)>1:
        child(*(Path(x) for x in sys.argv[2:]))
    else:
        main()
