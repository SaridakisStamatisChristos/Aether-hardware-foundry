import json
import pytest
from host import board, physical_explore as p


def fake(target, folder, *, execute, seed, timeout):
    folder.mkdir(parents=True)
    (folder/'report.json').write_text('{}')
    compact = target == 'cpu-pipelined'
    return {'target':target,'seed':seed,'device':board.DEVICE,'clock_mhz':board.FREQUENCY,
            'source_sha256':{'engine.sv':target},'qualified':execute,
            'stages':{n:{'status':'pass' if execute else 'not_run'} for n in ('map','route','pack')},
            'timing':{'utilization':{'LUT4':{'used':3000 if compact else 5900},'DFF':{'used':700 if compact else 1500}},
                      'fmax':{'clk':{'achieved':40+seed%10 if compact else 30+seed%10}}},'bitstream_sha256':'test'}


def test_real_measurement_ranking(tmp_path, monkeypatch):
    monkeypatch.setattr(board,'build',fake)
    r=p.explore(tmp_path/'x',seeds=[42,7,101],execute=True)
    assert r['comparison_ready'] and r['pareto']==['cpu-pipelined'] and r['area_choice']=='cpu-pipelined'
    assert r['candidates'][1]['summary']=={'max_lut4':3000,'max_dff':700,'min_fmax_mhz':41}
    assert len({t['report'] for row in r['candidates'] for t in row['trials']})==6
    assert json.loads((tmp_path/'x/report.json').read_text())==r
    with pytest.raises(FileExistsError): p.explore(tmp_path/'x')


def test_failed_seed_disallows_promotion(tmp_path, monkeypatch):
    def run(target, folder, **kw):
        r=fake(target,folder,**kw)
        if target=='cpu-pipelined' and kw['seed']==7:
            r['qualified']=False; r['stages']['route']['status']='fail'
        return r
    monkeypatch.setattr(board,'build',run)
    r=p.explore(tmp_path/'x',seeds=[42,7],execute=True)
    assert not r['comparison_ready'] and r['area_choice'] is None and r['pareto']==['cpu']
    assert r['candidates'][1]['summary'] is None
    assert p.main(['--out',str(tmp_path/'y'),'--seeds','42','7','--execute'])==1


@pytest.mark.parametrize('bad',[[],[1,1],[-1],[2**31],[True],list(range(17))])
def test_invalid_seeds(tmp_path,bad):
    with pytest.raises(ValueError): p.explore(tmp_path/'x',seeds=bad)
    assert not (tmp_path/'x').exists()


@pytest.mark.parametrize('bad',['identity','sources','stage'])
def test_inconsistent_trial(tmp_path,monkeypatch,bad):
    def run(target,folder,**kw):
        r=fake(target,folder,**kw)
        if kw['seed']==7:
            if bad=='identity': r['device']='other'
            elif bad=='sources': r['source_sha256']={'changed':'yes'}
            else: r['stages']['pack']['status']='fail'
        return r
    monkeypatch.setattr(board,'build',run)
    with pytest.raises(ValueError): p.explore(tmp_path/'x',seeds=[42,7],execute=True)


def test_prepare_and_timeout(tmp_path):
    r=p.explore(tmp_path/'x',seeds=[42])
    assert not r['comparison_ready'] and r['pareto']==[] and r['area_choice'] is None
    assert all(t['measurement'] is None for c in r['candidates'] for t in c['trials'])
    assert p.main(['--out',str(tmp_path/'y'),'--seeds','42'])==0
    with pytest.raises(ValueError): p.explore(tmp_path/'z',timeout=0)
    assert not (tmp_path/'z').exists()


def test_pareto_tradeoff():
    a={'max_lut4':1,'max_dff':2,'min_fmax_mhz':30}
    b={'max_lut4':2,'max_dff':1,'min_fmax_mhz':40}
    assert not p.dominates(a,b) and not p.dominates(b,a) and not p.dominates(a,a)


def test_compact_source_contract(tmp_path):
    a=board.build('cpu',tmp_path/'ref')
    b=board.build('cpu-compact',tmp_path/'compact')
    assert (tmp_path/'compact/engine.sv').read_bytes()==b'`define AHL_COMPACT_CPU\n'+(tmp_path/'ref/engine.sv').read_bytes()
    assert a['source_sha256']['engine.sv']!=b['source_sha256']['engine.sv']
    assert all(a['source_sha256'][n]==b['source_sha256'][n] for n in a['source_sha256'] if n!='engine.sv')


def test_pipelined_source_contract(tmp_path):
    report=board.build('cpu-pipelined',tmp_path/'pipe')
    assert 'engine_pipeline.sv' in report['source_sha256']
    assert 'engine.sv' not in report['source_sha256']
    assert (tmp_path/'pipe/lab_top.sv').read_bytes().startswith(b'`define AHL_PIPELINED_CPU\n')


def fake_board_stage(folder, name, args, timeout):
    from tests.test_board import fake_run
    r=fake_run(folder,name,args,timeout)
    if name=='route':
        path=folder/'timing.json'
        value=json.loads(path.read_text())
        value['utilization']={'LUT4':{'used':4000,'available':8640},'DFF':{'used':700,'available':6480}}
        path.write_text(json.dumps(value))
    return {**r,'argv':args}


def test_parallel_mapping_reuse_and_collect(tmp_path,monkeypatch):
    from collections import Counter
    calls=Counter()
    def run(folder,name,args,timeout):
        calls[name]+=1
        return fake_board_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    root=tmp_path/'compare'
    for t in p.TARGETS:
        rows=p.run_target(t,root,execute=True,seeds=[42,7,101])
        assert all(r['qualified'] for r in rows)
        assert rows[1]['stages']['map']['method']=='reuse'
        assert rows[2]['stages']['map']['origin_seed']==42
        assert len({r['mapped_sha256'] for r in rows})==1
    assert calls=={'map':2,'route':6,'pack':6}
    r=p.collect(root,seeds=[42,7,101]); assert r['comparison_ready']
    assert len(r['pareto'])==2
    assert p.main(['--out',str(root),'--seeds','42','7','101','--collect'])==0


@pytest.mark.parametrize('which',['source','mapping','timing','bitstream','provenance','missing'])
def test_collect_rejects_tampering(tmp_path,monkeypatch,which):
    monkeypatch.setattr(board,'stage',fake_board_stage)
    root=tmp_path/'compare'
    for t in p.TARGETS: p.run_target(t,root,execute=True,seeds=[42,7])
    folder=root/'cpu-pipelined'/'7'
    if which=='source': (folder/'engine_pipeline.sv').write_text('tampered')
    elif which=='mapping': (folder/'mapped.json').write_text((folder/'mapped.json').read_text()+' ')
    elif which=='bitstream': (folder/'image.fs').write_bytes(b'tampered')
    elif which=='timing':
        f=folder/'timing.json'; data=json.loads(f.read_text()); data['fmax']['clk']['achieved']=99; f.write_text(json.dumps(data))
    elif which=='provenance':
        f=folder/'report.json'; data=json.loads(f.read_text()); data['stages']['map']['origin_seed']=101; f.write_text(json.dumps(data))
    else: (folder/'report.json').unlink()
    with pytest.raises((ValueError,FileNotFoundError)): p.collect(root,seeds=[42,7])


@pytest.mark.parametrize('which',['wrong-target','map-hash','map-stage','map-command'])
def test_reuse_rejects_untrusted_mapping(tmp_path,monkeypatch,which):
    monkeypatch.setattr(board,'stage',fake_board_stage)
    first=tmp_path/'first'; board.build('cpu',first,execute=True)
    target='cpu-pipelined' if which=='wrong-target' else 'cpu'
    if which=='map-hash': (first/'mapped.json').write_text((first/'mapped.json').read_text()+' ')
    elif which in ('map-stage','map-command'):
        f=first/'report.json'; data=json.loads(f.read_text()); data['stages']['map']['status' if which=='map-stage' else 'argv']='bad'; f.write_text(json.dumps(data))
    r=board.build(target,tmp_path/'second',execute=True,reuse_map=first)
    assert not r['qualified'] and r['stages']['map']['status']=='error' and r['stages']['route']['status']=='not_run'


def test_reuse_even_when_first_route_fails(tmp_path,monkeypatch):
    def run(folder,name,args,timeout):
        if name=='route' and folder.name=='42': return {'status':'fail','argv':args}
        return fake_board_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    r=p.run_target('cpu-pipelined',tmp_path/'out',execute=True,seeds=[42,7,101])
    assert not r[0]['qualified'] and all(t['qualified'] for t in r[1:])
    assert r[1]['stages']['map']['origin_seed']==42


def test_trial_cli_and_options(tmp_path,monkeypatch):
    monkeypatch.setattr(board,'stage',fake_board_stage)
    assert p.main(['--out',str(tmp_path/'a'),'--trial-target','cpu-pipelined','--seeds','42','--execute'])==0
    assert p.main(['--out',str(tmp_path/'b'),'--candidate','cpu-compact','--seeds','42'])==0
    with pytest.raises(ValueError): p.run_target('invalid',tmp_path/'c')
    with pytest.raises(ValueError): p.explore(tmp_path/'c',workers=0)
    with pytest.raises(ValueError): p.explore(tmp_path/'c',candidate='bad')
    with pytest.raises(ValueError): p.collect(tmp_path/'c',candidate='bad')
    with pytest.raises(ValueError): board.build('cpu',tmp_path/'c',reuse_map=tmp_path/'a')
    with pytest.raises(SystemExit): p.main(['--out',str(tmp_path/'c'),'--collect','--execute'])


@pytest.mark.parametrize('bad',[{}, {'fmax':{},'utilization':{}}, {'fmax':{'clk':{'achieved':True,'constraint':27}},'utilization':{'LUT4':{'used':1,'available':8640}}}])
def test_invalid_timing_reports(tmp_path,bad):
    path=tmp_path/'timing.json'; path.write_text(json.dumps(bad))
    with pytest.raises((ValueError,KeyError)): board.timing_metrics(path)


def test_missing_netlist_modules(tmp_path):
    path=tmp_path/'mapped.json'; path.write_text('{"modules":{}}')
    with pytest.raises(ValueError): board.check_netlist(path)


def test_collect_incomplete_sweep_and_manifest(tmp_path,monkeypatch):
    def run(folder,name,args,timeout):
        if name=='route' and folder.parent.name=='cpu-pipelined': return {'status':'fail','argv':args}
        return fake_board_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    root=tmp_path/'compare'
    for t in p.TARGETS: p.run_target(t,root,execute=True,seeds=[42])
    assert p.main(['--out',str(root),'--seeds','42','--collect'])==1
    f=root/'cpu-pipelined'/'42'/'report.json'; data=json.loads(f.read_text()); data['source_sha256']={}; f.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='source manifest'): p.collect(root,seeds=[42])


def test_first_mapping_failure_does_not_get_reused(tmp_path,monkeypatch):
    def run(folder,name,args,timeout):
        if name=='map' and folder.name=='42': return {'status':'fail','argv':args}
        return fake_board_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    r=p.run_target('cpu-pipelined',tmp_path/'out',execute=True,seeds=[42,7])
    assert not r[0]['qualified'] and r[1]['qualified']
    assert 'method' not in r[1]['stages']['map']
