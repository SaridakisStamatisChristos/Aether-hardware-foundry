# Multi-accelerator hardware systems — v1.5

## Scope

Compose 2..16 independently generated reduction kernels into a single
standalone Tang Nano 9K UART image. This is static composition; there is no
dynamic reconfiguration, CPU integration, shared execution scheduler, streaming
DMA, or simultaneous externally submitted transactions. Each kernel has its
own datapath. The serial transport and dispatch logic are shared. The resource
fit of any particular configuration is decided by the actual device tools,
not by the maximum manifest size.

The JSON configuration is an ordered list. Each entry has a unique name,
a Kernel specification and an architecture: folded (optional lanes, default
1), tree, compact, datapath_source, or datapath_width. The existing kernel
validation enforces typed fixed-point and signedness semantics; each UART
operand is at most 32 packed bits and the result at most 64 bits.
The example contains the area-selected compact dot, the sparse FIR
source-order datapath, and a folded unsigned sum of squares. This choice is
a demonstration, not an optimal joint architecture search.

## Interface

The existing 11-byte request and response frame, CRC8 and 115200 baud
transport remain unchanged. PING (0x00, zero arguments) returns a 64-bit
configuration identity. Consecutive run opcodes 0x30..0x3f correspond to the
ordered manifest entries; no operand bits are consumed by the selector.
Unknown commands return status 1; invalid arguments return status 2; an
unexpected unready selected kernel returns status 3. Successful results are
zero-extended raw bit patterns, including signed results. Exactly one
transaction can be outstanding. The dispatcher captures the accepted
accelerator index, ignores requests while busy, and waits for that kernel's
completion. Reset aborts outstanding work and clears externally visible
state; internal kernel validity resets follow their existing contracts.
There is no retry after an ambiguous response.

The manifest includes names, opcodes, widths and two-port flags. The identity
is the first 64 bits of a SHA-256 digest of the protocol version, ordered
manifest entries and generated kernel source hashes. It is an accidental
configuration mismatch check, not bitstream or device attestation. The full
report retains source hashes separately. Do not mix manifests with images.

## Build and use

    python -m host.multi --config examples/multi.json --out build/multi-preview
    python -m host.multi --config examples/multi.json --out build/multi-routed --execute

Use a new directory. Without --execute the runner emits sources, testbenches
and planned artifacts, and qualified remains false. With --execute, it requires
both direct dispatcher and full UART compilation/simulation to pass before
mapping, routing and bitstream generation. Default seeds are 42, 7 and 101;
reuse of a mapped netlist is confined to the same source identity and command.
Every requested seed must pass the existing 27 MHz digital qualification.
The generated source set is the same in verification and device builds.
No board is flashed or accessed by this runner.

On a correctly prepared device, use the generated manifest with the client
and an existing exclusive serial connection:

    import json
    from host.transport import SerialLink
    from pico.multi_client import MultiClient
    # port is a correctly configured pyserial connection, 115200 baud
    client = MultiClient(SerialLink(port).call, **json.load(open("build/multi-routed/manifest.json")))
    result = client.run("dot", 0x21, 0x43)

The Pico can use the generated multi_client.py with a compatible call function
and the same manifest. A physical Pico link needs its own verified external
pin profile; never wire the Pico to the onboard BL702-driven UART pins.
The client rejects invalid names and packed values locally, checks the
configuration identity before execution, and permanently poisons the client
on transport or invalid-result failure. Use a single exclusive caller.

## Verification and limitations

Local reconstructed checkout: 511 tests passed, 98% combined statement/branch
coverage; host.multi and pico.multi_client 100%, host.board 99%.
The five pushed code/config blobs matched their tested Git object hashes.
This checkout lacks the separate PR #4 test additions; full exact-revision CI
is still required. Mock tool tests validate failure gates, source identity,
one map reused for three routes, report generation and manifest dispatch.
The default example generates 332 direct commands spanning all 256 opcodes
and 72 interleaved valid workload transactions. It also generates a waveform
UART fixture, checks invalid inputs and CRC rejection, injects competing
unknown requests while busy, and checks reset-abort and recovery for each
kernel. The three selected individual architectures reuse established
generators; the composed design is tested with sampled RTL integration
fixtures, not an unbounded formal composition proof.

Local Icarus/Yosys/nextpnr are unavailable. The new pinned-toolchain workflow
must establish actual combined-image simulation, routing and packing.
Physical hardware validation remains not_run. No joint-area improvement,
performance superiority, electrical qualification or SOTA claim is made.
