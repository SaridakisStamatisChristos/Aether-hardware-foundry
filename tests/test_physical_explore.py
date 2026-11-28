import json
import pytest
from host import board, physical_explore as p


def fake(target, folder, *, execute, seed, timeout):
    folder.mkdir(parents=True)
    (folder/'report.json').write_text('{}')
    compact = target == 'cpu-compact'
    return {'target':target,'seed':seed,'device':board.DEVICE,'clock_mhz':board.FREQUENCY,
            'source_sha256':{'engine.sv':target},'qualified':execute,
            'stages':{n:{'status':'pass' if execute else 'not_run'} for n in ('map','route','pack')},
            'timing':{'utilization':{'LUT4':{'used':3000 if compact else 5900},'DFF':{'used':700 if compact else 1500}},
                      'fmax':{'clk':{'achieved':40+seed%10 if compact else 30+seed%10}}},'bitstream_sha256':'test'}


def test_real_measurement_ranking(tmp_path, monkeypatch):
    monkeypatch.setattr(board,'build',fake)
    r=p.explore(tmp_path/'x',seeds=[42,7,101],execute=True)
    assert r['comparison_ready'] and r['pareto']==['cpu-compact'] and r['area_choice']=='cpu-compact'
    assert r['candidates'][1]['summary']=={'max_lut4':3000,'max_dff':700,'min_fmax_mhz':41}
    assert len({t['report'] for row in r['candidates'] for t in row['trials']})==6
    assert json.loads((tmp_path/'x/report.json').read_text())==r
    with pytest.raises(FileExistsError): p.explore(tmp_path/'x')


def test_failed_seed_disallows_promotion(tmp_path, monkeypatch):
    def run(target, folder, **kw):
        r=fake(target,folder,**kw)
        if target=='cpu-compact' and kw['seed']==7:
            r['qualified']=False; r['stages']['route']['status']='fail'
        return r
    monkeypatch.setattr(board,'build',run)
    r=p.explore(tmp_path/'x',seeds=[42,7],execute=True)
    assert not r['comparison_ready'] and r['area_choice'] is None and r['pareto']==['cpu']
    assert r['candidates'][1]['summary'] is None
    assert p.main(['--out',str(tmp_path/'y'),'--seeds','42','7','--execute'])==1


@pytest.mark.parametrize('bad',[[],[1,1],[-1],[2**31],[True],list(range(17))])
def test_invalid_seeds(tmp_path,bad):
    with pytest.raises(ValueError): p.explore(tmp_path/'x',seeds=bad)
    assert not (tmp_path/'x').exists()


@pytest.mark.parametrize('bad',['identity','sources','stage'])
def test_inconsistent_trial(tmp_path,monkeypatch,bad):
    def run(target,folder,**kw):
        r=fake(target,folder,**kw)
        if kw['seed']==7:
            if bad=='identity': r['device']='other'
            elif bad=='sources': r['source_sha256']={'changed':'yes'}
            else: r['stages']['pack']['status']='fail'
        return r
    monkeypatch.setattr(board,'build',run)
    with pytest.raises(ValueError): p.explore(tmp_path/'x',seeds=[42,7],execute=True)


def test_prepare_and_timeout(tmp_path):
    r=p.explore(tmp_path/'x',seeds=[42])
    assert not r['comparison_ready'] and r['pareto']==[] and r['area_choice'] is None
    assert all(t['measurement'] is None for c in r['candidates'] for t in c['trials'])
    assert p.main(['--out',str(tmp_path/'y'),'--seeds','42'])==0
    with pytest.raises(ValueError): p.explore(tmp_path/'z',timeout=0)
    assert not (tmp_path/'z').exists()


def test_pareto_tradeoff():
    a={'max_lut4':1,'max_dff':2,'min_fmax_mhz':30}
    b={'max_lut4':2,'max_dff':1,'min_fmax_mhz':40}
    assert not p.dominates(a,b) and not p.dominates(b,a) and not p.dominates(a,a)


def test_compact_source_contract(tmp_path):
    a=board.build('cpu',tmp_path/'ref')
    b=board.build('cpu-compact',tmp_path/'compact')
    assert (tmp_path/'compact/engine.sv').read_bytes()==b'`define AHL_COMPACT_CPU\n'+(tmp_path/'ref/engine.sv').read_bytes()
    assert a['source_sha256']['engine.sv']!=b['source_sha256']['engine.sv']
    assert all(a['source_sha256'][n]==b['source_sha256'][n] for n in a['source_sha256'] if n!='engine.sv')
