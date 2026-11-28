from pico.protocol import *


class Model:
    """Executable ISA specification; not an RTL simulator."""
    def __init__(self):
        self.mem = [0] * 64
        self.reset()

    def reset(self):
        self.r = [0] * 8
        self.pc = 0
        self.halt = self.fault = False

    def state(self):
        return self.pc | self.halt << 8 | self.fault << 9

    def step(self):
        if self.halt:
            return self.state()
        word = self.mem[self.pc]
        op, rd, rs = word >> 12, (word >> 9) & 7, (word >> 6) & 7
        x, y = self.r[rd], self.r[rs]
        imm = word & 63
        next_pc = (self.pc + 1) % 64
        value = None
        valid = True
        if op == 0:
            valid = word == 0
            self.halt = True
            next_pc = self.pc
        elif op == 1:
            value = word & 511
        elif op in (2, 3, 4, 5, 6, 11, 12):
            valid = imm == 0
            value = {2: x+y, 3: x-y, 4: x^y, 5: x&y, 6: x|y, 11: y, 12: x*y}[op]
        elif op in (7, 8):
            valid = (word & 0x1f0) == 0
            value = x << (word & 15) if op == 7 else x >> (word & 15)
        elif op == 9:
            valid = (word & 0xfc0) == 0
            next_pc = imm
        elif op == 10:
            valid = (word & 0x1c0) == 0
            if x:
                next_pc = imm
        elif op == 13:
            valid = word == 0xd000
        else:
            valid = False
        if not valid:
            self.halt = self.fault = True
        else:
            self.pc = next_pc
            if value is not None:
                self.r[rd] = value & 65535
        return word << 32 | self.state()

    def execute(self, op, a=0, b=0):
        if op == MUL:
            return 0, a*b
        if op == DOT:
            def lane(v, n):
                x = (v >> n) & 65535
                return x-65536 if x >= 32768 else x
            return 0, sum(lane(a,n)*lane(b,n) for n in (0,16)) % 2**64
        if op == POP and b == 0:
            return 0, a.bit_count()
        if op == LOAD and a < 64 and b < 65536:
            self.mem[a] = b
            return 0, 0
        if op == REG and a < 8 and b == 0:
            return 0, self.r[a]
        if op == MEM and a < 64 and b == 0:
            return 0, self.mem[a]
        if a == b == 0:
            if op == PING:
                return 0, 0x10048574c
            if op == RESET:
                self.reset()
                return 0, 0
            if op == STEP:
                return 0, self.step()
            if op == STATE:
                return 0, self.state()
        return (2 if op in (PING, MUL, DOT, POP, LOAD, RESET, STEP, REG, STATE, MEM) else 1), 0

    def transact(self, frame):
        return response(*self.execute(*decode_request(frame)))

    def call(self, op, a=0, b=0):
        return checked(self.transact(request(op,a,b)))
