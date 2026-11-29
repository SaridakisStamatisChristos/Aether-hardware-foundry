"""G06: fresh arithmetic and Boolean corpus, more widths and ABC effort."""
import argparse
from pathlib import Path
import sys

from experiments import g05_competitive as g, g05_exhaustive as ex, g05_report
from host import campaign
from host.circuit import compile_expression

CASES={
    'factor-3x2': (4,'a*d+b*e+c*d+a*e+b*d+c*e'),
    'factor-3x3': (4,'a*d+b*e+c*f+a*e+b*f+c*d+a*f+b*d+c*e'),
    'partial-3x2': (4,'a*d+b*e+c*d+a*e+b*d'),
    'horner-cubic': (12,'a*a*a+5*a*a+13*a+9'),
    'cross-square': (8,'a*a+2*a*b+b*b'),
    'shared-product': (8,'(a*b+c)+(a*b-c)'),
    'factor-sub': (8,'a*b-a*c+a*7'),
    'constant-pair': (12,'a*45+b*45'),
    'xor-distribute': (8,'(a&b)^(a&c)'),
    'shift-mix': (12,'((a<<2)+b)^((a>>3)&b)'),
    'mul-add-control': (8,'a*b+c'),
    'add-control': (12,'a+b'),
    'dense-quadratic': (8,'a*a+b*b+a*b'),
    'mixed-no-factor': (6,'(a*b+c*d)^(a+d)'),
    'constant-shift': (12,'a*63+b*17'),
    'subtract-control': (12,'a-b'),
}
# Alternative ABC resynthesis followed by standard generic gate mapping.
# Exact script bytes are preserved alongside each optimizer invocation.
RESYN=('strash; balance; rewrite; refactor; balance; rewrite -z; '
       'refactor -z; balance; &get -n; &dch -f; &nf; &put\n')
EXTERNAL={**g.EXTERNAL,
          'abc-resyn':['yosys','-p','read_verilog -sv input.sv; '
                       'synth -top generated_circuit -flatten -noabc; '
                       'abc -g simple -script resyn.abc; opt_clean; '
                       'check -assert; write_verilog -noattr output.v']}
ARMS=('yosys-default','yosys-rtl','berkeley-abc','abc-resyn',
      'aether-bfs','aether-hybrid')
PROFILE=g.Profile('G06',CASES,ARMS,EXTERNAL,(307,331),(353,379,401),
                  (10103,12007),41141,48,4,'experiments.g06_competitive',
                  (*g.G05.script_paths,'experiments/g06_competitive.py'),
                  {'abc-resyn':{'resyn.abc':RESYN}},
                  ('berkeley-abc','abc-resyn'))


def preflight(out):
    """Check exact external scripts and real 24-bit proof before routing."""
    out.mkdir(parents=True,exist_ok=False)
    compiler=ex.compiler_identity()
    records={}
    # Different circuit structure and width, both full 24-bit domains.
    for case in ('factor-3x3','constant-pair','factor-sub'):
        base=g.circuit(case,PROFILE)
        assert base.width*len(base.inputs)==24
        case_dir=out/case
        case_dir.mkdir()
        bad=compile_expression('('+CASES[case][1]+')+1',base.width)
        records[case]={}
        controls={'negative':g.miter(base,bad),'positive':g.miter(base,base)}
        for name,source in controls.items():
            dest=case_dir/name
            proof=ex.prove(source,dest,base.width,base.inputs,g.TIMEOUT,compiler)
            expected='counterexample' if name=='negative' else 'equivalent'
            assert proof['result']==expected,(case,name,proof['result'])
            assert ex.verify(proof,source,dest,base.width,base.inputs,compiler)==(name!='negative')
            records[case][name]=proof
        for arm in PROFILE.exhaustive_first:
            folder=case_dir/arm
            folder.mkdir()
            (folder/'input.sv').write_text(base.verilog(),encoding='utf-8')
            for name,script in PROFILE.external_scripts.get(arm,{}).items():
                (folder/name).write_text(script,encoding='utf-8')
            opt=g.measured(EXTERNAL[arm],folder,folder)
            campaign.write_json(folder/'optimizer.json',opt)
            assert opt['status']=='pass',(case,arm,opt)
            candidate=g.RTL(base.width,base.inputs,(folder/'output.v').read_text())
            source=g.miter(base,candidate)
            dest=folder/'proof'
            proof=ex.prove(source,dest,base.width,base.inputs,g.TIMEOUT,compiler)
            assert ex.verify(proof,source,dest,base.width,base.inputs,compiler),(case,arm,proof['result'])
            records[case][arm]=proof
            print('G06 PREFLIGHT',case,arm,proof['result'],proof['assignments'],flush=True)
    campaign.write_json(out/'report.json',records)


def main():
    if sys.argv[1:]==['--proof-preflight']:
        preflight(g.ROOT/'build'/'G06-proof-preflight')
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
        if args.target not in ('aether-bfs','aether-hybrid') or args.folder is None:
            parser.error('invalid generator worker')
        g.worker(args.case,args.target,args.folder,PROFILE)
        return 0
    if args.target not in g.BOARDS or args.folder is not None:
        parser.error('invalid target')
    return 0 if g.run(args.case,args.target,g.ROOT/'build'/'G06'/args.case/args.target,PROFILE) else 1


if __name__=='__main__':
    raise SystemExit(main())
