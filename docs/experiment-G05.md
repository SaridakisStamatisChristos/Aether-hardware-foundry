# G05 — one extra candidate rule, no new architecture

## Prior result

G03/G04 were merged in 9037c0cd1e179cb9ebf2b619816f004f948e6354.
G04's direct rectangle rule won the iCE40 four-product case: 734 -> 614
LC, 34.8359 -> 39.7219 MHz minimum estimated Fmax across two holdout
seeds. It did not qualify an improvement on the Gowin six-product case,
where existing BFS won. The new rule remains experimental.

## Question and preregistered protocol

Can one reserved rectangle candidate complement existing BFS without
increasing its four-candidate or 48-attempt maximum? Compare unchanged
production BFS against the hybrid. The hybrid runs the bounded direct
scan once, subtracts its site inspections from the search budget, and
uses the remainder for existing BFS. Reserve one slot for the direct
bank's highest-ranked non-incumbent result if available; fill the rest
with BFS candidates in their existing order, deduplicating by typed IR
signature. No adaptive retuning, no second round, no fallback after
holdout, no new production modules. Attempt units are not measured CPU
time; scanning and mutation are distinct operations.

All cases use six-bit unsigned modular expressions. Known G04 cases
are replicated with new training/holdout seeds. New cases deliberately
target a strict mixed hardware cone and a no-rectangle control; they
are not a representative sample of arbitrary workloads.

| Case | Expression | FPGA | Placement |
|---|---|---|---|
| ice-2x2 | a*b+d*c+a*c+d*b | iCE40 | full |
| gowin-2x3 | (a*b+d*c+a*c+d*b+a*e+d*e)^(f+5) | Gowin | mixed |
| ice-mixed-fresh | (a*b+d*c+a*c+d*b)^(e+9) | iCE40 | mixed |
| gowin-control | a*11+b*3 | Gowin | full |

Training route seeds 101,131; holdout 223,257. Training vector seed
7109, holdout 8101, search seed 31007. At most four candidates per arm,
48 search attempts, 12 logical route records per arm. Shared candidates
are routed once but charged independently to each arm. Frozen selection,
native resource ceilings, Pareto dominance and qualified holdout remain
unchanged. Use the same fixed-wrapper experiment runner as G04, with
exact Yosys MiniSAT proof for ordinary candidates, word-level Z3 for
the direct candidate, and both negative-control miters required SAT.
Retain all reports and failures. No physical deployment.

A narrow positive result justifies additional experiments, not automatic
production promotion. A negative result leaves the existing engine intact.
