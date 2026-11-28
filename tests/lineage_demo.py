"""Pinned FPGA three-generation training/holdout lineage exercise."""
import json
from pathlib import Path
from host import board, campaign, lineage, recovery


def main():
    root=Path('build/lineage-demo').resolve()
    root.mkdir(exist_ok=False)
    ledger=root/'ledger.db'
    plan={'schema':campaign.SCHEMA,'limits':{'max_trials':1,'timeout':600,'workers':1},
          'jobs':[{'id':'fir','kind':'portable','params':{'target':'fir',
                   'boards':[board.ICE_BOARD],'seeds':[42]}}]}
    pol={'schema':lineage.POLICY,'training_seeds':[42,7],'holdout_seeds':[101],
         'min_margin_ppm':0,'max_round_trials':1,'max_attempt_trials':5,'max_generations':2}
    report,key=recovery.run(plan,root/'campaign0',ledger,execute=True)
    assert report['status']=='pass'
    tip=lineage.start(ledger,key,pol,root/'node0')
    for n,seed,phase in ((1,7,'training'),(2,101,'holdout')):
        out=root/f'proposal{n}'
        p=lineage.generate(ledger,tip,out)
        assert lineage.check(ledger,out)
        assert p['next']['phase']==phase and p['next']['jobs'][0]['seed']==seed
        assert p['next']['logical_route_trials']==1 and p['next']['reserved_attempt_trials']==2
        report,key=recovery.run(p['next']['plan'],root/f'campaign{n}',ledger,execute=True)
        assert report['status']=='pass' and campaign.verify(ledger,key)
        tip=lineage.advance(ledger,tip,key,root/f'node{n}')
    last=lineage.inspect(ledger,tip)
    assert last['generation']==2 and last['charged_attempt_trials']==3
    h=last['hypotheses'][0]
    assert h['seen_seeds']==[42,7,101] and h['verdict']=='confirmed'
    assert last['next']['reason']=='all_hypotheses_terminal'
    assert len({e['campaign_id'] for e in last['campaigns']})==3
    assert all(o['minimum_margin']>=0 for o in h['observations'])
    recovery.atomic(root/'result.json',last)
    print(json.dumps({'lineage_id':tip,'actual_generations':3,'distinct_seeds':h['seen_seeds'],
                      'minimum_margins':[o['minimum_margin'] for o in h['observations']],
                      'charged_attempt_trials':last['charged_attempt_trials'],
                      'verdict':h['verdict'],'holdout_separate':True,'ancestry_replayed':True}))


if __name__=='__main__':
    main()
