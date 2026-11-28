import json
import sys
import types
import pytest
from host import acceptance as a
from host.transport import SerialLink, ResponseMismatch
from pico.protocol import PING, LOAD, response


def test_plan_replay_and_cleanup():
    p=a.plan(19,5)
    assert p==a.plan(19,5) and p!=a.plan(20,5)
    assert {op for g,op,*_ in p if g=='opcode'}==set(range(256))
    port=a.LoopbackPort(); port.model.mem[:]=[65535]*64; port.model.r[:]=[65535]*8
    r=a.run(port,seed=19,cases=5)
    assert r['status']=='pass' and r['completed']==r['planned']==len(p)
    assert r['expected_sha256']==r['observed_prefix_sha256']
    assert r['physical_validation']=='not_run' and r['bitstream_identity']=='not_attested'
    assert r['cleanup_verified'] and port.model.mem==[0]*64 and port.model.r==[0]*8
    assert port.model.state()==0
    assert sum(v['samples'] for v in r['groups'].values())==len(p)


@pytest.mark.parametrize('seed,cases',[(-1,0),(2**32,0),(True,0),(0,-1),(0,4097),(0,True)])
def test_bounds(seed,cases):
    with pytest.raises(ValueError): a.plan(seed,cases)


def test_latency():
    assert a.latency_stats([]) is None
    r=a.latency_stats(list(range(1,101)))
    assert (r['min_ns'],r['p50_ns'],r['p95_ns'],r['max_ns'],r['mean_ns'])==(1,50,95,100,50.5)
    assert a.latency_stats([7])['p95_ns']==7


@pytest.mark.parametrize('mode',['wrong_identity','wrong_status','wrong_result','timeout','crc','partial','stale'])
def test_fail_closed(mode):
    class Port(a.LoopbackPort):
        def __init__(self):
            super().__init__(); self.writes=0
            if mode=='stale': self.in_waiting=1
        def write(self,data):
            self.writes+=1; n=super().write(data)
            if mode=='wrong_identity': self.pending=response(0,0)
            elif self.writes==2:
                if mode=='wrong_status': self.pending=response(2,0)
                if mode=='wrong_result': self.pending=response(0,1)
                if mode=='timeout': self.pending=self.pending[:5]
                if mode=='crc': self.pending=self.pending[:-1]+bytes([self.pending[-1]^1])
                if mode=='partial': return n-1
            return n
    port=Port(); r=a.run(port,cases=0)
    assert r['status']=='fail' and not r['cleanup_verified']
    assert port.writes==(0 if mode=='stale' else 1 if mode=='wrong_identity' else 2)
    assert r['completed']==(0 if mode in ('stale','wrong_identity') else 1)
    assert r['failure']['index']==r['completed']
    assert ('actual' in r['failure'])==(mode in ('wrong_identity','wrong_status','wrong_result'))
    assert r['expected_sha256']!=r['observed_prefix_sha256']


def test_expected_status_does_not_weaken_normal_call():
    port=a.LoopbackPort(); link=SerialLink(port)
    assert link.expect_response(255,0,0,(1,0))==(1,0)
    assert link.expect_response(LOAD,64,1,(2,0))==(2,0)
    assert not link.poisoned
    with pytest.raises(ResponseMismatch): link.expect_response(PING,0,0,(0,0))
    assert link.poisoned
    with pytest.raises(RuntimeError,match='poisoned'): link.expect_response(PING,0,0,(0,0x10048574c))
    link=SerialLink(a.LoopbackPort())
    with pytest.raises(RuntimeError,match='status'): link.call(255)
    assert link.poisoned


@pytest.mark.parametrize('expected',[None,[],(0,),(3,0),(True,0),(0,-1),(0,True),(0,2**64)])
def test_local_validation(expected):
    link=SerialLink(a.LoopbackPort())
    with pytest.raises(ValueError): link.expect_response(PING,0,0,expected)
    assert not link.poisoned
    assert link.call(PING)==0x10048574c


def test_bad_clock_and_backend():
    with pytest.raises(ValueError): a.run(a.LoopbackPort(),backend='invalid')
    r=a.run(a.LoopbackPort(),cases=0,clock=lambda:1)
    assert r['status']=='fail' and r['completed']==0 and r['latency'] is None


def test_cli_model_and_no_overwrite(tmp_path):
    p=tmp_path/'report.json'
    assert a.main(['--out',str(p),'--cases','0'])==0
    r=json.loads(p.read_text()); assert r['backend']=='model_loopback'
    with pytest.raises(FileExistsError): a.main(['--out',str(p),'--cases','0'])
    assert json.loads(p.read_text())==r


@pytest.mark.parametrize('extra',[['--port','FAKE'],['--allow-overwrite'],['--cases','-1'],['--seed','-1']])
def test_cli_rejects_before_open(tmp_path,extra):
    p=tmp_path/'r.json'
    with pytest.raises(SystemExit): a.main(['--out',str(p),*extra])
    assert not p.exists()


def test_cli_explicit_serial_mock(tmp_path,monkeypatch):
    class Port(a.LoopbackPort):
        def __init__(self,*args,**kwargs):
            super().__init__(); assert args==('FAKE',115200) and kwargs=={'timeout':0.5,'write_timeout':0.5}
        def __enter__(self): return self
        def __exit__(self,*args): pass
    monkeypatch.setitem(sys.modules,'serial',types.SimpleNamespace(Serial=Port))
    path=tmp_path/'r.json'
    assert a.main(['--port','FAKE','--allow-overwrite','--cases','0','--out',str(path)])==0
    r=json.loads(path.read_text()); assert r['backend']=='serial_session' and r['physical_validation']=='serial_protocol_pass'
    assert r['bitstream_identity']=='not_attested' and r['electrical_validation']=='not_run'


def test_cli_open_failure_report(tmp_path,monkeypatch):
    def fail(*args,**kw): raise OSError('port unavailable')
    monkeypatch.setitem(sys.modules,'serial',types.SimpleNamespace(Serial=fail))
    path=tmp_path/'r.json'
    assert a.main(['--port','FAKE','--allow-overwrite','--out',str(path),'--cases','0'])==1
    r=json.loads(path.read_text()); assert r['status']=='fail' and r['failure']['phase']=='session_setup_or_close'
