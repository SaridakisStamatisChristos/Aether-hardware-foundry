# Release evidence — 2026-11-28

Observed locally:
- Python pytest: 14 passed (including 2,000 randomized arithmetic triples, protocol corruption and fault cases).
- Demo: reference model factorial = 120.
- RTL stimulus generation: 23,684 deterministic command vectors, not executed against RTL yet.
- Python source compilation passes (MicroPython-specific imports not executed).

Not observed: HDL compilation, simulation, synthesis, FPGA fit or timing, physical UART, Pico runtime, hardware speed/power. Icarus Verilog and Yosys unavailable in release environment; package acquisition attempts did not provide them. The workflow and testbenches are provided but not executed. No remote CI result is asserted.

Review focus: arithmetic signedness and lane extremes, PC wrap, reserved bits, sticky faults, no invalid-command mutation, CRC and UART malformed packets, explicit reset semantics, serial transaction uncertainty. Limitations: model-derived vectors are not an independent proof of ISA correctness; physical signal integrity and asynchronous timing still need bench testing. Generic synthesis does not establish a fit on any FPGA. No coverage percentage or performance claim.

Acceptance gates for physical v1: both HDL benches pass; synthesis structural checks pass; target mapping and 27 MHz timing close; USB and Pico each pass demo and randomized accelerator comparisons; reset and corrupted/truncated frame recovery verified on hardware.

## v0.2 / v0.3 experimental continuation

Local observed evidence (Python 3.13): 116 pytest cases passed; production Python modules in `host,pico` achieved 481/481 statement coverage and 99% combined statement/branch coverage (five partial branches; Pico uses CPython mocks). All 65,536 possible instruction words disassemble and reassemble exactly, with software-model legality checked (5,378 legal encodings). Another 5,000 randomized expression evaluator cases compare against a separately written arithmetic oracle across widths 1, 8, 16, 32, 64. Factorial assembly halts at PC 6 after 19 steps, r1=120. Tested invalid programs, stale program clearing, full readback, bad states, lost responses after execution, and poisoned sessions. Original 23,684 RTL command vectors regenerated. Seven generated-circuit simulation fixtures are configured (1,792 vectors total), five with generic synthesis; these fixtures remain unexecuted. `make rtl` and `make synth` attempted and failed because iverilog and yosys are absent. Package acquisition attempt could not reach configured Debian repositories. No HDL pass, board fit or timing claim.

## v0.4 source preview

Observed locally: 181 Python tests passed (65 more than v0.2). Coverage: 693/694 statements, 99% combined branch/statement, with 6 partial branches. The optimizer's 38 named exhaustive fixtures passed; 600 independently generated expression DAGs across widths 1, 2, 8, 16, 32, 64 matched an independent modular-arithmetic evaluator on 38,400 input assignments. Tested IR rejection, port preservation, idempotence, noncommutative operators, modular overflow before shifts, missing tools, timeout, nonzero tool return, malformed/missing synthesis output, and fresh directory enforcement. Mocked external tool success tests validate pipeline orchestration only. The actual `--execute` demo returned nonzero with Icarus Verilog and Yosys unavailable; simulation was not run. The SAT miter and generic netlist analysis flow are implemented but real-tool execution remains unverified. No remote CI run or device benchmark is claimed.

## v0.5/v0.6 source preview

Observed locally on Python 3.13.5: 253 pytest cases passed (72 more than v0.4), 945/946 Python statements covered, 99% combined branch/statement coverage. New `host/architecture.py` has 100% combined coverage; `host/explore.py` 98% (two defensive branches unexercised). Across 24 kernel configurations (three kernel types, two signedness options, four vector lengths), 198 architecture candidates were independently scheduled and checked for 62,148 modeled clock cycles: 19,988 accepted, 19,238 completed, 750 reset-flushed. All completed results and cycle positions matched; no unresolved transactions. Additional exhaustive small-width arithmetic checks, maximum width/length tests, reset at every in-flight stage and busy-input tests passed. The original 23,684 RTL command vectors were regenerated; reference factorial remains 120.

Actual `--execute` attempt for all nine 8-lane dot candidates: Icarus and Yosys unavailable, simulation not run, process exited 1. No synthesized netlist or physical benchmark is asserted for these kernels. CI workflow now includes `make explore` with four fixtures; no remote CI run is claimed. Generated modules are standalone, not integrated into the CPU or Pico protocol. Architecture tradeoffs are structural, not target-mapped.
