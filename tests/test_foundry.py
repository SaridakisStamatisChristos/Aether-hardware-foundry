import json
import random
import subprocess
from pathlib import Path
import pytest
from host.circuit import Circuit, Node, compile_expression
from host.ir import optimize, validate, metrics
from host import foundry


@pytest.mark.parametrize('expr', ['a+0','0+a','a-0','a^a','a-a','a&a','a|a','a*0','0&a','a&15','15|a','a*1','1*a','a*2','8*a','a*3','a^0','0|a','~~a','~3','a<<0','a>>0','3<<2','15>>2','(a+b)^(b+a)','(a*b)-(b*a)','(a-b)^(b-a)','(a+b)>>1','(a<<3)>>3','(15+1)>>1','a*15','3*7','a&0','0^a','a|0','a*8','~a','a>>3'])
def test_exhaustive(expr):
    a=compile_expression(expr,4); b=optimize(a)
    assert foundry.differential(a,b)['exhaustive']
    assert optimize(b)==b
    assert b.inputs==a.inputs
    assert len(b.nodes)<=len(a.nodes)


@pytest.mark.parametrize('width',[1,2,8,16,32,64])
def test_generated_dags(width):
    rng=random.Random(920+width)
    mask=(1<<width)-1
    # Generate expressions and independent modular arithmetic evaluators together.
    def gen(depth):
        if depth==0 or rng.random()<.25:
            if rng.random()<.6:
                x=rng.choice('abc'); return x, lambda v,x=x:v[x]
            x=rng.choice([0,1,mask,rng.getrandbits(width)]); return str(x),lambda v,x=x:x
        a,fa=gen(depth-1)
        op=rng.choice(['+','-','*','&','|','^','~','<<','>>'])
        if op=='~': return f'~({a})',lambda v:(~fa(v))&mask
        if op in ('<<','>>'):
            k=rng.randrange(width)
            return f'({a}{op}{k})',lambda v:((fa(v)<<k) if op=='<<' else (fa(v)>>k))&mask
        b,fb=gen(depth-1)
        f={'+':lambda x,y:x+y,'-':lambda x,y:x-y,'*':lambda x,y:x*y,'&':lambda x,y:x&y,'|':lambda x,y:x|y,'^':lambda x,y:x^y}[op]
        return f'({a}{op}{b})',lambda v:f(fa(v),fb(v))&mask
    for _ in range(100):
        expression,oracle=gen(5)
        a=compile_expression(expression,width); b=optimize(a)
        for i in range(64):
            v={n:rng.getrandbits(width) for n in a.inputs}
            assert a.evaluate(v)==b.evaluate(v)==oracle(v)
        assert optimize(b)==b


@pytest.mark.parametrize('c', [None,Circuit(True,(),(Node('const',(0,)),),0),Circuit(8,('x','x'),(Node('input',('x',)),),0),Circuit(8,('x;bad',),(Node('const',(0,)),),0),Circuit(8,(),(),0),Circuit(8,(),(Node('const',(0,)),),True),Circuit(8,(),(Node('nope',()),),0),Circuit(8,(),(Node('const',(256,)),),0),Circuit(8,(),(Node('input',('x',)),),0),Circuit(8,(),(Node('~',(0,)),),0),Circuit(8,(),(Node('const',(0,)),Node('<<',(0,8))),1),Circuit(8,(),(Node('const',(0,)),Node('+',(False,0))),1),Circuit(8,(),(Node('const',[0]),),0)])
def test_invalid_ir(c):
    with pytest.raises(ValueError): optimize(c)


def test_metrics_and_dead_ports():
    a=compile_expression('((a*8)+0)^((b-b)|0)'); b=optimize(a)
    assert metrics(a)['operators']==5 and metrics(b)['operators']==1
    assert metrics(b)['logic_depth']==1 and b.inputs==('a','b')
    assert 'in_b' in b.verilog()
    assert 'assign mismatch = (x != y);' in foundry.miter(a,b)
    with pytest.raises(ValueError,match='interface'): foundry.miter(a,compile_expression('a'))
    with pytest.raises(ValueError,match='interface'): foundry.differential(a,compile_expression('a'))
    with pytest.raises(ValueError,match='mismatch'): foundry.differential(compile_expression('a',2),compile_expression('~a',2))
    with pytest.raises(ValueError): foundry.differential(a,b,samples=0)


def test_build(tmp_path,monkeypatch):
    monkeypatch.setattr(foundry.shutil,'which',lambda _:None)
    out=tmp_path/'run'
    r=foundry.build('a*8',8,out,execute=True,samples=10)
    assert r['stages']['compile']['status']=='unavailable'
    assert r['stages']['simulate']['status']=='not_run'
    assert r==json.loads((out/'report.json').read_text())
    assert len(r['sha256'])==4
    assert foundry.build('1',8,tmp_path/'other')['differential']['cases']==1
    with pytest.raises(FileExistsError): foundry.build('a',8,out)
    with pytest.raises(ValueError): foundry.build('a',8,tmp_path/'invalid',timeout=0)


def test_mock_full_pipeline(tmp_path,monkeypatch):
    monkeypatch.setattr(foundry.shutil,'which',lambda n:'/fake/'+n)
    calls=[]
    def fake(cmd,**kwargs):
        calls.append(cmd); cwd=kwargs['cwd']; script=cmd[-1]
        if 'write_json' in script:
            name=script.split()[-1]
            (cwd/name).write_text(json.dumps({'modules':{'generated_circuit':{'cells':{'a':{'type':'$and'},'b':{'type':'$and'}}}}}))
        return subprocess.CompletedProcess(cmd,0)
    monkeypatch.setattr(foundry.subprocess,'run',fake)
    r=foundry.build('a&b',4,tmp_path/'mock',execute=True,samples=4)
    assert len(calls)==5 and all(s['status']=='pass' for s in r['stages'].values())
    assert r['stages']['synthesize']['netlist']=={'cells':2,'cell_types':{'$and':2}}
    assert len(set(s['log'] for s in r['stages'].values()))==5
    assert all((tmp_path/'mock'/s['log']).exists() for s in r['stages'].values())


def test_invalid_netlist(tmp_path,monkeypatch):
    monkeypatch.setattr(foundry,'run_tool',lambda *a: {'status':'pass'})
    r=foundry.build('a',1,tmp_path/'bad',execute=True)
    assert r['stages']['synthesize']['status']=='error'
    assert r['stages']['baseline_synthesize']['status']=='error'
    p=tmp_path/'n.json'; p.write_text('{"modules":{"generated_circuit":{"cells":[]}}}')
    with pytest.raises(ValueError): foundry.netlist_metrics(p)


@pytest.mark.parametrize('mode,expected',[('fail','fail'),('timeout','timeout'),('error','error')])
def test_tool_failures(tmp_path,monkeypatch,mode,expected):
    monkeypatch.setattr(foundry.shutil,'which',lambda n:'/fake/'+n)
    def fake(cmd,**kwargs):
        if mode=='timeout': raise subprocess.TimeoutExpired(cmd,1)
        if mode=='error': raise OSError('failure')
        return subprocess.CompletedProcess(cmd,3)
    monkeypatch.setattr(foundry.subprocess,'run',fake)
    assert foundry.run_tool(tmp_path,'yosys',['-p','x'],1)['status']==expected


def test_cli(tmp_path,monkeypatch):
    monkeypatch.setattr(foundry.shutil,'which',lambda _:None)
    monkeypatch.setattr('sys.argv',['foundry','a','--out',str(tmp_path/'a'),'--execute'])
    assert foundry.main()==1
    monkeypatch.setattr('sys.argv',['foundry','a','--out',str(tmp_path/'b')])
    assert foundry.main()==0
