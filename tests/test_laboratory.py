"""Adversarial laboratory replay and unified recovery integration."""
import copy
import json
import os
from pathlib import Path
import pytest

from host import adaptive, board, campaign as c, laboratory as lab, lineage, partition, portable, recovery as r
from host.ledger import Ledger
from tests.test_portable import mock_stage
from tests.test_recovery import Cut

pytestmark=pytest.mark.skipif(os.name!='posix',reason='POSIX recovery backend')


def config():
    p=json.loads((board.ROOT/'examples/laboratory.json').read_text())
    for w in p['workloads']:
        w['partition']['width']=4
        w['partition']['max_packed_bits']=8
        w['partition']['timeout']=60
        if 'evolution' in w:
            w['evolution']['width']=4
            w['evolution']['timeout']=60
            w['evolution']['candidate_cap']=3
            w['evolution']['route_budget']=8
            w['evolution']['search_budget']=16
            w['evolution']['generations']=2
    p['root_plan']['limits']['timeout']=60
    return p


@pytest.fixture
def fixture(tmp_path,monkeypatch):
    outcomes={}; calls=[]
    def qualify(target,out,**kw):
        seed=kw['seeds'][0]; calls.append(('portable',seed))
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
    monkeypatch.setattr(r,'tool_identity',lambda execute:{'fixture':execute})
    monkeypatch.setattr(r,'group_quiet',lambda folder:None)
    def worker(root,job,n,fd):
        r.worker(str(root),job['id'],n)
    monkeypatch.setattr(r,'execute_attempt',worker)
    def stage(folder,name,args,timeout):
        if name=='route': calls.append(('route',folder.name))
        return mock_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    return tmp_path/'lab',tmp_path/'ledger.db',outcomes,calls,worker


def run(fixture,p=None,**kw):
    return lab.run(config() if p is None else p,fixture[0],fixture[1],**kw)


def test_integrated_autonomous_run(fixture):
    root,db,_,calls,_=fixture
    p=config(); report,key=run(fixture,p)
    assert report['stop_reason']=='workload_frontier_exhausted'
    assert report['experiments']==6
    assert [e['action']['phase'] for e in report['events']]==[
        'root','lineage','lineage','partition','evolution','partition']
    assert [e['action'].get('workload') for e in report['events'][3:]]==[
        'hybrid','hybrid','cheap-control']
    assert report['events'][3]['result']['mode']=='mixed'
    assert report['events'][4]['result']['verdict']=='no_confirmed_improvement'
    assert report['events'][5]['result']['mode']=='software'
    assert report['hypotheses'][0]['seen_seeds']==[42,7,101]
    assert report['hypotheses'][0]['verdict']=='confirmed'
    assert report['charged_attempt_trials']==3+2+8
    assert report['charged_attempt_trials']<=p['max_attempt_trials']
    assert Ledger(db).verify(key)
    assert len(Ledger(db).list())==10
    assert all(c.verify(db,e['campaign_id']) for e in report['events'])
    assert calls[:3]==[('portable',42),('portable',7),('portable',101)]
    before=list(calls); inventory=r.inventory(root)
    assert run(fixture,p,resume=True)==(report,key)
    assert run(fixture,p,resume=True,verify_only=True)==(report,key)
    assert calls==before and r.inventory(root)==inventory


def test_pause_and_resume(fixture):
    root,db,_,calls,_=fixture
    report,key=run(fixture,max_steps=0)
    assert report['status']=='paused' and report['experiments']==0 and key is None
    assert not calls
    report,key=run(fixture,resume=True,max_steps=2)
    assert report['status']=='paused' and report['experiments']==2
    assert calls==[('portable',42),('portable',7)]
    with pytest.raises(ValueError,match='not sealed'): run(fixture,resume=True,verify_only=True)
    report,key=run(fixture,resume=True)
    assert report['experiments']==6 and Ledger(db).verify(key)
    assert calls.count(('portable',42))==1 and calls.count(('portable',7))==1


def test_interrupt_expression_attempt(fixture,monkeypatch):
    root,db,_,calls,worker=fixture
    def cut(root,job,n,fd):
        worker(root,job,n,fd)
        if job['kind']=='partition': raise Cut()
    monkeypatch.setattr(r,'execute_attempt',cut)
    with pytest.raises(Cut): run(fixture)
    assert len([x for x in Ledger(db).list() if x['kind']=='campaign'])==3
    folder=root/'campaign-003/attempts/experiment/1'
    before=r.inventory(folder)
    monkeypatch.setattr(r,'execute_attempt',worker)
    report,key=run(fixture,resume=True)
    assert report['events'][3]['charged_attempt_trials']==4
    assert report['charged_attempt_trials']==15
    assert r.inventory(folder)==before and Ledger(db).verify(key)
    assert calls.count(('portable',42))==1
    j=r.load(root/'campaign-003')
    assert [a['state'] for a in j['jobs'][0]['attempts']]==['interrupted','completed']


@pytest.mark.parametrize('kind',['lineage','laboratory'])
def test_cut_after_record_file(fixture,monkeypatch,kind):
    root,db,_,calls,_=fixture
    old=Ledger.record
    def cut(self,k,folder):
        if k==kind: raise Cut()
        return old(self,k,folder)
    monkeypatch.setattr(Ledger,'record',cut)
    with pytest.raises(Cut): run(fixture)
    before=list(calls)
    monkeypatch.setattr(Ledger,'record',old)
    report,key=run(fixture,resume=True)
    assert report['experiments']==6 and Ledger(db).verify(key)
    assert calls.count(('portable',42))==1
    if kind=='laboratory': assert calls==before


@pytest.mark.parametrize('changes,reason,n',[
    ({'max_experiments':1},'experiment_limit',1),
    ({'max_attempt_trials':5},'attempt_budget',3)])
def test_stop_before_dispatch(fixture,changes,reason,n):
    p=config(); p.update(changes)
    report,key=run(fixture,p)
    assert report['stop_reason']==reason and report['experiments']==n
    assert not any(k=='route' for k,_ in fixture[3])
    assert Ledger(fixture[1]).verify(key)


@pytest.mark.parametrize('outcome',['fail','error',0.0])
def test_negative_lineage(fixture,outcome):
    p=config(); p['lineage_policy']['min_margin_ppm']=100_000
    fixture[2][42]=outcome
    report,key=run(fixture,p)
    assert report['stop_reason']=='no_confirmed_lineage'
    assert report['experiments']==1 and fixture[3]==[('portable',42)]
    assert Ledger(fixture[1]).verify(key)


def test_failed_partition_does_not_promote_or_retry(fixture,monkeypatch):
    def stage(folder,name,args,timeout):
        if name=='composition': return {'status':'fail'}
        return mock_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    report,_=run(fixture)
    assert [e['action']['phase'] for e in report['events']]==[
        'root','lineage','lineage','partition','partition']
    assert report['events'][3]['status']=='fail'
    assert report['events'][3]['result']['mode'] is None
    assert report['events'][4]['result']['mode']=='software'


@pytest.mark.parametrize('damage',['campaign','node','final','policy','tool','future','foreign','missing'])
def test_replay_rejects_damage(fixture,monkeypatch,damage):
    root,db,_,calls,_=fixture
    p=config(); report,key=run(fixture,p)
    if damage=='campaign': (root/'campaign-000/report.json').write_text('{}')
    elif damage=='node': (root/'lineage-000/report.json').write_text('{}')
    elif damage=='final': (root/'final/report.json').write_text('{}')
    elif damage=='policy': p['max_experiments']-=1
    elif damage=='tool': monkeypatch.setattr(r,'tool_identity',lambda execute:{'other':True})
    elif damage=='future': (root/'campaign-006').mkdir()
    elif damage=='foreign': (root/'foreign').mkdir()
    else:
        import shutil
        shutil.rmtree(root/'campaign-001')
    before=list(calls)
    with pytest.raises(ValueError): run(fixture,p,resume=True)
    assert calls==before


@pytest.mark.parametrize('damage',['schema','budget','root_phase','duplicate_root','empty','id','duplicate','mismatch'])
def test_invalid_config(fixture,damage):
    p=config(); root,db,*_=fixture
    if damage=='schema': p['schema']='bad'
    elif damage=='budget': p['max_attempt_trials']=1
    elif damage=='root_phase': p['root_plan']['jobs'][0]['params']['seeds']=[101]
    elif damage=='duplicate_root':
        j=copy.deepcopy(p['root_plan']['jobs'][0]); j['id']='other'; p['root_plan']['jobs'].append(j)
        p['root_plan']['limits']['max_trials']=2
    elif damage=='empty': p['workloads']=[]
    elif damage=='id': p['workloads'][0]['id']='../bad'
    elif damage=='duplicate':
        w=copy.deepcopy(p['workloads'][0]); w['id']='other'; p['workloads'].append(w)
    else: p['workloads'][0]['evolution']['expression']='a+b'
    with pytest.raises(ValueError): run(fixture,p)
    assert not root.exists() and not db.exists()


def test_paths_and_modes(fixture):
    root,db,*_=fixture
    p=config()
    with pytest.raises(ValueError): lab.run(p,root,root/'db')
    with pytest.raises(ValueError): run(fixture,resume=True)
    with pytest.raises(ValueError): run(fixture,resume=1)
    with pytest.raises(ValueError): run(fixture,verify_only=True)
    with pytest.raises(ValueError): run(fixture,max_steps=-1)
    run(fixture,max_steps=0)
    with pytest.raises(FileExistsError): run(fixture)
    with pytest.raises(ValueError): run(fixture,resume=True,verify_only=True,max_steps=1)
    with pytest.raises(ValueError,match='writer'):
        with r.lock(root.with_name('.'+root.name+'.laboratory.lock')):
            run(fixture,resume=True)


@pytest.mark.parametrize('kind',['partition','evolution'])
def test_expression_campaign_preview_and_adaptive_guard(fixture,tmp_path,kind):
    p=config()['workloads'][0][kind]
    plan=lab.single_plan(kind,p)
    db=fixture[1]
    report,key=r.run(plan,tmp_path/'preview',db)
    assert report['status']=='preview' and c.verify(db,key)
    report,key=r.run(plan,tmp_path/'executed',db,execute=True)
    assert report['status']=='pass' and c.verify(db,key)
    assert adaptive.derive(db,key)['status']=='exhausted'
    with pytest.raises(ValueError,match='own confirmation'):
        lineage.campaign_evidence(Ledger(db),key)
    plan['limits']['workers']=2
    with pytest.raises(ValueError,match='matching timeout'): c.normalize(plan)


def test_cli(fixture,tmp_path,capsys):
    p=config(); root,db,*_=fixture
    cfg=tmp_path/'config.json'; r.atomic(cfg,p)
    args=['--config',str(cfg),'--out',str(root),'--ledger',str(db)]
    assert lab.main(args+['--execute','--max-steps','1'])==0
    assert json.loads(capsys.readouterr().out)['report']['status']=='paused'
    assert lab.main(args+['--execute','--resume'])==0
    key=json.loads(capsys.readouterr().out)['laboratory_id']
    assert lab.main(args+['--verify'])==0
    assert json.loads(capsys.readouterr().out)['laboratory_id']==key
    with pytest.raises(SystemExit): lab.main(args+['--verify','--max-steps','1'])


@pytest.mark.parametrize('kind,field,value',[
    ('partition','deployment_choice',{'mode':'hardware'}),
    ('partition','route_trials_observed',99),
    ('evolution','promoted','forged'),
    ('evolution','training_choice','forged'),
    ('evolution','physical_validation','pass')])
def test_nested_report_contract(fixture,tmp_path,kind,field,value):
    raw=config()['workloads'][0][kind]
    plan=lab.single_plan(kind,raw)
    db=fixture[1]; root=tmp_path/'experiment'
    report,key=r.run(plan,root,db,execute=True)
    assert report['status']=='pass'
    job=c.normalize(plan)[0][0]
    detail=r.read(root/report['jobs'][0]['report'])
    folder=(root/report['jobs'][0]['report']).parent
    with pytest.raises(ValueError):
        c.qualification_status(kind,{**detail,field:value},folder,True,job=job)


def test_wrong_future_slot_before_dispatch(fixture):
    root,db,_,calls,_=fixture
    run(fixture,max_steps=0)
    (root/'campaign-001').mkdir()
    with pytest.raises(ValueError,match='gap'): run(fixture,resume=True)
    assert not calls


def test_wrong_slot_kind(fixture):
    root,db,_,calls,_=fixture
    run(fixture,max_steps=0)
    folder=root/'campaign-000'; folder.mkdir()
    r.atomic(folder/'report.json',{})
    Ledger(db).record('benchmark',folder)
    with pytest.raises(ValueError,match='wrong-kind'): run(fixture,resume=True)
    assert not calls


def test_root_rejects_expression_job(fixture):
    p=config()
    p['root_plan']=lab.single_plan('partition',p['workloads'][0]['partition'])
    with pytest.raises(ValueError,match='root must contain'): run(fixture,p)
    assert not fixture[0].exists()


def test_platform_guard(fixture,monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(lab,'os',SimpleNamespace(name='nt'))
    with pytest.raises(ValueError,match='POSIX'): run(fixture)


def test_missing_root_and_nested_sealed_path(fixture,tmp_path):
    root,db,*_=fixture
    Ledger(db)
    with pytest.raises(ValueError,match='missing laboratory root'): run(fixture,resume=True)
    sealed=tmp_path/'sealed'; sealed.mkdir()
    r.atomic(sealed/'report.json',{})
    Ledger(db).record('benchmark',sealed)
    with pytest.raises(ValueError,match='overlaps sealed'):
        lab.run(config(),sealed/'nested',db)
    future=root/'nested'; future.mkdir(parents=True)
    r.atomic(future/'report.json',{})
    Ledger(db).record('benchmark',future)
    # A recorded descendant remains even when its directory is missing.
    import shutil
    shutil.rmtree(root)
    with pytest.raises(ValueError,match='existing evidence'): run(fixture)


@pytest.mark.parametrize('bad',['final_file','slot_file','out_of_range','nested_record','alien_record',
                                 'wrong_kind','missing_node_slot','later_lock','partial_final',
                                 'extra_after_stop','lock_after_stop','node_before_campaign'])
def test_layout_and_order_fail_closed(fixture,bad):
    root,db,_,calls,_=fixture
    p=config(); run(fixture,p,max_steps=0)
    ledger=Ledger(db)
    if bad=='final_file': (root/'final').write_text('x')
    elif bad=='slot_file': (root/'campaign-000').write_text('x')
    elif bad=='out_of_range': (root/'campaign-008').mkdir()
    elif bad=='nested_record':
        folder=root/'campaign-000/nested'; folder.mkdir(parents=True)
        r.atomic(folder/'report.json',{}); ledger.record('campaign',folder)
    elif bad=='alien_record':
        # The path is not a known slot; even missing files cannot hide the row.
        folder=root/'alien'; folder.mkdir()
        r.atomic(folder/'report.json',{}); ledger.record('campaign',folder)
        import shutil
        shutil.rmtree(folder)
    elif bad=='wrong_kind':
        folder=root/'lineage-000'; folder.mkdir()
        r.atomic(folder/'report.json',{}); ledger.record('campaign',folder)
    elif bad=='missing_node_slot':
        (root/'lineage-000').mkdir()
    elif bad=='later_lock': (root/'.campaign-002.recovery.lock').touch()
    elif bad=='partial_final': (root/'final').mkdir()
    elif bad in ('extra_after_stop','lock_after_stop'):
        run(fixture,p,resume=True)
        if bad=='extra_after_stop': (root/'campaign-006').mkdir()
        else: (root/'.campaign-006.recovery.lock').touch()
    else:
        (root/'campaign-000').mkdir(); (root/'lineage-000').mkdir()
    before=list(calls)
    with pytest.raises(ValueError): run(fixture,p,resume=True)
    assert calls==before


def test_sealed_record_replay_mismatch(fixture):
    root,db,_,calls,_=fixture
    p=config(); run(fixture,p,max_steps=1)
    # Create a separate validly sealed record with deliberately wrong semantics.
    folder=root/'foreign-record'; folder.mkdir()
    r.atomic(folder/'report.json',{'wrong':True})
    ledger=Ledger(db); key=ledger.record('laboratory',folder)
    assert ledger.verify(key)
    with pytest.raises(ValueError,match='replay mismatch'):
        lab.exact_record(ledger,folder,'laboratory',{'expected':True})
    with pytest.raises(ValueError,match='wrong ledger kind'):
        lab.lookup(ledger,folder,'campaign')


def test_record_partial_reconciliation(fixture,tmp_path,monkeypatch):
    _,db,*_=fixture
    ledger=Ledger(db); folder=tmp_path/'record'; folder.mkdir()
    record={'status':'stopped'}
    with pytest.raises(ValueError,match='unsealed'):
        lab.exact_record(ledger,folder,'laboratory',record,verify_only=True)
    (folder/'foreign').touch()
    with pytest.raises(ValueError,match='unexpected partial'):
        lab.exact_record(ledger,folder,'laboratory',record)
    (folder/'foreign').unlink()
    r.atomic(folder/'report.json',record)
    (folder/'report.json.tmp').write_text('incomplete')
    key=lab.exact_record(ledger,folder,'laboratory',record)
    assert ledger.verify(key) and not (folder/'report.json.tmp').exists()
    (folder/'extra-empty').mkdir()
    assert ledger.verify(key)
    with pytest.raises(ValueError,match='damaged'):
        lab.exact_record(ledger,folder,'laboratory',record)
    bad=tmp_path/'bad-record'
    monkeypatch.setattr(Ledger,'verify',lambda *args:False)
    with pytest.raises(RuntimeError,match='seal failed'):
        lab.exact_record(ledger,bad,'laboratory',record)


def test_pause_exposes_unsealed_reservation(fixture,monkeypatch):
    root,db,_,calls,worker=fixture
    def cut(root,job,n,fd):
        worker(root,job,n,fd)
        if job['kind']=='partition': raise Cut()
    monkeypatch.setattr(r,'execute_attempt',cut)
    with pytest.raises(Cut): run(fixture)
    before=list(calls)
    paused,key=run(fixture,resume=True,max_steps=0)
    assert key is None and paused['experiments']==3
    assert paused['charged_attempt_trials']==3
    assert paused['unsealed_attempt_reservation']==4
    assert calls==before
    monkeypatch.setattr(r,'execute_attempt',worker)
    done,_=run(fixture,resume=True)
    assert done['events'][3]['charged_attempt_trials']==4


def test_final_seal_never_recreates_missing_lineage(fixture,monkeypatch):
    root,db,_,calls,_=fixture
    report,key=run(fixture)
    original=lab.lookup
    def missing(ledger,folder,kind):
        if folder.name=='lineage-000': return None
        return original(ledger,folder,kind)
    monkeypatch.setattr(lab,'lookup',missing)
    before=list(calls)
    with pytest.raises(ValueError,match='unsealed'):
        run(fixture,resume=True)
    assert calls==before and Ledger(db).verify(key)


def test_campaign_plan_provenance_and_charge(fixture):
    root,db,_,_,_=fixture
    p=config(); run(fixture,p,max_steps=1)
    ledger=Ledger(db); folder=root/'campaign-000'
    env=r.read(root/'identity.json')
    bad=copy.deepcopy(p['root_plan']); bad['jobs'][0]['params']['seeds']=[7]
    with pytest.raises(ValueError,match='plan identity'):
        lab.evidence(ledger,folder,bad,env)
    with pytest.raises(ValueError,match='provenance'):
        lab.evidence(ledger,folder,p['root_plan'],{**env,'toolchain':{}})
    key,report=lab.evidence(ledger,folder,p['root_plan'],env)
    nxt=lab.action(p['root_plan'],'root','initial_training')
    for charge in (-1,True,3):
        forged=copy.deepcopy(report); forged['recovery']['charged_route_trials']=charge
        with pytest.raises(ValueError,match='reservation'):
            lab.summarize(ledger,folder,nxt,key,forged)


@pytest.mark.parametrize('boundary',['dispatch','final'])
def test_identity_drift_boundaries(fixture,monkeypatch,boundary):
    root,db,_,calls,_=fixture
    p=config()
    if boundary=='final': run(fixture,p)
    else: run(fixture,p,max_steps=0)
    original=lab.identity; n=0
    def changed(*args):
        nonlocal n
        n+=1
        value=original(*args)
        if n>1: value['toolchain']={'drift':True}
        return value
    monkeypatch.setattr(lab,'identity',changed)
    before=list(calls)
    with pytest.raises(ValueError,match='identity changed'):
        run(fixture,p,resume=True)
    assert calls==before


def test_dispatch_mismatch(fixture,monkeypatch):
    original=r.run
    def bad(*args,**kwargs):
        report,key=original(*args,**kwargs)
        return report,'0'*64
    monkeypatch.setattr(r,'run',bad)
    with pytest.raises(ValueError,match='dispatch evidence mismatch'): run(fixture)
    assert fixture[3]==[('portable',42)]


def test_failed_evolution_keeps_cpu_control(fixture,monkeypatch):
    def stage(folder,name,args,timeout):
        if name=='equivalence': return {'status':'fail'}
        return mock_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    report,_=run(fixture)
    assert report['events'][4]['result']['verdict']=='unverified'
    assert report['events'][4]['status']=='fail'
    assert report['events'][5]['result']['mode']=='software'


def test_choose_guard_and_entrypoint(fixture,monkeypatch,tmp_path):
    import runpy
    import sys
    p=config(); root,db,*_=fixture
    with pytest.raises(ValueError,match='missing laboratory lineage'):
        lab.choose(p,[{}],None)
    cfg=tmp_path/'config.json'; r.atomic(cfg,p)
    monkeypatch.setattr(sys,'argv',['host.laboratory','--config',str(cfg),'--out',
                                   str(root),'--ledger',str(db),'--execute','--max-steps','0'])
    with pytest.warns(RuntimeWarning,match='found in sys.modules'):
        with pytest.raises(SystemExit) as exc:
            runpy.run_module('host.laboratory',run_name='__main__')
    assert exc.value.code==0 and root.is_dir()


# Opt-in co-evolution uses the same durable attempt and reservation machinery.
from tests.test_coevolution import staged, SETTINGS
from host import coevolution as co, coevolution_replay as coreplay, evolution


def co_config():
    p=config()
    p['workloads'][0].pop('evolution')
    for w in p['workloads']:
        w['coevolution']=copy.deepcopy(SETTINGS)
    p['max_attempt_trials']=30
    return p


def test_coevolution_lab_interruption(fixture,staged,monkeypatch):
    root,db,_,calls,worker=fixture
    p=co_config()
    raw=p['workloads'][0]['partition']
    binding,_,core,_,_,incumbent=co.contract(raw)
    candidates,_,_=co.candidate_bank(core,incumbent,SETTINGS)
    staged[1]['winner']=next(k for k in candidates if k!=binding['incumbent'])
    def cut(folder,job,n,fd):
        worker(folder,job,n,fd)
        if job['kind']=='coevolution':
            raise Cut()
    monkeypatch.setattr(r,'execute_attempt',cut)
    with pytest.raises(Cut):
        run(fixture,p)
    partial=root/'campaign-004/attempts/experiment/1'
    before=r.inventory(partial)
    first={x['id'] for x in Ledger(db).list() if x['kind']=='campaign'}
    assert len(first)==4
    monkeypatch.setattr(r,'execute_attempt',worker)
    report,key=run(fixture,p,resume=True)
    assert report['stop_reason']=='workload_frontier_exhausted'
    assert report['experiments']==6
    assert report['charged_attempt_trials']==25
    assert {e['campaign_id'] for e in report['events'][:4]}==first
    event=report['events'][4]
    assert event['action']['phase']=='coevolution' and event['charged_attempt_trials']==20
    assert event['action']['plan']['jobs'][0]['params']['parent_campaign']==report['events'][3]['campaign_id']
    assert event['result']['verdict']=='confirmed_improvement'
    assert r.inventory(partial)==before
    detail,folder=coreplay.sealed(db,event['campaign_id'])
    interrupted=r.read(partial/'experiment/report.json')
    assert detail['deployment']==interrupted['deployment']
    assert detail['verdict']==interrupted['verdict']
    before=list(staged[0])
    assert run(fixture,p,resume=True,verify_only=True)==(report,key)
    assert staged[0]==before


def test_coevolution_budget_and_policy(fixture,staged):
    p=co_config()
    p['max_attempt_trials']=24
    report,key=run(fixture,p)
    assert report['stop_reason']=='attempt_budget'
    assert report['experiments']==4 and report['charged_attempt_trials']==5
    p=co_config()
    p['workloads'][0]['evolution']=config()['workloads'][0]['evolution']
    with pytest.raises(ValueError,match='one evolution'):
        lab.config(p)


def test_coevolution_failed_qualification(fixture,staged):
    p=co_config()
    staged[1]['failure']='equivalence'
    report,key=run(fixture,p)
    event=report['events'][4]
    assert event['status']=='fail' and event['result']['verdict']=='qualification_failed'
    assert report['events'][5]['result']['mode']=='software'
    assert run(fixture,p,resume=True,verify_only=True)==(report,key)
