# Opt-in v3.1 closed-loop cone co-evolution

The laboratory accepts an optional coevolution policy per workload instead
of the legacy evolution policy. Use examples/laboratory-coevolution.json
for the fixed G02 integration configuration. The existing v3.0 configs
and standalone partition and routed-evolution interfaces remain supported.

Run on POSIX with the pinned OSS CAD Suite:

    python -m host.laboratory --config examples/laboratory-coevolution.json --out build/closed-loop --ledger build/closed-loop.db --execute

Use the laboratory CLI's --resume and --verify flags to reconstruct
completed evidence without rerouting. The co-evolution job references the
exact sealed single-partition campaign by ledger ID. A changed policy,
source/tool identity, artifact, cut, lane order or parent seal cannot be
substituted. The maximum logical route count is candidate_cap times
training seeds plus twice holdout seeds. The recovery layer reserves
twice this bound and charges the full bound per attempt, not just successful
router invocations. Failed and interrupted artifacts are retained.

A confirmed replacement report includes the exact qualified holdout bitstream
relative path and SHA256, implementation identity, cut, width, original
lane order, residual signature and unchanged declared batch cost. A
host.coevolution.Session(ledger_path, campaign_id, call) verifies the sealed
evidence before establishing the UART client. It refuses an unpromoted
candidate or mismatched PING identity. The caller must separately arrange
physical deployment; nothing flashes a board. This API has not been
physically validated.

The replacement optimizes digital area/timing only. The comparison includes
the complete UART wrapper, including each implementation's identity constant.
No measured CPU, UART or end-to-end speedup is implied. Local evidence seals
assume a trusted writer, not a hostile administrator or signed tool attestation.
