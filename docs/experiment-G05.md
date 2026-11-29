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

## Repair 1 — exact finite-domain proof of gate-level candidates

Initial [run 46277685681](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46277685681)
observed all 24 cells, with 16 fully qualified and eight incomplete.
The four multiplier-heavy ABC outputs (rectangle, near-rectangle,
difference, shared-factor) timed out in SMT on both boards. ABC optimization
itself succeeded. No counterexample was established. Preserve the
[initial scoreboard](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46277685681/artifacts/15316989331).
Do not count incomplete ABC arms as Aether wins.

The repair keeps the exact input RTL, optimizers, workload and routing
policies. Only inconclusive SMT outcomes (timeout or unknown) on domains
of at most 24 input bits may use a second exact proof backend. SAT and tool
errors are never overridden. Yosys elaborates the unchanged miter to a
combinational Boolean netlist. A separately implemented evaluator checks
every one of the 2^n assignments, 64 at a time, using exact Boolean gate
semantics. The 24-bit cases require 16,777,216 assignments. No random
sampling, input assumptions, or reduced widths. The gate checker rejects
unsupported cells, state, X/Z, ambiguous drivers, undriven nets and cycles.
Its generated C++ source, compiler identity, binary, netlist, exact miter
and result are preserved and checked during read-only replay. A successful
proof is labeled all-input-enumeration, not a successful SMT query.

The first fallback in each cell runs positive and deliberately incorrect
full-width RTL controls. Unit tests cover the admitted primitive truth
tables, reject invalid netlists, and require detection of a discrepancy
only at the final assignment in the full 24-bit domain. Proof fallback
is bounded by the existing per-stage 180-second timeout. If the second
backend cannot finish, the cell remains incomplete and CI remains red.
The additional proof work is outside optimizer-only wall/CPU/RSS metrics.
This is exhaustive finite-domain equivalence, not a claim that the initial
Z3 solver completed. Neither benchmark candidates nor held-out seeds change.

## Repair 2 — execute the generated checker in its actual directory

Run [46279503446](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46279503446)
passed the contract tests and 16 routed cells; eight cells aborted at the
exhaustive negative control. The preserved
[rectangle archive](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46279503446/artifacts/15317478137)
records successful Yosys export and C++ compilation, but enumerate.status
was unavailable. The shared board.stage uses shutil.which('./check') in
the caller directory before changing cwd. The generated checker lives in
the proof directory. This was an execution defect, not an equivalence
failure or an incorrect negative-control design.

Repair: execute the compiled regular executable directly with subprocess
cwd=proof directory, recording exit status, timeout and exact transcript.
No PATH lookup for local binaries. Reject missing/non-executable/symlinked
binaries, preserve the existing strict proof replay and all-input semantics.
Recompiled the archived negative-control C++ locally and reproduced
shutil.which returning None outside its directory; direct invocation
returned 1 with FAIL mismatch at 0. Unit tests now exercise the same actual
launcher for both positive and negative all-input controls instead of a
separate subprocess path. A new pinned-tool preflight runs the four exact
ABC output proofs and both real RTL controls before any route job starts,
so checker integration failures cannot waste a full routing campaign.
No workloads, optimization strategies, candidate caps, proof acceptance
rules or routing seeds have changed.

## Completed result (merged)

Verified head 1df703c87a0320b24c1095bc053011e23a4f435d:
[run 46289304976](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46289304976),
27/27 jobs, all 24 cells complete, 12/12 repository workflows successful.
[Scoreboard](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46289304976/artifacts/15321554052)
SHA-256 72ebcab51eaf97281a4246b20987332a1b889e0dc080527b66f28389ce63e82a.
[Proof preflight](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46289304976/artifacts/15321765215).

| Hybrid versus | Wins | Losses | Equal | Tradeoffs |
|---|---:|---:|---:|---:|
| Yosys default | 17 | 0 | 7 | 0 |
| Yosys RTL | 17 | 0 | 7 | 0 |
| Berkeley ABC | 13 | 1 | 8 | 2 |
| Aether BFS | 2 | 0 | 22 | 0 |

All comparisons are selected held-out native Pareto outcomes, not measured
throughput or a SOTA claim. External emitted outputs are separately reported.
G05 is merged in fb3b6f97a43cd7d926e5ca99cf4cf98252ddd46c;
hybrid remains experimental, not a production default.
