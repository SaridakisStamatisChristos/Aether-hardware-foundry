"""Board-independent debugger. A failed operation permanently poisons the session."""
from dataclasses import dataclass
from pico.protocol import PING, LOAD, MEM, RESET, STATE, REG, STEP

@dataclass(frozen=True)
class State:
    pc: int
    halted: bool
    fault: bool

    @classmethod
    def decode(cls, value):
        if type(value) is not int or value < 0 or value & ~0x33f or (value&0x200 and not value&0x100):
            raise ValueError('invalid CPU state response')
        return cls(value&63, bool(value&256), bool(value&512))

@dataclass(frozen=True)
class Stop:
    reason: str
    steps: int
    state: State

class Debugger:
    def __init__(self, call):
        self._call = call
        self.poisoned = False
        self.breakpoints = set()
        if self._invoke(PING) != 0x10048574c:
            self.poisoned = True
            raise RuntimeError('wrong protocol identity')

    def _invoke(self, op, a=0, b=0):
        if self.poisoned: raise RuntimeError('session poisoned; recover link and create a new debugger')
        try:
            value = self._call(op,a,b)
            if type(value) is not int or not 0 <= value < 2**64: raise ValueError('invalid response value')
            return value
        except BaseException:
            self.poisoned = True
            raise

    def _expect(self, op, a=0, b=0, expected=0):
        if self._invoke(op,a,b) != expected:
            self.poisoned = True
            raise RuntimeError('unexpected response; session poisoned')

    def _state(self, value):
        try: return State.decode(value)
        except ValueError:
            self.poisoned = True
            raise

    def state(self): return self._state(self._invoke(STATE))

    def load(self, words):
        image = list(words)
        if len(image)>64 or any(type(w) is not int or not 0<=w<=65535 for w in image):
            raise ValueError('invalid program image')
        image += [0]*(64-len(image))
        for i,w in enumerate(image): self._expect(LOAD,i,w)
        for i,w in enumerate(image): self._expect(MEM,i,expected=w)
        self._expect(RESET)
        self._expect(STATE)

    def registers(self):
        out = tuple(self._invoke(REG,i) for i in range(8))
        if any(v>65535 for v in out):
            self.poisoned = True
            raise ValueError('register response out of range')
        return out

    def step(self):
        value = self._invoke(STEP)
        if value >> 48:
            self.poisoned = True
            raise ValueError('invalid STEP response')
        return value>>32, self._state(value&0xffffffff)

    def add_breakpoint(self, pc):
        if type(pc) is not int or not 0<=pc<64: raise ValueError('invalid breakpoint')
        self.breakpoints.add(pc)

    def run(self, limit=1000):
        if type(limit) is not int or limit<0: raise ValueError('invalid step limit')
        state = self.state()
        for count in range(limit+1):
            if state.fault: return Stop('fault', count, state)
            if state.halted: return Stop('halt', count, state)
            if state.pc in self.breakpoints: return Stop('breakpoint', count, state)
            if count == limit: return Stop('limit', count, state)
            _,state = self.step()
