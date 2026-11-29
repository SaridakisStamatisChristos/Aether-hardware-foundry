"""Self-directed, bounded digital research laboratory.

Replays sealed evidence, derives the next experiment, reserves its worst-case
recovery routing cost, and stops without requiring interactive instructions.
Local POSIX trusted-writer model; no hardware programming or external agents.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re

from host import campaign as c, evolution, lineage, partition, recovery, routed_evolution
from host.ledger import Ledger

SCHEMA='aether-laboratory/1'
MAX_EXPERIMENTS=32
SLOT=re.compile(r'(campaign|lineage)-([0-9]{3})')


def digest(value):
    return hashlib.sha256(c.canonical(value)).hexdigest()


def config(raw):
    c.fields(raw,('schema','root_plan','lineage_policy','workloads',
                  'max_attempt_trials','max_experiments'))
    if raw['schema']!=SCHEMA:
        raise ValueError('unknown laboratory schema')
    raw=json.loads(c.canonical(raw))
    cap=c.integer(raw['max_attempt_trials'],1,4096)
    c.integer(raw['max_experiments'],1,MAX_EXPERIMENTS)
    jobs,cost=c.normalize(raw['root_plan'])
    pol=lineage.policy(raw['lineage_policy'])
    if (pol['max_attempt_trials']>cap or cost*recovery.MAX_ATTEMPTS>cap
            or cost*recovery.MAX_ATTEMPTS>pol['max_attempt_trials']):
        raise ValueError('root reservation exceeds laboratory or lineage budget')
    routed=[j for j in jobs if j['kind'] in c.LINEAGE_KINDS]
    if not routed or any(j['kind'] not in (*c.LINEAGE_KINDS,'handoff') for j in jobs):
        raise ValueError('root must contain only lineage-capable research or handoff')
    ids=[lineage.identity(j) for j in routed]
    if len(set(ids))!=len(ids) or any(not set(j['params']['seeds'])<=set(pol['training_seeds']) for j in routed):
        raise ValueError('duplicate or wrong-phase root workload')
    if not isinstance(raw['workloads'],list) or not 1<=len(raw['workloads'])<=8:
        raise ValueError('require 1..8 expression workloads')
    names=set(); identities=set()
    for entry in raw['workloads']:
        c.fields(entry,('id','partition'),('evolution','coevolution'))
        ident=entry['id']
        if not isinstance(ident,str) or not re.fullmatch('[a-z][a-z0-9_-]{0,47}',ident) or ident in names:
            raise ValueError('invalid or duplicate workload ID')
        names.add(ident)
        p,base=partition.config(entry['partition'])
        wid=(evolution.signature(base),p['board'])
        if wid in identities:
            raise ValueError('duplicate expression workload')
        identities.add(wid)
        single_plan('partition',p)
        if 'evolution' in entry:
            e,_=routed_evolution.config(entry['evolution'])
            if (e['width'],e['board'],evolution.signature(evolution.compile_expression(e['expression'],e['width'])))!=(
                    p['width'],p['board'],wid[0]):
                raise ValueError('evolution and partition workload differ')
            single_plan('evolution',e)
        if 'coevolution' in entry:
            from host import coevolution
            if 'evolution' in entry:
                raise ValueError('choose one evolution policy per workload')
            coevolution.policy(entry['coevolution'],p)
            if partition.plan(p)['choice']['cut'] is not None:
                single_plan('coevolution',{'partition':p,'policy':entry['coevolution'],
                            'parent_campaign':'0'*64,'timeout':p['timeout']})
    return raw


def single_plan(kind,params):
    plan={'schema':c.SCHEMA,'limits':{'max_trials':128,'timeout':params['timeout'],'workers':1},
          'jobs':[{'id':'experiment','kind':kind,'params':params}]}
    _,cost=c.normalize(plan)
    plan['limits']['max_trials']=max(1,cost)
    c.normalize(plan)
    return plan


def workload_order(pol):
    rows=[]
    for w in pol['workloads']:
        p=partition.plan(w['partition'])
        saved=p['baseline']['estimated_batch_ns']-p['choice']['estimated_batch_ns']
        rows.append((saved,w['id'],w))
    return [(saved,w) for saved,_,w in sorted(rows,key=lambda x:(-x[0],x[1]))]


def action(plan,phase,reason,**metadata):
    _,cost=c.normalize(plan)
    return {'phase':phase,'reason':reason,'plan':plan,
            'reservation':cost*recovery.MAX_ATTEMPTS,**metadata}


def choose(pol,events,lineage_state):
    if not events:
        return action(pol['root_plan'],'root','initial_training')
    if lineage_state is None:
        raise ValueError('missing laboratory lineage')
    nxt=lineage_state['next']
    if nxt['status']=='planned':
        return action(nxt['plan'],'lineage','independent_seed_confirmation',seed_phase=nxt['phase'])
    if not any(h['verdict']=='confirmed' for h in lineage_state['hypotheses']):
        return {'stop':'no_confirmed_lineage'}
    # Rank by modeled savings, not asserted physical speedup. Negative or zero
    # savings still receive a CPU-only control. Evolution is only admitted for
    # a qualified hardware placement of that workload.
    by_work={(e['action'].get('workload'),e['action']['phase']):e for e in events}
    for saved,w in workload_order(pol):
        ident=w['id']; prior=by_work.get((ident,'partition'))
        if prior is None:
            return action(single_plan('partition',w['partition']),'partition',
                          'highest_remaining_modeled_savings',workload=ident,modeled_saved_ns=saved)
        if ('coevolution' in w and (ident,'coevolution') not in by_work
                and prior['status']=='pass' and prior['result']['mode'] in ('mixed','hardware')):
            p=w['partition']
            params={'partition':p,'policy':w['coevolution'],
                    'parent_campaign':prior['campaign_id'],'timeout':p['timeout']}
            return action(single_plan('coevolution',params),'coevolution',
                          'qualified_exact_hardware_cone',workload=ident)
        if ('evolution' in w and (ident,'evolution') not in by_work
                and prior['status']=='pass' and prior['result']['mode'] in ('mixed','hardware')):
            return action(single_plan('evolution',w['evolution']),'evolution',
                          'qualified_hardware_workload',workload=ident)
    return {'stop':'workload_frontier_exhausted'}


def admission(pol,events,nxt):
    if 'stop' in nxt:
        return nxt['stop']
    if len(events)>=pol['max_experiments']:
        return 'experiment_limit'
    if sum(e['charged_attempt_trials'] for e in events)+nxt['reservation']>pol['max_attempt_trials']:
        return 'attempt_budget'
    return None


def identity(root,db,pol):
    info=root.stat(); ledger_info=db.stat()
    return {'schema':SCHEMA,'policy':pol,'root':str(root),'device':info.st_dev,'inode':info.st_ino,
            'ledger':str(db),'ledger_device':ledger_info.st_dev,'ledger_inode':ledger_info.st_ino,
            'sources':c.source_manifest(),'toolchain':recovery.tool_identity(True)}


def lookup(ledger,folder,kind):
    row=next((x for x in ledger.list() if x['folder']==str(folder)),None)
    if row is not None and row['kind']!=kind:
        raise ValueError('laboratory slot has wrong ledger kind')
    return None if row is None else row['id']


def exact_record(ledger,folder,kind,record,*,verify_only=False):
    key=lookup(ledger,folder,kind)
    if key is not None:
        if not ledger.verify(key) or not folder.is_dir() or set(p.name for p in folder.iterdir())!={'report.json'}:
            raise ValueError('damaged laboratory record')
        if c.canonical(recovery.read(folder/'report.json'))!=c.canonical(record):
            raise ValueError('laboratory record replay mismatch')
        return key
    if verify_only:
        raise ValueError('unsealed laboratory record')
    if folder.exists():
        if not folder.is_dir() or any(p.name not in ('report.json','report.json.tmp') for p in folder.iterdir()):
            raise ValueError('unexpected partial laboratory record')
    else:
        folder.mkdir()
        recovery.sync_dir(folder.parent)
    recovery.put_final(folder/'report.json',record)
    tmp=folder/'report.json.tmp'
    if tmp.exists() or tmp.is_symlink():
        recovery.regular(tmp); tmp.unlink(); recovery.sync_dir(folder)
    key=ledger.record(kind,folder)
    if not ledger.verify(key):
        raise RuntimeError('laboratory record seal failed')
    return key


def slot(root,index,kind):
    return root/f'{kind}-{index:03d}'


def layout(root,ledger,pol):
    """Reject alien slots, gaps and overlapping ledger entries before dispatch."""
    campaigns=set(); nodes=set(); locks=set()
    for p in root.iterdir():
        recovery.safe_path(p)
        if p.name=='identity.json':
            recovery.regular(p); continue
        if p.name=='final':
            if not p.is_dir(): raise ValueError('invalid final directory')
            continue
        match=SLOT.fullmatch(p.name)
        if match:
            kind,index=match[1],int(match[2])
            if not p.is_dir() or index>=pol['max_experiments']:
                raise ValueError('invalid laboratory slot')
            (campaigns if kind=='campaign' else nodes).add(index)
            continue
        match=re.fullmatch(r'\.campaign-([0-9]{3})\.recovery\.lock',p.name)
        if match and int(match[1])<pol['max_experiments']:
            recovery.regular(p); locks.add(int(match[1])); continue
        raise ValueError('unexpected laboratory artifact')
    for row in ledger.list():
        other=Path(row['folder'])
        if other.is_relative_to(root):
            if other==root or other.parent!=root:
                raise ValueError('unexpected nested ledger entry')
            if other.name=='final':
                expected='laboratory'
            else:
                match=SLOT.fullmatch(other.name)
                if match is None: raise ValueError('unexpected laboratory ledger slot')
                expected=match[1]
            if row['kind']!=expected or not other.is_dir():
                raise ValueError('missing or wrong-kind laboratory ledger slot')
        elif root.is_relative_to(other):
            raise ValueError('laboratory overlaps sealed experiment')
    if campaigns!=set(range(len(campaigns))) or not nodes<=campaigns or nodes!=set(range(len(nodes))):
        raise ValueError('laboratory slot gap or out-of-order lineage')
    if locks-set(range(len(campaigns)+1)):
        raise ValueError('out-of-order recovery lock')
    return campaigns,nodes,locks


def evidence(ledger,folder,plan,env):
    key=lookup(ledger,folder,'campaign')
    if key is None:
        return None
    if not c.verify(ledger.path,key):
        raise ValueError('laboratory campaign integrity failed')
    report=recovery.read(folder/'report.json')
    if report['execute'] is not True or c.canonical(recovery.read(folder/'plan.json'))!=c.canonical(plan):
        raise ValueError('laboratory campaign plan identity mismatch')
    journal=recovery.sealed_journal(folder,plan,report,ledger.path)
    if any(c.canonical(journal['identity'][k])!=c.canonical(env[k]) for k in ('sources','toolchain')):
        raise ValueError('laboratory campaign provenance mismatch')
    return key,report


def summarize(ledger,folder,nxt,key,report):
    charge=report['recovery']['charged_route_trials']
    if type(charge) is not int or not 0<=charge<=nxt['reservation']:
        raise ValueError('laboratory campaign exceeded reservation')
    result={'jobs':[{'id':j['id'],'kind':j['kind'],'status':j['status']} for j in report['jobs']]}
    if nxt['phase'] in ('partition','evolution','coevolution'):
        row=report['jobs'][0]
        if row['status']=='pass':
            detail=recovery.read(folder/row['report'])
            if nxt['phase']=='partition':
                result.update(mode=detail['deployment_choice']['mode'],
                              modeled_batch_ns=detail['choice']['estimated_batch_ns'],
                              baseline_batch_ns=detail['baseline']['estimated_batch_ns'])
            else:
                result.update(verdict=detail['verdict'],promoted=detail['promoted'])
        else:
            if nxt['phase']=='coevolution' and 'report' in row:
                detail=recovery.read(folder/row['report'])
                result.update(verdict=detail['verdict'],promoted=None)
            else:
                result.update(mode=None) if nxt['phase']=='partition' else result.update(verdict='unverified',promoted=None)
    return {'action':nxt,'campaign_id':key,'report_sha256':recovery.file_digest(folder/'report.json'),
            'status':report['status'],'charged_attempt_trials':charge,'result':result}


def attach_lineage(ledger,root,index,event,tip,pol,*,verify_only):
    evidence,plan,obs=lineage.campaign_evidence(ledger,event['campaign_id'])
    if tip is None:
        lineage.initial(evidence,plan,obs,pol['lineage_policy'])
        proposal=None
    else:
        state=lineage.replay(ledger,tip)
        proposal=lineage.proposal(state)
        lineage.apply(state,evidence,plan,obs,proposal)
    record={'schema':lineage.SCHEMA,'parent':tip,'campaign':evidence,
            'policy':lineage.policy(pol['lineage_policy']),'proposal':proposal}
    key=exact_record(ledger,slot(root,index,'lineage'),'lineage',record,verify_only=verify_only)
    return key,lineage.inspect(ledger.path,key)


def final_report(env,events,tip,lineage_state,reason):
    return {'schema':SCHEMA,'status':'stopped','stop_reason':reason,
            'identity_sha256':digest(env),'events':events,'lineage_tip':tip,
            'hypotheses':[] if lineage_state is None else lineage_state['hypotheses'],
            'charged_attempt_trials':sum(e['charged_attempt_trials'] for e in events),
            'max_attempt_trials':env['policy']['max_attempt_trials'],
            'experiments':len(events),'max_experiments':env['policy']['max_experiments'],
            'physical_validation':'not_run','manufacturing_authorized':False,
            'scope':'bounded digital qualification; no measured physical speedup'}


def drive(root,ledger,env,*,max_steps,verify_only):
    pol=env['policy']
    existing,nodes,locks=layout(root,ledger,pol)
    # Once a final seal exists, resume is a read-only evidence replay. Even
    # an absent lineage seal is corruption, not permission to regenerate it.
    verify_only=verify_only or lookup(ledger,root/'final','laboratory') is not None
    events=[]; tip=None; lineage_state=None; new=0; used_nodes=set()
    while True:
        index=len(events)
        nxt=choose(pol,events,lineage_state)
        reason=admission(pol,events,nxt)
        if reason is not None:
            if existing-set(range(index)) or nodes-used_nodes or locks-set(range(index)):
                raise ValueError('unexpected experiments beyond stopping condition')
            if c.canonical(identity(root,ledger.path,pol))!=c.canonical(env):
                raise ValueError('laboratory identity changed')
            report=final_report(env,events,tip,lineage_state,reason)
            key=exact_record(ledger,root/'final','laboratory',report,verify_only=verify_only)
            return report,key
        folder=slot(root,index,'campaign')
        found=evidence(ledger,folder,nxt['plan'],env)
        if found is None:
            if (any(i>index for i in existing) or any(i>=index for i in nodes)
                    or (root/'final').exists()):
                raise ValueError('later laboratory evidence precedes unfinished experiment')
            if verify_only:
                raise ValueError('laboratory is not sealed')
            if max_steps is not None and new>=max_steps:
                # A partially executed slot has unsealed charges. Expose the
                # worst-case reservation separately, never claim zero spend.
                return {'schema':SCHEMA,'status':'paused','experiments':index,
                        'charged_attempt_trials':sum(e['charged_attempt_trials'] for e in events),
                        'unsealed_attempt_reservation':nxt['reservation'] if folder.exists() else 0,
                        'next':nxt,'lineage_tip':tip},None
            if c.canonical(identity(root,ledger.path,pol))!=c.canonical(env):
                raise ValueError('laboratory identity changed before dispatch')
            report,key=recovery.run(nxt['plan'],folder,ledger.path,execute=True,resume=folder.exists())
            new+=1
            found=evidence(ledger,folder,nxt['plan'],env)
            if found is None or found[0]!=key or c.canonical(found[1])!=c.canonical(report):
                raise ValueError('laboratory dispatch evidence mismatch')
            existing.add(index)
        key,report=found
        event=summarize(ledger,folder,nxt,key,report)
        events.append(event)
        if nxt['phase'] in ('root','lineage'):
            tip,lineage_state=attach_lineage(ledger,root,index,event,tip,pol,verify_only=verify_only)
            used_nodes.add(index)
        elif index in nodes:
            raise ValueError('expression experiment cannot be a seed-lineage node')


def run(raw,out,ledger_path,*,resume=False,max_steps=None,verify_only=False):
    if os.name!='posix':
        raise ValueError('laboratory requires POSIX recovery')
    if type(resume) is not bool or type(verify_only) is not bool or (verify_only and not resume):
        raise ValueError('invalid laboratory mode')
    if max_steps is not None:
        if verify_only: raise ValueError('verification cannot dispatch')
        c.integer(max_steps,0,MAX_EXPERIMENTS)
    pol=config(raw)
    root,db=recovery.safe_path(out),recovery.safe_path(ledger_path)
    lock_path=root.with_name('.'+root.name+'.laboratory.lock')
    if (db.is_relative_to(root) or root.is_relative_to(db)
            or db.is_relative_to(lock_path) or lock_path.is_relative_to(db)):
        raise ValueError('laboratory overlaps ledger')
    if db.exists(): recovery.regular(db)
    if resume and not db.is_file():
        raise ValueError('missing laboratory ledger')
    if root.exists() and not resume:
        raise FileExistsError(root)
    if resume and not root.is_dir():
        raise ValueError('missing laboratory root')
    ledger=Ledger(db)
    for row in ledger.list():
        other=Path(row['folder'])
        if root.is_relative_to(other) or lock_path.is_relative_to(other) or db.is_relative_to(other):
            raise ValueError('laboratory overlaps sealed evidence')
        if other.is_relative_to(root) and not resume:
            raise ValueError('new laboratory contains existing evidence')
    root.parent.mkdir(parents=True,exist_ok=True)
    with recovery.lock(lock_path):
        if resume:
            if not root.is_dir():
                raise ValueError('missing laboratory root')
            env=recovery.read(root/'identity.json')
            if c.canonical(env)!=c.canonical(identity(root,db,pol)):
                raise ValueError('laboratory resume identity mismatch')
        else:
            root.mkdir()
            env=identity(root,db,pol)
            recovery.atomic(root/'identity.json',env)
            recovery.sync_dir(root.parent)
        return drive(root,ledger,env,max_steps=max_steps,verify_only=verify_only)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--ledger',type=Path,required=True)
    p.add_argument('--resume',action='store_true')
    p.add_argument('--max-steps',type=int)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--execute',action='store_true')
    mode.add_argument('--verify',action='store_true')
    a=p.parse_args(argv)
    if a.verify and a.max_steps is not None: p.error('verification cannot dispatch')
    report,key=run(json.loads(a.config.read_text()),a.out,a.ledger,
                   resume=a.resume or a.verify,max_steps=a.max_steps,verify_only=a.verify)
    print(json.dumps({'laboratory_id':key,'report':report},indent=2,sort_keys=True))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
