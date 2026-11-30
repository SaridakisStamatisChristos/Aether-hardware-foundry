"""G09: exact symbolic proof at wider word/input sizes, separate from routing."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import time

from experiments import g05_competitive as g, g05_report, g04_wordproof as word
from experiments import g07_competitive as prior
from host import board, campaign, coevolution_replay as replay, recovery, routed_evolution as routed
from host.circuit import compile_expression
from host.ir import validate

# Fixed independent widths: do not confound width and operand count.
FAMILIES={
    'linear':'(a*29+b*29)-(c*7+d*7)',
    'bilinear':'a*b+a*c+d*b+d*c',
    'polynomial':'a*a+a*b+b*b+3*c+3*d',
    'boolean':'((a&b)|(a&c))^(d>>1)',
    'mixed':'((a+b)*c)^(d+(a>>2))',
    'irregular':'((a-b)^(c|d))+((a&d)<<1)',
}
WIDTHS=(16,32,64)
WIDE={f'{name}-{w}':(w,expr) for name,expr in FAMILIES.items() for w in WIDTHS}
ROUTE={
    'route-linear':(16,'a*29+b*29'),
    'route-boolean':(8,'((a&b)|(a&c))^d'),
    'route-mixed':(8,'((a+b)*c)^(d>>1)'),
}
CASES={**WIDE,**ROUTE}
ARMS=('yosys-default','yosys-rtl','aether-hybrid','aether-hybrid-guard',
      'aether-poly','aether-poly-guard')
PROFILE=replace(prior.PROFILE,name='G09',cases=CASES,arms=ARMS,
                external={'yosys-rtl':g.EXTERNAL['yosys-rtl']},
                external_scripts={},exhaustive_first=(),
                train=(673,691),hold=(719,743,769),
                vector_seeds=(22147,24317),search_seed=74119,
                worker_module='experiments.g09_wide',
                script_paths=(*prior.PROFILE.script_paths,'experiments/g09_wide.py'))
ROUTE_PROFILE=replace(PROFILE,cases=ROUTE)
ALT_QUERY=word.QUERY.replace(
    b'(check-sat-using (then (using-params simplify :som true) smt))',
    b'(check-sat-using (then simplify solve-eqs bit-blast sat))')
ALT_ARGV=['z3','-smt2','alternate.smt2']


def circuit(case):
    width,expr=CASES[case]
    base=validate(compile_expression(expr,width))
    packed=width*len(base.inputs)
    if not 24<packed<=256:
        raise ValueError('outside declared wide domain')
    if case in ROUTE and packed!=32:
        raise ValueError('wrong routed input boundary')
    return base


def alternate_query(exported):
    # Reuse the exact elaboration contract of the original word-level checker.
    word.query(exported)
    return exported+ALT_QUERY


def alternate_result(stage,folder):
    if not replay.passed(stage,folder,'alternate',ALT_ARGV):
        return stage['status']
    result=(folder/'alternate.log').read_bytes().strip()
    if result not in (b'unsat',b'sat',b'unknown'):
        raise ValueError('ambiguous alternate solver transcript')
    return result.decode('ascii')


def alternate(source,folder,original,solver,timeout=g.TIMEOUT):
    # Do not rerun or substitute the elaboration. The same source and export
    # are checked by the existing proof reader before constructing the query.
    word.verify(original,source,folder,solver)
    exported=(folder/'elaborated.smt2').read_bytes()
    formula=alternate_query(exported)
    (folder/'alternate.smt2').write_bytes(formula)
    stage=board.stage(folder,'alternate',ALT_ARGV,timeout)
    record={'schema':'g09-alternate/1','original_miter_sha256':routed.sha(source),
            'elaboration_sha256':routed.sha(exported),'query_sha256':routed.sha(formula),
            'solver_identity':solver,'stage':stage,'result':alternate_result(stage,folder)}
    campaign.write_json(folder/'alternate.json',record)
    verify_alternate(record,source,folder,original,solver)
    return record


def verify_alternate(record,source,folder,original,solver):
    word.verify(original,source,folder,solver)
    replay.equal(record['schema'],'g09-alternate/1')
    replay.equal(record['original_miter_sha256'],routed.sha(source))
    replay.equal(record['solver_identity'],solver)
    exported=(folder/'elaborated.smt2').read_bytes()
    replay.equal(record['elaboration_sha256'],routed.sha(exported))
    formula=alternate_query(exported)
    replay.equal(record['query_sha256'],routed.sha(formula))
    replay.artifact(folder/'alternate.smt2',formula)
    replay.equal(record['result'],alternate_result(record['stage'],folder))
    return record['result']=='unsat'


def proof(source,folder,solver,force_alternate=False):
    started=time.monotonic()
    initial=word.prove(source,folder,g.TIMEOUT,solver)
    good=word.verify(initial,source,folder,solver)
    alt=None
    # A counterexample or tool error is never replaced by a proof attempt.
    if force_alternate or initial['result'] in ('timeout','unknown'):
        alt=alternate(source,folder,initial,solver)
        second=verify_alternate(alt,source,folder,initial,solver)
        if force_alternate and initial['result'] in ('sat','unsat'):
            if alt['result']!=initial['result']:
                raise ValueError('proof backend disagreement')
        if initial['result'] in ('timeout','unknown'):
            good=second
    result={'word':initial,'alternate':alt,'accepted':good,
            'elapsed_s':time.monotonic()-started,
            'method':'word-smt' if initial['result']=='unsat' else
                     'alternate-smt' if good else None}
    campaign.write_json(folder/'portfolio.json',result)
    return result


def worker(case,arm,folder):
    base=circuit(case)
    selected,record=g.aether_bank(base,arm,PROFILE)
    for key,c in selected.items():
        (folder/(key+'.sv')).write_text(c.verilog(),encoding='utf-8')
    campaign.write_json(folder/'bank.json',{'keys':list(selected),'search':record})


def wide_run(case,out):
    base=circuit(case)
    out.mkdir(parents=True,exist_ok=False)
    solver=word.identity()
    tools=recovery.tool_identity(True)
    scripts={name:routed.sha((g.ROOT/name).read_bytes()) for name in PROFILE.script_paths}
    sources=campaign.source_manifest()
    union,arms,baseline=g.banks(case,base,out,PROFILE)
    manifest={'case':case,'expression':CASES[case][1],'width':base.width,
              'packed_bits':base.width*len(base.inputs),'inputs':base.inputs,
              'baseline':baseline,'arms':arms,'toolchain':tools,'solver':solver,
              'scripts':scripts,'sources':sources,'candidate_keys':list(union),
              'physical_validation':'not_run','routing':'not_run'}
    campaign.write_json(out/'manifest.json',manifest)
    wrong=compile_expression('('+CASES[case][1]+')+1',base.width)
    # Both proof tactics must reject the wrong output; neither may rely on
    # sampled assignments or smaller widths. Positive control is identical RTL.
    controls={}
    for label,other,expected in (('negative',wrong,'sat'),('positive',base,'unsat')):
        result=proof(g.miter(base,other),out/label,solver,force_alternate=True)
        assert result['word']['result']==expected and result['alternate']['result']==expected
        assert result['accepted']==(expected=='unsat')
        controls[label]=result
    candidates={}
    for key,c in union.items():
        result=proof(g.miter(base,c),out/key,solver)
        candidates[key]=result
        print('G09',case,key[:12],result['word']['result'],
              None if result['alternate'] is None else result['alternate']['result'],
              result['accepted'],flush=True)
    complete=all(a['keys'] and all(candidates[k]['accepted'] for k in a['keys'])
                 for a in arms.values())
    assert sources==campaign.source_manifest()
    assert solver==word.identity()
    assert campaign.canonical(tools)==campaign.canonical(recovery.tool_identity(True))
    assert scripts=={n:routed.sha((g.ROOT/n).read_bytes()) for n in scripts}
    report={**manifest,'controls':controls,'candidates':candidates,'complete':complete}
    campaign.write_json(out/'report.json',report)
    compact={'case':case,'width':base.width,'packed_bits':manifest['packed_bits'],
             'complete':complete,'unique_candidates':len(candidates),
             'proved':sum(r['accepted'] for r in candidates.values()),
             'methods':{k:r['method'] for k,r in candidates.items()},
             'proof_elapsed_s':sum(r['elapsed_s'] for r in candidates.values()),
             'arms':{n:{'keys':a['keys'],'optimizer':a['optimizer'],
                        'proved':sum(candidates[k]['accepted'] for k in a['keys'])}
                     for n,a in arms.items()}}
    campaign.write_json(out/f'wide-{case}.json',compact)
    return complete


def aggregate(folder,out):
    rows={}
    for file in sorted(folder.glob('wide-*.json')):
        row=json.loads(file.read_bytes())
        key=row['case']
        if key not in WIDE or key in rows or row['width']!=WIDE[key][0]:
            raise ValueError('unknown, duplicate or wrong-width case')
        if row['packed_bits']!=circuit(key).width*len(circuit(key).inputs):
            raise ValueError('domain mismatch')
        if set(row['arms'])!=set(ARMS) or row['proved']>row['unique_candidates']:
            raise ValueError('invalid proof counts')
        rows[key]=row
    missing=sorted(set(WIDE)-set(rows))
    incomplete=sorted(k for k,r in rows.items() if not r['complete'])
    out.mkdir(parents=True,exist_ok=False)
    report={'expected':len(WIDE),'observed':len(rows),'missing':missing,
            'incomplete':incomplete,'proved':sum(r['proved'] for r in rows.values()),
            'unique_candidates':sum(r['unique_candidates'] for r in rows.values()),
            'rows':[rows[k] for k in sorted(rows)]}
    campaign.write_json(out/'proof-scoreboard.json',report)
    print(json.dumps({k:v for k,v in report.items() if k!='rows'},indent=2),flush=True)
    routed_ok=g05_report.aggregate(folder,out/'route-scoreboard',ROUTE_PROFILE)
    return not missing and not incomplete and routed_ok


def main():
    if len(sys.argv)==4 and sys.argv[1]=='--aggregate':
        return 0 if aggregate(Path(sys.argv[2]),Path(sys.argv[3])) else 1
    parser=argparse.ArgumentParser()
    parser.add_argument('--worker',action='store_true')
    parser.add_argument('case',choices=CASES)
    parser.add_argument('target')
    parser.add_argument('folder',nargs='?',type=Path)
    args=parser.parse_args()
    if args.worker:
        if args.target not in ARMS[2:] or args.folder is None:
            parser.error('invalid generator worker')
        worker(args.case,args.target,args.folder)
        return 0
    if args.folder is not None:
        parser.error('unexpected folder')
    if args.case in WIDE and args.target=='proof':
        return 0 if wide_run(args.case,g.ROOT/'build'/'G09'/args.case/'proof') else 1
    if args.case in ROUTE and args.target in g.BOARDS:
        return 0 if g.run(args.case,args.target,g.ROOT/'build'/'G09'/args.case/args.target,ROUTE_PROFILE) else 1
    parser.error('invalid case/target')


if __name__=='__main__':
    raise SystemExit(main())
