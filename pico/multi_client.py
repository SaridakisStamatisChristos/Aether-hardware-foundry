"""MicroPython-compatible client for an ordered multi-accelerator image."""

class MultiClient:
    def __init__(self, call, identity, entries):
        if type(identity) is not int or not 0 <= identity < 2**64 or not isinstance(entries,(list,tuple)) or not 2 <= len(entries) <= 16:
            raise ValueError('invalid system manifest')
        self.entries = {}
        for i,e in enumerate(entries):
            if not isinstance(e,dict) or set(e) != {'name','opcode','packed_width','result_width','two_ports'}:
                raise ValueError('invalid accelerator entry')
            n,op,pw,rw,two=(e[k] for k in ('name','opcode','packed_width','result_width','two_ports'))
            if (not isinstance(n,str) or not n or n in self.entries or type(op) is not int or op != 0x30+i or
                type(pw) is not int or not 1 <= pw <= 32 or type(rw) is not int or not 1 <= rw <= 64 or type(two) is not bool):
                raise ValueError('invalid accelerator entry')
            self.entries[n]=(op,pw,rw,two)
        self.call=call; self.poisoned=False
        actual=call(0,0,0)
        if type(actual) is not int or actual!=identity:
            raise RuntimeError('system identity mismatch')

    def run(self,name,a,b=0):
        if self.poisoned: raise RuntimeError('system session poisoned')
        if not isinstance(name,str) or name not in self.entries: raise ValueError('unknown accelerator')
        op,pw,rw,two=self.entries[name]
        if any(type(x) is not int or not 0<=x<2**pw for x in (a,b)) or (b and not two):
            raise ValueError('invalid packed input')
        try:
            r=self.call(op,a,b)
            if type(r) is not int or not 0<=r<2**rw: raise RuntimeError('invalid accelerator result')
            return r
        except BaseException:
            self.poisoned=True; raise
