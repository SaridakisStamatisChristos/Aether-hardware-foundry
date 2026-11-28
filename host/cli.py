import argparse
from pathlib import Path
from contextlib import nullcontext
from pico.protocol import run_demo
from host.model import Model
from host.assembler import assemble, disassemble
from host.debugger import Debugger
from host.transport import SerialLink


def main():
    p = argparse.ArgumentParser(description='AHL-16 hardware lab')
    p.add_argument('--port', help='USB UART port; omitted uses reference model')
    p.add_argument('--asm', type=Path, help='assembly source to run')
    p.add_argument('--limit', type=int, default=1000)
    p.add_argument('--breakpoint', type=int, action='append', default=[])
    p.add_argument('--listing', action='store_true', help='display assembled instructions')
    args = p.parse_args()
    if args.limit < 0 or any(not 0<=v<64 for v in args.breakpoint): p.error('invalid limit or breakpoint')
    if args.asm is None and (args.listing or args.breakpoint): p.error('--asm required')
    words = assemble(args.asm.read_text(encoding='utf-8')) if args.asm else None
    if args.port:
        import serial
        ctx = serial.Serial(args.port,115200,timeout=0.5,write_timeout=0.5)
    else: ctx = nullcontext(None)
    with ctx as port:
        call = SerialLink(port).call if port is not None else Model().call
        print('Backend:', 'FPGA serial' if port is not None else 'REFERENCE MODEL (not RTL)')
        if words is None:
            print('Factorial:', run_demo(call)); return 0
        if args.listing:
            for i,w in enumerate(words): print(f'{i:02d}: {w:04x}  {disassemble(w)}')
        dbg = Debugger(call)
        dbg.load(words)
        for bp in args.breakpoint: dbg.add_breakpoint(bp)
        stop = dbg.run(args.limit)
        print(f'{stop.reason}: steps={stop.steps}, pc={stop.state.pc}')
        print(' '.join(f'r{i}={v:04x}' for i,v in enumerate(dbg.registers())))
        return 2 if stop.reason in ('fault','limit') else 0

if __name__ == '__main__': raise SystemExit(main())
