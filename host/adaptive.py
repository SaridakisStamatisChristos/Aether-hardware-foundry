"""Generate deterministic, budgeted follow-up experiments from a sealed campaign."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from host import board, campaign
from host.ledger import Ledger
from host.physical_explore import validate_execution

SCHEMA = 'aether-adaptive/1'
DEFAULT_POOL = (7,101,43,211,313,509)


def load_json(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parent(ledger_path,key):
    if not campaign.verify(ledger_path,key):
        raise ValueError('parent campaign integrity failed')
    row=next(r for r in Ledger(ledger_path).list() if r['id']==key)
    root=Path(row['folder'])
    report=load_json(root/'report.json')
    plan=load_json(root/'plan.json')
    sources=load_json(root/'sources.json')
    jobs,total=campaign.normalize(plan)
    if (report.get('schema')!=campaign.SCHEMA or report.get('execute') is not True
            or report.get('status') not in ('pass','fail')
            or report.get('sources_unchanged') is not True
            or report.get('physical_validation')!='not_run'
            or report.get('manufacturing_authorized') is not False
            or report.get('plan_sha256')!=digest(root/'plan.json')
            or report.get('source_manifest_sha256')!=digest(root/'sources.json')
            or report.get('routing_trials_bound')!=total
            or report.get('limits')!=plan['limits']):
        raise ValueError('parent is not an executed consistent campaign')
    current=campaign.source_manifest()
    # Additional files are allowed; all previously recorded sources must match.
    if not isinstance(sources,dict) or not sources or any(current.get(n)!=h for n,h in sources.items()):
        raise ValueError('parent sources differ from current checkout')
    observed=report['jobs']
    if [(r['id'],r['kind']) for r in observed]!=[(j['id'],j['kind']) for j in jobs]:
        raise ValueError('parent job identity mismatch')
    if any(r['status'] not in ('pass','fail','error','blocked') for r in observed):
        raise ValueError('invalid executed job status')
    if (report['status']=='pass')!=all(r['status']=='pass' for r in observed):
        raise ValueError('inconsistent parent status')
    if 'recovery' in report or (root/'checkpoint.json').exists():
        from host import recovery
        recovery.sealed_journal(root,plan,report,Path(ledger_path).resolve())
    return root,plan,jobs,observed


def margin(achieved,clock):
    if any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 for x in (achieved,clock)) or achieved<clock:
        raise ValueError('invalid qualified timing evidence')
    return achieved/clock-1


def assessment(job,r):
    p=job['params']; kind=job['kind']
    if r.get('schema')!=1 or r.get('seeds')!=p['seeds']:
        raise ValueError('parent report seed/schema mismatch')
    if kind=='portable':
        if r.get('target')!=p['target'] or r.get('all_requested_qualified') is not True:
            raise ValueError('inconsistent portability evidence')
        rows=r['boards']
        if [b['board'] for b in rows]!=p['boards'] or any(b['qualified'] is not True for b in rows):
            raise ValueError('inconsistent board qualification')
        margins=[]
        for b in rows:
            _,device,family,clock,_,_=board.board_parameters(b['board'])
            if (b['device'],b['family'],b['clock_mhz'])!=(device,family,clock):
                raise ValueError('board timing identity mismatch')
            margins.append(margin(b['measurement']['min_fmax_mhz'],clock))
        return min(margins),0
    choice='area_choice' if kind=='discovery' else 'choice'
    if (r.get('comparison_ready') is not True or r.get('device')!=board.DEVICE
            or r.get('clock_mhz')!=board.FREQUENCY):
        raise ValueError('inconsistent comparison evidence')
    rows=r['candidates']; names=[x['name'] for x in rows]
    front=r['qualified_pareto']
    if (not rows or len(set(names))!=len(names) or any(x['qualified'] is not True for x in rows)
            or not front or len(set(front))!=len(front) or not set(front)<=set(names)
            or r.get(choice) not in front):
        raise ValueError('invalid qualified candidate set')
    return min(margin(x['measurement']['min_fmax_mhz'],board.FREQUENCY) for x in rows),len(front)


def derive(ledger_path,key,*,budget=16,pool=DEFAULT_POOL):
    budget=campaign.integer(budget,1,128)
    pool=validate_execution(pool,600,1)
    root,prior,jobs,observed=parent(ledger_path,key)
    limits={**prior['limits'],'max_trials':budget}
    candidates=[]; decisions=[]
    for j,row in zip(jobs,observed,strict=True):
        ident,kind=j['id'],j['kind']
        entry={'source_job':ident,'kind':kind,'source_status':row['status']}
        decisions.append(entry)
        if row['status']!='pass':
            entry.update(decision='skip',reason='failed_or_blocked_parent_requires_review')
            continue
        if kind not in campaign.LINEAGE_KINDS:
            entry.update(decision='skip',reason='requirements_export_has_no_routing_trials' if kind=='handoff'
                         else 'expression_experiment_has_own_confirmation_protocol')
            continue
        expected=ident+'/report.json'
        # Recovery uses immutable, numbered attempt directories. The parent
        # ledger seal and checkpoint bind the selected attempt to this job.
        if (root/'checkpoint.json').is_file():
            from host import recovery
            journal=recovery.load(root)
            checkpoint_entry=next(e for e in journal['jobs'] if e['id']==ident)
            if checkpoint_entry['state']!='pass' or campaign.canonical(checkpoint_entry['result'])!=campaign.canonical(row):
                raise ValueError('parent recovery result mismatch')
            number=campaign.integer(checkpoint_entry['attempts'][-1]['number'],1,recovery.MAX_ATTEMPTS)
            if checkpoint_entry['attempts'][-1]['state']!='completed':
                raise ValueError('parent recovery attempt incomplete')
            expected=f'attempts/{ident}/{number}/{ident}/report.json'
        if row.get('report')!=expected or row.get('report_sha256')!=digest(root/expected):
            raise ValueError('parent report identity mismatch')
        r=load_json(root/expected)
        headroom,frontier_size=assessment(j,r)
        seed=next((s for s in pool if s not in j['params']['seeds']),None)
        entry.update(minimum_timing_margin=headroom,qualified_frontier_size=frontier_size)
        if seed is None:
            entry.update(decision='skip',reason='seed_pool_exhausted')
            continue
        # Same workload, candidate bank and corpus; only the routing seed changes.
        proposed={'id':'follow-'+str(len(candidates)+1).zfill(2),'kind':kind,
                  'params':{**j['params'],'seeds':[seed]}}
        # Preflight without the requested budget to measure full cost.
        _,cost=campaign.normalize({'schema':campaign.SCHEMA,'limits':{**limits,'max_trials':128},'jobs':[proposed]})
        entry.update(proposed_seed=seed,routing_trials=cost)
        candidates.append((headroom,-frontier_size,ident,proposed,entry))
    chosen=[]; spent=0
    for _,_,_,job,entry in sorted(candidates,key=lambda x:x[:3]):
        cost=entry['routing_trials']
        if spent+cost>budget:
            entry.update(decision='skip',reason='insufficient_remaining_budget')
        else:
            chosen.append(job); spent+=cost
            entry.update(decision='schedule',reason='independent_seed_confirmation',followup_job=job['id'])
    plan={'schema':campaign.SCHEMA,'limits':limits,'jobs':chosen} if chosen else None
    if plan is not None and campaign.normalize(plan)[1]!=spent:
        raise ValueError('follow-up budget mismatch')
    if not campaign.verify(ledger_path,key):
        raise ValueError('parent changed during planning')
    return {'schema':SCHEMA,'parent_campaign_id':key,'parent_report_sha256':digest(root/'report.json'),
            'budget':budget,'seed_pool':list(pool),'routing_trials_bound':spent,'decisions':decisions,
            'status':'planned' if plan else 'exhausted','plan':plan,
            'policy':'lowest normalized routed clock margin, larger Pareto frontier, source job ID; no failed-job retry',
            'physical_validation':'not_run','manufacturing_authorized':False}


def generate(ledger_path,key,out,*,budget=16,pool=DEFAULT_POOL):
    out=Path(out)
    proposal=derive(ledger_path,key,budget=budget,pool=pool)
    resolved=out.resolve()
    for row in Ledger(ledger_path).list():
        folder=Path(row['folder']).resolve()
        if resolved.is_relative_to(folder) or folder.is_relative_to(resolved):
            raise ValueError('output overlaps sealed experiment')
    if Path(ledger_path).resolve().is_relative_to(resolved):
        raise ValueError('output contains ledger')
    out.mkdir(parents=True,exist_ok=False)
    campaign.write_json(out/'proposal.json',proposal)
    if proposal['plan'] is not None:
        campaign.write_json(out/'plan.json',proposal['plan'])
    return proposal


def check(ledger_path,out):
    out=Path(out)
    proposal=load_json(out/'proposal.json')
    current=derive(ledger_path,proposal['parent_campaign_id'],budget=proposal['budget'],pool=proposal['seed_pool'])
    if campaign.canonical(proposal)!=campaign.canonical(current):
        return False
    if current['plan'] is None:
        return not (out/'plan.json').exists()
    return campaign.canonical(load_json(out/'plan.json'))==campaign.canonical(current['plan'])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ledger',type=Path,required=True)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--parent')
    mode.add_argument('--check',type=Path)
    p.add_argument('--out',type=Path)
    p.add_argument('--budget',type=int,default=16)
    p.add_argument('--pool',type=int,nargs='+',default=DEFAULT_POOL)
    a=p.parse_args(argv)
    if a.check is not None:
        if a.out is not None: p.error('--check cannot generate output')
        ok=check(a.ledger,a.check)
        print(json.dumps({'proposal_verified':ok}))
        return int(not ok)
    if a.out is None: p.error('--parent requires --out')
    print(json.dumps(generate(a.ledger,a.parent,a.out,budget=a.budget,pool=a.pool),indent=2,sort_keys=True))
    return 0


if __name__=='__main__': raise SystemExit(main())
