# ISA and protocol v1

## AHL-16 CPU

64 × 16-bit instruction words, eight 16-bit registers (all writable), 6-bit PC. CPU reset clears registers, PC, halt and fault but retains loaded instructions. External reset clears everything, including program storage. PC increments modulo 64 except branches, HALT and faults. Arithmetic wraps modulo 65536; shifts are logical. No data memory, stack, interrupts, pipeline, autonomous execution, or RISC-V compatibility. One successful STEP command executes at most one instruction.

Instruction encoding: bits 15:12 opcode, 11:9 destination register, 8:6 source register for register operations. Reserved bits must be zero. Any invalid word sets halt/fault, keeps PC unchanged and does not modify registers.

| Opcode (hex) | Instruction | Operand encoding |
|---|---|---|
| 0 | HALT | all lower bits zero |
| 1 | LDI | rd, unsigned immediate bits 8:0 |
| 2 | ADD | rd, rs, bits 5:0 zero |
| 3 | SUB | rd, rs, bits 5:0 zero |
| 4 | XOR | rd, rs, bits 5:0 zero |
| 5 | AND | rd, rs, bits 5:0 zero |
| 6 | OR | rd, rs, bits 5:0 zero |
| 7 | SHL | rd, amount bits 3:0; bits 8:4 zero |
| 8 | SHR | same as SHL |
| 9 | JMP | target bits 5:0; bits 11:6 zero |
| A | JNZ | rd, target bits 5:0; bits 8:6 zero |
| B | MOV | rd, rs, bits 5:0 zero |
| C | MUL | rd, rs, bits 5:0 zero |
| D | NOP | all lower bits zero |
| E/F | illegal | fault |

## Serial transport

115200 baud, 8N1, little endian, one outstanding request only. Exact request bytes: A5, opcode, a[4], b[4], CRC8. Exact response: 5A, status, result[8], CRC8. CRC-8 polynomial 0x07, initial 0, no reflection or final XOR, covers first 10 bytes including magic. CRC check vector `123456789` -> F4. Status 0 success, 1 unknown command, 2 invalid operands. Error result is zero. Bad CRC, bad stop bit or timed-out partial frames are dropped; no response. Parser returns to magic search after a 30-bit-time interbyte gap; sender should keep frame continuous. No sequence number, authentication, retries or pipelining. CRC is accidental error detection, not a security mechanism. If timeout/CRC failure follows a mutation, execution is uncertain: stop, reset/resynchronize explicitly and rebuild known state.

| Op (hex) | Command | a,b | 64-bit result |
|---|---|---|---|
| 00 | PING | 0,0 | 0x000000010048574c |
| 01 | MUL32 | unsigned 32-bit operands | exact unsigned 64-bit product |
| 02 | DOT2 | two signed 16-bit lanes packed low/high in each operand | exact sum, signed 64-bit two's complement |
| 03 | POPCOUNT | a,0 | number of set bits in a |
| 10 | LOAD | address 0..63, word 0..65535 | 0 |
| 11 | RESET | 0,0 | 0 |
| 12 | STEP | 0,0 | instruction bits 47:32, state bits 31:0; if already halted, instruction zero |
| 13 | REG | register 0..7,0 | register value |
| 14 | STATE | 0,0 | PC bits 5:0, halted bit 8, fault bit 9 |
| 15 | MEM | address 0..63,0 | program word |

DOT2 uses two exact signed 32-bit products, sign-extended into a 33-bit sum to handle +2147483648. No saturation or overflow at 64 bits. CPU MUL is deliberately modulo 16 bits.
