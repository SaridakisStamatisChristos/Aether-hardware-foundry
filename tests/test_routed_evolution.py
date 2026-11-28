import copy
import itertools
import json
from pathlib import Path
import pytest
from host import board, campaign, evolution, routed_evolution as r, recovery
from host.ledger import Ledger
from tests.test_portable import mock_stage


def config(**changes):
    return {'expression':'a*7+b*7','width':4,'board':board.ICE_BOARD,
            'training_seeds':[42,7],'holdout_seeds':[101],'candidate_cap':4,
            'route_budget':10,'search_seed':42,'search_budget':32,
            'generations':2,'population':4,'timeout':60,'vector_seed':123,
            'holdout_vector_seed':456,**changes}


@pytest.mark.parametrize('width',[1,2,4,8])
def test_extended_recipes(width):
    base=evolution.compile_expression('(a+b)^(a-b)',width)
    for site,rule,recipe in evolution.extended_recipes(base):
        child=evolution.mutate(base,site,recipe)
        for a,b in itertools.product(range(min(1<<width,16)),repeat=2):
            assert child.evaluate({'a':a,'b':b})==((a+b)^(a-b))&base.mask
    assert {rule for _,rule,_ in evolution.extended_recipes(base)} >= {
        'carry_split','xor_boolean','twos_complement'}


def test_deterministic_bank():
    p,_=r.config(config())
    base,bank,search=r.bank(p)
    b2,bank2,s2=r.bank(p)
    assert base==b2 and bank==bank2 and search==s2
    assert list(bank)[0]==evolution.signature(base)
    assert 2<=len(bank)<=p['candidate_cap']
    assert len({c.verilog() for c in bank.values()})==len(bank)
    assert search['settings']['extended'] is True
    assert all(c.inputs==base.inputs and c.width==base.width for c in bank.values())
    _,_,legacy=evolution.search('a*7',4)
    assert 'extended' not in legacy['settings']
    with pytest.raises(ValueError): evolution.search('a',4,extended=1)


@pytest.mark.parametrize('changes',[
    {'width':0},{'width':33},{'expression':'7'},{'expression':'a+b+c','width':16},
    {'training_seeds':[42,42]},{'holdout_seeds':[42]},{'holdout_seeds':[]},
    {'candidate_cap':1},{'candidate_cap':9},{'route_budget':9},
    {'search_budget':129},{'search_seed':True},{'population':0},{'generations':9},
    {'timeout':0},{'board':'wrong'},{'holdout_vector_seed':123},{'unknown':1}])
def test_preflight(changes,tmp_path):
    with pytest.raises(ValueError): r.build(config(**changes),tmp_path/'run',tmp_path/'db')
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('board_id',board.BOARD_IDS)
def test_preview_sources(tmp_path,board_id):
    p=config(board=board_id)
    report,key=r.build(p,tmp_path/'run',tmp_path/'db')
    assert report['status']=='preview' and report['promoted'] is None
    assert report['training_choice'] is None and not report['comparison_ready']
    assert Ledger(tmp_path/'db').verify(key)
    assert report['route_trials_observed']==2*len(report['candidate_ids'])
    assert report['route_trials_observed']<=report['route_trials_bound']
    assert not set(v['packed'] for v in report['training_vectors'])&set(v['packed'] for v in report['holdout_vectors'])
    for k in report['candidate_ids']:
        folder=tmp_path/'run'/k
        assert (folder/'equivalence/miter.sv').is_file()
        assert 'generated_circuit expr' in (folder/'training/42/kernel.sv').read_text()
        assert (folder/'training/42/kernel.sv').read_bytes()==(folder/'training/verify/kernel.sv').read_bytes()
        assert (folder/'training/42/kernel_serial_top.sv').read_bytes()==(
            tmp_path/'run'/report['baseline']/'training/42/kernel_serial_top.sv').read_bytes()
        assert report['equivalence'][k]['stage']['status']=='not_run'
    with pytest.raises(FileExistsError): r.build(p,tmp_path/'run',tmp_path/'db')


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.setattr(recovery,'tool_identity',lambda execute:{'fixture':execute})
    calls=[]
    def stage(folder,name,args,timeout):
        calls.append((folder,name))
        return mock_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    return calls


def test_equal_candidates_no_promotion(tmp_path,lab):
    p=config()
    report=r.run(p,tmp_path/'run',execute=True)
    assert report['status']=='pass' and report['comparison_ready']
    assert report['training_choice']==report['baseline']
    assert report['promoted'] is None and report['verdict']=='no_confirmed_improvement'
    assert set(report['holdout'])=={report['baseline']}
    assert report['route_trials_observed']==2*len(report['candidate_ids'])+1
    assert len([1 for _,name in lab if name=='equivalence'])==len(report['candidate_ids'])
    assert len([1 for _,name in lab if name=='route'])==report['route_trials_observed']


@pytest.mark.parametrize('holdout_failure',[False,True])
def test_training_selection_frozen(tmp_path,lab,monkeypatch,holdout_failure):
    p=config()
    base,candidates,_=r.bank(p)
    baseline=evolution.signature(base)
    candidate=next(k for k in candidates if k!=baseline)
    def stage(folder,name,args,timeout):
        result=mock_stage(folder,name,args,timeout)
        if name=='route':
            f=folder/'timing.json'; data=json.loads(f.read_text())
            k=folder.parent.parent.name
            if k==candidate:
                data['utilization'][board.ICE_RESOURCES[0]]['used']=(
                    3 if holdout_failure and folder.parent.name=='holdout' else 1)
            f.write_text(json.dumps(data))
        return result
    monkeypatch.setattr(board,'stage',stage)
    report=r.run(p,tmp_path/'run',execute=True)
    assert report['status']=='pass' and report['training_choice']==candidate
    assert set(report['holdout'])=={baseline,candidate}
    assert report['promoted']==(None if holdout_failure else candidate)
    assert report['verdict']==('no_confirmed_improvement' if holdout_failure else 'confirmed_improvement')
    assert report['route_trials_observed']==2*len(candidates)+2


@pytest.mark.parametrize('failure',['equivalence','compile','simulate','route','pack'])
def test_failure_never_promoted(tmp_path,lab,monkeypatch,failure):
    p=config(); baseline=evolution.signature(r.bank(r.config(p)[0])[0])
    def stage(folder,name,args,timeout):
        if name==failure and baseline in folder.parts:
            return {'status':'fail'}
        return mock_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    report=r.run(p,tmp_path/'run',execute=True)
    assert report['status']=='fail' and report['promoted'] is None and not report['comparison_ready']
    assert report['training_choice'] is None and report['holdout']=={}
    if failure=='equivalence':
        assert report['training'][baseline]['reason']=='equivalence_gate_failed'
        assert report['training'][baseline]['trials']==[]
    if failure in ('compile','simulate'):
        assert report['training'][baseline]['trials']==[]


def test_holdout_failed_route_no_promotion(tmp_path,lab,monkeypatch):
    def stage(folder,name,args,timeout):
        if name=='route' and folder.parent.name=='holdout':
            return {'status':'fail'}
        return mock_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    report=r.run(config(),tmp_path/'run',execute=True)
    assert report['training_choice'] is not None
    assert report['status']=='fail' and report['promoted'] is None


def test_tiny_domain_disjoint_and_32_bit_fixture():
    p,_=r.config(config(expression='a',width=1))
    base,_,_=r.bank(p)
    train=r.vectors(base,123); hold=r.vectors(base,456,[x['packed'] for x in train])
    assert len(train)==len(hold)==1 and train[0]['packed']!=hold[0]['packed']
    p,_=r.config(config(expression='a+b',width=16))
    base,_,_=r.bank(p)
    src,ident=r.common_sources(base,p['board'])
    tb=r.fixture(base,r.vectors(base,123),ident,p['board']).decode()
    assert "32'h100000000" not in tb
    assert 'in_a[16 +: 16]' in r.kernel(base)
    assert b'b != 0' in src['kernel_serial_top.sv']


def test_report_identity_mismatch(tmp_path,lab,monkeypatch):
    original=board.build_sources
    def changed(*args,**kw):
        report=original(*args,**kw)
        return {**report,'qualified':False}
    monkeypatch.setattr(board,'build_sources',changed)
    with pytest.raises(ValueError,match='report identity'):
        r.run(config(),tmp_path/'run',execute=True)


def test_equivalence_input_tamper(tmp_path,lab,monkeypatch):
    def stage(folder,name,args,timeout):
        if name=='equivalence': (folder/'miter.sv').write_text('tampered')
        return {'status':'pass'}
    monkeypatch.setattr(board,'stage',stage)
    with pytest.raises(ValueError,match='equivalence input changed'):
        r.run(config(),tmp_path/'run',execute=True)


def test_comparison_resource_guard():
    a={'measurement':{'resources':{'LC':{'used':1,'available':100}},'min_fmax_mhz':40}}
    b=copy.deepcopy(a); b['measurement']['resources']['LC']['available']=200
    with pytest.raises(ValueError,match='incomparable'): r.dominates(a,b)
    assert r.select({},'baseline')==([],None)


def test_source_and_tool_drift(tmp_path,lab,monkeypatch):
    monkeypatch.setattr(campaign,'source_manifest',lambda:{'source':next(values)})
    values=iter(['before','after'])
    report=r.run(config(),tmp_path/'run',execute=True)
    assert report['status']=='fail' and not report['sources_unchanged'] and report['promoted'] is None


def test_cli_and_sealed_paths(tmp_path,lab,capsys):
    p=tmp_path/'config.json'; p.write_text(json.dumps(config()))
    root=tmp_path/'run'; ledger=tmp_path/'db'
    assert r.main(['--config',str(p),'--out',str(root),'--ledger',str(ledger),'--execute'])==0
    data=json.loads(capsys.readouterr().out)
    assert Ledger(ledger).verify(data['experiment_id'])
    with pytest.raises(ValueError,match='overlaps'): r.build(config(),root/'nested',ledger)
    with pytest.raises(ValueError,match='overlaps'): r.build(config(),tmp_path/'bad',tmp_path/'bad/db')
    with pytest.raises(ValueError): r.run(config(),tmp_path/'bad',execute=1)
    (root/'report.json').write_text('{}')
    assert not Ledger(ledger).verify(data['experiment_id'])
