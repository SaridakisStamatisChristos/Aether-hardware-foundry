import pytest
from host.assembler import assemble, disassemble, AssemblyError
from host.debugger import Debugger, State
from host.model import Model
from host.transport import SerialLink
from pico.protocol import *


def test_exhaustive_roundtrip_and_legality():
    m = Model()
    legal = 0
    for w in range(65536):
        source = disassemble(w)
        assert assemble(source) == [w]
        m.reset(); m.mem[0] = w; m.step()
        assert m.fault == source.startswith('.word')
        legal += not m.fault
    assert legal == 5378  # 4096 LDI + 448 register + 256 shift + 64 JMP + 512 JNZ + HALT/NOP


def test_labels_and_comments():
    assert assemble('JMP end # forward\nloop: NOP\nend: JNZ R7, loop; back\nHALT') == [0x9002,0xd000,0xae01,0]
    assert assemble('LDI R0, 0009\nLDI r1, 0b11\n.word 0xFFFF') == [0x1009,0x1203,65535]

@pytest.mark.parametrize('source', ['LDI r8,0','LDI r0,-1','LDI r0,512','LDI r0,','LDI r0 1','NOP 1','HALT,','JMP unknown','JMP 64','JNZ r0, -1','SHL r0,16','ADD r0,r8','.word 65536','.word __import__("os")','bad: NOP\nbad: HALT','a-b: HALT','NOP\n'*65,'NOP\n'*64+'end:','NOP\nfoo: bar: HALT','LDI r0,1,2'])
def test_invalid_assembly(source):
    with pytest.raises(AssemblyError, match='line '): assemble(source)


def test_debugger_factorial_breakpoint_and_resume():
    m = Model(); d = Debugger(m.call)
    m.mem[:] = [65535]*64
    d.load(factorial_program()); assert m.mem[7:] == [0]*57
    d.add_breakpoint(3)
    assert d.run().reason == 'breakpoint'
    assert d.state().pc == 3
    assert d.run().steps == 0
    assert d.step()[1].pc == 4
    d.breakpoints.clear()
    stop = d.run(); assert (stop.reason,stop.steps,stop.state.pc)==('halt',15,6)
    assert d.registers()[1]==120
    assert d.run().steps==0


def test_debugger_fault_and_limit():
    d=Debugger(Model().call); d.load([0xffff]); assert d.run().reason=='fault'
    d.load([0x9000]); assert d.run(0).steps==0
    stop=d.run(101); assert (stop.reason,stop.steps,stop.state.pc)==('limit',101,0)

@pytest.mark.parametrize('value',[-1,64,512,1024,1<<64,True])
def test_invalid_state(value):
    with pytest.raises(ValueError): State.decode(value)


def test_debugger_validation_before_writes():
    m=Model(); d=Debugger(m.call)
    for image in ([0]*65,[-1],[True],[1.0]):
        with pytest.raises(ValueError): d.load(image)
        assert not d.poisoned and m.mem==[0]*64
    with pytest.raises(ValueError): d.run(-1)
    with pytest.raises(ValueError): d.add_breakpoint(64)


def test_failed_readback_poisons():
    m=Model()
    def call(op,a,b): return 1 if op==MEM and a==63 else m.call(op,a,b)
    d=Debugger(call)
    with pytest.raises(RuntimeError): d.load([0])
    assert d.poisoned
    with pytest.raises(RuntimeError): d.step()


def test_mutation_not_retried_after_timeout():
    m=Model(); n=0
    def call(op,a,b):
        nonlocal n
        value=m.call(op,a,b)
        if op==STEP:
            n+=1; raise TimeoutError('response lost after execution')
        return value
    d=Debugger(call); d.load([ldi(0,7),0])
    with pytest.raises(TimeoutError): d.step()
    with pytest.raises(RuntimeError): d.step()
    assert n==1 and m.r[0]==7 and m.pc==1

class Port:
    def __init__(self, mode): self.mode=mode; self.in_waiting=int(mode=='stale'); self.writes=0
    def write(self, data):
        self.writes+=1; return len(data)-(self.mode=='partial')
    def read(self, n):
        data=response(0,17)
        if self.mode=='timeout': return data[:5]
        if self.mode=='crc': return data[:-1]+bytes([data[-1]^1])
        if self.mode=='status': return response(2,0)
        return data

@pytest.mark.parametrize('mode',['stale','partial','timeout','crc','status'])
def test_serial_poison(mode):
    p=Port(mode); s=SerialLink(p)
    with pytest.raises((RuntimeError,ValueError)): s.call(STEP)
    assert s.poisoned
    with pytest.raises(RuntimeError): s.call(STEP)
    assert p.writes==int(mode!='stale')


def test_serial_local_validation_and_success():
    p=Port('ok'); s=SerialLink(p)
    with pytest.raises(ValueError): s.call(-1)
    assert not s.poisoned and p.writes==0
    assert s.call(PING)==17

@pytest.mark.parametrize('bad',[None,-1,1<<64,True])
def test_invalid_debugger_response(bad):
    m=Model()
    d=Debugger(lambda op,a,b: m.call(op,a,b) if op==PING else bad)
    with pytest.raises(ValueError): d.state()
    assert d.poisoned

@pytest.mark.parametrize('op,bad,method',[(STATE,64,'state'),(STEP,1<<48,'step'),(REG,65536,'registers'),(LOAD,1,'load')])
def test_bad_debugger_semantics(op,bad,method):
    m=Model()
    d=Debugger(lambda o,a,b: bad if o==op else m.call(o,a,b))
    with pytest.raises((ValueError,RuntimeError)):
        getattr(d,method)(*[[]] if method=='load' else [])
    assert d.poisoned


def test_wrong_identity():
    with pytest.raises(RuntimeError,match='identity'): Debugger(lambda *args:0)

@pytest.mark.parametrize('op,bad',[(PING,0),(MUL,0),(DOT,0),(POP,0),(STEP,0),(REG,0),(STATE,0)])
def test_demo_reports_failure(op,bad):
    m=Model()
    with pytest.raises(RuntimeError): run_demo(lambda o,a=0,b=0: bad if o==op else m.call(o,a,b))
