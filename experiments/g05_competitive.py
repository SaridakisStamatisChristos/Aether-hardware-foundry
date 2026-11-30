"""G05: competitive RTL preoptimization on one shared FPGA backend.

No changes to production code. All candidate RTL is proved against the same
original modular expression, and every routed source is bound to that proof.
"""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

from experiments import g04_rectangle as rect, g04_wordproof as wordproof, g05_exhaustive as exhaustive
from host import board, campaign, coevolution as co, coevolution_replay as replay
from host import evolution, foundry, recovery, routed_evolution as routed
from host.circuit import compile_expression
from host.ir import optimize, validate

ROOT=Path(__file__).resolve().parents[1]
# Frozen before routing; deliberately includes non-factorable controls.
CASES={
    'constant': (8,'a*29+b*29'),
    'dot': (6,'a*b+c*d'),
    'rectangle': (6,'a*b+d*c+a*c+d*b'),
    'near-rectangle': (6,'a*b+a*c+d*b'),
    'shared-factor': (8,'a*b+a*c+a*11'),
    'polynomial': (8,'a*a+a*13+17'),
    'difference': (8,'a*b-a*c'),
    'adder-tree': (8,'(a+b)+(c+d)'),
    'bitwise': (8,'(a&b)|(a&c)'),
    'mixed': (8,'((a*b+c)^(a>>2))+(b&c)'),
    'shift-control': (8,'((a<<3)^(b>>2))+(a&b)'),
    'multiply-control': (8,'a*b'),
}
BOARDS=(board.ICE_BOARD,board.GOWIN_BOARD)
TRAIN=(97,127)
HOLD=(223,251,277)
VECTOR_SEEDS=(7517,8923)
SEARCH_SEED=31139
ATTEMPTS=48
CAP=4
TIMEOUT=180
ARMS=('yosys-default','yosys-rtl','berkeley-abc','aether-bfs','aether-hybrid')
EXTERNAL={
    'yosys-rtl': ['yosys','-p','read_verilog -sv input.sv; hierarchy -check -top generated_circuit; '
                  'proc; flatten; opt -full; wreduce; share -aggressive; opt -full; '
                  'check -assert; write_verilog -noattr output.v'],
    'berkeley-abc': ['yosys','-p','read_verilog -sv input.sv; '
                     'synth -top generated_circuit -flatten -noabc; '
                     'abc -g simple; opt_clean; check -assert; write_verilog -noattr output.v'],
}

    
@dataclass(frozen=True)
class Profile:
    name: str
    cases: dict
    arms: tuple
    external: dict
    train: tuple
    hold: tuple
    vector_seeds: tuple
    search_seed: int
    attempts: int
    cap: int
    worker_module: str
    script_paths: tuple
    external_scripts: dict
    exhaustive_first: tuple
    bank_factory: object = None
    guarded_arms: tuple = ()
    symbolic_fallback: object = None


G05=Profile('G05',CASES,ARMS,EXTERNAL,TRAIN,HOLD,VECTOR_SEEDS,SEARCH_SEED,
            ATTEMPTS,CAP,'experiments.g05_competitive',
            ('experiments/g05_competitive.py','experiments/g04_rectangle.py',
             'experiments/g04_wordproof.py','experiments/g05_exhaustive.py'),
            {},())


@dataclass(frozen=True)
class RTL:
    """Only the fixed combinational interface and exact candidate RTL."""
    width: int
    inputs: tuple
    source: str

    def verilog(self):
        return self.source


def circuit(case,profile=G05):
    width,expr=profile.cases[case]
    base=validate(compile_expression(expr,width))
    if not 1<=len(base.inputs)*base.width<=32:
        raise ValueError('unsupported packed interface')
    return base


def digest_rtl(source):
    return routed.sha(source.encode())


def renamed(source,name):
    # Every candidate is a flat, single-module combinational design.
    modules=re.findall(r'(?m)^\s*module\s+([A-Za-z_][A-Za-z0-9_]*)\b',source)
    if modules!=['generated_circuit'] or len(re.findall(r'\bendmodule\b',source))!=1:
        raise ValueError('unexpected candidate module contract')
    return re.sub(r'(?m)^(\s*module\s+)generated_circuit\b',
                  lambda m:m.group(1)+name,source,count=1)


def miter(base,candidate):
    if (base.width,base.inputs)!=(candidate.width,candidate.inputs):
        raise ValueError('candidate interface mismatch')
    w=base.width
    ports=[f'input wire [{w-1}:0] in_{n}' for n in base.inputs]+['output wire mismatch']
    conns=[f'.in_{n}(in_{n})' for n in base.inputs]
    return (renamed(base.verilog(),'gold')+ '\n'+renamed(candidate.verilog(),'gate')+'\n'
            +'module miter('+', '.join(ports)+');\n'
            +f'wire [{w-1}:0] x,y;\n'
            +'gold a('+', '.join(conns+['.result(x)'])+');\n'
            +'gate b('+', '.join(conns+['.result(y)'])+');\n'
            +'assign mismatch=(x!=y);\nendmodule\n').encode()


def q(budget,profile=G05):
    return {'candidate_cap':profile.cap,'search_budget':budget,'search_seed':profile.search_seed}


def aether_bank(base,arm,profile=G05):
    if profile.bank_factory is not None and arm not in ('aether-bfs','aether-hybrid'):
        return profile.bank_factory(base,arm,profile)
    incumbent=optimize(base)
    baseline=digest_rtl(base.verilog())
    selected={baseline:base}
    records={}
    used=0
    direct={}
    if arm=='aether-hybrid':
        direct,ls,n=rect.direct_bank(base,incumbent,q(min(12,profile.attempts-1),profile))
        used+=n
        records['rectangle']={'lineage':ls,'attempts':n}
    bfs,ls,n=co.candidate_bank(base,incumbent,q(profile.attempts-used,profile))
    used+=n
    records['bfs']={'lineage':ls,'attempts':n}
    # Reserve one slot for the optimized incumbent if distinct, then one
    # direct-factor candidate (if any), then existing BFS order, up to profile.cap.
    ordered=[incumbent]
    ordered.extend(c for c in direct.values() if c!=incumbent)
    ordered.extend(bfs.values())
    for c in ordered:
        if len(selected)>=profile.cap:
            break
        co.check_interface(base,c)
        foundry.differential(base,c,seed=profile.search_seed,samples=128)
        selected.setdefault(digest_rtl(c.verilog()),c)
    assert used<=profile.attempts and len(selected)<=profile.cap
    return selected,{'attempts':used,'lineage':records}


def worker(case,arm,folder,profile=G05):
    base=circuit(case,profile)
    selected,record=aether_bank(base,arm,profile)
    for key,c in selected.items():
        (folder/(key+'.sv')).write_text(c.verilog(),encoding='utf-8')
    campaign.write_json(folder/'bank.json',{'keys':list(selected),'search':record})


def measured(argv,cwd,folder):
    # Separate subprocess per optimizer; GNU time measures wall, CPU, peak RSS.
    # Includes startup overhead. Whole process tree killed on deadline.
    timing=folder/'time.txt'
    command=['/usr/bin/time','-f','%e %U %S %M','-o',str(timing),*argv]
    start=time.monotonic()
    with (folder/'optimizer.log').open('wb') as log:
        proc=subprocess.Popen(command,cwd=cwd,stdout=log,stderr=subprocess.STDOUT,
                              start_new_session=True)
        try:
            rc=proc.wait(timeout=TIMEOUT)
            status='pass' if rc==0 else 'fail'
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            rc=proc.wait()
            status='timeout'
    record={'argv':argv,'status':status,'returncode':rc,
            'observed_wall_s':time.monotonic()-start,'measurement':None}
    if status=='pass':
        values=timing.read_text().split()
        if len(values)!=4:
            raise ValueError('missing optimizer resource evidence')
        wall,user,system=map(float,values[:3])
        rss=int(values[3])
        if min(wall,user,system,rss)<0:
            raise ValueError('invalid optimizer measurements')
        record['measurement']={'wall_s':wall,'user_s':user,'system_s':system,'max_rss_kib':rss}
    return record


def banks(case,base,out,profile=G05):
    baseline=digest_rtl(base.verilog())
    union={baseline:RTL(base.width,base.inputs,base.verilog())}
    arms={'yosys-default':{'keys':[baseline],'optimizer':None}}
    for arm in profile.arms[1:]:
        folder=(out/arm).resolve()
        folder.mkdir()
        (folder/'input.sv').write_text(base.verilog(),encoding='utf-8')
        if arm in profile.external:
            for name,script in profile.external_scripts.get(arm,{}).items():
                (folder/name).write_text(script,encoding='utf-8')
            measured_record=measured(profile.external[arm],folder,folder)
            measured_record['script_hashes']={name:routed.sha((folder/name).read_bytes())
                                              for name in profile.external_scripts.get(arm,{})}
            if measured_record['status']=='pass':
                source=(folder/'output.v').read_text()
                renamed(source,'gate')
                key=digest_rtl(source)
                union.setdefault(key,RTL(base.width,base.inputs,source))
                arms[arm]={'keys':list(dict.fromkeys([baseline,key])),
                           'emitted':key,'optimizer':measured_record}
            else:
                arms[arm]={'keys':[],'optimizer':measured_record}
        else:
            argv=[sys.executable,'-m',profile.worker_module,'--worker',case,arm,str(folder)]
            measured_record=measured(argv,ROOT,folder)
            if measured_record['status']=='pass':
                bank=json.loads((folder/'bank.json').read_bytes())
                keys=bank['keys']
                assert keys and keys[0]==baseline and len(set(keys))==len(keys)<=profile.cap
                for key in keys:
                    source=(folder/(key+'.sv')).read_text()
                    assert digest_rtl(source)==key
                    union.setdefault(key,RTL(base.width,base.inputs,source))
                arms[arm]={'keys':keys,'optimizer':measured_record,'search':bank['search']}
            else:
                arms[arm]={'keys':[],'optimizer':measured_record}
        campaign.write_json(folder/'optimizer.json',arms[arm])
    return union,arms,baseline


def choose(arm,training,baseline,guarded=False):
    # Pre-registered common selection policy: require the complete bank.
    # An external output is also evaluated separately even when not selected.
    keys=arm['keys']
    if not keys or any(not training[k]['qualified'] for k in keys):
        return None
    bank={k:training[k] for k in keys}
    if guarded:
        # Fixed 1% minimum-Fmax margin plus paired-seed nonregression.
        # All original correctness and native Pareto gates remain mandatory.
        ref=bank[baseline]
        def fmax(trial):
            return min(c['achieved'] for c in trial['timing']['fmax'].values())
        ref_seeds={t['seed']:fmax(t) for t in ref['trials']}
        def admissible(row):
            seeds={t['seed']:fmax(t) for t in row['trials']}
            if seeds.keys()!=ref_seeds.keys() or not seeds:
                raise ValueError('incomparable training seeds')
            return (row['measurement']['min_fmax_mhz']>=1.01*ref['measurement']['min_fmax_mhz']
                    and all(seeds[k]>=v for k,v in ref_seeds.items()))
        bank={k:r for k,r in bank.items() if k==baseline or admissible(r)}
    _,choice=routed.select(bank,baseline)
    return choice


def relation(left,right):
    if not left or not right or not left['qualified'] or not right['qualified']:
        return 'incomplete'
    if routed.dominates(left,right):
        return 'win'
    if routed.dominates(right,left):
        return 'loss'
    if routed.objective(left)==routed.objective(right):
        return 'equal'
    return 'tradeoff'


def measured_route(base,candidate,folder,p,seeds,rows,common,identity):
    start=time.monotonic()
    row=routed.evaluate(base,candidate,folder,p,seeds,rows,common,identity,True)
    replay.evaluate(row,folder,base,candidate,p,seeds,rows,common,identity)
    row['elapsed_s']=time.monotonic()-start
    return row


def run(case,board_id,out,profile=G05):
    base=circuit(case,profile)
    out.mkdir(parents=True,exist_ok=False)
    p={'board':board_id,'timeout':TIMEOUT}
    toolchain=recovery.tool_identity(True)
    solver=wordproof.identity()
    compiler=exhaustive.compiler_identity()
    sources=campaign.source_manifest()
    scripts={name:routed.sha((ROOT/name).read_bytes()) for name in
             profile.script_paths}
    # Exact same wrapper bytes, registered latency, protocol and clock.
    common,identity=routed.common_sources(base,board_id)
    train=routed.vectors(base,profile.vector_seeds[0])
    hold=routed.vectors(base,profile.vector_seeds[1],[v['packed'] for v in train])
    assert {v['packed'] for v in train}.isdisjoint(v['packed'] for v in hold)
    union,arms,baseline=banks(case,base,out,profile)
    manifest={'profile':profile.name,'case':case,'board':board_id,'expression':profile.cases[case][1],
              'width':base.width,'inputs':base.inputs,'baseline':baseline,
              'training_seeds':profile.train,'holdout_seeds':profile.hold,
              'guarded_arms':profile.guarded_arms,
              'train_vectors':train,'holdout_vectors':hold,'tools':toolchain,
              'word_solver':solver,'exhaustive_compiler':compiler,'source_manifest':sources,'scripts':scripts,
              'wrapper':{n:routed.sha(d) for n,d in common.items()},
              'identity':identity,'banks':arms,'candidate_keys':list(union),
              'physical_validation':'not_run'}
    campaign.write_json(out/'preregistered-bank.json',manifest)
    # Exact deliberately wrong RTL must be rejected before measuring.
    bad=compile_expression('('+profile.cases[case][1]+')+1',base.width)
    wrong=RTL(bad.width,bad.inputs,bad.verilog())
    control_src=miter(base,wrong)
    control=wordproof.prove(control_src,out/'negative-control',TIMEOUT,solver)
    assert control['result']=='sat' and not wordproof.verify(
        control,control_src,out/'negative-control',solver)
    exhaustive_keys={arms[a]['emitted'] for a in profile.exhaustive_first
                     if 'emitted' in arms[a]}
    exhaustive_control=None
    proofs={};training={};holdout={}
    for key,candidate in union.items():
        folder=out/key
        folder.mkdir()
        (folder/'candidate.sv').write_text(candidate.verilog(),encoding='utf-8')
        source=miter(base,candidate)
        # Exact emitted RTL, not a reconstruction of its intended algebra.
        # G05 retains SMT-first. G06 preregisters exhaustive-first for
        # emitted gate-level arms, where all-input enumeration is faster.
        direct=key in exhaustive_keys
        proof=None
        good=False
        if not direct:
            proof=wordproof.prove(source,folder/'proof',TIMEOUT,solver)
            good=wordproof.verify(proof,source,folder/'proof',solver)
        # SAT and solver errors are never overridden.
        evidence={'word':proof,'exhaustive':None,'accepted':good,
                  'method':'word-smt' if good else None}
        if not good and (direct or proof['result'] in ('timeout','unknown')) and base.width*len(base.inputs)<=exhaustive.MAX_BITS:
            if exhaustive_control is None:
                exhaustive_control=exhaustive.prove(control_src,out/'negative-exhaustive',
                                                     base.width,base.inputs,TIMEOUT,compiler)
                assert exhaustive_control['result']=='counterexample'
                assert not exhaustive.verify(exhaustive_control,control_src,out/'negative-exhaustive',
                                             base.width,base.inputs,compiler)
                # Positive real-tool control checks the exact same enumeration backend.
                identical=miter(base,base)
                positive=exhaustive.prove(identical,out/'positive-exhaustive',
                                          base.width,base.inputs,TIMEOUT,compiler)
                assert exhaustive.verify(positive,identical,out/'positive-exhaustive',
                                         base.width,base.inputs,compiler)
            checked=exhaustive.prove(source,folder/'exhaustive-proof',base.width,base.inputs,TIMEOUT,compiler)
            good=exhaustive.verify(checked,source,folder/'exhaustive-proof',base.width,base.inputs,compiler)
            evidence.update(exhaustive=checked,accepted=good,method='all-input-enumeration' if good else None)
            print(case,board_id,'exact enumeration',key[:12],checked['result'],checked['assignments'],flush=True)
        # Opt-in exact proof portfolio for wide profiles only. Historical
        # profiles retain their original solver and enumeration behavior.
        if (not good and profile.symbolic_fallback is not None and proof is not None
                and proof['result'] in ('timeout','unknown')):
            fallback=profile.symbolic_fallback(source,folder/'proof',proof,solver,TIMEOUT)
            evidence['symbolic_fallback']=fallback
            good=fallback['result']=='unsat'
            evidence.update(accepted=good,method=fallback['method'] if good else None)
        if evidence['word'] is None and evidence['exhaustive'] is None:
            raise ValueError('no proof evidence for candidate')
        proofs[key]=evidence
        if not good:
            training[key]={'qualified':False,'measurement':None,'trials':[],
                           'reason':'proof_'+(evidence.get('symbolic_fallback') or evidence['exhaustive'] or proof)['result']}
        else:
            training[key]=measured_route(base,candidate,folder/'training',p,profile.train,train,common,identity)
        campaign.write_json(folder/'training-result.json',training[key])
        print(case,board_id,'training',key[:12],(evidence.get('symbolic_fallback') or evidence['exhaustive'] or evidence['word'])['result'],training[key]['measurement'],flush=True)
    frozen={name:choose(arm,training,baseline,name in profile.guarded_arms)
            for name,arm in arms.items()}
    campaign.write_json(out/'frozen.json',frozen)
    # External emitted outputs are measured even if training rejected them.
    keys={baseline}|{k for k in frozen.values() if k is not None}
    keys|={a['emitted'] for a in arms.values() if 'emitted' in a}
    for key in sorted(keys):
        if not proofs[key]['accepted']:
            holdout[key]={'qualified':False,'measurement':None,'trials':[],
                          'reason':'proof_'+(proofs[key].get('symbolic_fallback') or proofs[key]['exhaustive'] or proofs[key]['word'])['result']}
            continue
        holdout[key]=measured_route(base,union[key],out/key/'holdout',p,profile.hold,hold,common,identity)
    results={}
    for name,arm in arms.items():
        key=frozen[name]
        row=holdout.get(key)
        emitted=holdout.get(arm.get('emitted'))
        results[name]={'selected':key,'holdout':row,'emitted_holdout':emitted,
                       'optimizer':arm['optimizer'],'training_bank':arm['keys'],
                       'search':arm.get('search'),
                       'logical_training_routes':sum(len(training[k]['trials']) for k in arm['keys']),
                       'logical_selected_holdout_routes':0 if row is None else len(row['trials']),
                       'vs_default':relation(row,holdout[baseline])}
        if 'emitted' in arm:
            results[name]['emitted_vs_default']=relation(emitted,holdout[baseline])
    pairs={a:{b:relation(results[a]['holdout'],results[b]['holdout'])
              for b in profile.arms if a!=b} for a in profile.arms}
    complete=all(r['holdout'] and r['holdout']['qualified'] for r in results.values())
    complete=complete and all(results[a]['emitted_holdout'] and
                              results[a]['emitted_holdout']['qualified'] for a in profile.external)
    assert sources==campaign.source_manifest()
    assert campaign.canonical(toolchain)==campaign.canonical(recovery.tool_identity(True))
    assert solver==wordproof.identity()
    assert compiler==exhaustive.compiler_identity()
    assert scripts=={n:routed.sha((ROOT/n).read_bytes()) for n in scripts}
    report={**manifest,'negative_control':control,'negative_exhaustive':exhaustive_control,'proofs':proofs,'training':training,
            'holdout':holdout,'frozen':frozen,'results':results,'pairwise':pairs,
            'complete':complete,'deployment_authorized':False,
            'unique_route_records':sum(len(r['trials']) for r in [*training.values(),*holdout.values()])}
    campaign.write_json(out/'report.json',report)
    compact={'case':case,'board':board_id,'complete':complete,'pairs':pairs,
             'unique_route_records':report['unique_route_records'],
             'arms':{n:{'selected':r['selected'],'vs_default':r['vs_default'],
                        'measurement':None if not r['holdout'] else r['holdout']['measurement'],
                        'holdout_seeds':[] if not r['holdout'] else
                            [{'seed':t['seed'],'timing':t.get('timing')} for t in r['holdout']['trials']],
                        'emitted_measurement':None if not r['emitted_holdout'] else r['emitted_holdout']['measurement'],
                        'emitted_vs_default':r.get('emitted_vs_default'),
                        'optimizer':r['optimizer'],'training_routes':r['logical_training_routes'],
                        'selected_holdout_routes':r['logical_selected_holdout_routes']}
                     for n,r in results.items()}}
    campaign.write_json(out/('summary-'+case+'-'+board_id+'.json'),compact)
    print(json.dumps(compact,indent=2),flush=True)
    return complete


def proof_preflight(out):
    """Run the real ABC proof path before spending FPGA routing resources."""
    out.mkdir(parents=True,exist_ok=False)
    compiler=exhaustive.compiler_identity()
    records={}
    for case in ('rectangle','near-rectangle','difference','shared-factor'):
        base=circuit(case)
        folder=out/case
        folder.mkdir()
        (folder/'input.sv').write_text(base.verilog(),encoding='utf-8')
        optimizer=measured(EXTERNAL['berkeley-abc'],folder,folder)
        campaign.write_json(folder/'optimizer.json',optimizer)
        if optimizer['status']!='pass':
            raise RuntimeError('preflight ABC failed: '+case)
        emitted=RTL(base.width,base.inputs,(folder/'output.v').read_text())
        bad=compile_expression('('+CASES[case][1]+')+1',base.width)
        sources={'negative':miter(base,bad),'positive':miter(base,base),
                 'abc':miter(base,emitted)}
        records[case]={}
        for name,source in sources.items():
            dest=folder/name
            proof=exhaustive.prove(source,dest,base.width,base.inputs,TIMEOUT,compiler)
            expected='counterexample' if name=='negative' else 'equivalent'
            assert proof['result']==expected,(case,name,proof['result'])
            assert exhaustive.verify(proof,source,dest,base.width,base.inputs,compiler)==(name!='negative')
            records[case][name]=proof
            print('PREFLIGHT',case,name,proof['result'],proof['assignments'],flush=True)
    campaign.write_json(out/'report.json',records)


def main():
    if sys.argv[1:]==['--proof-preflight']:
        proof_preflight(ROOT/'build'/'G05-proof-preflight')
        return 0
    parser=argparse.ArgumentParser()
    parser.add_argument('--worker',action='store_true')
    parser.add_argument('case',choices=CASES)
    parser.add_argument('target')
    parser.add_argument('folder',nargs='?',type=Path)
    args=parser.parse_args()
    if args.worker:
        if args.target not in ('aether-bfs','aether-hybrid') or args.folder is None:
            parser.error('invalid generator worker')
        worker(args.case,args.target,args.folder)
        return 0
    if args.target not in BOARDS or args.folder is not None:
        parser.error('invalid FPGA target')
    return 0 if run(args.case,args.target,ROOT/'build'/'G05'/args.case/args.target) else 1


if __name__=='__main__':
    raise SystemExit(main())
