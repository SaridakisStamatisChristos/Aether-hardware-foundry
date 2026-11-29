# G04 — direct algebraic factorization, not more infrastructure

## G03 conclusion (frozen prior evidence)

Exact head 85465945df379a4cc575f2639b9fa42553ee350a,
[CI run 46241631634](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46241631634):
all 12 workflow runs passed. Both strategies retained the same effective
design on all four cases. Existing BFS consumed 44 logical routes, best-first
46; 54 unique actual route records across the four cases. Both performed
48 mutation attempts per case. No basis to replace the production frontier.

| Case | Baseline logic / min Fmax MHz | Effective result | Verdict |
|---|---:|---:|---|
| Gowin known | 595 LUT4 / 73.030014 | 552 LUT4 / 84.238899 | both confirmed; 2 -> 0 MULT9X9 |
| iCE40 known | 755 LC / 35.978989 | 686 LC / 36.064629 | both confirmed |
| Gowin fresh | 621 LUT4 / 70.392792 | unchanged | both negative |
| iCE40 fresh | 779 LC / 36.413956 | unchanged | both negative |

The rejected iCE40 best-first candidate had 696 LC and 36.099781 MHz on
holdout. Its logic reduction did not compensate for the timing regression
under the predeclared strict Pareto contract. Preserve this negative evidence.
Raw archives: [ice-fresh](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46241631634/artifacts/15303682598),
[ice-known](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46241631634/artifacts/15302940347),
[gowin-known](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46241631634/artifacts/15301763690),
[gowin-fresh](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46241631634/artifacts/15301099777).

## G04 hypothesis and protocol (preregistered)

A direct, narrowly applicable algebraic rewrite can avoid searching many
intermediate reassociations. In the ring Z/(2^w), recognize a sum of products
whose operand-pair graph is complete simple bipartite. Distributivity gives

    sum_{i in L, j in R} x_i*y_j = (sum_{i in L} x_i)*(sum_{j in R} y_j).

This replaces m*n syntactic product occurrences by one multiplication and
m+n-2 additions in the factored expression. DAG sharing can change actual
operator counts. It does NOT prove a resource or timing improvement.
The rewrite treats operand nodes as opaque ring elements. It rejects
duplicate edges, self-loops, disconnected or incomplete bipartite graphs,
nonproduct summands, more than 16 expanded terms, and one-sided stars.
Flatten addition by occurrence, not by set of node IDs; do not cross
subtraction, XOR or other operators. No general polynomial optimizer claim.

Two new deliberately structured stress cases, not a random workload sample:

* iCE40 full, w=6, 24 packed bits: a*b+d*c+a*c+d*b.
* Gowin mixed, w=6, 30 packed bits:
  (a*b+d*c+a*c+d*b+a*e+d*e)^(f+5).

Compare the unchanged v3.1 BFS with a direct one-step rectangle bank.
Both have a 48-attempt maximum, four candidates including the incumbent,
and at most 12 logical route requests (two training seeds 61,83;
two holdout seeds 181,211). Direct counts each inspected addition site;
BFS counts mutation applications; these are not equivalent CPU-time units.
Report actual attempts, candidate counts and route charges, do not claim
runtime speedup from counts. Use fixed wrapper identity, exact same
production digital pipeline, new vector/search seeds, freeze the selected
candidate before holdout, enforce strict native Pareto dominance and
unchanged resource ceiling. Baseline is ordinary optimized-IR synthesis.
Independent SAT for cone and full workload, software and UART checks,
and artifact replay are required. No retuning/fallback on holdout.
Shared designs are routed once, logically charged to each arm.

This experiment tests a narrow algebraic mechanism, not broad superiority.
There is no production integration or new runtime architecture. Negative
results are valid. No physical deployment, no SOTA claim.

## Proof repair after initial execution

Initial run [46258139065](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46258139065)
passed exhaustive contracts and the first four candidates on each family.
Both exact direct-factor miters (cone and composition) exhausted the
600-second MiniSAT timeout, with no counterexample. Preserve the partial
archives [iCE40](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46258139065/artifacts/15309647286)
and [Gowin](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46258139065/artifacts/15309327989).
This is a proof backend limitation, not an accepted equivalence result.

Repair only the experiment's proof backend for rectangle-derived candidates.
The exact original cone and full-composition Verilog miters are independently
elaborated by Yosys (flatten, opt, check -assert, write_smt2 -wires).
The resulting bit-vector formula is given to Z3 with sum-of-monomials
simplification and SMT solving. Assert mismatch on an arbitrary state;
require the literal UNSAT result. No input assumptions, sampling, reduced
width, or substitution of an algebraic sketch for a proof. SAT, unknown,
timeout and tool failure remain nonqualifying. The ordinary BFS candidates
retain the original MiniSAT path. Preserve the elaborated SMT, exact query,
solver logs, solver binary hash/version, original miter hash and check them
on read-only replay. Negative controls add one to the replacement output
and require SAT for both exact full-width miter forms before routing.
No search policy, candidate, workload, route budget, seed, resource
ceiling or Pareto rule changes. No production code changes. This is a
different trusted formal checker for the same all-input obligation; not a
claim that the original MiniSAT run succeeded.
