"""Adversarial release regressions (baseline failures preserved)."""
import hashlib
import sqlite3
import pytest
from host.ledger import Ledger
from host import deploy, evolution, benchmark, explore
from host.architecture import Kernel, Architecture


def test_ledger_replace_cannot_mutate(tmp_path):
    p=tmp_path/'run'; p.mkdir(); (p/'report.json').write_text('{}')
    l=Ledger(tmp_path/'db'); key=l.record('deploy',p)
    with l.connect() as db:
        for new_id in (key,'different-id'):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute('INSERT OR REPLACE INTO experiments(id,kind,folder,manifest) VALUES(?,?,?,?)',
                           (new_id,'expression',str(p),'{}'))
    assert l.verify(key) and l.list()[0]['kind']=='deploy'


def test_ledger_rejects_replaced_root(tmp_path):
    p=tmp_path/'run'; p.mkdir(); (p/'report.json').write_text('{}')
    l=Ledger(tmp_path/'db'); key=l.record('deploy',p)
    target=p.rename(tmp_path/'moved')
    try: p.symlink_to(target,target_is_directory=True)
    except OSError: pytest.skip('platform disallows symlinks')
    assert not l.verify(key)
    with pytest.raises(ValueError): l.record('deploy',p)


def test_ledger_rejects_fifo(tmp_path):
    import os
    if not hasattr(os,'mkfifo'): pytest.skip('platform lacks FIFO')
    p=tmp_path/'run'; p.mkdir(); (p/'report.json').write_text('{}')
    l=Ledger(tmp_path/'db'); key=l.record('deploy',p)
    os.mkfifo(p/'unexpected')
    assert not l.verify(key)


@pytest.mark.parametrize('bad',[None,'{}','{"modules":{"wrong_top":{"cells":{}}}}'])
def test_deploy_synthesis_requires_netlist(tmp_path,monkeypatch,bad):
    def fake(folder,name,args,timeout):
        if name=='yosys' and bad is not None: (folder/'netlist.json').write_text(bad)
        return {'status':'pass'}
    monkeypatch.setattr(deploy,'run_tool',fake)
    r=deploy.build(Architecture(Kernel(length=1),'folded',1),tmp_path/'image',execute=True)
    assert r['stages']['synthesize']['status']=='error'


def test_all_deploy_artifacts_hashed(tmp_path):
    p=tmp_path/'image'; r=deploy.build(Architecture(Kernel(length=1),'folded',1),p)
    assert set(r['sha256'])=={f.name for f in p.iterdir()}-{'report.json'}
    assert all(hashlib.sha256((p/name).read_bytes()).hexdigest()==digest for name,digest in r['sha256'].items())


def test_generated_hashes_and_replay(tmp_path):
    k=Kernel(length=1)
    for name,run in [('evolution',lambda p:evolution.build('a*7',8,p,budget=4)),
                     ('benchmark',lambda p:benchmark.benchmark(k,p,count=4)),
                     ('explore',lambda p:explore.explore(k,p,cycles=8))]:
        out=tmp_path/name; r=run(out)
        for row in r.get('exports',r['candidates']):
            folder=out/row.get('id',row.get('name'))
            for f,h in row['sha256'].items():
                data=(folder/f).read_bytes()
                assert b'\r\n' not in data and hashlib.sha256(data).hexdigest()==h
        if name=='evolution': assert evolution.replay(out)
