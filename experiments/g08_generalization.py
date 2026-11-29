"""G08: frozen algorithm comparison on a deterministic generated corpus.

The generator cannot read benchmark results, route measurements, or candidate
quality. All 24 cases are admitted without screening. Stratified rather than
claimed representative of all RTL. Existing G07 algorithms remain unchanged.
"""
import argparse
from collections import Counter
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

from experiments import g05_competitive as g, g05_report, g05_exhaustive as ex
from experiments import g07_competitive as prior
from host import campaign
from host.circuit import compile_expression

GENERATOR_SEED=7614023907
FAMILIES=('linear','bilinear','polynomial','boolean','mixed','irregular')
WIDTHS=(4,6,8,12)
# Each stratum spans four widths and exactly 24 input bits.
ARMS=prior.ARMS
OUTCOMES=('win','loss','equal','tradeoff','incomplete','missing')


class Stream:
    """Version-independent counter-mode deterministic choices."""
    def __init__(self,seed,family,index):
        self.prefix=f'G08/1/{seed}/{family}/{index}/'.encode('ascii')
        self.counter=0

    def choose(self,values):
        if not values:
            raise ValueError('empty choice')
        # Rejection sampling avoids modulo bias, deterministic byte order.
        limit=(1<<256)//len(values)*len(values)
        while True:
            value=int.from_bytes(hashlib.sha256(self.prefix+str(self.counter).encode()).digest(),'big')
            self.counter+=1
            if value<limit:
                return values[value%len(values)]


def combine(terms,ops,rng):
    """Random binary parenthesization, retaining every leaf occurrence."""
    terms=list(terms)
    if not terms:
        raise ValueError('empty expression')
    while len(terms)>1:
        i=rng.choose(range(len(terms)-1))
        terms[i:i+2]=[f'({terms[i]}{rng.choose(ops)}{terms[i+1]})']
    return terms[0]


def generate_case(seed,family,index):
    width=WIDTHS[index]
    names=list('abcdef'[:24//width])
    rng=Stream(seed,family,index)
    # Keep coefficients modest but include signed contributions and repeated
    # atoms. No direct construction from known winning rewrite rules.
    def k():
        return rng.choose(range(1,min(1<<width,32)))
    def atom():
        return rng.choose(names)
    def shift(a):
        return f'({a}{rng.choose(("<<",">>"))}{rng.choose(range(1,width))})'
    if family=='linear':
        terms=[f'({a}*{k()})' for a in names]
        terms+=[str(k())]
        expr=combine(terms,('+','-'),rng)
    elif family=='bilinear':
        terms=[f'({a}*{atom()})' for a in names]
        terms+=[f'({atom()}*{atom()})']
        expr=combine(terms,('+','-'),rng)
    elif family=='polynomial':
        terms=[f'({a}*{atom()})' for a in names]
        terms+=[f'({atom()}*{k()})',str(k())]
        # One bounded cubic monomial; no forced perfect squares.
        terms.append(f'(({atom()}*{atom()})*{atom()})')
        expr=combine(terms,('+','-'),rng)
    elif family=='boolean':
        terms=[f'({a}{rng.choose(("&","|","^"))}{atom()})' for a in names]
        terms+=[f'(~{atom()})',shift(atom())]
        expr=combine(terms,('&','|','^'),rng)
    elif family=='mixed':
        terms=[f'({a}{rng.choose(("+","-","&","|","^"))}{atom()})' for a in names]
        terms+=[f'({atom()}*{atom()})',shift(atom())]
        expr=combine(terms,('+','-','^','&','|'),rng)
    elif family=='irregular':
        # A mostly irregular syntax grammar; every input appears at least once.
        terms=[a if rng.choose((0,1)) else shift(a) for a in names]
        terms+=[str(k()),f'({atom()}*{atom()})',f'(~{atom()})']
        expr=combine(terms,('+','-','&','|','^'),rng)
    else:
        raise ValueError('unknown family')
    return width,expr


def corpus(seed=GENERATOR_SEED):
    return {f'{family}-{index}':generate_case(seed,family,index)
            for family in FAMILIES for index in range(len(WIDTHS))}


CASES=corpus()
PROFILE=replace(prior.PROFILE,name='G08',cases=CASES,
                train=(541,563),hold=(587,613,641),
                vector_seeds=(18217,20323),search_seed=63149,
                worker_module='experiments.g08_generalization',
                script_paths=(*prior.PROFILE.script_paths,'experiments/g08_generalization.py'))


def manifest():
    rows=[]
    for case,(width,expr) in CASES.items():
        base=g.circuit(case,PROFILE)
        rows.append({'case':case,'family':case.rsplit('-',1)[0],
                     'width':width,'expression':expr,'inputs':base.inputs,
                     'packed_bits':width*len(base.inputs),
                     'source_sha256':g.digest_rtl(base.verilog())})
    return {'schema':'g08-generated/1','seed':GENERATOR_SEED,'families':FAMILIES,
            'widths':WIDTHS,'cases':rows,'arms':ARMS,'training_seeds':PROFILE.train,
            'holdout_seeds':PROFILE.hold,'vector_seeds':PROFILE.vector_seeds,
            'search_seed':PROFILE.search_seed,'attempts':PROFILE.attempts,'cap':PROFILE.cap,
            'no_quality_screening':True}


def preflight(out):
    """Real-tool proof of both ABC arms and distinct G07 banks for one
    deterministic case per family (index 2, width 8), before routing.
    Every individual candidate still passes its exact per-cell proof.
    """
    out.mkdir(parents=True,exist_ok=False)
    campaign.write_json(out/'corpus.json',manifest())
    compiler=ex.compiler_identity()
    records={}
    for family in FAMILIES:
        case=family+'-2'
        base=g.circuit(case,PROFILE)
        assert base.width*len(base.inputs)==24
        case_dir=out/case
        case_dir.mkdir()
        bad=compile_expression('('+CASES[case][1]+')+1',base.width)
        records[case]={}
        controls={'negative':g.miter(base,bad),'positive':g.miter(base,base)}
        for name,source in controls.items():
            dest=case_dir/name
            proof=ex.prove(source,dest,base.width,base.inputs,g.TIMEOUT,compiler)
            expected='counterexample' if name=='negative' else 'equivalent'
            assert proof['result']==expected,(case,name,proof['result'])
            assert ex.verify(proof,source,dest,base.width,base.inputs,compiler)==(name!='negative')
            records[case][name]=proof
        for arm in PROFILE.exhaustive_first:
            folder=case_dir/arm
            folder.mkdir()
            (folder/'input.sv').write_text(base.verilog(),encoding='utf-8')
            for name,script in PROFILE.external_scripts.get(arm,{}).items():
                (folder/name).write_text(script,encoding='utf-8')
            opt=g.measured(PROFILE.external[arm],folder,folder)
            campaign.write_json(folder/'optimizer.json',opt)
            assert opt['status']=='pass',(case,arm,opt)
            candidate=g.RTL(base.width,base.inputs,(folder/'output.v').read_text())
            source=g.miter(base,candidate)
            dest=folder/'proof'
            proof=ex.prove(source,dest,base.width,base.inputs,g.TIMEOUT,compiler)
            assert ex.verify(proof,source,dest,base.width,base.inputs,compiler),(case,arm,proof['result'])
            records[case][arm]=proof
        bank={}
        for arm in ('aether-hybrid','aether-poly'):
            selected,_=g.aether_bank(base,arm,PROFILE)
            bank.update(selected)
        for key,candidate in bank.items():
            source=g.miter(base,candidate)
            dest=case_dir/key
            proof=ex.prove(source,dest,base.width,base.inputs,g.TIMEOUT,compiler)
            assert ex.verify(proof,source,dest,base.width,base.inputs,compiler),(case,key,proof['result'])
            records[case][key]=proof
        print('G08 PREFLIGHT',case,len(bank),'Aether candidates and both ABC outputs equivalent',flush=True)
    campaign.write_json(out/'report.json',records)


def stratify(rows):
    """Complete denominators by family, width and device, and paired
    board agreement. A missing row is never silently removed.
    """
    by_key={(r['case'],r['board']):r for r in rows}
    expected={(c,b) for c in CASES for b in g.BOARDS}
    if len(by_key)!=len(rows) or not set(by_key)<=expected:
        raise ValueError('duplicate or unknown benchmark cell')
    strata={}
    subsets={**{f'family/{f}':{(c,b) for c,b in expected if c.rsplit('-',1)[0]==f}
                 for f in FAMILIES},
             **{f'width/{w}':{(c,b) for c,b in expected if CASES[c][0]==w}
                 for w in WIDTHS},
             **{f'board/{b}':{(c,bb) for c,bb in expected if b==bb} for b in g.BOARDS},
             'all':expected}
    for label,keys in subsets.items():
        scores={}
        for a in ARMS:
            scores[a]={}
            for b in ARMS:
                if a==b:
                    continue
                count=Counter()
                for key in sorted(keys):
                    row=by_key.get(key)
                    result='missing' if row is None else row['pairs'][a][b]
                    if result not in OUTCOMES or (row is not None and result=='missing'):
                        raise ValueError('invalid comparison outcome')
                    count[result]+=1
                scores[a][b]={k:count[k] for k in OUTCOMES}
        strata[label]={'expected':len(keys),'scores':scores}
    paired={}
    for a in ARMS:
        paired[a]={}
        for b in ARMS:
            if a==b:
                continue
            counts=Counter()
            for case in CASES:
                outcomes=tuple(by_key[(case,board)]['pairs'][a][b]
                               if (case,board) in by_key else 'missing' for board in g.BOARDS)
                counts['/'.join(outcomes)]+=1
            paired[a][b]=dict(sorted(counts.items()))
    return {'strata':strata,'paired_boards':paired}


def aggregate(folder,out):
    complete=g05_report.aggregate(folder,out,PROFILE)
    base=json.loads((out/'report.json').read_bytes())
    report=stratify(base['rows'])
    report['complete']=complete
    campaign.write_json(out/'strata.json',report)
    campaign.write_json(out/'corpus.json',manifest())
    # Primary comparison fixed in advance; no post-hoc best arm selection.
    lines=['# G08 generalization strata','',
           'Primary arm: aether-poly-guard. All pairwise comparisons and paired board outcomes in strata.json.',
           '', '| Stratum | Comparator | W | L | E | T | Incomplete | Missing |',
           '|---|---|---:|---:|---:|---:|---:|---:|']
    for label,row in report['strata'].items():
        for comparator in ARMS:
            if comparator=='aether-poly-guard':
                continue
            score=row['scores']['aether-poly-guard'][comparator]
            lines.append('| '+' | '.join([label,comparator,*[str(score[k]) for k in OUTCOMES]])+' |')
    (out/'strata.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('\n'.join(lines))
    return complete


def main():
    if sys.argv[1:]==['--proof-preflight']:
        preflight(g.ROOT/'build'/'G08-proof-preflight')
        return 0
    if len(sys.argv)==4 and sys.argv[1]=='--aggregate':
        return 0 if aggregate(Path(sys.argv[2]),Path(sys.argv[3])) else 1
    parser=argparse.ArgumentParser()
    parser.add_argument('--worker',action='store_true')
    parser.add_argument('case',choices=CASES)
    parser.add_argument('target')
    parser.add_argument('folder',nargs='?',type=Path)
    args=parser.parse_args()
    if args.worker:
        if args.target not in ARMS[4:] or args.folder is None:
            parser.error('invalid generator worker')
        g.worker(args.case,args.target,args.folder,PROFILE)
        return 0
    if args.target not in g.BOARDS or args.folder is not None:
        parser.error('invalid target')
    return 0 if g.run(args.case,args.target,g.ROOT/'build'/'G08'/args.case/args.target,PROFILE) else 1


if __name__=='__main__':
    raise SystemExit(main())
