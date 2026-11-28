# PCB engineering handoff — v1.9

## Contract and scope

The separate PCB Foundry is intended to consume an explicit, versioned
interface contract. The expected separate AetherPCBFoundry repository was
not accessible and repository search found no matching PCB project during
this implementation. Therefore this milestone implements the producer,
standalone consistency checker and interchange schema only. No receiving
PCB application, native KiCad schematic or routed PCB is claimed.

The scope is an existing FPGA development-module carrier, not a bare FPGA
board. The supported module profiles are the previously digitally qualified
Tang Nano 9K and iCEBreaker. The four named pins are **FPGA package pins**,
not module header pins. They describe the existing board's oscillator,
reset button and onboard USB-UART connections. They do not authorize any
new external connection. Do not directly drive the onboard BL702 or FTDI
UART pins from a Pico or other controller. Logic standards do not establish
module supply voltage, permissible current or unpowered-input tolerance.

## Export and inspect

    python -m host.portable --target fir --out build/portable-fir --execute
    python -m host.pcb_handoff --run build/portable-fir --board tang_nano_9k_usb --seed 42 --out build/pcb-handoff
    python -m host.pcb_handoff --check build/pcb-handoff

The source is a real portable qualification run directory. Choose an
explicit board and qualified seed. Use a fresh output directory. Custom
multi-accelerator configurations require the same --config JSON used to
produce the qualification run. An incomplete preview is rejected.
All reported boards and seeds are revalidated before the selected image
is exported, including source bytes, board and fixture identity, map,
timing, bitstream and ASC evidence where applicable. A mismatch fails
before creating the export directory.

The package consists of handoff.json, defined by
schemas/pcb-handoff-v1.schema.json, and the evidence/ directory. It contains
the selected source set, constraints, original trial report, portable report,
board UART fixture, mapped and routed artifacts, raw timing and bitstream.
Every included evidence file has a SHA-256 digest in the manifest.
The standalone --check command rechecks the mandatory profile and release
blockers, exact artifact membership, file digests and selected trial/design
and timing consistency. It does not reconstruct the omitted trials from
the summary. These checks detect inconsistent or accidentally altered
artifacts, not coordinated forgery by an adversary who can replace every
file and digest. They assume an exclusively controlled local directory
during export/check. No cryptographic CI attestation, device attestation,
electrical signoff or physical validation is claimed.

## Receiving side obligations

The PCB Foundry must treat the handoff as requirements only. Validate the
schema and evidence, then separately identify the exact physical module
revision, connector pin mapping, footprint and mechanical drawing.
Define power input, current budget, compatible voltage domains, direction,
unpowered behavior and permitted external interfaces from official component
documentation. Complete independent schematic ERC and board DRC, physical
acceptance, and explicit human manufacturing approval. The exporter always
sets manufacturing_authorized to false and preserves all seven blockers.
It neither invents missing supply or footprint details nor generates
manufacturing data. Existing board and computational RTL are unchanged.

## Verification

The portable workflow retains all three designs, two boards and three
routing seeds each. After each successful design qualification it exports
and rechecks both profiles, six actual-artifact packages in total.
Previous seven workflows and existing portability gates are retained.
New unit tests exercise successful mocked-tool export, incomplete qualification,
missing and altered files, unsafe manufacturing metadata, pin permissions,
wrong measurement, stale source/fixture and trial mismatch. The schema's
field contract is checked against an emitted package. No new local execution
is claimed because the current container lacks the exact working checkout
and HDL toolchain. Fresh CI must verify the changes.

Prior evidence: PR #11, run 46167690681, passed all 18 routing trials on
both board families. On iCEBreaker, the pipelined CPU uses worst-case
2123 logic cells and 7 DSPs, minimum fmax 27.089258 MHz; FIR uses 673 logic
cells and minimum 36.640774 MHz; multi uses 899 logic cells and minimum
33.384521 MHz. Tang Nano results are unchanged. These are digital tool
estimates; physical board operation is unverified.
