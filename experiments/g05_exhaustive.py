"""Exact finite-domain proof fallback, using elaborated Boolean gate semantics.

Enumerates ALL assignments, 64 at once, to the exact original RTL miter.
Unknown values, state, unsupported cells and ambiguous drivers fail closed.
No random sampling or assumptions on inputs.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess

from host import board, campaign, coevolution_replay as replay, routed_evolution as routed

MAX_BITS=24
EXPORT=['yosys','-p','read_verilog -sv miter.sv; hierarchy -check -top miter; '
        'proc; flatten -noscopeinfo; synth -top miter -noabc; check -assert; write_json gates.json']
COMPILE=['g++','-std=c++17','-O3','-Wall','-Wextra','-Werror','check.cpp','-o','check']
EXEC=['./check']
OPS={
    '$_NOT_':(('A',),'~({A})'),
    '$_BUF_':(('A',),'{A}'),
    '$_AND_':(('A','B'),'({A} & {B})'),
    '$_OR_':(('A','B'),'({A} | {B})'),
    '$_XOR_':(('A','B'),'({A} ^ {B})'),
    '$_XNOR_':(('A','B'),'~({A} ^ {B})'),
    '$_NAND_':(('A','B'),'~({A} & {B})'),
    '$_NOR_':(('A','B'),'~({A} | {B})'),
    '$_ANDNOT_':(('A','B'),'({A} & ~({B}))'),
    '$_ORNOT_':(('A','B'),'({A} | ~({B}))'),
    '$_MUX_':(('A','B','S'),'(({A} & ~({S})) | ({B} & {S}))'),
}


def compiler_identity():
    path=shutil.which('g++')
    if path is None:
        raise RuntimeError('g++ required for exhaustive proof')
    real=Path(path).resolve(strict=True)
    return {'path':str(real),'sha256':routed.sha(real.read_bytes()),
            'version':subprocess.check_output([path,'--version'],timeout=10).decode()}


def generate(data,width,inputs):
    if type(width) is not int or width<1 or not inputs or len(set(inputs))!=len(inputs):
        raise ValueError('invalid input contract')
    n=width*len(inputs)
    if n>MAX_BITS:
        raise ValueError('exhaustive proof domain exceeds limit')
    modules=data['modules']
    if set(modules)!={'miter'}:
        raise ValueError('unexpected elaborated modules')
    mod=modules['miter']
    if mod.get('memories') or mod.get('processes'):
        raise ValueError('stateful miter')
    ports=mod['ports']
    names=['in_'+x for x in inputs]
    if set(ports)!=set(names+['mismatch']):
        raise ValueError('wrong miter ports')
    def bit(value):
        if type(value) is int and value>=2:
            return value
        if type(value) is str and value in ('0','1'):
            return value
        raise ValueError('unknown or invalid bit')
    values={'0':'UINT64_C(0)','1':'UINT64_MAX'}
    lines=[]
    for name in names:
        port=ports[name]
        if port['direction']!='input' or len(port['bits'])!=width:
            raise ValueError('wrong input width/direction')
        for b in port['bits']:
            b=bit(b)
            if type(b) is not int or b in values:
                raise ValueError('ambiguous input bit')
            i=len(values)-2
            if i<6:
                mask=sum(1<<j for j in range(64) if (j>>i)&1)
                expr=f'UINT64_C(0x{mask:016x})'
            else:
                expr=f'((word >> {i-6}) & UINT64_C(1)) ? UINT64_MAX : UINT64_C(0)'
            values[b]=f'v{b}'
            lines.append(f'  [[maybe_unused]] const uint64_t v{b} = {expr};')
    out=ports['mismatch']
    if out['direction']!='output' or len(out['bits'])!=1:
        raise ValueError('wrong mismatch width/direction')
    output=bit(out['bits'][0])
    pending={}
    drivers=set(values)
    for cell in mod['cells'].values():
        if cell['type'] not in OPS or cell.get('parameters'):
            raise ValueError('unsupported gate or parameters')
        pins,expr=OPS[cell['type']]
        con=cell['connections']
        if set(con)!=set(pins+('Y',)) or any(len(v)!=1 for v in con.values()):
            raise ValueError('wrong gate interface')
        if cell['port_directions']!={**{p:'input' for p in pins},'Y':'output'}:
            raise ValueError('wrong gate directions')
        dest=bit(con['Y'][0])
        if type(dest) is not int or dest in drivers:
            raise ValueError('ambiguous gate driver')
        drivers.add(dest)
        pending[dest]=(expr,{p:bit(con[p][0]) for p in pins})
    for _,args in pending.values():
        if any(b not in drivers for b in args.values()):
            raise ValueError('undriven gate input')
    if output not in drivers:
        raise ValueError('undriven mismatch')
    while pending:
        ready=[dest for dest,(_,args) in pending.items() if all(b in values for b in args.values())]
        if not ready:
            raise ValueError('combinational cycle')
        for dest in ready:
            expr,args=pending.pop(dest)
            rhs=expr.format(**{k:values[b] for k,b in args.items()})
            values[dest]=f'v{dest}'
            lines.append(f'  [[maybe_unused]] const uint64_t v{dest} = {rhs};')
    count=1<<n
    words=(count+63)//64
    mask=(1<<min(count,64))-1
    # In each word the low six bits of input assignment are the lane index;
    # all higher bits are the word index. For small domains mask unused lanes.
    return ('#include <cstdint>\n#include <cstdio>\nint main() {\n'
            +f' for (uint64_t word=0; word<UINT64_C({words}); ++word) {{\n'
            +'\n'.join(lines)+'\n'
            +f'  const uint64_t mismatch = {values[output]} & UINT64_C(0x{mask:016x});\n'
            +'  if (mismatch) {\n'
            +'   const unsigned lane = static_cast<unsigned>(__builtin_ctzll(mismatch));\n'
            +'   std::printf("FAIL mismatch at %llu\\n", static_cast<unsigned long long>(word*64+lane));\n'
            +'   return 1;\n  }\n }\n'
            +f' std::puts("PASS exhaustive {count}");\n return 0;\n}}\n').encode()


def execute_checker(folder,timeout):
    """Run the freshly compiled checker relative to its own directory.

    board.stage resolves executables with shutil.which before applying cwd;
    it is correct for PATH tools, not for generated local executables.
    """
    binary=folder/'check'
    result={'argv':list(EXEC),'log':'enumerate.log'}
    if not binary.is_file() or binary.is_symlink() or not os.access(binary,os.X_OK):
        return {**result,'status':'unavailable'}
    try:
        with (folder/'enumerate.log').open('wb') as log:
            proc=subprocess.run(EXEC,cwd=folder,stdout=log,stderr=subprocess.STDOUT,
                                timeout=timeout,check=False)
        result.update(status='pass' if proc.returncode==0 else 'fail',
                      returncode=proc.returncode)
    except subprocess.TimeoutExpired:
        result.update(status='timeout')
    except OSError as exc:
        result.update(status='error',error=str(exc))
    return result


def outcome(stage,folder,count):
    replay.equal(stage.get('argv'),EXEC)
    if stage['status']=='pass':
        if not replay.passed(stage,folder,'enumerate',EXEC):
            raise ValueError('enumerator execution missing')
        replay.artifact(folder/'enumerate.log',f'PASS exhaustive {count}\n'.encode())
        return 'equivalent'
    if stage['status']=='fail' and stage.get('returncode')==1:
        replay.equal(stage.get('log'),'enumerate.log')
        log=folder/'enumerate.log'
        if not log.is_file() or log.is_symlink():
            raise ValueError('missing counterexample evidence')
        s=log.read_text()
        prefix='FAIL mismatch at '
        if s.startswith(prefix) and s.endswith('\n') and s[len(prefix):-1].isdigit():
            index=int(s[len(prefix):-1])
            if 0<=index<count:
                return 'counterexample'
        raise ValueError('malformed counterexample transcript')
    return stage['status']


def prove(source,folder,width,inputs,timeout,compiler):
    folder.mkdir()
    (folder/'miter.sv').write_bytes(source)
    export=board.stage(folder,'export',EXPORT,timeout)
    if not replay.passed(export,folder,'export',EXPORT):
        raise RuntimeError('gate elaboration failed')
    gate_bytes=(folder/'gates.json').read_bytes()
    code=generate(json.loads(gate_bytes),width,inputs)
    (folder/'check.cpp').write_bytes(code)
    compiled=board.stage(folder,'compile',COMPILE,timeout)
    if not replay.passed(compiled,folder,'compile',COMPILE):
        raise RuntimeError('exhaustive checker compilation failed')
    binary=(folder/'check').read_bytes()
    stage=execute_checker(folder,timeout)
    count=1<<(width*len(inputs))
    proof={'schema':'g05-exhaustive/1','width':width,'inputs':list(inputs),'assignments':count,
           'compiler':compiler,'source_sha256':routed.sha(source),'gates_sha256':routed.sha(gate_bytes),
           'checker_sha256':routed.sha(code),'binary_sha256':routed.sha(binary),
           'export':export,'compile':compiled,'enumerate':stage,'result':outcome(stage,folder,count)}
    campaign.write_json(folder/'proof.json',proof)
    verify(proof,source,folder,width,inputs,compiler)
    return proof


def verify(proof,source,folder,width,inputs,compiler):
    replay.equal(proof['schema'],'g05-exhaustive/1')
    replay.equal(proof['width'],width)
    replay.equal(proof['inputs'],list(inputs))
    count=1<<(width*len(inputs))
    replay.equal(proof['assignments'],count)
    replay.equal(proof['compiler'],compiler)
    replay.equal(proof['source_sha256'],routed.sha(source))
    replay.artifact(folder/'miter.sv',source)
    if not replay.passed(proof['export'],folder,'export',EXPORT):
        raise ValueError('gate elaboration evidence missing')
    gates=(folder/'gates.json').read_bytes()
    replay.equal(proof['gates_sha256'],routed.sha(gates))
    code=generate(json.loads(gates),width,inputs)
    replay.equal(proof['checker_sha256'],routed.sha(code))
    replay.artifact(folder/'check.cpp',code)
    if not replay.passed(proof['compile'],folder,'compile',COMPILE):
        raise ValueError('checker compilation evidence missing')
    replay.equal(proof['binary_sha256'],routed.sha((folder/'check').read_bytes()))
    replay.equal(proof['result'],outcome(proof['enumerate'],folder,count))
    return proof['result']=='equivalent'
