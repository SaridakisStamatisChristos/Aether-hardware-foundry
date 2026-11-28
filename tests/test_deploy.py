import json
import pytest
from host.architecture import Kernel,Architecture
from host.precision import CompactTree
from host.deploy import build, wrapper, identity, main
from pico.kernel_client import KernelClient,RUN

@pytest.mark.parametrize('family',['folded','tree','compact'])
@pytest.mark.parametrize('kind',['dot','squares','fir'])
def test_image(family,kind,tmp_path):
    k=Kernel(kind,8,3,True,4,13,(0,-7,8) if kind=='fir' else ())
    a=CompactTree(k,'tree',3) if family=='compact' else Architecture(k,family,1 if family=='folded' else 3)
    r=build(a,tmp_path/'image'); m=r['client']; assert m['identity']==identity(a)
    def call(op,x=0,y=0):
        if op==0:return m['identity']
        assert op==RUN
        return k.evaluate({'a':x,'b':y} if kind=='dot' else {'a':x})
    c=KernelClient(call,**m)
    v=k.pack({p:[-128,0,127] for p in k.ports}); assert c.run(v['a'],v.get('b',0))==k.evaluate(v)
    src=(tmp_path/'image/kernel_serial_top.sv').read_text(); assert 'a[31:24]' in src and 'busy,response_valid' in src
    assert ('b[31:24]' in src)==(kind=='dot')
    assert 'exchange(48' in (tmp_path/'image/tb_uart_kernel.sv').read_text()
    assert 'run_demo(call)' not in (tmp_path/'image/main.py').read_text()
    assert 'client.run(0)' in (tmp_path/'image/run_kernel.py').read_text()
    assert r['stages']['compile']['status']=='not_run'

def test_manifest_and_fail_closed():
    for bad in [(False,8,8,True),(1,0,8,True),(1,8,65,True),(1,8,8,1)]:
        with pytest.raises(ValueError): KernelClient(lambda *_:1,*bad)
    with pytest.raises(RuntimeError,match='identity'): KernelClient(lambda *_:2,1,8,8,True)
    c=KernelClient(lambda op,*_:1 if op==0 else 256,1,8,8,False)
    for v in (-1,256,True):
        with pytest.raises(ValueError): c.run(v)
    with pytest.raises(ValueError): c.run(0,1)
    with pytest.raises(RuntimeError,match='result'): c.run(0)
    with pytest.raises(RuntimeError,match='poisoned'): c.run(0)

def test_bounds_and_tools(tmp_path,monkeypatch):
    from host import deploy as d
    with pytest.raises(ValueError): wrapper(Architecture(Kernel(length=5),'folded',1))
    k=Kernel('dot',32,1,False); a=Architecture(k,'folded',1)
    assert "wire invalid_args = 1'b0;" in wrapper(a)
    with pytest.raises(ValueError): build(a,tmp_path/'bad',timeout=0)
    monkeypatch.setattr(d,'run_tool',lambda *args:{'status':'unavailable'})
    r=build(a,tmp_path/'a',execute=True); assert r['stages']['simulate']['status']=='not_run'
    def successful_tool(folder,name,args,timeout):
        if name=='yosys': (folder/'netlist.json').write_text('{"modules":{"kernel_serial_top":{"cells":{}}}}')
        return {'status':'pass'}
    monkeypatch.setattr(d,'run_tool',successful_tool)
    r=build(a,tmp_path/'b',execute=True); assert all(s['status']=='pass' for s in r['stages'].values())
    assert json.loads((tmp_path/'b/report.json').read_text())['client']['packed_width']==32
    import sys
    monkeypatch.setattr(sys,'argv',['deploy','--out',str(tmp_path/'c'),'--architecture','folded']); assert main()==0
    monkeypatch.setattr(sys,'argv',['deploy','--out',str(tmp_path/'d'),'--architecture','compact']); assert main()==0
