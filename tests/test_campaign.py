import json
import pytest
from host import campaign as c, board, coopt, discovery, portable, pcb_handoff
from host.ledger import Ledger


def plan():
    return {'schema':c.SCHEMA,'limits':{'max_trials':16,'timeout':60,'workers':2},'jobs':[
        {'id':'dot','kind':'discovery','params':{'kernel':{'kind':'dot','width':4,'length':2},'seeds':[42],'count':4}},
        {'id':'portable','kind':'portable','depends_on':['dot'],'params':{'target':'fir','boards':list(board.BOARD_IDS),'seeds':[42]}},
        {'id':'pcb','kind':'handoff','depends_on':['portable'],'params':{'source':'portable','board':board.ICE_BOARD,'seed':42}},
        {'id':'joint','kind':'coopt','params':{'training':['LDI r0,1\nADD r0,r0\nXOR r0,r0\nHALT'],
         'holdout':['LDI r0,2\nADD r0,r0\nXOR r0,r0\nHALT'],'seeds':[42],'limit':1}}
    ]}


def mock_engines(monkeypatch, *, fail=None, mismatch=False):
    calls=[]
    def emit(out,r,name):
        out.mkdir()
        c.write_json(out/name,r)
        return {'wrong':True} if mismatch is True or mismatch==out.name else r
    def discover(k,out,**kw):
        calls.append('dot')
        if fail=='error': raise OSError('tool error')
        return emit(out,{'comparison_ready':kw['execute'] and fail!='dot','area_choice':'tree_2' if kw['execute'] else None},'report.json')
    def qualify(target,out,**kw):
        calls.append('portable')
        return emit(out,{'all_requested_qualified':kw['execute'] and fail!='portable'},'report.json')
    def optimize(training,holdout,out,**kw):
        calls.append('joint')
        return emit(out,{'comparison_ready':kw['execute'],'choice':'baseline' if kw['execute'] and fail!='joint' else None},'report.json')
    def export(root,out,board_id,seed,**kw):
        calls.append('pcb')
        return emit(out,{'manufacturing_authorized':fail=='pcb','physical_validation':'not_run'},'handoff.json')
    monkeypatch.setattr(discovery,'discover',discover)
    monkeypatch.setattr(portable,'qualify',qualify)
    monkeypatch.setattr(coopt,'optimize',optimize)
    monkeypatch.setattr(pcb_handoff,'export',export)
    monkeypatch.setattr(pcb_handoff,'verify_package',lambda out:json.loads((out/'handoff.json').read_text()))
    return calls


def test_preview_real(tmp_path):
    p=plan()
    report,key=c.run(p,tmp_path/'preview',tmp_path/'ledger.db')
    assert report['status']=='preview'
    assert [r['status'] for r in report['jobs']]==['preview','preview','deferred','preview']
    assert report['routing_trials_bound']==8
    assert report['physical_validation']=='not_run'
    assert report['manufacturing_authorized'] is False
    assert c.verify(tmp_path/'ledger.db',key)
    assert not (tmp_path/'preview/pcb').exists()
    assert json.loads((tmp_path/'preview/plan.json').read_text())==p


@pytest.mark.parametrize('fail,expected,calls',[
    (None,['pass','pass','pass','pass'],['dot','portable','pcb','joint']),
    ('dot',['fail','blocked','blocked','pass'],['dot','joint']),
    ('error',['error','blocked','blocked','pass'],['dot','joint']),
    ('portable',['pass','fail','blocked','pass'],['dot','portable','joint']),
    ('pcb',['pass','pass','fail','pass'],['dot','portable','pcb','joint']),
    ('joint',['pass','pass','pass','fail'],['dot','portable','pcb','joint'])
])
def test_execution_and_integrity(tmp_path,monkeypatch,fail,expected,calls):
    observed=mock_engines(monkeypatch,fail=fail)
    root=tmp_path/'run'; ledger=tmp_path/'ledger.db'
    report,key=c.run(plan(),root,ledger,execute=True)
    assert [r['status'] for r in report['jobs']]==expected
    assert observed==calls and report['status']==('pass' if fail is None else 'fail')
    assert c.verify(ledger,key)
    with pytest.raises(FileExistsError): c.run(plan(),root,ledger,execute=True)
    (root/'progress.json').write_text('tampered')
    assert not c.verify(ledger,key)


@pytest.mark.parametrize('job',['dot','portable','pcb','joint'])
def test_return_artifact_mismatch(tmp_path,monkeypatch,job):
    mock_engines(monkeypatch,mismatch=job)
    report,key=c.run(plan(),tmp_path/'run',tmp_path/'ledger.db',execute=True)
    row=next(r for r in report['jobs'] if r['id']==job)
    assert row['status']=='error'
    assert row['error_type']=='ValueError'
    assert 'differs from artifact' in row['error']
    assert report['status']=='fail'
    assert c.verify(tmp_path/'ledger.db',key)


def test_return_artifact_type_mismatch(tmp_path,monkeypatch):
    mock_engines(monkeypatch)
    def discover(k,out,**kw):
        out.mkdir()
        c.write_json(out/'report.json',{'comparison_ready':1,'area_choice':'tree_2'})
        return {'comparison_ready':True,'area_choice':'tree_2'}
    monkeypatch.setattr(discovery,'discover',discover)
    report,_=c.run(plan(),tmp_path/'run',tmp_path/'ledger.db',execute=True)
    assert report['jobs'][0]['status']=='error'
    assert 'differs from artifact' in report['jobs'][0]['error']
    assert report['jobs'][1]['status']=='blocked'
    assert report['status']=='fail'


def test_source_change(tmp_path,monkeypatch):
    mock_engines(monkeypatch)
    manifests=iter([{'old':'1'},{'new':'2'}])
    monkeypatch.setattr(c,'source_manifest',lambda:next(manifests))
    r,_=c.run(plan(),tmp_path/'run',tmp_path/'ledger.db',execute=True)
    assert r['status']=='fail' and not r['sources_unchanged']


@pytest.mark.parametrize('change',[
    lambda p:p.update(schema='bad'),
    lambda p:p.update(unknown=1),
    lambda p:p.update(jobs=[]),
    lambda p:p['limits'].update(max_trials=7),
    lambda p:p['limits'].update(timeout=0),
    lambda p:p['limits'].update(workers=True),
    lambda p:p['jobs'][0].update(id='../escape'),
    lambda p:p['jobs'][1].update(id='dot'),
    lambda p:p['jobs'][0].update(kind='shell'),
    lambda p:p['jobs'][0].update(depends_on=['portable']),
    lambda p:p['jobs'][1].update(depends_on=['dot','dot']),
    lambda p:p['jobs'][0]['params'].update(optimized=1),
    lambda p:p['jobs'][0]['params'].update(count=0),
    lambda p:p['jobs'][0]['params'].update(seed=-1),
    lambda p:p['jobs'][0]['params'].update(seeds=[42,42]),
    lambda p:p['jobs'][0]['params'].update(kernel={'kind':'dot','width':32,'length':2}),
    lambda p:p['jobs'][0]['params'].update(kernel={'kind':'dot','width':1,'length':32},count=2048),
    lambda p:p['jobs'][1]['params'].update(boards=[]),
    lambda p:p['jobs'][1]['params'].update(boards=['bad']),
    lambda p:p['jobs'][1]['params'].update(boards=[board.ICE_BOARD,board.ICE_BOARD]),
    lambda p:p['jobs'][1]['params'].update(target='bad'),
    lambda p:p['jobs'][2].update(depends_on=['dot']),
    lambda p:p['jobs'][2]['params'].update(seed=7),
    lambda p:p['jobs'][2]['params'].update(board='bad'),
    lambda p:p['jobs'][3]['params'].update(limit=9),
    lambda p:p['jobs'][3]['params'].update(max_lut4=0),
    lambda p:p['jobs'][3]['params'].update(holdout=p['jobs'][3]['params']['training'])
])
def test_preflight(tmp_path,change):
    p=plan(); change(p)
    with pytest.raises(ValueError): c.run(p,tmp_path/'run',tmp_path/'ledger.db')
    assert not (tmp_path/'run').exists()
    assert not (tmp_path/'ledger.db').exists()


def test_ledger_guardrails(tmp_path):
    root=tmp_path/'run'; ledger=tmp_path/'ledger.db'
    with pytest.raises(ValueError): c.run(plan(),root,root/'ledger.db')
    with pytest.raises(ValueError): c.run(plan(),root,ledger,execute=1)
    with pytest.raises(ValueError): c.verify(ledger,'bad')
    Ledger(ledger)
    with pytest.raises(ValueError): c.verify(ledger,'bad')


def test_cli(tmp_path,monkeypatch,capsys):
    mock_engines(monkeypatch)
    p=tmp_path/'plan.json'; c.write_json(p,plan())
    ledger=tmp_path/'ledger.db'
    assert c.main(['--plan',str(p),'--out',str(tmp_path/'run'),'--ledger',str(ledger),'--execute'])==0
    key=json.loads(capsys.readouterr().out)['campaign_id']
    assert c.main(['--verify',key,'--ledger',str(ledger)])==0
    assert json.loads(capsys.readouterr().out)['integrity_verified']
    for args in (['--plan',str(p)],['--verify',key,'--execute'],['--verify',key,'--out',str(tmp_path/'x')]):
        with pytest.raises(SystemExit): c.main(['--ledger',str(ledger),*args])
    (tmp_path/'run/report.json').write_text('broken')
    assert c.main(['--verify',key,'--ledger',str(ledger)])==1


def test_cli_failed_execution(tmp_path,monkeypatch):
    mock_engines(monkeypatch,fail='dot')
    p=tmp_path/'plan.json'; c.write_json(p,plan())
    assert c.main(['--plan',str(p),'--out',str(tmp_path/'run'),'--ledger',str(tmp_path/'ledger.db'),'--execute'])==1
