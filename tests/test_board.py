import json
import hashlib
import subprocess
import pytest
from host import board


def fake_run(folder,name,args,timeout):
    if name=='map':
        ports={n:{'direction':d,'bits':[i]} for i,(n,d) in enumerate([('clk','input'),('reset_n','input'),('uart_rx_pin','input'),('uart_tx_pin','output')])}
        (folder/'mapped.json').write_text(json.dumps({'modules':{board.TOP:{'ports':ports}}}))
    elif name=='route':
        (folder/'routed.json').write_text('{"modules":{"top":{}}}')
        (folder/'timing.json').write_text('{"fmax":{"clk":{"achieved":40,"constraint":27}},"utilization":{"LUT":{"used":4,"available":10}}}')
    else: (folder/'image.fs').write_bytes(b'test image')
    return {'status':'pass'}


@pytest.mark.parametrize('target',['cpu','cpu-compact','cpu-pipelined','fir'])
def test_build(tmp_path,monkeypatch,target):
    p=tmp_path/'build'; monkeypatch.setattr(board,'stage',fake_run)
    r=board.build(target,p,execute=True)
    assert r['qualified'] and r['physical_validation']=='not_run'
    assert r['bitstream_sha256']==hashlib.sha256(b'test image').hexdigest()
    assert all(hashlib.sha256((p/n).read_bytes()).hexdigest()==v for n,v in r['source_sha256'].items())
    assert ('engine.sv' in r['source_sha256'])==(target in ('cpu','cpu-compact'))
    assert ('engine_pipeline.sv' in r['source_sha256'])==(target=='cpu-pipelined')
    assert ('kernel_serial_top #' in (p/'top.sv').read_text())==(target=='fir')
    with pytest.raises(FileExistsError): board.build(target,p)


@pytest.mark.parametrize('failure',['missing-map','bad-ports','missing-route','missing-timing','slow','weak-constraint','bad-usage','missing-pack','empty-pack','tool-fail'])
def test_fail_closed(tmp_path,monkeypatch,failure):
    called=[]
    def run(folder,name,args,timeout):
        called.append(name); result=fake_run(folder,name,args,timeout)
        if failure=='tool-fail' and name=='map': return {'status':'fail'}
        if name=='map':
            if failure=='missing-map': (folder/'mapped.json').unlink()
            if failure=='bad-ports': (folder/'mapped.json').write_text('{"modules":{"tang_nano_9k_usb":{"ports":{}}}}')
        if name=='route':
            if failure=='missing-route': (folder/'routed.json').unlink()
            if failure=='missing-timing': (folder/'timing.json').unlink()
            if failure in ('slow','weak-constraint','bad-usage'):
                p=folder/'timing.json'; s=json.loads(p.read_text()); row=s['fmax']['clk']
                if failure=='slow': row['achieved']=26
                elif failure=='weak-constraint': row['constraint']=12
                else: s['utilization']['LUT']['used']=11
                p.write_text(json.dumps(s))
        if name=='pack':
            if failure=='missing-pack': (folder/'image.fs').unlink()
            if failure=='empty-pack': (folder/'image.fs').write_bytes(b'')
        return result
    monkeypatch.setattr(board,'stage',run)
    r=board.build('cpu',tmp_path/'out',execute=True)
    assert not r['qualified'] and 'bitstream_sha256' not in r
    assert any(v['status'] in ('error','fail') for v in r['stages'].values())
    if failure in ('missing-map','bad-ports','tool-fail'): assert called==['map']
    elif failure not in ('missing-pack','empty-pack'): assert called==['map','route']


@pytest.mark.parametrize('target,kw',[('bad',{}),('cpu',{'timeout':0}),('cpu',{'seed':-1}),('cpu',{'timeout':True})])
def test_invalid(tmp_path,target,kw):
    with pytest.raises(ValueError): board.build(target,tmp_path/'out',**kw)
    assert not (tmp_path/'out').exists()


def test_prepare_and_cli(tmp_path,monkeypatch):
    assert board.main(['--target','cpu','--out',str(tmp_path/'a')])==0
    assert not json.loads((tmp_path/'a/report.json').read_text())['qualified']
    monkeypatch.setattr(board,'stage',lambda *a:{'status':'unavailable'})
    assert board.main(['--target','fir','--out',str(tmp_path/'b'),'--execute'])==1
    assert json.loads((tmp_path/'b/report.json').read_text())['stages']['route']['status']=='not_run'


@pytest.mark.parametrize('mode',['missing','pass','fail','timeout','error'])
def test_stage(tmp_path,monkeypatch,mode):
    monkeypatch.setattr(board.shutil,'which',lambda _:None if mode=='missing' else 'tool')
    def run(*a,**kw):
        if mode=='timeout': raise subprocess.TimeoutExpired('tool',1)
        if mode=='error': raise OSError('tool error')
        return subprocess.CompletedProcess(a,0 if mode=='pass' else 1)
    monkeypatch.setattr(board.subprocess,'run',run)
    assert board.stage(tmp_path,'map',['tool'],1)['status']==('unavailable' if mode=='missing' else mode)


def test_gowin_dsp_placeholder_with_zero_capacity(tmp_path, monkeypatch):
    # Reproduce the nextpnr DSP-packing accounting shape from CPU CI.
    def run(folder, name, args, timeout):
        result = fake_run(folder, name, args, timeout)
        if name == 'route':
            p = folder/'timing.json'
            report = json.loads(p.read_text())
            report['utilization']['DUMMY_CELL'] = {'used': 16, 'available': 0}
            p.write_text(json.dumps(report))
        return result
    monkeypatch.setattr(board, 'stage', run)
    report = board.build('cpu', tmp_path/'cpu', execute=True)
    assert report['qualified']
    assert report['stages']['pack']['status'] == 'pass'
    assert report['timing']['utilization']['DUMMY_CELL'] == {'used': 16, 'available': 0}


@pytest.mark.parametrize('name,row', [
    ('LUT4', {'used': 11, 'available': 10}),
    ('MULT18X18', {'used': 1, 'available': 0}),
    ('UNKNOWN_CELL', {'used': 1, 'available': 0}),
    ('DUMMY_CELL', {'used': -1, 'available': 0}),
    ('DUMMY_CELL', {'used': 1, 'available': -1}),
    ('DUMMY_CELL', {'used': True, 'available': 0}),
    ('DUMMY_CELL', {'used': 1, 'available': False}),
    ('DUMMY_CELL', {'used': 3, 'available': 2}),
])
def test_placeholder_exception_does_not_weaken_capacity_gate(tmp_path, name, row):
    p = tmp_path/'timing.json'
    p.write_text(json.dumps({'fmax': {'clk': {'achieved': 40, 'constraint': 27}},
                             'utilization': {'LUT': {'used': 4, 'available': 10},
                                             name: row}}))
    with pytest.raises(ValueError, match='invalid utilization'):
        board.timing_metrics(p)


def test_placeholder_only_is_not_physical_evidence(tmp_path):
    p = tmp_path/'timing.json'
    p.write_text(json.dumps({'fmax': {'clk': {'achieved': 40, 'constraint': 27}},
                             'utilization': {'DUMMY_CELL': {'used': 16, 'available': 0}}}))
    with pytest.raises(ValueError, match='missing physical resource'):
        board.timing_metrics(p)


def test_promoted_default_and_stable_explicit_targets(tmp_path,monkeypatch):
    monkeypatch.setattr(board,'stage',fake_run)
    default=tmp_path/'default'
    assert board.main(['--out',str(default),'--execute'])==0
    report=json.loads((default/'report.json').read_text())
    assert report['target']=='cpu-pipelined' and report['qualified']
    assert 'engine_pipeline.sv' in report['source_sha256']
    assert 'engine.sv' not in report['source_sha256']
    assert report['source_sha256']=={
        name:hashlib.sha256(data).hexdigest()
        for name,data in board.source_inputs('cpu-pipelined').items()
    }
    for target in ('cpu','cpu-compact','cpu-pipelined','fir'):
        folder=tmp_path/target
        assert board.main(['--target',target,'--out',str(folder)])==0
        result=json.loads((folder/'report.json').read_text())
        assert result['target']==target
        if target=='cpu':
            assert not (folder/'engine.sv').read_bytes().startswith(b'`define')
        if target=='cpu-compact':
            assert (folder/'engine.sv').read_bytes().startswith(b'`define AHL_COMPACT_CPU\n')
        if target=='cpu-pipelined':
            assert result['source_sha256']==report['source_sha256']
