"""Aggregate all predeclared cells; never hide an incomplete or missing case."""
import argparse
from collections import Counter
import json
from pathlib import Path

from experiments.g05_competitive import G05, BOARDS
from host import campaign


def aggregate(folder,out,profile=G05):
    ARMS,CASES=profile.arms,profile.cases
    rows={}
    expected={(c,b) for c in CASES for b in BOARDS}
    for file in sorted(folder.glob('summary-*.json')):
        row=json.loads(file.read_bytes())
        key=(row['case'],row['board'])
        if key not in expected or key in rows:
            raise ValueError('unexpected/duplicate benchmark cell')
        if set(row['arms'])!=set(ARMS) or set(row['pairs'])!=set(ARMS):
            raise ValueError('missing arm')
        rows[key]=row
    missing=sorted(expected-set(rows))
    incomplete=sorted(key for key,row in rows.items() if not row['complete'])
    scores={}
    for board in BOARDS:
        scores[board]={}
        for a in ARMS:
            scores[board][a]={}
            for b in ARMS:
                if a==b:
                    continue
                count=Counter(row['pairs'][a][b] for (case,target),row in rows.items() if target==board)
                count['missing']=sum(target==board for _,target in missing)
                scores[board][a][b]={k:count[k] for k in ('win','loss','equal','tradeoff','incomplete','missing')}
    report={'profile':profile.name,'expected_cells':len(expected),'observed_cells':len(rows),
            'missing':missing,'incomplete':incomplete,'pairwise_counts':scores,
            'unique_route_records':sum(r['unique_route_records'] for r in rows.values()),
            'rows':[rows[k] for k in sorted(rows)]}
    out.mkdir(parents=True,exist_ok=False)
    campaign.write_json(out/'report.json',report)
    lines=[f'# {profile.name} competitive benchmark','',
           f"Observed {len(rows)}/{len(expected)} cells; incomplete {len(incomplete)}; missing {len(missing)}.",
           '', 'Win/loss requires strict native Pareto dominance on held-out routing seeds.',
           'Timing is a routed estimate; no physical validation.','']
    for board in BOARDS:
        lines.extend([f'## {board}','','| A | B | Win | Loss | Equal | Tradeoff | Incomplete | Missing |',
                      '|---|---|---:|---:|---:|---:|---:|---:|'])
        for a in ARMS:
            for b in ARMS:
                if a==b:
                    continue
                count=scores[board][a][b]
                lines.append('| '+' | '.join([a,b,*[str(count[k]) for k in
                             ('win','loss','equal','tradeoff','incomplete','missing')]])+' |')
        lines.append('')
    (out/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('\n'.join(lines))
    return not missing and not incomplete


def main():
    p=argparse.ArgumentParser()
    p.add_argument('summaries',type=Path)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    return 0 if aggregate(a.summaries,a.out) else 1


if __name__=='__main__':
    raise SystemExit(main())
