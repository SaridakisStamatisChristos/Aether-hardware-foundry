# Exact datapath optimization — v1.4

## Contract and arithmetic

The previous architecture bank remains the default for reproducibility. Use
--optimized to add two DatapathTree candidates: source-order and width-aware
pairing. Each retains the original tree latency and initiation interval.
Zero-valued terms can be removed; a zero-only kernel retains a constant
one-bit leaf and forwards it through the original depth. Width-aware pairing
sorts each level by its current representation width, breaking ties by prior
index. It is a bounded deterministic heuristic, not a proof of minimum area.

For exact integer sum S, fractional shift f and output width o, the result is
floor(S / 2^f) modulo 2^o. If W=f+o, adding a multiple of 2^W changes the
quotient by a multiple of 2^o. Thus retaining only the low W bits of
intermediate arithmetic preserves the observed output. The accumulator
contract already bounds all exact sums, so use min(acc_width, W). Each node
can use a still smaller width if its exact interval fits; sign/zero extend
before addition as appropriate. When an exact interval needs more bits than
the cap, arithmetic is modular. Associative regrouping and removal of
identically zero terms preserve the residue. Signed arithmetic right shifts
and final output wrapping preserve the same result even if the representative
has a different sign. No approximation or saturation semantics are introduced.

Payload registers need not reset: every validity bit and the visible output
reset, and valid propagates only with a newly captured payload. Forwarding
singleton nodes keeps timing aligned after zero pruning. This reduces reset
control but is not a measured power claim.

## Verification gates

The two new candidates retain all discovery compile/simulation, reset, UART
and real device qualification gates. In addition, the generated miter compares
in_ready, out_valid and result against the independent full-width tree RTL.
Yosys SAT unrolls 2*latency+4 time steps with reset asserted at step 1 and
proof checks starting after that reset. Later data, valid and reset inputs
are unconstrained. A failed or unavailable bounded check excludes the candidate
and prevents an overall winner. This is bounded sequential equivalence, not
an unbounded proof or physical validation. Source hashes include the miter and
reference; tested kernel and wrapper hashes must match routed inputs.

## Tests and evidence

Local reconstructed checkout: 484 passing tests and 98% overall combined
statement/branch coverage. Datapath module 100%, discovery 99%.
The exhaustive software checks cover 21,120 combinations for two-lane 2-bit
kernels, both signednesses and orders, every coefficient pattern for FIR,
both legal fractional widths, and all five legal output widths. Additional
tests include larger odd/even lengths, widths up to 32, all-zero FIR,
regrouping, reset scheduling, expanded discovery and a failed formal gate.
The earlier signed all-zero width expectation exposed unnecessary padding;
the new generator explicitly uses one bit for a known zero. Local HDL tools
were unavailable; real simulation, SAT and FPGA routing are pending CI.
The reconstructed checkout lacks the separate PR #4 test additions. Modified
source blobs match the locally tested files.

CI retains the original FIR and dot workloads (18 routed trials) and adds
a sparse signed five-tap FIR (9 candidates) and a narrow-output signed dot
(6 candidates), each on seeds 42 and 7: 48 total routed trials. The four new
datapath candidate instances also require bounded SAT equivalence. Prior
architectures and the 27 MHz constraint are retained. Results must be compared
against baselines within each identical workload; no automatic promotion.

Example:

    python -m host.discovery --kind fir --width 5 --length 5 --fraction 1 --output-width 6 --coefficients 0 -15 1 7 2 --optimized --out build/sparse-fir --execute

## Previous qualified baseline

PR #6, run 46146965838, passed all 18 routing trials for the original bank.
Area choices: compact_tree_3 (FIR, 612 worst-case LUT4, 66.769 MHz min fmax)
and compact_tree_2 (dot, 605 LUT4, 63.678 MHz min fmax).
These are tool estimates for complete UART images; core throughput and
physical board performance are separate. No novel/SOTA or physical readiness
claim is made.
