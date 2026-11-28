"""Unified local CLI; no services, credentials or hardware are required."""
import argparse
import json
from pathlib import Path
from host import evolution, foundry, benchmark, explore, deploy
from host.architecture import Kernel, Architecture
from host.precision import CompactTree
from host.ledger import Ledger


def parser():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--ledger',default='experiments.sqlite3')
    sub=p.add_subparsers(dest='command',required=True)
    for name in ('evolution','expression','benchmark','explore','deploy'):
        s=sub.add_parser(name); s.add_argument('--out',required=True,type=Path); s.add_argument('--execute',action='store_true'); s.add_argument('--timeout',type=int,default=120); s.add_argument('--width',type=int,default=8)
        if name in ('expression','evolution'):
            s.add_argument('expression'); s.add_argument('--samples',type=int,default=128)
            if name=='evolution':
                s.add_argument('--seed',type=int,default=42); s.add_argument('--generations',type=int,default=8); s.add_argument('--population',type=int,default=8); s.add_argument('--budget',type=int,default=128)
        else:
            s.add_argument('--kind',choices=['dot','squares','fir'],default='dot'); s.add_argument('--length',type=int,default=4); s.add_argument('--unsigned',action='store_true'); s.add_argument('--fraction',type=int,default=0); s.add_argument('--output-width',type=int); s.add_argument('--coefficients',type=int,nargs='*',default=[])
            if name in ('benchmark','explore'): s.add_argument('--seed',type=int,default=42)
            if name=='benchmark':
                s.add_argument('--count',type=int,default=32); s.add_argument('--budget',action='append',default=[],metavar='METRIC=LIMIT')
            if name=='explore': s.add_argument('--cycles',type=int,default=128)
            if name=='deploy': s.add_argument('--architecture',choices=['folded','tree','compact'],default='compact'); s.add_argument('--lanes',type=int,default=1)
    sub.add_parser('history'); s=sub.add_parser('verify'); s.add_argument('id'); s=sub.add_parser('replay'); s.add_argument('folder',type=Path)
    return p


def execute(a):
    cmd=a.command
    if cmd not in ('history','verify','replay') and Path(a.ledger).resolve().is_relative_to(a.out.resolve()): raise ValueError('ledger must be outside experiment')
    if cmd=='replay':
        valid=evolution.replay(a.folder); return {'replay_matches':valid},int(not valid)
    ledger=Ledger(a.ledger)
    if cmd=='history': return {'experiments':ledger.list()},0
    if cmd=='verify':
        valid=ledger.verify(a.id); return {'id':a.id,'integrity':valid},int(not valid)
    opts=dict(execute=a.execute,timeout=a.timeout)
    if cmd=='evolution': r=evolution.build(a.expression,a.width,a.out,seed=a.seed,generations=a.generations,population=a.population,budget=a.budget,samples=a.samples,**opts)
    elif cmd=='expression': r=foundry.build(a.expression,a.width,a.out,samples=a.samples,**opts)
    else:
        k=Kernel(a.kind,a.width,a.length,not a.unsigned,a.fraction,a.output_width,tuple(a.coefficients))
        if cmd=='benchmark':
            budgets={}
            for entry in a.budget:
                key,sep,value=entry.partition('=')
                if not sep or key in budgets: raise ValueError('invalid or duplicate structural budget')
                budgets[key]=int(value)
            r=benchmark.benchmark(k,a.out,count=a.count,seed=a.seed,budgets=budgets,**opts)
        elif cmd=='explore': r=explore.explore(k,a.out,cycles=a.cycles,seed=a.seed,**opts)
        else:
            arch=CompactTree(k,'tree',k.length) if a.architecture=='compact' else Architecture(k,a.architecture,a.lanes if a.architecture=='folded' else k.length)
            r=deploy.build(arch,a.out,**opts)
    rows=r.get('exports',r.get('candidates',[r])); statuses=[s['status'] for row in rows for s in row.get('stages',{}).values()]
    rc=int(a.execute and (not statuses or any(s!='pass' for s in statuses)))
    return {'experiment_id':ledger.record(cmd,a.out),'report':str(a.out.resolve()/'report.json'),'external_statuses':statuses},rc


def main(argv=None):
    p=parser(); a=p.parse_args(argv)
    try: result,rc=execute(a)
    except (ValueError,KeyError,OSError) as exc: p.error(str(exc))
    print(json.dumps(result,indent=2)); return rc

if __name__=='__main__': raise SystemExit(main())
