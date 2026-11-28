# Experiment G01 — v3.0 cross-family generalization

## Preregistered question

Can the unchanged v3.0 laboratory qualify research on new routing seeds,
choose full hardware, mixed and software-only placements, and reject
a mathematically correct design that exceeds its resource budget?

This is a held-out demonstration relative to the original v3.0 example,
not a statistically representative sample of all expressions or boards.
All configurations, thresholds and seeds are fixed before execution.
The original nine verification workflows remain unchanged.

## Protocol

- Root FIR portable campaign on Gowin Tang Nano 9K and Lattice iCEBreaker.
  Training seeds 13 and 29; holdout seed 113. Require normalized timing
  ratio at least 1.0 and complete digital qualification.
- Four expression workloads, unsigned width 8. The multiplication
  scenarios deliberately use 3 ms per software multiply; those assumptions
  are not measured CPU timings.
- Full hardware: a*13+b*13, Gowin, 16 packed input bits, 2000 LUT4 cap.
- Mixed: (a*b+a*c) XOR (d+3), iCEBreaker, 24-bit packing constraint excludes
  the full 32-bit expression. 1000 logic-cell cap.
- Resource rejection: a*11+b*3, iCEBreaker, one logic-cell cap. Require the
  actual partition qualification to reject resource fit, not a simulator
  error or a fabricated resource claim.
- Cheap control: (a XOR b)+(a AND b), iCEBreaker, 10 ns per software op.
  Must choose CPU-only; no route calls are necessary.
- Qualified full/mixed workloads may admit separate full-expression
  evolution searches on disjoint train/holdout seed pools. An evolution
  verdict of no confirmed improvement is valid.
- Global charge cap 48; maximum 10 experiments. Two-attempt reservations
  are enforced by the unchanged laboratory. No deliberate interruption
  in this experiment; the earlier crash-recovery qualification is preserved.

The exact JSON and the runner are in examples/laboratory-generalization.json
and experiments/generalization.py. A same-workload cost sweep (no FPGA
tools) compares the partition decision against an independently calculated
two-multiply/one-add crossover at eight declared multiplication costs.
All routed evidence is retained and the entire laboratory is replayed.

## Outcomes

Pre-execution: pending. No new improvement, physical acceleration, or
generalization claim is made until the run completes. Failed qualification
or a stop before the intended frontier is a negative observation; retain
artifacts and do not retune this experiment to make it pass. A separate
success criterion requires both positive placement demonstrations, the
resource rejection and cheap control. Evolutionary improvement is not
required. Resource and Fmax metrics are board-native digital estimates.

Run from repository root with the pinned OSS CAD Suite environment:

    python3 -m experiments.generalization

Artifacts: build/generalization-experiment/ (summary.json, complete sealed
lab history, ledger, preregistered cost plans). The dedicated CI workflow
also uploads them after a failure when available.
