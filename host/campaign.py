"""Bounded local hardware research campaigns; never programs or manufactures."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from host import board, coopt, discovery, portable, pcb_handoff
from host.architecture import Kernel
from host.ledger import Ledger
from host.physical_explore import validate_execution

SCHEMA = 'aether-campaign/1'
KINDS = ('discovery','portable','coopt','handoff','evolution','partition','coevolution')
LINEAGE_KINDS = ('discovery','portable','coopt')


def fields(obj, required, optional=()):
    if not isinstance(obj,dict) or not set(required)<=set(obj) or set(obj)-set(required)-set(optional):
        raise ValueError('invalid or unknown plan fields')


def integer(value,lo,hi):
    if type(value) is not int or not lo<=value<=hi:
        raise ValueError('integer outside campaign bounds')
    return value


def boolean(value):
    if type(value) is not bool: raise ValueError('expected boolean')
    return value


def normalize(plan):
    """Validate the entire plan and compute an upper bound on routing trials."""
    fields(plan,('schema','jobs','limits'))
    if plan['schema']!=SCHEMA: raise ValueError('unsupported campaign schema')
    limits=plan['limits']
    fields(limits,('max_trials','timeout','workers'))
    cap=integer(limits['max_trials'],1,128)
    timeout=integer(limits['timeout'],1,3600)
    workers=integer(limits['workers'],1,4)
    if not isinstance(plan['jobs'],list) or not 1<=len(plan['jobs'])<=16:
        raise ValueError('require 1..16 jobs')
    known={}; rows=[]; total=0
    for job in plan['jobs']:
        fields(job,('id','kind','params'),('depends_on',))
        ident,kind,p=job['id'],job['kind'],job['params']
        if not isinstance(ident,str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,47}',ident) or ident in known:
            raise ValueError('invalid or duplicate job ID')
        if kind not in KINDS: raise ValueError('unknown job kind')
        deps=job.get('depends_on',[])
        if not isinstance(deps,list) or any(not isinstance(d,str) or d not in known for d in deps) or len(deps)!=len(set(deps)):
            raise ValueError('dependencies must name distinct earlier jobs')
        trials=0
        if kind=='discovery':
            fields(p,('kernel','seeds'),('count','seed','optimized'))
            k=p['kernel']
            fields(k,('kind','width','length'),('signed','fraction','output_width','coefficients'))
            k=Kernel(**{**k,'coefficients':tuple(k.get('coefficients',[]))})
            seeds=validate_execution(p['seeds'],timeout,workers)
            optimized=boolean(p.get('optimized',False))
            count=integer(p.get('count',32),1,2048)
            seed=integer(p.get('seed',20261128),0,2**32-1)
            bank=discovery.bank(k,optimized=optimized)
            if count*sum(a.interval+a.latency+1 for a in bank)>300000:
                raise ValueError('discovery cycle budget exceeded')
            trials=len(bank)*len(seeds)
        elif kind=='portable':
            fields(p,('target','boards','seeds'),('config',))
            seeds=validate_execution(p['seeds'],timeout,workers)
            boards=p['boards']
            if not isinstance(boards,list) or not boards or any(b not in board.BOARD_IDS for b in boards) or len(boards)!=len(set(boards)):
                raise ValueError('invalid portable board set')
            portable.design(p['target'],p.get('config'))
            trials=len(boards)*len(seeds)
        elif kind=='coopt':
            fields(p,('training','holdout','seeds'),('limit','max_lut4'))
            seeds=validate_execution(p['seeds'],timeout,workers)
            limit=integer(p.get('limit',4),1,8)
            integer(p.get('max_lut4',coopt.MAX_LUT4),1,coopt.MAX_LUT4)
            _,_,_,pairs=coopt.plan(p['training'],p['holdout'],limit)
            trials=(1+len(pairs))*len(seeds)
        elif kind in ('evolution','partition'):
            from host import routed_evolution, partition
            if kind=='evolution':
                normalized,trials=routed_evolution.config(p)
            else:
                normalized,_=partition.config(p)
                trials=len(normalized['seeds']) if partition.plan(p)['choice']['cut'] is not None else 0
            if normalized['timeout']!=timeout or workers!=1:
                raise ValueError('expression research requires matching timeout and one worker')
        elif kind=='coevolution':
            from host import coevolution, partition
            fields(p,('partition','policy','parent_campaign','timeout'))
            normalized,_=partition.config(p['partition'])
            _,trials=coevolution.policy(p['policy'],normalized)
            coevolution.contract(normalized)
            if (not isinstance(p['parent_campaign'],str)
                    or not re.fullmatch('[0-9a-f]{64}',p['parent_campaign'])
                    or deps or normalized['timeout']!=timeout or p['timeout']!=timeout or workers!=1):
                raise ValueError('invalid sealed-parent co-evolution job')
        else:
            fields(p,('source','board','seed'))
            source=p['source']
            if not isinstance(source,str) or source not in deps or known[source]['kind']!='portable':
                raise ValueError('handoff requires an explicit portable dependency')
            parent=known[source]['params']
            if p['board'] not in parent['boards'] or type(p['seed']) is not int or p['seed'] not in parent['seeds']:
                raise ValueError('handoff board/seed outside source plan')
        total+=trials
        if total>cap: raise ValueError('campaign routing trial budget exceeded')
        row={'id':ident,'kind':kind,'params':p,'depends_on':deps,'routing_trials_bound':trials}
        rows.append(row); known[ident]=row
    return rows,total


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def write_json(path,obj):
    path.write_bytes(canonical(obj)+b'\n')


def source_manifest():
    result={}
    for dirname in ('host','rtl','boards','pico','tests','examples'):
        for p in sorted((board.ROOT/dirname).rglob('*')):
            if p.is_file() and p.suffix in ('.py','.sv','.v','.cst','.pcf','.sdc','.json','.asm'):
                if p.is_symlink(): raise ValueError('unsafe source file')
                result[p.relative_to(board.ROOT).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
    return result


def perform(job,root,known,limits,execute,*,source_paths=None,ledger_path=None):
    p=job['params']; kind=job['kind']; out=root/job['id']
    common={'execute':execute,'workers':limits['workers'],'timeout':limits['timeout']}
    if kind=='discovery':
        k=Kernel(**{**p['kernel'],'coefficients':tuple(p['kernel'].get('coefficients',[]))})
        r=discovery.discover(k,out,count=p.get('count',32),seed=p.get('seed',20261128),
                             seeds=p['seeds'],optimized=p.get('optimized',False),**common)
    elif kind=='portable':
        r=portable.qualify(p['target'],out,config=p.get('config'),boards=p['boards'],seeds=p['seeds'],**common)
    elif kind=='coopt':
        r=coopt.optimize(p['training'],p['holdout'],out,limit=p.get('limit',4),
                         max_lut4=p.get('max_lut4',coopt.MAX_LUT4),seeds=p['seeds'],**common)
    elif kind=='evolution':
        from host import routed_evolution
        r=routed_evolution.run(p,out,execute=execute)
    elif kind=='partition':
        from host import partition
        r=partition.run(p,out,execute=execute)
    elif kind=='coevolution':
        from host import coevolution
        if not execute or ledger_path is None:
            raise ValueError('co-evolution requires executed sealed parent')
        r=coevolution.run(p['partition'],p['policy'],out,ledger_path,p['parent_campaign'],seal=False)
        if r['verdict']=='not_admitted':
            raise ValueError('co-evolution parent not admitted')
    else:
        config=known[p['source']]['params'].get('config')
        source=root/p['source'] if source_paths is None else source_paths[p['source']]
        r=pcb_handoff.export(source,out,p['board'],p['seed'],config=config)
    artifact=out/('handoff.json' if kind=='handoff' else 'report.json')
    # Read once: qualification and the recorded hash must refer to the same bytes.
    data=artifact.read_bytes()
    if not isinstance(r,dict) or canonical(json.loads(data))!=canonical(r):
        raise ValueError('returned report differs from artifact')
    # No qualification field is interpreted before the identity check above.
    return {'status':qualification_status(kind,r,out,execute,job=job,ledger_path=ledger_path),
            'report':artifact.relative_to(root).as_posix(),
            'report_sha256':hashlib.sha256(data).hexdigest()}


def qualification_status(kind,r,out,execute,*,job=None,ledger_path=None):
    """Interpret verified job report bytes, also used by recovery replay."""
    if kind=='discovery':
        passed=r['comparison_ready'] is True and r['area_choice'] is not None
    elif kind=='portable':
        passed=r['all_requested_qualified'] is True
    elif kind=='coopt':
        passed=r['comparison_ready'] is True and r['choice'] is not None
    elif kind in ('evolution','partition'):
        from host import routed_evolution, partition
        engine=routed_evolution if kind=='evolution' else partition
        if job is None:
            raise ValueError('expression report requires job identity')
        raw=job['params']
        normalized,bound=(routed_evolution.config(raw) if kind=='evolution' else
                          (partition.config(raw)[0],job['routing_trials_bound']))
        if (r['schema']!=engine.SCHEMA or canonical(r['config'])!=canonical(normalized)
                or type(r['route_trials_bound']) is not int or r['route_trials_bound']!=bound
                or type(r['route_trials_observed']) is not int
                or not 0<=r['route_trials_observed']<=bound
                or r['physical_validation']!='not_run' or r['manufacturing_authorized'] is not False
                or r['status'] not in (('pass','fail') if execute else ('preview','fail'))):
            raise ValueError('expression experiment identity mismatch')
        if kind=='evolution':
            training,holdout=r['training'],r['holdout']
            ids=r['candidate_ids']; baseline=r['baseline']
            if (not ids or len(ids)!=len(set(ids)) or set(ids)!=set(training)
                    or set(ids)!=set(r['equivalence']) or baseline!=ids[0]
                    or len(ids)>normalized['candidate_cap']):
                raise ValueError('inconsistent evolution candidate bank')
            front,choice=routed_evolution.select(training,baseline)
            expected_holdout=set() if choice is None else {baseline,choice}
            if (front!=r['training_pareto'] or choice!=r['training_choice']
                    or set(holdout)!=expected_holdout
                    or any(row['qualified'] and r['equivalence'][key]['stage']['status']!='pass'
                           for key,row in training.items())):
                raise ValueError('inconsistent evolution selection')
            complete=choice is not None and all(row['qualified'] is True for row in holdout.values())
            promoted=(choice if complete and choice!=baseline and
                      routed_evolution.dominates(holdout[choice],holdout[baseline])
                      and r['sources_unchanged'] is True else None)
            passed=complete and r['sources_unchanged'] is True
            verdict='confirmed_improvement' if promoted is not None else 'no_confirmed_improvement' if passed else 'unverified'
            observed=sum(len(row['trials']) for row in [*training.values(),*holdout.values()])
            if (r['comparison_ready'] is not passed or r['promoted']!=promoted
                    or r['verdict']!=verdict or r['route_trials_observed']!=observed):
                raise ValueError('inconsistent evolution verdict')
        else:
            expected=partition.plan(raw)
            if any(canonical(r[k])!=canonical(v) for k,v in expected.items()):
                raise ValueError('inconsistent partition plan')
            q=r['qualification']; proof=r['composition']; choice=expected['choice']
            if choice['cut'] is None:
                complete=execute and q is None and proof is None
            else:
                complete=(execute and q is not None and q['qualified'] is True
                          and proof is not None and proof['stage']['status']=='pass')
                if complete:
                    logic='ICESTORM_LC' if normalized['board']==board.ICE_BOARD else 'LUT4'
                    complete=q['measurement']['resources'][logic]['used']<=normalized['max_logic_cells']
            passed=complete and r['sources_unchanged'] is True
            observed=0 if q is None else len(q['trials'])
            if (canonical(r['deployment_choice'])!=canonical(choice if passed else None)
                    or r['route_trials_observed']!=observed):
                raise ValueError('inconsistent partition verdict')
        if execute and (r['status']=='pass')!=passed:
            raise ValueError('inconsistent expression qualification')
        if not execute and r['status']!='preview':
            raise ValueError('expression preview failed')
    elif kind=='coevolution':
        from host import coevolution, coevolution_replay
        if not execute or job is None or ledger_path is None:
            raise ValueError('missing co-evolution replay context')
        p=job['params']
        _,status=coevolution.sealed_parent(Ledger(ledger_path),p['parent_campaign'],p['partition'])
        if status!='pass':
            raise ValueError('unqualified co-evolution parent')
        passed=coevolution_replay.verify_report(p['partition'],p['policy'],out,r,p['parent_campaign'])
        if r['route_trials_bound']!=job['routing_trials_bound']:
            raise ValueError('co-evolution job route bound mismatch')
    else:
        passed=(canonical(pcb_handoff.verify_package(out))==canonical(r)
                and r['manufacturing_authorized'] is False
                and r['physical_validation']=='not_run')
    return ('pass' if passed else 'fail') if execute else 'preview'

def run(plan,out,ledger_path,*,execute=False):
    if type(execute) is not bool: raise ValueError('invalid execution mode')
    # JSON round trip snapshots inputs; reject non-JSON and nonfinite numbers.
    plan=json.loads(canonical(plan))
    jobs,total=normalize(plan)
    out=Path(out); ledger_path=Path(ledger_path)
    if out.exists() or out.is_symlink(): raise FileExistsError(out)
    if ledger_path.is_symlink() or ledger_path.resolve().is_relative_to(out.resolve()):
        raise ValueError('ledger must be a separate nonsymlink path outside campaign')
    root=out.resolve()
    sources=source_manifest()
    ledger=Ledger(ledger_path)
    root.mkdir(parents=True,exist_ok=False)
    write_json(root/'plan.json',plan)
    write_json(root/'sources.json',sources)
    by_id={j['id']:j for j in jobs}; results={}; ordered=[]
    for job in jobs:
        ident=job['id']
        allowed='pass' if execute else 'preview'
        blocked=[d for d in job['depends_on'] if results[d]['status']!=allowed]
        if blocked:
            state={'status':'blocked','blocked_by':blocked}
        elif not execute and job['kind'] in ('handoff','coevolution'):
            state={'status':'deferred','reason':'requires qualified device artifacts'}
        else:
            try: state=perform(job,root,by_id,plan['limits'],execute,ledger_path=ledger_path)
            except Exception as exc:
                state={'status':'error','error_type':type(exc).__name__,'error':str(exc)}
        row={'id':ident,'kind':job['kind'],**state}
        results[ident]=row; ordered.append(row)
        write_json(root/'progress.json',ordered)
    unchanged=source_manifest()==sources
    complete=unchanged and all(r['status']=='pass' for r in ordered)
    preview_ok=unchanged and all(r['status'] in ('preview','deferred') for r in ordered)
    report={'schema':SCHEMA,'status':'pass' if execute and complete else 'preview' if not execute and preview_ok else 'fail',
            'execute':execute,'plan_sha256':hashlib.sha256((root/'plan.json').read_bytes()).hexdigest(),
            'source_manifest_sha256':hashlib.sha256((root/'sources.json').read_bytes()).hexdigest(),
            'sources_unchanged':unchanged,'routing_trials_bound':total,'limits':plan['limits'],
            'jobs':ordered,'physical_validation':'not_run','manufacturing_authorized':False,
            'evidence_scope':'local consistency; no signed CI or hardware attestation'}
    write_json(root/'report.json',report)
    key=ledger.record('campaign',root)
    if not ledger.verify(key): raise RuntimeError('campaign seal verification failed')
    return report,key


def verify(ledger_path,key):
    if not Path(ledger_path).is_file() or Path(ledger_path).is_symlink():
        raise ValueError('missing or unsafe ledger')
    ledger=Ledger(ledger_path)
    row=next((r for r in ledger.list() if r['id']==key and r['kind']=='campaign'),None)
    if row is None:
        raise ValueError('unknown campaign ID')
    if not ledger.verify(key):
        return False
    root=Path(row['folder'])
    if (root/'checkpoint.json').exists():
        from host import recovery
        try:
            recovery.sealed_journal(root,recovery.read(root/'plan.json'),
                                    recovery.read(root/'report.json'),Path(ledger_path).resolve())
        except (ValueError,OSError,KeyError,TypeError):
            return False
    else:
        try:
            plan=json.loads((root/'plan.json').read_bytes())
            jobs,_=normalize(plan)
            if any(j['kind']=='coevolution' for j in jobs):
                report=json.loads((root/'report.json').read_bytes())
                for job,row in zip(jobs,report['jobs'],strict=True):
                    if job['kind']!='coevolution': continue
                    if row['id']!=job['id'] or row['kind']!='coevolution':
                        raise ValueError('co-evolution campaign job mismatch')
                    if row['status'] in ('pass','fail'):
                        expected=job['id']+'/report.json'
                        if row['report']!=expected:
                            raise ValueError('co-evolution report path mismatch')
                        data=(root/expected).read_bytes()
                        if hashlib.sha256(data).hexdigest()!=row['report_sha256']:
                            raise ValueError('co-evolution report digest mismatch')
                        if qualification_status('coevolution',json.loads(data),root/job['id'],
                                report['execute'],job=job,ledger_path=ledger_path)!=row['status']:
                            raise ValueError('co-evolution status mismatch')
        except (ValueError,OSError,KeyError,TypeError):
            return False
    return True


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ledger',type=Path,required=True)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--plan',type=Path)
    mode.add_argument('--verify')
    p.add_argument('--out',type=Path)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args(argv)
    if a.verify:
        if a.out or a.execute: p.error('verification does not execute')
        ok=verify(a.ledger,a.verify)
        print(json.dumps({'integrity_verified':ok,'campaign_id':a.verify}))
        return int(not ok)
    if a.out is None: p.error('--plan requires --out')
    report,key=run(json.loads(a.plan.read_text(encoding='utf-8')),a.out,a.ledger,execute=a.execute)
    print(json.dumps({'campaign_id':key,'report':report},indent=2,sort_keys=True))
    return int(report['status']=='fail')


if __name__=='__main__': raise SystemExit(main())
