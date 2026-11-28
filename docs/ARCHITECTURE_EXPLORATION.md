# Reduction-kernel compiler (v0.5/v0.6)

## Problem and scope

Generate standalone synchronous SystemVerilog accelerators for a bounded reduction-kernel language: dot product, sum of squares, and fixed-coefficient FIR **window** evaluation (the caller supplies the full window; there is no internal sample-history buffer). The original expression compiler and AHL-16/Pico command protocol remain unchanged. These new accelerators are standalone modules; they are not yet wired into that command protocol. No arbitrary Python, dynamic loops, or general HLS are supported.

## Numerical contract

- `width`: 1–32 bits per operand; `length`: 1–64 lanes; signed two's-complement or unsigned.
- `fraction`: 0 through width-1. Inputs and FIR coefficients represent scaled integers with this number of fractional bits. FIR coefficients are passed as signed or unsigned scaled integers, not decimal literals.
- Lane 0 is the least significant `width` bits of each packed input. Dot products have ports `in_a`, `in_b`; the other kernels have only `in_a`.
- Each product is computed at exactly twice the operand width, then extended into an accumulator of `2*width + ceil(log2(length))` bits. For unsigned operands, the sum is strictly below `length * 2^(2*width)`; for signed operands its magnitude is bounded by `length * 2^(2*width-2)`. The accumulator is sufficient for either regime, including intermediate partial sums.
- Right shift by `fraction` returns the original fixed-point scale. Negative signed results round toward negative infinity. Optional output width truncates the low bits modulo 2^output_width; no saturation or round-to-nearest. Default result width is the accumulator width. Raw output is a bit pattern, not a decoded Python signed integer.

## Interface and architecture contracts

The clock has rising-edge state updates, synchronous active-high `rst` (overrides acceptance and cancels all in-flight operations). Accept exactly when `in_valid && in_ready && !rst` at a rising edge. `out_valid` is a one-cycle result strobe (may be asserted on consecutive edges). Consumer must always accept results: **no output backpressure**. `result` retains the last valid result until reset or a new completion. Reset sets `result=0`, `out_valid=0` and clears in-flight valid state. Do not treat ready during asserted reset as acceptance.

Let N be vector length, L the number of multiplier lanes, G=ceil(N/L). Latency is measured as the difference between acceptance edge index and completion edge index. II (initiation interval) is the minimum edge spacing of accepted inputs when continuously offered.

| Architecture | Nominal product slots | Latency | II |
|---|---:|---:|---:|
| folded_L | L | G | G+1 |
| tree_N | N | ceil(log2(N))+1 | 1 |

Folded: capture full input, share L multipliers across G groups via combinational muxes, reduce each chunk with a balanced tree, accumulate, then shift/truncate. A partial final group is zero padded. No simultaneous completion and acceptance; ready returns after completion. Tree: register all products, reduce in registered pairwise stages (odd leftovers pass through), then register final shifted result. Back-to-back inputs are supported. Both families implement identical numerical semantics; no physical clock period is guaranteed.

## Exploration and evidence

```sh
python -m host.explore --kind dot --width 8 --length 8 --fraction 3 --out build/dot
python -m host.explore --kind fir --width 8 --length 3 --fraction 4 --coefficients -128 16 127 --output-width 12 --out build/fir
python -m host.explore --kind squares --unsigned --width 8 --length 5 --out build/squares-eda --execute
make explore
```

Each fresh output directory contains one subdirectory per candidate, independent `kernel.sv`, a self-checking clocked `tb_kernel.sv`, source SHA-256 hashes, and a report. `--execute` invokes Icarus and Yosys; unavailable/failed/timeout stages remain explicit and produce nonzero exit status. Generic synthesized cell counts are not FPGA LUTs, DSP mapping, timing, power, or speed. The structural Pareto front minimizes multiplier slots, adder slots, nominal register bits, latency and II. It does not account for mux area, reset routing, carry implementation, constant folding by the synthesizer, device-specific DSP blocks or achieved Fmax. `structural_choices` breaks ties by nominal registers, multiplier slots then name. This is not a board-level optimum. Exploration is limited to 200,000 candidate-cycles per invocation to bound generated source size.

The independent cycle scheduler checks acceptance and completion edge positions, result retention and reset cancellation against a stage-level software model. Arithmetic reference uses exact Python integers; additional exhaustive tests use independently written integer arithmetic and floor division. Testbenches check expected ready, valid and result after each rising edge. A generated testbench is not an executed HDL test. `evidence/explore-demo/report.json` records actual tool availability for the 8-lane example.

Next gates: run Icarus and Yosys on all fixtures, add formal sequential equivalence or induction, add physical target mapping/timing, then connect generated accelerators to the Pico transport using a versioned burst protocol. General loop scheduling and algorithm compilation remain future work.
