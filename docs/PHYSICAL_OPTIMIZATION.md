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

## Timing repair — milestone 2

The initial compact candidate is retained as cpu-compact, not silently rewritten.
Measured evidence from run 46142989196 (artifact 15262647187):

| Seed | Reference CPU fmax (MHz) | Compact CPU fmax (MHz) |
|---|---:|---:|
| 42 | 30.3168 | 27.0153 |
| 7 | 29.0740 | 26.03 (fail) |
| 101 | 31.2783 | 26.12 (fail) |

The qualified compact seed used 4042 LUT4 and 583 DFF (versus 5895 and 1555
for the reference). The critical path on each compact seed originated from
the command-op register, passed through the program-memory selection/read
logic, and ended at a CPU register write. Delays were approximately 37.02,
38.42 and 38.29 ns; routing accounted for 25.34, 26.80 and 27.34 ns.
The 27 MHz constraint is unchanged.

### Repaired candidate

cpu-pipelined uses a four-stage serialized transaction: accept and latch
command/address, synchronous single-port RAM fetch and accelerator
multiplication, register operand read and dot-product summation, then
execute/writeback and response. The one-word-per-command ISA and UART
request/response format are preserved. Internal response latency increases
from one to four clock cycles including acceptance; callers must observe
busy/valid rather than assume a one-cycle engine. No request is queued while
busy. Physical reset aborts in-flight commands and invalidates memory; the
protocol RESET command preserves loaded words. Invalid writes cannot set
validity. Existing single-cycle reference and compact RTL remain supported.

### Comparison workflow

    python -m host.physical_explore --out build/pipeline --execute
    python -m host.physical_explore --out build/legacy --candidate cpu-compact --execute

The default candidate is now cpu-pipelined. All original seeds (42, 7, 101)
remain required. The initial mapping for each architecture is reused within
the same toolchain invocation only, after validating source identity, map
command, top-level port contract and SHA-256. A successful map can be reused
even after its routing fails. A failed map cannot be reused. No persistent
cross-toolchain cache is claimed. After the first complete trial, remaining
seeds execute concurrently (bounded to two workers by default). CI runs the
two architectures in parallel; the independent compare job downloads all
trial artifacts and validates their source manifests against its checkout,
mapped netlist hashes, reuse provenance, timing data and bitstream hashes.
Every seed must still qualify; failed or missing evidence makes CI fail.
Duplicate push/PR exploration on feature branches is avoided.

### Verification status

Local Python suite: 423 tests passed, including the ten prior DSP-placeholder
regressions; 97% overall combined statement/branch coverage, 99% for board
and physical_explore modules. The 66 targeted board/exploration tests include
tampered map/source/bitstream/timing evidence, incomplete sweeps and cache
identity mismatch. Controlled tool fixtures verify exactly two syntheses,
six routes and six pack operations for a successful two-by-three sweep.
The new pipeline has the existing full RTL vector suite, UART regression,
memory lifecycle and reset-at-each-stage/busy-request tests configured.
Four additional curated pipeline mutants extend the existing four-mutant
gate. Actual Icarus/Yosys/nextpnr executions remain pending in CI; the local
environment lacks those tools. No comparative area/timing improvement is
claimed for the repaired candidate until all real trials complete.

## Milestone 3 — promotion

Run 46144322484, head 7f6c27c, passed all six map/route/pack trials and the
artifact revalidation job. Reference CPU fmax at seeds 42/7/101 was
30.3168106 / 29.0739937 / 31.2783451 MHz; pipelined CPU fmax was
44.7187195 / 42.9516373 / 45.4318314 MHz. Worst-case LUT4: 5895 vs 2279;
DFF: 1555 vs 895. The pipelined CPU was the sole Pareto candidate.

The board CLI now defaults to cpu-pipelined; explicit cpu, cpu-compact and
cpu-pipelined names remain stable. The FPGA qualification job exercises the
omitted-target CLI path; physical exploration retains the reference comparator
and identical seeds. The pipeline RTL vector fixture now checks each response
against the reference RTL as well as the Python model, respecting each engine's
latency. The new promotion commit requires fresh CI. No automatic programming,
physical readiness claim or external SOTA claim is made. Clock fmax is not
instruction throughput: the pipeline accepts and completes a command in four
clock cycles including acceptance.
