# Multi-FPGA qualification — v1.8

## Scope

Qualify an unchanged generated computational design on two different FPGA
families. The original Gowin pipeline, default board, explicit CPU image names,
clock constraint and existing workflows are retained. The second profile is
the standard iCEBreaker v1.0b-style iCE40UP5K SG48 board with onboard FTDI UART.
Verify the actual board revision and unmodified UART/button wiring before any
physical use. This milestone does not support arbitrary FPGA pin assignments,
automatic programming, multiple physically connected FPGAs or a distributed
hardware fabric.

| Profile | Device | Clock | Synthesis | Route | Pack |
|---|---|---:|---|---|---|
| tang_nano_9k_usb | GW1NR-LV9QN88PC6/I5 | 27 MHz | synth_gowin | nextpnr-himbaechel | gowin_pack |
| icebreaker_usb | iCE40UP5K-SG48 | 12 MHz | synth_ice40 -dsp | nextpnr-ice40 | icepack |

The iCEBreaker profile uses oscillator pin 35, active-low user button pin 10,
FPGA RX pin 6 and FPGA TX pin 9. These assignments were cross-checked against
the upstream IceStorm example PCF and Amaranth board definition:
- https://docs.icebreaker-fpga.org/hardware/icebreaker/
- https://github.com/YosysHQ/icestorm/blob/main/examples/icebreaker/icebreaker.pcf
- https://github.com/amaranth-lang/amaranth-boards/blob/main/amaranth_boards/icebreaker.py

The onboard FTDI link is the UART endpoint. Do not directly attach an external
driver to those FTDI-driven pins. Press and release the user button after
programming; the wrapper preserves the existing manually asserted two-cycle
reset-release contract. Neither this workflow nor the board CLI programs
hardware. Physical reset, electrical I/O, oscillator tolerances and
thermal operation are not qualified by the digital pipeline.

## Build and compare

    python -m host.board --board icebreaker_usb --target fir --out build/ice-fir --execute
    python -m host.portable --target cpu-pipelined --out build/portable-preview
    python -m host.portable --target multi --out build/portable-multi --execute

Use a fresh output directory and the previously pinned OSS CAD Suite.
host.board retains its existing default Tang Nano board and target.
host.portable supports cpu-pipelined, fir and multi; an optional --config
JSON file applies only to multi. Select one or both board IDs using --boards.
Default seeds: 42, 7, 101; default workers: 2. A one-board run may qualify
that profile but does not claim cross-family qualification. Preview does
not qualify anything.

Retargeting changes only top.sv and the physical constraints. All common
non-wrapper RTL is hash-identical between boards. Before device routing,
the portability runner adapts the existing UART testbench to instantiate
the actual board top (including the active-low reset wrapper) and use the
rounded oscillator-specific UART divisor, 234 or 104 clocks per bit.
The testbench uses synchronous cycle timing rather than real elapsed
nanoseconds. Both boards retain the same 115200 baud frame/protocol and
application arithmetic. The existing direct RTL and standalone/multi
verification workflows remain required.

## Evidence and comparisons

The iCE40 flow emits mapped.json, routed.json, routed.asc, timing.json and
image.bin; Gowin retains the existing image.fs. Each requested seed must
pass timing at the respective real oscillator constraint. A map can be
reused only with matching board, device, family, source hashes and synthesis
command. The portability runner rechecks source bytes, netlist structure,
mapping digest, timing evidence and bitstream digest; for iCE40 it also
checks the ASC header and digest. These are consistency checks, not a
complete bitstream decoder, cryptographic attestation or external I/O
timing signoff.

Native resources must not be directly equated: iCE40 logic cells combine
LUT/carry/flip-flop resources whereas the Gowin report distinguishes
LUT4 and DFF. The iCE40 summary preserves ICESTORM_LC, ICESTORM_DSP,
ICESTORM_RAM and ICESTORM_SPRAM counters and their capacities; the Gowin
summary preserves LUT4, DFF, MULT9X9, MULT18X18, MULT36X36, BSRAM and
RAM16SDP4. Full unmodified native timing reports retain additional types.
Resource utilization is assessed against each device's own capacity;
there is no cross-family Pareto ranking or speedup claim. All requested
boards and seeds must qualify for an executed successful comparison.

## Qualification plan

CI runs three parallel workload jobs: pipelined CPU, fixed FIR and the
existing three-accelerator image. Each verifies both board-specific UART
fixtures, then executes three routing seeds on each board (18 routed
trials). All seven earlier workflows remain unchanged and required.
The new code and regression tests are submitted for fresh CI. The earlier
local working checkout and HDL tools are unavailable; no new local test,
coverage, device fit, timing or physical performance results are claimed.
Failure tests cover missing resources, weak clock constraints, wrong
device evidence, corrupted sources/netlists/ASC/bitstream and timing
records, empty images, unavailable tools and failed simulations.

The pipelined CPU is an ambitious first portability target: iCE40UP5K
has eight hard DSP blocks and a different logic architecture; its actual
fit and timing must be established by the tools, not assumed from the
Gowin results. The iCE40 synthesis policy enables DSP inference. If a
target does not fit, report it as failed and repair the actual bottleneck;
do not weaken timing or omit the target.

## Previous consolidated evidence

PR #10 (run 46166709009) qualified all four CPU candidates on the original
Gowin profile. ADD-XOR was selected: 17 to 13 training instructions,
22 to 19 held-out instructions, 2360 LUT4 and worst-case 42.372879 MHz.
The fresh reference used 2279 LUT4 and 42.951637 MHz. These are not
physical execution-speed measurements. PCB integration is the next
milestone after the second-family gate passes.
