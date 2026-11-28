"""Exact bounded single-cut HW/SW partitioning of modular expression DAGs.

One FPGA request per evaluation, no hidden fallback. Costs are declared
scenario assumptions, not measured host or physical device performance.
"""
import argparse
import hashlib
import json
from pathlib import Path
from host import board, campaign as c, foundry, recovery, routed_evolution as routed
from host.circuit import Circuit, Node, compile_expression
from host.ir import BINARY, refs, optimize, validate
from host.ledger import Ledger
from host.physical_explore import validate_execution
from pico.kernel_client import KernelClient

SCHEMA='aether-partition/1'
OPS=tuple(sorted((*BINARY,'~','<<','>>')))
MAX_NS=10**9


def ceildiv(a,b):
    return (a+b-1)//b


def config(raw):
    c.fields(raw,('expression','width','board','seeds','timeout','max_packed_bits',
                  'batch_size','software_ns','host_call_ns','max_logic_cells',
                  'training_vector_seed','holdout_vector_seed'))
    p=dict(raw)
    c.integer(p['width'],1,32)
    c.integer(p['max_packed_bits'],1,32)
    c.integer(p['batch_size'],1,1_000_000)
    c.integer(p['host_call_ns'],0,MAX_NS)
    c.integer(p['max_logic_cells'],1,100_000)
    c.fields(p['software_ns'],OPS)
    for value in p['software_ns'].values():
        c.integer(value,1,MAX_NS)
    for key in ('training_vector_seed','holdout_vector_seed'):
        c.integer(p[key],0,2**32-1)
    if p['training_vector_seed']==p['holdout_vector_seed']:
        raise ValueError('vector seeds must differ')
    board.board_parameters(p['board'])
    p['seeds']=list(validate_execution(p['seeds'],p['timeout'],1))
    base=validate(compile_expression(p['expression'],p['width']))
    return p,base


def extract(base,root,*,cut=None,placeholder=None):
    """Extract reachable DAG, optionally replace a node with a fresh input."""
    live=set()
    def visit(i):
        if i in live: return
        live.add(i)
        if i!=cut:
            for j in refs(base.nodes[i]): visit(j)
    visit(root)
    nodes=[]; mapping={}; names=set()
    for i,n in enumerate(base.nodes):
        if i not in live: continue
        if i==cut:
            n=Node('input',(placeholder,))
        elif n.op not in ('input','const'):
            args=tuple(mapping[j] for j in refs(n))
            if n.op in ('<<','>>'): args+=n.args[1:]
            n=Node(n.op,args)
        if n.op=='input': names.add(n.args[0])
        mapping[i]=len(nodes); nodes.append(n)
    return validate(Circuit(base.width,tuple(sorted(names)),tuple(nodes),mapping[root]))


def parts(base,cut):
    placeholder='hw_result'
    while placeholder in base.inputs: placeholder+='_'
    if cut is None: return None,base,None
    c.integer(cut,0,len(base.nodes)-1)
    if base.nodes[cut].op in ('input','const'):
        raise ValueError('cut requires computational node')
    core=extract(base,cut)
    residual=extract(base,base.output,cut=cut,placeholder=placeholder)
    if placeholder not in residual.inputs:
        raise ValueError('cut is not live')
    return core,residual,placeholder


def software_cost(circuit,costs):
    return sum(costs[n.op] for n in circuit.nodes if n.op not in ('input','const'))


def wire_model(p):
    _,_,_,mhz,_,_=board.board_parameters(p['board'])
    hz=int(mhz*1_000_000)
    divisor=(hz+115200//2)//115200
    # 11 request + 11 response bytes, 8N1. Four internal cycles and host
    # overhead are declared estimates; turnaround/OS latency is not measured.
    frame_ns=ceildiv(220*divisor*10**9,hz)
    service_ns=ceildiv(4*10**9,hz)
    return {'uart_divisor':divisor,'frame_bits':220,'wire_ns':frame_ns,
            'service_assumption_ns':service_ns,
            'call_ns':frame_ns+service_ns+p['host_call_ns']}


def plan(raw):
    p,base=config(raw)
    model=wire_model(p)
    n=p['batch_size']
    cpu=software_cost(base,p['software_ns'])
    rows=[{'cut':None,'mode':'software','software_ns_per_eval':cpu,
           'requests':0,'packed_bits':0,'estimated_batch_ns':n*cpu}]
    rejected=[]
    for i,node in enumerate(base.nodes):
        if node.op in ('input','const'): continue
        try:
            core,residual,_=parts(base,i)
        except ValueError as exc:
            rejected.append({'cut':i,'reason':str(exc)}); continue
        bits=len(core.inputs)*base.width
        if not 1<=bits<=p['max_packed_bits']:
            rejected.append({'cut':i,'reason':'packed_input_bound'}); continue
        rest=software_cost(residual,p['software_ns'])
        rows.append({'cut':i,'mode':'hardware' if i==base.output else 'mixed',
                     'software_ns_per_eval':rest,'requests':n+1,'packed_bits':bits,
                     'estimated_batch_ns':n*rest+(n+1)*model['call_ns']})
    winner=min(rows,key=lambda r:(r['estimated_batch_ns'],r['requests'],
                                  -1 if r['cut'] is None else r['cut']))
    return {'schema':SCHEMA,'config':p,'wire_model':model,'alternatives':rows,
            'rejected':rejected,'choice':winner,'baseline':rows[0],
            'basis':'exact enumeration of one-cut candidates under declared integer cost model',
            'physical_validation':'not_run','manufacturing_authorized':False}


def pack(core,values):
    return sum(values[name]<<(i*core.width) for i,name in enumerate(core.inputs))


def values_for(base,values):
    if (not isinstance(values,dict) or set(values)!=set(base.inputs)
            or any(type(v) is not int or not 0<=v<=base.mask for v in values.values())):
        raise ValueError('invalid workload input')
    return values


def execute_split(base,core,residual,placeholder,values,call=None):
    values_for(base,values)
    if core is None:
        return base.evaluate(values)
    if call is None:
        raise ValueError('accelerator session required')
    result=call(pack(core,values))
    if type(result) is not int or not 0<=result<=base.mask:
        raise RuntimeError('invalid hardware result')
    args={n:result if n==placeholder else values[n] for n in residual.inputs}
    return residual.evaluate(args)


class Session:
    """Fail closed on transport ambiguity; never silently rerun on software."""
    def __init__(self,raw,cut,call=None):
        p,self.base=config(raw)
        self.core,self.residual,self.placeholder=parts(self.base,cut)
        self.client=None
        if self.core is not None:
            bits=len(self.core.inputs)*self.base.width
            if not 1<=bits<=p['max_packed_bits'] or call is None:
                raise ValueError('invalid hardware partition session')
            _,identity=routed.common_sources(self.core,p['board'])
            self.client=KernelClient(call,identity,bits,self.base.width,False)

    def run(self,values):
        return execute_split(self.base,self.core,self.residual,self.placeholder,
                             values,None if self.client is None else self.client.run)


def composed_miter(base,core,residual,placeholder):
    # Independent full-expression RTL is compared to the exact cut composition.
    w=base.width
    src=base.verilog().replace('module generated_circuit(','module baseline(',1)
    src+=core.verilog().replace('module generated_circuit(','module hw_core(',1)
    src+=residual.verilog().replace('module generated_circuit(','module sw_residual(',1)
    ports=[f'input wire [{w-1}:0] in_{n}' for n in base.inputs]+['output wire mismatch']
    def bind(names,replace=None):
        return [f'.in_{n}('+('cut_value' if n==replace else 'in_'+n)+')' for n in names]
    return (src+'module miter('+', '.join(ports)+');\n'+
            f'wire [{w-1}:0] expected,cut_value,actual;\n'+
            'baseline a('+', '.join(bind(base.inputs)+['.result(expected)'])+');\n'+
            'hw_core b('+', '.join(bind(core.inputs)+['.result(cut_value)'])+');\n'+
            'sw_residual d('+', '.join(bind(residual.inputs,placeholder)+['.result(actual)'])+');\n'+
            'assign mismatch=(expected!=actual);\nendmodule\n')


def verify_software(base,core,residual,placeholder,rows):
    for row in rows:
        values={n:(row['packed']>>(i*base.width))&base.mask for i,n in enumerate(base.inputs)}
        def oracle(packed):
            return core.evaluate({n:(packed>>(i*core.width))&core.mask for i,n in enumerate(core.inputs)})
        result=execute_split(base,core,residual,placeholder,values,oracle if core else None)
        if result!=row['expected']:
            raise ValueError('partition software composition mismatch')
    return len(rows)


def run(raw,out,*,execute=False):
    if type(execute) is not bool: raise ValueError('invalid execution mode')
    result=plan(raw); p,base=config(raw)
    out=recovery.safe_path(out)
    out.mkdir(parents=True,exist_ok=False)
    sources=c.source_manifest(); toolchain=recovery.tool_identity(execute)
    choice=result['choice']; cut=choice['cut']
    core,residual,placeholder=parts(base,cut)
    train=routed.vectors(base,p['training_vector_seed'])
    hold=routed.vectors(base,p['holdout_vector_seed'],[v['packed'] for v in train])
    count=verify_software(base,core,residual,placeholder,train+hold)
    result.update(software_vectors=count,training_vectors=train,holdout_vectors=hold,
                  route_trials_bound=len(p['seeds']) if core else 0,
                  route_trials_observed=0,qualification=None,composition=None,
                  status='preview',deployment_choice=None)
    if core is not None:
        implementation=optimize(core)
        foundry.differential(core,implementation,samples=128)
        proof=composed_miter(base,implementation,residual,placeholder).encode()
        (out/'composition.sv').write_bytes(proof)
        stage=board.stage(out,'composition',['yosys','-p',
            'read_verilog -sv composition.sv; hierarchy -check -top miter; proc; flatten; opt; sat -verify -prove mismatch 0 -show-inputs'],p['timeout']) if execute else {'status':'not_run'}
        if (out/'composition.sv').read_bytes()!=proof:
            raise ValueError('composition proof input changed')
        result['composition']={'stage':stage,'sha256':hashlib.sha256(proof).hexdigest(),
                               'cut_input_order':list(core.inputs),'placeholder':placeholder}
        if not execute or stage['status']=='pass':
            common,ident=routed.common_sources(core,p['board'])
            # Project the actual end-to-end software corpus into the exact
            # hardware cut input order, so the RTL UART oracle covers the same
            # calls rather than an unrelated set of cone vectors.
            projected={}
            for row in train+hold:
                values={n:(row['packed']>>(i*base.width))&base.mask for i,n in enumerate(base.inputs)}
                packed=pack(core,values)
                projected[packed]={'packed':packed,'expected':core.evaluate({n:values[n] for n in core.inputs})}
            rows=list(projected.values())
            result['projected_rtl_vectors']=len(rows)
            q=routed.evaluate(core,implementation,out/'fpga',p,p['seeds'],rows,common,ident,execute)
            result['qualification']=q
            result['route_trials_observed']=len(q['trials'])
            if execute and q['qualified']:
                logic='ICESTORM_LC' if p['board']==board.ICE_BOARD else 'LUT4'
                used=q['measurement']['resources'][logic]['used']
                if used<=p['max_logic_cells']:
                    result['deployment_choice']=choice
                    result['status']='pass'
                else:
                    result['status']='fail'
                    result['rejection']='resource_budget'
        if execute and result['status']!='pass':
            result['status']='fail'
    elif execute:
        result['status']='pass'; result['deployment_choice']=choice
    unchanged=sources==c.source_manifest() and c.canonical(toolchain)==c.canonical(recovery.tool_identity(execute))
    if not unchanged:
        result.update(status='fail',deployment_choice=None,rejection='source_or_tool_drift')
    result.update(sources=sources,toolchain=toolchain,sources_unchanged=unchanged,
                  speedup_scope='modeled scenario only; no physical end-to-end timing')
    c.write_json(out/'report.json',result)
    return result


def build(raw,out,ledger_path,*,execute=False):
    plan(raw)
    root,db=recovery.safe_path(out),recovery.safe_path(ledger_path)
    if root.is_relative_to(db) or db.is_relative_to(root):
        raise ValueError('ledger overlaps experiment')
    if root.exists(): raise FileExistsError(root)
    if db.exists(): recovery.regular(db)
    ledger=Ledger(db)
    for row in ledger.list():
        other=Path(row['folder'])
        if root.is_relative_to(other) or other.is_relative_to(root):
            raise ValueError('experiment overlaps sealed evidence')
    report=run(raw,root,execute=execute)
    key=ledger.record('partition',root)
    if not ledger.verify(key): raise RuntimeError('partition seal verification failed')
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


if __name__=='__main__': raise SystemExit(main())
