# G05 — competitive FPGA benchmark (preregistered)

## Scope and comparison contract

Compare actual open-source optimizers on the same initial unsigned fixed-width
expression and the same one-cycle registered UART wrapper, target, clock,
toolchain, vectors and route seeds. Do not compare unrelated ASIC area numbers
or claim SOTA. G03/G04 are prior calibration, not evidence for this campaign.

Five arms:

1. Yosys default target synthesis (the unchanged original RTL, not deliberately
   pessimized).
2. Yosys independent word-level RTL passes: opt -full, wreduce, share -aggressive,
   opt -full; emit Verilog and use the same target backend.
3. Berkeley ABC generic logic optimizer through Yosys: generic synth -noabc,
   abc -g simple, emit Verilog, then the same target backend. This is a genuine
   ABC optimization flow, not a separate proprietary optimizer; lowering to
   gates can inhibit hard DSP inference. Preserve and report that tradeoff.
4. Existing Aether BFS (48 mutation attempts, up to four total RTL candidates
   including original; optimized incumbent is included if distinct).
5. Experimental Aether hybrid (direct G04 factorization first, remaining BFS;
   at most 48 counted attempts including up to 12 direct inspections, four
   total candidates including original; no production integration).

All arms use the default board mapping backend, including its ABC/ABC9 use
as implemented in the pinned Yosys version. No claim that ABC9 is independent
of default Yosys. The two external preoptimization flows actually execute
independent Yosys/ABC algorithms; they are not Aether simulations.
Exact commands and generated RTL are retained. External arms evaluate their
original and emitted candidate; all arms use the same training-only rule
to select a design that dominates the original, otherwise retain original.
Also route and report each externally emitted output irrespective of training
selection; no post-holdout fallback or winner reselection. Compare selected
outputs directly, and retain every raw measurement and rejection.

## Frozen workloads

12 original, small, fixed-width arithmetic/bitwise expressions x two supported
FPGA families (24 cells). The case table in experiments/g05_competitive.py
is normative. Includes constant products, dot product, complete/incomplete
rectangles, shared factor, polynomial, subtraction, adder tree, bitwise,
mixed, shift and single-multiply controls. These are a deliberately varied
small supported-domain corpus, NOT official EPFL instances or a random
representative sample. Widths 6 or 8, <=32 packed input bits, modulo 2^w.
Both calibration-like and fresh structures included; no claim of broad
generalization from this dataset.

Train routing seeds 97,127; held-out seeds 223,251,277. Disjoint vector seeds
7517,8923 and distinct vectors. Search seed 31139. Maximum four candidates per
Aether arm; at most 48 counted search operations, at most eight training and
three selected holdout route records (11) per arm; external arms have fewer
candidates, and their additional emitted-output holdout may consume three
more records. Deduplicate identical RTL by SHA256 across arms, charge logical
routes per arm and report unique actual records separately. Route budgets are
not equal actual CPU time. Each external optimization process and proof
solver gets 180 seconds; board stages use the same timeout. No adaptive
workload/seed/candidate selection based on held-out results.

## Verification and metrics

Exact original and emitted Verilog in all-input SMT miter, using the
previously verified G04 word-level Yosys/Z3 path. Every cell runs a real
wrong-output (+1 modulo width) SAT negative control. UNSAT required before
routing; SAT, timeout, unknown and failed tools cannot qualify. Actual UART
functional and protocol simulation, mapped/routed/packed artifact replay,
native resource counts and timing estimates, same registered latency and
same wrapper identity across all candidates. Do not use any experimental
bitstream for physical deployment.

Record per-seed Fmax, native resources, minimum held-out Fmax, maximum native
resource use, route trial counts, optimizer process wall/CPU/peak RSS
(GNU time, single invocation including startup; process-level RSS not summed
whole-tree memory). Separate optimizer runtime from proof/routing wall time;
shared routing cost cannot be assigned uniquely to an arm. No claim of
statistically stable timing or memory dominance from one invocation.
Do not sum incomparable FPGA resource units. Win/loss requires componentwise
native Pareto dominance including timing; equality and tradeoffs retained.
A failed candidate makes its bank incomplete instead of silently removing it.
Report missing cells and qualification failures explicitly; aggregate fails
if any required cell is absent/incomplete. Negative performance outcomes are
valid successful research.

## External coverage gaps

* ROVER: Coward, Drane, Constantinides, *ROVER: RTL Optimization via Verified
  E-Graph Rewriting*, https://arxiv.org/abs/2406.12421. A close RTL research
  comparator; not open-source according to
  https://borowiecki.dev/pdf/2602.16707. No runnable authenticated distribution
  obtained, so no claimed ROVER run or numerical ranking.
* EPFL: https://github.com/lsils/benchmarks. Original circuits include widths,
  multi-output and operations outside the current expression compiler.
  No claim of EPFL suite compliance. A common-interface adapter and explicit
  equivalence against official source are required before such a comparison.
* Vendor tools require compatible installed licensed flows and are not run.
  No external optimizer beyond the actual open-source Yosys/ABC flows is
  implied.

Pinned OSS CAD Suite archive and checksum identical to G04. Raw evidence per
cell and a complete/missing scoreboard are retained. This is an experiment
only, no modification of existing production algorithms or verification
gates, no physical measurements and no global SOTA claim.
