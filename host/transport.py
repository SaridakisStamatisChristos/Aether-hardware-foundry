"""Fail-closed serial session; no replay after an ambiguous response."""
from pico.protocol import request, decode_response


class ResponseMismatch(RuntimeError):
    def __init__(self, expected, actual):
        self.expected, self.actual = expected, actual
        super().__init__(f'expected response {expected!r}, got {actual!r}')


class SerialLink:
    def __init__(self, port):
        self.port = port
        self.poisoned = False

    def _exchange(self, frame):
        if self.port.in_waiting: raise RuntimeError('unexpected pending bytes')
        if self.port.write(frame) != len(frame): raise RuntimeError('partial write')
        result = self.port.read(11)
        if len(result) != 11: raise RuntimeError('response timeout')
        return decode_response(result)

    def call(self, op, a=0, b=0):
        if self.poisoned: raise RuntimeError('serial session poisoned')
        frame = request(op,a,b)  # local validation does not poison the link
        try:
            status, result = self._exchange(frame)
            if status: raise RuntimeError('FPGA status %d' % status)
            return result
        except BaseException:
            self.poisoned = True
            raise

    def expect_response(self, op, a, b, expected):
        """Check exact status AND result, including deliberate negative tests."""
        if self.poisoned: raise RuntimeError('serial session poisoned')
        if (not isinstance(expected, tuple) or len(expected)!=2 or
                type(expected[0]) is not int or expected[0] not in (0,1,2) or
                type(expected[1]) is not int or not 0 <= expected[1] < 2**64):
            raise ValueError('invalid expected response')
        frame = request(op,a,b)
        try:
            actual = self._exchange(frame)
            if actual != expected: raise ResponseMismatch(expected,actual)
            return actual
        except BaseException:
            self.poisoned = True
            raise
