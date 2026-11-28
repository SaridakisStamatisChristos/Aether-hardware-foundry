# Aether Hardware Foundry 1.0 RC — release contract

## Scope

The existing AHL-16, expression compiler, specialized reduction kernels, Pico client and FPGA source-generation paths are retained. The new Studio integrates them via a CLI and optional Tk desktop interface. No device or external account is necessary for structural exploration. This is a release candidate, not an FPGA-qualified release.

## Run

Python 3.10+; use Python 3.12 for CI. From the project root:

```sh
python -m host.studio_gui
python -m host.studio --ledger build/experiments.sqlite3 evolution 'a*b+a*c' --width 8 --out build/factor
python -m host.studio --ledger build/experiments.sqlite3 history
python -m host.studio replay build/factor
python -m host.studio --ledger build/experiments.sqlite3 benchmark --kind fir --width 8 --length 4 --coefficients 1 -2 3 4 --budget multiplier_slots=0 --out build/fir
python -m host.studio --ledger build/experiments.sqlite3 deploy --kind dot --width 8 --length 4 --out build/device
```

Each build needs a **new output directory**. Use `--execute` to require Icarus Verilog, vvp and Yosys; non-passing stages produce a nonzero CLI exit. Existing standalone commands remain available, including more specialized tuning options not exposed by the GUI. Install Tk using the OS package manager if needed. On Linux, `xvfb-run -a python -m tests.gui_smoke` tests the real GUI with a virtual display.

## Evolution engine

The genotype is the validated fixed-width unsigned SSA DAG, including the complete input interface. Mutation rewrites a single node and reconstructs the graph with CSE and dead-node elimination. Operators: associative regrouping, common-factor extraction, arithmetic distribution, De Morgan transformations, constant multiplication via nonadjacent signed digits, and doubling via a fixed shift. Every operator preserves modular arithmetic or pointwise bitwise semantics; shifts are never treated as unrestricted integer division. Signed-digit terms at shift >= width vanish in the residue ring.

Search uses a bounded seeded population, a Pareto archive (area proxy, operator depth, operator count) and diversity sampling. It is mutation-only, not crossover-based; no optimality claim. Limits: 32 generations, 32 population, 512 attempts, 2048 randomized samples per candidate. Candidate size is capped by the previous 256-node IR. A generation with no new candidate terminates the search; this can miss distant improvements. Every unique candidate undergoes differential testing against the ORIGINAL circuit: exhaustive when total input bits <=12; otherwise seeded boundary and random cases. A mismatch aborts the run. The ordinary Python tests also compare mutations against separately written arithmetic expressions.

The structural area proxy weights each multiplier by width², add/sub by 2×width, other logic by width and fixed shifts by zero. This is a search heuristic, NOT a LUT/DSP count or physical delay. The depth is an operation count along a dependency path, not a timing estimate. Export includes the initial comparator and up to eight nondominated candidates, with exact IR, parent, rule, seed, settings, costs, differential evidence, and SHA-256 digests. The generated self-checking RTL testbench and SAT miter use the original baseline. Only candidates whose compile, simulate, equivalence and synthesis gates pass can be selected by generic Yosys cell count; this is not target-mapped FPGA area. The selection is only among exported candidates. `replay` re-executes the deterministic software search and compares its record and generated RTL byte-for-byte, not external-tool statuses.

## Persistence and evidence

The SQLite ledger uses unique output paths, an immediate write transaction and update/delete/replace-denying triggers. Identical records are idempotent, including concurrent callers. It records SHA-256 of all regular files; added, deleted, modified and symlinked artifacts (including a replaced root directory) invalidate integrity; special nonregular entries are rejected. The ledger is local, not signed or tamper-proof against database administrators. Experiment paths are absolute and tied to the machine; moving a package requires re-indexing. Files should not be edited while a run is being indexed. A recorded failure remains a failure, never promoted by later runs. External tools can fail independently of software tests. Export the entire experiment directory to preserve evidence.

## AGI Glyph declarative assurance contract

Grounding: α = software correctness gate passed; β = external RTL and equivalence gates passed; δ = target FPGA mapping/timing and board integration passed; γ = hardware-qualified release permitted. All are propositions. The formula expresses a necessary condition, not an observation or proof of the gates. Manually checked against the documented syntax; no glyph interpreter was executed.

```text
α∷ℙ
β∷ℙ
δ∷ℙ
γ∷ℙ
γ⇒(α∧β∧δ)
```

## Evidence status

OmO: native recursive fallback (no runtime tools exposed); Trillion ACO/assurance, Full IT Company engineering routing, Godmode depth guidance and AGI Glyph contract were applied in the same context. No external workers or independent certification authority were spawned. Reproduction, adversarial testing and integration checks are separate test passes.

- Software and GUI gates: see `evidence/pytest-v1.0rc.txt`, `evidence/coverage-v1.0rc.txt`, `evidence/gui-v1.0rc.txt`.
- RTL tools: unavailable in this environment. Apt update timed out. Example external stages record unavailable/not-run. CI definition expanded but no remote run was performed.
- FPGA mapping, timing, power and physical Pico wiring: not verified.
- General-purpose algorithm compilation and arbitrary behavioral synthesis remain outside the supported language. GUI is a compact local control surface, not a schematic editor.

## Adversarial repair campaign 1

- Baseline: d9e2400. Seven new regression cases failed on the original code (ledger replacement/root symlink/FIFO, missing/malformed/wrong-top netlists, and missing controller source hashes). All pass after repair.
- Generated source is emitted as UTF-8 bytes with LF newlines to preserve hashes/replay across Windows and Linux. A Windows CI job exercises artifact generation and deployment.
- The CPU vector generator additionally tests all 65,536 instruction encodings from reset state, observing the destination register. This does not exhaust all register states. UART tests exercise reset in partial receive and response transmit.
- Four curated RTL mutants must compile and fail the expected simulation assertion. This is not exhaustive mutation coverage.
- Local Python evidence: 357 passing tests, 97% combined statement/branch coverage, 285,828 generated command vectors. New HDL and Windows jobs require remote CI execution. Physical FPGA mapping, timing, power and hardware validation remain open.
