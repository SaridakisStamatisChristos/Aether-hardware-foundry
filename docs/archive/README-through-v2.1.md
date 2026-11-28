# Historical README — through v2.1

> Archived from commit d9b708cb2665b738b96c4a28f49467a20e3c9126. The original text below retains its historical release status and dated claims. Relative documentation paths are resolved from the repository root in the original version; use the [current README](../../README.md) for updated navigation and evidence.

# Aether Hardware Foundry 2.1 — adaptive experiments

Generate a bounded follow-up plan from sealed research evidence, prioritizing the weakest timing margin and testing unused routing seeds without changing the workload or training/holdout split. See [adaptive experiments](docs/ADAPTIVE_EXPERIMENTS.md).

```sh
python -m host.adaptive --ledger build/research-ledger.db --parent CAMPAIGN_ID --out build/adaptive --budget 6
python -m host.adaptive --ledger build/research-ledger.db --check build/adaptive
```

## v2.0 — research campaign foundation

Run bounded multi-engine hardware experiments from one versioned plan, with dependency gates, digital qualification, PCB handoffs and a sealed experiment ledger. See [research campaigns](docs/RESEARCH_CAMPAIGNS.md). No automatic hardware programming or manufacturing.

```sh
python -m host.campaign --plan examples/campaign.json --out build/research-preview --ledger build/research-ledger.db
# With the pinned toolchain, add --execute and use a fresh output directory.
```

## v1.9 — PCB engineering handoff

Export verified digital FPGA artifacts into a versioned, machine-readable module-carrier requirements package. The exporter revalidates the portable qualification run, binds the selected firmware and pin constraints, and explicitly blocks manufacturing. See [PCB handoff](docs/PCB_HANDOFF.md).

```sh
python -m host.portable --target fir --out build/portable-fir --execute
python -m host.pcb_handoff --run build/portable-fir --board tang_nano_9k_usb --seed 42 --out build/pcb-handoff
python -m host.pcb_handoff --check build/pcb-handoff
```

This is the Hardware Foundry side of the interchange contract, not a native KiCad PCB generator. Physical testing and PCB engineering remain separate requirements.

## v1.8 — multi-FPGA target support

The portability runner qualifies the same computational RTL on the Tang Nano 9K (Gowin) and iCEBreaker iCE40UP5K (Lattice). Board-specific wrappers, oscillator frequencies, constraints, tools and native resource units are kept separate. See [multi-FPGA qualification](docs/MULTI_FPGA.md).

```sh
python -m host.portable --target cpu-pipelined --out build/portable-preview
python -m host.portable --target multi --out build/portable-routed --execute
python -m host.board --board icebreaker_usb --target fir --out build/ice-fir --execute
```

The existing Tang Nano CLI defaults remain unchanged. Both families passed all 18 routing trials in run 46167690681; neither board has been physically tested.

## v1.7 — joint algorithm–hardware optimization

The new co-optimization runner compares a freshly built reference CPU with bounded, training-selected fused-instruction variants, retaining distinct held-out programs for validation and reporting. Selection uses instruction count, routed resources and timing, with an explicit LUT4 budget. See [joint optimization](docs/COOPTIMIZATION.md).

```sh
python -m host.coopt --training examples/fusion.json --holdout examples/fusion-holdout.json --out build/coopt-preview
# With the pinned FPGA toolchain, add --execute.
```

## v1.6 — workload-specific instruction discovery

The ISA discovery runner mines a bounded corpus of straight-line AHL-16 assembly, evaluates 25 ordered register-operation pairs, rewrites non-overlapping same-register pairs and generates an isolated extended pipelined CPU. The historical CPU and ISA remain unchanged. See [instruction discovery](docs/ISA_DISCOVERY.md).

```sh
python -m host.isa_discovery --corpus examples/fusion.json --out build/fusion-preview
# With the pinned FPGA toolchain:
python -m host.isa_discovery --corpus examples/fusion.json --out build/fusion-routed --execute
```

This is a static corpus optimizer, not a general control-flow compiler. Physical board validation remains pending.

## v1.5 — multi-accelerator images

Compose two to sixteen independently generated mathematical accelerators behind one USB-UART protocol endpoint. The configuration fixes names, opcode assignments, arithmetic and architecture; a generated manifest and MicroPython-compatible client identify the image. See [multi-accelerator systems](docs/MULTI_ACCELERATOR.md).

```sh
python -m host.multi --config examples/multi.json --out build/multi-preview
# With the pinned FPGA toolchain:
python -m host.multi --config examples/multi.json --out build/multi-routed --execute
```

This produces a standalone accelerator image, not a CPU-plus-accelerator SoC or automatically programmed hardware.

## v1.4 — exact datapath optimization

The optional `--optimized` discovery bank adds sparse modular trees with source-order and width-aware grouping, output-observable bit widths, and valid-only internal reset control. New candidates must pass bounded RTL equivalence against the full-width reference tree before device qualification. See [datapath optimization](docs/DATAPATH_OPTIMIZATION.md).

```sh
python -m host.discovery --kind dot --width 4 --length 2 --fraction 1 --output-width 3 --optimized --out build/narrow-dot
```

## v1.3 — automatic accelerator discovery

The new discovery runner enumerates all supported folded lane counts, tree and compact-tree implementations for a typed kernel, verifies a common workload and evaluates routed FPGA resources and timing across fixed seeds. See [accelerator discovery](docs/ACCELERATOR_DISCOVERY.md). Preview does not assert device qualification; real qualification requires the pinned tools and `--execute`.

```sh
python -m host.discovery --kind fir --width 8 --length 3 --fraction 3 --coefficients 0 -7 8 --out build/discovery-preview
```

## v1.2 — hardware acceptance

New repeatable AHL-16 acceptance runner (model loopback by default). It checks
every framed response against the reference model, deliberately exercises error
statuses, records a reproducible transcript digest and measures host round-trip
latency. See [hardware acceptance](docs/HARDWARE_ACCEPTANCE.md). Actual physical
board acceptance remains pending.

```sh
python -m host.acceptance --out acceptance-loopback.json
# After independently confirming the exact board and loading the qualified CPU:
python -m host.acceptance --port COM5 --allow-overwrite --out acceptance-board.json
```

The latter deliberately replaces all 64 program words and CPU state. Use an
exclusive serial connection and never retry an ambiguous transaction automatically.

## v1.1 — pipelined CPU default

**Digital FPGA qualification:** the pipelined AHL-16 CPU qualified on all three routing seeds (42, 7, 101). The prior reference and compact CPU remain available under their original explicit target names.

| Worst-case routed metric | Reference | Pipelined |
|---|---:|---:|
| LUT4 | 5895 | 2279 |
| DFF | 1555 | 895 |
| Fmax (MHz) | 29.0740 | 42.9516 |

Evidence: [physical comparison, run 46144322484](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46144322484), tested head 7f6c27c. These are digital tool estimates, not measured board performance or instruction throughput. Physical hardware qualification is pending.

Build the promoted default image using the pinned OSS CAD Suite:

```sh
python -m host.board --out build/cpu-default --execute
python -m host.board --target cpu --out build/cpu-reference --execute
python -m host.board --target cpu-compact --out build/cpu-compact --execute
```

The explicit `cpu-pipelined` target is identical to the default. The older `cpu` name deliberately remains the reference target so archived commands and comparisons keep their meaning. See [board qualification](docs/BOARD_QUALIFICATION.md) and [physical optimization](docs/PHYSICAL_OPTIMIZATION.md).

Start the local Studio with `python -m host.studio_gui` or `python -m host.studio --help`. See [Foundry Studio](docs/FOUNDRY_STUDIO.md).

The historical v0.8 source-release notes below describe their original evidence boundaries; the current board qualification above supersedes their dated synthesis-status statements.

---

# Aether Hardware Lab v0.8 (resource optimization, benchmarking and UART accelerator source preview)

A small, local-first algorithm/hardware co-design laboratory. The Pico is a controller and test instrument; the FPGA implements physical digital logic. This is a source release, not a validated bitstream or fabricated ASIC.

## Quick start (no hardware)

From the project directory (Python 3.10+):

```sh
python -m venv .venv
# Windows: .venv\Scripts\activate ; Linux: source .venv/bin/activate
python -m pip install pytest
python -m pytest -q
python -m host.cli
python -m tests.gen_vectors
```

Expected reference-model output: `Backend: REFERENCE MODEL (not RTL)` followed by `Factorial: 120`. This is not a measurement of FPGA performance. For RTL verification on Ubuntu/WSL:

```sh
sudo apt-get update && sudo apt-get install -y iverilog yosys make
make verify
```

The GitHub Actions workflows now execute remote regression, RTL, and FPGA qualification checks. `make rtl` runs command-vector differential tests and real UART waveform testbench. `make synth` performs generic Yosys synthesis and structural checking, not FPGA placement/routing/timing closure.

## New: assembly and debugger

```sh
python -m host.cli --asm examples/factorial.asm --listing
python -m host.cli --asm examples/factorial.asm --breakpoint 3
python -m host.cli --port COM5 --asm examples/factorial.asm --limit 1000
```

The assembler supports all ISA instructions, case-sensitive labels, comments and explicit `.word` data. A debugger load overwrites all 64 words (HALT padding), checks every word, and resets CPU state. Breakpoints stop before executing the instruction. A poisoned session cannot be reused after a transport or response failure; do not reconnect blindly after an uncertain command. See `docs/TOOLCHAIN.md`.

## Experimental expression-to-RTL compiler

```sh
python -m host.circuit '(a*b+c) ^ (a>>3)' --width 16 --out build/my-circuit
```

Generates a standalone combinational SystemVerilog module and self-checking testbench. Widths 1–64, unsigned wrap at every intermediate node. Common subexpressions are shared. This is a restricted arithmetic/bitwise expression compiler, not a general Python-to-hardware compiler. Generated RTL has not yet been compiled or synthesized locally. `make generated` executes the generated simulation and generic synthesis fixtures when EDA tools are installed.

## Optimizing hardware foundry (v0.3/v0.4)

```sh
python -m host.foundry '((a*8)+0)^((b-b)|0)' --width 16 --out build/first-foundry
# Use a NEW directory for external execution:
python -m host.foundry '((a*8)+0)^((b-b)|0)' --width 16 --out build/first-eda --execute
make foundry
```

The validated IR supports constant folding, algebraic identities, common subexpression elimination, power-of-two multiplication lowering and dead-node elimination. It preserves the original port contract. The example reduces 5 operator nodes to 1 (a fixed shift), not a measured FPGA speedup. Reports distinguish exhaustive or sampled software differential checks, external RTL compile/simulation, SAT equivalence and baseline/optimized generic synthesis. Every missing or failed tool is visible, and `--execute` fails closed. A new output directory is required to avoid stale evidence. See `docs/TOOLCHAIN.md`.

## Architecture exploration and algorithm-specific accelerators (v0.5/v0.6)

```sh
python -m host.explore --kind dot --width 8 --length 8 --fraction 3 --out build/dot
python -m host.explore --kind fir --width 8 --length 3 --fraction 4 --coefficients -128 16 127 --out build/fir
make explore
```

Generates folded resource-sharing and fully pipelined tree architectures for dot products, sum-of-squares and fixed-coefficient FIR windows. Supports signed/unsigned fixed-point data, exact accumulation, explicit wrapping, deterministic cycle-scoreboard tests, structural Pareto selection and optional external simulation/synthesis. The original standalone modules remain available; v0.8 can generate a separate UART-controlled image for kernels within the fixed-frame limits. No arbitrary source-language compiler or physical FPGA timing/resource claim. See `docs/ARCHITECTURE_EXPLORATION.md` for precise semantics, examples and limitations. The supplied demo reports the actual missing HDL tools.

## Resource optimization and fair benchmarking (v0.7/v0.8)

```sh
python -m host.benchmark --kind fir --width 8 --length 8 --fraction 4 --coefficients 0 1 -1 8 -8 7 -7 0 --count 64 --budget multiplier_slots=0 --out build/bench
python -m host.deploy --kind dot --width 8 --length 4 --architecture folded --lanes 1 --out build/uart-dot
make benchmark deploy
```

Exact per-stage interval sizing and signed-digit constant multiplication lowering generate a compact tree candidate without changing the external arithmetic or timing contract. Benchmarks deliver identical ordered workloads to each candidate and report model cycles, result digests and structural resource budgets. The generated UART image supports up to 32 packed input bits per port and 64 result bits; it replaces the CPU image rather than operating as a dynamic overlay. See [resource, benchmark and deployment guide](docs/RESOURCE_BENCHMARK_DEPLOY.md). Real RTL and digital mapping have run in CI for the qualified board targets; physical electrical validation remains outstanding.

## Architecture

- `rtl/engine.sv`: AHL-16, a custom 16-bit instruction-set CPU with eight writable registers, 64 words of program storage, externally controlled stepping, sticky halt/fault, and independent combinational accelerators.
- `rtl/uart.sv` / `rtl/lab_top.sv`: asynchronous serial receiver with two-flop synchronizer, transmitter, framing, CRC-8 and command dispatch.
- `pico/`: MicroPython UART controller and common protocol. Supports original Pico and Pico 2 families with the matching MicroPython firmware. No SDK or C compiler needed for this path.
- `host/`: executable reference model and direct USB-UART client (optional `python -m pip install pyserial`).
- `tests/`: model, fault, randomized arithmetic, RTL differential and serial-link tests.
- `rtl/engine_pipeline.sv`: promoted board CPU with synchronous RAM fetch, registered operands and serialized command completion.
- `boards/tang_nano_9k_usb/`: board constraints for the onboard BL702 USB serial interface, used in digitally qualified bitstreams.

## Bring-up order

1. Run `make verify` and resolve any RTL or synthesis failures.
2. For a Tang Nano 9K, create a Gowin project for the exact chip printed on the board. Add the three RTL files and board `top.sv`, choose `tang_nano_9k_usb` as top, import `pins.cst` and `timing.sdc`. Check the board revision and pin voltages first. Synthesize, place, route and confirm 27 MHz timing closure and resource fit before programming SRAM. Press the active-low reset button after programming. The USB-UART path uses the onboard BL702; run `python -m host.cli --port COM5` (replace with actual port) after installing pyserial. No Pico required for this first hardware check.
3. For the Pico link, instantiate `lab_top` in a board-specific wrapper with a verified clock, reset, and two **free** UART pins in a 3.3 V bank. Do not connect the Pico to the onboard USB-UART pins driven by the BL702. Select the external header pins using the exact board schematic; no unverified header pin mapping is provided here.
4. Power both boards separately by USB. With power off, connect common GND, Pico GP0 (TX, physical pin 1) to verified FPGA RX, Pico GP1 (RX, physical pin 2) to verified FPGA TX. Never connect 5 V or the two 3.3 V supply rails together. Verify both IO bank voltages (use proper level shifting if different); avoid driving unpowered boards. Apply FPGA reset after power-up.
5. Flash matching official MicroPython UF2, then copy `pico/protocol.py` and `pico/main.py` onto the Pico root using Thonny or mpremote. Reboot; serial REPL should print `Hardware lab factorial: 120` only if all demo checks pass.

Device-specific placement/routing and internal timing have been verified in CI. Physical board operation, UART tolerances, electrical compatibility, and Pico execution remain untested. The image is not an electrical compatibility certification.

## Milestones (target, not completed claims)

- Nov 28: source baseline, software model, tests, protocol, assembler/debugger, initial expression compiler and bring-up guide.
- Nov 29: RTL simulation, synthesis and repairs; choose/confirm FPGA board.
- Nov 30: board-specific timing and pin verification, USB UART then Pico hardware smoke test if boards are available.
- Dec 1 onward: burst transport, hardware benchmarking, more accelerators, fixed-point kernels and algorithm-specific experiments.

## References

- Raspberry Pi Pico documentation: https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html
- Sipeed Tang Nano 9K: https://wiki.sipeed.com/hardware/en/tang/Tang-Nano-9K/Nano-9K.html
- Sipeed USB-UART example: https://wiki.sipeed.com/hardware/zh/tang/Tang-Nano-9K/examples/lushaylabs/2_debugging_uart/debugging_uart.html
- Sipeed button/clock reference: https://github.com/wisstock/tang-dev (secondary reference; verify against schematic)

See `docs/ISA_PROTOCOL.md` and `docs/VERIFICATION.md` for precise contracts and evidence.
