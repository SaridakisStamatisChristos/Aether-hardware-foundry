"""CPython mocks test controller behavior, not timing or MicroPython compatibility."""
import runpy
import sys
import time
import types
import pytest
from pico import protocol
from host.model import Model

@pytest.mark.parametrize('mode',['success','partial','stale','timeout','corrupt','demo'])
def test_pico_controller(monkeypatch,mode,capsys):
    m=Model(); tick=0
    class UART:
        writes=0
        data=b''
        def __init__(self,*args,**kwargs): pass
        def any(self): return mode=='stale'
        def write(self,data):
            self.writes+=1
            self.data=m.transact(data)
            if mode=='corrupt': self.data=self.data[:-1]+bytes([self.data[-1]^1])
            return len(data)-(mode=='partial')
        def read(self,n):
            if mode=='timeout': return None
            chunk,self.data=self.data[:min(n,3)],self.data[min(n,3):]
            return chunk
    def sleep_ms(n):
        nonlocal tick
        tick+=n
    monkeypatch.setitem(sys.modules,'machine',types.SimpleNamespace(UART=UART,Pin=lambda n:n))
    monkeypatch.setitem(sys.modules,'protocol',protocol)
    monkeypatch.setattr(time,'ticks_ms',lambda:tick,raising=False)
    monkeypatch.setattr(time,'ticks_diff',lambda a,b:a-b,raising=False)
    monkeypatch.setattr(time,'sleep_ms',sleep_ms,raising=False)
    ns=runpy.run_module('pico.main',run_name='__main__' if mode=='demo' else 'pico_mock')
    call=ns['call']
    if mode=='demo': assert 'factorial: 120' in capsys.readouterr().out
    elif mode=='success':
        with pytest.raises(ValueError): call(-1)
        assert call(protocol.PING)==0x10048574c
    else:
        with pytest.raises((RuntimeError,ValueError)): call(protocol.PING)
        writes=ns['uart'].writes
        with pytest.raises(RuntimeError,match='poisoned'): call(protocol.PING)
        assert ns['uart'].writes==writes
