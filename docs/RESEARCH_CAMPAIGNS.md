# Autonomous hardware research laboratory — v2.0 campaign foundation

The campaign runner is a deterministic local orchestrator of the existing
research engines. It executes a user-supplied, bounded experimental plan
without manual intervention between tasks. It is not a self-directed
scientific agent, general-purpose shell executor, background service,
physical hardware controller or automatic manufacturing system.

## Run

    python -m host.campaign --plan examples/campaign.json --out build/research-preview --ledger build/research-ledger.db
    python -m host.campaign --plan examples/campaign.json --out build/research --ledger build/research-ledger.db --execute
    python -m host.campaign --ledger build/research-ledger.db --verify CAMPAIGN_ID

The output directory must be new. The SQLite ledger must be outside it.
Use the pinned FPGA toolchain for real execution. The example runs 8
planned routing trials and four jobs: exact dot accelerator discovery,
FIR portability on both FPGA families, a dependent iCEBreaker PCB
requirements export, and a joint CPU-instruction experiment. This is a
one-seed orchestration smoke campaign, not a replacement for the existing
multi-seed qualification gates. The existing eight workflows remain
unchanged.

## Plan contract

Top-level keys: schema (aether-campaign/1), limits, jobs. Limits require
max_trials (1..128), timeout (1..3600 seconds **per tool invocation**),
and workers (1..4 within each engine). There is no global wall-clock
deadline; CI provides its own job timeout. Jobs are listed in topological
order, 1..16, with unique lowercase safe identifiers, kind, params, and
optional depends_on referencing distinct earlier jobs. Unknown fields,
kinds, invalid parameters, exceeding candidate-cycle and routing budgets,
and bad dependency references fail during preflight. There is no shell
task, arbitrary external command, unbounded search, or automatic retry.

Supported params:
* discovery: kernel (kind,width,length; optional signed,fraction,output_width,
  coefficients), seeds, optional count, seed, optimized.
* portable: target, boards, seeds, optional inline multi config.
* coopt: inline training and holdout assembly arrays, seeds, optional limit
  and max_lut4. Ranking retains the engine's training/holdout separation.
* handoff: source (explicit earlier portable dependency), board and seed
  from that source. In preview this is deferred, never fabricated.

Routing budget counts the enumerated candidate-bank size times seed count,
portable boards times seeds, and baseline plus training-selected fused
candidates times seeds. Handoff consumes no new routes. Each engine still
enforces its own detailed validation and uses its existing verified pipeline.

## Execution and evidence

Jobs run in declared order. Existing engines parallelize bounded trials.
A failed or errored job blocks dependents; independent jobs still run.
Preview jobs produce model/HDL artifacts only; a preview handoff is deferred.
An executed campaign passes only when every required job passes, source
manifest is unchanged, and the final seal verifies. The PCB exporter checks
all source trials before export and preserves manufacturing blockers.
The campaign checks returned reports against on-disk reports, records
relative paths and hashes, snapshots the plan and the relevant source
files' hashes at the start and end, and writes progress after each job.
No source snapshot bytes are copied; the manifest is not a Git signature.
The trusted engines own their detailed digital qualification criteria.

The final report and all artifacts are indexed in the existing append-only
SQLite ledger (new campaign experiment kind). Verification checks the
current directory against its recorded file manifest. A successful integrity
check does not mean the campaign passed; inspect report.status separately.
It is local consistency, not a signed attestation, and assumes exclusive
control of source, output and ledger while running. The ledger contains
absolute experiment paths; moving an artifact requires separate inspection
or a new local registration, not a claim that the old seal verifies.
Interrupted or filesystem-failed campaigns may be unsealed; do not treat
progress.json as completed evidence. Use a fresh directory for a new run.
No automatic resume or recovery of partial external tool execution yet.

All reports preserve physical_validation=not_run and
manufacturing_authorized=false. Existing-module PCB requirements are not
a finished PCB. Physical hardware and receiving PCB Foundry validation
remain outstanding.

## Verification

New tests cover true software preview, dependency ordering, independent
work after failure, report mismatches, source changes, budget and parameter
validation, integrity tampering, and command-line behavior. Mocked tools
are used only for control-flow tests, not device performance claims.
The new pinned-toolchain workflow executes the example and verifies its
ledger and PCB package. No local execution claimed: the current container
has neither the exact current checkout nor HDL tools. All new code needs
fresh CI. Future increments can add adaptive experiment generation,
checkpoint/resumption, cross-campaign hypothesis tracking and physical
acceptance, without weakening the evidence gates.
