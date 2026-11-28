"""Compare CPU architectures on identical routed FPGA seed sets; no programming."""
import argparse
import json
from pathlib import Path
from host import board

TARGETS = ('cpu', 'cpu-compact')
DEFAULT_SEEDS = (42, 7, 101)


def validate_seeds(seeds):
    seeds = tuple(seeds)
    if not 1 <= len(seeds) <= 16 or any(type(s) is not int or not 0 <= s < 2**31 for s in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError('require 1..16 distinct nonnegative integer seeds')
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


def explore(out, *, seeds=DEFAULT_SEEDS, execute=False, timeout=600):
    seeds = validate_seeds(seeds)
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        raise ValueError('invalid timeout')
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    for target in TARGETS:
        trials = []
        hashes = None
        for seed in seeds:
            folder = out/target/str(seed)
            result = board.build(target, folder, execute=execute, seed=seed, timeout=timeout)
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
    ready = len(eligible) == len(TARGETS)
    report = {'schema': 1, 'device': board.DEVICE, 'clock_mhz': board.FREQUENCY,
              'seeds': list(seeds), 'candidates': rows, 'comparison_ready': ready,
              'pareto': [r['target'] for r in frontier],
              'area_choice': min(frontier, key=lambda r: (r['summary']['max_lut4'],r['summary']['max_dff'],-r['summary']['min_fmax_mhz'],r['target']))['target'] if ready else None,
              'basis': 'worst-case routed LUT4/DFF/fmax over identical seed sets; no physical validation or automatic promotion'}
    (out/'report.json').write_bytes((json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('utf-8'))
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--seeds', type=int, nargs='+', default=DEFAULT_SEEDS)
    p.add_argument('--timeout', type=int, default=600)
    p.add_argument('--execute', action='store_true')
    a = p.parse_args(argv)
    r = explore(a.out, seeds=a.seeds, execute=a.execute, timeout=a.timeout)
    print(json.dumps(r,indent=2,sort_keys=True))
    return int(a.execute and not r['comparison_ready'])


if __name__ == '__main__': raise SystemExit(main())
