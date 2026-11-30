"""Read-only reconstruction of cone qualification from raw digital artifacts.

Local trusted-writer evidence, not signed tool attestation. Never launches tools.
"""
import json
from pathlib import Path

from host import board, campaign, evolution, foundry, partition, portable, recovery
from host import routed_evolution as routed
from host.ledger import Ledger


def equal(actual, expected):
    if campaign.canonical(actual) != campaign.canonical(expected):
        raise ValueError('co-evolution evidence mismatch')


def artifact(path, expected):
    recovery.regular(path)
    if path.read_bytes() != expected:
        raise ValueError('co-evolution artifact mismatch')


def passed(stage, folder, name, argv=None, marker=None):
    if argv is not None:
        equal(stage.get('argv'), argv)
    if stage['status'] != 'pass':
        return False
    if stage.get('returncode') != 0 or stage.get('log') != name+'.log':
        raise ValueError('missing successful tool execution evidence')
    log = folder/(name+'.log')
    recovery.regular(log)
    if marker is not None and marker not in log.read_bytes():
        raise ValueError('missing tool success marker')
    return True


def sat(stage, folder, name, filename):
    return passed(stage, folder, name, ['yosys','-p',
        'read_verilog -sv '+filename+'; hierarchy -check -top miter; proc; flatten; opt; sat -verify -prove mismatch 0 -show-inputs'],
        b'SAT proof finished - no model found: SUCCESS!')


def composition(proof, folder, base, candidate, residual, placeholder):
    source = partition.composed_miter(base,candidate,residual,placeholder).encode()
    artifact(folder/'composition.sv',source)
    equal(proof['sha256'],routed.sha(source))
    return sat(proof['stage'],folder,'composition','composition.sv')


def evaluate(row, folder, core, candidate, p, seeds, rows, common, ident, *, kernel_factory=routed.kernel):
    src = {**common,'kernel.sv':kernel_factory(candidate).encode()}
    tb = routed.fixture(core,rows,ident,p['board'])
    verify = folder/'verify'
    equal(row['source_sha256'],{n:routed.sha(d) for n,d in src.items()})
    equal(row['fixture_sha256'],routed.sha(tb))
    for n,d in {**src,'tb_board_uart.sv':tb}.items():
        artifact(verify/n,d)
    stages = row['stages']
    rtl = [n for n in src if n.endswith('.sv')]
    compiled = passed(stages['compile'],verify,'compile',
                      ['iverilog','-g2012','-s','tb_board_uart','-o','sim',*rtl,'tb_board_uart.sv'])
    simulated = compiled and passed(stages['simulate'],verify,'simulate',['vvp','sim'],b'PASS expression UART')
    if not compiled and stages['simulate']['status'] != 'not_run':
        raise ValueError('simulation without compilation')
    trials = row['trials']
    equal([r['seed'] for r in trials],list(seeds) if simulated else [])
    equal(sorted(x.name for x in folder.iterdir()),sorted(['verify',*[str(t['seed']) for t in trials]]))
    metrics = []
    first = None
    for seed,trial in zip(seeds,trials):
        route = folder/str(seed)
        equal(json.loads((route/'report.json').read_bytes()),trial)
        equal(sorted(trial['stages']),['map','pack','route'])
        equal(trial['qualified'],all(s['status']=='pass' for s in trial['stages'].values()))
        m = portable.validate_trial(trial,route,p['board'],routed.TARGET,seed,src)
        if m is not None:
            for name in ('map','route','pack'):
                st=trial['stages'][name]
                if name=='map' and st.get('method')=='reuse':
                    if first is None or st.get('origin_seed')!=first['seed'] or trial['mapped_sha256']!=first['mapped_sha256']:
                        raise ValueError('invalid mapping reuse lineage')
                elif not passed(st,route,name):
                    raise ValueError('missing qualified routing stage')
        if first is None and trial['stages']['map']['status']=='pass':
            first=trial
        metrics.append(m)
    expected = simulated and len(metrics)==len(seeds) and all(m is not None for m in metrics)
    summary = None
    if expected:
        resources={}
        for key in metrics[0]['native_resources']:
            caps={m['native_resources'][key]['available'] for m in metrics}
            if len(caps)!=1:
                raise ValueError('inconsistent native capacity')
            resources[key]={'available':caps.pop(),'used':max(m['native_resources'][key]['used'] for m in metrics)}
        summary={'resources':resources,'min_fmax_mhz':min(m['fmax_mhz'] for m in metrics)}
    equal(row['qualified'],expected)
    equal(row['measurement'],summary)
    return expected


def parent_evidence(report, folder, raw):
    from host import coevolution as co
    p,base=partition.config(raw)
    binding,_,core,residual,hole,incumbent=co.contract(raw)
    train=routed.vectors(base,p['training_vector_seed'])
    hold=routed.vectors(base,p['holdout_vector_seed'],[v['packed'] for v in train])
    equal(report['training_vectors'],train)
    equal(report['holdout_vectors'],hold)
    proof=report['composition']
    equal(proof['cut_input_order'],binding['lanes'])
    equal(proof['placeholder'],hole)
    if not composition(proof,folder,base,incumbent,residual,hole):
        raise ValueError('parent composition proof failed')
    common,ident=routed.common_sources(core,p['board'])
    rows=co.projected(base,core,train+hold)
    equal(report['projected_rtl_vectors'],len(rows))
    if not evaluate(report['qualification'],folder/'fpga',core,incumbent,p,p['seeds'],rows,common,ident):
        raise ValueError('parent FPGA qualification failed')


def deployment(binding, selected, report):
    if selected is None:
        return None
    seed=report['policy']['holdout_seeds'][0]
    trial=report['holdout'][selected]['trials'][0]
    _,_,_,_,_,image=board.board_parameters(binding['board'])
    return {'binding_sha256':report['binding_sha256'],'candidate':selected,
            'board':binding['board'],'cut':binding['cut'],'lanes':binding['lanes'],
            'width':binding['width'],'residual':binding['residual'],
            'identity':report['identities'][selected],'seed':seed,
            'image':f'{selected}/holdout/{seed}/{image}',
            'bitstream_sha256':trial['bitstream_sha256'],
            'modeled_batch_ns':report['modeled_batch_ns']}


def verify_report(raw, settings, folder, report, parent_key):
    from host import coevolution as co
    binding,base,core,residual,hole,incumbent=co.contract(raw)
    p=binding['partition_config']
    q,bound=co.policy(settings,p)
    candidates,lineage,attempts=co.candidate_bank(core,incumbent,q)
    baseline=binding['incumbent']
    train,hold=co.corpora(base,core,p,q)
    for k,v in dict(schema=co.SCHEMA,parent=parent_key,binding=binding,
                    binding_sha256=co.digest(binding),policy=q,baseline=baseline,
                    candidate_ids=list(candidates),candidate_ir={k:co.asdict(v) for k,v in candidates.items()},
                    lineage=lineage,search_attempts=attempts,training_vectors=train,
                    holdout_vectors=hold,route_trials_bound=bound,
                    modeled_batch_ns=binding['placement']['estimated_batch_ns'],
                    physical_validation='not_run',manufacturing_authorized=False).items():
        equal(report[k],v)
    equal(report['sources'],campaign.source_manifest())
    equal(report['toolchain'],recovery.tool_identity(True))
    equal(report['sources_unchanged'],True)
    training,holdout,proofs=report['training'],report['holdout'],report['proofs']
    equal(set_as_list(training),set_as_list(candidates))
    equal(set_as_list(proofs),set_as_list(candidates))
    equal(set_as_list(report['identities']),set_as_list(candidates))
    equal(sorted(x.name for x in folder.iterdir()),sorted(['report.json','frozen.json',*candidates]))
    for key,candidate in candidates.items():
        co.check_interface(core,candidate)
        path=folder/key
        proof=proofs[key]['cone']
        miter=foundry.miter(core,candidate).encode()
        hdl=candidate.verilog().encode()
        artifact(path/'equivalence/miter.sv',miter)
        artifact(path/'equivalence/generated_circuit.sv',hdl)
        equal(proof['miter_sha256'],routed.sha(miter))
        equal(proof['core_sha256'],routed.sha(hdl))
        equivalent=sat(proof['stage'],path/'equivalence','equivalence','miter.sv')
        composed=composition(proofs[key]['composition'],path,base,candidate,residual,hole)
        common,ident=routed.common_sources(core if key==baseline else candidate,p['board'])
        equal(report['identities'][key],ident)
        partition.verify_software(base,candidate,residual,hole,train)
        if equivalent and composed:
            evaluate(training[key],path/'training',core,candidate,p,q['training_seeds'],
                     co.projected(base,core,train),common,ident)
        else:
            equal(training[key],{'qualified':False,'measurement':None,'trials':[]})
    front,choice=routed.select(training,baseline)
    if choice is not None and not all(co.within(training[k],p) for k in (baseline,choice)):
        choice=None
    equal(report['training_front'],front)
    equal(report['training_choice'],choice)
    equal(json.loads((folder/'frozen.json').read_bytes()),{'front':front,'choice':choice,'baseline':baseline})
    equal(set_as_list(holdout),sorted(set() if choice is None else {baseline,choice}))
    for key in holdout:
        candidate=candidates[key]
        partition.verify_software(base,candidate,residual,hole,hold)
        common,ident=routed.common_sources(core if key==baseline else candidate,p['board'])
        evaluate(holdout[key],folder/key/'holdout',core,candidate,p,q['holdout_seeds'],
                 co.projected(base,core,hold),common,ident)
    for key in candidates:
        expected={'equivalence'}
        if 'stages' in training[key]: expected.add('training')
        if key in holdout: expected.add('holdout')
        equal(sorted(x.name for x in (folder/key).iterdir() if x.is_dir()),sorted(expected))
    ready=choice is not None and all(co.within(r,p) for r in holdout.values())
    promoted=choice if ready and choice!=baseline and routed.dominates(holdout[choice],holdout[baseline]) else None
    equal(report['promoted'],promoted)
    equal(report['verdict'],'confirmed_improvement' if promoted else 'no_confirmed_improvement' if ready else 'qualification_failed')
    observed=sum(len(r['trials']) for r in [*training.values(),*holdout.values()])
    if observed>bound:
        raise ValueError('co-evolution route bound exceeded')
    equal(report['route_trials_observed'],observed)
    equal(report['deployment'],deployment(binding,promoted,report))
    return ready


def set_as_list(obj):
    return sorted(obj)


def sealed(ledger_path,key):
    from host import coevolution as co
    recovery.regular(Path(ledger_path))
    ledger=Ledger(ledger_path)
    records=[r for r in ledger.list() if r['id']==key and r['kind'] in ('coevolution','campaign')]
    if len(records)!=1 or not ledger.verify(key):
        raise ValueError('missing or damaged co-evolution seal')
    folder=Path(records[0]['folder'])
    report=json.loads((folder/'report.json').read_bytes())
    if records[0]['kind']=='campaign':
        plan=recovery.read(folder/'plan.json')
        jobs,_=campaign.normalize(plan)
        if (len(jobs)!=1 or jobs[0]['kind']!='coevolution'
                or report['execute'] is not True or not campaign.verify(ledger_path,key)):
            raise ValueError('not a verified co-evolution campaign')
        row=report['jobs'][0]
        if row['status']!='pass' or row['kind']!='coevolution':
            raise ValueError('co-evolution campaign failed')
        path=recovery.safe_path(folder/row['report'])
        if not path.is_relative_to(folder):
            raise ValueError('invalid replacement report path')
        folder=path.parent
        report=recovery.read(path)
    raw=report['binding']['partition_config']
    _,status=co.sealed_parent(ledger,report['parent'],raw)
    if status!='pass':
        raise ValueError('replacement parent failed')
    verify_report(raw,report['policy'],folder,report,report['parent'])
    return report,folder
