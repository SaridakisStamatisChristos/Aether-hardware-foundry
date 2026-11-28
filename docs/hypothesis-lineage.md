# v2.3 — hypothesis and lineage engine

A bounded, local research protocol over **executed, sealed v2.2 recovery campaigns**.
It does not replace the original campaign or adaptive planner. Every lineage node
is a separate append-only ledger experiment; each edge binds a parent node, exact
deterministically replayed proposal, child plan and child campaign report digest.
The root fixes the policy before follow-up execution (initial root training data
is already observed, so this is not retrospective-proof preregistration of the
root itself). It specifies disjoint training/holdout routing seed pools, a minimum
normalized clock margin (integer ppm), round routing bound, total charged-attempt
bound and maximum follow-up generations (up to 15).

Example: start with a recovered campaign containing only training seeds, then:

    python -m host.lineage --ledger build/research.db start --campaign ROOT_ID --policy examples/lineage-policy.json --out build/node0
    python -m host.lineage --ledger build/research.db generate --tip NODE0_ID --out build/proposal1
    python -m host.lineage --ledger build/research.db check --out build/proposal1
    python -m host.recovery --plan build/proposal1/plan.json --out build/child1 --ledger build/research.db --execute
    python -m host.lineage --ledger build/research.db advance --parent NODE0_ID --campaign CHILD_ID --out build/node1
    python -m host.lineage --ledger build/research.db inspect --tip NODE1_ID

The entire ancestry is verified on replay. A workload identity ignores job IDs,
routing seeds and explicit-vs-implicit ordinary defaults; discovery includes
kernel parameters, workload RNG seed/count and optimization mode; portable
includes generated source and fixture hashes and sorted board set; coopt
includes assembled ordered training and holdout programs and optimization
limits. This is normalized workload identity, not proof of arbitrary
algorithmic equivalence or overlap between different board sets. Duplicate
root workload identities are rejected. Handoff jobs are not routed hypotheses.

Every surviving workload completes the declared training seeds before any
holdout seed. Holdout cohorts are determined by training evidence; no ranking
or optimization based on holdout results occurs in the lineage scheduler.
Each round schedules the first unseen seed per eligible workload in canonical
identity order, all or none under budget. A round reserves the full two-attempt
recovery upper bound before admission; actual charged attempts are accounted
from the sealed report. There is no failed-job retry. A measured qualifying
margin below the preregistered threshold falsifies that bounded margin claim;
failed qualification is distinct from an error/blocked (inconclusive).
Confirmation means all declared seeds for that workload met the threshold,
not universal proof, physical clock measurement or new architecture discovery.
The underlying coopt engine still performs its existing per-seed candidate
qualification; lineage does not use its holdout ranking to choose new workloads.

Source and tool fingerprints must match across the complete chain and current
source compatibility is not relaxed. Campaigns created before source changes
may need a fresh root; no silent cross-version migration. Legacy one-shot
campaigns have no tool identity and are not eligible. The recovery backend is
POSIX-only. Lineage deduplication and budget guarantees apply to an explicitly
linked chain of sealed campaigns, not unlinked siblings, arbitrary externally
launched or unsealed experiments. Proposal files are not permission tokens;
only exact completed child evidence can be attached. A caller can execute
unlinked work outside the lineage. No signed attestation or physical device
operations are introduced. A partial lineage node write is not accepted
without its ledger seal; choose a fresh output directory if interrupted.
