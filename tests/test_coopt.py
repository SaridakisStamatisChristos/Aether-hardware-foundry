import json
from collections import Counter
import pytest
from host import board, coopt, isa_discovery as isa
from host.discovery import RESOURCE_KEYS
from tests.test_discovery import fake_stage

TRAIN=["LDI r0,7\nLDI r1,5\nADD r0,r1\nXOR r0,r1\nHALT"]
HOLD=["LDI r0,19\nLDI r1,3\nADD r0,r1\nXOR r0,r1\nHALT"]


def test_plan_and_holdout_isolation():
    p,q,s,pairs=coopt.plan(TRAIN,HOLD)
    assert len(s)==25 and pairs==[(2,4)] and s[0]=={'pair':[2,4],'saved':1}
    assert p!=q
    assert coopt.plan(TRAIN,["NOP\nHALT"])[3]==pairs
    assert coopt.plan(["NOP\nHALT"],HOLD)[3]==[]
    for limit in (0,9,True):
        with pytest.raises(ValueError): coopt.plan(TRAIN,HOLD,limit)
    with pytest.raises(ValueError,match='identical'): coopt.plan(TRAIN,["LDI R0,7\nLDI R1,5\nADD R0,R1\nXOR R0,R1\nHALT"])
    with pytest.raises(ValueError,match='combined'): coopt.plan(TRAIN*128,HOLD)
    t=["ADD r0,r1\nXOR r0,r1\nSUB r0,r1\nHALT"]
    assert len(coopt.plan(t,HOLD,1)[3])==1
    assert len(coopt.plan(t,HOLD,2)[3])==2


def row(name,steps,lut,freq,qualified=True):
    return {'name':name,'training_steps':steps,'holdout_steps':999,'qualified':qualified,
            'measurement':{'max_resources':{k:lut if k=='LUT4' else 0 for k in RESOURCE_KEYS},'min_fmax_mhz':freq} if qualified else None}


def test_pareto_budget_and_no_holdout_ranking():
    rows=[row('baseline',10,10,40),row('fast',8,12,39),row('dominated',11,11,39)]
    assert coopt.select(rows,20)==(['baseline','fast'],'fast',True)
    rows[0]['holdout_steps']=0
    assert coopt.select(rows,20)==(['baseline','fast'],'fast',True)
    assert coopt.select(rows,10)==(['baseline'],'baseline',True)
    assert coopt.select(rows,1)==([],None,True)
    assert coopt.select(rows+[row('failed',1,1,100,False)],20)==(['baseline','fast'],None,False)
    assert coopt.select([],20)==([],None,False)
    assert 'MULT9X9' in RESOURCE_KEYS and 'RAM16SDP4' in RESOURCE_KEYS


def test_real_generation_and_mock_qualification(tmp_path,monkeypatch):
    counts=Counter()
    def stage(folder,name,args,timeout):
        counts[name]+=1
        return fake_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    r=coopt.optimize(TRAIN,HOLD,tmp_path/'sweep',seeds=[42,7],execute=True)
    assert r['comparison_ready'] and r['choice']=='fused_2_4'
    assert counts['map']==2 and counts['route']==counts['pack']==4
    assert counts['simulate']==counts['uart_simulate']==2
    assert r['candidates'][0]['training_steps']==5 and r['candidates'][1]['training_steps']==4
    assert r['candidates'][1]['holdout_steps']==4
    assert r['candidates'][1]['measurement']['estimated_training_step_service_cycles']==16
    assert json.loads((tmp_path/'sweep/report.json').read_text())==r
    p=tmp_path/'sweep/baseline/42'
    evidence=json.loads((p/'report.json').read_text())
    source=board.source_inputs('cpu-pipelined')
    assert coopt.verify_trial(evidence,42,p,source,'cpu-pipelined')['fmax_mhz']==40
    with pytest.raises(ValueError,match='identity'): coopt.verify_trial(evidence,7,p,source,'cpu-pipelined')
    for filename in ('engine_pipeline.sv','mapped.json','image.fs','timing.json'):
        f=p/filename; original=f.read_bytes()
        if filename=='timing.json':
            v=json.loads(original); v['fmax']['clk']['achieved']=41; f.write_text(json.dumps(v))
        else: f.write_bytes(original+b' ')
        with pytest.raises(ValueError,match='artifact mismatch'): coopt.verify_trial(evidence,42,p,source,'cpu-pipelined')
        f.write_bytes(original)


def test_failed_gate_and_preview(tmp_path,monkeypatch):
    def stage(folder,name,args,timeout):
        if folder.parent.name=='fused_2_4' and name=='simulate': return {'status':'fail'}
        return fake_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    r=coopt.optimize(TRAIN,HOLD,tmp_path/'failed',seeds=[42],execute=True)
    assert not r['comparison_ready'] and r['choice'] is None
    assert r['candidates'][0]['qualified'] and not r['candidates'][1]['qualified']
    r=coopt.optimize(TRAIN,HOLD,tmp_path/'preview',seeds=[42])
    assert not r['comparison_ready'] and r['choice'] is None
    assert all(c['measurement'] is None for c in r['candidates'])
    with pytest.raises(ValueError): coopt.optimize(TRAIN,HOLD,tmp_path/'bad',max_lut4=0)
    with pytest.raises(ValueError): isa.build(TRAIN,tmp_path/'bad',pair=(2,4),baseline=True)
    with pytest.raises(ValueError): isa.build(TRAIN,tmp_path/'bad',pair=(True,4))


def test_cli(tmp_path,monkeypatch):
    t,h=tmp_path/'train.json',tmp_path/'hold.json'
    t.write_text(json.dumps(TRAIN)); h.write_text(json.dumps(HOLD))
    args=['--training',str(t),'--holdout',str(h),'--seeds','42','--out']
    assert coopt.main([*args,str(tmp_path/'preview')])==0
    monkeypatch.setattr(board,'stage',fake_stage)
    assert coopt.main([*args,str(tmp_path/'too-small'),'--max-lut4','1','--execute'])==1
