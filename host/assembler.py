"""Strict two-pass assembler for ISA v1. No eval, implicit truncation or padding."""
import re
from pico.protocol import ldi, rr, shift, jump

RR = {'ADD': 2, 'SUB': 3, 'XOR': 4, 'AND': 5, 'OR': 6, 'MOV': 11, 'MUL': 12}
SHIFT = {'SHL': 7, 'SHR': 8}
LABEL = re.compile(r'[A-Za-z_][A-Za-z0-9_]*\Z')
NUMBER = re.compile(r'(?:[0-9]+|0[xX][0-9a-fA-F]+|0[bB][01]+)\Z')

class AssemblyError(ValueError):
    pass

def number(s):
    if not NUMBER.fullmatch(s):
        raise ValueError(f'invalid unsigned integer: {s}')
    return int(s, 0 if s.lower().startswith(('0x','0b')) else 10)

def reg(s):
    if not re.fullmatch(r'[rR][0-7]', s):
        raise ValueError(f'invalid register: {s}')
    return int(s[1])

def assemble(source):
    labels, lines = {}, []
    for lineno, raw in enumerate(source.splitlines(), 1):
        line = re.split(r'[;#]', raw, maxsplit=1)[0].strip()
        if not line: continue
        if ':' in line:
            name, line = (s.strip() for s in line.split(':', 1))
            if not LABEL.fullmatch(name) or name in labels or len(lines) >= 64:
                raise AssemblyError(f'line {lineno}: invalid, duplicate or out-of-range label {name!r}')
            labels[name] = len(lines)
        if line:
            if len(lines) == 64: raise AssemblyError(f'line {lineno}: program exceeds 64 words')
            lines.append((lineno, line))
    def target(s):
        return labels[s] if s in labels else number(s)
    out = []
    for lineno, line in lines:
        parts = line.split(None, 1)
        op = parts[0].upper()
        args = [s.strip() for s in parts[1].split(',')] if len(parts) == 2 else []
        try:
            arity = {'HALT':0,'NOP':0,'LDI':2,'JMP':1,'JNZ':2,'.WORD':1, **{k:2 for k in RR|SHIFT}}
            if op not in arity: raise ValueError(f'unknown mnemonic {op}')
            if len(args) != arity[op] or any(not s for s in args): raise ValueError('wrong operand count')
            if op == 'HALT': word = 0
            elif op == 'NOP': word = 0xd000
            elif op == 'LDI': word = ldi(reg(args[0]), number(args[1]))
            elif op in RR: word = rr(RR[op], reg(args[0]), reg(args[1]))
            elif op in SHIFT: word = shift(SHIFT[op], reg(args[0]), number(args[1]))
            elif op == 'JMP': word = jump(target(args[0]))
            elif op == 'JNZ': word = jump(target(args[1]), reg(args[0]))
            else:
                word = number(args[0])
                if word > 65535: raise ValueError('word out of range')
            out.append(word)
        except ValueError as exc:
            raise AssemblyError(f'line {lineno}: {exc}') from exc
    return out

def disassemble(word):
    if type(word) is not int or not 0 <= word <= 65535: raise ValueError('invalid word')
    op, rd, rs = word >> 12, (word >> 9)&7, (word >> 6)&7
    if word == 0: return 'HALT'
    if word == 0xd000: return 'NOP'
    if op == 1: return f'LDI r{rd}, {word&511}'
    for name, code in RR.items():
        if op == code and not word&63: return f'{name} r{rd}, r{rs}'
    for name, code in SHIFT.items():
        if op == code and not word&0x1f0: return f'{name} r{rd}, {word&15}'
    if op == 9 and not word&0xfc0: return f'JMP {word&63}'
    if op == 10 and not word&0x1c0: return f'JNZ r{rd}, {word&63}'
    return f'.word 0x{word:04x}'
