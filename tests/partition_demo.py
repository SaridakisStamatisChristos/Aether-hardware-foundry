"""Real FPGA qualification of a modeled mixed partition; no physical speedup claim."""
import json
from pathlib import Path
from host import partition as p
from host.ledger import Ledger


def main():
    root=Path('build/partition-demo').resolve()
    root.mkdir(exist_ok=False)
    raw=json.loads(Path('examples/partition.json').read_text())
    report,key=p.build(raw,root/'experiment',root/'ledger.db',execute=True)
    assert Ledger(root/'ledger.db').verify(key)
    assert report['status']=='pass' and report['deployment_choice']['mode']=='mixed'
    assert report['composition']['stage']['status']=='pass'
    assert report['qualification']['qualified']
    assert report['route_trials_observed']==report['route_trials_bound']==2
    assert report['software_vectors']==48
    _,base=p.config(raw)
    core,_,_=p.parts(base,report['choice']['cut'])
    from host import routed_evolution as routed
    _,identity=routed.common_sources(core,raw['board'])
    # Protocol-level loopback through real client packing and CPU residual.
    def call(op,a=0,b=0):
        if op==0: return identity
        assert op==48 and b==0
        return core.evaluate({n:(a>>(i*core.width))&core.mask for i,n in enumerate(core.inputs)})
    client=p.Session(raw,report['choice']['cut'],call)
    for row in report['training_vectors']+report['holdout_vectors']:
        vals={n:(row['packed']>>(i*base.width))&base.mask for i,n in enumerate(base.inputs)}
        assert client.run(vals)==row['expected']
    cheap={**raw,'software_ns':dict.fromkeys(p.OPS,10)}
    assert p.plan(cheap)['choice']['mode']=='software'
    print(json.dumps({'experiment_id':key,'mode':report['choice']['mode'],
        'model_baseline_ns':report['baseline']['estimated_batch_ns'],
        'model_partition_ns':report['choice']['estimated_batch_ns'],
        'route_trials':report['route_trials_observed'],
        'measurement':report['qualification']['measurement'],
        'composition_sat':True,'software_loopback_vectors':report['software_vectors'],
        'cheap_software_control':'software','physical_validation':'not_run'}))


if __name__=='__main__':
    main()
