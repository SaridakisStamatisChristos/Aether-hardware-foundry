"""Generate deterministic RTL differential stimuli from the reference ISA."""
import random
from pathlib import Path
from host.model import Model
from pico.protocol import *


def main():
    rng=random.Random(741852)
    m=Model(); lines=[]
    def cmd(op,a=0,b=0):
        status,result=m.execute(op,a,b)
        lines.append(f'{op:02x} {a:08x} {b:08x} {status:02x} {result:016x}')
    for op in range(256): cmd(op)
    for a,b in [(0,0),(0xffffffff,0xffffffff),(0x80008000,0x80008000),(0x80008000,0x7fff7fff),(0x7fff8000,0x80007fff)]+[(rng.getrandbits(32),rng.getrandbits(32)) for _ in range(1000)]:
        cmd(MUL,a,b); cmd(DOT,a,b); cmd(POP,a)
    for i,w in enumerate(factorial_program()): cmd(LOAD,i,w)
    cmd(RESET)
    for _ in range(30):
        cmd(STEP)
        for r in range(8): cmd(REG,r)
    # Exercise every legal/illegal opcode class, independent state snapshots.
    for word in [0,1,0xd000,0xd001,0xffff,0x9000,0x903f,0x9040,0xa000,0xa040]+[rng.randrange(65536) for _ in range(1024)]:
        cmd(RESET); cmd(LOAD,0,ldi(0,511)); cmd(LOAD,1,ldi(1,7)); cmd(LOAD,2,word)
        cmd(STEP); cmd(STEP); cmd(STEP); cmd(STATE)
        for r in range(8): cmd(REG,r)
    for op,a,b in [(LOAD,64,1),(LOAD,0,65536),(REG,8,0),(MEM,64,0),(RESET,1,0),(STEP,0,1),(POP,1,1)]: cmd(op,a,b)
    # Force each register-register opcode, shifts and taken/not-taken branches.
    for op in (2,3,4,5,6,11,12):
        for rd in range(8):
            for rs in range(8):
                cmd(RESET); cmd(LOAD,0,ldi(rd,511)); cmd(LOAD,1,ldi(rs,257)); cmd(LOAD,2,rr(op,rd,rs)); cmd(STEP); cmd(STEP); cmd(STEP); cmd(REG,rd)
    # Exhaust every instruction encoding, with the destination register observed.
    for word in range(65536):
        cmd(RESET); cmd(LOAD,0,word); cmd(STEP); cmd(REG,(word>>9)&7)
    Path('build').mkdir(exist_ok=True)
    Path('build/vectors.txt').write_text('\n'.join(lines)+'\n')
    print(f'{len(lines)} command vectors')

if __name__=='__main__': main()
