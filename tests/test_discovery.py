import json
from collections import Counter
from pathlib import Path
import pytest
from host import board, discovery as d
from host.architecture import Kernel


def fake_stage(folder,name,args,timeout):
    if name=='map':
        ports={n:{'direction':direction,'bits':[i]} for i,(n,direction) in enumerate([('clk','input'),('reset_n','input'),('uart_rx_pin','input'),('uart_tx_pin','output')])}
        (folder/'mapped.json').write_text(json.dumps({'modules':{board.TOP:{'ports':ports}}}))
    elif name=='route':
        (folder/'routed.json').write_text('{"modules":{"top":{}}}')
        compact=folder.parent.name.startswith('compact')
        usage={k:{'used':0,'available':100} for k in d.RESOURCE_KEYS}
        usage['LUT4']['used']=10 if compact else 20
        usage['DFF']['used']=5 if compact else 10
        (folder/'timing.json').write_text(json.dumps({'fmax':{'clk':{'achieved':40,'constraint':27}},'utilization':usage}))
    elif name=='pack': (folder/'image.fs').write_bytes(b'test image')
    return {'status':'pass','argv':args}


@pytest.mark.parametrize('k',[Kernel('dot',4,3),Kernel('squares',4,3,False),Kernel('fir',8,3,True,3,None,(0,-7,8))])
def test_preview(k,tmp_path):
    r=d.discover(k,tmp_path/'sweep',count=8,seeds=[42])
    assert len(r['candidates'])==k.length+2
    assert not r['comparison_ready'] and r['area_choice'] is None and not r['qualified_pareto']
    for row in r['candidates']:
        assert row['verification']['benchmark']['result_sha256']==r['expected_result_sha256']
        assert all(s['status']=='not_run' for s in row['verification']['stages'].values())
        assert len(row['trials'])==1 and not row['qualified']
        assert (tmp_path/'sweep'/row['name']/'verify/tb_uart_kernel.sv').exists()
    assert json.loads((tmp_path/'sweep/report.json').read_text())==r
    with pytest.raises(FileExistsError): d.discover(k,tmp_path/'sweep',count=8)


def test_full_sweep_reuses_mapping_and_selects(tmp_path,monkeypatch):
    counts=Counter()
    def run(folder,name,args,timeout):
        counts[name]+=1; return fake_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    r=d.discover(Kernel('dot',4,2),tmp_path/'out',count=8,seeds=[42,7])
    # Preview never invokes tools or promotes a candidate.
    assert not counts and not r['comparison_ready']
    r=d.discover(Kernel('dot',4,2),tmp_path/'run',count=8,seeds=[42,7],execute=True)
    assert r['comparison_ready'] and r['area_choice']=='compact_tree_2'
    assert counts['map']==4 and counts['route']==counts['pack']==8
    assert all(c['trials'][1]['stages']['map']['method']=='reuse' for c in r['candidates'])
    assert all(c['measurement']['min_fmax_mhz']==40 for c in r['candidates'])
    assert counts['uart_simulate']==counts['reset_simulate']==counts['benchmark_simulate']==4


@pytest.mark.parametrize('failure',['compile','simulate','route','missing_resource'])
def test_failed_evidence(tmp_path,monkeypatch,failure):
    def run(folder,name,args,timeout):
        if folder.parent.name=='compact_tree_2':
            if (failure,name)==('compile','benchmark_compile') or (failure,name)==('simulate','uart_simulate') or (failure,name)==('route','route') and folder.name=='7':
                return {'status':'fail','argv':args}
            if failure=='missing_resource' and name=='route':
                r=fake_stage(folder,name,args,timeout)
                p=folder/'timing.json'; v=json.loads(p.read_text()); del v['utilization']['BSRAM']; p.write_text(json.dumps(v)); return r
        return fake_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    args=(Kernel('dot',4,2),tmp_path/'run')
    if failure=='missing_resource':
        with pytest.raises(KeyError): d.discover(*args,count=8,seeds=[42,7],execute=True)
    else:
        r=d.discover(*args,count=8,seeds=[42,7],execute=True)
        assert not r['comparison_ready'] and r['area_choice'] is None
        row=r['candidates'][-1]; assert not row['qualified'] and row['measurement'] is None
        assert row['name'] not in r['qualified_pareto']
        if failure!='route': assert not row['trials']


def test_guardrails(tmp_path):
    for k,kw in [(Kernel('dot',16,3),{}),(Kernel('dot',4,2),{'seed':True}),(Kernel('dot',4,2),{'seeds':[42,42]}),(Kernel('dot',1,32),{'count':2048})]:
        with pytest.raises(ValueError): d.discover(k,tmp_path/'bad',**kw)
        assert not (tmp_path/'bad').exists()
    with pytest.raises(ValueError): board.source_inputs('accelerator')
    with pytest.raises(ValueError): board.source_inputs('cpu',architecture=d.bank(Kernel("dot",4,2))[0])
    with pytest.raises(ValueError): board.build('accelerator',tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


def test_frontier_and_inconsistent_route():
    def row(n,lut,interval,qualified=True):
        return {'name':n,'qualified':qualified,'measurement':{'max_resources':{k:lut for k in d.RESOURCE_KEYS},'latency_cycles':1,'initiation_interval':interval,'min_fmax_mhz':40}}
    assert d.frontier([row('a',1,2),row('b',2,1),row('c',3,2),row('d',0,1,False)])==['a','b']
    a=d.bank(Kernel('dot',4,2))[0]
    assert d.routed_measurement(a,[{'qualified':False}]) is None
    with pytest.raises(ValueError): d.routed_measurement(a,[{'qualified':True,'stages':{}}])


def test_trial_identity_mismatch(tmp_path,monkeypatch):
    real=board.build
    def corrupt(*args,**kwargs):
        r=real(*args,**kwargs); r['seed']=-1; return r
    monkeypatch.setattr(board,'build',corrupt)
    with pytest.raises(ValueError,match='identity'): d.discover(Kernel('dot',4,2),tmp_path/'out',count=4,seeds=[42])


def test_cli(tmp_path,monkeypatch):
    assert d.main(['--out',str(tmp_path/'preview'),'--width','4','--length','2','--seeds','42','--count','4'])==0
    monkeypatch.setattr(board,'stage',lambda *args:{'status':'unavailable'})
    assert d.main(['--out',str(tmp_path/'failed'),'--width','4','--length','2','--seeds','42','--count','4','--execute'])==1
