"""Bounded, preregistered seed-confirmation lineages over sealed recovery campaigns.

Not global deduplication, unrestricted hypothesis discovery, or physical validation.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re

from host import adaptive, board, campaign as c, coopt, portable, recovery
from host.architecture import Kernel
from host.ledger import Ledger
from host.physical_explore import validate_execution

SCHEMA='aether-lineage/1'
POLICY='aether-lineage-policy/1'
MAX_NODES=16


def digest(obj):
    return hashlib.sha256(c.canonical(obj)).hexdigest()


def key_id(value):
    if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{64}',value):
        raise ValueError('invalid lineage or campaign ID')
    return value


def policy(raw):
    c.fields(raw,('schema','training_seeds','holdout_seeds','min_margin_ppm',
                  'max_round_trials','max_attempt_trials','max_generations'))
    if raw['schema']!=POLICY:
        raise ValueError('unknown hypothesis policy')
    train=list(validate_execution(raw['training_seeds'],600,1))
    hold=list(validate_execution(raw['holdout_seeds'],600,1))
    if set(train)&set(hold):
        raise ValueError('training and holdout seeds must be disjoint')
    return {'schema':POLICY,'training_seeds':train,'holdout_seeds':hold,
            'min_margin_ppm':c.integer(raw['min_margin_ppm'],0,10_000_000),
            'max_round_trials':c.integer(raw['max_round_trials'],1,128),
            'max_attempt_trials':c.integer(raw['max_attempt_trials'],1,4096),
            'max_generations':c.integer(raw['max_generations'],0,MAX_NODES-1)}


def identity(job):
    """Seed-independent normalized workload; not arbitrary semantic equivalence."""
    p=job['params']; kind=job['kind']
    if kind=='discovery':
        k=Kernel(**{**p['kernel'],'coefficients':tuple(p['kernel'].get('coefficients',[]))})
        spec={'kernel':asdict(k),'count':p.get('count',32),
              'workload_seed':p.get('seed',20261128),'optimized':p.get('optimized',False)}
    elif kind=='portable':
        src,tb,target=portable.design(p['target'],p.get('config'))
        spec={'target':target,'boards':sorted(p['boards']),
              'sources':{n:hashlib.sha256(b).hexdigest() for n,b in src.items()},
              'fixture':hashlib.sha256(tb).hexdigest()}
    elif kind=='coopt':
        limit=p.get('limit',4)
        train,test,_,_=coopt.plan(p['training'],p['holdout'],limit)
        spec={'training_programs':train,'holdout_programs':test,
              'limit':limit,'max_lut4':p.get('max_lut4',coopt.MAX_LUT4)}
    else:
        raise ValueError('handoff has no routed hypothesis')
    return digest({'kind':kind,'spec':spec})


def existing_ledger(path):
    path=recovery.safe_path(path)
    recovery.regular(path)
    return Ledger(path)


def campaign_evidence(ledger,key):
    key_id(key)
    root,plan,jobs,rows=adaptive.parent(ledger.path,key)
    report=adaptive.load_json(root/'report.json')
    if 'recovery' not in report:
        raise ValueError('lineage requires executed recovery campaign provenance')
    journal=recovery.sealed_journal(root,plan,report,ledger.path)
    evidence={'campaign_id':key,'report_sha256':adaptive.digest(root/'report.json'),
              'source_identity':digest(journal['identity']['sources']),
              'tool_identity':digest(journal['identity']['toolchain']),
              'charged_attempt_trials':report['recovery']['charged_route_trials']}
    observations=[]
    for job,row in zip(jobs,rows,strict=True):
        if job['kind']=='handoff':
            continue
        if job['kind'] not in c.LINEAGE_KINDS:
            raise ValueError('expression experiments require their own confirmation protocol')
        margin=None
        if row['status']=='pass':
            # sealed_journal has already validated exact attempt path and hash.
            margin,_=adaptive.assessment(job,adaptive.load_json(root/row['report']))
        observations.append({'job':job,'workload_id':identity(job),
                             'status':row['status'],'margin':margin})
    return evidence,plan,observations


def observe(state,obs,key,phase,pol):
    seeds=obs['job']['params']['seeds']
    pool=pol[phase+'_seeds']
    if not set(seeds)<=set(pool) or set(seeds)&set(state['seen_seeds']):
        raise ValueError('repeated or wrong-phase seed')
    state['seen_seeds'].extend(seeds)
    state['observations'].append({'campaign_id':key,'job_id':obs['job']['id'],
                                  'phase':phase,'seeds':list(seeds),
                                  'status':obs['status'],'minimum_margin':obs['margin']})
    if obs['status']!='pass':
        state['verdict']='inconclusive' if obs['status'] in ('error','blocked') else 'qualification_failed'
    elif obs['margin']<pol['min_margin_ppm']/1_000_000:
        state['verdict']='falsified_margin'
    elif set(pol['training_seeds']+pol['holdout_seeds'])<=set(state['seen_seeds']):
        state['verdict']='confirmed'
    else:
        state['verdict']='pending'


def initial(evidence,plan,observations,pol):
    states={}
    if not observations:
        raise ValueError('root has no routed hypotheses')
    if evidence['charged_attempt_trials']>pol['max_attempt_trials']:
        raise ValueError('root exceeds lineage attempt budget')
    for obs in observations:
        wid=obs['workload_id']
        if wid in states:
            raise ValueError('duplicate normalized root workload')
        state={'workload_id':wid,'kind':obs['job']['kind'],
               'params':obs['job']['params'],'root_job':obs['job']['id'],
               'seen_seeds':[],'observations':[],'verdict':'pending'}
        observe(state,obs,evidence['campaign_id'],'training',pol)
        states[wid]=state
    return {'policy':pol,'generation':0,'campaigns':[evidence],
            'charged_attempt_trials':evidence['charged_attempt_trials'],
            'limits':plan['limits'],'workloads':states}


def proposal(state):
    pol=state['policy']
    pending=[s for s in state['workloads'].values() if s['verdict']=='pending']
    pending.sort(key=lambda s:s['workload_id'])
    phase='training' if any(set(pol['training_seeds'])-set(s['seen_seeds']) for s in pending) else 'holdout'
    result={'schema':SCHEMA,'generation':state['generation']+1,'phase':phase,
            'status':'stopped','reason':None,'plan':None,'jobs':[],
            'logical_route_trials':0,'reserved_attempt_trials':0}
    if not pending:
        result['reason']='all_hypotheses_terminal'
        return result
    if state['generation']>=pol['max_generations']:
        result['reason']='generation_limit'
        return result
    jobs=[]; links=[]
    for s in pending:
        seeds=[x for x in pol[phase+'_seeds'] if x not in s['seen_seeds']]
        if not seeds:
            continue
        ident='hyp-'+str(len(jobs)+1).zfill(2)
        jobs.append({'id':ident,'kind':s['kind'],'params':{**s['params'],'seeds':[seeds[0]]}})
        links.append({'id':ident,'workload_id':s['workload_id'],'seed':seeds[0]})
    # Never choose a favorable subset of the preregistered round to fit budget.
    limits={**state['limits'],'max_trials':128}
    cost=sum(c.normalize({'schema':c.SCHEMA,'limits':limits,'jobs':[j]})[1] for j in jobs)
    reserve=cost*recovery.MAX_ATTEMPTS
    if cost>pol['max_round_trials']:
        result['reason']='round_budget'
    elif reserve+state['charged_attempt_trials']>pol['max_attempt_trials']:
        result['reason']='attempt_budget'
    else:
        plan={'schema':c.SCHEMA,'limits':{**limits,'max_trials':pol['max_round_trials']},'jobs':jobs}
        if c.normalize(plan)[1]!=cost:
            raise ValueError('lineage routing budget mismatch')
        result.update(status='planned',reason=None,plan=plan,jobs=links,
                      logical_route_trials=cost,reserved_attempt_trials=reserve)
    return result


def apply(state,evidence,plan,observations,expected):
    if expected['status']!='planned' or c.canonical(expected['plan'])!=c.canonical(plan):
        raise ValueError('child does not match preregistered proposal')
    if any(e['campaign_id']==evidence['campaign_id'] for e in state['campaigns']):
        raise ValueError('campaign repeated in lineage')
    root=state['campaigns'][0]
    if any(evidence[k]!=root[k] for k in ('source_identity','tool_identity')):
        raise ValueError('lineage source or tool identity changed')
    if evidence['charged_attempt_trials']>expected['reserved_attempt_trials']:
        raise ValueError('child exceeds reserved attempt budget')
    if len(observations)!=len(expected['jobs']):
        raise ValueError('child hypothesis set mismatch')
    for obs,link in zip(observations,expected['jobs'],strict=True):
        if (obs['workload_id']!=link['workload_id'] or obs['job']['id']!=link['id']
                or obs['job']['params']['seeds']!=[link['seed']]):
            raise ValueError('child workload identity mismatch')
        observe(state['workloads'][link['workload_id']],obs,evidence['campaign_id'],
                expected['phase'],state['policy'])
    state['campaigns'].append(evidence)
    state['charged_attempt_trials']+=evidence['charged_attempt_trials']
    state['generation']+=1


def node(ledger,key):
    key_id(key)
    row=next((x for x in ledger.list() if x['id']==key and x['kind']=='lineage'),None)
    if row is None or not ledger.verify(key):
        raise ValueError('unknown or damaged lineage node')
    root=Path(row['folder'])
    report=recovery.read(root/'report.json')
    c.fields(report,('schema','parent','campaign','policy','proposal'))
    if report['schema']!=SCHEMA or set(p.name for p in root.iterdir())!={'report.json'}:
        raise ValueError('invalid lineage node schema or artifacts')
    return report


def replay(ledger,tip):
    chain=[]; seen=set(); key=key_id(tip)
    while key is not None:
        if key in seen or len(chain)>=MAX_NODES:
            raise ValueError('cyclic or excessive lineage depth')
        seen.add(key)
        record=node(ledger,key)
        chain.append((key,record))
        key=record['parent']
    state=None
    for key,record in reversed(chain):
        evidence,plan,observations=campaign_evidence(ledger,record['campaign']['campaign_id'])
        if c.canonical(evidence)!=c.canonical(record['campaign']):
            raise ValueError('lineage evidence binding mismatch')
        pol=policy(record['policy'])
        if c.canonical(pol)!=c.canonical(record['policy']):
            raise ValueError('noncanonical policy')
        if state is None:
            if record['parent'] is not None or record['proposal'] is not None:
                raise ValueError('invalid root node')
            state=initial(evidence,plan,observations,pol)
        else:
            if c.canonical(pol)!=c.canonical(state['policy']):
                raise ValueError('lineage policy changed')
            expected=proposal(state)
            if c.canonical(expected)!=c.canonical(record['proposal']):
                raise ValueError('lineage proposal replay mismatch')
            apply(state,evidence,plan,observations,expected)
    for key,_ in chain:
        if not ledger.verify(key):
            raise ValueError('lineage changed during replay')
    if not all(c.verify(ledger.path,e['campaign_id']) for e in state['campaigns']):
        raise ValueError('campaign changed during replay')
    return state


def output_root(ledger,out):
    root=recovery.safe_path(out)
    if ledger.path.is_relative_to(root) or root.is_relative_to(ledger.path):
        raise ValueError('lineage output overlaps ledger')
    for row in ledger.list():
        other=Path(row['folder'])
        if root.is_relative_to(other) or other.is_relative_to(root):
            raise ValueError('lineage output overlaps sealed evidence')
    if root.exists():
        raise FileExistsError(root)
    return root


def seal(ledger,root,record):
    root.mkdir(parents=True,exist_ok=False)
    recovery.atomic(root/'report.json',record)
    recovery.sync_dir(root.parent)
    key=ledger.record('lineage',root)
    if not ledger.verify(key):
        raise RuntimeError('lineage seal verification failed')
    return key


def start(ledger_path,campaign_id,raw_policy,out):
    ledger=existing_ledger(ledger_path)
    root=output_root(ledger,out)
    pol=policy(raw_policy)
    evidence,plan,obs=campaign_evidence(ledger,campaign_id)
    initial(evidence,plan,obs,pol)
    record={'schema':SCHEMA,'parent':None,'campaign':evidence,'policy':pol,'proposal':None}
    return seal(ledger,root,record)


def advance(ledger_path,parent_id,campaign_id,out):
    ledger=existing_ledger(ledger_path)
    root=output_root(ledger,out)
    state=replay(ledger,parent_id)
    expected=proposal(state)
    evidence,plan,obs=campaign_evidence(ledger,campaign_id)
    apply(state,evidence,plan,obs,expected)
    record={'schema':SCHEMA,'parent':parent_id,'campaign':evidence,
            'policy':state['policy'],'proposal':expected}
    return seal(ledger,root,record)


def inspect(ledger_path,tip):
    ledger=existing_ledger(ledger_path)
    state=replay(ledger,tip)
    return {'lineage_id':tip,'generation':state['generation'],
            'campaigns':state['campaigns'],'policy':state['policy'],
            'charged_attempt_trials':state['charged_attempt_trials'],
            'hypotheses':sorted(state['workloads'].values(),key=lambda x:x['workload_id']),
            'next':proposal(state),'physical_validation':'not_run',
            'manufacturing_authorized':False}


def generate(ledger_path,tip,out):
    ledger=existing_ledger(ledger_path)
    root=output_root(ledger,out)
    result=inspect(ledger_path,tip)
    root.mkdir(parents=True,exist_ok=False)
    recovery.atomic(root/'proposal.json',result)
    if result['next']['plan'] is not None:
        recovery.atomic(root/'plan.json',result['next']['plan'])
    return result


def check(ledger_path,out):
    root=recovery.safe_path(out)
    result=recovery.read(root/'proposal.json')
    current=inspect(ledger_path,result['lineage_id'])
    if c.canonical(result)!=c.canonical(current):
        return False
    if current['next']['plan'] is None:
        return not (root/'plan.json').exists()
    return c.canonical(recovery.read(root/'plan.json'))==c.canonical(current['next']['plan'])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ledger',type=Path,required=True)
    sub=p.add_subparsers(dest='command',required=True)
    first=sub.add_parser('start'); first.add_argument('--campaign',required=True)
    first.add_argument('--policy',type=Path,required=True); first.add_argument('--out',type=Path,required=True)
    nxt=sub.add_parser('advance'); nxt.add_argument('--parent',required=True)
    nxt.add_argument('--campaign',required=True); nxt.add_argument('--out',type=Path,required=True)
    gen=sub.add_parser('generate'); gen.add_argument('--tip',required=True); gen.add_argument('--out',type=Path,required=True)
    ver=sub.add_parser('inspect'); ver.add_argument('--tip',required=True)
    ck=sub.add_parser('check'); ck.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv)
    if a.command=='start':
        result={'lineage_id':start(a.ledger,a.campaign,json.loads(a.policy.read_text()),a.out)}
    elif a.command=='advance':
        result={'lineage_id':advance(a.ledger,a.parent,a.campaign,a.out)}
    elif a.command=='generate':
        result=generate(a.ledger,a.tip,a.out)
    elif a.command=='inspect':
        result=inspect(a.ledger,a.tip)
    else:
        ok=check(a.ledger,a.out)
        print(json.dumps({'proposal_verified':ok}))
        return int(not ok)
    print(json.dumps(result,indent=2,sort_keys=True))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
