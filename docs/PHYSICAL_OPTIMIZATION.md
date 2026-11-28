# Physical resource optimization — v1.1 milestone 1

Baseline commit 39e0130, Tang Nano 9K qualification run 46141264629:
CPU 5895 LUT4, 1555 DFF, 30.3168 MHz; FIR 607 LUT4, 385 DFF, 66.7690 MHz.
These are digital routed measurements, not physical board measurements.

## Candidate

The optional cpu-compact target shares the instruction-fetch and program-readback
port: only one of these is observable during any single command. Instead of
resetting the 1024 data bits on physical reset, it resets a 64-bit validity
bitmap and masks uninitialized words to zero. Protocol RESET retains memory;
invalid loads do not set validity; physical reset has priority over writes.
The AHL-16 ISA, arithmetic, request/response timing and UART protocol are unchanged
by design. The original CPU remains the default. The alternative is compiled
with AHL_COMPACT_CPU and this selection is included in source hashes.
No area savings or higher fmax are claimed until measured.

## Run

    python -m host.board --target cpu-compact --out build/compact --execute
    python -m host.physical_explore --out build/compare --seeds 42 7 101 --execute

Use the same pinned OSS CAD Suite as the board qualification workflow. Without
--execute the tools only emit inputs and a report. A sweep accepts 1–16 distinct
seeds; each target uses the same seeds, board, clock requirement and toolchain.
Each trial must pass mapping, routing, timing and bitstream generation. The
summary records each report, bitstream hash, stages and actual measurements.
Candidates must qualify on every declared seed before entering the Pareto set.
A complete comparison is mandatory for an area choice and successful executed
CLI exit. Objective: minimize worst-case LUT4 and DFF counts and maximize
worst-case routed fmax. Area choice breaks ties by DFF then fmax, then target.
No automatic promotion. An incomplete sweep retains failed trial evidence and
cannot recommend an area winner. Tool invocations are bounded individually.

## Verification

Make rtl now runs both CPU variants on the existing full command vectors and
UART fixture plus a dedicated memory-lifecycle fixture (64 addresses, consecutive
requests, protocol reset, physical reset, reset/write priority, invalid loads,
PC wrap and alternate fetch/readback). Tests of the exploration runner use
controlled outputs; they do not represent measured device results.

Local available suite: 393 passing Python tests, 97% combined statement/branch
coverage, 100% combined coverage for the exploration module. The local checkout
does not include the ten DSP-placeholder regression tests from PR #2, which
remain present in the remote branch. Icarus/Yosys/nextpnr are unavailable locally;
the expanded HDL and physical comparison must execute in CI. The original
qualification jobs and 27 MHz constraint remain mandatory. Physical hardware
bring-up is still pending. The 50% LUT4 utilization objective is a research goal,
not a waived acceptance gate.
