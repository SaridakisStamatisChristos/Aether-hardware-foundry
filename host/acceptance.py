"""Explicit, destructive-to-program-memory AHL-16 serial acceptance; never flashes."""
import argparse
from collections import defaultdict
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import random
from time import perf_counter_ns

from host.model import Model
from host.transport import SerialLink, ResponseMismatch
from pico.protocol import (PING, MUL, DOT, POP, LOAD, RESET, STEP, REG, STATE, MEM,
                           factorial_program, ldi, rr, shift, jump, request, response)

BAUD = 115200
DEFAULT_SEED = 741852
MAX_CASES = 4096


def plan(seed=DEFAULT_SEED, cases=128):
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError('seed must be an unsigned 32-bit integer')
    if type(cases) is not int or not 0 <= cases <= MAX_CASES:
        raise ValueError('cases must be 0..4096')
    rng = random.Random(seed)
    model = Model()
    commands = []
    def add(group, op, a=0, b=0):
        commands.append((group, op, a, b, model.execute(op,a,b)))
    add('identity', PING)
    # A protocol RESET retains program memory. Explicit initialization is mandatory
    # even after a manual hardware reset, and only follows a matching PING.
    for i in range(64): add('initialization', LOAD, i, 0)
    for i in range(64): add('initialization', MEM, i)
    add('initialization', RESET)
    add('initialization', STATE)
    for i in range(8): add('initialization', REG, i)
    # All request opcode values, including deliberately nonzero statuses.
    for op in range(256): add('opcode', op)
    for op,a,b in [(LOAD,64,1),(LOAD,0,65536),(MEM,64,0),(MEM,0,1),
                   (REG,8,0),(REG,0,1),(RESET,1,0),(STEP,0,1),
                   (PING,1,0),(STATE,1,0),(POP,1,1)]:
        add('invalid_request',op,a,b)
    edges = [0,1,0xffffffff,0x80008000,0x7fff7fff,0x80007fff,0x7fff8000]
    for a,b in [(a,b) for a in edges for b in edges]+[(rng.getrandbits(32),rng.getrandbits(32)) for _ in range(cases)]:
        add('arithmetic',MUL,a,b); add('arithmetic',DOT,a,b); add('arithmetic',POP,a)
    for i in range(64): add('memory',LOAD,i,(i*1009+17)&65535)
    add('memory',RESET)
    for i in reversed(range(64)): add('memory',MEM,i)
    # Reject both invalid address and invalid word without altering valid memory.
    add('memory',LOAD,64,7); add('memory',LOAD,0,65536); add('memory',MEM,0)
    for i,w in enumerate(factorial_program()): add('factorial',LOAD,i,w)
    add('factorial',RESET)
    for _ in range(16): add('factorial',STEP)
    add('factorial',STATE)
    for i in range(8): add('factorial',REG,i)
    # Register aliases, nonzero operands, branches, shifts and illegal encodings.
    words = [0,1,0xffff,0xd000,0xd001,jump(63),jump(63,0),jump(63,7)]
    words += [rr(op,rd,rs) for op in (2,3,4,5,6,11,12) for rd,rs in ((0,1),(1,1),(7,0))]
    words += [shift(op,rd,n) for op in (7,8) for rd in (0,1,7) for n in (0,1,15)]
    words += [rng.randrange(65536) for _ in range(cases)]
    for word in words:
        add('instruction',RESET)
        for i,w in enumerate((ldi(0,511),ldi(1,257),ldi(7,3),word,0)):
            add('instruction',LOAD,i,w)
        for _ in range(4): add('instruction',STEP)
        add('instruction',STATE)
        for i in range(8): add('instruction',REG,i)
    # Explicit cleanup is part of the verified plan, never attempted after failure.
    for i in range(64): add('cleanup',LOAD,i,0)
    for i in range(64): add('cleanup',MEM,i)
    add('cleanup',RESET); add('cleanup',STATE)
    for i in range(8): add('cleanup',REG,i)
    return commands


class LoopbackPort:
    """In-process model speaking actual frames; not a physical or RTL simulator."""
    def __init__(self):
        self.model = Model()
        self.in_waiting = 0
        self.pending = b''

    def write(self, data):
        self.pending = self.model.transact(data)
        return len(data)

    def read(self, n):
        data, self.pending = self.pending[:n], self.pending[n:]
        return data


def latency_stats(values):
    values = sorted(values)
    n = len(values)
    if not n: return None
    # Nearest-rank quantiles; all values are measured round-trip nanoseconds.
    return {'samples':n,'min_ns':values[0],'p50_ns':values[(n*50+99)//100-1],
            'p95_ns':values[(n*95+99)//100-1],'max_ns':values[-1],
            'mean_ns':sum(values)/n,'transactions_per_second':1e9*n/sum(values)}


def run(port, *, seed=DEFAULT_SEED, cases=128, backend='model_loopback', clock=perf_counter_ns):
    if backend not in ('model_loopback','serial_session'):
        raise ValueError('invalid backend')
    commands = plan(seed,cases)
    expected_digest = hashlib.sha256()
    for _,op,a,b,expected in commands:
        expected_digest.update(request(op,a,b)+response(*expected))
    observed_digest = hashlib.sha256()
    link = SerialLink(port)
    samples = defaultdict(list)
    completed = 0
    failure = None
    for group,op,a,b,expected in commands:
        try:
            start = clock()
            actual = link.expect_response(op,a,b,expected)
            elapsed = clock()-start
            if type(elapsed) is not int or elapsed <= 0:
                raise RuntimeError('nonpositive or invalid elapsed time')
        except Exception as exc:
            failure = {'index':completed,'group':group,'op':op,'a':a,'b':b,
                       'expected':list(expected),'error_type':type(exc).__name__,'error':str(exc)}
            if isinstance(exc,ResponseMismatch): failure['actual']=list(exc.actual)
            break
        observed_digest.update(request(op,a,b)+response(*actual))
        samples[group].append(elapsed)
        completed += 1
    passed = completed==len(commands) and failure is None
    all_samples = [v for group in samples.values() for v in group]
    return {'schema':1,'backend':backend,'seed':seed,'random_cases':cases,'baud':BAUD,
            'status':'pass' if passed else 'fail','planned':len(commands),'completed':completed,
            'expected_sha256':expected_digest.hexdigest(),'observed_prefix_sha256':observed_digest.hexdigest(),
            'failure':failure,'latency':latency_stats(all_samples),
            'groups':{g:latency_stats(v) for g,v in sorted(samples.items())},
            'timing_scope':'host round-trip; excludes workload generation; not core clock or instruction throughput',
            'physical_validation':'not_run' if backend=='model_loopback' else 'serial_protocol_pass' if passed else 'serial_protocol_fail',
            'bitstream_identity':'not_attested','electrical_validation':'not_run',
            'cleanup_verified':passed}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port',help='explicit USB UART device; otherwise model loopback')
    p.add_argument('--allow-overwrite',action='store_true',help='authorize overwriting all 64 program words and CPU registers')
    p.add_argument('--seed',type=int,default=DEFAULT_SEED)
    p.add_argument('--cases',type=int,default=128)
    p.add_argument('--out',type=Path,required=True,help='new JSON report file')
    a=p.parse_args(argv)
    if a.port and not a.allow_overwrite: p.error('--port requires --allow-overwrite')
    if a.allow_overwrite and not a.port: p.error('--allow-overwrite requires --port')
    try: plan(a.seed,a.cases)
    except ValueError as exc: p.error(str(exc))
    # Reserve report destination before opening or modifying any device.
    with a.out.open('x',encoding='utf-8',newline='\n') as stream:
        try:
            if a.port:
                import serial
                ctx=serial.Serial(a.port,BAUD,timeout=0.5,write_timeout=0.5)
            else: ctx=nullcontext(LoopbackPort())
            with ctx as port:
                report=run(port,seed=a.seed,cases=a.cases,backend='serial_session' if a.port else 'model_loopback')
        except Exception as exc:
            report={'schema':1,'backend':'serial_session' if a.port else 'model_loopback',
                    'status':'fail','seed':a.seed,'random_cases':a.cases,'baud':BAUD,
                    'failure':{'error_type':type(exc).__name__,'error':str(exc),'phase':'session_setup_or_close'},
                    'cleanup_verified':False,'physical_validation':'not_run',
                    'bitstream_identity':'not_attested','electrical_validation':'not_run'}
        json.dump(report,stream,indent=2,sort_keys=True,allow_nan=False); stream.write('\n')
    print(json.dumps(report,indent=2,sort_keys=True,allow_nan=False))
    return int(report['status']!='pass')


if __name__=='__main__': raise SystemExit(main())
