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


## G02-A observed outcome (historical exact head)

At commit a76ca274f3d04ec629c11d635d910cf150505980,
[run 46194951152](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46194951152)
completed with the pinned suite checksum verified. Full Gowin reported
no_confirmed_improvement (9 route calls); mixed iCE40 reported
confirmed_improvement (10); both negative controls were not_admitted (0).
The evidence archive is
[artifact 15283911787](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46194951152/artifacts/15283911787).
These are the actual cone results, not G01 whole-expression results.
The same head passed 918 tests, 95% overall coverage, 98% recovery and
laboratory coverage, 8/8 RTL mutations; standalone co-evolution coverage
was only 58%, so the milestone was deliberately not merged.

## G02-B preregistered integration replication

The exact G02-A workloads, candidate policy and route/vector seeds are
reused to test deterministic integration, not to claim independent new
research confirmation. G01's unchanged lineage policy establishes the
initial research hypothesis. All four workloads opt in to co-evolution;
the CPU-only and rejected partition controls may never dispatch it.

The controller is terminated after the real mixed-cone worker finishes,
before the journal records the result. Resume must preserve the first
attempt's inventory and all prior campaign seals, charge the full additional
10-route bound, and reconstruct the final decisions without dispatch during
verify-only replay. Expected conservative charge is 42 (6 lineage, 6
partition, 20 replacement, 10 interrupted replacement); cap 64.
Nine campaign events are expected. The interrupted and repeated attempt
must have identical binding, candidate order, selection, promotion,
deployment and observed route count. Report raw holdout resource and Fmax
metrics, including negative outcomes. No automatic programming is allowed.
Positive optimization is not an integrity gate; a confirmed improvement is
required before a replacement runtime session can be opened.
