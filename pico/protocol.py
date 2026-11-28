# Shared CPython / MicroPython wire protocol. No external dependencies.
MAGIC_REQUEST = 0xA5
MAGIC_RESPONSE = 0x5A
FRAME_SIZE = 11
PING, MUL, DOT, POP = 0, 1, 2, 3
LOAD, RESET, STEP, REG, STATE, MEM = range(16, 22)


def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (7 if crc & 128 else 0)) & 255
    return crc


def request(op, a=0, b=0):
    if not (0 <= op < 256 and 0 <= a < 2**32 and 0 <= b < 2**32):
        raise ValueError('request field out of range')
    data = bytes((MAGIC_REQUEST, op)) + a.to_bytes(4, 'little') + b.to_bytes(4, 'little')
    return data + bytes((crc8(data),))


def decode_request(data):
    _validate(data, MAGIC_REQUEST)
    return data[1], int.from_bytes(data[2:6], 'little'), int.from_bytes(data[6:10], 'little')


def response(status, result):
    data = bytes((MAGIC_RESPONSE, status)) + result.to_bytes(8, 'little')
    return data + bytes((crc8(data),))


def _validate(data, magic):
    if len(data) != FRAME_SIZE or data[0] != magic or crc8(data[:-1]) != data[-1]:
        raise ValueError('invalid frame')


def decode_response(data):
    _validate(data, MAGIC_RESPONSE)
    return data[1], int.from_bytes(data[2:10], 'little')


def checked(data):
    status, result = decode_response(data)
    if status:
        raise RuntimeError('FPGA status %d' % status)
    return result


def signed64(value):
    return value - 2**64 if value & (1 << 63) else value


def ldi(rd, imm):
    if not (0 <= rd < 8 and 0 <= imm < 512):
        raise ValueError('invalid LDI')
    return 0x1000 | rd << 9 | imm


def rr(op, rd, rs):
    if op not in (2, 3, 4, 5, 6, 11, 12) or not (0 <= rd < 8 and 0 <= rs < 8):
        raise ValueError('invalid register instruction')
    return op << 12 | rd << 9 | rs << 6


def shift(op, rd, amount):
    if op not in (7, 8) or not (0 <= rd < 8 and 0 <= amount < 16):
        raise ValueError('invalid shift')
    return op << 12 | rd << 9 | amount


def jump(address, rd=None):
    if not 0 <= address < 64 or (rd is not None and not 0 <= rd < 8):
        raise ValueError('invalid jump')
    return 0x9000 | address if rd is None else 0xa000 | rd << 9 | address


def factorial_program():
    # r0 = 5, r1 = 1, r2 = 1; loop until r0 is zero.
    return [ldi(0, 5), ldi(1, 1), ldi(2, 1), rr(12, 1, 0), rr(3, 0, 2), jump(3, 0), 0]


def run_demo(call):
    if call(PING) != 0x10048574c:
        raise RuntimeError('unexpected protocol identity')
    if call(MUL, 0xffffffff, 0xffffffff) != 0xfffffffe00000001:
        raise RuntimeError('multiply mismatch')
    if signed64(call(DOT, 0x80008000, 0x80008000)) != 2147483648:
        raise RuntimeError('dot product mismatch')
    if call(POP, 0xf0f0f0f0) != 16:
        raise RuntimeError('popcount mismatch')
    for i, word in enumerate(factorial_program()):
        call(LOAD, i, word)
    call(RESET)
    for _ in range(64):
        if call(STEP) & 0x100:
            break
    else:
        raise RuntimeError('CPU failed to halt')
    result = call(REG, 1)
    if result != 120 or call(STATE) != 0x106:
        raise RuntimeError('factorial or CPU state mismatch')
    return result
