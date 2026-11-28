# v2.4 — Routed evolutionary circuits

Run the new opt-in experiment with:

    python -m host.routed_evolution --config examples/routed-evolution.json --out build/evolution-fpga --ledger build/experiments.db --execute

Omit execute for an unqualified preview. This is a standalone bounded
experiment, not yet a new job type in the recoverable research campaign.
The existing expression compiler and evolutionary search are reused.
Opt-in typed modular identities add carry splitting, Boolean XOR rewriting
and two's-complement subtraction. Each offspring is checked against the
original expression by differential tests. The bank includes the original
unoptimized circuit, the conventional optimized comparator when distinct,
and bounded diverse rule families. Proxy cost controls admission only.

Each candidate must pass all-input combinational Yosys SAT equivalence
before routing; the same UART/register/board wrapper is used for every
candidate, including a common contract identity. Input variables are packed
in sorted name order, least significant lane first, with at most 32 packed
input bits; the result is unsigned modular and registered for one cycle.
The identity identifies the expression contract, not the exact candidate
bitstream. It must not be used to distinguish candidate images.
The board UART test uses a baseline oracle, distinct training/holdout
numeric inputs, CRC rejection, invalid arguments and reset recovery. All
simulated source bytes are checked against the route source dictionary.

Training uses all requested seeds for the complete candidate bank.
Native FPGA resource counts and worst routed Fmax determine a Pareto set.
Only a candidate strictly dominating the original on training can be chosen;
ties/tradeoffs retain the baseline. Holdout evaluates the frozen selection
and baseline (once if identical), on independent routing seeds; promotion
requires strict dominance again, no failed functional or routing gates,
and unchanged source/tool identity. A qualified but nonimproving experiment
is a valid outcome. No fallback selection after holdout failure.
The budget reserves candidate_cap * training seed count + 2 * holdout seed
count. Candidate and route counts are bounded; rejected evidence is retained.

This is digital tool qualification, not measured performance, board
programming or external SOTA. Fmax is estimated by post-route tools and
resource counts refer to the full shared UART-wrapped design, not an isolated
combinational core. No claim of global search optimality, arbitrary semantic
equivalence of genotypes, physical throughput, power or fabrication readiness.
Local ledger sealing detects file changes, not malicious writers or signed
attestation. The source/tool fingerprints do not cover every transitive
library; the real CI experiment uses the pinned FPGA toolchain archive.
