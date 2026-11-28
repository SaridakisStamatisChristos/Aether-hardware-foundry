# v2.5 — bounded hardware/software partitioning

The initial partitioner enumerates every live operation-node cut of a typed
unsigned modular expression DAG, plus CPU-only. Each hardware cone uses
only original input lanes; the residual DAG consumes the returned value and
any surviving original inputs. Shared nodes still required by the residual
are charged as software operations. Whole-expression offload is a special
case. There is at most one hardware call per evaluation; multiple cuts,
overlapped batching, arbitrary control flow and generalized HLS are excluded.

    python -m host.partition --config examples/partition.json --out build/partition --ledger build/experiments.db --execute

The cost model charges each software operation using explicit scenario
nanoseconds, 11 request and 11 response bytes at 8N1 with the board's actual
UART divisor, an assumed four service cycles, caller-supplied host overhead,
and one session PING amortized over a specified batch. CPU-only uses no wire
calls. Costs are exact integers; minimization is exact over this restricted
one-cut model, not global HW/SW optimality. No actual host timing is measured.
The illustrative example deliberately assumes expensive multiplication so
that mixed execution wins; a cheap-software control selects CPU-only.

The selected cut is frozen before qualification. The whole composition
(including optimized hardware cone and residual IR) must pass all-input
Yosys SAT equivalence against the original expression. Software differential
vectors and disjoint input holdout are checked separately; the board UART
test qualifies the optimized cone against its original semantics using the
actual projected software training and holdout corpus. Actual
map/route/pack must pass for every requested seed, and the measured routed
logic-cell count must meet the specified budget. No alternative is silently
selected after failed qualification. CPU-only requires no device routing.
A local ledger seals the complete evidence.

The host Session packs sorted original input names, checks the accelerator
contract identity through PING, and evaluates the residual after one result.
The session poisons on ambiguous transport failure, with no silent fallback.
Session is a low-level execution API: caller supplies the qualified cut and
matching bitstream, not a physical deployment authorization or automatic
programmer. The real CI demo uses software protocol loopback plus actual RTL
UART simulation and FPGA bitstream qualification, not an actual serial board
session. Route estimates do not establish end-to-end speedup. Resource caps
apply to the full shared UART-wrapped cone, not only isolated logic.
