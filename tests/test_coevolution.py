"""Adversarial tests for the standalone typed cone round (no fake FPGA pass)."""
import copy
import json
from pathlib import Path
import pytest

from host import coevolution as co, evolution, partition
from host.circuit import compile_expression
from host.ir import optimize

CONFIG = json.loads((Path(__file__).resolve().parents[1]/'examples/laboratory-generalization.json').read_text())
SETTINGS = dict(training_seeds=[41, 67], holdout_seeds=[149], candidate_cap=4,
                route_budget=10, search_seed=813, search_budget=48,
                vector_seed=514, holdout_vector_seed=619)


def raw(index):
    return copy.deepcopy(CONFIG['workloads'][index]['partition'])


@pytest.mark.parametrize('index,mode,lanes', [(0,'hardware',['a','b']), (1,'mixed',['a','b','c'])])
def test_exact_cone_contract(index, mode, lanes):
    p=raw(index)
    binding, base, core, residual, hole, incumbent=co.contract(p)
    assert binding['placement']['mode']==mode
    assert binding['lanes']==lanes
    assert binding['incumbent']==evolution.signature(optimize(core))
    assert binding['workload']==evolution.signature(base)
    assert binding['residual']==evolution.signature(residual)
    assert hole in residual.inputs
    assert co.digest(binding)==co.digest(co.contract(p)[0])
    q,bound=co.policy(SETTINGS,p)
    assert bound==10
    candidates, lineage, attempts=co.candidate_bank(core,incumbent,q)
    assert next(iter(candidates))==binding['incumbent']
    assert 1<len(candidates)<=4 and attempts<=48
    assert (candidates,lineage,attempts)==co.candidate_bank(core,incumbent,q)
    train,hold=co.corpora(base,core,p,q)
    assert {v['packed'] for v in co.projected(base,core,train)}.isdisjoint(
           v['packed'] for v in co.projected(base,core,hold))
    for candidate in candidates.values():
        co.check_interface(core,candidate)
        assert partition.verify_software(base,candidate,residual,hole,train+hold)==len(train+hold)


def test_wrong_whole_workload_width_and_lane_order():
    _,base,core,_,_,_=co.contract(raw(1))
    with pytest.raises(ValueError): co.check_interface(core,base)
    with pytest.raises(ValueError): co.check_interface(core,compile_expression('a*b+a*c',7))
    with pytest.raises(ValueError): co.check_interface(core,compile_expression('a*b+a*d',8))


@pytest.mark.parametrize('change', [
    {'holdout_seeds':[41]}, {'holdout_seeds':[113]}, {'route_budget':9},
    {'holdout_vector_seed':514}, {'holdout_vector_seed':2718},
    {'candidate_cap':True}, {'search_budget':0}, {'extra':1},
])
def test_policy_rejects_overlap_and_budget(change):
    with pytest.raises(ValueError): co.policy({**SETTINGS,**change},raw(0))


def test_cpu_only_and_placeholder_collision():
    with pytest.raises(ValueError): co.contract(raw(3))
    p=raw(1)
    p['expression']='(a*b+a*c)^(hw_result+3)'
    binding,base,core,residual,hole,_=co.contract(p)
    assert hole!='hw_result' and hole in residual.inputs
    train,hold=co.corpora(base,core,p,SETTINGS)
    assert partition.verify_software(base,core,residual,hole,train+hold)==len(train+hold)


def test_bad_parent_seal(tmp_path):
    from host.ledger import Ledger
    ledger=Ledger(tmp_path/'ledger.sqlite')
    with pytest.raises(ValueError): co.sealed_parent(ledger,'unknown',raw(0))


def test_resource_gate():
    p=raw(0)
    assert not co.within({'qualified':False},p)
    assert not co.within({'qualified':True,'measurement':{'resources':{'LUT4':{'used':2001}}}},p)
    assert co.within({'qualified':True,'measurement':{'resources':{'LUT4':{'used':2000}}}},p)


# The following are synthetic tool-interface unit tests. G02 remains the
# independent real-tool experiment; these fixtures are not hardware evidence.
from host import board, campaign, recovery, coevolution_replay as replay
from host.ledger import Ledger
from tests.test_portable import mock_stage


@pytest.fixture
def staged(monkeypatch):
    monkeypatch.setattr(recovery,'tool_identity',lambda execute:{'fixture':execute})
    calls=[]
    control={'winner':None,'failure':None}
    def stage(folder,name,args,timeout):
        calls.append((folder,name))
        result=mock_stage(folder,name,args,timeout)
        marker = ('SAT proof finished - no model found: SUCCESS!' if name in
                  ('equivalence','composition') else 'PASS expression UART' if name=='simulate' else '')
        (folder/(name+'.log')).write_text(marker+'\n')
        result.update(log=name+'.log',returncode=0)
        if name=='route' and folder.parent.parent.name==control['winner']:
            file=folder/'timing.json'
            data=json.loads(file.read_text())
            logic='ICESTORM_LC' if (folder/'pins.pcf').exists() else 'LUT4'
            data['utilization'][logic]['used']=1
            if control['failure'] in ('holdout-regression','holdout-overcap') and folder.parent.name=='holdout':
                data['utilization'][logic]['used']=3
            file.write_text(json.dumps(data))
        if name=='route' and control['failure']=='training-overcap' and folder.parent.name=='training':
            file=folder/'timing.json'
            data=json.loads(file.read_text())
            logic='ICESTORM_LC' if (folder/'pins.pcf').exists() else 'LUT4'
            data['utilization'][logic]['used']=3
            file.write_text(json.dumps(data))
        if (control['failure']==name and folder.name=='equivalence'
                or control['failure']==name and name in ('compile','simulate') and folder.parent.name=='training'):
            result.update(status='fail',returncode=1)
        return result
    monkeypatch.setattr(board,'stage',stage)
    return calls,control


def build_round(tmp_path,staged,index=1,*,promote=True,fail=None,raw_config=None):
    calls,control=staged
    p=raw(index) if raw_config is None else raw_config
    binding,_,core,_,_,incumbent=co.contract(p)
    q,_=co.policy(SETTINGS,p)
    candidates,_,_=co.candidate_bank(core,incumbent,q)
    if promote:
        control['winner']=next(k for k in candidates if k!=binding['incumbent'])
    db=tmp_path/'db'
    parent,key=partition.build(p,tmp_path/'parent',db,execute=True)
    assert parent['status']=='pass'
    control['failure']=fail
    report=co.run(p,SETTINGS,tmp_path/'replacement',db,key)
    seal=next(r['id'] for r in Ledger(db).list() if r['kind']=='coevolution')
    return p,report,seal,db,key


@pytest.mark.parametrize('index',[0,1])
def test_sealed_replacement_session(tmp_path,staged,index,monkeypatch):
    p,report,seal,db,key=build_round(tmp_path,staged,index)
    assert report['verdict']=='confirmed_improvement'
    assert report['deployment']['candidate']==report['promoted']
    assert report['deployment']['identity']!=report['identities'][report['baseline']]
    before=list(staged[0])
    def forbidden(*args,**kwargs):
        raise AssertionError('read-only replay dispatched a tool')
    monkeypatch.setattr(board,'stage',forbidden)
    assert replay.sealed(db,seal)[0]==json.loads(campaign.canonical(report))
    _,base,core,_,_,_=co.contract(p)
    ident=report['deployment']['identity']
    def call(op,a=0,b=0):
        if op==0: return ident
        assert op==48 and b==0
        return core.evaluate({n:(a>>(i*core.width))&core.mask for i,n in enumerate(core.inputs)})
    session=co.Session(db,seal,call)
    values=dict.fromkeys(base.inputs,255)
    assert session.run(values)==base.evaluate(values)
    with pytest.raises(RuntimeError,match='identity'):
        co.Session(db,seal,lambda *args:report['identities'][report['baseline']])
    assert staged[0]==before


@pytest.mark.parametrize('fail,verdict',[ (None,'no_confirmed_improvement'),
    ('holdout-regression','no_confirmed_improvement'),('equivalence','qualification_failed'),
    ('simulate','qualification_failed'),('compile','qualification_failed') ])
def test_negative_replay(tmp_path,staged,fail,verdict):
    p,r,seal,db,key=build_round(tmp_path,staged,promote=fail is not None,fail=fail)
    assert r['verdict']==verdict and r['deployment'] is None
    assert replay.sealed(db,seal)[0]['verdict']==verdict
    with pytest.raises(ValueError,match='no confirmed'):
        co.Session(db,seal,lambda *args:0)
    if fail=='holdout-regression':
        assert set(r['holdout'])=={r['baseline'],r['training_choice']}


@pytest.mark.parametrize('index',[2,3])
def test_controls_do_not_dispatch(tmp_path,staged,index):
    p=raw(index)
    db=tmp_path/'db'
    parent,key=partition.build(p,tmp_path/'parent',db,execute=True)
    before=list(staged[0])
    r=co.run(p,SETTINGS,tmp_path/'replacement',db,key)
    assert r['verdict']=='not_admitted' and r['route_trials_observed']==0
    assert not (tmp_path/'replacement').exists() and staged[0]==before


@pytest.mark.parametrize('field,value',[
    ('promoted',None),('training_choice',None),('route_trials_observed',0),
    ('binding_sha256','wrong'),('sources_unchanged',False),('deployment',None),
    ('parent','wrong'),('toolchain',{}),('holdout',{}),('candidate_ids',[]),
])
def test_forged_report_rejected(tmp_path,staged,field,value):
    p,r,seal,db,key=build_round(tmp_path,staged)
    r[field]=value
    with pytest.raises(ValueError):
        replay.verify_report(p,SETTINGS,tmp_path/'replacement',r,key)


@pytest.mark.parametrize('name', ['composition.sv','equivalence/miter.sv',
    'equivalence/equivalence.log','training/verify/tb_board_uart.sv',
    'training/verify/simulate.log','holdout/149/image.bin','holdout/149/timing.json'])
def test_tampered_artifacts(tmp_path,staged,name):
    p,r,seal,db,key=build_round(tmp_path,staged)
    file=tmp_path/'replacement'/r['promoted']/name
    file.write_bytes(b'bad')
    with pytest.raises((ValueError,OSError)):
        replay.verify_report(p,SETTINGS,tmp_path/'replacement',r,key)
    with pytest.raises(ValueError,match='seal'):
        replay.sealed(db,seal)


def test_parent_and_output_integrity(tmp_path,staged,monkeypatch):
    p,r,seal,db,key=build_round(tmp_path,staged)
    with pytest.raises(ValueError,match='overlaps'):
        co.run(p,SETTINGS,tmp_path/'replacement',db,key)
    with pytest.raises(ValueError,match='overlaps'):
        co.run(p,SETTINGS,db,db,key)
    monkeypatch.setattr(recovery,'tool_identity',lambda execute:{'different':True})
    with pytest.raises(ValueError,match='stale'):
        co.sealed_parent(Ledger(db),key,p)
    (tmp_path/'parent'/'report.json').write_text('{}')
    with pytest.raises(ValueError,match='sealed partition'):
        co.sealed_parent(Ledger(db),key,p)


def test_campaign_replay(tmp_path,staged):
    from host import laboratory
    p=raw(1)
    db=tmp_path/'db'
    plan=laboratory.single_plan('partition',p)
    parent,key=campaign.run(plan,tmp_path/'parent',db,execute=True)
    assert parent['status']=='pass'
    params={'partition':p,'policy':SETTINGS,'parent_campaign':key,'timeout':p['timeout']}
    plan=laboratory.single_plan('coevolution',params)
    assert campaign.normalize(plan)[1]==10
    preview,_=campaign.run(plan,tmp_path/'preview',db)
    assert preview['jobs'][0]['status']=='deferred'
    report,seal=campaign.run(plan,tmp_path/'co',db,execute=True)
    assert report['status']=='pass' and campaign.verify(db,seal)
    assert replay.sealed(db,seal)[0]['verdict']=='no_confirmed_improvement'
    with pytest.raises(ValueError,match='exact single-partition'):
        co.sealed_parent(Ledger(db),seal,p)
    with pytest.raises(ValueError,match='exact single-partition'):
        co.sealed_parent(Ledger(db),key,raw(0))
    with pytest.raises(ValueError,match='not a verified'):
        replay.sealed(db,key)
    with pytest.raises(ValueError,match='replay context'):
        campaign.qualification_status('coevolution',{},tmp_path,True)
    with pytest.raises(ValueError):
        laboratory.single_plan('coevolution',{**params,'parent_campaign':'bad'})


def test_empty_holdout_and_rejected_mutation(monkeypatch):
    p=raw(0)
    _,base,core,_,_,incumbent=co.contract(p)
    original=evolution.mutate
    calls=[]
    def mutation(*args):
        calls.append(1)
        if len(calls)==1: raise ValueError('mutation node budget')
        return original(*args)
    monkeypatch.setattr(evolution,'mutate',mutation)
    assert co.candidate_bank(core,incumbent,SETTINGS)[2]>1
    monkeypatch.setattr(co.routed,'vectors',lambda *args,**kwargs:[])
    with pytest.raises(ValueError,match='no independent'):
        co.corpora(base,core,p,SETTINGS)


def test_replay_missing_stage_and_bad_mapping_lineage(tmp_path,staged):
    p,r,seal,db,key=build_round(tmp_path,staged)
    folder=tmp_path/'replacement'
    winner=r['promoted']
    row=r['training'][winner]
    row['stages']['compile']['returncode']=1
    with pytest.raises(ValueError,match='tool execution'):
        replay.verify_report(p,SETTINGS,folder,r,key)
    row['stages']['compile']['returncode']=0
    trial=row['trials'][1]
    trial['stages']['map']['origin_seed']=999
    campaign.write_json(folder/winner/'training'/str(trial['seed'])/'report.json',trial)
    with pytest.raises(ValueError,match='mapping reuse'):
        replay.verify_report(p,SETTINGS,folder,r,key)


def test_candidate_diversity_fills_remaining_slots(monkeypatch):
    _,_,core,_,_,incumbent=co.contract(raw(0))
    recipes=evolution.extended_recipes
    def only_constant(c):
        return (r for r in recipes(c) if r[1]=='constant_signed_digit')
    monkeypatch.setattr(evolution,'extended_recipes',only_constant)
    bank,lineage,_=co.candidate_bank(core,incumbent,SETTINGS)
    assert len(bank)>=3
    assert {lineage[k]['rule'] for k in bank}=={'incumbent','constant_signed_digit'}


@pytest.mark.parametrize('fault',['training-overcap','holdout-overcap'])
def test_exact_resource_limit(tmp_path,staged,fault):
    p=raw(1)
    p['max_logic_cells']=2
    p,r,seal,db,key=build_round(tmp_path,staged,raw_config=p,fail=fault)
    assert r['verdict']=='qualification_failed' and r['deployment'] is None
    if fault=='training-overcap':
        assert r['training_choice'] is None and not r['holdout']
    else:
        assert r['training_choice']!=r['baseline'] and r['holdout']
    assert replay.sealed(db,seal)[0]['verdict']=='qualification_failed'


def test_parent_campaign_faults(tmp_path,staged):
    import shutil
    from host import laboratory
    p=raw(1)
    db=tmp_path/'db'
    plan=laboratory.single_plan('partition',p)
    report,key=campaign.run(plan,tmp_path/'parent',db,execute=True)
    for fault in ('wrong-job','wrong-digest','wrong-status','outside-path'):
        folder=tmp_path/fault
        shutil.copytree(tmp_path/'parent',folder)
        forged=copy.deepcopy(report)
        row=forged['jobs'][0]
        if fault=='wrong-job': row['id']='other'
        elif fault=='wrong-digest': row['report_sha256']='bad'
        elif fault=='wrong-status': row['status']='fail'
        else:
            row['report']=str(tmp_path/'parent'/row['report'])
        campaign.write_json(folder/'report.json',forged)
        bad=Ledger(db).record('campaign',folder)
        with pytest.raises(ValueError):
            co.sealed_parent(Ledger(db),bad,p)


@pytest.mark.parametrize('fault',['proof-drift','parent-drift','overspend','seal-drift'])
def test_worker_fail_closed(tmp_path,staged,monkeypatch,fault):
    p=raw(1)
    db=tmp_path/'db'
    parent,key=partition.build(p,tmp_path/'parent',db,execute=True)
    assert parent['status']=='pass'
    original=board.stage
    if fault in ('proof-drift','parent-drift'):
        def stage(folder,name,args,timeout):
            result=original(folder,name,args,timeout)
            if name=='composition' and fault=='proof-drift':
                (folder/'composition.sv').write_text('changed')
            if name=='equivalence' and fault=='parent-drift':
                (tmp_path/'parent'/'unexpected').write_text('changed')
            return result
        monkeypatch.setattr(board,'stage',stage)
    elif fault=='overspend':
        original_evaluate=co.routed.evaluate
        def over(*args,**kwargs):
            result=original_evaluate(*args,**kwargs)
            if args[2].name=='training':
                result['trials']+=result['trials']
            return result
        monkeypatch.setattr(co.routed,'evaluate',over)
    else:
        original_record=Ledger.record
        def record(self,kind,folder):
            result=original_record(self,kind,folder)
            if kind=='coevolution':
                with (folder/'report.json').open('ab') as stream:
                    stream.write(b' ')
            return result
        monkeypatch.setattr(Ledger,'record',record)
    match={'proof-drift':'proof changed','parent-drift':'parent evidence changed',
           'overspend':'route bound','seal-drift':'seal failed'}[fault]
    with pytest.raises(ValueError,match=match):
        co.run(p,SETTINGS,tmp_path/'replacement',db,key)


def test_runtime_image_changed_after_replay(tmp_path,staged,monkeypatch):
    p,r,seal,db,key=build_round(tmp_path,staged)
    original=replay.sealed
    def read_then_change(*args):
        report,folder=original(*args)
        (folder/report['deployment']['image']).write_bytes(b'changed')
        return report,folder
    monkeypatch.setattr(replay,'sealed',read_then_change)
    with pytest.raises(ValueError,match='bitstream mismatch'):
        co.Session(db,seal,lambda *args:0)


def test_simulation_without_compile(tmp_path,staged):
    p,r,seal,db,key=build_round(tmp_path,staged,fail='compile')
    r['training'][r['baseline']]['stages']['simulate']={'status':'pass'}
    with pytest.raises(ValueError,match='simulation without compilation'):
        replay.verify_report(p,SETTINGS,tmp_path/'replacement',r,key)


def test_native_capacity_and_extra_slots(tmp_path,staged):
    p,r,seal,db,key=build_round(tmp_path,staged)
    folder=tmp_path/'replacement'
    k=r['promoted']
    (folder/'unexpected').mkdir()
    with pytest.raises(ValueError,match='evidence mismatch'):
        replay.verify_report(p,SETTINGS,folder,r,key)
    (folder/'unexpected').rmdir()
    trial=r['training'][k]['trials'][1]
    path=folder/k/'training'/str(trial['seed'])
    trial['timing']['utilization']['ICESTORM_LC']['available']+=1
    campaign.write_json(path/'timing.json',trial['timing'])
    campaign.write_json(path/'report.json',trial)
    with pytest.raises(ValueError,match='native capacity'):
        replay.verify_report(p,SETTINGS,folder,r,key)


@pytest.mark.parametrize('failure',['composition','simulate'])
def test_parent_proof_or_uart_failed(tmp_path,staged,monkeypatch,failure):
    p=raw(1)
    original=board.stage
    def stage(folder,name,args,timeout):
        result=original(folder,name,args,timeout)
        if name==failure:
            result.update(status='fail',returncode=1)
        return result
    monkeypatch.setattr(board,'stage',stage)
    parent,key=partition.build(p,tmp_path/'parent',tmp_path/'db',execute=True)
    assert parent['status']=='fail'
    with pytest.raises(ValueError,match='parent .* failed'):
        replay.parent_evidence(parent,tmp_path/'parent',p)


def test_failed_replacement_campaign_refuses_session(tmp_path,staged):
    from host import laboratory
    p=raw(1)
    db=tmp_path/'db'
    parent,key=campaign.run(laboratory.single_plan('partition',p),tmp_path/'parent',db,execute=True)
    params={'partition':p,'policy':SETTINGS,'parent_campaign':key,'timeout':p['timeout']}
    staged[1]['failure']='equivalence'
    r,seal=campaign.run(laboratory.single_plan('coevolution',params),tmp_path/'replacement',db,execute=True)
    assert r['status']=='fail'
    with pytest.raises(ValueError,match='campaign failed'):
        replay.sealed(db,seal)
