"""Fair workload comparison: all candidates complete the same ordered vectors."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import random
from fractions import Fraction
from host.architecture import Kernel, Machine, candidates
from host.precision import CompactTree
from host.explore import testbench
from host.foundry import run_tool, netlist_metrics


def workload(k,count,seed):
    if type(count) is not int or not 1<=count<=2048: raise ValueError('count must be 1..2048')
    rng=random.Random(seed); edge=[k.minimum,k.maximum,0, k.minimum if k.signed else 1]
    for i in range(count):
        yield k.pack({p:[edge[(i+j+t)%4] if i<16 else rng.randint(k.minimum,k.maximum) for j in range(k.length)] for t,p in enumerate(k.ports)})


def measure(a, vectors):
    k=a.kernel; m=Machine(a); expected=[k.evaluate(v) for v in vectors]
    if not expected: raise ValueError('empty workload')
    rows=[]; pending=[]; submitted=done=0; observed=[]; delays=[]
    zero={p:0 for p in k.ports}; m.step(reset=True); rows.append((True,False,zero,m.ready,False,0))
    cycle=0
    while done<len(expected):
        if cycle>=len(expected)*a.interval+a.latency+1: raise AssertionError('benchmark stalled')
        valid=submitted<len(expected); values=vectors[submitted] if valid else zero
        if valid and m.ready:
            if isinstance(a,CompactTree) and a.evaluate_bits(values)!=expected[submitted]: raise AssertionError('compact arithmetic mismatch')
            pending.append(cycle); submitted+=1
        out,result=m.step(valid,values)
        if out:
            if not pending or result!=expected[done]: raise AssertionError('wrong result/order')
            delay=cycle-pending.pop(0)
            if delay!=a.latency: raise AssertionError('wrong latency')
            delays.append(delay); observed.append(result); done+=1
        rows.append((False,valid,values,m.ready,out,result)); cycle+=1
    # Extra idle cycles catch unexpected or duplicated output.
    for _ in range(a.latency+1):
        out,result=m.step(False,zero)
        if out: raise AssertionError('duplicate output')
        rows.append((False,False,zero,m.ready,out,result))
    if pending or submitted!=done: raise AssertionError('lost input')
    rate=Fraction(done,cycle)
    return rows, {'completed':done,'cycles_excluding_reset_and_idle_drain':cycle,'latency_min':min(delays),'latency_max':max(delays),
                  'results_per_cycle':float(rate),'rate_fraction':str(rate),'result_sha256':digest(observed)}


def digest(value): return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def select(rows,budgets):
    keys={'multiplier_slots','adder_slots','register_bits','latency_cycles','initiation_interval'}
    if set(budgets)-keys or any(type(v) is not int or v<0 for v in budgets.values()): raise ValueError('invalid structural budget')
    eligible=[r for r in rows if all(r['metrics'][k]<=v for k,v in budgets.items())]
    return sorted(eligible,key=lambda r:(r['metrics']['initiation_interval'],r['metrics']['latency_cycles'],r['metrics']['register_bits'],r['name']))


def benchmark(k,out,*,count=64,seed=20261128,budgets=None,execute=False,timeout=120):
    if type(timeout) is not int or not 1<=timeout<=3600: raise ValueError('invalid timeout')
    vectors=list(workload(k,count,seed)); arch=(*candidates(k),CompactTree(k,'tree',k.length))
    if count*sum(a.interval+a.latency+1 for a in arch)>300000: raise ValueError('benchmark exceeds cycle budget')
    budgets={} if budgets is None else budgets
    select([],budgets)
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=False)
    report={'schema':1,'kernel':asdict(k),'seed':seed,'workload_sha256':digest(vectors),'count':count,'budgets':budgets,'basis':'software cycle model and structural estimates, not measured FPGA performance','candidates':[]}
    for a in arch:
        folder=out/a.name; folder.mkdir(); rows, stats=measure(a,vectors)
        sources={'kernel.sv':a.verilog(),'tb_kernel.sv':testbench(a,rows)}
        for name,src in sources.items(): (folder/name).write_text(src,encoding='utf-8')
        stages={s:{'status':'not_run'} for s in ('compile','simulate','synthesize')}
        if execute:
            stages['compile']=run_tool(folder,'iverilog',['-g2012','-s','tb_kernel','-o','sim','kernel.sv','tb_kernel.sv'],timeout)
            if stages['compile']['status']=='pass': stages['simulate']=run_tool(folder,'vvp',['sim'],timeout)
            stages['synthesize']=run_tool(folder,'yosys',['-p','read_verilog -sv kernel.sv; synth -top generated_kernel; check -assert; write_json netlist.json'],timeout)
            if stages['synthesize']['status']=='pass':
                try: stages['synthesize']['netlist']=netlist_metrics(folder/'netlist.json','generated_kernel')
                except (OSError,ValueError,TypeError,KeyError) as e: stages['synthesize'].update(status='error',error=str(e))
        report['candidates'].append({'name':a.name,'metrics':a.metrics(),'benchmark':stats,'stages':stages,'sha256':{n:hashlib.sha256(src.encode()).hexdigest() for n,src in sources.items()}})
    eligible=select(report['candidates'],budgets)
    report['structural_choice']=eligible[0]['name'] if eligible else None
    report['eligible']=[r['name'] for r in eligible]
    (out/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--kind',choices=['dot','squares','fir'],default='dot'); p.add_argument('--width',type=int,default=8); p.add_argument('--length',type=int,default=8); p.add_argument('--unsigned',action='store_true'); p.add_argument('--fraction',type=int,default=0); p.add_argument('--output-width',type=int); p.add_argument('--coefficients',type=int,nargs='*',default=[]); p.add_argument('--count',type=int,default=64); p.add_argument('--seed',type=int,default=20261128); p.add_argument('--budget',action='append',default=[],metavar='METRIC=LIMIT'); p.add_argument('--out',required=True); p.add_argument('--execute',action='store_true'); p.add_argument('--timeout',type=int,default=120)
    a=p.parse_args(); budgets={}
    for entry in a.budget:
        key,_,value=entry.partition('=')
        if key in budgets: p.error('duplicate budget')
        try: budgets[key]=int(value)
        except ValueError: p.error('budget requires METRIC=LIMIT')
    k=Kernel(a.kind,a.width,a.length,not a.unsigned,a.fraction,a.output_width,tuple(a.coefficients)); r=benchmark(k,a.out,count=a.count,seed=a.seed,budgets=budgets,execute=a.execute,timeout=a.timeout)
    print(json.dumps(r,indent=2,sort_keys=True)); return int(a.execute and any(s['status']!='pass' for c in r['candidates'] for s in c['stages'].values()))

if __name__=='__main__': raise SystemExit(main())
