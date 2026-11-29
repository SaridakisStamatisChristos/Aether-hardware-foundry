# G03 — exploit the existing engine, do not expand it

Pre-registered experiment, based on main 8324bf2f72f9c0f655e9cc9c2b7d17247767a626.
No production modules, APIs, orchestrators or existing verification gates change.

## Question
Does structural-cost best-first frontier expansion outperform the existing
breadth-first expansion under equal mutation and FPGA qualification ceilings?
Does either improve the ordinary optimized-IR plus Yosys synthesis baseline?

## Fixed protocol
Four 8-bit cases: two known calibration cases from G02 (a*13+b*13 on Gowin,
(a*b+a*c)^(d+3) mixed on iCE40) and two previously untested workload cases
(Gowin mixed (a*19+b*19)^(c+5); iCE40 full a*b+a*c+a*7).
These are chosen before running, not a random representative sample.
Report known and fresh cases separately. No global performance claim.

Each arm uses the exact same typed mutation rules, 48-attempt maximum, 4
candidate maximum including incumbent, differential checks, structural-cost
ranking and rule-diversity selection. Only frontier order changes. The
existing production BFS is called unchanged. Both methods have a 12-route
logical upper bound: up to four candidates times two training seeds, then
the incumbent and at most one frozen choice times two holdout seeds.
Training seeds 53,79; holdout 173,197; vector seeds 4051,6089; search seed
12037. Neither arm sees holdout route data before freezing its choice.
Shared designs are physically evaluated once, with full logical charge in
both arms. Report unique actual trial records separately. The bound is not
a promise that both methods exhaust it.

Every candidate undergoes all-input cone and complete composition SAT, plus
software and UART checks; raw mapped/routed/packed artifacts are validated
using existing replay code. The exact same wrapper (including identity)
is used in all three comparisons, isolating candidate-dependent HDL from
the identity constant. No candidate-specific deployment images are produced.
The baseline is conventional pinned Yosys/nextpnr synthesis of the existing
optimized typed IR, not an external optimizer or exhaustive optimum.

Compare worst native resources and minimum Fmax, requiring componentwise
Pareto dominance with at least one strict improvement and no regression.
The declared logic ceiling applies. Failed comparisons are retained;
no fallback to another candidate after holdout. A non-confirmed arm retains
the incumbent as its effective output. Report qualification failures,
equal results, incomparable tradeoffs and negative results, not just wins.
No mandatory improvement or SOTA claim.

The experiment is intentionally standalone; it does not change runtime
promotion, laboratory policy, recovery, or physical deployment. If a
simple search order yields no useful improvement, keep v3.1 unchanged.
The matrix executes on the same SHA256-pinned OSS CAD Suite as G02.
