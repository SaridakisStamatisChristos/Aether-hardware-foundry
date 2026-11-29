# G07 — polynomial candidate generation and selection robustness

G06 completed 32/32 cells and 894 unique route records. Its exact scoreboard
reveals a timing regression for subtract-control on iCE40 (39.9984 → 39.3685
MHz with equal 635 logic cells), area/timing tradeoffs for cross-square and
dense-quadratic, and a Boolean area/timing tradeoff on Gowin xor-distribute.
These are diagnosed development cases, not independent workload holdout.

## Preregistered factorial comparison

Eight strategies: four external baselines (default Yosys, Yosys RTL, ABC,
ABC resynthesis), original hybrid, hybrid with a fixed guard, polynomial
hybrid, polynomial hybrid with the same guard. Separate candidate generation
and selection effects: guarded and unguarded arms of a generator have
identical candidate banks. Original policies, caps and downstream tools
remain unchanged for G05/G06. G07 only is experimental.

The new generator normalizes bounded polynomial islands over Z/(2^w):
addition/subtraction/multiplication/left shifts, coefficients reduced modulo
2^w, repeated paths counted with multiplicity; other operations are opaque
original SSA nodes. Maximum 32 terms, degree six, 1024 cross products;
oversized expansions rejected. Recursively factor repeated atoms using
two deterministic Horner orders; detect exact binomial square patterns.
No division, inverse, right-shift distribution or signed integer assumptions.
Candidates must improve the structural tuple before admission, pass the
existing differential and all-input proof gates. At most 12 charged
polynomial site/recipe evaluations, eight rectangle inspections, remaining
BFS up to a total of 48 counted attempts. Four total candidates including
original. Prefer a polynomial slot, then rectangle and remaining candidates.
These are structural proxies, not physical measurements.

The selection guard is fixed before execution: in addition to strict native
Pareto dominance on training, require >=1% improvement in minimum training
Fmax and no paired-seed Fmax regression. No holdout data used. This may reject
valid area-only gains and reduce wins; report that cost. It is an experiment,
not an assertion that the margin ensures holdout monotonicity.

## Workloads and evidence

Four G06 diagnostic regression expressions and eight fresh expressions;
report both strata separately when interpreting results. 12 expressions
x two FPGA boards x eight strategies = 192 combinations, not 192 route
records. Widths 6,8,12, at most 24 packed bits. Normative source is
experiments/g07_competitive.py. New training seeds 419,443; holdout 461,487,503;
vectors 13421/15217; search 52121. Same common UART wrapper and latency,
native metrics, proof controls, toolchain, candidate caps, proof and route
timeouts as G06. Raw emitted external outputs remain measured. All exact
polynomial bank candidates get real exhaustive proof in preflight in
addition to the existing per-cell qualification. No production changes.
No physical speedup, power, official EPFL, ROVER or global SOTA claim.
A failed/missing cell remains red; no selection after holdout.
