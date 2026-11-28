import json
from collections import Counter
import pytest
from host import board, portable
from tests.test_discovery import fake_stage


def mock_stage(folder,name,args,timeout):
    if name not in ('map','route','pack'):
        return {'status':'pass','argv':args}
    ice=(folder/'pins.pcf').exists()
    if name=='map':
        top=board.ICE_TOP if ice else board.TOP
        ports={n:{'direction':d,'bits':[i]} for i,(n,d) in enumerate([('clk','input'),('reset_n','input'),('uart_rx_pin','input'),('uart_tx_pin','output')])}
        (folder/'mapped.json').write_text(json.dumps({'modules':{top:{'ports':ports}}}))
    elif name=='route':
        (folder/'routed.json').write_text('{"modules":{"top":{}}}')
        if ice:
            (folder/'routed.asc').write_bytes(b'.comment mock\n.device 5k\n')
        resources=board.ICE_RESOURCES if ice else portable.GOWIN_RESOURCES
        timing={'fmax':{'clk':{'achieved':40,'constraint':12 if ice else 27}},
                'utilization':{k:{'used':2,'available':100} for k in resources}}
        (folder/'timing.json').write_text(json.dumps(timing))
    else:
        (folder/('image.bin' if ice else 'image.fs')).write_bytes(b'mock image')
    return {'status':'pass','argv':args}


@pytest.mark.parametrize('target',portable.TARGETS)
def test_portable_preview(tmp_path,target):
    r=portable.qualify(target,tmp_path/'preview',seeds=[42])
    assert not r['all_requested_qualified'] and not r['cross_family_qualified']
    assert len(r['boards'])==2 and all(not b['qualified'] for b in r['boards'])
    gowin,ice=r['boards']
    assert (gowin['clock_mhz'],ice['clock_mhz'])==(27,12)
    assert (gowin['uart_divisor'],ice['uart_divisor'])==(234,104)
    assert (gowin['image_name'],ice['image_name'])==('image.fs','image.bin')
    p=tmp_path/'preview'
    for b in r['boards']:
        root=p/b['board']/'42'
        assert {k:v for k,v in b['trials'][0]['source_sha256'].items() if k.endswith('.sv') and k!='top.sv'}==r['common_rtl_sha256']
        tb=(p/b['board']/'verify/tb_board_uart.sv').read_text()
        assert 'module tb_board_uart;' in tb and f"localparam DIV={b['uart_divisor']};" in tb
        assert f"{b['board']} dut(clk,~rst,rx,tx);" in tb
        assert b['measurement'] is None
        assert (root/'top.sv').exists()
    assert (p/board.ICE_BOARD/'42/pins.pcf').read_text().endswith('set_io uart_tx_pin 9\n')
    assert '.CLOCK_HZ(12000000)' in (p/board.ICE_BOARD/'42/top.sv').read_text()
    assert json.loads((p/'report.json').read_text())==r


def test_cross_family_and_mapping_reuse(tmp_path,monkeypatch):
    counts=Counter()
    def stage(folder,name,args,timeout):
        counts[name]+=1
        return mock_stage(folder,name,args,timeout)
    monkeypatch.setattr(board,'stage',stage)
    r=portable.qualify('fir',tmp_path/'run',seeds=[42,7,101],execute=True)
    assert r['all_requested_qualified'] and r['cross_family_qualified']
    assert counts=={'compile':2,'simulate':2,'map':2,'route':6,'pack':6}
    for b in r['boards']:
        assert b['qualified'] and b['measurement']['min_fmax_mhz']==40
        assert b['trials'][2]['stages']['map']['origin_seed']==42
    ice=r['boards'][1]['trials'][0]
    assert 'synth_ice40 -dsp' in ice['stages']['map']['argv'][2]
    assert ice['stages']['route']['argv'][0]=='nextpnr-ice40'
    assert ice['stages']['pack']['argv']==['icepack','routed.asc','image.bin']
    gowin=r['boards'][0]['trials'][0]
    assert gowin['stages']['route']['argv'][0]=='nextpnr-himbaechel'
    assert set(r['boards'][1]['measurement']['worst_case_native_resources'])==set(board.ICE_RESOURCES)


@pytest.mark.parametrize('failure',['weak-clock','slow','missing-resource','bad-asc','empty-image','missing-map','simulate'])
def test_ice_fail_closed(tmp_path,monkeypatch,failure):
    def stage(folder,name,args,timeout):
        if failure=='simulate' and name=='simulate': return {'status':'fail'}
        result=mock_stage(folder,name,args,timeout)
        if name=='map' and failure=='missing-map': (folder/'mapped.json').unlink()
        if name=='route':
            p=folder/'timing.json'; t=json.loads(p.read_text())
            if failure=='weak-clock': t['fmax']['clk']['constraint']=11
            if failure=='slow': t['fmax']['clk']['achieved']=11
            if failure=='missing-resource': del t['utilization']['ICESTORM_DSP']
            if failure=='bad-asc': (folder/'routed.asc').write_bytes(b'invalid')
            p.write_text(json.dumps(t))
        if name=='pack' and failure=='empty-image': (folder/'image.bin').write_bytes(b'')
        return result
    monkeypatch.setattr(board,'stage',stage)
    r=portable.qualify('fir',tmp_path/'fail',boards=[board.ICE_BOARD],seeds=[42],execute=True)
    assert not r['all_requested_qualified'] and not r['cross_family_qualified']
    assert r['boards'][0]['measurement'] is None


def test_identity_and_native_timing(tmp_path,monkeypatch):
    monkeypatch.setattr(board,'stage',mock_stage)
    p=tmp_path/'ice'
    r=board.build('fir',p,board_id=board.ICE_BOARD,execute=True)
    assert r['qualified'] and r['clock_mhz']==12
    source=board.source_inputs('fir',board_id=board.ICE_BOARD)
    assert portable.validate_trial(r,p,board.ICE_BOARD,'fir',42,source)['fmax_mhz']==40
    with pytest.raises(ValueError,match='identity'): portable.validate_trial(r,p,board.GOWIN_BOARD,'fir',42,source)
    for name in ('top.sv','mapped.json','routed.asc','image.bin','timing.json'):
        f=p/name; before=f.read_bytes()
        if name=='timing.json':
            t=json.loads(before); t['fmax']['clk']['achieved']=41; f.write_text(json.dumps(t))
        else: f.write_bytes(before+b' ')
        with pytest.raises(ValueError,match='artifact mismatch'): portable.validate_trial(r,p,board.ICE_BOARD,'fir',42,source)
        f.write_bytes(before)
    assert not board.build('fir',tmp_path/'wrong',execute=True,board_id=board.GOWIN_BOARD,reuse_map=p)['qualified']
    with pytest.raises(ValueError): board.timing_metrics(p/'timing.json')
    with pytest.raises(ValueError): board.board_parameters('unknown')


def test_validation_and_cli(tmp_path,monkeypatch):
    for ids in ([],['unknown'],[board.ICE_BOARD]*2):
        with pytest.raises(ValueError): portable.qualify('fir',tmp_path/'bad',boards=ids)
    with pytest.raises(ValueError): portable.design('bad')
    with pytest.raises(ValueError): portable.design('fir',[])
    with pytest.raises(ValueError): portable.board_fixture(b'bad',board.ICE_BOARD)
    with pytest.raises(ValueError): board.retarget({'top.sv':b'bad'},board.ICE_BOARD)
    assert board.main(['--board',board.ICE_BOARD,'--target','fir','--out',str(tmp_path/'board')])==0
    args=['--target','fir','--boards',board.ICE_BOARD,'--seeds','42','--out']
    assert portable.main([*args,str(tmp_path/'preview')])==0
    monkeypatch.setattr(board,'stage',mock_stage)
    assert portable.main([*args,str(tmp_path/'run'),'--execute'])==0
    r=json.loads((tmp_path/'run/report.json').read_text())
    assert r['all_requested_qualified'] and not r['cross_family_qualified']
    monkeypatch.setattr(board,'stage',lambda *args:{'status':'unavailable'})
    assert portable.main([*args,str(tmp_path/'fail'),'--execute'])==1
