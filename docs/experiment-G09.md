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

## Repair 1 — exact compositional carry proof

Initial [run 46355332985](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46355332985)
proved 100/102 unique candidates in the wide track, with 16/18 cells
complete. Four of six routing cells completed. Both mixed-16 and mixed-64
timed out in both word and alternate SMT; route-mixed timed out in the
original word SMT on both boards. All other repository workflows passed.
Archived exact miters (artifacts 15347519324, 15347819123, 15348700996)
show the same carry-split identity inside multiplication:
a+b = (a XOR b)+2(a AND b) modulo 2^w.
No SAT counterexample was established.

The repair adds a narrow compositional proof backend. It parses ONLY
canonical generated Circuit Verilog, reconstructs validated fixed-width
SSA, and requires byte-identical regeneration of both modules AND the
complete original miter. Noncanonical or unsupported RTL is not admitted
by this backend. Normalize both DAGs in one interner, treating commutative
operators consistently and matching exact carry-split patterns using
canonical operand identities. Require at least one rewrite and identical
normalized roots. The original source, normalized DAG, rewrite sites and
full-width two-input SMT lemma (plus an incorrect shift-by-zero SAT
control) are retained and replay-checked. The equality proof is by
congruence of the typed pure operations, not a sampled test or a reduced
width proof. Trust boundary: the local SMT checker, canonical Circuit RTL
semantics and the new structural certificate checker; this is not an
independent solver certificate. SAT or tool errors are never bypassed.

The G09-only symbolic fallback is invoked only after original SMT timeout
or unknown. Try the compositional proof first, then existing alternate
SMT if it is inapplicable/inconclusive. Routed cells now use the same
fallback; earlier profiles retain their original behavior. A real pinned
tool preflight regenerates the exact three archived candidate hashes and
proves them with the new backend before routing. Tests attack mutated
carry terms, wrong shifts, changed outputs, signed-wire syntax and miter
tampering. All candidate banks, search budgets, workloads, widths,
routing seeds, proof timeout per stage and qualification rules stay fixed.
Failure remains failure. No performance claim until CI completes.

## Completed result (merged)

[Run 46356934341](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46356934341):
102/102 wide candidates proved; 18/18 wide cells and 6/6 routed cells
qualified, 27/27 G09 jobs, 15/15 repository workflows.
[Scoreboard](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46356934341/artifacts/15349702446)
SHA-256 9b0fcb4fc19ed5c8056c7a7dae4cc45dc1060563d69cd06151ee8c2d70eaac1d.
[Preflight](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46356934341/artifacts/15348880525)
proved all three exact formerly timed-out candidate hashes. The guarded
polynomial arm tied default Yosys in all six routed cells, lost two and
tied four versus Yosys RTL. No competitive superiority at that boundary.
Merge 85c433add9b77b6e85c84f3f24f63eb95cf99c78.
