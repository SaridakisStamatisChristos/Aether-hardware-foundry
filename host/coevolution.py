"""Opt-in, one-round cone co-evolution. Standalone qualification; no flashing."""
from dataclasses import asdict
import hashlib
import json
import random
from pathlib import Path

from host import board, campaign, evolution, foundry, partition, recovery, routed_evolution as routed
from host import coevolution_replay as replay
from host.ir import optimize, validate
from host.ledger import Ledger
from host.physical_explore import validate_execution
from pico.kernel_client import KernelClient

SCHEMA = 'aether-cone-coevolution/1'


def digest(obj):
    return hashlib.sha256(campaign.canonical(obj)).hexdigest()


def contract(raw):
    p, base = partition.config(raw)
    placement = partition.plan(raw)['choice']
    core, residual, placeholder = partition.parts(base, placement['cut'])
    if core is None:
        raise ValueError('software partition has no hardware cone')
    incumbent = optimize(core)
    binding = dict(workload=evolution.signature(base), width=base.width,
                   cut=placement['cut'], cone=evolution.signature(core),
                   incumbent=evolution.signature(incumbent),
                   lanes=list(core.inputs), original_inputs=list(base.inputs),
                   residual=evolution.signature(residual), placeholder=placeholder,
                   board=p['board'], partition_config=p, placement=placement)
    return binding, base, core, residual, placeholder, incumbent


def policy(raw, p):
    campaign.fields(raw, ('training_seeds', 'holdout_seeds', 'candidate_cap',
                          'route_budget', 'search_seed', 'search_budget',
                          'vector_seed', 'holdout_vector_seed'))
    q = json.loads(campaign.canonical(raw))
    for k in ('search_seed', 'vector_seed', 'holdout_vector_seed'):
        campaign.integer(q[k], 0, 2**32-1)
    campaign.integer(q['candidate_cap'], 2, 8)
    campaign.integer(q['search_budget'], 1, 128)
    campaign.integer(q['route_budget'], 1, 128)
    for k in ('training_seeds', 'holdout_seeds'):
        q[k] = list(validate_execution(q[k], p['timeout'], 1))
    if (set(q['training_seeds']) & set(q['holdout_seeds'])
            or set(p['seeds']) & set(q['holdout_seeds'])):
        raise ValueError('holdout routing seeds overlap prior evidence')
    if (q['vector_seed'] == q['holdout_vector_seed']
            or q['holdout_vector_seed'] in (p['training_vector_seed'], p['holdout_vector_seed'])):
        raise ValueError('holdout vector seeds overlap prior evidence')
    bound = q['candidate_cap'] * len(q['training_seeds']) + 2 * len(q['holdout_seeds'])
    if bound > q['route_budget']:
        raise ValueError('co-evolution route reservation exceeded')
    return q, bound


def candidate_bank(core, incumbent, q):
    """Bounded typed DAG mutation, no expression string round-trip."""
    rng = random.Random(q['search_seed'])
    baseline = evolution.signature(incumbent)
    entries = {baseline: incumbent}
    lineage = {baseline: {'parent': None, 'rule': 'incumbent'}}
    frontier = [baseline]
    attempts = 0
    while frontier and attempts < q['search_budget']:
        parent = frontier.pop(0)
        moves = list(evolution.extended_recipes(entries[parent]))
        rng.shuffle(moves)
        for site, rule, recipe in moves:
            if attempts >= q['search_budget']:
                break
            attempts += 1
            try:
                child = evolution.mutate(entries[parent], site, recipe)
            except ValueError:
                continue
            validate(child)
            foundry.differential(core, child, seed=q['search_seed'], samples=128)
            key = evolution.signature(child)
            if key not in entries:
                entries[key] = child
                lineage[key] = {'parent': parent, 'rule': rule}
                frontier.append(key)
    keys = sorted((k for k in entries if k != baseline),
                  key=lambda k: (evolution.cost(entries[k]), k))
    selected = [baseline]
    rules = set()
    for key in keys:
        rule = lineage[key]['rule']
        if rule not in rules and len(selected) < q['candidate_cap']:
            selected.append(key)
            rules.add(rule)
    for key in keys:
        if key not in selected and len(selected) < q['candidate_cap']:
            selected.append(key)
    return {k: entries[k] for k in selected}, lineage, attempts


def check_interface(core, candidate):
    validate(candidate)
    if (candidate.width, candidate.inputs) != (core.width, core.inputs):
        raise ValueError('replacement cone interface mismatch')


def projected(base, core, rows):
    result = {}
    for row in rows:
        values = {n: (row['packed'] >> (i*base.width)) & base.mask
                  for i, n in enumerate(base.inputs)}
        packed = partition.pack(core, values)
        result[packed] = {'packed': packed,
                          'expected': core.evaluate({n: values[n] for n in core.inputs})}
    return list(result.values())


def corpora(base, core, p, q):
    old_train = routed.vectors(base, p['training_vector_seed'])
    old_hold = routed.vectors(base, p['holdout_vector_seed'], [v['packed'] for v in old_train])
    excluded = {v['packed'] for v in old_train + old_hold}
    train = routed.vectors(base, q['vector_seed'], excluded)
    excluded.update(v['packed'] for v in train)
    # Independence must hold on the actual packed cone, not only full workload.
    used = {v['packed'] for v in projected(base, core, old_train + old_hold + train)}
    hold = [v for v in routed.vectors(base, q['holdout_vector_seed'], excluded)
            if projected(base, core, [v])[0]['packed'] not in used]
    if not train or not hold:
        raise ValueError('no independent cone vector holdout')
    return train, hold


def sealed_parent(ledger, key, raw):
    matches = [r for r in ledger.list() if r['id'] == key and r['kind'] in ('partition','campaign')]
    if len(matches) != 1 or not ledger.verify(key):
        raise ValueError('missing or invalid sealed partition')
    folder = Path(matches[0]['folder'])
    report = json.loads((folder/'report.json').read_bytes())
    if matches[0]['kind']=='campaign':
        plan=recovery.read(folder/'plan.json')
        jobs,_=campaign.normalize(plan)
        if (len(jobs)!=1 or jobs[0]['kind']!='partition'
                or campaign.canonical(jobs[0]['params'])!=campaign.canonical(raw)
                or report['execute'] is not True or len(report['jobs'])!=1):
            raise ValueError('parent must be an exact single-partition campaign')
        row=report['jobs'][0]
        if (row['kind']!='partition' or row['id']!=jobs[0]['id']
                or row['status'] not in ('pass','fail') or not campaign.verify(ledger.path,key)):
            raise ValueError('invalid sealed partition campaign')
        detail=recovery.safe_path(folder/row['report'])
        if not detail.is_relative_to(folder) or recovery.file_digest(detail)!=row['report_sha256']:
            raise ValueError('parent report identity mismatch')
        folder=detail.parent
        report=recovery.read(detail)
        if report['status']!=row['status']:
            raise ValueError('parent campaign status mismatch')
    p, _ = partition.config(raw)
    job = {'params': p, 'routing_trials_bound': len(p['seeds']) if partition.plan(p)['choice']['cut'] is not None else 0}
    status = campaign.qualification_status('partition', report, folder, True, job=job)
    if report['sources'] != campaign.source_manifest() or campaign.canonical(report['toolchain']) != campaign.canonical(recovery.tool_identity(True)):
        raise ValueError('stale parent source or tool identity')
    if status == 'pass' and report['choice']['cut'] is not None:
        replay.parent_evidence(report, folder, raw)
    return report, status


def composition(base, core, residual, placeholder, folder, timeout):
    proof = partition.composed_miter(base, core, residual, placeholder).encode()
    file = folder/'composition.sv'
    file.write_bytes(proof)
    stage = board.stage(folder, 'composition', ['yosys', '-p',
        'read_verilog -sv composition.sv; hierarchy -check -top miter; proc; flatten; opt; sat -verify -prove mismatch 0 -show-inputs'], timeout)
    if file.read_bytes() != proof:
        raise ValueError('composition proof changed')
    return {'stage': stage, 'sha256': routed.sha(proof)}


def within(row, p):
    if not row['qualified']:
        return False
    logic = 'ICESTORM_LC' if p['board'] == board.ICE_BOARD else 'LUT4'
    return row['measurement']['resources'][logic]['used'] <= p['max_logic_cells']


def run(raw, settings, out, ledger_path, parent_key, *, seal=True):
    """Actual digital execution only. Parent must already be sealed and qualified."""
    root, db = recovery.safe_path(out), recovery.safe_path(ledger_path)
    if root.is_relative_to(db) or db.is_relative_to(root):
        raise ValueError('ledger overlaps experiment')
    recovery.regular(db)
    ledger = Ledger(db)
    for record in ledger.list():
        other = Path(record['folder'])
        if root.is_relative_to(other) or other.is_relative_to(root):
            raise ValueError('experiment overlaps sealed evidence')
    parent, status = sealed_parent(ledger, parent_key, raw)
    p, _ = partition.config(raw)
    q, bound = policy(settings, p)
    if status != 'pass' or parent['choice']['cut'] is None:
        return {'schema': SCHEMA, 'verdict': 'not_admitted', 'parent': parent_key,
                'route_trials_observed': 0, 'route_trials_bound': bound}
    binding, base, core, residual, placeholder, incumbent = contract(raw)
    train, hold = corpora(base, core, p, q)
    candidates, lineage, attempts = candidate_bank(core, incumbent, q)
    baseline = binding['incumbent']
    root.mkdir(parents=True, exist_ok=False)
    sources, toolchain = campaign.source_manifest(), recovery.tool_identity(True)
    training, holdout, proofs, identities = {}, {}, {}, {}
    for key, candidate in candidates.items():
        check_interface(core, candidate)
        folder = root/key
        folder.mkdir()
        # Baseline uses exactly the incumbent's original wrapper. Replacements
        # use the same protocol/template but identify their own implementation.
        common, identity = routed.common_sources(core if key == baseline else candidate, p['board'])
        identities[key] = identity
        proof = routed.verify_core(core, candidate, folder/'equivalence', True, p['timeout'])
        composed = composition(base, candidate, residual, placeholder, folder, p['timeout'])
        proofs[key] = {'cone': proof, 'composition': composed}
        partition.verify_software(base, candidate, residual, placeholder, train)
        if proof['stage']['status'] == composed['stage']['status'] == 'pass':
            training[key] = routed.evaluate(core, candidate, folder/'training', p,
                q['training_seeds'], projected(base, core, train), common, identity, True)
        else:
            training[key] = {'qualified': False, 'measurement': None, 'trials': []}
    # Freeze choice before any holdout route; no fallback to another candidate.
    front, choice = routed.select(training, baseline)
    if choice is not None and not all(within(r, p) for r in (training[baseline], training[choice])):
        choice = None
    campaign.write_json(root/'frozen.json', {'front': front, 'choice': choice, 'baseline': baseline})
    if choice is not None:
        for key in dict.fromkeys((baseline, choice)):
            candidate = candidates[key]
            partition.verify_software(base, candidate, residual, placeholder, hold)
            common, identity = routed.common_sources(core if key == baseline else candidate, p['board'])
            holdout[key] = routed.evaluate(core, candidate, root/key/'holdout', p,
                q['holdout_seeds'], projected(base, core, hold), common, identity, True)
    ready = choice is not None and all(within(r, p) for r in holdout.values())
    unchanged = sources == campaign.source_manifest() and campaign.canonical(toolchain) == campaign.canonical(recovery.tool_identity(True))
    if not ledger.verify(parent_key):
        raise ValueError('parent evidence changed')
    observed = sum(len(r['trials']) for r in [*training.values(), *holdout.values()])
    if observed > bound:
        raise ValueError('co-evolution route bound exceeded')
    ready = ready and unchanged
    promoted = choice if ready and choice != baseline and routed.dominates(holdout[choice], holdout[baseline]) else None
    report = {'schema': SCHEMA, 'parent': parent_key, 'binding': binding,
              'binding_sha256': digest(binding), 'policy': q, 'baseline': baseline,
              'candidate_ids': list(candidates), 'candidate_ir': {k: asdict(v) for k,v in candidates.items()},
              'lineage': lineage, 'search_attempts': attempts, 'proofs': proofs,
              'training_vectors': train, 'holdout_vectors': hold, 'training': training,
              'training_front': front, 'training_choice': choice, 'holdout': holdout,
              'identities': identities, 'promoted': promoted,
              'verdict': 'confirmed_improvement' if promoted else 'no_confirmed_improvement' if ready else 'qualification_failed',
              'route_trials_bound': bound, 'route_trials_observed': observed,
              'modeled_batch_ns': binding['placement']['estimated_batch_ns'],
              'sources': sources, 'toolchain': toolchain, 'sources_unchanged': unchanged,
              'physical_validation': 'not_run', 'manufacturing_authorized': False}
    report['deployment'] = replay.deployment(binding, promoted, report)
    campaign.write_json(root/'report.json', report)
    replay.verify_report(raw, settings, root, report, parent_key)
    if seal:
        key = ledger.record('coevolution', root)
        if not ledger.verify(key):
            raise ValueError('replacement seal failed')
    return report


class Session:
    """Read-only sealed replacement binding; no automatic board programming."""
    def __init__(self, ledger_path, key, call):
        report, folder = replay.sealed(ledger_path, key)
        plan = report['deployment']
        if plan is None:
            raise ValueError('no confirmed replacement')
        if routed.sha((folder/plan['image']).read_bytes()) != plan['bitstream_sha256']:
            raise ValueError('replacement bitstream mismatch')
        raw = report['binding']['partition_config']
        _, self.base, self.core, self.residual, self.placeholder, _ = contract(raw)
        self.client = KernelClient(call, plan['identity'], len(self.core.inputs)*self.base.width,
                                   self.base.width, False)

    def run(self, values):
        return partition.execute_split(self.base, self.core, self.residual, self.placeholder,
                                       values, self.client.run)
