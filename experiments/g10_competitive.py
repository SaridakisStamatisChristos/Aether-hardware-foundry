"""G10: equality saturation versus existing guarded and external optimizers."""
import argparse
from dataclasses import replace
from pathlib import Path
import sys

from experiments import g05_competitive as g, g05_report, g05_exhaustive as ex
from experiments import g07_competitive as prior, g08_generalization as gen
from experiments import g10_egraph as eq
from host import campaign
from host.circuit import compile_expression

GENERATOR_SEED=10519203371
# Fixed, fresh generated cases: six families crossed with 6/8-bit words.
GENERATED={f'{family}-{i}':gen.generate_case(GENERATOR_SEED,family,i)
           for family in gen.FAMILIES for i in (1,2)}
# Explicit challenges reported separately from the generated stratum.
DIRECTED={
    'absorb-mixed':(8,'((a&b)|(a&~b))^(c>>1)'),
    'xor-factor':(8,'((a&b)^(a&c))|((a&b)&c)'),
    'nested-arithmetic':(6,'(a*b+a*c)-(d*b+d*c)'),
    'cancel-distributed':(8,'(a*(b+c))-(a*b)'),
}
CASES={**GENERATED,**DIRECTED}
ARMS=('yosys-default','yosys-rtl','berkeley-abc','abc-resyn',
      'aether-hybrid-guard','aether-poly-guard','aether-egraph','aether-egraph-guard')


def bank_factory(base,arm,profile):
    if arm in ('aether-egraph','aether-egraph-guard'):
        return eq.bank(base,profile.attempts,profile.search_seed,profile.cap)
    return prior.bank_factory(base,arm,profile)


PROFILE=replace(prior.PROFILE,name='G10',cases=CASES,arms=ARMS,
                train=(787,809),hold=(827,853,877),
                vector_seeds=(26717,28933),search_seed=84229,
                worker_module='experiments.g10_competitive',
                script_paths=(*prior.PROFILE.script_paths,'experiments/g08_generalization.py',
                              'experiments/g10_competitive.py','experiments/g10_egraph.py'),
                bank_factory=bank_factory,
                guarded_arms=('aether-hybrid-guard','aether-poly-guard','aether-egraph-guard'))


def preflight(out):
    """Prove every extracted e-graph candidate and real negative controls."""
    out.mkdir(parents=True,exist_ok=False)
    compiler=ex.compiler_identity()
    records={}
    for case in CASES:
        base=g.circuit(case,PROFILE)
        folder=out/case
        folder.mkdir()
        bank,_=g.aether_bank(base,'aether-egraph',PROFILE)
        records[case]={}
        wrong=compile_expression('('+CASES[case][1]+')+1',base.width)
        source=g.miter(base,wrong)
        bad=ex.prove(source,folder/'negative',base.width,base.inputs,g.TIMEOUT,compiler)
        assert bad['result']=='counterexample'
        assert not ex.verify(bad,source,folder/'negative',base.width,base.inputs,compiler)
        for key,candidate in bank.items():
            source=g.miter(base,candidate)
            dest=folder/key
            proof=ex.prove(source,dest,base.width,base.inputs,g.TIMEOUT,compiler)
            assert ex.verify(proof,source,dest,base.width,base.inputs,compiler),(case,key,proof['result'])
            records[case][key]=proof
        print('G10 PREFLIGHT',case,len(bank),'exact candidates',flush=True)
    campaign.write_json(out/'report.json',records)


def aggregate(folder,out):
    complete=g05_report.aggregate(folder,out,PROFILE)
    import json
    from collections import Counter
    rows=json.loads((out/'report.json').read_bytes())['rows']
    by_key={(r['case'],r['board']):r for r in rows}
    strata={}
    for label,cases in (('generated',GENERATED),('directed',DIRECTED)):
        counts={}
        for a in ARMS:
            counts[a]={}
            for b in ARMS:
                if a==b:
                    continue
                c=Counter(by_key[(case,board)]['pairs'][a][b]
                          if (case,board) in by_key else 'missing'
                          for case in cases for board in g.BOARDS)
                counts[a][b]={k:c[k] for k in ('win','loss','equal','tradeoff','incomplete','missing')}
        strata[label]={'expected':len(cases)*len(g.BOARDS),'counts':counts}
    campaign.write_json(out/'strata.json',strata)
    for label,s in strata.items():
        print('G10 STRATUM',label,s['expected'],flush=True)
        for b,c in s['counts']['aether-egraph-guard'].items():
            print(b,c,flush=True)
    return complete


def main():
    if sys.argv[1:]==['--proof-preflight']:
        preflight(g.ROOT/'build'/'G10-proof-preflight')
        return 0
    if len(sys.argv)==4 and sys.argv[1]=='--aggregate':
        return 0 if aggregate(Path(sys.argv[2]),Path(sys.argv[3])) else 1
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
    return 0 if g.run(args.case,args.target,g.ROOT/'build'/'G10'/args.case/args.target,PROFILE) else 1


if __name__=='__main__':
    raise SystemExit(main())
