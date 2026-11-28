import itertools
import json
import random
import pytest
from host.architecture import Kernel, Architecture, Machine, candidates, pareto, decode
from host.explore import stimulus, scoreboard, explore, main

@pytest.mark.parametrize('kind',['dot','squares','fir'])
@pytest.mark.parametrize('signed',[False,True])
@pytest.mark.parametrize('length',[1,3,8,17])
def test_architecture_equivalence(kind,signed,length):
    k=Kernel(kind,8,length,signed,3,11,tuple((i-3 if signed else i) for i in range(length)) if kind=='fir' else ())
    stream=list(stimulus(k,300,42))
    for a in candidates(k):
        rows,r=scoreboard(a,stream)
        assert r['accepted']==r['completed']+r['flushed']
        assert r['completed']>0 and len(rows)==len(stream)
        assert a.verilog().count(' * ')==a.lanes
        assert a.metrics()['initiation_interval']==a.interval
    assert len(pareto(candidates(k)))>0

@pytest.mark.parametrize('signed',[False,True])
@pytest.mark.parametrize('width',[1,2,3])
def test_exhaustive_dot(width,signed):
    k=Kernel('dot',width,2,signed,width-1)
    for aa in itertools.product(range(k.minimum,k.maximum+1),repeat=2):
        for bb in itertools.product(range(k.minimum,k.maximum+1),repeat=2):
            v=k.pack({'a':aa,'b':bb})
            assert k.unpack(v)=={'a':aa,'b':bb}
            # Separate integer oracle, floor division not implementation shift.
            expected=((aa[0]*bb[0]+aa[1]*bb[1])//(2**(width-1)))%(2**k.result_width)
            assert k.evaluate(v)==expected

@pytest.mark.parametrize('kind',['dot','squares','fir'])
@pytest.mark.parametrize('signed',[True,False])
def test_maximum_width(kind,signed):
    w=32; n=64; lo=-(1<<31) if signed else 0; hi=(1<<31)-1 if signed else (1<<32)-1
    k=Kernel(kind,w,n,signed,31,32,(lo,hi)*32 if kind=='fir' else ())
    v=k.pack({p:[lo,hi]*32 for p in k.ports})
    for a in (candidates(k)[0],candidates(k)[6],candidates(k)[-1]):
        m=Machine(a); assert m.step(True,v)==(False,0)
        for i in range(a.latency):
            valid,result=m.step()
            assert valid==(i==a.latency-1)
        assert result==k.evaluate(v)
        assert m.step(reset=True)==(False,0)

@pytest.mark.parametrize('kw',[{'kind':'bad'},{'width':0},{'width':True},{'width':33},{'length':0},{'length':65},{'signed':1},{'fraction':8},{'fraction':-1},{'output_width':0},{'output_width':100},{'coefficients':(1,)},{'kind':'fir'},{'kind':'fir','length':1,'coefficients':(128,)},{'coefficients':[]}])
def test_invalid_kernel(kw):
    with pytest.raises(ValueError): Kernel(**kw)

@pytest.mark.parametrize('family,lanes',[('bad',1),('tree',1),('folded',0),('folded',9),('folded',True)])
def test_invalid_arch(family,lanes):
    with pytest.raises(ValueError): Architecture(Kernel(),family,lanes)

def test_invalid_operands():
    k=Kernel(length=1)
    for v in ({},{'a':256,'b':0},{'a':True,'b':0},None):
        with pytest.raises(ValueError): k.evaluate(v)
    for v in ({},{'a':[128],'b':[0]},{'a':[0,0],'b':[0]},{'a':None,'b':[0]},None):
        with pytest.raises(ValueError): k.pack(v)
    for c in (0,10001,True):
        with pytest.raises(ValueError): list(stimulus(k,c))
    assert decode(255,8,True)==-1
    assert decode(255,8,False)==255

def test_pipeline_burst_and_reset():
    k=Kernel(length=3); a=Architecture(k,'tree',3); m=Machine(a)
    v=k.pack({'a':[1,-2,3],'b':[4,5,6]})
    for _ in range(a.latency): assert not m.step(True,v)[0]
    for _ in range(10): assert m.step(True,v)==(True,12)
    assert m.step(reset=True)==(False,0)
    for _ in range(a.latency+2): assert m.step()==(False,0)

def test_folded_ignores_busy_input():
    k=Kernel(length=3); a=Architecture(k,'folded',2); m=Machine(a)
    v=k.pack({'a':[1,-2,3],'b':[4,5,6]})
    assert m.ready and m.step(True,v)==(False,0) and not m.ready
    assert m.step(True,None)==(False,0)
    assert m.step(True,None)==(True,12) and m.ready
    assert m.step()==(False,12)

def test_pareto():
    arch=candidates(Kernel(length=8)); front=pareto(arch)
    assert arch[0] in front and arch[-1] in front
    assert arch[4] not in front # 5 lanes same cycles as 4, more adders/multipliers
    assert pareto([])==()

def test_build(tmp_path,monkeypatch):
    from host import explore as ex
    k=Kernel('fir',4,3,True,2,4,(-8,0,7))
    out=tmp_path/'a'; r=explore(k,out,cycles=32)
    assert r==json.loads((out/'report.json').read_text()) 
    assert len(r['candidates'])==4
    assert all(c['stages']['compile']['status']=='not_run' for c in r['candidates'])
    with pytest.raises(FileExistsError): explore(k,out)
    with pytest.raises(ValueError): explore(k,tmp_path/'b',timeout=0)
    monkeypatch.setattr(ex,'run_tool',lambda *args:{'status':'unavailable'})
    r=explore(k,tmp_path/'c',cycles=32,execute=True)
    assert all(c['stages']['simulate']['status']=='not_run' for c in r['candidates'])
    monkeypatch.setattr(ex,'run_tool',lambda *args:{'status':'pass'})
    r=explore(k,tmp_path/'d',cycles=32,execute=True)
    assert all(c['stages']['synthesize']['status']=='error' for c in r['candidates'])
    monkeypatch.setattr(ex,'netlist_metrics',lambda *args:{'cells':42})
    monkeypatch.setattr('sys.argv',['explore','--length','1','--cycles','8','--out',str(tmp_path/'e'),'--execute'])
    assert main()==0
    monkeypatch.setattr(ex,'run_tool',lambda *args:{'status':'fail'})
    monkeypatch.setattr('sys.argv',['explore','--length','1','--cycles','8','--out',str(tmp_path/'f'),'--execute'])
    assert main()==1

@pytest.mark.parametrize('kind',['dot','squares','fir'])
@pytest.mark.parametrize('signed',[False,True])
def test_small_exhaustive_architectures(kind,signed):
    n=2; w=2; lo=-2 if signed else 0; hi=1 if signed else 3
    k=Kernel(kind,w,n,signed,1,3,(lo,hi) if kind=='fir' else ())
    for a in candidates(k):
        m=Machine(a)
        for row in itertools.product(range(lo,hi+1),repeat=n*len(k.ports)):
            aa=row[:n]; bb=row[n:] if kind=='dot' else aa if kind=='squares' else (lo,hi)
            v=k.pack({p:row[i*n:(i+1)*n] for i,p in enumerate(k.ports)})
            assert m.ready and m.step(True,v)[0] is False
            for _ in range(a.latency-1): assert m.step()[0] is False
            assert m.step()==(True,(sum(x*y for x,y in zip(aa,bb))//2)%8)

@pytest.mark.parametrize('family,lanes',[('folded',1),('folded',3),('tree',5)])
def test_reset_every_inflight_stage(family,lanes):
    k=Kernel(length=5); a=Architecture(k,family,lanes); v=k.pack({'a':[1]*5,'b':[2]*5})
    for offset in range(1,a.latency+1):
        m=Machine(a); m.step(True,v)
        for _ in range(offset-1): assert not m.step()[0]
        assert m.step(True,v,reset=True)==(False,0) and m.ready
        for _ in range(a.latency+1): assert m.step()==(False,0)
        assert m.step(True,v)==(False,0)
        for _ in range(a.latency-1): assert not m.step()[0]
        assert m.step()==(True,10)

def test_exploration_budget(tmp_path):
    with pytest.raises(ValueError): explore(Kernel(length=64),tmp_path/'large',cycles=10000)
    assert not (tmp_path/'large').exists()

def test_oracle_detects_invalid_model(monkeypatch):
    from host import explore as ex
    a=Architecture(Kernel(length=2))
    with pytest.raises(AssertionError,match='did not drain'):
        scoreboard(a,[(False,True,{'a':0,'b':0})])
    monkeypatch.setattr(ex.Machine,'step',lambda *args,**kwargs:(True,999))
    with pytest.raises(AssertionError,match='architecture mismatch'):
        scoreboard(a,stimulus(a.kernel,2))
