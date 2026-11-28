# Joint algorithm–hardware optimization — v1.7

## Contract

This stage extends the straight-line AHL-16 fusion contract from v1.6.
It is not a general algorithm synthesizer or control-flow optimizer.
Training and holdout are separate nonempty lists of assembly programs.
Their combined size is at most 128 programs. Identical assembled programs
across the two sets are rejected, but semantic similarity is not ruled out.
The supplied holdout is a small authored demonstration, not an independent
statistical generalization benchmark.

Enumerate all 25 ordered register-op pairs using training-only static savings.
Keep up to --limit (1..8, default 4) positive-score pairs, with deterministic
ordering. Record all scores and excluded positive pairs. Always include a
fresh unmodified pipelined CPU. For each selected pair, transform the training
and held-out programs and verify both through the existing model, direct
command RTL fixture, and UART RTL fixture. The baseline uses the original
CPU and identity; reserved E encodings remain illegal. The baseline direct
fixture and each extension use the same corpus and boundary/encoding cases.
The UART fixture for extensions includes fused execution; baseline uses the
standard UART regression.

All selected CPUs must pass all functional stages and all requested routing
seeds. The existing pinned board pipeline and 27 MHz constraint apply.
Each architecture reuses a verified map across seeds. Two architectures can
run concurrently by default, with separate directories. Source identity,
actual source bytes, mapped netlist hash, nonempty bitstream hash, timing
report, netlist structure and required resource counters are rechecked
before aggregation. No missing counter is silently interpreted as zero.
These are consistency checks, not cryptographic device attestation.

## Selection

Use the nondominated set minimizing training instruction count, worst-case
LUT4, DFF and each named DSP/RAM resource counter, maximizing the minimum
routed internal clock estimate. Apply the explicit LUT4 budget first.
Select lexicographically by training instruction count, the resource vector,
then negative worst-case clock and name. Holdout savings are reported but
never used by the ranker or candidate miner. Holdout correctness is required;
there is no claim of independent held-out performance generalization.
Incomplete evidence or an empty budget-feasible set prevents a final choice
and gives a nonzero executed exit. An empty positive-pair bank is legitimate:
the baseline remains. Preview emits planned sources but never selects.

Four internal STEP service cycles per executed instruction are a modeled
quantity at the fixed board clock; serial transport, request gaps, program
loading and host overhead are excluded. Fmax is an internal routed estimate,
not measured board performance. No physical programming occurs.

## Run

    python -m host.coopt --training examples/fusion.json --holdout examples/fusion-holdout.json --out build/coopt-preview
    python -m host.coopt --training examples/fusion.json --holdout examples/fusion-holdout.json --out build/coopt --limit 4 --max-lut4 3000 --seeds 42 7 101 --execute

Use a fresh output directory and the pinned OSS CAD Suite. The default CLI
budget is 8640 LUT4, the known device capacity; the CI experiment chooses
3000 as an explicit demonstration budget. Training contains three positive
fusion pairs, so the baseline plus three variants are planned: 12 routed
trials, not all 25 possible extended CPUs. Full results are retained per
candidate, with the comparison report in the output root.

## Resource objective correction

The earlier accelerator discovery objective omitted MULT9X9, observed in
the v1.5 combined image. This version includes MULT9X9, MULT18X18,
MULT36X36, MULTADDALU18X18, MULTALU18X18, MULTALU36X18, ALU54D, PADD9,
PADD18, BSRAM and RAM16SDP4, alongside LUT4 and DFF. All are independent
counters, not additive DSP-equivalent totals. Other resource types remain
in raw reports and capacity validation. The existing discovery workflows
must rerun with the revised objective; historical winners retain their
original metric definition.

## Prior evidence and current status

PR #9 run 46151111433 qualified ADD-XOR at all three seeds: worst-case
2360 LUT4, 895 DFF and minimum fmax 42.372879 MHz. The earlier reference
used 2279 LUT4, 895 DFF and 42.951637 MHz; the supplied corpus shortened
from 17 to 13 instructions. The new comparison builds fresh baselines.

The new source and tests are committed for CI. The earlier local working
checkout is unavailable in this session, so no fresh local execution,
coverage or HDL success is claimed. New tests exercise training/holdout
separation, candidate limits, budget and incomplete sweep behavior,
source/map/timing/bitstream tampering, baseline and forced pair validation,
and mocked mapping reuse. Fresh CI must establish actual correctness and
routed results. Physical-board validation and broader SOTA evidence remain
outstanding.
