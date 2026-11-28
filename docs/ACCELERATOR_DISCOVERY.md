# Automatic accelerator discovery — v1.3

## Problem contract

Discover standalone UART-controlled digital reduction accelerators for the same
exact typed kernel. The supported kernel families are dot products, sum of squares,
and fixed-coefficient FIR. The existing arithmetic contract (signed/unsigned,
fixed-point shift, output wrapping) is preserved. Device: Tang Nano 9K
GW1NR-LV9QN88PC6/I5, 27 MHz, onboard USB UART profile. No automatic programming.
The existing CPU images and fixed FIR target keep their original identities.

The enumeration is exhaustive **within the existing architecture bank**, not
across all possible circuit designs: folded lanes 1..length, full pipelined tree,
compact exact-width tree. UART input packing limits each port to 32 bits and
output to 64 bits, so at most 34 candidates. The workload and cycle budget,
seed count and worker count are bounded before execution.

## Run

    python -m host.discovery --kind fir --width 8 --length 3 --fraction 3 --coefficients 0 -7 8 --out build/fir-preview
    python -m host.discovery --kind dot --width 4 --length 2 --fraction 1 --out build/dot-routed --seeds 42 7 --execute

Use a fresh output directory and the pinned OSS CAD Suite described in the
board qualification guide. Preview emits candidate HDL, testbenches, modeled
results and planned builds, but no qualified Pareto choice. Execution first
checks identical ordered workloads, reset/flush behavior and the UART fixture
for every candidate, then uses the existing real Gowin mapping, routing,
timing and packing pipeline. All trials retain their source hashes, commands,
raw reports and bitstreams. Tested and routed sources must match. A valid
initial mapping is reused within its architecture across seeds; different
architectures run concurrently using bounded workers. The original board
target names and CPU comparison workflow remain unchanged.

## Objectives and gates

A candidate must pass all six RTL compile/simulation stages and qualify on
every requested routing seed before it enters the qualified Pareto set.
Minimize worst-case LUT4, DFF, MULT18X18, MULT36X36 and BSRAM counts,
latency cycles and initiation interval; maximize worst-case routed fmax.
Resource counters are kept separately because DSP BEL types are not
interchangeable. Missing counters invalidate the comparison rather than
assuming zero. The area choice is lexicographic in the specified objective
order (LUT4 first), with deterministic name tie-breaking, not a universal
best architecture. Any incomplete candidate prevents a global area choice
and causes a nonzero executed exit; successfully qualified candidates remain
visible in the partial Pareto frontier. Unexpected inconsistent evidence
raises an error with per-candidate artifacts retained.

Estimated core results per second use the fixed 27 MHz board clock and
modeled initiation interval; UART serial throughput and physical performance
are different quantities. Routed fmax is an internal tool estimate, not
a measured clock or proof of electrical timing closure. No power claim,
physical validation, universal superiority or novel architecture claim is made.

## Verification and first device workloads

Local reconstructed checkout: 467 passing Python tests, 98% combined
statement/branch coverage; discovery 99%, board 99%. The locally tested
board, discovery and test source blobs were matched against their GitHub
content hashes. The local checkout lacks the separate PR #4 test additions,
so full exact-branch regression remains a CI requirement. Mocked tools
exercise successful mapping reuse, actual source identity validation,
missing resources, simulation/route failure, budget bounds, preview and
Pareto trade-offs. Mocked results are not measurements. Local HDL tools
are unavailable.

CI runs two independent workloads with the pinned real toolchain:
signed 8-bit three-element FIR (coefficients 0,-7,8, fraction 3), and
signed 4-bit two-element dot product (fraction 1). The 5 + 4 candidate
architectures use seeds 42 and 7, 18 routed trials in total. Every candidate
must qualify and the executed discovery CLI must succeed. Existing hardware,
CPU physical exploration and board qualification gates remain mandatory.
No actual new routed accelerator results are claimed before CI completes.
