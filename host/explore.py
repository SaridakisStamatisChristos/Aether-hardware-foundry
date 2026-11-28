"""Generate and compare reduction architectures, with optional real RTL tool execution."""
import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
import random
from host.architecture import Kernel, candidates, pareto, Machine
from host.foundry import run_tool, netlist_metrics


def stimulus(k, cycles=256, seed=20261128):
    if type(cycles) is not int or not 1<=cycles<=10000: raise ValueError('cycles must be 1..10000')
    rng=random.Random(seed)
    edge=[k.minimum,k.maximum,0,1 if k.maximum>=1 else k.minimum]
    for i in range(cycles):
        lanes={p:[edge[(i+j+t)%len(edge)] if i<16 else rng.randint(k.minimum,k.maximum) for j in range(k.length)] for t,p in enumerate(k.ports)}
        yield i in (0, 17) or (i>32 and i%97==0), i<16 or rng.random()<0.8, k.pack(lanes)
    zero={p:0 for p in k.ports}
    for _ in range(k.length+2): yield False,False,zero


def scoreboard(a, stream):
    """Independent contract oracle: acceptance, scheduled completion, reset flush."""
    k=a.kernel; m=Machine(a); pending={}; next_accept=0; result=0; accepted=completed=flushed=0
    rows=[]
    for cycle,(rst,valid,values) in enumerate(stream):
        ready=cycle>=next_accept
        if m.ready!=ready: raise AssertionError(f'ready mismatch at {cycle}')
        if rst:
            flushed+=len(pending); pending.clear(); next_accept=cycle+1; result=0; expected=False
        else:
            if valid and ready:
                due=cycle+a.latency
                if due in pending: raise AssertionError('completion collision')
                pending[due]=k.evaluate(values); next_accept=cycle+a.interval; accepted+=1
            expected=cycle in pending
            if expected: result=pending.pop(cycle); completed+=1
        got=m.step(valid,values,rst)
        if got!=(expected,result) or m.ready!=(cycle+1>=next_accept):
            raise AssertionError(f'architecture mismatch at {cycle}: {got} vs {(expected,result)}')
        rows.append((rst,valid,values,m.ready,expected,result))
    if pending: raise AssertionError('stimulus did not drain')
    return rows, {'cycles':len(rows),'accepted':accepted,'completed':completed,'flushed':flushed}


def testbench(a, rows):
    k=a.kernel; w=k.width*k.length; ow=k.result_width
    lines=['`timescale 1ns/1ps','module tb_kernel;', 'reg clk=0, rst=1, in_valid=0;', 'wire in_ready, out_valid;', f'wire [{ow-1}:0] result;']
    lines += [f'reg [{w-1}:0] in_{p}=0;' for p in k.ports]
    lines += ['generated_kernel dut('+', '.join(['.clk(clk)', '.rst(rst)', '.in_valid(in_valid)', '.in_ready(in_ready)', '.out_valid(out_valid)', '.result(result)']+[f'.in_{p}(in_{p})' for p in k.ports])+');', 'initial begin']
    for i,(rst,valid,values,ready,done,result) in enumerate(rows):
        lines += [f'  rst={int(rst)}; in_valid={int(valid)};']+[f"  in_{p}={w}'h{values[p]:x};" for p in k.ports]
        lines += [f"  #5; clk=1; #1; if (in_ready !== 1'b{int(ready)} || out_valid !== 1'b{int(done)} || result !== {ow}'h{result:x}) $fatal(1, \"cycle {i}\");",'  #4; clk=0;']
    return '\n'.join(lines+[f'  $display("PASS {len(rows)} cycles"); $finish;', 'end','endmodule',''])


def explore(k, out, *, cycles=256, seed=20261128, execute=False, timeout=120):
    if type(timeout) is not int or not 1<=timeout<=3600: raise ValueError('invalid timeout')
    arch=candidates(k); front=pareto(arch)
    if type(cycles) is not int or not 1<=cycles<=10000 or len(arch)*(cycles+k.length+2)>200000:
        raise ValueError('invalid cycles or exploration exceeds 200000 candidate-cycles')
    stream=list(stimulus(k,cycles,seed))
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=False)
    report={'schema':1,'kernel':{**asdict(k),'coefficients':list(k.coefficients)},'accumulator_width':k.acc_width,'result_width':k.result_width,'seed':seed,
            'objective_basis':'structural estimates only, not mapped FPGA area or timing','candidates':[],'pareto':[a.name for a in front],
            'structural_choices':{key:min(front,key=lambda a:(a.metrics()[key],a.metrics()['register_bits'],a.metrics()['multiplier_slots'],a.name)).name
                                  for key in ('multiplier_slots','latency_cycles','initiation_interval','register_bits')}}
    for a in arch:
        folder=out/a.name; folder.mkdir()
        rows,evidence=scoreboard(a,stream)
        sources={'kernel.sv':a.verilog(),'tb_kernel.sv':testbench(a,rows)}
        for name,body in sources.items(): (folder/name).write_text(body,encoding='utf-8')
        row={'name':a.name,'metrics':a.metrics(),'software':evidence,'sha256':{n:hashlib.sha256((folder/n).read_bytes()).hexdigest() for n in sources},
             'stages':{s:{'status':'not_run'} for s in ('compile','simulate','synthesize')}}
        if execute:
            stages=row['stages']; stages['compile']=run_tool(folder,'iverilog',['-g2012','-s','tb_kernel','-o','sim','kernel.sv','tb_kernel.sv'],timeout)
            if stages['compile']['status']=='pass': stages['simulate']=run_tool(folder,'vvp',['sim'],timeout)
            stages['synthesize']=run_tool(folder,'yosys',['-p','read_verilog -sv kernel.sv; synth -top generated_kernel; check -assert; write_json netlist.json'],timeout)
            if stages['synthesize']['status']=='pass':
                try: stages['synthesize']['netlist']=netlist_metrics(folder/'netlist.json','generated_kernel')
                except (OSError,ValueError,TypeError,KeyError) as exc: stages['synthesize'].update(status='error',error=str(exc))
        report['candidates'].append(row)
    (out/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kind',choices=['dot','squares','fir'],default='dot'); p.add_argument('--width',type=int,default=8)
    p.add_argument('--length',type=int,default=8); p.add_argument('--unsigned',action='store_true'); p.add_argument('--fraction',type=int,default=0)
    p.add_argument('--output-width',type=int); p.add_argument('--coefficients',type=int,nargs='*',default=[])
    p.add_argument('--out',required=True,type=Path); p.add_argument('--cycles',type=int,default=256); p.add_argument('--seed',type=int,default=20261128)
    p.add_argument('--execute',action='store_true'); p.add_argument('--timeout',type=int,default=120)
    a=p.parse_args(); k=Kernel(a.kind,a.width,a.length,not a.unsigned,a.fraction,a.output_width,tuple(a.coefficients))
    r=explore(k,a.out,cycles=a.cycles,seed=a.seed,execute=a.execute,timeout=a.timeout)
    print(json.dumps(r,indent=2,sort_keys=True))
    return int(a.execute and any(s['status']!='pass' for c in r['candidates'] for s in c['stages'].values()))

if __name__=='__main__': raise SystemExit(main())
