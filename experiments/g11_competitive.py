"""G11: multi-output FPGA competition; every output proved simultaneously."""
import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys
import time

from experiments import g05_competitive as g, g05_report, g05_exhaustive as ex
from experiments import g06_competitive as prior, g11_multi as multi
from host import campaign, recovery, routed_evolution as routed, coevolution_replay as replay

CASES={
    'sum-difference':(8,('a*b+a*c','a*b-a*c')),
    'linear-transform':(8,('a*29+b*29','a*29-b*29','c+a*29')),
    'boolean-pair':(8,('(a&b)|(a&c)','(a&b)^(a&c)')),
    'mixed-triple':(8,('((a+b)*c)^(a>>1)','(a+b)*c','(a+b)&c')),
    'matrix-rows':(6,('a*c+b*c','a*d+b*d','a*c+b*d','a*d+b*c')),
    'quadratic-pair':(8,('a*a+2*a*b+b*b','a*a-2*a*b+b*b','c+a*b')),
    'fir-like':(6,('a*3+b*5+c*3+d*5','a*3-b*5+c*3-d*5')),
    'independent-control':(6,('a+b','c*d','a^d','b-c')),
}
ARMS=('yosys-default','yosys-rtl','berkeley-abc','abc-resyn','shared-cse',
      'independent-egraph','joint-egraph')
TRAIN=(907,929)
HOLD=(953,977,997)
VECTOR_SEEDS=(31231,33247)
PROFILE=replace(prior.PROFILE,name='G11',cases=CASES,arms=ARMS)


@dataclass(frozen=True)
class RTL:
    width: int
    inputs: tuple
    result_width: int
    source: str
    def verilog(self):
        return self.source


def circuit(case):
    width,expressions=CASES[case]
    circuits=multi.compile_outputs(width,expressions)
    base=multi.assemble(circuits,False)
    if base.width*len(base.inputs)!=24:
        raise ValueError('benchmark input domain changed')
    return circuits,base


def interface(c):
    return c.width,c.inputs,c.result_width


def miter(base,candidate):
    if interface(base)!=interface(candidate):
        raise ValueError('multi-output interface mismatch')
    w=base.width; rw=base.result_width
    ports=[f'input wire [{w-1}:0] in_{n}' for n in base.inputs]+['output wire mismatch']
    conns=[f'.in_{n}(in_{n})' for n in base.inputs]
    return (g.renamed(base.verilog(),'gold')+'\n'+g.renamed(candidate.verilog(),'gate')+'\n'
            +'module miter('+', '.join(ports)+');\n'
            +f'wire [{rw-1}:0] x,y;\n'
            +'gold a('+', '.join(conns+['.result(x)'])+');\n'
            +'gate b('+', '.join(conns+['.result(y)'])+');\n'
            +'assign mismatch=(x!=y);\nendmodule\n').encode()


def kernel(c):
    w=c.width; pw=w*len(c.inputs); rw=c.result_width
    conns=[f'.in_{n}(in_a[{i*w} +: {w}])' for i,n in enumerate(c.inputs)]
    return c.verilog()+f'''
module generated_kernel(input wire clk,rst,in_valid, output wire in_ready,
 input wire [{pw-1}:0] in_a, output reg [{rw-1}:0] result, output reg out_valid);
 wire [{rw-1}:0] value;
 generated_circuit expr({', '.join(conns+['.result(value)'])});
 assign in_ready=1;
 always @(posedge clk) begin
   if(rst) begin result<=0; out_valid<=0; end
   else begin out_valid<=in_valid; if(in_valid) result<=value; end
 end
endmodule
'''


def worker(case,arm,folder):
    circuits,_=circuit(case)
    bank,record=multi.bank(circuits,arm)
    for key,c in bank.items():
        (folder/(key+'.sv')).write_text(c.verilog(),encoding='utf-8')
    campaign.write_json(folder/'bank.json',{'keys':list(bank),'search':record})


def banks(case,base,out):
    baseline=g.digest_rtl(base.verilog())
    union={baseline:base}
    arms={'yosys-default':{'keys':[baseline],'optimizer':None}}
    for arm in ARMS[1:]:
        folder=(out/arm).resolve(); folder.mkdir()
        (folder/'input.sv').write_text(base.verilog(),encoding='utf-8')
        if arm in prior.EXTERNAL:
            for name,script in prior.PROFILE.external_scripts.get(arm,{}).items():
                (folder/name).write_text(script,encoding='utf-8')
            opt=g.measured(prior.EXTERNAL[arm],folder,folder)
            opt['script_hashes']={n:routed.sha((folder/n).read_bytes())
                                  for n in prior.PROFILE.external_scripts.get(arm,{})}
            a={'keys':[],'optimizer':opt}
            if opt['status']=='pass':
                source=(folder/'output.v').read_text()
                g.renamed(source,'gate')
                key=g.digest_rtl(source)
                union.setdefault(key,RTL(*interface(base),source))
                a.update(keys=list(dict.fromkeys([baseline,key])),emitted=key)
        else:
            opt=g.measured([sys.executable,'-m','experiments.g11_competitive','--worker',
                            case,arm,str(folder)],g.ROOT,folder)
            a={'keys':[],'optimizer':opt}
            if opt['status']=='pass':
                bank=json.loads((folder/'bank.json').read_bytes())
                keys=bank['keys']
                assert keys and keys[0]==baseline and len(set(keys))==len(keys)<=multi.CAP
                for key in keys:
                    source=(folder/(key+'.sv')).read_text()
                    assert g.digest_rtl(source)==key
                    union.setdefault(key,RTL(*interface(base),source))
                a.update(keys=keys,search=bank['search'])
        arms[arm]=a
        campaign.write_json(folder/'optimizer.json',a)
    return union,arms,baseline


def wrong_output(case,index):
    width,expressions=CASES[case]
    wrong=list(expressions)
    wrong[index]='('+wrong[index]+')+1'
    return multi.assemble(multi.compile_outputs(width,wrong),False)


def check(base,candidate,folder,compiler,expected=True):
    source=miter(base,candidate)
    proof=ex.prove(source,folder,base.width,base.inputs,g.TIMEOUT,compiler)
    good=ex.verify(proof,source,folder,base.width,base.inputs,compiler)
    if not expected and (good or proof['result']!='counterexample'):
        raise ValueError('lane mutation not detected')
    return proof,good


def preflight(out):
    out.mkdir(parents=True,exist_ok=False)
    compiler=ex.compiler_identity()
    records={}
    for case in CASES:
        circuits,base=circuit(case)
        folder=out/case; folder.mkdir()
        records[case]={}
        for i in range(len(base.outputs)):
            proof,_=check(base,wrong_output(case,i),folder/f'negative-{i}',compiler,False)
            records[case][f'negative-{i}']=proof
        union={}
        for arm in ARMS[4:]:
            bank,_=multi.bank(circuits,arm)
            union.update(bank)
        for key,c in union.items():
            proof,good=check(base,c,folder/key,compiler)
            assert good,(case,key,proof['result'])
            records[case][key]=proof
        print('G11 PREFLIGHT',case,len(base.outputs),len(union),'all lanes proved',flush=True)
    campaign.write_json(out/'report.json',records)


def route(base,candidate,folder,board_id,seeds,rows,common,identity):
    started=time.monotonic()
    p={'board':board_id,'timeout':g.TIMEOUT}
    row=routed.evaluate(base,candidate,folder,p,seeds,rows,common,identity,True,kernel_factory=kernel)
    replay.evaluate(row,folder,base,candidate,p,seeds,rows,common,identity,kernel_factory=kernel)
    row['elapsed_s']=time.monotonic()-started
    return row


def run(case,board_id,out):
    _,base=circuit(case)
    out.mkdir(parents=True,exist_ok=False)
    tools=recovery.tool_identity(True); compiler=ex.compiler_identity()
    sources=campaign.source_manifest()
    scripts={name:routed.sha((g.ROOT/name).read_bytes()) for name in
             ('experiments/g11_competitive.py','experiments/g11_multi.py',
              'experiments/g10_egraph.py','experiments/g05_competitive.py',
              'experiments/g05_exhaustive.py','experiments/g06_competitive.py')}
    common,identity=routed.common_sources(base,board_id,kernel_factory=kernel,result_width=base.result_width)
    train=routed.vectors(base,VECTOR_SEEDS[0])
    hold=routed.vectors(base,VECTOR_SEEDS[1],[v['packed'] for v in train])
    assert {v['packed'] for v in train}.isdisjoint(v['packed'] for v in hold)
    union,arms,baseline=banks(case,base,out)
    manifest={'case':case,'board':board_id,'expressions':CASES[case][1],
              'width':base.width,'inputs':base.inputs,'result_width':base.result_width,
              'output_order':'first output in least significant lane','baseline':baseline,
              'training_seeds':TRAIN,'holdout_seeds':HOLD,'train_vectors':train,'hold_vectors':hold,
              'tools':tools,'compiler':compiler,'sources':sources,'scripts':scripts,
              'wrapper':{n:routed.sha(d) for n,d in common.items()},'identity':identity,
              'arms':arms,'candidate_keys':list(union),'physical_validation':'not_run'}
    campaign.write_json(out/'manifest.json',manifest)
    controls={}
    for i in range(len(base.outputs)):
        controls[str(i)],_=check(base,wrong_output(case,i),out/f'negative-{i}',compiler,False)
    proofs={};training={};holdout={}
    for key,c in union.items():
        folder=out/key; folder.mkdir()
        (folder/'candidate.sv').write_text(c.verilog(),encoding='utf-8')
        proof,good=check(base,c,folder/'proof',compiler)
        proofs[key]=proof
        training[key]=route(base,c,folder/'training',board_id,TRAIN,train,common,identity) if good else {
            'qualified':False,'measurement':None,'trials':[],'reason':'proof_'+proof['result']}
        print('G11 TRAIN',case,board_id,key[:12],proof['result'],training[key]['measurement'],flush=True)
    frozen={name:g.choose(arm,training,baseline,guarded=name in ARMS[4:])
            for name,arm in arms.items()}
    campaign.write_json(out/'frozen.json',frozen)
    keys={baseline}|{k for k in frozen.values() if k is not None}
    keys|={a['emitted'] for a in arms.values() if 'emitted' in a}
    for key in sorted(keys):
        holdout[key]=route(base,union[key],out/key/'holdout',board_id,HOLD,hold,common,identity) if proofs[key]['result']=='equivalent' else {
            'qualified':False,'measurement':None,'trials':[]}
    rows={name:holdout.get(key) for name,key in frozen.items()}
    pairs={a:{b:g.relation(rows[a],rows[b]) for b in ARMS if a!=b} for a in ARMS}
    complete=all(row and row['qualified'] for row in rows.values())
    complete=complete and all(a.get('emitted') in holdout and holdout[a['emitted']]['qualified']
                              for n,a in arms.items() if n in prior.EXTERNAL)
    assert compiler==ex.compiler_identity()
    assert sources==campaign.source_manifest()
    assert campaign.canonical(tools)==campaign.canonical(recovery.tool_identity(True))
    assert scripts=={n:routed.sha((g.ROOT/n).read_bytes()) for n in scripts}
    summary={'case':case,'board':board_id,'complete':complete,'pairs':pairs,
             'unique_route_records':sum(len(r['trials']) for r in [*training.values(),*holdout.values()]),
             'arms':{n:{'selected':frozen[n],'measurement':None if not rows[n] else rows[n]['measurement'],
                        'emitted_measurement':holdout.get(a.get('emitted'),{}).get('measurement'),
                        'optimizer':a['optimizer'],'training_routes':sum(len(training[k]['trials']) for k in a['keys']),
                        'selected_holdout_routes':0 if not rows[n] else len(rows[n]['trials'])}
                     for n,a in arms.items()}}
    campaign.write_json(out/'report.json',{**manifest,'controls':controls,'proofs':proofs,
                      'training':training,'holdout':holdout,'frozen':frozen,'summary':summary})
    campaign.write_json(out/f'summary-{case}-{board_id}.json',summary)
    return complete


def main():
    if sys.argv[1:]==['--proof-preflight']:
        preflight(g.ROOT/'build'/'G11-proof-preflight')
        return 0
    if len(sys.argv)==4 and sys.argv[1]=='--aggregate':
        return 0 if g05_report.aggregate(Path(sys.argv[2]),Path(sys.argv[3]),PROFILE) else 1
    parser=argparse.ArgumentParser()
    parser.add_argument('--worker',action='store_true')
    parser.add_argument('case',choices=CASES)
    parser.add_argument('target')
    parser.add_argument('folder',nargs='?',type=Path)
    args=parser.parse_args()
    if args.worker:
        if args.target not in ARMS[4:] or args.folder is None:
            parser.error('invalid worker')
        worker(args.case,args.target,args.folder)
        return 0
    if args.target not in g.BOARDS or args.folder is not None:
        parser.error('invalid target')
    return 0 if run(args.case,args.target,g.ROOT/'build'/'G11'/args.case/args.target) else 1


if __name__=='__main__':
    raise SystemExit(main())
