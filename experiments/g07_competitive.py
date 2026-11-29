"""G07: polynomial candidates and guarded selection; fixed factorial ablation."""
import argparse
from dataclasses import replace
from pathlib import Path
import sys

from experiments import g05_competitive as g, g05_report, g06_competitive as prior
from experiments import g07_polynomial as poly
from experiments import g04_rectangle as rect
from host import evolution, coevolution as co, foundry
from host.ir import optimize

REGRESSION={n:prior.CASES[n] for n in ('subtract-control','cross-square',
                                      'dense-quadratic','xor-distribute')}
FRESH={
    'square-plus':(8,'a*a+a*b+b*a+b*b+3'),
    'square-minus':(8,'a*a+b*b-a*b-b*a'),
    'quadratic-common':(8,'a*a+a*b+a*7+b*7'),
    'cubic-horner':(8,'a*a*a+a*a*b+a*11+b*11'),
    'weighted-cancel':(8,'a*b+a*b-a*c-a*c'),
    'polynomial-island':(8,'(a*a+2*a*b+b*b)^(c>>1)'),
    'partial-factor':(6,'a*b+a*c+d*b+d*c+a*d'),
    'fresh-subtract':(12,'(a-b)+(a>>1)'),
}
CASES={**REGRESSION,**FRESH}
ARMS=('yosys-default','yosys-rtl','berkeley-abc','abc-resyn',
      'aether-hybrid','aether-hybrid-guard','aether-poly','aether-poly-guard')


def bank_factory(base,arm,profile):
    if arm=='aether-hybrid-guard':
        return g.aether_bank(base,'aether-hybrid',profile)
    if arm not in ('aether-poly','aether-poly-guard'):
        raise ValueError('unknown G07 generator')
    # Both poly arms have byte-identical banks: only selection differs.
    incumbent=optimize(base)
    selected={g.digest_rtl(base.verilog()):base}
    candidates,records,n=poly.direct_bank(base,incumbent,12,profile.search_seed)
    rectangle,lineage,r=rect.direct_bank(base,incumbent,g.q(8,profile))
    bfs,bl,b=co.candidate_bank(base,incumbent,g.q(profile.attempts-n-r,profile))
    ordered=[incumbent]
    # One best polynomial candidate, one best direct rectangle if available,
    # then the remaining search candidates in existing deterministic order.
    ordered.extend(candidates[:1])
    ordered.extend(c for c in rectangle.values() if c!=incumbent)
    ordered.extend(candidates[1:])
    ordered.extend(bfs.values())
    for c in ordered:
        if len(selected)>=profile.cap:
            break
        co.check_interface(base,c)
        foundry.differential(base,c,seed=profile.search_seed,samples=128)
        selected.setdefault(g.digest_rtl(c.verilog()),c)
    assert n+r+b<=profile.attempts and len(selected)<=profile.cap
    return selected,{'attempts':n+r+b,'lineage':{
        'poly':{'attempts':n,'lineage':records},
        'rectangle':{'attempts':r,'lineage':lineage},
        'bfs':{'attempts':b,'lineage':bl}}}


PROFILE=replace(prior.PROFILE,name='G07',cases=CASES,arms=ARMS,
                train=(419,443),hold=(461,487,503),
                vector_seeds=(13421,15217),search_seed=52121,
                worker_module='experiments.g07_competitive',
                script_paths=(*prior.PROFILE.script_paths,'experiments/g07_competitive.py',
                              'experiments/g07_polynomial.py'),
                bank_factory=bank_factory,
                guarded_arms=('aether-hybrid-guard','aether-poly-guard'))


def preflight(out):
    """Use prior real-tool preflight and prove every new polynomial candidate."""
    from experiments import g05_exhaustive as ex
    from host import campaign
    out.mkdir(parents=True,exist_ok=False)
    prior.preflight(out/'external')
    compiler=ex.compiler_identity()
    records={}
    for case in CASES:
        base=g.circuit(case,PROFILE)
        folder=out/case
        folder.mkdir()
        bank,_=g.aether_bank(base,'aether-poly',PROFILE)
        records[case]={}
        for key,candidate in bank.items():
            source=g.miter(base,candidate)
            dest=folder/key
            proof=ex.prove(source,dest,base.width,base.inputs,g.TIMEOUT,compiler)
            assert ex.verify(proof,source,dest,base.width,base.inputs,compiler),(case,key,proof['result'])
            records[case][key]=proof
        print('G07 PREFLIGHT',case,len(bank),'all equivalent',flush=True)
    campaign.write_json(out/'report.json',records)


def main():
    if sys.argv[1:]==['--proof-preflight']:
        preflight(g.ROOT/'build'/'G07-proof-preflight')
        return 0
    if len(sys.argv)==4 and sys.argv[1]=='--aggregate':
        return 0 if g05_report.aggregate(Path(sys.argv[2]),Path(sys.argv[3]),PROFILE) else 1
    parser=argparse.ArgumentParser()
    parser.add_argument('--worker',action='store_true')
    parser.add_argument('case',choices=CASES)
    parser.add_argument('target')
    parser.add_argument('folder',nargs='?',type=Path)
    args=parser.parse_args()
    if args.worker:
        if args.target not in ARMS[4:] or args.folder is None:
            parser.error('invalid generator worker')
        g.worker(args.case,args.target,args.folder,PROFILE)
        return 0
    if args.target not in g.BOARDS or args.folder is not None:
        parser.error('invalid target')
    return 0 if g.run(args.case,args.target,g.ROOT/'build'/'G07'/args.case/args.target,PROFILE) else 1


if __name__=='__main__':
    raise SystemExit(main())
