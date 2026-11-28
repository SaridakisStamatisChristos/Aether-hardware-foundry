"""MicroPython-compatible client for a generated standalone accelerator bitstream."""
PING = 0
RUN = 0x30


class KernelClient:
    def __init__(self, call, identity, packed_width, result_width, two_ports):
        if (type(identity) is not int or not 0 <= identity < 2**64 or
            type(packed_width) is not int or not 1 <= packed_width <= 32 or
            type(result_width) is not int or not 1 <= result_width <= 64 or type(two_ports) is not bool):
            raise ValueError('invalid accelerator manifest')
        self.call=call; self.packed_width=packed_width; self.result_width=result_width; self.two_ports=two_ports
        self.poisoned=False
        if call(PING)!=identity: raise RuntimeError('accelerator identity mismatch')

    def run(self,a,b=0):
        if self.poisoned: raise RuntimeError('accelerator session poisoned')
        if any(type(x) is not int or not 0<=x<2**self.packed_width for x in (a,b)) or (b and not self.two_ports):
            raise ValueError('invalid packed input')
        try:
            r=self.call(RUN,a,b)
            if type(r) is not int or not 0<=r<2**self.result_width: raise RuntimeError('invalid accelerator result')
            return r
        except BaseException:
            self.poisoned=True; raise
