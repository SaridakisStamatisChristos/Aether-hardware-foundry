# G08 — generated-corpus generalization (preregistered)

G07 is already merged. Freeze its eight arms, all generator rules, candidate
caps (4), attempt caps (48), selection guards and downstream tools. Do not
modify production algorithms or tune using G08 outcomes. This experiment
measures generalization, not improvement after seeing the test.

## Independent systematic sampling

A fixed SHA-256 counter-mode generator uses seed 7614023907. Six families
(linear, bilinear, polynomial, Boolean, mixed, irregular grammar) crossed with
four widths (4, 6, 8, 12) yield exactly 24 generated expressions, each with
24 packed input bits (6, 4, 3 or 2 inputs respectively). Every case is included
by construction, without selecting cases by structural cost, solver time,
FPGA fit, or benchmark outcome. The code and seed are frozen before routing.
All expressions are deliberately bounded, not a random sample from industrial
RTL. A single seed and four examples per family do not establish population
confidence; family and width are partially confounded with input count.
The manifest records exact expressions, source hashes and seeds.

48 device/case cells and 384 strategy combinations on iCEBreaker and Tang
Nano 9K. New routing train seeds 541,563; holdout 587,613,641; vector seeds
18217,20323; search seed 63149. Same wrapper, clock, latency, tools and
semantics. No previous workload reuse by exact expression/width; semantic
overlap may exist. G07 arms include hybrid, hybrid guard, polynomial, polynomial
guard, plus Yosys default/RTL and both ABC recipes.

## Proof and evaluation

Real-tool preflight uses one fixed width-eight generated case per family,
both ABC outputs, unique hybrid/polynomial candidates, positive/negative
controls. Each actual routed output still undergoes its own exact proof,
simulation, native routing/packing and evidence replay as in G07. Exhaustive
first for ABC; SMT first with exact bounded enumeration fallback for others.
No relaxation, timeout acceptance or dropping difficult workloads. Missing
or incomplete cells remain red.

Primary arm fixed as aether-poly-guard before results. Report every pairwise
comparison with wins/losses/equalities/tradeoffs/incomplete/missing, separately
by family, width and device, and paired board outcomes per expression.
No post-hoc winner selection. Raw externally emitted outputs, optimizer
cost, native resources and per-seed estimates remain available in artifacts.
Aggregate must account for all 48 cells. Retain all negative outcomes.
Historical G05–G07 evidence stays intact; G08 uses the existing profile
extension without altering the shared runner.

## Scope of generalization

This tests structure and width transfer within the existing single-output
unsigned modular expression language and 24-bit proof domain. It does NOT
establish support for arbitrary Verilog, multi-output circuits, large
datapaths, sequential logic, official EPFL benchmarks, other FPGA families,
ROVER, proprietary tools or measured power/throughput. Those require
separate interfaces and proof contracts. No SOTA claim.

## Completed result (merged)

[Run 46318173775](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46318173775):
51/51 jobs, 48/48 cells complete, 12/12 PR-head workflows green.
[Scoreboard](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46318173775/artifacts/15333757155)
SHA-256 210785dd19dd56ba49765b88ca327521c0c5b475dc17bdcf84ced08e886f5780.

| Polynomial guard versus | Wins | Losses | Equal | Tradeoffs |
|---|---:|---:|---:|---:|
| Yosys default | 9 | 1 | 37 | 1 |
| ABC resynthesis | 7 | 2 | 35 | 4 |

The Boolean stratum versus ABC resynthesis had 0 wins, 2 losses, 5 ties
and 1 tradeoff. The frozen algorithms transfer to new cases but show much
less advantage than on selected workloads. Preserve the negative evidence.
Merged at 3a0e7726a66d5ca9e6ce4cb5d500413bd0bb881d.
