# Flash MicroPython for the exact Pico board, then copy protocol.py and this file.
from machine import UART, Pin
from time import ticks_ms, ticks_diff, sleep_ms
from protocol import request, checked, run_demo

uart = UART(0, baudrate=115200, bits=8, parity=None, stop=1,
            tx=Pin(0), rx=Pin(1), timeout=0, timeout_char=0)


poisoned = False


def call(op, a=0, b=0):
    global poisoned
    if poisoned:
        raise RuntimeError('UART session poisoned; recover link and reboot controller')
    frame = request(op, a, b)
    try:
        if uart.any():
            raise RuntimeError('unexpected pending bytes; reset link before continuing')
        if uart.write(frame) != len(frame):
            raise RuntimeError('partial UART write; execution uncertain')
        data = bytearray()
        start = ticks_ms()
        while len(data) < 11 and ticks_diff(ticks_ms(), start) < 500:
            chunk = uart.read(11 - len(data))
            if chunk:
                data.extend(chunk)
            else:
                sleep_ms(1)
        if len(data) != 11:
            raise RuntimeError('response timeout; execution uncertain')
        return checked(data)
    except BaseException:
        poisoned = True
        raise


if __name__ == '__main__':
    print('Hardware lab factorial:', run_demo(call))
