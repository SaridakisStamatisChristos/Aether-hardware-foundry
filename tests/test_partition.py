import itertools
import json
import pytest
from host import board, campaign, partition as p, recovery, routed_evolution as routed
from host.ledger import Ledger
from tests.test_portable import mock_stage


def config(**changes):
    return {'expression':'(a*7+b*7)^(c+1)','width':4,'board':board.ICE_BOARD,
            'seeds':[42,101],'timeout':60,'max_packed_bits':8,'batch_size':128,
            'software_ns':{op:3_000_000 if op=='*' else 100 for op in p.OPS},
            'host_call_ns':50000,'max_logic_cells':1000,
            'training_vector_seed':123,'holdout_vector_seed':456,**changes}


def cheap():
    return dict.fromkeys(p.OPS,10)


def test_modes_and_costs():
    mixed=p.plan(config())
    assert mixed['choice']['mode']=='mixed'
    assert mixed['choice']['packed_bits']==8 and mixed['choice']['requests']==129
    assert mixed['choice']['software_ns_per_eval']==200
    assert mixed['choice']['estimated_batch_ns']<mixed['baseline']['estimated_batch_ns']
    assert mixed['wire_model']['frame_bits']==220
    assert mixed['wire_model']['uart_divisor']==104
    assert mixed['wire_model']['wire_ns']==1906667
    assert p.plan(config(max_packed_bits=12))['choice']['mode']=='hardware'
    assert p.plan(config(software_ns=cheap()))['choice']['mode']=='software'
    assert p.plan(config(expression='7'))['choice']['mode']=='software'
    assert p.plan(config(board=board.GOWIN_BOARD))['wire_model']['uart_divisor']==234
    assert mixed['choice']==min(mixed['alternatives'],key=lambda x:(
        x['estimated_batch_ns'],x['requests'],-1 if x['cut'] is None else x['cut']))


@pytest.mark.parametrize('expr',['(a*7+b*7)^(c+1)','(a*b)+(a*b*c)','(a+b)*(a+b)',
    '(a>>1)+~b','hw_result*a+hw_result_','a*0+7','a^a'])
def test_all_cuts_independent_oracle(expr):
    raw=config(expression=expr,width=3,max_packed_bits=32)
    plan=p.plan(raw); _,base=p.config(raw)
    for row in plan['alternatives']:
        core,residual,placeholder=p.parts(base,row['cut'])
        for vals in itertools.product(range(8),repeat=len(base.inputs)):
            v=dict(zip(base.inputs,vals))
            def hardware(packed):
                return core.evaluate({n:(packed>>(i*core.width))&core.mask for i,n in enumerate(core.inputs)})
            assert p.execute_split(base,core,residual,placeholder,v,hardware)==base.evaluate(v)


@pytest.mark.parametrize('changes',[
    {'width':0},{'width':33},{'max_packed_bits':0},{'max_packed_bits':33},
    {'batch_size':0},{'batch_size':1000001},{'host_call_ns':-1},
    {'max_logic_cells':0},{'software_ns':{}},{'software_ns':{**cheap(),'+':True}},
    {'training_vector_seed':-1},{'holdout_vector_seed':123},{'seeds':[42,42]},
    {'timeout':0},{'board':'bad'},{'unexpected':True}])
def test_bad_preflight(tmp_path,changes):
    with pytest.raises(ValueError): p.build(config(**changes),tmp_path/'run',tmp_path/'db')
    assert not list(tmp_path.iterdir())


def test_session_and_poison():
    raw=config(); plan=p.plan(raw); cut=plan['choice']['cut']
    _,base=p.config(raw); core,_,_=p.parts(base,cut)
    _,ident=routed.common_sources(core,raw['board'])
    calls=[]
    def call(op,a=0,b=0):
        calls.append((op,a,b))
        if op==0: return ident
        assert op==48 and b==0
        if a==255: raise TimeoutError('uncertain response')
        return core.evaluate({n:(a>>(i*core.width))&core.mask for i,n in enumerate(core.inputs)})
    session=p.Session(raw,cut,call)
    assert session.run({'a':3,'b':4,'c':5})==base.evaluate({'a':3,'b':4,'c':5})
    assert calls[-1]==(48,67,0)
    with pytest.raises(ValueError): session.run({'a':True,'b':4,'c':5})
    assert len(calls)==2
    with pytest.raises(TimeoutError): session.run({'a':15,'b':15,'c':0})
    with pytest.raises(RuntimeError,match='poisoned'): session.run({'a':0,'b':0,'c':0})
    assert len(calls)==3
    with pytest.raises(RuntimeError,match='identity'): p.Session(raw,cut,lambda *args:0)
    with pytest.raises(ValueError): p.Session(raw,cut)
    with pytest.raises(ValueError): p.Session(config(max_packed_bits=1),cut,call)
    soft=p.Session(raw,None)
    assert soft.run({'a':3,'b':4,'c':5})==base.evaluate({'a':3,'b':4,'c':5})
    _,residual,placeholder=p.parts(base,cut)
    with pytest.raises(RuntimeError,match='invalid hardware'):
        p.execute_split(base,core,residual,placeholder,{'a':0,'b':0,'c':0},lambda v:16)
    with pytest.raises(ValueError,match='required'):
        p.execute_split(base,core,residual,placeholder,{'a':0,'b':0,'c':0})


def test_invalid_cut():
    _,base=p.config(config())
    for cut in (-1,True,0,len(base.nodes)):
        with pytest.raises(ValueError): p.parts(base,cut)


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.setattr(recovery,'tool_identity',lambda execute:{'fixture':execute})
    calls=[]
    def stage(folder,name,args,timeout):
        calls.append(name)
        return mock_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    return calls


def test_preview_and_executed(tmp_path,lab):
    raw=config()
    preview,key=p.build(raw,tmp_path/'preview',tmp_path/'db')
    assert preview['status']=='preview' and preview['deployment_choice'] is None
    assert not lab and Ledger(tmp_path/'db').verify(key)
    report,key=p.build(raw,tmp_path/'run',tmp_path/'db',execute=True)
    assert report['status']=='pass' and report['deployment_choice']==report['choice']
    assert report['route_trials_observed']==report['route_trials_bound']==2
    assert report['qualification']['qualified']
    assert report['composition']['stage']['status']=='pass'
    assert report['software_vectors']==48
    assert 1<=report['projected_rtl_vectors']<=48
    assert lab.count('composition')==1 and lab.count('route')==2
    assert Ledger(tmp_path/'db').verify(key)
    miter=(tmp_path/'run/composition.sv').read_text()
    assert 'assign mismatch=(expected!=actual)' in miter
    assert 'sw_residual d(' in miter
    assert report['speedup_scope'].startswith('modeled')
    with pytest.raises(ValueError,match='overlaps'): p.build(raw,tmp_path/'run/nested',tmp_path/'db')
    with pytest.raises(FileExistsError): p.build(raw,tmp_path/'run',tmp_path/'db')


@pytest.mark.parametrize('failure',['composition','compile','simulate','route','pack','resource'])
def test_no_deployment_on_failure(tmp_path,lab,monkeypatch,failure):
    raw=config(max_logic_cells=1) if failure=='resource' else config()
    def stage(folder,name,args,timeout):
        if name==failure: return {'status':'fail'}
        return mock_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    report=p.run(raw,tmp_path/'run',execute=True)
    assert report['status']=='fail' and report['deployment_choice'] is None
    if failure=='composition':
        assert report['qualification'] is None and report['route_trials_observed']==0
    if failure=='resource': assert report['rejection']=='resource_budget'


def test_cpu_only_and_cli(tmp_path,lab,capsys):
    raw=config(software_ns=cheap())
    path=tmp_path/'config.json'; path.write_text(json.dumps(raw))
    assert p.main(['--config',str(path),'--out',str(tmp_path/'run'),
                   '--ledger',str(tmp_path/'db'),'--execute'])==0
    report=json.loads(capsys.readouterr().out)['report']
    assert report['status']=='pass' and report['deployment_choice']['mode']=='software'
    assert report['qualification'] is None and not lab
    assert report['route_trials_observed']==0
    with pytest.raises(ValueError,match='overlaps'):
        p.build(raw,tmp_path/'bad',tmp_path/'bad/db')
    with pytest.raises(ValueError): p.run(raw,tmp_path/'bad',execute=1)


def test_source_drift(tmp_path,lab,monkeypatch):
    values=iter(['before','after'])
    monkeypatch.setattr(campaign,'source_manifest',lambda:{'source':next(values)})
    report=p.run(config(),tmp_path/'run',execute=True)
    assert report['status']=='fail' and report['deployment_choice'] is None
    assert report['rejection']=='source_or_tool_drift'


def test_miter_mutation(tmp_path,lab,monkeypatch):
    def stage(folder,name,args,timeout):
        if name=='composition': (folder/'composition.sv').write_text('tamper')
        return {'status':'pass'}
    monkeypatch.setattr(board,'stage',stage)
    with pytest.raises(ValueError,match='proof input changed'): p.run(config(),tmp_path/'run',execute=True)
