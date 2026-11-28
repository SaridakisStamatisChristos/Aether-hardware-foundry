# v3.1 — Closed-loop cone co-evolution (development contract)

## G02-A preregistration

This is the first standalone qualification increment, not a release claim.
The workload and cost configurations are inherited unchanged from G01, except
for fresh partition routing seeds 31,37 and vector seeds 911,912. Cone search
uses seed 813, at most 48 mutation attempts, at most four candidates, training
routes 41,67 and independent holdout route 149. New vector seeds are 514,619;
holdout vectors exclude prior partition and training packed cone inputs.
The two positive placements must be full Gowin (a,b) and strict mixed iCE40
(a,b,c). The CPU-only and one-cell resource-limit controls must dispatch no
replacement. Maximum parent route count is six; maximum replacement route
count is twenty, before recovery accounting (not yet implemented here).

The actual partition incumbent is optimize(extracted cone), not the raw
whole-expression comparator. Candidates are typed DAGs using existing rewrite
rules. Each routed candidate must pass all-input cone SAT and original-workload
composition SAT. Both independent vector phases are exercised via the same
split semantics and UART oracle. Training selection is frozen before holdout;
no alternative is selected after holdout. Native resource dimensions must not
regress and internal worst-case Fmax must not regress, with at least one strict
improvement in both phases. The existing logic-cell cap applies to baseline
and selected replacement. A complete comparison with no improvement is a
valid negative result. Missing qualifications fail the experiment.

The wrapper template, packing and protocol are unchanged; the incumbent
retains its original identity constant, while a candidate has a distinct
implementation-derived identity constant. This can affect native metrics:
the comparison is of actual identifiable images, not isolated cone area.
No physical timing or speedup is measured; the UART cost model is unchanged.

## Remaining release obligations

G02-A is intentionally standalone. Do not merge v3.1 on this evidence alone.
Add independently verified sealed replacement replay, runtime deployment
binding, durable recovery and laboratory admission/charging, interruption
experiment and dedicated coverage gate before release. G02-A artifacts are
not authorized deployment packages. Physical validation remains not_run.
