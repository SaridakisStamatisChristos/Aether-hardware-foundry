"""Qualify identical generated designs on independently constrained FPGA profiles."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
from host import board, multi
from host.architecture import Kernel
from host.precision import CompactTree
from host.deploy import fixture
from host.physical_explore import validate_execution

TARGETS = ('cpu-pipelined','fir','multi')
GOWIN_RESOURCES = ('LUT4','DFF','MULT9X9','MULT18X18','MULT36X36','BSRAM','RAM16SDP4')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def design(target, config=None):
    if target not in TARGETS:
        raise ValueError('unsupported portable design')
    if target == 'multi':
        if config is None:
            config=json.loads((board.ROOT/'examples/multi.json').read_text(encoding='utf-8'))
        entries=multi.parse(config)
        return multi.sources(entries), multi.fixtures(entries)['tb_multi_uart.sv'], 'multi-accelerator'
    if config is not None:
        raise ValueError('configuration is only valid for multi')
    src=board.source_inputs(target)
    if target=='cpu-pipelined':
        tb=(board.ROOT/'tests/tb_uart.sv').read_bytes()
    else:
        k=Kernel('fir',8,3,True,3,None,(0,-7,8))
        tb=fixture(CompactTree(k,'tree',k.length)).encode()
    return src,tb,target


def board_fixture(template, board_id):
    top,_,_,frequency,_,_=board.board_parameters(board_id)
    divisor=(int(frequency*1_000_000)+115200//2)//115200
    text=template.decode('utf-8')
    substitutions=[
        (r'\bmodule tb_(?:uart(?:_kernel)?|multi_uart);','module tb_board_uart;'),
        (r'localparam DIV=16;',f'localparam DIV={divisor};'),
        (r'(?:lab_top|kernel_serial_top|multi_serial_top) #\(\.DIV\(DIV\),\.GAP\(DIV\*30\)\) dut\(clk,rst,rx,tx\);',
         f'{top} dut(clk,~rst,rx,tx);'),
        (r'initial begin #[0-9]+; \$fatal\(1,"UART watchdog"\);',
         'initial begin #300000000; $fatal(1,"UART watchdog");')]
    for pattern,replacement in substitutions:
        text,n=re.subn(pattern,lambda _:replacement,text)
        if n!=1:
            raise ValueError('unexpected UART fixture contract')
    return text.encode(),divisor


def validate_trial(r, folder, board_id, target, seed, sources):
    top,device,family,frequency,_,image=board.board_parameters(board_id)
    hashes={n:sha(d) for n,d in sources.items()}
    if (r['board'],r['target'],r['device'],r['family'],r['clock_mhz'],r['seed'],r['source_sha256'])!=(board_id,target,device,family,frequency,seed,hashes):
        raise ValueError('trial identity mismatch')
    for n,h in hashes.items():
        if sha((folder/n).read_bytes())!=h:
            raise ValueError('source artifact mismatch')
    if not r['qualified']:
        return None
    if set(r['stages'])!={'map','route','pack'} or any(s['status']!='pass' for s in r['stages'].values()):
        raise ValueError('inconsistent qualification evidence')
    board.check_netlist(folder/'mapped.json',top)
    board.check_netlist(folder/'routed.json')
    if sha((folder/'mapped.json').read_bytes())!=r['mapped_sha256']:
        raise ValueError('mapping artifact mismatch')
    timing=board.timing_metrics(folder/'timing.json',board_id=board_id)
    if timing!=r['timing']:
        raise ValueError('timing artifact mismatch')
    if board_id==board.ICE_BOARD:
        asc=(folder/'routed.asc').read_bytes()
        if not asc.lstrip().startswith(b'.comment') or sha(asc)!=r['asc_sha256']:
            raise ValueError('ASC artifact mismatch')
    data=(folder/image).read_bytes()
    if not data or sha(data)!=r['bitstream_sha256']:
        raise ValueError('bitstream artifact mismatch')
    keys=board.ICE_RESOURCES if board_id==board.ICE_BOARD else GOWIN_RESOURCES
    return {'native_resources':{k:timing['utilization'][k] for k in keys},
            'fmax_mhz':min(c['achieved'] for c in timing['fmax'].values())}


def qualify(target,out,*,config=None,boards=board.BOARD_IDS,seeds=(42,7,101),workers=2,execute=False,timeout=600):
    seeds=validate_execution(seeds,timeout,workers)
    boards=tuple(boards)
    if not boards or len(set(boards))!=len(boards) or any(b not in board.BOARD_IDS for b in boards):
        raise ValueError('invalid board selection')
    base,tb,kind=design(target,config)
    shared={n:sha(d) for n,d in base.items() if n.endswith('.sv') and n!='top.sv'}
    prepared=[]
    for board_id in boards:
        src=board.retarget(base,board_id)
        if {n:sha(d) for n,d in src.items() if n.endswith('.sv') and n!='top.sv'}!=shared:
            raise ValueError('retargeting changed computational RTL')
        body,divisor=board_fixture(tb,board_id)
        prepared.append((board_id,src,body,divisor))
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=False)
    def run(prep):
        board_id,src,body,divisor=prep
        folder=out/board_id; folder.mkdir()
        check=folder/'verify'; check.mkdir()
        for n,d in {**src,'tb_board_uart.sv':body}.items():
            (check/n).write_bytes(d)
        rtl=[n for n in src if n.endswith('.sv')]
        stages={n:{'status':'not_run'} for n in ('compile','simulate')}
        if execute:
            stages['compile']=board.stage(check,'compile',['iverilog','-g2012','-s','tb_board_uart','-o','sim',*rtl,'tb_board_uart.sv'],timeout)
            if stages['compile']['status']=='pass':
                stages['simulate']=board.stage(check,'simulate',['vvp','sim'],timeout)
        functional=all(s['status']=='pass' for s in stages.values())
        trials=[]; measurements=[]; reuse=None
        if not execute or functional:
            for seed in seeds:
                path=folder/str(seed)
                r=board.build_sources(kind,path,src,board_id=board_id,seed=seed,execute=execute,timeout=timeout,reuse_map=reuse)
                measurements.append(validate_trial(r,path,board_id,kind,seed,src))
                trials.append(r)
                if execute and reuse is None and r['stages']['map']['status']=='pass' and r.get('mapped_sha256'):
                    reuse=path
        qualified=execute and functional and len(trials)==len(seeds) and all(m is not None for m in measurements)
        _,device,family,frequency,_,image=board.board_parameters(board_id)
        summary=None
        if qualified:
            keys=measurements[0]['native_resources']
            resources={}
            for key in keys:
                capacities={m['native_resources'][key]['available'] for m in measurements}
                if len(capacities)!=1:
                    raise ValueError('inconsistent device capacity')
                resources[key]={'used':max(m['native_resources'][key]['used'] for m in measurements),
                                'available':capacities.pop()}
            summary={'worst_case_native_resources':resources,
                     'min_fmax_mhz':min(m['fmax_mhz'] for m in measurements)}
        return {'board':board_id,'device':device,'family':family,'clock_mhz':frequency,
                'image_name':image,'uart_divisor':divisor,'fixture_sha256':sha(body),
                'stages':stages,'trials':trials,'qualified':qualified,'measurement':summary}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows=list(pool.map(run,prepared))
    passed=all(r['qualified'] for r in rows)
    report={'schema':1,'target':target,'common_rtl_sha256':shared,'seeds':list(seeds),'boards':rows,
            'all_requested_qualified':passed,'cross_family_qualified':passed and set(boards)==set(board.BOARD_IDS),
            'basis':'same application RTL; board-specific oscillator, constraints and native resources; no cross-family area ranking',
            'physical_validation':'not_run'}
    (out/'report.json').write_bytes((json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+'\n').encode())
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--target',choices=TARGETS,default='cpu-pipelined')
    p.add_argument('--config',type=Path)
    p.add_argument('--boards',choices=board.BOARD_IDS,nargs='+',default=board.BOARD_IDS)
    p.add_argument('--seeds',type=int,nargs='+',default=[42,7,101])
    p.add_argument('--workers',type=int,default=2)
    p.add_argument('--timeout',type=int,default=600)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args(argv)
    config=json.loads(a.config.read_text(encoding='utf-8')) if a.config else None
    r=qualify(a.target,a.out,config=config,boards=a.boards,seeds=a.seeds,workers=a.workers,execute=a.execute,timeout=a.timeout)
    print(json.dumps(r,indent=2,sort_keys=True,allow_nan=False))
    return int(a.execute and not r['all_requested_qualified'])


if __name__=='__main__': raise SystemExit(main())
