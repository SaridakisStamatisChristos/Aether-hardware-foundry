import sys
import types
import pytest
from host.cli import main
from host.model import Model
from pico.protocol import request


def invoke(monkeypatch,*args):
    monkeypatch.setattr(sys,'argv',['lab',*args]); return main()


def test_cli_model(tmp_path,monkeypatch,capsys):
    assert invoke(monkeypatch)==0
    assert 'Factorial: 120' in capsys.readouterr().out
    p=tmp_path/'program.asm'; p.write_text('LDI r0,7\nHALT')
    assert invoke(monkeypatch,'--asm',str(p),'--listing')==0
    out=capsys.readouterr().out
    assert '1007' in out and 'r0=0007' in out and 'halt: steps=2' in out
    assert invoke(monkeypatch,'--asm',str(p),'--breakpoint','0')==0
    assert 'breakpoint: steps=0' in capsys.readouterr().out
    assert invoke(monkeypatch,'--asm',str(p),'--limit','0')==2
    p.write_text('.word 0xffff'); assert invoke(monkeypatch,'--asm',str(p))==2

@pytest.mark.parametrize('args',[['--limit','-1'],['--breakpoint','64'],['--listing'],['--breakpoint','0']])
def test_cli_invalid(monkeypatch,args):
    with pytest.raises(SystemExit) as exc: invoke(monkeypatch,*args)
    assert exc.value.code==2


def test_cli_mock_serial(monkeypatch,capsys):
    class Serial:
        def __init__(self,*args,**kwargs): self.m=Model(); self.in_waiting=0
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def write(self,data): self.result=self.m.transact(data); return len(data)
        def read(self,n): return self.result
    monkeypatch.setitem(sys.modules,'serial',types.SimpleNamespace(Serial=Serial))
    assert invoke(monkeypatch,'--port','FAKE')==0
    assert 'FPGA serial' in capsys.readouterr().out
