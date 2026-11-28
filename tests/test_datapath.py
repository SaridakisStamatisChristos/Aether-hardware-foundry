import itertools
import random
import pytest
from host.architecture import Kernel
from host.precision import CompactTree
from host.datapath import DatapathTree, equivalence_sources, equivalence_command
from host.benchmark import measure, workload
from host.explore import scoreboard, stimulus
from host import discovery as d, board
from tests.test_discovery import fake_stage


@pytest.mark.parametrize('signed',[False,True])
@pytest.mark.parametrize('kind',['dot','squares','fir'])
@pytest.mark.parametrize('order',['source','width'])
def test_exhaustive_small(signed,kind,order):
    # All 2-bit lane patterns, coefficient patterns and legal fractions/output widths.
    operands=list(itertools.product(range(-2,2) if signed else range(4),repeat=2))
    for coeff in operands if kind=='fir' else [()]:
        for fraction in (0,1):
            for ow in range(1,6):
                k=Kernel(kind,2,2,signed,fraction,ow,coeff)
                a=DatapathTree(k,'tree',2,order)
                for x in operands:
                    for y in operands if kind=='dot' else [()]:
                        v=k.pack({'a':x,'b':y} if kind=='dot' else {'a':x})
                        rhs=y if kind=='dot' else x if kind=='squares' else coeff
                        expected=(sum(i*j for i,j in zip(x,rhs))//(1<<fraction))%(1<<ow)
                        assert a.evaluate_bits(v)==expected


@pytest.mark.parametrize('order',['source','width'])
def test_large_odd_and_reset(order):
    rng=random.Random(741852)
    for w,n in [(1,1),(4,7),(8,5),(16,33),(32,64)]:
        for signed in (True,False):
            lo=-(1<<(w-1)) if signed else 0; hi=(1<<(w-1))-1 if signed else (1<<w)-1
            for kind in ('dot','squares','fir'):
                coeff=tuple(0 if i%2 else rng.randint(lo,hi) for i in range(n)) if kind=='fir' else ()
                k=Kernel(kind,w,n,signed,w-1,w,coeff)
                a=DatapathTree(k,'tree',n,order)
                vectors=list(workload(k,32,42))
                assert all(a.evaluate_bits(v)==k.evaluate(v) for v in vectors)
                assert len(a.layout)==a.depth+1 and len(a.layout[-1])==1
                assert all(1<=b<=a.modulus_width for level in a.widths for b in level)
                assert measure(a,vectors)[1]['completed']==32
                scoreboard(a,list(stimulus(k,64,7)))
                assert 'module generated_kernel' in a.verilog()


def test_sparse_and_width_order():
    k=Kernel('fir',5,6,True,1,6,(0,-15,1,7,2,0))
    a,b=(DatapathTree(k,'tree',6,o) for o in ('source','width'))
    assert [n.children[0] for n in a.layout[0]]==[1,2,3,4]
    assert a.layout[1]!=b.layout[1] and a.verilog()!=b.verilog()
    assert a.metrics()['register_bits']<CompactTree(k,'tree',6).metrics()['register_bits']
    assert a.metrics()['multiplier_slots']==0 and ' * ' not in a.verilog()
    assert a.latency==b.latency==CompactTree(k,'tree',6).latency
    assert 'stage_0_0 <= 0;' not in a.verilog()
    assert 'valid_0 <= 0;' in a.verilog()
    for signed in (True,False):
        k=Kernel('fir',3,5,signed,2,1,(0,)*5)
        z=DatapathTree(k,'tree',5)
        assert z.metrics()['adder_slots']==0 and all(len(l)==1 for l in z.layout)
        assert 'term0 = 1\'d0;' in z.verilog()
        assert all(z.evaluate_bits(v)==0 for v in workload(k,32,7))
    with pytest.raises(ValueError): DatapathTree(k,'tree',5,'bad')
    with pytest.raises(ValueError): d.bank(k,optimized=1)


def test_expanded_discovery(tmp_path,monkeypatch):
    k=Kernel('dot',4,2,True,1,3)
    assert len(d.bank(k))==4 and len(d.bank(k,optimized=True))==6
    monkeypatch.setattr(board,'stage',fake_stage)
    r=d.discover(k,tmp_path/'sweep',count=8,seeds=[42,7],execute=True,optimized=True)
    assert r['comparison_ready'] and r['optimized_datapath']
    assert all(c['qualified'] and c['verification']['benchmark']['result_sha256']==r['expected_result_sha256'] for c in r['candidates'])
    assert [c['name'] for c in r['candidates'][-2:]]==['datapath_source_2','datapath_width_2']
    assert d.main(['--out',str(tmp_path/'preview'),'--kind','dot','--width','4','--length','2','--output-width','3','--optimized','--count','4','--seeds','42'])==0


def test_formal_gate_and_miter(tmp_path,monkeypatch):
    k=Kernel('dot',4,2,True,1,3)
    a=DatapathTree(k,'tree',2)
    sources=equivalence_sources(a)
    assert b'module reference_kernel(' in sources['reference_kernel.sv']
    assert b'.in_b(in_b)' in sources['equivalence.sv']
    assert b'(result_a==result_b)' in sources['equivalence.sv']
    assert '-seq 8 -set-at 1 rst 1 -prove-skip 1 -prove same 1 -verify' in equivalence_command(a)[2]
    def run(folder,name,args,timeout):
        if name=='bounded_equivalence': return {'status':'fail','argv':args}
        return fake_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    r=d.discover(k,tmp_path/'sweep',count=4,seeds=[42],optimized=True,execute=True)
    assert not r['comparison_ready'] and r['area_choice'] is None
    assert all(not c['qualified'] and not c['trials'] for c in r['candidates'][-2:])
