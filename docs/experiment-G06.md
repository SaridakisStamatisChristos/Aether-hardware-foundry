# G06 — fresh competitive generalization and alternative ABC recipe

## Predeclared scope

After successful merged G05, test whether the same two Aether search policies
generalize to 16 different expressions with widths 4, 6, 8 and 12, across both
qualified FPGA families. This is a fixed, deliberately varied fresh synthetic
corpus, not random representative hardware or official EPFL. G05 is prior
evidence, not included in G06 scores. Cases include full/partial bipartite
factorization, cubic and quadratic polynomials, cancellation, subtraction,
constant multipliers, Boolean distributivity, mixed arithmetic, and controls.
The normative expressions and widths are in experiments/g06_competitive.py.
All cases have at most 24 packed input bits; arithmetic is unsigned modulo 2^w.

Six strategies: G05's five unchanged methods plus an alternative ABC
resynthesis recipe (balance/rewrite/refactor, including zero-cost rewrites,
then generic gate mapping). See the actual ABC script in the profile.
This is extra optimization effort, not a guarantee of higher quality or an
independent FPGA backend. Both ABC outputs are measured even when rejected
by training. The shared Yosys target-specific mapping pipeline is unchanged.
The script uses the documented Yosys ABC custom-script option:
https://yosyshq.readthedocs.io/projects/yosys/en/stable/cmd/index_passes_techmap.html.

No Aether production algorithm change. Existing BFS and G04 hybrid keep the
same maximum 48 counted attempts and four candidates including original.
Only new inputs, routing/vector/search seeds and additional comparator.
Training: 307,331; holdout: 353,379,401. Vector seeds 10103/12007.
Search seed 41141. Candidate bank and training-only Pareto selection as G05.
32 cells, 192 strategy/case/device combinations, not a claim of 192 unique
routes. Identical RTL candidates are shared; report actual and logical cost.
Different candidate counts and optimizer runtimes remain explicitly unequal.
No selection based on holdout. No failed arm counted as an opponent loss.

## Exact verification

G05 verified the all-input bit-parallel checker on 24-bit domains. In G06,
preregister exact exhaustive-first proof for the two gate-level ABC emitted
outputs, rather than spending 180 seconds on known-hard SMT encodings.
Every admitted output must pass an actual proof of the exact source miter.
Word-level SMT remains first for all other outputs, with bounded exhaustive
fallback only for timeout/unknown; SAT and solver errors remain disqualifying.
The preflight verifies both ABC recipes on full 24-bit factor-3x3,
constant-pair and factor-sub inputs and positive/negative controls before
routing. Preserve source, script hashes, executable identities, proof
artifacts and raw reports. No change to G05's default profile or proof
routing. The shared runner is explicitly parameterized rather than duplicating
the pipeline or changing process-global configuration. G05 historical exact
head and archives remain unchanged. Unit tests check both profiles.

## Evidence contract

Same wrapper bytes, board, clock, UART tests, independent held-out routing
seeds, exact mapped/routed/packed artifact checks, native Pareto comparison,
raw externally emitted outputs, optimizer-only wall/CPU/RSS. No physical
throughput, power, global SOTA or broad generalization claim. ROVER, official
EPFL and vendor tools remain unexecuted. Any incomplete or absent cell makes
the aggregate red, not an automatic win. Retain all negative outcomes.

## Completed result (merged)

Exact head 181aa3e2cad40e48d01d0bf511984974a1e41ee4,
[run 46294464985](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46294464985):
35/35 jobs, 32/32 cells, 894 unique route records, 13/13 repository workflows.
[Scoreboard](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46294464985/artifacts/15324421691)
SHA256 08dca1067c60d820a7962a2a667ac50bb8ccc7814a1759b9b7844d7ae22de919.

| Hybrid versus | Wins | Losses | Equal | Tradeoffs |
|---|---:|---:|---:|---:|
| Yosys default | 13 | 1 | 14 | 4 |
| Yosys RTL | 13 | 2 | 14 | 3 |
| Berkeley ABC | 13 | 0 | 14 | 5 |
| ABC resynthesis | 12 | 1 | 14 | 5 |
| Aether BFS | 3 | 0 | 29 | 0 |

Merged in 7713dd78bcd684ff096c38cb15c5cf742c2c988f. Retain the timing
losses and resource tradeoffs; no production promotion.
