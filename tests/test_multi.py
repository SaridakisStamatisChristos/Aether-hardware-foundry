import json
from collections import Counter
from copy import deepcopy
import pytest
from host import multi, board
from pico.multi_client import MultiClient
from tests.test_discovery import fake_stage

CONFIG=json.loads((board.ROOT/'examples/multi.json').read_text())


def test_manifest_and_preview(tmp_path):
    entries=multi.parse(CONFIG); client,full=multi.manifest(entries)
    assert client['identity']==int(full[:16],16)
    assert multi.manifest(entries[::-1])!= (client,full)
    changed=deepcopy(CONFIG); changed[0]['name']='other'
    assert multi.manifest(multi.parse(changed))!=(client,full)
    r=multi.build(CONFIG,tmp_path/'preview',seeds=[42,7]); assert not r['qualified']
    assert r['manifest']==client and len(r['trials'])==2
    assert json.loads((tmp_path/'preview/report.json').read_text())==r
    assert (tmp_path/'preview/verify/multi_serial_top.sv').read_bytes()==(tmp_path/'preview/42/multi_serial_top.sv').read_bytes()
    assert 'multi_kernel_2' in (tmp_path/'preview/42/kernel_2.sv').read_text()
    assert len({x[0] for x in multi.vectors(entries)})==256
    assert all(s['status']=='not_run' for s in r['stages'].values())
    with pytest.raises(FileExistsError): multi.build(CONFIG,tmp_path/'preview')


@pytest.mark.parametrize('bad',[None,[],[{}]*17,[{}]*2,[dict(CONFIG[0],name='bad-name'),CONFIG[1]],[CONFIG[0],CONFIG[0]],[dict(CONFIG[0],kernel=None),CONFIG[1]],[dict(CONFIG[0],kernel={'invalid':1}),CONFIG[1]],[dict(CONFIG[0],kernel={'width':32,'length':2}),CONFIG[1]],[dict(CONFIG[0],architecture='bad'),CONFIG[1]],[dict(CONFIG[0],lanes=1),CONFIG[1]]])
def test_invalid_config(bad,tmp_path):
    with pytest.raises(ValueError): multi.build(bad,tmp_path/'bad')
    assert not (tmp_path/'bad').exists()


def test_architecture_options():
    for family in ('tree','datapath_width','folded'):
        c=deepcopy(CONFIG); c[0]['architecture']=family
        assert len(multi.sources(multi.parse(c)))==8


def test_execute_and_reuse(tmp_path,monkeypatch):
    calls=Counter()
    def run(folder,name,args,timeout): calls[name]+=1; return fake_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    r=multi.build(CONFIG,tmp_path/'run',execute=True,seeds=[42,7,101]); assert r['qualified']
    assert calls['map']==1 and calls['route']==calls['pack']==3
    assert r['trials'][2]['stages']['map']['origin_seed']==42
    assert calls['tb_multi_dispatch_simulate']==calls['tb_multi_uart_simulate']==1


@pytest.mark.parametrize('failure',['tb_multi_dispatch_compile','tb_multi_uart_simulate','route'])
def test_failed_gate(tmp_path,monkeypatch,failure):
    def run(folder,name,args,timeout):
        if name==failure: return {'status':'fail','argv':args}
        return fake_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    r=multi.build(CONFIG,tmp_path/'run',execute=True,seeds=[42]); assert not r['qualified']
    assert bool(r['trials'])==(failure=='route')


def test_client_and_poison():
    entries=multi.parse(CONFIG); manifest,_=multi.manifest(entries); calls=[]
    def call(op,a,b):
        calls.append((op,a,b))
        if not op: return manifest['identity']
        k=entries[op-48][1].kernel
        return k.evaluate({'a':a,'b':b} if len(k.ports)==2 else {'a':a})
    c=MultiClient(call,**manifest)
    for op,a,b,s,r in multi.vectors(entries):
        if op in (48,49,50) and not s: assert c.run(entries[op-48][0],a,b)==r
    for n,a,b in [('bad',0,0),([],0,0),('dot',256,0),('dot',True,0),('fir',0,1)]:
        before=len(calls)
        with pytest.raises(ValueError): c.run(n,a,b)
        assert len(calls)==before and not c.poisoned
    c.call=lambda *args: -1
    with pytest.raises(RuntimeError): c.run('dot',0)
    with pytest.raises(RuntimeError,match='poisoned'): c.run('fir',0)
    with pytest.raises(RuntimeError): MultiClient(lambda *args: 0,**manifest)


@pytest.mark.parametrize('field,value',[('name',''),('name','fir'),('opcode',49),('packed_width',33),('result_width',0),('two_ports',1)])
def test_client_invalid_manifest(field,value):
    m,_=multi.manifest(multi.parse(CONFIG)); m['entries'][0][field]=value
    with pytest.raises(ValueError): MultiClient(lambda *args: pytest.fail('must not call'),**m)


def test_client_bad_shape_and_identity():
    for identity,entries in [(True,[]),(0,[{},{}]),(0,[]),(0,[None,None])]:
        with pytest.raises(ValueError): MultiClient(lambda *args: pytest.fail('must not call'),identity,entries)


def test_board_source_guard_and_cli(tmp_path,monkeypatch):
    for bad in [{},{'top.sv':b'', 'pins.cst':b'', '..':b''},{'top.sv':'text','pins.cst':b''}]:
        with pytest.raises(ValueError): board.build_sources('multi',tmp_path/'bad',bad)
    src=multi.sources(multi.parse(CONFIG))
    with pytest.raises(ValueError): board.build_sources('multi',tmp_path/'bad',src,timeout=0)
    with pytest.raises(ValueError): board.build_sources('multi',tmp_path/'bad',src,reuse_map=tmp_path)
    args=['--config',str(board.ROOT/'examples/multi.json'),'--seeds','42','--out']
    assert multi.main([*args,str(tmp_path/'preview')])==0
    monkeypatch.setattr(board,'stage',lambda *args:{'status':'unavailable'})
    assert multi.main([*args,str(tmp_path/'fail'),'--execute'])==1


def test_full_width_and_bad_trial_identity(tmp_path,monkeypatch):
    cfg=[{'name':'wide','kernel':{'kind':'dot','width':32,'length':1},'architecture':'tree'},CONFIG[1]]
    entries=multi.parse(cfg)
    rtl=multi.sources(entries)['multi_serial_top.sv']
    assert b"wire bad_0 = 1'b0;" in rtl and b'.in_a(a[31:0])' in rtl
    assert multi.manifest(entries)[0]['entries'][0]['result_width']==64
    real=board.build_sources
    def corrupt(*args,**kwargs):
        r=real(*args,**kwargs); r['seed']=-1; return r
    monkeypatch.setattr(board,'build_sources',corrupt)
    with pytest.raises(ValueError,match='identity'): multi.build(cfg,tmp_path/'bad',seeds=[42])
