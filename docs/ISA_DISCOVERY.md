# Workload-specific instruction discovery — v1.6

## Scope and semantic contract

Discover one fused register instruction for a bounded, static corpus of
1..128 assembly programs. Each program must be legal AHL-16 code, contain
exactly one terminal HALT and fit the existing 64-word program memory.
Branches, early HALT, illegal words and existing extension opcodes are
rejected. Program execution begins with reset registers. The observable
equivalence contract is the final register vector and successful halt;
intermediate debugger states, step counts, PC values and program addresses
intentionally differ. This is not a general control-flow compiler, dynamic
instruction discovery or automatic rewriting of arbitrary running code.

The engine enumerates all 25 ordered pairs of ADD, SUB, XOR, AND and OR,
counts greedy non-overlapping occurrences with identical destination and
source registers, and selects the pair maximizing the total number of static
instructions eliminated. Ties use numeric opcode ordering. No matching
pair is a hard error. Every chosen adjacent pair is replaced by opcode E
with the same rd and rs fields and zero low six bits. The other E encodings
remain illegal. The original CPU and ISA are not modified.

For two register operations F and G, define t = F(x,y) modulo 65536.
The fused result is G(t,y) modulo 65536 when rd != rs and G(t,t) modulo
65536 when rd == rs. The first instruction writes only rd, so the second
reads exactly these values. The generated RTL explicitly truncates the
intermediate to 16 bits and implements the alias selection. By induction
over the rewritten straight-line instruction stream, the final register
vector is preserved. This argument assumes the validated instruction and
program contract; it is not an unbounded checked RTL proof.

## Build and evidence

    python -m host.isa_discovery --corpus examples/fusion.json --out build/fusion-preview
    python -m host.isa_discovery --corpus examples/fusion.json --out build/fusion-routed --execute

Use a fresh output directory and the pinned FPGA tools. Preview generates
the CPU, transformed program words, model-derived vectors, testbenches
and planned board builds, but never qualifies the image. The report lists
all 25 scores, chosen pair, original and rewritten program words, executed
instruction counts under the straight-line contract, vector digest and
all route results. PING has a different configuration identity derived
from the chosen pair and original CPU source. That is not cryptographic
bitstream or device attestation. The ordinary AHL-16 debugger deliberately
rejects this identity. The extended image requires its corresponding
programs and a compatible client. No automatic programming is performed.

The selected extension is generated from the existing pipelined CPU with
checked exact source anchors. The direct RTL command fixture checks all
256 command opcodes, every E instruction encoding, both original and
rewritten programs and full-width randomized and boundary register values
for every rd/rs combination. The UART fixture extends the existing waveform
regression with identity and fused execution. Both compile/simulation paths
must pass before device qualification, and all three routing seeds must pass
the unchanged 27 MHz constraint. One valid mapping is reused. The existing
CPU physical architecture comparison remains a separately executed baseline
on the same toolchain and routing seeds.

## Initial corpus and limits

The example discovers ADD followed by XOR, replacing four pairs across
three programs. Original 17 instructions become 13, a 23.53% reduction in
instruction count on this supplied demonstration corpus. This is neither a
held-out generalization estimate nor a measured speedup. The implementation
chooses by static savings, not by routed area or a joint area/performance
objective over all 25 candidate CPUs. The winning extension is routed and
its area/timing can be compared to the existing pipelined baseline. Other
pairs have software semantics tests but not individual routed qualification.

Local reconstructed checkout: 532 passing tests, 98% combined coverage
overall and 98% for the new ISA discovery module. The local checkout lacks
the separate PR #4 test additions. The three changed code/config blobs
match tested Git hashes. All 25 pair semantics were compared against the
original model on boundary operands and alias/nonalias cases. The example
generates 85,654 direct CPU command vectors. Mock tool tests validate
gates and mapping reuse but do not constitute FPGA results. Local
Icarus/Yosys/nextpnr are unavailable, so real HDL and FPGA qualification
remain pending fresh CI. No external SOTA, physical performance or
electrical qualification claim is made.

## Previous multi-accelerator qualification

PR #8, run 46149572100, passed three seeds. Worst-case combined resources:
732 LUT4, 466 DFF, 3 MULT9X9 and 0 BSRAM; minimum routed fmax 60.408 MHz.
This records the actual small DSP counter independently of the earlier
discovery Pareto objective, which only included MULT18X18 and MULT36X36.
A future discovery-objective revision should include MULT9X9 and review
other device-specific DSP counters before making comprehensive DSP claims.
