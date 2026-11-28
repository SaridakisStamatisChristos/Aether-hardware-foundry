"""Compare CPU architectures on identical routed FPGA seed sets; no programming."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from host import board

TARGETS = ('cpu', 'cpu-pipelined')
CANDIDATES = ('cpu-compact', 'cpu-pipelined')
DEFAULT_SEEDS = (42, 7, 101)


def validate_seeds(seeds):
    seeds = tuple(seeds)
    if not 1 <= len(seeds) <= 16 or any(type(s) is not int or not 0 <= s < 2**31 for s in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError('require 1..16 distinct nonnegative integer seeds')
    return seeds


def validate_execution(seeds, timeout, workers):
    seeds = validate_seeds(seeds)
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError('invalid timeout')
    if type(workers) is not int or not 1 <= workers <= 4:
        raise ValueError('invalid worker count')
    return seeds


def measurement(report):
    if not report['qualified']:
        return None
    if set(report['stages']) != {'map', 'route', 'pack'} or any(s['status'] != 'pass' for s in report['stages'].values()):
        raise ValueError('inconsistent qualification evidence')
    timing = report['timing']
    lut, dff = (timing['utilization'][k]['used'] for k in ('LUT4', 'DFF'))
    freq = min(v['achieved'] for v in timing['fmax'].values())
    return {'lut4': lut, 'dff': dff, 'fmax_mhz': freq}


def dominates(a, b):
    x = (a['max_lut4'], a['max_dff'], -a['min_fmax_mhz'])
    y = (b['max_lut4'], b['max_dff'], -b['min_fmax_mhz'])
    return all(i <= j for i, j in zip(x, y)) and x != y


def run_target(target, out, *, seeds=DEFAULT_SEEDS, execute=False, timeout=600, workers=2):
    seeds = validate_execution(seeds, timeout, workers)
    if target not in ('cpu', *CANDIDATES):
        raise ValueError('invalid comparison target')
    root = Path(out).resolve()/target
    root.mkdir(parents=True, exist_ok=False)
    def run(seed, reuse=None):
        kwargs = {'reuse_map': reuse} if reuse is not None else {}
        return board.build(target, root/str(seed), execute=execute, seed=seed, timeout=timeout, **kwargs)
    first = run(seeds[0])
    # Reuse only an actual, verified mapping from this invocation, even if its
    # routing failed. Missing/failed mapping is never treated as cache evidence.
    reuse = root/str(seeds[0]) if execute and first['stages']['map']['status']=='pass' and first.get('mapped_sha256') else None
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rest = list(pool.map(lambda seed: run(seed, reuse), seeds[1:]))
    return [first, *rest]


def summarize(out, seeds, targets, results):
    rows = []
    for target in targets:
        trials = []
        hashes = None
        for seed, result in zip(seeds, results[target], strict=True):
            folder = out/target/str(seed)
            if (result['target'], result['seed'], result['device'], result['clock_mhz']) != (target, seed, board.DEVICE, board.FREQUENCY):
                raise ValueError('inconsistent trial identity')
            if hashes is None:
                hashes = result['source_sha256']
            elif hashes != result['source_sha256']:
                raise ValueError('sources changed between seeds')
            trials.append({'seed': seed, 'report': folder.relative_to(out).as_posix()+'/report.json',
                           'qualified': result['qualified'], 'measurement': measurement(result),
                           'stages': result['stages'], 'bitstream_sha256': result.get('bitstream_sha256')})
        robust = all(t['qualified'] for t in trials)
        measurements = [t['measurement'] for t in trials] if robust else []
        summary = ({'max_lut4': max(m['lut4'] for m in measurements),
                    'max_dff': max(m['dff'] for m in measurements),
                    'min_fmax_mhz': min(m['fmax_mhz'] for m in measurements)} if robust else None)
        rows.append({'target': target, 'source_sha256': hashes, 'trials': trials,
                     'all_seeds_qualified': robust, 'summary': summary})
    eligible = [r for r in rows if r['all_seeds_qualified']]
    frontier = [r for r in eligible if not any(dominates(s['summary'], r['summary']) for s in eligible)]
    ready = len(eligible) == len(targets)
    report = {'schema': 1, 'device': board.DEVICE, 'clock_mhz': board.FREQUENCY,
              'seeds': list(seeds), 'candidates': rows, 'comparison_ready': ready,
              'pareto': [r['target'] for r in frontier],
              'area_choice': min(frontier, key=lambda r: (r['summary']['max_lut4'],r['summary']['max_dff'],-r['summary']['min_fmax_mhz'],r['target']))['target'] if ready else None,
              'basis': 'worst-case routed LUT4/DFF/fmax over identical seed sets; no physical validation or automatic promotion'}
    (out/'report.json').write_bytes((json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('utf-8'))
    return report


def read_trial(folder):
    """Revalidate downloaded qualification artifacts before comparing them."""
    result = json.loads((folder/'report.json').read_text(encoding='utf-8'))
    expected = {name: hashlib.sha256(data).hexdigest() for name,data in board.source_inputs(result['target']).items()}
    if result['source_sha256'] != expected:
        raise ValueError('source manifest does not match checkout')
    for name, digest in expected.items():
        if Path(name).name != name or hashlib.sha256((folder/name).read_bytes()).hexdigest() != digest:
            raise ValueError('source artifact hash mismatch')
    if result['stages']['map']['status']=='pass':
        board.check_netlist(folder/'mapped.json', board.TOP)
        if hashlib.sha256((folder/'mapped.json').read_bytes()).hexdigest()!=result['mapped_sha256']:
            raise ValueError('mapping artifact hash mismatch')
    if result['qualified']:
        board.check_netlist(folder/'routed.json')
        if board.timing_metrics(folder/'timing.json') != result['timing']:
            raise ValueError('timing evidence mismatch')
        data = (folder/'image.fs').read_bytes()
        if not data or hashlib.sha256(data).hexdigest()!=result['bitstream_sha256']:
            raise ValueError('bitstream artifact hash mismatch')
    return result


def collect(out, *, seeds=DEFAULT_SEEDS, candidate=TARGETS[1]):
    seeds = validate_seeds(seeds)
    if candidate not in CANDIDATES:
        raise ValueError('invalid candidate')
    out = Path(out).resolve()
    targets = ('cpu', candidate)
    results = {t: [read_trial(out/t/str(s)) for s in seeds] for t in targets}
    # Every reused map must be the exact verified original for that target.
    for trials in results.values():
        first = trials[0]
        for trial in trials[1:]:
            stage = trial['stages']['map']
            if stage.get('method') == 'reuse' and (stage['origin_seed'] != first['seed'] or first['stages']['map']['status'] != 'pass' or trial['mapped_sha256'] != first['mapped_sha256']):
                raise ValueError('mapping reuse provenance mismatch')
    return summarize(out, seeds, targets, results)


def explore(out, *, seeds=DEFAULT_SEEDS, execute=False, timeout=600, workers=2, candidate=TARGETS[1]):
    seeds = validate_execution(seeds, timeout, workers)
    if candidate not in CANDIDATES:
        raise ValueError('invalid candidate')
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    targets = ('cpu', candidate)
    results = {t: run_target(t,out,seeds=seeds,execute=execute,timeout=timeout,workers=workers) for t in targets}
    return summarize(out, seeds, targets, results)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--seeds', type=int, nargs='+', default=DEFAULT_SEEDS)
    p.add_argument('--timeout', type=int, default=600)
    p.add_argument('--workers', type=int, default=2)
    p.add_argument('--candidate', choices=CANDIDATES, default=TARGETS[1])
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--trial-target', choices=('cpu', *CANDIDATES))
    mode.add_argument('--collect', action='store_true')
    p.add_argument('--execute', action='store_true')
    a = p.parse_args(argv)
    if a.trial_target:
        r = run_target(a.trial_target,a.out,seeds=a.seeds,execute=a.execute,timeout=a.timeout,workers=a.workers)
        print(json.dumps(r,indent=2,sort_keys=True))
        return int(a.execute and not all(t['qualified'] for t in r))
    if a.collect:
        if a.execute:
            p.error('--collect validates existing artifacts, not --execute')
        r = collect(a.out,seeds=a.seeds,candidate=a.candidate)
    else:
        r = explore(a.out,seeds=a.seeds,execute=a.execute,timeout=a.timeout,workers=a.workers,candidate=a.candidate)
    print(json.dumps(r,indent=2,sort_keys=True))
    return int((a.execute or a.collect) and not r['comparison_ready'])


if __name__ == '__main__': raise SystemExit(main())
