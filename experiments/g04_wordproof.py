"""All-input word-level proof of the exact elaborated Verilog miter.

No assumed equalities, cut inputs, sampled assignments or reduced bit widths.
Yosys exports the combinational design; Z3 proves mismatch unsatisfiable.
"""
from pathlib import Path
import shutil
import subprocess

from host import board, campaign, coevolution_replay as replay, routed_evolution as routed

EXPORT=['yosys','-p','read_verilog -sv miter.sv; hierarchy -check -top miter; '
        'proc; flatten; opt; check -assert; write_smt2 -wires elaborated.smt2']
SOLVE=['z3','-smt2','proof.smt2']
QUERY=b'\n(declare-const g04_state |miter_s|)\n(assert (|miter_n mismatch| g04_state))\n(check-sat-using (then (using-params simplify :som true) smt))\n'


def identity():
    path=shutil.which('z3')
    if path is None:
        raise RuntimeError('Z3 required for the exact word-level proof')
    binary=Path(path).resolve(strict=True)
    return {'path':str(binary),'sha256':routed.sha(binary.read_bytes()),
            'version':subprocess.check_output([path,'-version'],timeout=10).decode().strip()}


def query(exported):
    # The output must be a one-bit observable on the exact elaborated top.
    if (b'; yosys-smt2-module miter\n' not in exported
            or b'; yosys-smt2-output mismatch 1\n' not in exported
            or b'(define-fun |miter_n mismatch|' not in exported):
        raise ValueError('missing elaborated mismatch output')
    return exported+QUERY


def result(stage,folder):
    if not replay.passed(stage,folder,'solver',SOLVE):
        return stage['status']
    # Z3 exits zero for both SAT and UNSAT (and sometimes UNKNOWN).
    # An error, ambiguous transcript or extra diagnostic is never success.
    output=(folder/'solver.log').read_bytes().strip()
    if output not in (b'unsat',b'sat',b'unknown'):
        raise ValueError('unexpected solver transcript')
    return output.decode('ascii')


def prove(source,folder,timeout,solver):
    folder.mkdir()
    (folder/'miter.sv').write_bytes(source)
    export=board.stage(folder,'export',EXPORT,timeout)
    if not replay.passed(export,folder,'export',EXPORT):
        campaign.write_json(folder/'proof.json',{'export':export,'result':'export_failed'})
        raise RuntimeError('word-level miter export failed')
    elaborated=(folder/'elaborated.smt2').read_bytes()
    formula=query(elaborated)
    (folder/'proof.smt2').write_bytes(formula)
    stage=board.stage(folder,'solver',SOLVE,timeout)
    proof={'schema':'g04-word-proof/1','miter_sha256':routed.sha(source),
           'elaboration_sha256':routed.sha(elaborated),'query_sha256':routed.sha(formula),
           'solver_identity':solver,'export':export,'solver':stage,
           'result':result(stage,folder)}
    campaign.write_json(folder/'proof.json',proof)
    verify(proof,source,folder,solver)
    return proof


def verify(proof,source,folder,solver):
    """Read-only evidence check; the trusted solver result is not re-solved."""
    replay.equal(proof['schema'],'g04-word-proof/1')
    replay.equal(proof['solver_identity'],solver)
    replay.equal(proof['miter_sha256'],routed.sha(source))
    replay.artifact(folder/'miter.sv',source)
    if not replay.passed(proof['export'],folder,'export',EXPORT):
        raise ValueError('unsuccessful elaboration')
    elaborated=(folder/'elaborated.smt2').read_bytes()
    replay.equal(proof['elaboration_sha256'],routed.sha(elaborated))
    formula=query(elaborated)
    replay.equal(proof['query_sha256'],routed.sha(formula))
    replay.artifact(folder/'proof.smt2',formula)
    replay.equal(proof['result'],result(proof['solver'],folder))
    return proof['result']=='unsat'
