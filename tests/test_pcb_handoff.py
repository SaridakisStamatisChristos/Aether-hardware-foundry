import json
import pytest
from host import board, portable, pcb_handoff as pcb
from tests.test_portable import mock_stage


@pytest.fixture
def qualified(tmp_path,monkeypatch):
    monkeypatch.setattr(board,'stage',mock_stage)
    p=tmp_path/'run'
    r=portable.qualify('fir',p,seeds=[42,7],execute=True)
    assert r['cross_family_qualified']
    return p


@pytest.mark.parametrize('bid',board.BOARD_IDS)
def test_export(qualified,tmp_path,bid):
    out=tmp_path/'export'
    r=pcb.export(qualified,out,bid,42)
    assert r['schema']==pcb.SCHEMA and r['board']==bid
    assert r['manufacturing_authorized'] is False
    assert r['pcb_status']=='requirements_only' and r['physical_validation']=='not_run'
    assert all(not s['external_connection_allowed'] for s in r['signals'])
    assert len(r['signals'])==4 and len(r['blockers'])==7
    assert r['firmware']==('image.bin' if bid==board.ICE_BOARD else 'image.fs')
    assert all(pcb.digest((out/'evidence'/n).read_bytes())==h for n,h in r['artifact_sha256'].items())
    assert json.loads((out/'handoff.json').read_text())==r
    with pytest.raises(FileExistsError): pcb.export(qualified,out,bid,42)


@pytest.mark.parametrize('filename',['top.sv','mapped.json','image.bin','timing.json','routed.asc','report.json'])
def test_tampered_trial(qualified,tmp_path,filename):
    f=qualified/board.ICE_BOARD/'7'/filename
    if filename=='timing.json':
        t=json.loads(f.read_text()); t['fmax']['clk']['achieved']=41
        f.write_text(json.dumps(t))
    elif filename=='report.json':
        t=json.loads(f.read_text()); t['seed']=99
        f.write_text(json.dumps(t))
    else:
        f.write_bytes(f.read_bytes()+b' ')
    with pytest.raises(ValueError): pcb.export(qualified,tmp_path/'bad',board.GOWIN_BOARD,42)
    assert not (tmp_path/'bad').exists()


@pytest.mark.parametrize('kind',['stage','flag','fixture','seed','shared','board'])
def test_inconsistent_report(qualified,tmp_path,kind):
    p=qualified/'report.json'; r=json.loads(p.read_text())
    if kind=='stage': r['boards'][0]['stages']['simulate']['status']='fail'
    if kind=='flag': r['all_requested_qualified']=False
    if kind=='fixture': r['boards'][0]['fixture_sha256']='bad'
    if kind=='seed': r['boards'][0]['trials'].pop()
    if kind=='shared': r['common_rtl_sha256']={}
    if kind=='board': r['boards'].append(r['boards'][0])
    p.write_text(json.dumps(r))
    with pytest.raises(ValueError): pcb.export(qualified,tmp_path/'bad',board.GOWIN_BOARD,42)


def test_guards_and_cli(qualified,tmp_path):
    with pytest.raises(ValueError): pcb.export(qualified,tmp_path/'bad','unknown',42)
    with pytest.raises(ValueError): pcb.export(qualified,tmp_path/'bad',board.GOWIN_BOARD,True)
    with pytest.raises(ValueError): pcb.export(qualified,tmp_path/'bad',board.GOWIN_BOARD,99)
    with pytest.raises(ValueError): pcb.collect(tmp_path/'missing',board.GOWIN_BOARD,42)
    assert pcb.main(['--run',str(qualified),'--board',board.GOWIN_BOARD,'--out',str(tmp_path/'cli')])==0


def test_preview_is_not_qualification(tmp_path):
    p=tmp_path/'preview'; portable.qualify('fir',p,seeds=[42])
    with pytest.raises(ValueError): pcb.export(p,tmp_path/'bad',board.GOWIN_BOARD,42)


def test_missing_evidence_and_verification_source(qualified,tmp_path):
    p=qualified/board.ICE_BOARD/'verify/tb_board_uart.sv'
    data=p.read_bytes(); p.write_bytes(data+b' ')
    with pytest.raises(ValueError,match='verification source mismatch'): pcb.collect(qualified,board.GOWIN_BOARD,42)
    p.write_bytes(data); p.unlink()
    with pytest.raises(ValueError,match='missing or unsafe'): pcb.collect(qualified,board.GOWIN_BOARD,42)


@pytest.mark.parametrize('kind',['manufacturing','signal','hash','measurement','extra','missing','firmware'])
def test_consumer_rejects_modified_package(qualified,tmp_path,kind):
    out=tmp_path/'export'
    original=pcb.export(qualified,out,board.GOWIN_BOARD,42)
    assert pcb.verify_package(out)==original
    assert pcb.main(['--check',str(out)])==0
    p=out/'handoff.json'
    m=json.loads(p.read_text())
    if kind=='manufacturing': m['manufacturing_authorized']=True
    if kind=='signal': m['signals'][0]['external_connection_allowed']=True
    if kind=='hash': m['artifact_sha256']['image.fs']='0'*64
    if kind=='measurement': m['digital_measurement']['fmax_mhz']=999
    if kind=='extra': (out/'evidence/extra.txt').write_text('extra')
    if kind=='missing': (out/'evidence/image.fs').unlink()
    if kind=='firmware': (out/'evidence/image.fs').write_bytes(b'tampered')
    p.write_text(json.dumps(m))
    with pytest.raises(ValueError): pcb.verify_package(out)


def test_schema_contract(qualified,tmp_path):
    m=pcb.export(qualified,tmp_path/'export',board.ICE_BOARD,42)
    schema=json.loads((board.ROOT/'schemas/pcb-handoff-v1.schema.json').read_text())
    assert set(m)==set(schema['required'])==set(schema['properties'])
    assert schema['properties']['manufacturing_authorized']=={'const':False}
    assert schema['properties']['schema']=={'const':pcb.SCHEMA}
    with pytest.raises(SystemExit): pcb.main(['--check',str(tmp_path/'export'),'--out',str(tmp_path/'bad')])
    with pytest.raises(SystemExit): pcb.main([])
