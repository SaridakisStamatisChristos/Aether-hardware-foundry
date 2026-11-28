import json
import itertools
import random
import sqlite3
import pytest
from host import evolution as e, studio
from host.circuit import compile_expression
from host.ir import optimize
from host.ledger import Ledger

@pytest.mark.parametrize('expr,formula',[
    ('a*b+a*c',lambda a,b,c:a*b+a*c),('a*b-a*c',lambda a,b,c:a*b-a*c),
    ('(a&b)|(a&c)',lambda a,b,c:(a&b)|(a&c)),('(a|b)&(a|c)',lambda a,b,c:(a|b)&(a|c)),
    ('a*(b+c)',lambda a,b,c:a*(b+c)),('a*(b-c)',lambda a,b,c:a*(b-c)),
    ('~(a&b)|c',lambda a,b,c:~(a&b)|c),('(~a&~b)^c',lambda a,b,c:(~a&~b)^c),
    ('(a+b)+c',lambda a,b,c:a+b+c),('a+a+b+c',lambda a,b,c:a+a+b+c),
    ('a*7+b+c',lambda a,b,c:a*7+b+c),('a*15+b+c',lambda a,b,c:a*15+b+c),
])
def test_mutations_against_independent_formula(expr,formula):
    base,entries,r=e.search(expr,4,budget=50,samples=32)
    for c,_ in entries.values():
        for a,b,d in itertools.product(range(16),repeat=3):
            assert c.evaluate(dict(a=a,b=b,c=d))==formula(a,b,d)&15
    assert r['attempts']<=50

@pytest.mark.parametrize('width',[1,2,3,8,16,32,64])
def test_widths(width):
    c=optimize(compile_expression('a*b+a*c',width)); rng=random.Random(width)
    for site,rule,recipe in e.recipes(c):
        child=e.mutate(c,site,recipe)
        for _ in range(100):
            a,b,d=(rng.getrandbits(width) for _ in range(3)); assert child.evaluate(dict(a=a,b=b,c=d))==(a*b+a*d)&c.mask

@pytest.mark.parametrize('width',[2,3,4,5,8])
def test_all_constant_multipliers(width):
    for k in range(1<<width):
        c=optimize(compile_expression(f'a*{k}',width))
        for site,_,r in e.recipes(c):
            child=e.mutate(c,site,r)
            for a in range(1<<width): assert child.evaluate({'a':a})==a*k&c.mask

@pytest.mark.parametrize('settings',[{'budget':0},{'budget':513},{'generations':33},{'population':False},{'samples':2049},{'seed':'x'}])
def test_invalid(settings):
    with pytest.raises(ValueError): e.search('a',4,**settings)


def test_reproducibility_and_factor():
    a,b,r=e.search('a*b+a*c',4); _,_,s=e.search('a*b+a*c',4)
    assert r==s
    best=b[r['structural_choice']][0]
    assert e.metrics(best)['operation_counts']['*']==1
    assert all(row['software']['exhaustive'] for _,row in b.values())
    assert e.cost(best)<e.cost(a)
    assert all(row['parent'] is None or row['parent'] in b for _,row in b.values())


def test_front():
    rows=[{'cost':[1,4,2]},{'cost':[2,2,2]},{'cost':[3,3,2]},{'cost':[1,4,2]}]
    assert e.front(rows)==[rows[0],rows[1],rows[3]]


def test_export_unavailable(tmp_path,monkeypatch):
    monkeypatch.setattr(e,'run_tool',lambda *args:{'status':'unavailable'})
    p=tmp_path/'run'; r=e.build('a*7',8,p,execute=True)
    assert r['synthesis_choice'] is None
    assert (p/r['structural_choice']/'miter.sv').exists()
    assert json.loads((p/'report.json').read_text())==r
    with pytest.raises(FileExistsError): e.build('a*7',8,p)


def test_synthesis_selection_requires_all_gates(tmp_path,monkeypatch):
    def fake(folder,name,args,timeout):
        if 'sat -verify' in ' '.join(args): return {'status':'fail'}
        if name=='yosys':
            (folder/'netlist.json').write_text('{"modules":{"generated_circuit":{"cells":{}}}}')
        return {'status':'pass'}
    monkeypatch.setattr(e,'run_tool',fake)
    r=e.build('a*7',4,tmp_path/'fail',execute=True)
    assert r['synthesis_choice'] is None
    def fake_pass(folder,name,args,timeout):
        if name=='yosys' and 'write_json' in ' '.join(args):
            (folder/'netlist.json').write_text('{"modules":{"generated_circuit":{"cells":{}}}}')
        return {'status':'pass'}
    monkeypatch.setattr(e,'run_tool',fake_pass)
    r=e.build('a*7',4,tmp_path/'pass',execute=True)
    assert r['synthesis_choice'] is not None


def test_differential_failure_fails_closed(monkeypatch):
    old=e.mutate
    def broken(c,site,recipe): return compile_expression('a+b+c',c.width)
    monkeypatch.setattr(e,'mutate',broken)
    with pytest.raises(ValueError,match='mismatch'): e.search('a*b+a*c',4)


def test_ledger(tmp_path):
    p=tmp_path/'run'; p.mkdir(); (p/'report.json').write_text('{}'); (p/'kernel.sv').write_text('abc')
    ledger=Ledger(tmp_path/'db'); key=ledger.record('evolution',p)
    assert ledger.record('evolution',p)==key and ledger.verify(key)
    assert Ledger(tmp_path/'db').list()[0]['id']==key
    with ledger.connect() as db:
        with pytest.raises(sqlite3.IntegrityError): db.execute('DELETE FROM experiments')
        with pytest.raises(sqlite3.IntegrityError): db.execute("UPDATE experiments SET kind='deploy'")
    (p/'kernel.sv').write_text('tampered'); assert not ledger.verify(key)
    with pytest.raises(ValueError): ledger.record('evolution',p)
    with pytest.raises(KeyError): ledger.verify('missing')
    with pytest.raises(ValueError): ledger.record('bad',p)


def test_ledger_new_file_and_missing(tmp_path):
    p=tmp_path/'run'; p.mkdir(); l=Ledger(tmp_path/'db')
    with pytest.raises(ValueError): l.record('deploy',p)
    (p/'report.json').write_text('{}'); k=l.record('deploy',p); (p/'extra').write_text('x'); assert not l.verify(k)
    (p/'extra').unlink(); assert l.verify(k); (p/'report.json').unlink(); assert not l.verify(k)

@pytest.mark.parametrize('cmd,args', [('evolution',['a*7']),('expression',['a+b']),('benchmark',['--length','2','--count','3']),('explore',['--length','2','--cycles','3']),('deploy',['--length','2'])])
def test_studio_integrated(tmp_path,cmd,args,capsys):
    prefix=['--ledger',str(tmp_path/'db')]; output=tmp_path/'run'
    assert studio.main(prefix+[cmd,'--out',str(output),*args])==0
    row=json.loads(capsys.readouterr().out); key=row['experiment_id']; assert studio.main(prefix+['verify',key])==0
    assert json.loads(capsys.readouterr().out)['integrity']
    assert studio.main(prefix+['history'])==0; assert len(json.loads(capsys.readouterr().out)['experiments'])==1
    (output/'report.json').write_text('{}'); assert studio.main(prefix+['verify',key])==1


def test_ledger_concurrent_same_record(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    p=tmp_path/'run'; p.mkdir(); (p/'report.json').write_text('{}'); l=Ledger(tmp_path/'db')
    with ThreadPoolExecutor(max_workers=8) as pool:
        keys=list(pool.map(lambda _:l.record('deploy',p),range(32)))
    assert len(set(keys))==1 and len(l.list())==1


def test_ledger_inside_output_rejected_before_creation(tmp_path):
    p=tmp_path/'run'; a=studio.parser().parse_args(['--ledger',str(p/'db'),'expression','a','--out',str(p)])
    with pytest.raises(ValueError): studio.execute(a)
    assert not p.exists()


def test_studio_budget(tmp_path):
    a=studio.parser().parse_args(['--ledger',str(tmp_path/'db'),'benchmark','--length','2','--budget','multiplier_slots=0','--out',str(tmp_path/'r')])
    result,rc=studio.execute(a); assert rc==0
    assert json.loads(open(result['report']).read())['structural_choice'] is None


@pytest.mark.parametrize('mode',['evolution','expression','benchmark','explore','deploy','history','verify'])
def test_gui_command(mode):
    from host.studio_gui import command
    fields=dict(mode=mode,ledger='a b.sqlite',out='out with spaces',width='8',samples='32',expression='a*b+a*c',kind='fir',length='2',fraction='0',unsigned='no',coefficients='1 -2',architecture='folded',lanes='1',count='4',cycles='4',id='abc')
    args=command(fields,True); assert args[1:3]==['-m','host.studio']; assert 'a b.sqlite' in args
    if mode in ('evolution','expression'): assert args[-1]=='a*b+a*c'


def test_replay(tmp_path):
    p=tmp_path/'run'; r=e.build('a*7+a*3',8,p,budget=30)
    assert e.replay(p)
    assert studio.main(['replay',str(p)])==0
    path=p/r['structural_choice']/'generated_circuit.sv'; original=path.read_bytes(); path.write_text('broken')
    assert not e.replay(p); path.write_bytes(original); assert e.replay(p)
    r['candidates'][0]['cost']=[0,0,0]; (p/'report.json').write_text(json.dumps(r)); assert not e.replay(p)


def test_replay_corrupt(tmp_path):
    assert not e.replay(tmp_path)
    (tmp_path/'report.json').write_text('not json'); assert not e.replay(tmp_path)
    (tmp_path/'report.json').write_text('[]'); assert not e.replay(tmp_path)


def test_ledger_symlink(tmp_path):
    p=tmp_path/'run'; p.mkdir(); (p/'report.json').write_text('{}'); l=Ledger(tmp_path/'db'); key=l.record('deploy',p)
    try: (p/'alias').symlink_to(p/'report.json')
    except OSError: pytest.skip('platform disallows symlinks')
    assert not l.verify(key)
    with pytest.raises(ValueError): l.record('deploy',p)
