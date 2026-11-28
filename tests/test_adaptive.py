import json
import pytest
from host import adaptive as a, campaign as c, board
from host.ledger import Ledger
from tests.test_campaign import plan


def sealed(tmp_path,*,failed=False,preview=False,bad=None):
    p=plan()
    root=tmp_path/'parent'; root.mkdir()
    ledger=tmp_path/'ledger.db'
    c.write_json(root/'plan.json',p)
    c.write_json(root/'sources.json',c.source_manifest())
    reports={
        'dot':{'schema':1,'seeds':[42],'device':board.DEVICE,'clock_mhz':27.0,
               'comparison_ready':True,'area_choice':'x','qualified_pareto':['x','y'],
               'candidates':[{'name':n,'qualified':True,'measurement':{'min_fmax_mhz':f}}
                             for n,f in [('x',30),('y',32)]]},
        'portable':{'schema':1,'seeds':[42],'target':'fir','all_requested_qualified':True,
                    'boards':[{'board':bid,'device':board.board_parameters(bid)[1],
                               'family':board.board_parameters(bid)[2],
                               'clock_mhz':board.board_parameters(bid)[3],
                               'qualified':True,'measurement':{'min_fmax_mhz':board.board_parameters(bid)[3]*1.5}}
                              for bid in board.BOARD_IDS]},
        'joint':{'schema':1,'seeds':[42],'device':board.DEVICE,'clock_mhz':27.0,
                 'comparison_ready':True,'choice':'baseline','qualified_pareto':['baseline'],
                 'candidates':[{'name':'baseline','qualified':True,'measurement':{'min_fmax_mhz':28}}]}
    }
    if bad: bad(reports)
    rows=[]
    for j in p['jobs']:
        ident=j['id']; status='preview' if preview else 'pass'
        if failed and ident in ('dot','portable','pcb'):
            status='fail' if ident=='dot' else 'blocked'
        row={'id':ident,'kind':j['kind'],'status':status}
        if ident in reports:
            path=root/ident/'report.json'; path.parent.mkdir()
            c.write_json(path,reports[ident])
            row.update(report=ident+'/report.json',report_sha256=a.digest(path))
        rows.append(row)
    report={'schema':c.SCHEMA,'execute':not preview,'status':'preview' if preview else 'fail' if failed else 'pass',
            'sources_unchanged':True,'physical_validation':'not_run','manufacturing_authorized':False,
            'plan_sha256':a.digest(root/'plan.json'),'source_manifest_sha256':a.digest(root/'sources.json'),
            'routing_trials_bound':c.normalize(p)[1],'limits':p['limits'],'jobs':rows}
    c.write_json(root/'report.json',report)
    return ledger,Ledger(ledger).record('campaign',root),root


def test_budgeted_priority(tmp_path):
    ledger,key,root=sealed(tmp_path)
    r=a.derive(ledger,key,budget=6,pool=[42,7,101])
    assert r['status']=='planned' and r['routing_trials_bound']==6
    assert [j['kind'] for j in r['plan']['jobs']]==['coopt','discovery']
    assert all(j['params']['seeds']==[7] for j in r['plan']['jobs'])
    by_id={d['source_job']:d for d in r['decisions']}
    assert by_id['portable']['reason']=='insufficient_remaining_budget'
    assert by_id['pcb']['reason']=='requirements_export_has_no_routing_trials'
    orig=plan()
    for j,old in zip(r['plan']['jobs'],[orig['jobs'][3],orig['jobs'][0]]):
        assert j['params']=={**old['params'],'seeds':[7]}
    assert r==a.derive(ledger,key,budget=6,pool=[42,7,101])


def test_exhaustion_and_partial_parent(tmp_path):
    ledger,key,_=sealed(tmp_path,failed=True)
    r=a.derive(ledger,key,budget=8,pool=[7])
    assert [j['kind'] for j in r['plan']['jobs']]==['coopt']
    assert r['decisions'][0]['reason']=='failed_or_blocked_parent_requires_review'
    for budget,pool in [(1,[7]),(8,[42])]:
        r=a.derive(ledger,key,budget=budget,pool=pool)
        assert r['status']=='exhausted' and r['plan'] is None and r['routing_trials_bound']==0


def test_generate_check_and_tamper(tmp_path):
    ledger,key,root=sealed(tmp_path)
    out=tmp_path/'proposal'
    r=a.generate(ledger,key,out,budget=8,pool=[7])
    assert r['routing_trials_bound']==8 and a.check(ledger,out)
    with pytest.raises(FileExistsError): a.generate(ledger,key,out)
    with pytest.raises(ValueError,match='overlaps'): a.generate(ledger,key,root/'child')
    with pytest.raises(ValueError,match='overlaps'): a.generate(ledger,key,tmp_path)
    p=a.load_json(out/'plan.json'); p['limits']['max_trials']=1
    c.write_json(out/'plan.json',p)
    assert not a.check(ledger,out)
    p=a.load_json(out/'proposal.json'); p['status']='forged'
    c.write_json(out/'proposal.json',p)
    assert not a.check(ledger,out)
    (root/'dot/report.json').write_text('{}')
    with pytest.raises(ValueError,match='integrity'): a.derive(ledger,key)


def test_preview_rejected(tmp_path):
    ledger,key,_=sealed(tmp_path,preview=True)
    with pytest.raises(ValueError,match='executed'): a.derive(ledger,key)


@pytest.mark.parametrize('bad',[
    lambda r:r['dot'].update(seeds=[7]),
    lambda r:r['dot'].update(device='bad'),
    lambda r:r['dot'].update(area_choice='bad'),
    lambda r:r['dot']['candidates'][0].update(qualified=False),
    lambda r:r['dot']['candidates'][0]['measurement'].update(min_fmax_mhz=26),
    lambda r:r['portable'].update(target='multi'),
    lambda r:r['portable']['boards'][0].update(clock_mhz=12),
    lambda r:r['portable']['boards'][0].update(qualified=False)
])
def test_inconsistent_evidence(tmp_path,bad):
    ledger,key,_=sealed(tmp_path,bad=bad)
    with pytest.raises(ValueError): a.derive(ledger,key)


def test_source_and_budget_guardrails(tmp_path,monkeypatch):
    ledger,key,_=sealed(tmp_path)
    for budget,pool in [(0,[7]),(129,[7]),(8,[7,7]),(8,[True])]:
        with pytest.raises(ValueError): a.derive(ledger,key,budget=budget,pool=pool)
    monkeypatch.setattr(c,'source_manifest',lambda:{})
    with pytest.raises(ValueError,match='sources differ'): a.derive(ledger,key)


@pytest.mark.parametrize('x,y',[(True,27),(float('nan'),27),(27,0),(26,27)])
def test_bad_margin(x,y):
    with pytest.raises(ValueError): a.margin(x,y)


def test_cli_exhausted(tmp_path,capsys):
    ledger,key,_=sealed(tmp_path)
    out=tmp_path/'proposal'
    assert a.main(['--ledger',str(ledger),'--parent',key,'--out',str(out),'--pool','42'])==0
    assert json.loads(capsys.readouterr().out)['status']=='exhausted'
    assert not (out/'plan.json').exists()
    assert a.main(['--ledger',str(ledger),'--check',str(out)])==0
    (out/'plan.json').write_text('{}')
    assert a.main(['--ledger',str(ledger),'--check',str(out)])==1
    for args in (['--parent',key],['--check',str(out),'--out',str(out)]):
        with pytest.raises(SystemExit): a.main(['--ledger',str(ledger),*args])
