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
