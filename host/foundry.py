"""Reproducible compiler, differential verification and external HDL tool flow."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import random
import shutil
import subprocess
from collections import Counter
from host.circuit import compile_expression
from host.ir import optimize, metrics, validate


def differential(a, b, *, seed=20261128, samples=1024):
    validate(a); validate(b)
    if (a.width, a.inputs) != (b.width, b.inputs):
        raise ValueError('interface mismatch')
    if type(samples) is not int or not 1 <= samples <= 10000:
        raise ValueError('invalid sample count')
    bits = a.width * len(a.inputs)
    exhaustive = bits <= 12
    if exhaustive:
        cases = itertools.product(range(1 << a.width), repeat=len(a.inputs))
    else:
        rng = random.Random(seed)
        edge = [0, 1, a.mask, a.mask >> 1]
        cases = itertools.chain((tuple(edge[(i+j)%4] for j in range(len(a.inputs))) for i in range(4)),
                                (tuple(rng.getrandbits(a.width) for _ in a.inputs) for _ in range(samples)))
    count = 0
    for row in cases:
        v = dict(zip(a.inputs, row))
        if a.evaluate(v) != b.evaluate(v):
            raise ValueError(f'optimization mismatch: {v}')
        count += 1
    return {'cases': count, 'exhaustive': exhaustive, 'seed': seed}


def miter(a, b):
    validate(a); validate(b)
    if (a.width, a.inputs) != (b.width, b.inputs):
        raise ValueError('interface mismatch')
    w = a.width
    ports = [f'input wire [{w-1}:0] in_{n}' for n in a.inputs] + ['output wire mismatch']
    conns = [f'.in_{n}(in_{n})' for n in a.inputs]
    return (a.verilog().replace('module generated_circuit(', 'module baseline(', 1) +
            b.verilog().replace('module generated_circuit(', 'module optimized(', 1) +
            'module miter('+', '.join(ports)+');\n'+f'wire [{w-1}:0] x,y;\n'+
            'baseline a('+', '.join(conns+['.result(x)'])+');\n'+
            'optimized b('+', '.join(conns+['.result(y)'])+');\n'+
            'assign mismatch = (x != y);\nendmodule\n')


def netlist_metrics(path, top='generated_circuit'):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    cells = data['modules'][top]['cells']
    if not isinstance(cells, dict) or any(not isinstance(v['type'], str) for v in cells.values()):
        raise ValueError('invalid cell dictionary')
    return {'cells': len(cells), 'cell_types': dict(sorted(Counter(v['type'] for v in cells.values()).items()))}


def run_tool(cwd, name, args, timeout):
    exe = shutil.which(name)
    if exe is None:
        return {'status': 'unavailable', 'tool': name}
    log = cwd / (name + '-' + str(args[0]).replace('-', '') + '.log')
    try:
        with log.open('wb') as f:
            p = subprocess.run([exe, *args], cwd=cwd, stdout=f, stderr=subprocess.STDOUT, timeout=timeout, check=False)
        return {'status': 'pass' if p.returncode == 0 else 'fail', 'returncode': p.returncode, 'log': log.name, 'tool': name}
    except subprocess.TimeoutExpired:
        return {'status': 'timeout', 'log': log.name, 'tool': name}
    except OSError as e:
        return {'status': 'error', 'error': str(e), 'tool': name}


def build(expression, width, out, *, samples=1024, execute=False, timeout=120):
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError('invalid timeout')
    a = compile_expression(expression, width)
    b = optimize(a)
    evidence = differential(a, b, samples=samples)
    # Fresh directory prevents stale evidence and netlists from earlier runs.
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    files = {'baseline.sv': a.verilog(), 'generated_circuit.sv': b.verilog(),
             'tb_generated.sv': a.testbench(min(samples, 10000)), 'miter.sv': miter(a,b)}
    for name, body in files.items():
        (out/name).write_text(body, encoding='utf-8')
    report = {'schema': 1, 'expression': expression, 'width': width, 'ports': list(a.inputs),
              'baseline': metrics(a), 'optimized': metrics(b), 'differential': evidence,
              'sha256': {n: hashlib.sha256((out/n).read_bytes()).hexdigest() for n in files},
              'stages': {s: {'status':'not_run'} for s in ('compile','simulate','equivalence','synthesize','baseline_synthesize')}}
    if execute:
        stages = report['stages']
        stages['compile'] = run_tool(out, 'iverilog', ['-g2012','-s','tb_generated','-o','sim','generated_circuit.sv','tb_generated.sv'], timeout)
        if stages['compile']['status'] == 'pass':
            stages['simulate'] = run_tool(out, 'vvp', ['sim'], timeout)
        stages['equivalence'] = run_tool(out, 'yosys', ['-p','read_verilog -sv miter.sv; hierarchy -check -top miter; proc; flatten; opt; sat -verify -prove mismatch 0 -show-inputs'], timeout)
        # Separate log names for each invocation.
        log = stages['equivalence'].get('log')
        if log and (out/log).exists():
            (out/log).rename(out/'equivalence.log'); stages['equivalence']['log']='equivalence.log'
        stages['synthesize'] = run_tool(out, 'yosys', ['-p','read_verilog -sv generated_circuit.sv; synth -top generated_circuit; check -assert; write_json netlist.json'], timeout)
        log = stages['synthesize'].get('log')
        if log and (out/log).exists():
            (out/log).rename(out/'synthesize.log'); stages['synthesize']['log']='synthesize.log'
        stages['baseline_synthesize'] = run_tool(out, 'yosys', ['-p','read_verilog -sv baseline.sv; synth -top generated_circuit; check -assert; write_json baseline.json'], timeout)
        for stage, name in [('synthesize','netlist.json'), ('baseline_synthesize','baseline.json')]:
            if stages[stage]['status'] == 'pass':
                try:
                    stages[stage]['netlist'] = netlist_metrics(out/name)
                except (OSError, ValueError, KeyError, TypeError) as e:
                    stages[stage].update(status='error', error=f'invalid synthesis output: {e}')
    (out/'report.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('expression'); p.add_argument('--width',type=int,default=16)
    p.add_argument('--out',required=True,type=Path); p.add_argument('--samples',type=int,default=1024)
    p.add_argument('--execute',action='store_true'); p.add_argument('--timeout',type=int,default=120)
    a = p.parse_args()
    r = build(a.expression,a.width,a.out,samples=a.samples,execute=a.execute,timeout=a.timeout)
    print(json.dumps(r,indent=2,sort_keys=True))
    return int(a.execute and any(s['status']!='pass' for s in r['stages'].values()))

if __name__ == '__main__':
    raise SystemExit(main())
