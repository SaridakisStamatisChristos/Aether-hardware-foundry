import itertools
import json
from pathlib import Path
import pytest
from host import board, isa_discovery as d
from host.model import Model
from pico.protocol import rr
from tests.test_discovery import fake_stage

CORPUS=json.loads((board.ROOT/'examples/fusion.json').read_text())


def test_discover_and_rewrite():
    p=d.programs(CORPUS); pair,scores=d.choose(p)
    assert pair==(2,4) and len(scores)==25
    q=[d.rewrite(x,pair) for x in p]
    assert sum(map(len,p))-sum(map(len,q))==4
    for a,b in zip(p,q):
        assert d.run_program(Model(),a)==d.run_program(d.Extended(pair,0),b)
    assert len(d.rewrite([rr(2,0,1)]*3+[0],(2,2)))==3
    assert d.rewrite([rr(2,0,1),rr(4,0,2),0],pair)==[rr(2,0,1),rr(4,0,2),0]


@pytest.mark.parametrize('bad',[None,[],['NOP'],['HALT\nHALT'],['JMP 0\nHALT'],['JNZ r0,0\nHALT'],['.word 0xe000\nHALT'],['.word 0x2001\nHALT'],[3],['']])
def test_invalid_corpus(bad):
    with pytest.raises(ValueError): d.programs(bad)


def test_no_pair():
    with pytest.raises(ValueError,match='no fusible'): d.choose(d.programs(['NOP\nHALT']))


def test_all_pairs_and_aliases():
    for pair in itertools.product(d.OPS,repeat=2):
        for alias in (False,True):
            for x,y in itertools.product([0,1,7,32767,32768,65534,65535],repeat=2):
                rd,rs=0,0 if alias else 1
                m=Model(); m.r[:2]=[x,y]; m.mem[:2]=[rr(op,rd,rs) for op in pair]
                m.step(); m.step()
                assert d.fuse(pair,x,x if alias else y,alias)==m.r[0]


def test_sources_and_reserved_encoding():
    src,ident=d.sources((2,4)); assert ident!=0x10048574c
    assert b'wire [15:0] fused_first = lhs + rhs;' in src['engine_pipeline.sv']
    assert d.sources((2,2))[1]!=ident
    uart=d.uart_fixture((2,4),ident)
    assert f"64'h{ident:016x}".encode() in uart and b"32'h0000e040" in uart
    m=d.Extended((2,4),ident)
    assert m.execute(0)==(0,ident) and m.execute(0,1)==(2,0)
    m.mem[0]=0xe001; m.step(); assert m.fault and m.halt
    with pytest.raises(AssertionError): d.run_program(Model(),[0xffff])


def test_preview_and_execute(tmp_path,monkeypatch):
    r=d.build(CORPUS,tmp_path/'preview',seeds=[42]); assert not r['qualified'] and r['vectors']==85654
    assert (tmp_path/'preview/verify/vectors.txt').exists()
    assert r['original_steps']==17 and r['rewritten_steps']==13
    assert json.loads((tmp_path/'preview/report.json').read_text())==r
    monkeypatch.setattr(board,'stage',fake_stage)
    r=d.build(CORPUS,tmp_path/'execute',seeds=[42,7],execute=True)
    assert r['qualified'] and r['trials'][1]['stages']['map']['method']=='reuse'


@pytest.mark.parametrize('stage',['compile','simulate','uart_compile','uart_simulate','route'])
def test_failure(tmp_path,monkeypatch,stage):
    def run(folder,name,args,timeout):
        return {'status':'fail','argv':args} if name==stage else fake_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',run)
    r=d.build(CORPUS,tmp_path/'fail',seeds=[42],execute=True)
    assert not r['qualified'] and bool(r['trials'])==(stage=='route')


def test_cli(tmp_path,monkeypatch):
    args=['--corpus',str(board.ROOT/'examples/fusion.json'),'--seeds','42','--out']
    assert d.main([*args,str(tmp_path/'preview')])==0
    monkeypatch.setattr(board,'stage',lambda *args:{'status':'unavailable'})
    assert d.main([*args,str(tmp_path/'fail'),'--execute'])==1
