; 5! in r1
LDI r0, 5
LDI r1, 1
LDI r2, 1
loop: MUL r1, r0
SUB r0, r2
JNZ r0, loop
HALT
