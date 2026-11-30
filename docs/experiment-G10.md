# G10 — generalized equality saturation (preregistered)

## Problem and experimental contract

Single-output homogeneous unsigned fixed-width expressions over the existing
validated SSA grammar. Arithmetic wraps modulo 2^w; Boolean operations are
pointwise and shifts have their existing fixed-width semantics. No changes
to production algorithms. No novelty or universal performance claim.

New experimental e-graph: hash-consed typed e-nodes, union-find, canonical
commutative operands, congruence closure to a fixed point after each merge,
bounded pattern matching with repeated-variable equality, and extraction
of finite acyclic witnesses. Classes represent equality, not merely
similar cost. Arithmetic cancellation, distributivity, factoring,
reassociation and carry-split share the same engine with Boolean absorption,
complements, De Morgan, XOR factoring and distributivity. No unsafe
division, signed assumptions, or arithmetic right-shift identities.
The rewrite set is fixed before measurements.

Bound: 48 nontrivial rewrite instantiations (including a failed insertion),
1024 stored e-nodes, 100000 match operations, 12 passes. Rebuild uses
repeated linear scans until congruence closes; each nonfinal scan reduces
the number of classes. Matching is work-capped, not claimed polynomial in
unbounded patterns. Extraction uses bounded relaxation with positive
finite tree sizes, at most 1024 tree nodes, depth 64, and three deterministic
objectives (estimated area, depth, tree size). Extracted trees are lowered
with CSE into validated <=256-node SSA, not a globally optimal DAG extractor.
Retain baseline plus up to three distinct extracted candidates. Same 4
candidate cap and 48 counted attempts as prior Aether arms; counts measure
different operations and do not imply equal computational effort. Optimizer
runtime/RSS and logical and actual route counts remain measured.

## Verification

Each rewrite is independently tested on all assignments at widths 1..4.
This tests implementation, not a proof for larger widths. Additional
tests target cyclic e-classes, congruence, boundedness, deterministic banks,
and distinct/identical guard arms. Every extracted candidate in the
preflight must pass real exact all-input enumeration of the unchanged
original miter, with a deliberately incorrect output control. Every
candidate admitted to routing must also pass the existing per-cell proof,
UART simulation, native routing/packing, and replay checks. Unknown or
missing proof is never treated as equivalence. No weakening of G09 or
older profiles. The e-graph itself is not a trusted proof certificate.

## Frozen comparison

12 generated expressions (six G08 families at 6/8-bit widths, new
generator seed 10519203371), all included without screening; four explicit
rewrite challenge expressions, reported separately. 16 workloads x two
boards x eight arms = 32 cells, 256 combinations. All have 24 packed input
bits. Compare Yosys default, Yosys RTL, both ABC recipes, guarded prior
hybrid and polynomial, unguarded e-graph, and guarded e-graph. The last two
have identical banks, differing only in the existing fixed training guard.
New train seeds 787/809, holdout 827/853/877, vector seeds 26717/28933,
search seed 84229. Same pinned tools, wrapper, clocks, proof/route timeout,
native Pareto selection and complete denominator. Primary arm is
aether-egraph-guard. Separate generated and directed results; no
retuning on holdout. Missing or incomplete cells fail the campaign.
No physical validation or performance claim beyond the measured scope.
Wide symbolic scalability of equality saturation, larger RTL, multi-output
and sequential circuits remain future work.

## Completed result (merged)

[Run 46360937384](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46360937384):
35/35 jobs, 32/32 cells, 12/12 repository workflows successful.
[Scoreboard](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46360937384/artifacts/15350449391)
SHA-256 f1096b972806570f866e96944965151e3f4d87b05e565b3d1ddd4c6637b7682f.
Guarded e-graph vs default Yosys 4/0/28/0 (W/L/E/T); vs Yosys RTL 4/7/18/3;
vs ABC 4/5/23/0; vs ABC resyn 4/4/24/0; vs polynomial guard 1/3/26/2.
Generated stratum vs polynomial guard 0/2/20/2, directed 1/1/6/0.
No promotion; all negative results retained. Merge 33db03ba2638def79cc5cae1adea09e418dc37ef.
