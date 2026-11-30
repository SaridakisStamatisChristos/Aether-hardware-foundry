# G11 — multi-output generalization

## Contract

2–4 ordered homogeneous unsigned outputs, independent fixed-width
arithmetic semantics, <=256 SSA nodes, 24 packed input bits in this campaign,
<=64 output bits. The first output occupies the least significant lane.
One shared combinational DAG, one registered result, all outputs computed
on the same cycle. No change to the board or wire protocol. Existing
single-output APIs retain their defaults; only explicit kernel factory
and result-width injection is added to the shared router and replay.
Every original output is independently evaluated and combined in the
reference fixture. The exact miter compares the entire packed vector,
not merely one root or a checksum.

## Candidate generation

Independent unshared source as baseline, Yosys RTL and both ABC recipes,
structural CSE, independent e-graph saturation, shared multi-root e-graph
saturation. Same G10 rewrite rules. Independent and joint arms each get
48 attempted rewrites per complete design (independent split over roots),
max four distinct RTL candidates including baseline. The same three
extraction objectives plus original optimized root form <=4 alternatives
per output. Both e-graph strategies enumerate at most 4^4=256 combinations,
lower with cross-root CSE and rank on actual shared DAG proxy cost
(area, depth, node count). This is bounded heuristic extraction, not
optimal DAG extraction. Graph work caps are per graph; CPU/RSS and attempt
counts retained; independent and shared graph work is not assumed equal.
All generated arms use the existing fixed training guard. External
strategies use the original selection policy and raw emitted outcomes
are always evaluated. No claim independent source stays unshared after
Yosys optimization.

## Verification and comparison

Eight fixed workloads, two boards, seven arms: 16 cells, 112 combinations.
2–4 outputs: shared bilinear terms, linear transforms, Boolean functions,
mixed logic, matrix-like, quadratics, FIR-like and independent control.
All candidates use exact finite-domain proof of all 2^24 assignments,
including externally emitted RTL. Every output lane is independently
mutated by +1 modulo 2^width and must be refuted. Real preflight proofs
before routing. Each routed design uses the unchanged protocol fixture
with full packed expected result; source-bound synthesis, route, pack,
artifact replay. New training seeds 907/929, holdout 953/977/997, vectors
31231/33247. Same target clocks, common wrapper identity per case and board,
strict native Pareto comparison. No promotion or reranking on holdout.
Any unqualified candidate/arm or missing cell remains red.

This is first multi-root evaluation, not broad industrial RTL or an
independent generated corpus. No measured physical performance, no
universal SOTA claim. Existing single-root results remain intact.
