# v2.2: recoverable digital campaigns (preview release)

The existing host.campaign interface and report schema remain available. On a
POSIX local filesystem, use the opt-in controller:

    python -m host.recovery --plan examples/campaign.json --out build/recovered --ledger build/research-ledger.db
    python -m host.recovery --plan examples/campaign.json --out build/recovered --ledger build/research-ledger.db --resume

For actual digital qualification, add --execute to both commands. The same
plan, mode, root, ledger, source manifest and tool identity must match. A
normal qualification failure is terminal; only a previously running job is
eligible for explicit recovery. A completed sealed campaign returns the same
verified ID without changing its artifacts.

The checkpoint uses canonical JSON plus a SHA-256 envelope, atomic replacement,
file and directory fsync, a root/ledger identity, ordered states, per-attempt
artifact inventory and exact report hash. Each job is charged its entire routing
upper bound before launching. There are at most two attempts per job; the
physical routing-attempt upper bound is at most twice the logical plan bound
(256 total). Preview charges zero routed trials. Exhaustion leaves an unsealed,
interrupted campaign; use a new explicit campaign for further work. An attempt
that completed its tools but did not commit its verified journal is not reused.
Completed, committed jobs are verified and never rerun. Attempt folders are
permanent: attempts/<job>/<number>/<job>/report.json (handoff.json for PCB
requirements). Failed and interrupted output is retained.

A sibling persistent flock file protects the controller and inherited worker
descriptor; stale files do not mean stale ownership. Separate process groups
and a durable worker marker conservatively reject recovery while orphan tools
may still write. A PID reuse can cause a conservative refusal. Do not remove the
lock file or manually edit the journal. Initialization interrupted before the
first checkpoint is deliberately not recoverable. All attempt manifests and
dependency states are checked before reuse, and final report creation is
idempotent before the immutable ledger seal.

The recovery backend is POSIX-only; Windows users retain the original one-shot
controller. Use a local filesystem supporting flock, atomic rename, fsync and
SQLite; network filesystems and hostile concurrent writers are outside scope.
The checkpoint is local consistency, not a signature. Tool fingerprinting
binds resolved launcher bytes, available libexec binaries, paths, Python and selected environment variables,
not every transitive shared library or device database; CI uses the existing
SHA-256-pinned OSS CAD Suite archive. A new source or tool version requires a
fresh campaign. No physical device is programmed, powered or manufactured.

The campaign verification CLI also validates the full recovery journal and
artifact directory inventory. Qualification status is re-derived from verified
report bytes before reuse or sealing. Recovered and uninterrupted campaigns
must produce identical adaptive decision explanations for identical evidence.
