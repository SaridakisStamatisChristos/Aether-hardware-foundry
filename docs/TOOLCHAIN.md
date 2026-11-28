# Toolchain contracts (v0.2 / experimental v0.3)

## Assembly

One instruction per line. `;` and `#` begin comments. An optional `label:` defines the address of the next word. Labels are case sensitive, instructions and register names are case insensitive. Operands are comma separated. Unsigned decimal (including leading zeros), hexadecimal `0x`, and binary `0b` literals are accepted. There is no implicit truncation. `.word` inserts a literal 16-bit word including intentionally invalid instructions. At most 64 words. Numeric jumps may target unfilled program memory, which the debugger pads with HALT. Invalid assembly raises a line-numbered exception before connecting to hardware.

## Debugger

`Debugger(call)` requires an exclusive, synchronous, one-request-at-a-time callable matching ISA protocol v1. The host checks protocol identity before using the device. `load(words)` validates the full image locally, writes all 64 words, reads all 64 back and checks CPU reset/state. It is not atomic across the serial link: a failing load may leave a partially changed program. The session is then poisoned. The old program is not preserved on failure.

`state()`, `registers()`, `step()` and `run(limit)` are available. `run` returns `halt`, `fault`, `breakpoint`, or `limit`; breakpoints are checked before step execution. To step past a breakpoint, call `step()` or remove it. A single-step command on a halted CPU does not execute a new instruction. State/regs snapshots are coherent only under exclusive control; no asynchronous execution exists in ISA v1. No automatic replay after ambiguous response. Explicitly reset/recover the physical transport and establish a known program/state before opening another session. No thread safety, sequence number or exactly-once claim.

## Expression compiler

The accepted expression subset consists of ASCII identifiers starting with a letter, nonnegative integer literals fitting the selected width, binary `+ - * & | ^`, unary `~`, and shifts `<< >>` with a literal count from 0 to width-1. Every intermediate result is reduced modulo 2^width. Right shift is logical. Identifiers are input ports prefixed with `in_`, sorted lexicographically. Output is `result`. Constant-only circuits are permitted. A bounded AST is interpreted structurally, never executed. Limits: 4096 characters, AST recursion depth 64, 16 input ports, 256 unique DAG nodes, 10,000 testbench vectors. Identical subexpressions share a node. No division, branches, memory, floats, signed arithmetic, general Python or automatic pipeline scheduling. The generated circuit is not yet attached to the UART accelerator protocol and has no board-specific pin assignment.

`python -m host.circuit '(a*b+c) ^ (a>>3)' --width 16 --out build/example` emits `generated_circuit.sv` and `tb_generated.sv`. Run `iverilog -g2012 -s tb_generated -o build/example/sim build/example/generated_circuit.sv build/example/tb_generated.sv` then `vvp build/example/sim`. Generic synthesis: `yosys -p 'read_verilog -sv build/example/generated_circuit.sv; synth -top generated_circuit; check -assert; stat'`. These commands require installed tools and do not establish device fit or timing.

## Evidence boundaries

Python tests exercise the compiler's unsigned arithmetic against separately written arithmetic expressions; generated testbench expected results come from the compiler evaluator and are not an independent hardware proof. Exhaustive ISA word round-trip checks are software checks, not RTL coverage. The Pico firmware is tested under CPython using simulated UART and clock functions, not physical MicroPython. CI gates are supplied, not remotely executed.

## v0.3/v0.4: foundry pipeline

`python -m host.foundry '((a*8)+0)^((b-b)|0)' --width 16 --out build/new-run --execute`

The `--out` directory must not already exist. Without `--execute`, the compiler produces source, testbench, formal miter and a report, without claiming external tools ran. With it, any non-passing external stage makes the CLI exit nonzero. Tool timeouts are per invocation (`--timeout`, seconds); external commands use fixed arguments and no shell. Install Icarus Verilog and Yosys and ensure their executables are on PATH. The toolchain records raw logs and SHA-256 hashes of the four HDL inputs; it does not pin the locally installed tool versions.

The IR is a topologically ordered, immutable, uniform unsigned bit-vector SSA DAG. `validate` checks widths, names, node arity, legal constants and shifts, and backward-only references. It accepts dead nodes and unused input ports. `optimize` folds constants modulo 2^width, removes identity operations, simplifies identical operands and double NOT, canonicalizes commutative operands, interns equal nodes, replaces multiplication by a positive power of two with a fixed shift, and prunes unreachable nodes. The original interface (including unused ports) is retained. The optimizer does not change arithmetic width, reorder noncommutative operators, or assume unbounded integer arithmetic.

The differential gate enumerates every possible input when total input bits <= 12, otherwise tests four deterministic edge cases plus seeded random vectors. An independently generated expression oracle is used in the Python tests. The emitted testbench uses the **baseline** model's expected values against optimized RTL. The formal miter compares emitted baseline and optimized modules; Yosys SAT is configured to prove `mismatch=0` for all input values. This proves equivalence between RTL variants only if the external checker actually succeeds; it is not proof of the reference compiler or FPGA timing.

Generic Yosys synthesis is configured for baseline and optimized variants separately. Reported netlist cell counts are generic mapped cells, not physical LUTs, DSP blocks, placement or measured performance. IR depth is operator-chain depth, not a timing prediction. `make foundry` runs four fixtures with new output directories each time. The existing CPU, protocol, Pico firmware, and legacy expression CLI are unchanged.
