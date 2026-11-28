"""Bounded accelerator discovery with common functional and routed-device evidence."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from host import board
from host.architecture import Kernel, candidates
from host.precision import CompactTree
from host.datapath import DatapathTree, equivalence_sources, equivalence_command
from host.benchmark import workload, measure, digest
from host.explore import stimulus, scoreboard, testbench
from host.deploy import fixture
from host.physical_explore import validate_execution

# A deterministic, bounded exhaustive enumeration, not a heuristic search.
DEFAULT_SEEDS = (42, 7)
RESOURCE_KEYS = ('LUT4', 'DFF', 'MULT9X9', 'MULT18X18', 'MULT36X36', 'MULTADDALU18X18', 'MULTALU18X18', 'MULTALU36X18', 'ALU54D', 'PADD9', 'PADD18', 'BSRAM', 'RAM16SDP4')


def bank(k, *, optimized=False):
    if type(optimized) is not bool: raise ValueError('invalid optimization flag')
    if k.width*k.length > 32 or k.result_width > 64:
        raise ValueError('UART image requires <=32 packed bits per input and <=64 output bits')
    base = (*candidates(k), CompactTree(k, 'tree', k.length))
    return base + tuple(DatapathTree(k, 'tree', k.length, order) for order in ('source','width')) if optimized else base


def sha(data):
    return hashlib.sha256(data).hexdigest()


def objectives(row):
    m = row['measurement']
    return (*[m['max_resources'][k] for k in RESOURCE_KEYS],
            m['latency_cycles'], m['initiation_interval'], -m['min_fmax_mhz'])


def frontier(rows):
    eligible = [r for r in rows if r['qualified']]
    def dominates(a,b):
        x,y = objectives(a),objectives(b)
        return x != y and all(i<=j for i,j in zip(x,y))
    return [r['name'] for r in eligible if not any(dominates(s,r) for s in eligible)]


def verify(a, folder, vectors, stream, execute, timeout):
    folder.mkdir()
    rows, stats = measure(a, vectors)
    reset_rows, reset_stats = scoreboard(a, stream)
    sources = board.source_inputs('accelerator', architecture=a)
    sources.update({'tb_benchmark.sv':testbench(a,rows).encode(),
                    'tb_reset.sv':testbench(a,reset_rows).encode(),
                    'tb_uart_kernel.sv':fixture(a).encode()})
    if isinstance(a,DatapathTree): sources.update(equivalence_sources(a))
    for name,data in sources.items(): (folder/name).write_bytes(data)
    stages = {}
    for label, top, files in (
        ('benchmark','tb_kernel',['kernel.sv','tb_benchmark.sv']),
        ('reset','tb_kernel',['kernel.sv','tb_reset.sv']),
        ('uart','tb_uart_kernel',['uart.sv','lab_top.sv','kernel.sv','kernel_serial_top.sv','tb_uart_kernel.sv'])):
        compile_name, sim_name = label+'_compile', label+'_simulate'
        stages[compile_name] = stages[sim_name] = {'status':'not_run'}
        if execute:
            stages[compile_name] = board.stage(folder,compile_name,['iverilog','-g2012','-s',top,'-o',label+'.sim',*files],timeout)
            if stages[compile_name]['status']=='pass':
                stages[sim_name] = board.stage(folder,sim_name,['vvp',label+'.sim'],timeout)
    if isinstance(a,DatapathTree):
        stages['bounded_equivalence'] = board.stage(folder,'bounded_equivalence',equivalence_command(a),timeout) if execute else {'status':'not_run'}
    return {'benchmark':stats,'reset_scoreboard':reset_stats,'stages':stages,
            'source_sha256':{n:sha(d) for n,d in sources.items()}}


def routed_measurement(a, trials):
    if not all(t['qualified'] for t in trials): return None
    for t in trials:
        if set(t['stages'])!={'map','route','pack'} or any(s['status']!='pass' for s in t['stages'].values()):
            raise ValueError('inconsistent route qualification')
    # Missing resource counters are NOT interpreted as zero.
    max_resources={key:max(t['timing']['utilization'][key]['used'] for t in trials) for key in RESOURCE_KEYS}
    fmax=min(c['achieved'] for t in trials for c in t['timing']['fmax'].values())
    return {'max_resources':max_resources,'min_fmax_mhz':fmax,
            'latency_cycles':a.latency,'initiation_interval':a.interval,
            'estimated_core_results_per_second_at_board_clock':board.FREQUENCY*1e6/a.interval}


def discover(k,out,*,count=32,seed=20261128,seeds=DEFAULT_SEEDS,workers=2,execute=False,timeout=600,optimized=False):
    seeds=validate_execution(seeds,timeout,workers)
    if type(seed) is not int or not 0<=seed<2**32: raise ValueError('invalid workload seed')
    arch=bank(k,optimized=optimized)
    vectors=list(workload(k,count,seed))
    if count*sum(a.interval+a.latency+1 for a in arch)>300000:
        raise ValueError('discovery exceeds cycle budget')
    stream=list(stimulus(k,128,seed))
    expected=digest([k.evaluate(v) for v in vectors])
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=False)
    def trial(a):
        folder=out/a.name; folder.mkdir()
        verification=verify(a,folder/'verify',vectors,stream,execute,timeout)
        if verification['benchmark']['result_sha256']!=expected: raise AssertionError('workload mismatch')
        trials=[]
        functional=all(s['status']=='pass' for s in verification['stages'].values())
        if not execute or functional:
            reuse=None
            for seed_value in seeds:
                path=folder/str(seed_value)
                r=board.build('accelerator',path,architecture=a,execute=execute,seed=seed_value,timeout=timeout,reuse_map=reuse)
                source=board.source_inputs('accelerator',architecture=a)
                hashes={n:sha(d) for n,d in source.items()}
                if (r['target'],r['seed'],r['device'],r['clock_mhz'],r['source_sha256'])!=('accelerator',seed_value,board.DEVICE,board.FREQUENCY,hashes):
                    raise ValueError('trial identity mismatch')
                if any(verification['source_sha256'][n]!=v for n,v in hashes.items()): raise ValueError('tested and routed sources differ')
                if reuse is None and execute and r['stages']['map']['status']=='pass' and r.get('mapped_sha256'):
                    reuse=path
                trials.append(r)
        qualified=functional and len(trials)==len(seeds) and all(t['qualified'] for t in trials)
        return {'name':a.name,'structural':a.metrics(),'verification':verification,'trials':trials,
                'qualified':qualified,'measurement':routed_measurement(a,trials) if qualified else None}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows=list(pool.map(trial,arch))
    pareto=frontier(rows)
    complete=all(r['qualified'] for r in rows)
    report={'schema':1,'kernel':{**asdict(k),'coefficients':list(k.coefficients)},'device':board.DEVICE,
            'clock_mhz':board.FREQUENCY,'seeds':list(seeds),'workload_seed':seed,'workload_count':count,
            'optimized_datapath':optimized,
            'workload_sha256':digest(vectors),'expected_result_sha256':expected,'candidates':rows,
            'comparison_ready':complete,'qualified_pareto':pareto,
            'area_choice':min((r for r in rows if r['name'] in pareto),key=lambda r:(objectives(r),r['name']))['name'] if complete else None,
            'basis':'routed resource counts and fmax; modeled core latency/interval; no serial throughput, power or physical validation'}
    (out/'report.json').write_bytes((json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kind',choices=['dot','squares','fir'],default='dot')
    p.add_argument('--width',type=int,default=8); p.add_argument('--length',type=int,default=3)
    p.add_argument('--unsigned',action='store_true'); p.add_argument('--fraction',type=int,default=0)
    p.add_argument('--output-width',type=int); p.add_argument('--coefficients',type=int,nargs='*',default=[])
    p.add_argument('--count',type=int,default=32); p.add_argument('--seed',type=int,default=20261128)
    p.add_argument('--seeds',type=int,nargs='+',default=DEFAULT_SEEDS); p.add_argument('--workers',type=int,default=2)
    p.add_argument('--timeout',type=int,default=600); p.add_argument('--out',required=True,type=Path)
    p.add_argument('--optimized',action='store_true',help='include modular sparse datapath trees')
    p.add_argument('--execute',action='store_true'); a=p.parse_args(argv)
    k=Kernel(a.kind,a.width,a.length,not a.unsigned,a.fraction,a.output_width,tuple(a.coefficients))
    r=discover(k,a.out,count=a.count,seed=a.seed,seeds=a.seeds,workers=a.workers,execute=a.execute,timeout=a.timeout,optimized=a.optimized)
    print(json.dumps(r,indent=2,sort_keys=True,allow_nan=False))
    return int(a.execute and not r['comparison_ready'])


if __name__=='__main__': raise SystemExit(main())
