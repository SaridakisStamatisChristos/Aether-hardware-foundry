"""Fail-closed serial session; no replay after an ambiguous response."""
from pico.protocol import request, checked

class SerialLink:
    def __init__(self, port):
        self.port = port
        self.poisoned = False

    def call(self, op, a=0, b=0):
        if self.poisoned: raise RuntimeError('serial session poisoned')
        frame = request(op,a,b)  # local validation does not poison the link
        try:
            if self.port.in_waiting: raise RuntimeError('unexpected pending bytes')
            if self.port.write(frame) != len(frame): raise RuntimeError('partial write')
            result = self.port.read(11)
            if len(result) != 11: raise RuntimeError('response timeout')
            return checked(result)
        except BaseException:
            self.poisoned = True
            raise
