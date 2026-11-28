"""Lineage replay, normalization, budgets and negative-evidence regressions."""
import copy
import json
import os
from pathlib import Path
import pytest

from host import board, campaign as c, lineage as l, portable, recovery as r
from host.ledger import Ledger
from tests.test_campaign import plan

pytestmark=pytest.mark.skipif(os.name!='posix',reason='recovery provenance uses POSIX')


def policy(**changes):
    return {'schema':l.POLICY,'training_seeds':[42,7],'holdout_seeds':[101],
            'min_margin_ppm':100_000,'max_round_trials':4,'max_attempt_trials':12,
            'max_generations':2,**changes}


def portable_plan():
    return {'schema':c.SCHEMA,'limits':{'max_trials':4,'timeout':60,'workers':1},
            'jobs':[{'id':'fir','kind':'portable','params':{
                'target':'fir','boards':[board.ICE_BOARD],'seeds':[42]}}]}


@pytest.fixture
def lab(tmp_path,monkeypatch):
    ledger=tmp_path/'ledger.db'
    outcomes={}
    calls=[]
    def qualify(target,out,**kw):
        seed=kw['seeds'][0]; calls.append((target,seed))
        outcome=outcomes.get(seed,0.5)
        if outcome=='error': raise OSError('tool error')
        passed=outcome!='fail'
        report={'schema':1,'target':target,'seeds':kw['seeds'],'all_requested_qualified':passed,
                'boards':[{'board':bid,'device':board.board_parameters(bid)[1],
                           'family':board.board_parameters(bid)[2],
                           'clock_mhz':board.board_parameters(bid)[3],
                           'qualified':passed,'measurement':{'min_fmax_mhz':
                               board.board_parameters(bid)[3]*(1+(outcome if passed else 0))}}
                          for bid in kw['boards']]}
        out.mkdir(); c.write_json(out/'report.json',report)
        return report
    monkeypatch.setattr(portable,'qualify',qualify)
    monkeypatch.setattr(r,'tool_identity',lambda execute:{'tool':'fixture'})
    monkeypatch.setattr(r,'group_quiet',lambda folder:None)
    monkeypatch.setattr(r,'execute_attempt',lambda root,job,n,fd:r.worker(str(root),job['id'],n))
    def run(p,name):
        return r.run(p,tmp_path/name,ledger,execute=True)[1]
    return ledger,run,outcomes,calls


def start(lab,tmp_path,pol=None,p=None):
    ledger,run,_,_=lab
    key=run(portable_plan() if p is None else p,'campaign0')
    tip=l.start(ledger,key,policy() if pol is None else pol,tmp_path/'node0')
    return tip,key


def advance(lab,tmp_path,tip,n):
    ledger,run,_,_=lab
    proposal=l.generate(ledger,tip,tmp_path/f'proposal{n}')
    assert l.check(ledger,tmp_path/f'proposal{n}')
    p=proposal['next']['plan']
    child=run(p,f'campaign{n}')
    nxt=l.advance(ledger,tip,child,tmp_path/f'node{n}')
    return nxt,child


def test_three_generations(lab,tmp_path):
    ledger,_,_,calls=lab
    tip0,key0=start(lab,tmp_path)
    root=l.inspect(ledger,tip0)
    assert root['generation']==0 and root['next']['phase']=='training'
    assert root['next']['jobs'][0]['seed']==7
    tip1,key1=advance(lab,tmp_path,tip0,1)
    first=l.inspect(ledger,tip1)
    assert first['next']['phase']=='holdout' and first['next']['jobs'][0]['seed']==101
    tip2,key2=advance(lab,tmp_path,tip1,2)
    last=l.inspect(ledger,tip2)
    assert last['generation']==2 and last['charged_attempt_trials']==3
    assert [e['campaign_id'] for e in last['campaigns']]==[key0,key1,key2]
    h=last['hypotheses'][0]
    assert h['seen_seeds']==[42,7,101] and h['verdict']=='confirmed'
    assert [x['phase'] for x in h['observations']]==['training','training','holdout']
    assert last['next']['reason']=='all_hypotheses_terminal'
    assert calls==[('fir',42),('fir',7),('fir',101)]
    assert l.inspect(ledger,tip0)==root # no mutation of old nodes
    out=tmp_path/'done'
    l.generate(ledger,tip2,out)
    assert l.check(ledger,out) and not (out/'plan.json').exists()
    (out/'plan.json').write_text('{}')
    assert not l.check(ledger,out)


@pytest.mark.parametrize('outcome,verdict',[('fail','qualification_failed'),('error','inconclusive'),(0.01,'falsified_margin')])
def test_negative_evidence_stops(lab,tmp_path,outcome,verdict):
    ledger,_,outcomes,calls=lab
    tip,_=start(lab,tmp_path)
    outcomes[7]=outcome
    next_tip,_=advance(lab,tmp_path,tip,1)
    state=l.inspect(ledger,next_tip)
    assert state['hypotheses'][0]['verdict']==verdict
    assert state['hypotheses'][0]['seen_seeds']==[42,7]
    assert state['next']['reason']=='all_hypotheses_terminal'
    assert calls==[('fir',42),('fir',7)]


@pytest.mark.parametrize('changes,reason',[
    ({'max_generations':0},'generation_limit'),
    ({'max_attempt_trials':2},'attempt_budget')])
def test_limits(lab,tmp_path,changes,reason):
    ledger,_,_,_=lab
    tip,_=start(lab,tmp_path,policy(**changes))
    p=l.inspect(ledger,tip)['next']
    assert p['status']=='stopped' and p['reason']==reason and p['plan'] is None


def test_whole_round_budget(lab,tmp_path):
    ledger,_,_,_=lab
    p=portable_plan()
    second=copy.deepcopy(p['jobs'][0]); second['id']='other'
    second['params']['target']='cpu-pipelined'
    p['jobs'].append(second)
    tip,_=start(lab,tmp_path,policy(max_round_trials=1),p)
    proposal=l.inspect(ledger,tip)['next']
    assert proposal['reason']=='round_budget' and proposal['plan'] is None


@pytest.mark.parametrize('changes',[
    {'schema':'bad'},{'holdout_seeds':[42]},{'training_seeds':[42,42]},
    {'min_margin_ppm':True},{'max_round_trials':0},{'max_attempt_trials':4097},
    {'max_generations':16},{'unexpected':True}])
def test_invalid_policy(changes):
    with pytest.raises(ValueError): l.policy(policy(**changes))


def test_root_phase_and_duplicates(lab,tmp_path):
    ledger,run,_,_=lab
    p=portable_plan()
    p['jobs'][0]['params']['seeds']=[101]
    key=run(p,'holdout')
    with pytest.raises(ValueError,match='wrong-phase'):
        l.start(ledger,key,policy(),tmp_path/'bad')
    p=portable_plan()
    second=copy.deepcopy(p['jobs'][0]); second['id']='duplicate'
    second['params']['seeds']=[7]
    p['jobs'].append(second)
    key=run(p,'duplicate')
    with pytest.raises(ValueError,match='duplicate normalized'):
        l.start(ledger,key,policy(),tmp_path/'bad')
    with pytest.raises(ValueError,match='root exceeds'):
        l.start(ledger,key,policy(max_attempt_trials=1),tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


def test_semantic_identity():
    jobs,_=c.normalize(plan())
    dot,port,pcb,joint=jobs
    alt=copy.deepcopy(dot)
    alt['id']='another'; alt['params']['seeds']=[7]
    alt['params']['kernel'].update(signed=True,fraction=0,coefficients=[],output_width=None)
    alt['params'].update(seed=20261128,optimized=False)
    assert l.identity(alt)==l.identity(dot)
    alt['params']['count']+=1
    assert l.identity(alt)!=l.identity(dot)
    alt=copy.deepcopy(port)
    alt['params']['boards'].reverse()
    assert l.identity(alt)==l.identity(port)
    alt['params']['boards'].pop()
    assert l.identity(alt)!=l.identity(port)
    alt=copy.deepcopy(joint)
    alt['params']['training'][0]+='\n; an irrelevant comment'
    alt['params']['seeds']=[101]
    assert l.identity(alt)==l.identity(joint)
    alt['params']['training'],alt['params']['holdout']=alt['params']['holdout'],alt['params']['training']
    assert l.identity(alt)!=l.identity(joint)
    with pytest.raises(ValueError,match='handoff'): l.identity(pcb)


def test_wrong_child_and_tool_drift(lab,tmp_path,monkeypatch):
    ledger,run,_,_=lab
    tip,root_key=start(lab,tmp_path)
    with pytest.raises(ValueError,match='does not match'):
        l.advance(ledger,tip,root_key,tmp_path/'bad')
    p=l.inspect(ledger,tip)['next']['plan']
    wrong=copy.deepcopy(p); wrong['jobs'][0]['params']['seeds']=[42]
    wrong_key=run(wrong,'wrong')
    with pytest.raises(ValueError,match='does not match'):
        l.advance(ledger,tip,wrong_key,tmp_path/'bad')
    monkeypatch.setattr(r,'tool_identity',lambda execute:{'tool':'other'})
    child=run(p,'changed')
    with pytest.raises(ValueError,match='tool identity'):
        l.advance(ledger,tip,child,tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


@pytest.mark.parametrize('damage',['node','campaign','extra_dir'])
def test_ancestor_damage(lab,tmp_path,damage):
    ledger,_,_,_=lab
    tip,_=start(lab,tmp_path)
    child,_=advance(lab,tmp_path,tip,1)
    if damage=='node':
        (tmp_path/'node0/report.json').write_text('{}')
    elif damage=='campaign':
        (tmp_path/'campaign0/attempts/fir/1/fir/report.json').write_text('{}')
    else:
        (tmp_path/'node0/extra').mkdir()
    with pytest.raises(ValueError): l.inspect(ledger,child)


@pytest.mark.parametrize('damage',['policy','proposal','evidence','root_proposal'])
def test_sealed_but_inconsistent_node(lab,tmp_path,damage):
    ledger,_,_,_=lab
    tip,_=start(lab,tmp_path)
    child,_=advance(lab,tmp_path,tip,1)
    record=l.node(Ledger(ledger),tip if damage=='root_proposal' else child)
    if damage=='policy': record['policy']['min_margin_ppm']+=1
    elif damage=='proposal': record['proposal']['jobs'][0]['seed']=42
    elif damage=='evidence': record['campaign']['report_sha256']='bad'
    else: record['proposal']={}
    folder=tmp_path/'forged'; folder.mkdir()
    r.atomic(folder/'report.json',record)
    forged=Ledger(ledger).record('lineage',folder)
    with pytest.raises(ValueError): l.inspect(ledger,forged)


def test_legacy_and_preview_rejected(lab,tmp_path):
    ledger,_,_,_=lab
    p=portable_plan()
    _,legacy=c.run(p,tmp_path/'legacy',ledger,execute=True)
    with pytest.raises(ValueError,match='requires executed recovery'):
        l.start(ledger,legacy,policy(),tmp_path/'bad')
    _,preview=r.run(p,tmp_path/'preview',ledger)
    with pytest.raises(ValueError,match='executed'):
        l.start(ledger,preview,policy(),tmp_path/'bad')


def test_proposal_tamper_and_paths(lab,tmp_path):
    ledger,_,_,_=lab
    tip,_=start(lab,tmp_path)
    out=tmp_path/'proposal'; l.generate(ledger,tip,out)
    assert l.check(ledger,out)
    p=r.read(out/'plan.json'); p['jobs'][0]['params']['seeds']=[42]; r.atomic(out/'plan.json',p)
    assert not l.check(ledger,out)
    data=r.read(out/'proposal.json'); data['next']['reason']='forged'; r.atomic(out/'proposal.json',data)
    assert not l.check(ledger,out)
    with pytest.raises(ValueError,match='overlaps'): l.generate(ledger,tip,tmp_path/'node0/nested')
    with pytest.raises(ValueError,match='overlaps'): l.generate(ledger,tip,ledger)
    with pytest.raises(FileExistsError): l.generate(ledger,tip,out)
    with pytest.raises(ValueError,match='invalid lineage'): l.inspect(ledger,'bad')
    with pytest.raises(ValueError,match='unknown or damaged'): l.inspect(ledger,'0'*64)


def test_cli(lab,tmp_path,capsys):
    ledger,run,_,_=lab
    key=run(portable_plan(),'campaign0')
    pol=tmp_path/'policy.json'; r.atomic(pol,policy())
    base=['--ledger',str(ledger)]
    assert l.main(base+['start','--campaign',key,'--policy',str(pol),'--out',str(tmp_path/'node0')])==0
    tip=json.loads(capsys.readouterr().out)['lineage_id']
    assert l.main(base+['inspect','--tip',tip])==0
    p=json.loads(capsys.readouterr().out)
    out=tmp_path/'proposal'
    assert l.main(base+['generate','--tip',tip,'--out',str(out)])==0
    capsys.readouterr()
    assert l.main(base+['check','--out',str(out)])==0
    assert json.loads(capsys.readouterr().out)['proposal_verified']
    child=run(p['next']['plan'],'campaign1')
    assert l.main(base+['advance','--parent',tip,'--campaign',child,'--out',str(tmp_path/'node1')])==0
    assert json.loads(capsys.readouterr().out)['lineage_id']
    data=r.read(out/'proposal.json'); data['next']['status']='bad'; r.atomic(out/'proposal.json',data)
    assert l.main(base+['check','--out',str(out)])==1


def test_cycle_and_depth_guard(lab,tmp_path,monkeypatch):
    ledger,_,_,_=lab
    tip,_=start(lab,tmp_path)
    monkeypatch.setattr(l,'node',lambda ledger,key:{'parent':key})
    with pytest.raises(ValueError,match='cyclic'): l.inspect(ledger,tip)
    monkeypatch.setattr(l,'node',lambda ledger,key:{'parent':format(int(key,16)+1,'064x')})
    with pytest.raises(ValueError,match='excessive'): l.inspect(ledger,'0'*64)
