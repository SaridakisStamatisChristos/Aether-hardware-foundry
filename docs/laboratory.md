# v3.0 — self-directed digital hardware research laboratory

The laboratory is an opt-in bounded local orchestrator, not an unrestricted
agent, physical laboratory or LLM research service. A user supplies the
research objective as a root campaign, a training/holdout lineage policy,
1–8 expression workloads, a total attempted-routing cap and a maximum number
of experiments. The laboratory performs the remaining selection, qualification,
recording, recovery and stopping without interactive decisions.

    python -m host.laboratory --config examples/laboratory.json --out build/lab --ledger build/lab.db --execute

Optional --max-steps N pauses after N newly dispatched campaigns in that
invocation. Resume and verify:

    python -m host.laboratory --config examples/laboratory.json --out build/lab --ledger build/lab.db --execute --resume
    python -m host.laboratory --config examples/laboratory.json --out build/lab --ledger build/lab.db --verify

## Decision policy

1. Execute a root recovery campaign (discovery, portability, cooptimization,
   and optional handoff). Validate its immutable evidence.
2. Replay the lineage protocol and execute each next independent-seed proposal
   until it stops. Preserve failed qualification, falsification and
   inconclusive observations. Require at least one confirmed bounded
   hypothesis before proceeding to expression research.
3. Rank remaining supplied workloads by modeled integer batch-time savings
   (ties by ID). Run exact single-cut partitioning, including CPU-only
   controls. A qualified hardware/mixed choice admits a separately configured
   full-expression evolutionary search of that workload. A failed
   partition does not admit evolution; remaining independent workloads may
   still run. Evolution retains its own frozen training/holdout protocol.
4. Stop on frontier exhaustion, experiment limit, attempt budget, or lack of
   confirmed lineage. Terminal negative evidence is a valid research outcome.

The lineage qualification gate is a declared orchestration policy, not proof
that a distinct expression workload will succeed. Evolution is a separate
experiment; its winning circuit is not automatically substituted into the
partition's deployed cone. No result is represented as physical speedup.

## Durability and bounds

All experimental jobs, including v2.4 evolution and v2.5 partition, now use
the same job-granularity recovery backend. Before dispatch, reserve twice
the complete normalized route bound (two permitted attempts). Charge the
full logical route bound for each attempt, even if some routes never launch.
CPU-only work has zero route charge but consumes an experiment slot.
No normal failed job is retried. Interrupted attempts are preserved and
can be retried only within the existing recovery limit. The earlier recovery
coverage gate remains mandatory.

A fixed identity binds the policy, exact source and tool fingerprints,
root inode and ledger inode. Numbered campaign and lineage slots, immutable
ledger records and deterministic proposal replay reconstruct the complete
history. A completed campaign is never dispatched again. Each campaign
must match the expected plan, source/tool identity and charged bound.
Final summary is itself sealed in a separate laboratory ledger entry.
Verification replays decisions and validates every linked record without
dispatching tools. Partial deterministic lineage/final record writes are
reconciled; inconsistent records, unexpected slots and tampered artifacts
fail closed. A crash before initial identity/checkpoint creation may require
manual inspection and a fresh root; no silent restart is allowed.
No global budget claim is made for independent labs or external processes.

The CLI requires POSIX for the inherited-lock recovery contract. Local
trusted-writer consistency only, not hostile-writer protection, signed
attestation or every transitive tool/library fingerprint. Time and disk
usage are not globally capped, though tools and search iterations are
bounded. The final report is a digital research outcome, not hardware
programming or manufacturing authorization.

## CI

Existing verification jobs remain intact. The new pinned-tool experiment
executes a full root/lineage/partition/evolution/CPU-control sequence,
kills the actual controlling process after the mixed partition worker
finishes but before attempt commit, resumes, checks preserved attempts,
reuses completed campaigns and verifies the final replay.

The laboratory has a separate mandatory 95% branch/statement coverage gate.
A completed laboratory resumes in verification-only mode. Paused summaries
report sealed charges and separately disclose the full reservation of an
unsealed in-flight campaign; that reservation is not a measured trial count.
