"""Route typed evolutionary expression circuits on a common UART board contract.

Training selects; independent routing seeds confirm or reject. No physical
measurement, programming, or unrestricted HLS is implied.
"""
import argparse
import hashlib
import json
from pathlib import Path
import random
from types import SimpleNamespace

from host import board, campaign, deploy, evolution, foundry, portable, recovery
from host.ledger import Ledger
from host.physical_explore import validate_execution

SCHEMA='aether-routed-evolution/1'
TARGET='expression-evolution'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def config(raw):
    campaign.fields(raw,('expression','width','board','training_seeds','holdout_seeds',
                         'candidate_cap','route_budget','search_seed','search_budget',
                         'generations','population','timeout','vector_seed','holdout_vector_seed'))
    p=dict(raw)
    campaign.integer(p['width'],1,32)
    campaign.integer(p['candidate_cap'],2,8)
    campaign.integer(p['route_budget'],1,128)
    campaign.integer(p['search_seed'],0,2**32-1)
    campaign.integer(p['search_budget'],1,128)
    campaign.integer(p['generations'],1,8)
    campaign.integer(p['population'],1,8)
    for name in ('vector_seed','holdout_vector_seed'):
        campaign.integer(p[name],0,2**32-1)
    if p['vector_seed']==p['holdout_vector_seed']:
        raise ValueError('simulation seed pools must differ')
    board.board_parameters(p['board'])
    p['training_seeds']=list(validate_execution(p['training_seeds'],p['timeout'],1))
    p['holdout_seeds']=list(validate_execution(p['holdout_seeds'],p['timeout'],1))
    if set(p['training_seeds'])&set(p['holdout_seeds']):
        raise ValueError('training and holdout routing seeds overlap')
    base=evolution.validate(evolution.compile_expression(p['expression'],p['width']))
    if not 1<=len(base.inputs)*base.width<=32:
        raise ValueError('expression requires 1..32 packed input bits')
    bound=p['candidate_cap']*len(p['training_seeds'])+2*len(p['holdout_seeds'])
    if bound>p['route_budget']:
        raise ValueError('routing trial budget exceeded')
    return p,bound


def bank(p):
    base,entries,search=evolution.search(p['expression'],p['width'],seed=p['search_seed'],
        generations=p['generations'],population=p['population'],budget=p['search_budget'],
        samples=64,extended=True)
    raw=evolution.signature(base)
    rows=sorted((r for _,r in entries.values()),key=lambda r:(r['cost'],r['id']))
    chosen={raw:base}
    hdl={sha(base.verilog().encode())}
    def add(row):
        if len(chosen)>=p['candidate_cap']:
            return
        key=row['id']; circ=entries[key][0]
        fingerprint=sha(circ.verilog().encode())
        if key not in chosen and fingerprint not in hdl:
            chosen[key]=circ; hdl.add(fingerprint)
    add(next(iter(entries.values()))[1]) # standard optimizer comparator
    # Retain rule diversity rather than only the proxy winner.
    rules=set()
    for row in rows:
        if row['rule'] not in rules:
            add(row); rules.add(row['rule'])
    for row in rows:
        add(row)
    return base,chosen,search


def kernel(c):
    """One-cycle registered expression, packed little-endian sorted input lanes."""
    w=c.width; pw=w*len(c.inputs)
    conns=[f'.in_{name}(in_a[{i*w} +: {w}])' for i,name in enumerate(c.inputs)]
    return c.verilog()+f'''
module generated_kernel(input wire clk,rst,in_valid, output wire in_ready,
 input wire [{pw-1}:0] in_a, output reg [{w-1}:0] result, output reg out_valid);
 wire [{w-1}:0] value;
 generated_circuit expr({', '.join(conns+['.result(value)'])});
 assign in_ready=1;
 always @(posedge clk) begin
   if(rst) begin result<=0; out_valid<=0; end
   else begin out_valid<=in_valid; if(in_valid) result<=value; end
 end
endmodule
'''


def common_sources(base,board_id,*,kernel_factory=kernel,result_width=None):
    # Constant wrapper identity is deliberately baseline/contract-specific,
    # not candidate-specific; candidate-specific constants would bias area.
    adapter=SimpleNamespace(kernel=SimpleNamespace(width=base.width*len(base.inputs),
                            length=1,result_width=base.width if result_width is None else result_width,ports=('a',)),
                            verilog=lambda:kernel_factory(base))
    top=(board.BOARD/'top.sv').read_text().replace('lab_top #','kernel_serial_top #')
    src={n:(board.ROOT/'rtl'/n).read_bytes() for n in ('uart.sv','lab_top.sv')}
    src.update({'kernel_serial_top.sv':deploy.wrapper(adapter).encode(),
                'top.sv':top.encode(),'pins.cst':(board.BOARD/'pins.cst').read_bytes()})
    return board.retarget(src,board_id),deploy.identity(adapter)


def vectors(base,seed,exclude=()):
    rng=random.Random(seed)
    bits=base.width*len(base.inputs)
    used=set(exclude)
    capacity=(1<<bits)-len(used)
    limit=min(24,capacity if exclude else max(1,capacity//2))
    packed=[]
    # Distinct inputs, including deterministic edges when not excluded.
    for value in (0,(1<<bits)-1,1):
        if len(packed)<limit and value not in used:
            packed.append(value); used.add(value)
    while len(packed)<limit:
        value=rng.getrandbits(bits)
        if value not in used:
            packed.append(value); used.add(value)
    return [{'packed':v,'expected':base.evaluate({n:(v>>(i*base.width))&base.mask
                    for i,n in enumerate(base.inputs)})} for v in packed]


def fixture(base,rows,ident,board_id):
    raw=(board.ROOT/'tests/tb_uart.sv').read_text()
    prefix=raw[:raw.index(' initial begin\n')].replace('module tb_uart;','module tb_uart_kernel;').replace(' lab_top #',' kernel_serial_top #')
    lines=[' initial begin','  repeat(5) @(negedge clk); rst=0;',
           f"  exchange(0,0,0,0,64'h{ident:016x});",
           '  exchange(0,1,0,2,0);','  exchange(255,0,0,1,0);','  exchange(48,0,1,2,0);']
    pw=base.width*len(base.inputs)
    if pw<32:
        lines.append(f"  exchange(48,32'h{1<<pw:x},0,2,0);")
    for row in rows:
        lines.append(f"  exchange(48,32'h{row['packed']:x},0,0,64'h{row['expected']:x});")
    lines+=['  make_frame(48,0,0); frame[80]=~frame[80];',
            '  fork send_frame(frame); begin repeat(DIV*100) @(negedge clk); silence; end join',
            '  rst=1; repeat(4) @(negedge clk); rst=0;',
            f"  exchange(0,0,0,0,64'h{ident:016x});",
            f"  exchange(48,0,0,0,64'h{base.evaluate(dict.fromkeys(base.inputs,0)):x});",
            '  $display("PASS expression UART"); $finish;',
            ' end',' initial begin #10000000; $fatal(1,"UART watchdog"); end','endmodule','']
    return portable.board_fixture((prefix+'\n'.join(lines)).encode(),board_id)[0]


def verify_core(base,circ,folder,execute,timeout):
    folder.mkdir()
    miter=foundry.miter(base,circ).encode()
    (folder/'miter.sv').write_bytes(miter)
    (folder/'generated_circuit.sv').write_bytes(circ.verilog().encode())
    sat=board.stage(folder,'equivalence',['yosys','-p',
        'read_verilog -sv miter.sv; hierarchy -check -top miter; proc; flatten; opt; sat -verify -prove mismatch 0 -show-inputs'],timeout) if execute else {'status':'not_run'}
    if (folder/'miter.sv').read_bytes()!=miter or (folder/'generated_circuit.sv').read_bytes()!=circ.verilog().encode():
        raise ValueError('equivalence input changed')
    return {'stage':sat,'miter_sha256':sha(miter),'core_sha256':sha(circ.verilog().encode())}


def evaluate(base,circ,folder,p,seeds,rows,common,ident,execute,*,kernel_factory=kernel):
    folder.mkdir()
    src={**common,'kernel.sv':kernel_factory(circ).encode()}
    verification=folder/'verify'; verification.mkdir()
    tb=fixture(base,rows,ident,p['board'])
    for name,data in {**src,'tb_board_uart.sv':tb}.items():
        (verification/name).write_bytes(data)
    stages={n:{'status':'not_run'} for n in ('compile','simulate')}
    if execute:
        rtl=[n for n in src if n.endswith('.sv')]
        stages['compile']=board.stage(verification,'compile',['iverilog','-g2012','-s','tb_board_uart','-o','sim',*rtl,'tb_board_uart.sv'],p['timeout'])
        if stages['compile']['status']=='pass':
            stages['simulate']=board.stage(verification,'simulate',['vvp','sim'],p['timeout'])
    trials=[]; measures=[]; reuse=None
    functional=all(s['status']=='pass' for s in stages.values())
    if not execute or functional:
        for seed in seeds:
            out=folder/str(seed)
            r=board.build_sources(TARGET,out,src,execute=execute,timeout=p['timeout'],
                                  seed=seed,reuse_map=reuse,board_id=p['board'])
            if campaign.canonical(r)!=campaign.canonical(json.loads((out/'report.json').read_bytes())):
                raise ValueError('route report identity mismatch')
            m=portable.validate_trial(r,out,p['board'],TARGET,seed,src)
            for name,data in src.items():
                if sha((verification/name).read_bytes())!=sha(data):
                    raise ValueError('simulated and routed source identity mismatch')
            measures.append(m); trials.append(r)
            if reuse is None and execute and r['stages']['map']['status']=='pass' and r.get('mapped_sha256'):
                reuse=out
    qualified=execute and functional and len(trials)==len(seeds) and all(m is not None for m in measures)
    measurement=None
    if qualified:
        keys=measures[0]['native_resources']
        resources={}
        for key in keys:
            caps={m['native_resources'][key]['available'] for m in measures}
            if len(caps)!=1:
                raise ValueError('inconsistent resource capacity')
            resources[key]={'used':max(m['native_resources'][key]['used'] for m in measures),
                            'available':caps.pop()}
        measurement={'resources':resources,'min_fmax_mhz':min(m['fmax_mhz'] for m in measures)}
    return {'stages':stages,'fixture_sha256':sha(tb),'source_sha256':{n:sha(d) for n,d in src.items()},
            'trials':trials,'qualified':qualified,'measurement':measurement}


def objective(row):
    m=row['measurement']
    return (*[m['resources'][k]['used'] for k in sorted(m['resources'])],-m['min_fmax_mhz'])


def dominates(a,b):
    if {k:v['available'] for k,v in a['measurement']['resources'].items()}!={
            k:v['available'] for k,v in b['measurement']['resources'].items()}:
        raise ValueError('incomparable native resources')
    x,y=objective(a),objective(b)
    return x!=y and all(i<=j for i,j in zip(x,y))


def select(training,baseline):
    # A failed candidate is preserved, but never silently dropped to manufacture
    # a completed comparison. Promotion requires a complete training bank.
    if not training or baseline not in training or not all(row['qualified'] for row in training.values()):
        return [],None
    front=sorted(k for k,r in training.items() if not any(dominates(s,r) for s in training.values()))
    better=[k for k in front if dominates(training[k],training[baseline])]
    choice=min(better,key=lambda k:(objective(training[k]),k)) if better else baseline
    return front,choice


def run(raw,out,*,execute=False):
    if type(execute) is not bool:
        raise ValueError('invalid execution mode')
    p,bound=config(raw)
    base,candidates,search=bank(p)
    baseline=evolution.signature(base)
    common,ident=common_sources(base,p['board'])
    train=vectors(base,p['vector_seed'])
    hold=vectors(base,p['holdout_vector_seed'],[v['packed'] for v in train])
    if not hold:
        # The complete tiny input domain was covered in training; use an
        # explicit exhaustive-training claim instead of inventing holdout.
        simulation_scope='training_exhaustive_no_disjoint_input_holdout'
    else:
        simulation_scope='disjoint_input_vectors'
    out=recovery.safe_path(out)
    out.mkdir(parents=True,exist_ok=False)
    initial_sources=campaign.source_manifest()
    toolchain=recovery.tool_identity(execute)
    training={}; equivalence={}; holdout={}
    for key,circ in candidates.items():
        folder=out/key; folder.mkdir()
        proof=verify_core(base,circ,folder/'equivalence',execute,p['timeout'])
        equivalence[key]=proof
        if not execute or proof['stage']['status']=='pass':
            training[key]=evaluate(base,circ,folder/'training',p,p['training_seeds'],train,common,ident,execute)
        else:
            training[key]={'qualified':False,'reason':'equivalence_gate_failed','trials':[],'measurement':None}
    front,choice=select(training,baseline)
    if choice is not None:
        for key in dict.fromkeys((baseline,choice)):
            holdout[key]=evaluate(base,candidates[key],out/key/'holdout',p,p['holdout_seeds'],
                                  hold,common,ident,execute)
    complete=choice is not None and all(row['qualified'] for row in holdout.values())
    promoted=(complete and choice!=baseline and dominates(holdout[choice],holdout[baseline]))
    unchanged=(initial_sources==campaign.source_manifest() and
               campaign.canonical(toolchain)==campaign.canonical(recovery.tool_identity(execute)))
    trials=sum(len(r['trials']) for r in [*training.values(),*holdout.values()])
    if trials>bound:
        raise ValueError('route bound violated')
    status='preview' if not execute and unchanged else 'pass' if complete and unchanged else 'fail'
    report={'schema':SCHEMA,'config':p,'status':status,'baseline':baseline,
            'search':search,'candidate_ids':list(candidates),'equivalence':equivalence,
            'training':training,'training_pareto':front,'training_choice':choice,
            'holdout':holdout,'comparison_ready':complete and unchanged,
            'promoted':choice if promoted and unchanged else None,
            'verdict':'confirmed_improvement' if promoted and unchanged else
                'no_confirmed_improvement' if complete and unchanged else 'unverified',
            'route_trials_bound':bound,'route_trials_observed':trials,
            'input_order':list(base.inputs),'contract_identity':ident,
            'training_vectors':train,'holdout_vectors':hold,'simulation_scope':simulation_scope,
            'sources_unchanged':unchanged,'sources':initial_sources,'toolchain':toolchain,
            'physical_validation':'not_run','manufacturing_authorized':False}
    campaign.write_json(out/'report.json',report)
    return report


def build(raw,out,ledger_path,*,execute=False):
    root,db=recovery.safe_path(out),recovery.safe_path(ledger_path)
    if root.is_relative_to(db) or db.is_relative_to(root):
        raise ValueError('ledger overlaps experiment')
    config(raw)
    if root.exists():
        raise FileExistsError(root)
    if db.exists():
        recovery.regular(db)
    ledger=Ledger(db)
    for row in ledger.list():
        other=Path(row['folder'])
        if root.is_relative_to(other) or other.is_relative_to(root):
            raise ValueError('experiment overlaps sealed evidence')
    report=run(raw,root,execute=execute)
    key=ledger.record('evolution',root)
    if not ledger.verify(key):
        raise RuntimeError('evolution seal verification failed')
    return report,key


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--ledger',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    a=p.parse_args(argv)
    report,key=build(json.loads(a.config.read_text()),a.out,a.ledger,execute=a.execute)
    print(json.dumps({'experiment_id':key,'report':report},indent=2,sort_keys=True))
    return int(report['status']=='fail')


if __name__=='__main__':
    raise SystemExit(main())
