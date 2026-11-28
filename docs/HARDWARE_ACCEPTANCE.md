# Hardware acceptance and serial benchmarking — v1.2

## Scope and evidence boundaries

This runner tests AHL-16 protocol v1 CPU images, not the standalone FIR kernel.
It never flashes or configures an FPGA. The matching PING identifies a compatible
protocol only, not the exact chip, board, architecture or loaded bitstream.
A successful explicit serial session is protocol-level evidence for the endpoint
observed by the caller, not cryptographic device attestation. Model loopback
shares the executable ISA model with the expected-value generator; its success
tests transport, workload and report plumbing, not independent FPGA correctness.
Physical board, electrical and thermal qualification remain pending.

## Before touching hardware

1. Confirm the exact supported Tang Nano 9K part, silicon revision, power and
   USB-UART pin profile using the board qualification guide. Inspect the board
   and connections. Do not connect a Pico to the onboard BL702-driven pins.
2. Build the default CPU bitstream with the pinned toolchain and review its
   report, device identifier, 27 MHz timing result and bitstream SHA-256.
3. Independently authorize programming and load the verified SRAM bitstream
   using the manufacturer's supported programmer. Reset as documented. This
   runner does not perform those actions.
4. Install pyserial and identify the correct USB UART port. Close other serial
   clients; the protocol has no sequence IDs or safe retry semantics.
5. The test deliberately destroys the current program and CPU register state.
   Back up anything needed and approve this operation explicitly.

## Commands

    python -m host.acceptance --out loopback.json
    python -m pip install pyserial
    python -m host.acceptance --port COM5 --allow-overwrite --out board.json
    python -m host.acceptance --port /dev/ttyUSB0 --allow-overwrite --cases 0 --out quick.json

Use a new report filename whose parent exists. The runner reserves the file
before opening the port. No port means an in-process model loopback, not a
physical device. Default seed 741852 and 128 random cases yield 4565 commands.
Cases=0 retains 1749 deterministic boundary and protocol commands.
The seed is a 32-bit unsigned integer; cases range 0..4096. Larger cases
increase runtime. No automatic port detection, flashing, retry or recovery.

## Workload and failure behavior

First verify PING, initialize and read back all 64 program words, reset the CPU
and read all registers. Test all 256 request opcodes, invalid parameters and
expected error statuses, boundary and seeded arithmetic (multiply, signed dot
and popcount), memory persistence across protocol reset, factorial, register
aliasing, branches, shifts and sampled instruction words. Compare exact
response status and 64-bit result. On success explicitly clear and read back
all 64 words and reset/read back all registers. On failure stop immediately:
do not retry and do not attempt cleanup over an ambiguous session. A failed
run can leave partially changed CPU/program state. Recover the board manually
before a new session. The existing ordinary SerialLink.call still poisons the
session on any nonzero status; expect_response permits only the explicitly
expected status/result pair and poisons on mismatch or malformed frame.

## Report

A JSON report distinguishes model_loopback from an explicit serial_session,
records plan and observed successful-prefix digests over serialized request
and response frames, completed count, first failure and expected/actual
response when available. Model timing is not hardware evidence. Per-group and
aggregate latency use host monotonic nanoseconds, min, nearest-rank p50/p95,
mean and max; transactions_per_second is the reciprocal of mean measured
round-trip latency, not sustained wall-clock throughput, CPU instruction rate
or internal clock. USB, host scheduling, UART and host protocol processing
contribute to the measurement. The report never attests bitstream identity or
electrical qualification. A port setup/close exception returns failure.
An interruption or filesystem failure can leave an incomplete report; never
treat a missing, truncated or unsuccessful report as acceptance.

## Verification

The default loopback workload ran locally with all 4565 commands matching;
expected and observed digest:
3aa6b26aee269d07d3ad129aa3b1a58ef14afa397af898365f2e0de06b399f40
Targeted tests: 87 passed (acceptance and transport/tool regression suites),
100% combined statement/branch coverage for the two changed modules.
Full available local checkout: 455 passed, 97% overall combined coverage.
The checkout was reconstructed from earlier tested source snapshots, not the
exact merged promotion revision; the new commit requires fresh full CI.
The workflow exercises the model runner and retains its JSON in the existing
hardware-verification artifact; Windows runs acceptance tests too. These
tests exercise stale bytes, wrong identity/status/result, timeout, CRC error,
partial writes, local validation, port failure and report overwrite protection.
No real serial hardware run has been performed.
