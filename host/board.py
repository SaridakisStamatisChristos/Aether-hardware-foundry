"""Device-specific Gowin build; never programs physical hardware."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
from host.architecture import Kernel, Architecture
from host.precision import CompactTree
from host.deploy import wrapper

ROOT = Path(__file__).resolve().parents[1]
BOARD = ROOT / 'boards/tang_nano_9k_usb'
TOP = 'tang_nano_9k_usb'
DEVICE = 'GW1NR-LV9QN88PC6/I5'
FAMILY = 'GW1N-9C'
FREQUENCY = 27.0
# Preserve historical explicit target names; only the omitted CLI target changes.
DEFAULT_TARGET = 'cpu-pipelined'
GOWIN_BOARD = 'tang_nano_9k_usb'
ICE_BOARD = 'icebreaker_usb'
BOARD_IDS = (GOWIN_BOARD, ICE_BOARD)
ICE_DEVICE = 'iCE40UP5K-SG48'
ICE_FREQUENCY = 12.0
ICE_TOP = 'icebreaker_usb'
ICE_RESOURCES = ('ICESTORM_LC','ICESTORM_DSP','ICESTORM_RAM','ICESTORM_SPRAM')


def board_parameters(board_id):
    if board_id == GOWIN_BOARD:
        return TOP, DEVICE, FAMILY, FREQUENCY, 'pins.cst', 'image.fs'
    if board_id == ICE_BOARD:
        return ICE_TOP, ICE_DEVICE, 'iCE40UP', ICE_FREQUENCY, 'pins.pcf', 'image.bin'
    raise ValueError('unsupported board profile')


def retarget(sources, board_id):
    """Adapt only the trusted board wrapper and pins, not computational RTL."""
    board_parameters(board_id)
    if board_id == GOWIN_BOARD:
        return dict(sources)
    src = dict(sources)
    top = src['top.sv'].decode('utf-8')
    for old,new in (('module tang_nano_9k_usb(', 'module icebreaker_usb('),
                    ('.CLOCK_HZ(27000000)', '.CLOCK_HZ(12000000)')):
        if top.count(old)!=1:
            raise ValueError('unexpected board wrapper contract')
        top=top.replace(old,new)
    # The same manually asserted, two-cycle release reset contract applies.
    src['top.sv']=top.replace('// Tang Nano 9K onboard USB-UART target.', '// iCEBreaker onboard USB-UART target.').encode()
    del src['pins.cst']
    src['pins.pcf']=(ROOT/'boards'/ICE_BOARD/'pins.pcf').read_bytes()
    return src


def timing_metrics(path, *, board_id=GOWIN_BOARD):
    _, _, _, frequency, _, _ = board_parameters(board_id)
    report = json.loads(Path(path).read_text(encoding='utf-8'))
    clocks, usage = report['fmax'], report['utilization']
    if not isinstance(clocks, dict) or not clocks or not isinstance(usage, dict) or not usage:
        raise ValueError('missing timing or utilization evidence')
    for name, row in clocks.items():
        achieved, constraint = row['achieved'], row['constraint']
        if any(type(x) not in (int, float) or not math.isfinite(x) for x in (achieved, constraint)):
            raise ValueError(f'invalid clock metrics: {name}')
        if constraint < frequency - 0.001 or achieved < max(constraint, frequency):
            raise ValueError(f'clock timing failed: {name}: {achieved} MHz / {constraint} MHz')
    # Gowin DSP packing inserts DUMMY_CELL cluster placeholders; they occupy
    # already-reserved DSP sublocations, not an independently available BEL type.
    # See nextpnr dffbd712, himbaechel/uarch/gowin/pack_dsp.cc.
    physical_resources = False
    for name, row in usage.items():
        used, available = row['used'], row['available']
        if type(used) is not int or type(available) is not int or used < 0 or available < 0:
            raise ValueError(f'invalid utilization: {name}')
        if board_id == GOWIN_BOARD and name == 'DUMMY_CELL' and available == 0:
            continue
        if used > available:
            raise ValueError(f'invalid utilization: {name}')
        if name != 'DUMMY_CELL' and available > 0:
            physical_resources = True
    if not physical_resources:
        raise ValueError('missing physical resource utilization evidence')
    if board_id == ICE_BOARD and any(key not in usage for key in ICE_RESOURCES):
        raise ValueError('missing iCE40 resource counters')
    # Preserve the unmodified counts for auditing, including DUMMY_CELL.
    return {'fmax': clocks, 'utilization': usage}


def stage(folder, name, args, timeout):
    log = folder / (name + '.log')
    if shutil.which(args[0]) is None:
        return {'status': 'unavailable', 'argv': args}
    result = {'argv': args, 'log': log.name}
    try:
        with log.open('wb') as stream:
            p = subprocess.run(args, cwd=folder, stdout=stream, stderr=subprocess.STDOUT,
                               timeout=timeout, check=False)
        result.update(status='pass' if p.returncode == 0 else 'fail', returncode=p.returncode)
    except subprocess.TimeoutExpired:
        result.update(status='timeout')
    except OSError as exc:
        result.update(status='error', error=str(exc))
    return result


def check_netlist(path, top=None):
    modules = json.loads(path.read_text(encoding='utf-8'))['modules']
    if not isinstance(modules, dict) or not modules:
        raise ValueError('missing mapped netlist modules')
    if top is not None:
        expected = {'clk': 'input', 'reset_n': 'input', 'uart_rx_pin': 'input', 'uart_tx_pin': 'output'}
        ports = modules[top]['ports']
        if {name: row['direction'] for name, row in ports.items()} != expected or any(len(row['bits']) != 1 for row in ports.values()):
            raise ValueError('wrong board port contract')


def reuse_mapping(folder, out, report, argv):
    """Reuse a verified map within a single pinned-toolchain experiment."""
    folder = Path(folder)
    previous = json.loads((folder/'report.json').read_text(encoding='utf-8'))
    identity = ('target','device','family','board','source_sha256')
    if any(previous[k] != report[k] for k in identity):
        raise ValueError('mapping source identity mismatch')
    mapped = previous['stages']['map']
    if mapped['status'] != 'pass' or mapped['argv'] != argv:
        raise ValueError('mapping stage not reusable')
    data = (folder/'mapped.json').read_bytes()
    if hashlib.sha256(data).hexdigest() != previous['mapped_sha256']:
        raise ValueError('mapped netlist hash mismatch')
    (out/'mapped.json').write_bytes(data)
    check_netlist(out/'mapped.json', board_parameters(report['board'])[0])
    return {'status': 'pass', 'argv': argv, 'method': 'reuse',
            'origin_seed': previous['seed']}


def source_inputs(target, *, architecture=None, board_id=GOWIN_BOARD):
    if target not in ('cpu', 'cpu-compact', 'cpu-pipelined', 'fir', 'accelerator'):
        raise ValueError('invalid board target')
    if target == 'accelerator':
        if not isinstance(architecture, Architecture):
            raise ValueError('accelerator target requires architecture')
    elif architecture is not None:
        raise ValueError('architecture only valid for accelerator target')
    sources = {n: (ROOT/'rtl'/n).read_bytes() for n in ('uart.sv','lab_top.sv')}
    top = (BOARD/'top.sv').read_text(encoding='utf-8')
    if target in ('cpu', 'cpu-compact'):
        sources['engine.sv'] = (ROOT/'rtl/engine.sv').read_bytes()
        if target == 'cpu-compact':
            sources['engine.sv'] = b'`define AHL_COMPACT_CPU\n' + sources['engine.sv']
    elif target == 'cpu-pipelined':
        sources['lab_top.sv'] = b'`define AHL_PIPELINED_CPU\n' + sources['lab_top.sv']
        sources['engine_pipeline.sv'] = (ROOT/'rtl/engine_pipeline.sv').read_bytes()
    else:
        if target == 'fir':
            k = Kernel('fir', 8, 3, True, 3, None, (0,-7,8))
            a = CompactTree(k,'tree',k.length)
        else:
            a = architecture
        sources['kernel.sv'] = a.verilog().encode('utf-8')
        sources['kernel_serial_top.sv'] = wrapper(a).encode('utf-8')
        top = top.replace('lab_top #', 'kernel_serial_top #')
    sources['top.sv'] = top.encode('utf-8')
    sources['pins.cst'] = (BOARD/'pins.cst').read_bytes()
    return retarget(sources, board_id)


def build(target, out, *, execute=False, timeout=300, seed=42, reuse_map=None, architecture=None, board_id=GOWIN_BOARD):
    if target not in ('cpu', 'cpu-compact', 'cpu-pipelined', 'fir', 'accelerator') or type(timeout) is not int or not 1 <= timeout <= 3600 or type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError('invalid target, timeout or seed')
    if reuse_map is not None and not execute:
        raise ValueError('mapping reuse requires execution')
    sources = source_inputs(target, architecture=architecture, board_id=board_id)
    return build_sources(target, out, sources, execute=execute, timeout=timeout, seed=seed, reuse_map=reuse_map, board_id=board_id)


def build_sources(target, out, sources, *, execute=False, timeout=300, seed=42, reuse_map=None, board_id=GOWIN_BOARD):
    """Internal device pipeline for generated, trusted source dictionaries."""
    if type(timeout) is not int or not 1 <= timeout <= 3600 or type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError('invalid timeout or seed')
    if reuse_map is not None and not execute:
        raise ValueError('mapping reuse requires execution')
    top,device,family,frequency,pins,image = board_parameters(board_id)
    if not {'top.sv',pins} <= set(sources) or any(n in ('.','..') or Path(n).name != n or not n.isascii() or not all(c.isalnum() or c in '._' for c in n) or not isinstance(d,bytes) for n,d in sources.items()):
        raise ValueError('invalid generated source set')
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    for name, data in sources.items():
        (out/name).write_bytes(data)
    stages = {name: {'status': 'not_run'} for name in ('map','route','pack')}
    report = {'schema': 1, 'target': target, 'board': board_id, 'device': device,
              'family': family, 'clock_mhz': frequency, 'seed': seed,
              'stages': stages, 'source_sha256': {n: hashlib.sha256(d).hexdigest() for n,d in sources.items()},
              'physical_validation': 'not_run', 'qualified': False}
    commands = [('map', ['yosys','-p','read_verilog -sv '+' '.join(n for n in sources if n.endswith('.sv'))+f'; synth_gowin -top {TOP} -json mapped.json; check -assert']),
                ('route', ['nextpnr-himbaechel','--device',DEVICE,'--vopt','family='+FAMILY,'--vopt','cst=pins.cst','--json','mapped.json','--write','routed.json','--report','timing.json','--freq',str(FREQUENCY),'--seed',str(seed)]),
                ('pack', ['gowin_pack','-d',FAMILY,'-o','image.fs','routed.json'])]
    if board_id == ICE_BOARD:
        commands = [('map', ['yosys','-p','read_verilog -sv '+' '.join(n for n in sources if n.endswith('.sv'))+f'; synth_ice40 -dsp -top {top} -json mapped.json; check -assert']),
                    ('route', ['nextpnr-ice40','--up5k','--package','sg48','--pcf',pins,'--json','mapped.json','--asc','routed.asc','--write','routed.json','--report','timing.json','--freq',str(frequency),'--seed',str(seed)]),
                    ('pack', ['icepack','routed.asc',image])]
    if execute:
        for name, args in commands:
            if name == 'map' and reuse_map is not None:
                try:
                    result = stages[name] = reuse_mapping(reuse_map,out,report,args)
                except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
                    stages[name] = {'status':'error','argv':args,'error':str(exc)}
                    break
            else:
                result = stages[name] = stage(out,name,args,timeout)
            if result['status'] != 'pass': break
            try:
                if name == 'map':
                    check_netlist(out/'mapped.json', top)
                    report['mapped_sha256'] = hashlib.sha256((out/'mapped.json').read_bytes()).hexdigest()
                elif name == 'route':
                    check_netlist(out/'routed.json')
                    report['timing'] = timing_metrics(out/'timing.json', board_id=board_id)
                    if board_id == ICE_BOARD:
                        asc = (out/'routed.asc').read_bytes()
                        if not asc or not asc.lstrip().startswith(b'.comment'):
                            raise ValueError('missing or invalid iCE40 ASC')
                        report['asc_sha256'] = hashlib.sha256(asc).hexdigest()
                else:
                    data = (out/image).read_bytes()
                    if not data: raise ValueError('empty bitstream')
                    report['bitstream_sha256'] = hashlib.sha256(data).hexdigest()
            except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
                result.update(status='error',error=str(exc)); break
        report['qualified'] = all(s['status']=='pass' for s in stages.values())
    (out/'report.json').write_bytes((json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('utf-8'))
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--target',choices=['cpu','cpu-compact','cpu-pipelined','fir'],default=DEFAULT_TARGET,
                   help='board image (default: %(default)s; cpu is the historical reference)')
    p.add_argument('--board',choices=BOARD_IDS,default=GOWIN_BOARD)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--timeout',type=int,default=300)
    p.add_argument('--seed',type=int,default=42)
    a=p.parse_args(argv)
    r=build(a.target,a.out,execute=a.execute,timeout=a.timeout,seed=a.seed,board_id=a.board)
    print(json.dumps(r,indent=2,sort_keys=True))
    return int(a.execute and not r['qualified'])


if __name__=='__main__': raise SystemExit(main())
