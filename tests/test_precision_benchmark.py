import itertools
import json
import random
import pytest
from host.architecture import Kernel, Architecture, candidates
from host.precision import CompactTree, bits, digits, ranges
from host.benchmark import workload, measure, benchmark, select, main

@pytest.mark.parametrize('signed',[False,True])
@pytest.mark.parametrize('kind',['dot','squares','fir'])
@pytest.mark.parametrize('w',[1,2,3])
def test_exhaustive_small(signed,kind,w):
    n=2; lo=-(1<<(w-1)) if signed else 0; hi=(1<<(w-1))-1 if signed else (1<<w)-1
    operands=list(itertools.product(range(lo,hi+1),repeat=n))
    coeffs=operands if kind=='fir' else [()]
    for coeff in coeffs:
        k=Kernel(kind,w,n,signed,w-1,None,coeff); a=CompactTree(k,'tree',n)
        for x in operands:
            for y in operands if kind=='dot' else [()]:
                v=k.pack({'a':x,'b':y} if kind=='dot' else {'a':x})
                rhs=y if kind=='dot' else x if kind=='squares' else coeff
                expect=(sum(i*j for i,j in zip(x,rhs))//(1<<(w-1)))%(1<<k.result_width)
                assert a.evaluate_bits(v)==expect==k.evaluate(v)
        assert all(b<=k.acc_width for level in a.widths for b in level)

@pytest.mark.parametrize('signed',[False,True])
@pytest.mark.parametrize('kind',['dot','squares','fir'])
def test_large_odd_and_wrap(signed,kind):
    rng=random.Random(67)
    for w,n in [(1,1),(8,7),(16,33),(32,64)]:
        lo=-(1<<(w-1)) if signed else 0; hi=(1<<(w-1))-1 if signed else (1<<w)-1
        coeff=tuple(rng.randint(lo,hi) for _ in range(n)) if kind=='fir' else ()
        k=Kernel(kind,w,n,signed,w-1,w,coeff); a=CompactTree(k,'tree',n)
        for v in workload(k,40,11): assert a.evaluate_bits(v)==k.evaluate(v)
        src=a.verilog(); assert 'module generated_kernel' in src and 'final_result' in src
        assert a.metrics()['register_bits']<=Architecture(k,'tree',n).metrics()['register_bits']
        assert a.metrics()['multiplier_slots']==(0 if kind=='fir' else n)
        assert src.count(' * ')==(0 if kind=='fir' else n)

def test_digits_and_bits():
    for i in range(-4096,4097):
        ds=digits(i); assert sum(d*(1<<s) for s,d in ds)==i
        assert all(b-a>1 for (a,_),(b,_) in zip(ds,ds[1:]))
    for i in (-2**31,2**32-1): assert sum(d*(1<<s) for s,d in digits(i))==i
    assert bits(-128,127,True)==8 and bits(0,255,False)==8
    with pytest.raises(ValueError): bits(-1,1,False)
    with pytest.raises(ValueError): CompactTree(Kernel(),'folded',1)
    k=Kernel('fir',8,3,True,7,None,(0,-1,1)); a=CompactTree(k,'tree',3)
    assert ranges(k)[0]==((0,0),(-127,128),(-128,127))
    assert a.evaluate_bits(k.pack({'a':[127,1,0]}))==(1<<k.result_width)-1
    assert a.verilog().count(' * ')==0

@pytest.mark.parametrize('n',[1,3,8])
def test_fair_workload(n):
    k=Kernel(length=n); vectors=list(workload(k,37,8)); reports=[]
    for a in (*candidates(k),CompactTree(k,'tree',n)):
        _,r=measure(a,vectors); assert r['completed']==37
        assert r['cycles_excluding_reset_and_idle_drain']==36*a.interval+a.latency+1
        assert r['latency_min']==r['latency_max']==a.latency
        reports.append(r)
    assert len({r['result_sha256'] for r in reports})==1
    with pytest.raises(ValueError): measure(a,[])
    with pytest.raises(ValueError): list(workload(k,0,1))

def test_report_and_budget(tmp_path,monkeypatch):
    from host import benchmark as b
    k=Kernel('fir',8,3,True,3,None,(0,-7,8)); r=benchmark(k,tmp_path/'a',count=10,budgets={'multiplier_slots':0})
    assert r['structural_choice']=='compact_tree_3'
    assert len(r['candidates'])==5
    assert r['workload_sha256']==json.loads((tmp_path/'a/report.json').read_text())['workload_sha256']
    assert select(r['candidates'],{'register_bits':0})==[]
    with pytest.raises(ValueError): select([],{'fake':1})
    with pytest.raises(ValueError): select([],{'register_bits':True})
    with pytest.raises(ValueError): benchmark(k,tmp_path/'b',timeout=0)
    with pytest.raises(ValueError): benchmark(Kernel(length=64),tmp_path/'b',count=2048)
    with pytest.raises(FileExistsError): benchmark(k,tmp_path/'a')
    monkeypatch.setattr(b,'run_tool',lambda *args:{'status':'unavailable'})
    r=benchmark(k,tmp_path/'b',count=2,execute=True)
    assert all(c['stages']['compile']['status']=='unavailable' for c in r['candidates'])
    monkeypatch.setattr(b,'run_tool',lambda *args:{'status':'pass'})
    r=benchmark(k,tmp_path/'c',count=2,execute=True)
    assert all(c['stages']['simulate']['status']=='pass' and c['stages']['synthesize']['status']=='error' for c in r['candidates'])
    monkeypatch.setattr(b,'netlist_metrics',lambda *args:{'cells':7})
    r=benchmark(k,tmp_path/'d',count=2,execute=True)
    assert all(c['stages']['synthesize']['netlist']['cells']==7 for c in r['candidates'])

def test_cli(tmp_path,monkeypatch):
    import sys
    monkeypatch.setattr(sys,'argv',['benchmark','--length','1','--count','2','--budget','multiplier_slots=1','--out',str(tmp_path/'a')]); assert main()==0
    for bad in [['--budget','x'],['--budget','x=1','--budget','x=2']]:
        monkeypatch.setattr(sys,'argv',['benchmark','--out',str(tmp_path/'b'),*bad]);
        with pytest.raises(SystemExit): main()
