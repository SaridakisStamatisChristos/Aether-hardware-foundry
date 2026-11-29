<div align="center">

# AETHER HARDWARE FOUNDRY

### A self-directed laboratory for computational hardware design

**v3.0 · Local-first · FPGA co-design · Evidence-driven research**

[![Hardware verification](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/workflows/verify.yml/badge.svg)](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/workflows/verify.yml)
[![Research campaign](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/workflows/research-campaign.yml/badge.svg)](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/workflows/research-campaign.yml)
[![Multi-FPGA qualification](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/workflows/multi-fpga.yml/badge.svg)](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/workflows/multi-fpga.yml)

[Overview](#overview) · [Architecture](#architecture) · [Results](#verified-results) · [Quick start](#quick-start) · [Laboratory](#run-the-autonomous-laboratory) · [Documentation](#documentation)

</div>

---

## Overview

Aether Hardware Foundry is a local-first research and engineering platform for generating, optimizing, verifying and evaluating digital hardware. It combines a custom instruction-set processor, typed expression-to-RTL compilation, specialized mathematical accelerators, evolutionary circuit search, FPGA implementation, hardware/software partitioning and a deterministic research controller.

Its defining feature is the **closed research loop**: the laboratory can select the next experiment, execute it, challenge the result with independent evidence, recover interrupted work and stop according to explicit research budgets. The runtime does not need an LLM, an API key or a cloud AI service.

> **Release boundary:** v3.0 is a digitally qualified research platform. Actual FPGA synthesis, placement, routing and bitstream generation have run in CI. Physical board acceptance, electrical qualification, measured end-to-end speedup and manufacturing authorization remain outstanding.

### v3.0 qualification snapshot

| **904** | **22/22** | **97%** | **98%** | **8/8** |
|:---:|:---:|:---:|:---:|:---:|
| Passing tests | CI checks | Overall coverage | Laboratory coverage | RTL mutants killed |

Fixed evidence: [PR #19](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/pull/19), tested commit [5395213](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/commit/5395213d52c8fc422d329e5085504aaeb73d0ce3), [verification run](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46186254719), [research run](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46186254869). Recovery-specific coverage was also 98%. These are release measurements, not live counters.

### v3.1 development (not a released milestone)

[Closed-loop cone co-evolution](docs/experiment-G02.md) targets the actual
qualified hardware subgraph with independent SAT and FPGA holdout evidence.
The G02-A mixed-cone result and negative Gowin result are preserved.
The full recovery replication and dedicated verification gates are required
before promotion of this milestone. See the [usage contract](docs/coevolution.md).

## Architecture

```mermaid
flowchart TB
    A["Research objective<br/>Workloads · constraints · budgets"] --> L["Autonomous laboratory"]
    L --> C["Campaign controller"]
    C --> H["Hypothesis and lineage"]
    C --> E["Evolutionary circuit search"]
    C --> P["Hardware/software partitioning"]
    C --> D["Architecture and ISA discovery"]
    H --> V["Qualification pipeline"]
    E --> V
    P --> V
    D --> V
    V --> R["Typed IR · generated SystemVerilog<br/>Simulation · applicable SAT proofs"]
    R --> F["FPGA mapping · routing · packing"]
    F --> G["Reports · resource counts · timing<br/>Netlists · bitstreams · logs"]
    G --> S["Sealed experiment ledger"]
    S --> L
    L --> Z["Bounded research conclusion"]
    C -. "Durable attempts and recovery" .-> K["POSIX recovery backend"]
    K -.-> S
    classDef control fill:#173b59,stroke:#58a6ff,color:#fff
    classDef engine fill:#303451,stroke:#a78bfa,color:#fff
    classDef evidence fill:#17483b,stroke:#56d39b,color:#fff
    class A,L,C,Z control
    class H,E,P,D,R,F,V engine
    class G,S,K evidence
```

| Layer | Components | Purpose |
|---|---|---|
| Research | Laboratory, campaign, adaptive planner, lineage | Evidence-driven selection and bounded stopping |
| Co-design | Evolution, partition, discovery, ISA fusion | Explore computational placements and circuit alternatives |
| Compilation | Typed SSA DAG, IR rewrites, fixed-point kernels | Preserve explicit arithmetic contracts |
| Qualification | Icarus Verilog, Yosys, nextpnr, packers | RTL correctness and target-specific digital implementation |
| Persistence | SQLite ledger, atomic journals, artifact digests | Recover and replay local experimental evidence |
| Runtime | AHL-16, UART, host and Pico clients | Execute reference programs or interact with a separately qualified image |

### From expression to qualified implementation

```mermaid
flowchart LR
    A["Expression<br/>or typed kernel"] --> B["Validated IR"]
    B --> C["Baseline + candidate bank"]
    C --> D{"Correctness gates"}
    D -->|"Fail"| X["Retain negative evidence"]
    D -->|"Pass"| E["Target mapping"]
    E --> F["Place and route"]
    F --> G["Timing and resource checks"]
    G --> H{"Qualified?"}
    H -->|"No"| X
    H -->|"Yes"| I["Pack and seal<br/>Digital FPGA artifacts"]
    classDef reject fill:#612f34,stroke:#f87171,color:#fff
    classDef accept fill:#17483b,stroke:#56d39b,color:#fff
    class X reject
    class I accept
```

The evolutionary expression path compares admitted candidates against the original expression using SAT equivalence before routing. Architecture and kernel paths apply their respective arithmetic, simulation and interface contracts. Promotion requires the specific engine's complete verification gates; structural proxies alone do not qualify hardware.

### Computational platform

```mermaid
flowchart LR
    PC["Host workstation<br/>Foundry + reference model"] -->|"USB-UART<br/>onboard bridge"| U["FPGA serial frontend<br/>CRC-8 framing"]
    P["Optional Pico controller<br/>MicroPython"] -. "Separate verified external UART profile required" .-> U
    U --> I{"Selected FPGA image"}
    I --> A["AHL-16 CPU<br/>Reference / compact / pipelined"]
    I --> B["Standalone mathematical<br/>accelerator image"]
    I --> C["Multi-accelerator image"]
    classDef device fill:#173b59,stroke:#58a6ff,color:#fff
    class U,A,B,C device
```

The image types above are alternatives, not a dynamically reconfigurable CPU/accelerator SoC. The Pico link is a supported controller-code path with physical integration still pending; onboard USB-UART profiles must not be directly driven by an external Pico.

| Target profile | Device | Board clock | Route / pack |
|---|---|---:|---|
| Tang Nano 9K | GW1NR-LV9QN88PC6/I5 | 27 MHz | nextpnr-himbaechel / gowin_pack |
| iCEBreaker | iCE40UP5K-SG48 | 12 MHz | nextpnr-ice40 / icepack |

Both board families are digitally qualified for the supported portability workloads. Native resource units differ and are not directly interchangeable. See [multi-FPGA qualification](docs/MULTI_FPGA.md) and [board qualification](docs/BOARD_QUALIFICATION.md).

## Capabilities

| Capability | Current implementation |
|---|---|
| Custom CPU | AHL-16, assembler, debugger, reference model, promoted pipelined RTL |
| Expression compiler | Validated unsigned modular arithmetic / bitwise expressions, widths 1–64 |
| Mathematical accelerators | Dot products, sums of squares and fixed-coefficient FIR; signed/unsigned fixed-point |
| Architecture discovery | Folded, tree, compact and optimized datapath candidates |
| Instruction discovery | Bounded corpus mining and custom fused-instruction variants |
| Circuit evolution | Typed mutation rules, differential checks, SAT, routed Pareto selection and frozen holdout |
| Partitioning | Exact bounded single-cut search with CPU-only, mixed and whole-expression placements |
| Portability | Board-specific constraints with common computational RTL |
| Research campaigns | Dependency-aware execution, adaptive proposals and independent seed confirmation |
| Durability | Job-level interruption recovery, charged retry limits, sealed reports and replay |
| Studio | Local CLI and optional Tk desktop interface for earlier compiler and exploration engines |
| PCB handoff | Machine-readable requirements export; no automatic PCB generation or manufacturing |

## Verified results

### 1. Custom processor — routed improvement

The promoted pipelined AHL-16 was compared to the reference CPU using three routing seeds (42, 7, 101) on the Tang Nano 9K target.

| Worst-case routed metric | Reference | Pipelined | Change |
|---|---:|---:|---:|
| LUT4 | 5,895 | 2,279 | **−61.3%** |
| DFF | 1,555 | 895 | **−42.4%** |
| Minimum estimated Fmax | 29.0740 MHz | 42.9516 MHz | **+47.7%** |

```mermaid
xychart-beta
    title "Routed logic resources — lower is better"
    x-axis ["Reference LUT4", "Pipelined LUT4", "Reference DFF", "Pipelined DFF"]
    y-axis "Native resource count" 0 --> 6500
    bar [5895, 2279, 1555, 895]
```

Source: [physical architecture comparison, run 46144322484](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46144322484). Fmax is estimated by routing tools; the actual board oscillator remains 27 MHz. This is not a measured instruction-throughput claim.

### 2. Evolutionary circuit — confirmed holdout improvement

The expression **f(a,b) = (7a + 7b) mod 256** was evaluated across four circuit candidates and ten actual routing trials on iCEBreaker. The selected candidate passed SAT equivalence and improved both area and estimated timing on independent seed 101.

| Metric | Baseline | Evolved | Change |
|---|---:|---:|---:|
| Training minimum Fmax (seeds 42, 7) | 38.66 MHz | 40.04 MHz | +3.57% |
| Holdout Fmax (seed 101) | 35.94 MHz | 40.93 MHz | **+13.89%** |
| Holdout logic cells | 652 | 626 | **−3.99%** |

The area counts describe the complete, common UART-wrapped design. The comparison is limited to this candidate bank and workload; no global optimum or external SOTA claim is made.

### 3. Partitioning — communication-aware selection

For the configured expression (a*7+b*7) XOR (c+1), the partition engine selected a mixed CPU/FPGA plan. Under the deliberately expensive multiplication scenario supplied in the example, the modeled batch time decreased from 768.04 ms to 252.48 ms (~3.04× modeled ratio).

- All-input composition SAT equivalence: passed.
- FPGA mapping, routing and packing: two seeds passed.
- Software protocol loopback: 48 vectors passed.
- Cheap-software control: CPU-only selected.

The timings above are **scenario estimates**, not physical benchmark measurements. The model includes frame transfer cost, an assumed service time, host overhead and session PING.

### 4. Autonomous laboratory — recovery and negative evidence

```mermaid
flowchart TD
    A["Root FIR campaign<br/>seed 42"] --> B["Training confirmation<br/>seed 7"]
    B --> C["Independent holdout<br/>seed 101 — confirmed"]
    C --> D["Mixed partition<br/>controller terminated"]
    D --> E["Resume from sealed history<br/>preserve interrupted attempt"]
    E --> F["Evolution<br/>no confirmed improvement"]
    F --> G["Cheap workload<br/>CPU-only"]
    G --> H["Stop: frontier exhausted<br/>6 campaigns · 17/30 charged units"]
    classDef interrupt fill:#612f34,stroke:#f87171,color:#fff
    classDef done fill:#17483b,stroke:#56d39b,color:#fff
    class D interrupt
    class C,E,H done
```

In the integrated v3.0 demonstration the actual controlling process was terminated after the mixed partition worker finished. Recovery preserved the interrupted artifacts, reused all three completed campaigns, charged the additional attempt and verified the final decision history. The full-expression evolutionary search in this laboratory run did **not** establish a further improvement. Its negative outcome was retained.

Source for results 2–4: [v3.0 research CI run 46186254869](https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry/actions/runs/46186254869). The 17 charged units are conservative logical routing upper bounds per attempt, not a claim that exactly 17 router invocations ran.

## Quick start

### 1. Run the software reference model

From a local checkout, with Python 3.10+ (CI uses 3.12):

```bash
git clone https://github.com/SaridakisStamatisChristos/Aether-hardware-foundry.git
cd Aether-hardware-foundry
python -m venv .venv
source .venv/bin/activate
python -m pip install pytest coverage
python -m host.cli
```

On Windows PowerShell, activate with .venv\Scripts\Activate.ps1 instead. The reference model is not FPGA execution. Expected demo result: factorial = 120.

### 2. Explore without an FPGA or external EDA tools

```bash
python -m host.circuit '(a*b+c) ^ (a>>3)' --width 16 --out build/my-circuit
python -m host.campaign --plan examples/campaign.json --out build/research-preview --ledger build/research-ledger.db
python -m host.routed_evolution --config examples/routed-evolution.json --out build/evolution-preview --ledger build/research-ledger.db
python -m host.partition --config examples/partition.json --out build/partition-preview --ledger build/research-ledger.db
```

Preview outputs are not qualified bitstreams. Each new experiment needs a fresh output directory; keep the ledger outside every experiment directory.

### 3. Install the digital verification tools

For Ubuntu / WSL, use the same pinned Linux x64 OSS CAD Suite archive as the [research workflow](.github/workflows/research-campaign.yml). Install Python and standard build tools first. The archive is large; verify the checksum before extracting it.

```bash
curl --fail --location --retry 3 \
  -o suite.tgz \
  https://github.com/YosysHQ/oss-cad-suite-build/releases/download/2026-11-25/oss-cad-suite-linux-x64-20261125.tgz
echo "71c5f52ce8e5c44cbc0d5a5bb1aed654f36f3a999d4e13f4c68e076946451bbe  suite.tgz" | sha256sum --check
tar -xzf suite.tgz
source oss-cad-suite/environment
```

Run the remaining Python commands using your Python environment with the required packages (CI invokes /usr/bin/python3 for the routed research runs). Ensure the selected interpreter and HDL tools are on PATH.

```bash
make coverage
python -m coverage report --include=host/recovery.py --fail-under=95
python -m coverage report --include=host/laboratory.py --fail-under=95
make verify
python -m tests.rtl_mutations
```

For GUI testing, install Tk and Xvfb as documented in [Foundry Studio](docs/FOUNDRY_STUDIO.md). For optional physical serial access, install pyserial. No hardware connection is needed for the digital qualification flow.

### 4. Build a target FPGA image

```bash
python -m host.board --out build/cpu-9k --execute
python -m host.board --board icebreaker_usb --target fir --out build/ice-fir --execute
python -m host.portable --target multi --out build/portable-multi --execute
```

These commands create artifacts, not automatic programming operations. The default CPU target is cpu-pipelined; explicit cpu retains the historical reference implementation.

## Run the autonomous laboratory

The laboratory is available on POSIX systems with a local filesystem supporting flock, fsync, atomic rename and SQLite. On Windows, use WSL with the repository and output directories on the Linux filesystem.

The supplied [laboratory configuration](examples/laboratory.json) specifies a root campaign, disjoint training/holdout seeds, 1–8 expression workloads, a routing-attempt cap and an experiment cap. The example uses training seeds 42 and 7, holdout seed 101, 30 global charged units and a maximum of eight experiments.

```bash
python -m host.laboratory \
  --config examples/laboratory.json \
  --out build/lab \
  --ledger build/lab.db \
  --execute
```

**Pause after a bounded number of new campaigns**: add --max-steps 2 to the initial or resumed execution command.

**Resume without rerunning completed campaigns:**

```bash
python -m host.laboratory \
  --config examples/laboratory.json \
  --out build/lab \
  --ledger build/lab.db \
  --execute --resume
```

**Verify the completed evidence without dispatching experiments:**

```bash
python -m host.laboratory \
  --config examples/laboratory.json \
  --out build/lab \
  --ledger build/lab.db \
  --verify
```

Keep the same configuration, source tree, toolchain, root and ledger when resuming. New source or tool versions require a new campaign. A successful process exit does not imply that every research hypothesis was confirmed: inspect the final report's events, verdicts and stop reason.

### Evidence layout

```text
build/
├── lab.db                            # SQLite experiment index
└── lab/
    ├── identity.json                 # Policy and source/tool identity
    ├── campaign-000/
    │   ├── plan.json
    │   ├── checkpoint.json
    │   ├── attempts/                 # Permanent numbered attempts
    │   └── report.json
    ├── lineage-000/report.json       # Sealed hypothesis record
    ├── campaign-001/
    ├── ...
    └── final/report.json             # Sealed research conclusion
```

The layout is abbreviated. Preserve the complete directories and associated ledger. Evidence binding is local consistency, not signed attestation or protection against a malicious database administrator. See the [recovery contract](docs/campaign-recovery.md) and [laboratory guide](docs/laboratory.md).

## Verification philosophy

| Gate | Policy |
|---|---|
| Regression and branch coverage | Minimum 95% overall; separate mandatory 95% recovery and laboratory gates |
| Arithmetic | Explicit widths, signedness, modular semantics and independent reference checks |
| Formal equivalence | SAT for routed expression evolution and partition composition; applicable specialized checks elsewhere |
| RTL and interface | Functional, reset, protocol, CRC, invalid argument and UART simulation tests |
| Device qualification | Native resources within capacity, timing closure and nonempty bitstreams |
| Research integrity | Fixed training/holdout policies, provenance checks, conservative attempt charging |
| Fault tolerance | Preserve interrupted evidence; no blind retry of normal failures or ambiguous serial transactions |
| Release evidence | Nine CI workflows, immutable local reports and reproducible qualification commands |

[Hardware verification workflow](.github/workflows/verify.yml) · [Research qualification workflow](.github/workflows/research-campaign.yml) · [Verification guide](docs/VERIFICATION.md)

## Repository map

```text
host/        Python compiler, research engines, orchestration, clients and Studio
rtl/         SystemVerilog processor, UART and accelerator infrastructure
pico/        MicroPython controller and shared wire protocol
boards/      Board-specific digital constraints and wrapper profiles
tests/       Regression, adversarial, RTL and pinned-tool research demonstrations
examples/    Reproducible workloads, policies and campaign configurations
docs/        Architecture, contracts, operating guides and historical records
.github/     GitHub Actions verification workflows
```

## Documentation

| Area | Guides |
|---|---|
| Start here | [Laboratory v3.0](docs/laboratory.md) · [Studio](docs/FOUNDRY_STUDIO.md) · [Toolchain](docs/TOOLCHAIN.md) |
| Research and evidence | [Campaigns](docs/RESEARCH_CAMPAIGNS.md) · [Adaptive planning](docs/ADAPTIVE_EXPERIMENTS.md) · [Recovery](docs/campaign-recovery.md) · [Lineage](docs/hypothesis-lineage.md) |
| Circuit generation | [Routed evolution](docs/routed-evolution.md) · [Partitioning](docs/partition.md) · [Architecture exploration](docs/ARCHITECTURE_EXPLORATION.md) · [Datapath optimization](docs/DATAPATH_OPTIMIZATION.md) |
| Accelerators and ISA | [Accelerator discovery](docs/ACCELERATOR_DISCOVERY.md) · [Multi-accelerator](docs/MULTI_ACCELERATOR.md) · [ISA discovery](docs/ISA_DISCOVERY.md) · [Co-optimization](docs/COOPTIMIZATION.md) |
| Devices | [Board qualification](docs/BOARD_QUALIFICATION.md) · [Multi-FPGA](docs/MULTI_FPGA.md) · [Physical optimization](docs/PHYSICAL_OPTIMIZATION.md) · [Hardware acceptance](docs/HARDWARE_ACCEPTANCE.md) |
| Interfaces and engineering | [ISA and protocol](docs/ISA_PROTOCOL.md) · [Benchmark and deployment](docs/RESOURCE_BENCHMARK_DEPLOY.md) · [PCB handoff](docs/PCB_HANDOFF.md) · [Verification](docs/VERIFICATION.md) |
| History | [Archived pre-v3.0 README](docs/archive/README-through-v2.1.md) |

Some historical guides retain the evidence boundaries of their original release. This README and the v3.0 laboratory guide describe the current integration.

## Development status

| Milestone | Status |
|---|---|
| v0.x–v1.9 — compiler, CPU, accelerators, portability and PCB requirements | Implemented |
| v2.0 — research campaigns | Integrated |
| v2.1 — adaptive experiments | Integrated |
| v2.2 — durable recovery | Integrated |
| v2.3 — hypothesis lineage | Integrated |
| v2.4 — routed circuit evolution | Integrated |
| v2.5 — hardware/software partitioning | Integrated |
| **v3.0 — autonomous laboratory** | **Digitally qualified and merged** |

Potential future research includes automatic substitution of evolved cores into qualified partition plans, broader workload generation, multi-cut partitioning, measured physical board acceptance and multi-device experimentation. These are directions, not release claims.

## Current boundaries

The laboratory is a bounded deterministic research system, not an unrestricted scientist or general-purpose HLS compiler. Its expression partitioner permits at most one hardware cut per evaluation, and autonomous evolution is a separate full-expression experiment, not yet automatic reintegration of a winning circuit. It does not globally cap disk use or wall-clock time. Physical board bring-up, measured throughput and power, external I/O timing, industrial EDA comparisons and manufacturing remain unverified.

Before physical connection or programming, follow the exact board-revision, voltage, reset and UART guidance in [Hardware acceptance](docs/HARDWARE_ACCEPTANCE.md) and [board qualification](docs/BOARD_QUALIFICATION.md). No automatic flashing is performed by the research laboratory.

---

<div align="center">

**Generate. Verify. Measure. Challenge. Reproduce.**

Aether Hardware Foundry · v3.0

</div>
