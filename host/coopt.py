"""Joint instruction-count and routed FPGA optimization on a bounded corpus."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import itertools
import json
from pathlib import Path
from host import board, isa_discovery as isa
from host.discovery import RESOURCE_KEYS
from host.physical_explore import validate_execution

MAX_LUT4 = 8640


def plan(training, holdout, limit=4):
    if type(limit) is not int or not 1<=limit<=8:
        raise ValueError('candidate limit must be 1..8')
    train, test=isa.programs(training),isa.programs(holdout)
    if len(train)+len(test)>128:
        raise ValueError('combined corpus exceeds 128 programs')
    if set(map(tuple,train)) & set(map(tuple,test)):
        raise ValueError('training and holdout contain identical assembled programs')
    scores=[{'pair':list(pair),'saved':sum(len(p)-len(isa.rewrite(p,pair)) for p in train)}
            for pair in itertools.product(isa.OPS,repeat=2)]
    scores.sort(key=lambda r:(-r['saved'],r['pair']))
    positive=[r for r in scores if r['saved']>0]
    pairs=[tuple(r['pair']) for r in positive[:limit]]
    return train,test,scores,pairs


def expected_programs(programs,pair):
    return programs if pair is None else [isa.rewrite(p,pair) for p in programs]


def name_for(pair):
    return 'baseline' if pair is None else 'fused_%x_%x'%pair


def objective(row):
    m=row['measurement']
    return (row['training_steps'],*[m['max_resources'][k] for k in RESOURCE_KEYS],-m['min_fmax_mhz'])


def select(rows,budget):
    eligible=[r for r in rows if r['qualified'] and r['measurement']['max_resources']['LUT4']<=budget]
    def dominates(a,b):
        x,y=objective(a),objective(b)
        return x!=y and all(i<=j for i,j in zip(x,y))
    pareto=[r for r in eligible if not any(dominates(s,r) for s in eligible)]
    complete=bool(rows) and all(r['qualified'] for r in rows)
    choice=min(pareto,key=lambda r:(objective(r),r['name']))['name'] if complete and pareto else None
    return [r['name'] for r in pareto],choice,complete


def verify_trial(t,seed,folder,source,target):
    hashes={n:hashlib.sha256(d).hexdigest() for n,d in source.items()}
    if (t['seed'],t['target'],t['device'],t['clock_mhz'],t['source_sha256'])!=(seed,target,board.DEVICE,board.FREQUENCY,hashes):
        raise ValueError('inconsistent trial identity')
    for n,h in hashes.items():
        if hashlib.sha256((folder/n).read_bytes()).hexdigest()!=h:
            raise ValueError('source artifact mismatch')
    if not t['qualified']:
        return None
    if set(t['stages'])!={'map','route','pack'} or any(s['status']!='pass' for s in t['stages'].values()):
        raise ValueError('inconsistent qualification evidence')
    board.check_netlist(folder/'mapped.json',board.TOP)
    board.check_netlist(folder/'routed.json')
    if hashlib.sha256((folder/'mapped.json').read_bytes()).hexdigest()!=t['mapped_sha256']:
        raise ValueError('mapping artifact mismatch')
    image=(folder/'image.fs').read_bytes()
    if not image or hashlib.sha256(image).hexdigest()!=t['bitstream_sha256']:
        raise ValueError('bitstream artifact mismatch')
    timing=board.timing_metrics(folder/'timing.json')
    if timing!=t['timing']:
        raise ValueError('timing artifact mismatch')
    # Missing resource counters are errors, never implicit zero.
    return {'resources':{k:timing['utilization'][k]['used'] for k in RESOURCE_KEYS},
            'fmax_mhz':min(c['achieved'] for c in timing['fmax'].values())}


def optimize(training,holdout,out,*,limit=4,max_lut4=MAX_LUT4,seeds=(42,7,101),workers=2,execute=False,timeout=600):
    seeds=validate_execution(seeds,timeout,workers)
    if type(max_lut4) is not int or not 1<=max_lut4<=MAX_LUT4:
        raise ValueError('invalid LUT4 budget')
    train,test,scores,pairs=plan(training,holdout,limit)
    programs=train+test
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=False)
    def run(pair):
        name=name_for(pair); folder=out/name
        expected=expected_programs(programs,pair)
        train_steps=sum(map(len,expected[:len(train)]))
        test_steps=sum(map(len,expected[len(train):]))
        r=isa.build(training+holdout,folder,pair=pair,baseline=pair is None,execute=execute,seeds=seeds,timeout=timeout)
        source,identity=(board.source_inputs('cpu-pipelined'),0x10048574c) if pair is None else isa.sources(pair)
        if (r['pair'],r['identity'],r['original_programs'],r['rewritten_programs'])!=(list(pair) if pair is not None else None,identity,programs,expected):
            raise ValueError('inconsistent CPU or rewrite evidence')
        if (r['original_steps'],r['rewritten_steps'])!=(sum(map(len,programs)),train_steps+test_steps):
            raise ValueError('inconsistent instruction counts')
        if set(r['stages'])!={'compile','simulate','uart_compile','uart_simulate'}:
            raise ValueError('missing functional stages')
        if len(r['trials']) not in (0,len(seeds)):
            raise ValueError('incomplete trial sequence')
        functional=all(s['status']=='pass' for s in r['stages'].values())
        target='cpu-pipelined' if pair is None else 'fused-cpu'
        trials=[verify_trial(t,seed,folder/str(seed),source,target) for seed,t in zip(seeds,r['trials'])]
        qualified=execute and functional and len(trials)==len(seeds) and all(t is not None for t in trials)
        if r['qualified']!=qualified:
            raise ValueError('inconsistent CPU qualification')
        measurement=None
        if qualified:
            measurement={'max_resources':{k:max(t['resources'][k] for t in trials) for k in RESOURCE_KEYS},
                         'min_fmax_mhz':min(t['fmax_mhz'] for t in trials),
                         'estimated_training_step_service_cycles':4*train_steps,
                         'estimated_holdout_step_service_cycles':4*test_steps}
        return {'name':name,'pair':r['pair'],'training_steps':train_steps,'holdout_steps':test_steps,
                'qualified':qualified,'measurement':measurement,'report':name+'/report.json'}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows=list(pool.map(run,[None,*pairs]))
    pareto,choice,complete=select(rows,max_lut4)
    report={'schema':1,'training_programs':train,'holdout_programs':test,'training_scores':scores,
            'candidate_limit':limit,'excluded_positive_pairs':[r['pair'] for r in scores if r['saved']>0 and tuple(r['pair']) not in pairs],
            'max_lut4':max_lut4,'seeds':list(seeds),'device':board.DEVICE,'clock_mhz':board.FREQUENCY,
            'candidates':rows,'qualified_pareto':pareto,'choice':choice,'comparison_ready':complete,
            'selection_basis':'training steps then routed resource vector then worst-case fmax; holdout savings excluded from ranking',
            'timing_scope':'four internal STEP service cycles per executed instruction; excludes UART, request gaps, program loading and host overhead',
            'physical_validation':'not_run'}
    (out/'report.json').write_bytes((json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--training',type=Path,required=True); p.add_argument('--holdout',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True); p.add_argument('--limit',type=int,default=4)
    p.add_argument('--max-lut4',type=int,default=MAX_LUT4); p.add_argument('--seeds',type=int,nargs='+',default=[42,7,101])
    p.add_argument('--workers',type=int,default=2); p.add_argument('--timeout',type=int,default=600); p.add_argument('--execute',action='store_true')
    a=p.parse_args(argv)
    r=optimize(json.loads(a.training.read_text(encoding='utf-8')),json.loads(a.holdout.read_text(encoding='utf-8')),a.out,
               limit=a.limit,max_lut4=a.max_lut4,seeds=a.seeds,workers=a.workers,execute=a.execute,timeout=a.timeout)
    print(json.dumps(r,indent=2,sort_keys=True)); return int(a.execute and (not r['comparison_ready'] or r['choice'] is None))


if __name__=='__main__': raise SystemExit(main())
