import random
import pytest
from pico.protocol import *
from host.model import Model


def test_crc_reference_and_corruption():
    assert crc8(b'123456789') == 0xf4
    for op in range(256):
        raw = request(op, 0xa55a1234, 0xdeadbeef)
        assert decode_request(raw) == (op, 0xa55a1234, 0xdeadbeef)
        for bit in (0, 8, 24, 72, 87):
            corrupt = bytearray(raw)
            corrupt[bit//8] ^= 1 << (bit%8)
            with pytest.raises(ValueError):
                decode_request(corrupt)
    for data in (b'', request(0)[:-1], response(0,0)):
        with pytest.raises(ValueError):
            decode_request(data)


def test_demo():
    assert run_demo(Model().call) == 120


def test_arithmetic_random():
    m = Model()
    rng = random.Random(20261128)
    for _ in range(2000):
        a,b = rng.getrandbits(32),rng.getrandbits(32)
        assert m.call(MUL,a,b) == a*b
        assert m.call(POP,a) == bin(a).count('1')
        left = [int.from_bytes(a.to_bytes(4,'little')[i:i+2], 'little', signed=True) for i in (0,2)]
        right = [int.from_bytes(b.to_bytes(4,'little')[i:i+2], 'little', signed=True) for i in (0,2)]
        assert signed64(m.call(DOT,a,b)) == sum(x*y for x,y in zip(left,right))


@pytest.mark.parametrize('word', [1,0x2001,0x7010,0x9040,0xa040,0xd001,0xe000,0xffff])
def test_fault_is_atomic(word):
    m=Model(); m.call(LOAD,0,word); m.call(RESET)
    assert m.call(STEP) == word << 32 | 0x300
    assert m.call(STEP) == 0x300
    assert all(m.call(REG,i)==0 for i in range(8))
    assert m.call(RESET)==0 and m.call(MEM,0)==word and m.call(STATE)==0


def test_wrap_and_shifts():
    m=Model()
    for i,word in enumerate([ldi(0,1),shift(7,0,15),rr(2,0,0),rr(3,0,0),ldi(1,1),rr(3,0,1),shift(8,0,15),jump(63)]):
        m.call(LOAD,i,word)
    m.call(LOAD,63,0xd000)
    for _ in range(9): m.call(STEP)
    assert m.call(STATE)==0 and m.call(REG,0)==1


def test_invalid_commands_no_side_effect():
    m=Model()
    for op,a,b,status in [(LOAD,64,1,2),(LOAD,1,65536,2),(REG,8,0,2),(MEM,64,0,2),(RESET,1,0,2),(STEP,0,1,2),(POP,1,1,2),(255,0,0,1)]:
        before=m.mem[:],m.r[:],m.state()
        assert m.execute(op,a,b)==(status,0)
        assert before==(m.mem,m.r,m.state())


def test_bad_encoding():
    for fn,args in [(request,(-1,)),(request,(0,2**32)),(ldi,(8,0)),(ldi,(0,512)),(rr,(1,0,0)),(shift,(7,0,16)),(jump,(64,))]:
        with pytest.raises(ValueError): fn(*args)
