# Adaptive experiment generation — v2.1

Generate new routing experiments from a sealed executed campaign, without a
model, external service, or manual selection of every experiment. This first
policy is deliberately narrow: independent-seed confirmation of already
digitally qualified designs. It is not open-ended hypothesis invention.

## Usage

    python -m host.adaptive --ledger build/research-ledger.db --parent CAMPAIGN_ID --out build/adaptive --budget 6 --pool 42 7 101
    python -m host.adaptive --ledger build/research-ledger.db --check build/adaptive
    python -m host.campaign --plan build/adaptive/plan.json --out build/followup --ledger build/research-ledger.db --execute

Use a fresh output directory outside every sealed experiment. If no eligible
experiment fits, proposal.json records status=exhausted and no plan.json is
created. Inspect the proposal before execution. The planner itself never
runs tools, programs hardware, changes source experiments, or manufactures.

## Policy and controls

Verify the parent's ledger seal, campaign schema, plan and source manifest
hashes, status, budget and ordered job identities. All previously recorded
source hashes must match the current checkout; new files are permitted.
Parent campaigns can have failed independent jobs, but source drift and
previews are rejected. Only passing discovery, portable and coopt jobs can
be scheduled; failed, errored or blocked jobs require review. PCB exports
have no routing work and are skipped.

For each eligible job, check report identity, qualification status,
candidate or board identity and finite positive routed timing metrics.
Compute the minimum normalized timing margin (fmax / required clock - 1)
over all qualified candidates or boards. Select the first routing seed in
the bounded user pool not present in the immediate parent job. Preserve the
workload, numerical semantics, architecture-bank settings, and training
and holdout corpora exactly. Do not select candidates using held-out scores.

Prioritize smaller timing margin, then larger qualified Pareto frontier,
then lexicographic parent job ID. Determine exact planned routing cost via
the existing campaign preflight. Greedily schedule jobs that fit the
remaining budget; skip others with explicit reasons. This deterministic
policy is not a globally optimal budget allocation, statistical confidence
guarantee, or complete research search. It tracks new seeds relative to the
immediate parent only; cross-generation novelty tracking remains future work.
A follow-up does not pool its results with the parent's or automatically
promote an architecture. A failure remains visible in its own sealed run.

The proposal records parent campaign ID, parent report hash, candidate
decisions, seed pool, cost, budget and complete child plan. Check regenerates
the proposal against the sealed parent and compares canonical JSON of both
the proposal and the child plan. This establishes local reproducibility,
not a digital signature or adversarial attestation. Source/output/ledger
directories must remain under exclusive local control. The generated plan
is independently executable; it is not automatically bound to the
proposal by the campaign CLI, so run --check before execution.

## Verification

The original v2.0 campaign must pass first. The same pinned-toolchain
workflow then derives a <=6-route follow-up from the actual parent artifact,
checks the proposal, executes the generated plan, seals the child and
rechecks parent-derived evidence. All nine existing workflows are retained.
New unit tests use synthetic sealed reports to exercise priority, exact
budget, exhaustion, negative parent results, tampering, changed sources,
invalid timing and CLI behavior. The synthetic timing fixtures are not
device measurements. No fresh local test execution claimed; full CI
required. Neither physical validation nor manufacturing is authorized.
