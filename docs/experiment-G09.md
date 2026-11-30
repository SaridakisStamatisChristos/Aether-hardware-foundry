# G09 — wide symbolic generalization (preregistered)

G08 tested generated structures within 24 input bits. Its full result is
preserved. G09 holds algorithms fixed and separates mathematical proof
scalability from physical interface limits.

## Track A: proof scalability

Six fixed expression families (linear, bilinear, polynomial, Boolean, mixed,
irregular), each with four inputs, crossed with 16, 32, 64-bit words. 18
proof-only cells with 64, 128 and 256 total input bits, including exact
original, Yosys RTL word-level optimization and the existing four Aether
hybrid/polynomial arms. Guarded and unguarded banks are identical by design.
No timing-based candidate selection or FPGA performance ranking is implied
for this track. Report per-case proof method, wall time, all unique
candidates, optimizer resource use, missing and incomplete cells.

The existing full-input word-level Yosys/Z3 miter proof remains the first
backend. On timeout/unknown only, try an alternate exact QF_BV tactic
(simplify, solve-eqs, bit-blast, sat) on the SAME elaborated miter and
unconstrained state. A solver SAT or error never qualifies via fallback.
Both tactics must pass real positive and negative full-width controls.
The alternate tactic shares Yosys/Z3 trust roots, not an independent solver
or proof certificate. Original source, exported SMT, exact queries, logs,
tool identities and replayed results are retained. The 24-bit enumerator
is not used for these wide proof cells. Each solver stage bounded at 180s.
Unknown, timeout, malformed evidence and missing arms remain nonqualifying.

## Track B: 32-bit packed FPGA boundary

Three additional expressions, exactly 32 packed input bits, on both
iCEBreaker and Tang Nano 9K. Six routed cells use existing G05 pipeline and
word-level proof, no exhaustive fallback beyond 24 bits. Identical wrapper,
clock, registered latency, UART protocol, train/holdout vectors and replay.
New training seeds 673,691; holdout 719,743,769; vector seeds 22147/24317;
search seed 74119. Same 48 attempts, four candidates, guard and selection
policies. No tuning on holdout. Measure strict native Pareto comparison
against default and word-level Yosys, and existing Aether strategies.

Gate-level ABC arms are explicitly not compared in G09: their earlier
proof path required bounded exhaustive enumeration, and a scalable
gate-level proof/CEC flow is a separate unresolved task. No claim that
wide proof-only expressions fit existing board/UART interfaces, or that
the existing language supports arbitrary Verilog. No physical deployment,
new production defaults, or SOTA claim.

All 18 proof and six routing cells must be present and qualified for green.
Proof-only and routed scoreboards are separate; no conflating proof
success with performance. Prior G05–G08 experiments remain unchanged.
