# Tang Nano 9K device qualification

This milestone extends generic RTL verification to device-specific Gowin synthesis,
placement, routing and bitstream generation. It deliberately does not program any
hardware or claim an electrically qualified board.

## Supported target

GW1NR-LV9QN88PC6/I5 with the GW1N-9C silicon variant. Confirm the physical part and
silicon marking before use. The existing USB-UART profile uses the onboard BL702:
clock 52 (27 MHz, 3.3 V), reset button 4 (1.8 V, active low), FPGA RX 18 and TX 17
(3.3 V). Do not wire a Pico directly to the onboard UART signals; the Pico carrier
needs a separate verified external-pin profile. Manually press reset after loading.

References:
- https://wiki.sipeed.com/hardware/en/tang/Tang-Nano-9K/Nano-9K
- https://github.com/YosysHQ/apicula/blob/master/examples/tangnano9k.cst
- https://github.com/YosysHQ/apicula/wiki/Nextpnr%E2%80%90Himbaechel-Gowin

## Build

Install the OSS CAD Suite with Yosys, nextpnr-himbaechel and gowin_pack. CI uses
the 2026-11-25 Linux x64 archive, checking the published SHA-256 digest before
extraction. Activate its environment and run:

    python3 -m host.board --target cpu --out build/cpu-9k --execute
    python3 -m host.board --target fir --out build/fir-9k --execute

Without --execute only the source and preliminary report are generated. CPU uses
the complete AHL-16 serial lab. FIR uses a signed 8-bit, three-element compact tree
with fraction=3 and coefficients (0,-7,8). Both reuse the same pin and reset profile.

Each output directory must be new. A tool failure or invalid/missing artifact
prevents downstream execution. A passing build must contain the device-mapped
netlist, routed design, nonempty timing/utilization report, and nonempty .fs
bitstream. All reported internal clock constraints and achieved frequencies must
meet the 27 MHz target; over-budget resources fail the gate. The report records
source and bitstream hashes, commands and stage results. Tool logs and raw reports
are retained. The nextpnr --freq target is for internal clock timing, not a complete
external I/O timing or CDC sign-off.

No programming is automatic. A report's qualified field denotes only the digital
build gate. Physical validation remains not_run. A physical acceptance campaign
must verify the exact board revision, reset, USB-UART operation, arithmetic and
accelerator vectors, repeated transactions and power/thermal behavior. No generic
FPGA resource estimate should be described as measured board performance.

## CI

Tang Nano 9K qualification runs both targets independently, retains failure
artifacts and does not permit timing failures. The previous hardware verification
workflow remains mandatory and unchanged. Twenty-two new Python tests exercise
the runner and its failure gates using controlled fake tool outputs; only the real
FPGA workflow can establish device fit and timing.

## CPU utilization repair (CI run 46140927799)

The FIR target completed mapping, routing, timing verification and bitstream
packing (66.769 MHz reported internal fmax). CPU mapping and nextpnr routing
returned success, but the report validator rejected DUMMY_CELL, an internal
Gowin DSP packing placeholder with no independent physical capacity.
The pinned upstream implementation creates these cells as DSP cluster children:
https://github.com/YosysHQ/nextpnr/blob/dffbd712/himbaechel/uarch/gowin/pack_dsp.cc

Only the exact DUMMY_CELL entry with zero available capacity is exempt from the
capacity comparison. Nonnegative integer counts remain mandatory, all actual
resource capacities and clock constraints remain enforced, and at least one
positive-capacity physical resource is required. Raw utilization counts are
retained without modification. Ten regression cases cover the accepted
placeholder and rejected malformed/over-budget reports. CPU bitstream
qualification requires a fresh successful CI run.
