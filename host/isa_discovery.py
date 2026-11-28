"""Discover one workload-specific AHL-16 fused register instruction (opcode E)."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import random
from host import board
from host.assembler import assemble, disassemble
from host.model import Model
from host.physical_explore import validate_execution
from pico.protocol import PING, LOAD, RESET, STEP, REG, STATE, MEM, ldi, rr, shift

OPS = {2: '+', 3: '-', 4: '^', 5: '&', 6: '|'}


def programs(corpus):
    if not isinstance(corpus,list) or not 1<=len(corpus)<=128 or any(not isinstance(s,str) or len(s)>8192 for s in corpus):
        raise ValueError('require 1..128 bounded assembly programs')
    out=[assemble(s) for s in corpus]
    for p in out:
        if not p or p[-1]!=0 or any(w==0 or w>>12 in (9,10) or disassemble(w).startswith('.word') for w in p[:-1]):
            raise ValueError('require legal straight-line program with exactly one terminal HALT')
    return out


def rewrite(p,pair):
    out=[]; i=0
    while i<len(p):
        w=p[i]
        if i+1<len(p) and (w>>12,p[i+1]>>12)==pair and (w&4095)==(p[i+1]&4095) and w&63==0:
            out.append(0xe000|(w&4095)); i+=2
        else:
            out.append(w); i+=1
    return out


def choose(ps):
    scores=[(sum(len(p)-len(rewrite(p,pair)) for p in ps),pair) for pair in itertools.product(OPS,repeat=2)]
    saved,pair=min(scores,key=lambda x:(-x[0],x[1]))
    if not saved: raise ValueError('no fusible adjacent register operations')
    return pair,[{'pair':list(p),'saved':n} for n,p in scores]


def alu(op,x,y):
    return {2:x+y,3:x-y,4:x^y,5:x&y,6:x|y}[op]&65535


def fuse(pair,x,y,alias):
    t=alu(pair[0],x,y)
    return alu(pair[1],t,t if alias else y)


class Extended(Model):
    def __init__(self,pair,identity):
        self.pair=pair; self.identity=identity; super().__init__()

    def step(self):
        if self.halt or self.mem[self.pc]>>12!=14 or self.mem[self.pc]&63:
            return super().step()
        w=self.mem[self.pc]; rd=(w>>9)&7; rs=(w>>6)&7
        self.r[rd]=fuse(self.pair,self.r[rd],self.r[rs],rd==rs)
        self.pc=(self.pc+1)%64
        return w<<32|self.state()

    def execute(self,op,a=0,b=0):
        if op==PING and a==b==0: return 0,self.identity
        return super().execute(op,a,b)


def run_program(model,p):
    for i,w in enumerate(p): model.mem[i]=w
    for _ in p: model.step()
    if not model.halt or model.fault: raise AssertionError('program failed')
    return tuple(model.r)


def sources(pair):
    engine=(board.ROOT/'rtl/engine_pipeline.sv').read_text(encoding='utf-8')
    identity=int(hashlib.sha256(('ahl-fusion-v1:'+str(pair)+'\n'+engine).encode()).hexdigest()[:16],16)
    def replace(src,old,new):
        if src.count(old)!=1: raise ValueError('reference RTL anchor mismatch')
        return src.replace(old,new)
    logic=f" wire [15:0] fused_first = lhs {OPS[pair[0]]} rhs;\n wire [15:0] fused_second = fused_first {OPS[pair[1]]} ((rd==rs) ? fused_first : rhs);\n"
    engine=replace(engine,' reg legal;',logic+' reg legal;')
    engine=replace(engine,'    13: legal=',"    14: begin legal=(ins[5:0]==0); write_reg=1; write_value=fused_second; end\n    13: legal=")
    engine=replace(engine,"64'h000000010048574c",f"64'h{identity:016x}")
    src=board.source_inputs('cpu-pipelined'); src['engine_pipeline.sv']=engine.encode()
    return src,identity


def fixture(pair,identity,ps,rewritten):
    m=Model() if pair is None else Extended(pair,identity); rows=[]
    def cmd(op,a=0,b=0):
        s,r=m.execute(op,a,b); rows.append(f'{op:02x} {a:08x} {b:08x} {s:02x} {r:016x}')
    def load(p):
        cmd(RESET)
        for i,w in enumerate(p): cmd(LOAD,i,w); cmd(MEM,i)
        for _ in p: cmd(STEP)
        cmd(STATE)
        for i in range(8): cmd(REG,i)
    for op in range(256): cmd(op)
    for p,q in zip(ps,rewritten): load(p); load(q)
    # Every E encoding, including every reserved low-bit pattern and all aliases.
    for w in range(0xe000,0xf000): load([w,0])
    rng=random.Random(741852)
    for rd,rs in itertools.product(range(8),repeat=2):
        scratch=next(i for i in range(8) if i not in (rd,rs))
        for x,y in [(0,0),(65535,1),(32768,32767),(65535,65535)]+[(rng.randrange(65536),rng.randrange(65536)) for _ in range(4)]:
            def init(r,v): return [ldi(r,v>>8),shift(7,r,8),ldi(scratch,v&255),rr(6,r,scratch)]
            p=init(rd,x)+(init(rs,y) if rs!=rd else [])+[0xe000|rd<<9|rs<<6,0]
            load(p)
    return ('\n'.join(rows)+'\n').encode()


def testbench():
    return '''`timescale 1ns/1ps
module tb_fused;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,req=0; reg [7:0] op; reg [31:0] a,b;
 wire valid,busy; wire [7:0] status; wire [63:0] result;
 reg [7:0] es; reg [63:0] er; integer f,n,scanned;
 engine_pipeline dut(clk,rst,req,op,a,b,valid,status,result,busy);
 initial begin
  repeat(3) @(negedge clk); rst=0;
  f=$fopen("vectors.txt","r"); if(!f) $fatal(1,"missing vectors"); n=0;
  while(!$feof(f)) begin
   scanned=$fscanf(f,"%h %h %h %h %h\\n",op,a,b,es,er);
   if(scanned==5) begin
    req=1; @(negedge clk); req=0;
    if(busy!==1 || valid!==0) $fatal(1,"missing acceptance");
    op=255; a=32'hdeadbeef; b=32'hcafebabe;
    repeat(2) begin @(negedge clk); if(busy!==1 || valid!==0) $fatal(1,"early response"); end
    @(negedge clk); if(busy!==0 || valid!==1 || status!==es || result!==er) $fatal(1,"vector %0d mismatch",n);
    @(negedge clk); if(valid!==0) $fatal(1,"duplicate response"); n=n+1;
   end else if(scanned!=-1) $fatal(1,"malformed vector");
  end
  $fclose(f); if(n<10000) $fatal(1,"too few vectors"); $display("PASS %0d fused CPU vectors",n); $finish;
 end
 initial begin #30000000; $fatal(1,"watchdog"); end
endmodule
'''.encode()


def uart_fixture(pair,identity):
    src=(board.ROOT/'tests/tb_uart.sv').read_text(encoding='utf-8')
    src=src.replace("64'h10048574c",f"64'h{identity:016x}")
    marker='  $display("PASS UART end-to-end checks"); $finish;'
    if src.count(marker)!=1: raise ValueError('UART fixture anchor mismatch')
    p=[ldi(0,511),ldi(1,7),0xe040,0]
    m=Extended(pair,identity); cmds=[(RESET,0,0)]+[(LOAD,i,w) for i,w in enumerate(p)]+[(STEP,0,0)]*len(p)+[(REG,0,0),(REG,1,0),(STATE,0,0)]
    lines=[]
    for op,a,b in cmds:
        status,result=m.execute(op,a,b)
        lines.append(f"  exchange(8'h{op:02x},32'h{a:08x},32'h{b:08x},8'h{status:02x},64'h{result:016x});")
    return src.replace(marker,'\n'.join(lines)+'\n'+marker).encode()


def build(corpus,out,*,execute=False,seeds=(42,7,101),timeout=600,pair=None,baseline=False):
    seeds=validate_execution(seeds,timeout,1); ps=programs(corpus)
    if type(baseline) is not bool or (baseline and pair is not None):
        raise ValueError('invalid baseline/extension selection')
    if baseline:
        scores=[]; qs=ps
        src=board.source_inputs('cpu-pipelined'); identity=0x10048574c
        uart=(board.ROOT/'tests/tb_uart.sv').read_bytes()
    else:
        if pair is None:
            pair,scores=choose(ps)
        else:
            if not isinstance(pair,tuple) or len(pair)!=2 or any(type(op) is not int or op not in OPS for op in pair):
                raise ValueError('invalid forced pair')
            scores=[{'pair':list(p),'saved':sum(len(q)-len(rewrite(q,p)) for q in ps)} for p in itertools.product(OPS,repeat=2)]
        qs=[rewrite(p,pair) for p in ps]; src,identity=sources(pair)
        for p,q in zip(ps,qs):
            if run_program(Model(),p)!=run_program(Extended(pair,identity),q): raise AssertionError('rewrite mismatch')
        uart=uart_fixture(pair,identity)
    vectors=fixture(pair,identity,ps,qs); tb=testbench()
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=False); check=out/'verify'; check.mkdir()
    for n,d in {**src,'vectors.txt':vectors,'tb_fused.sv':tb,'tb_uart.sv':uart}.items(): (check/n).write_bytes(d)
    stages={n:{'status':'not_run'} for n in ('compile','simulate','uart_compile','uart_simulate')}
    if execute:
        stages['compile']=board.stage(check,'compile',['iverilog','-g2012','-s','tb_fused','-o','sim','engine_pipeline.sv','tb_fused.sv'],timeout)
        if stages['compile']['status']=='pass': stages['simulate']=board.stage(check,'simulate',['vvp','sim'],timeout)
        stages['uart_compile']=board.stage(check,'uart_compile',['iverilog','-g2012','-s','tb_uart','-o','uart.sim','uart.sv','lab_top.sv','engine_pipeline.sv','tb_uart.sv'],timeout)
        if stages['uart_compile']['status']=='pass': stages['uart_simulate']=board.stage(check,'uart_simulate',['vvp','uart.sim'],timeout)
    functional=all(s['status']=='pass' for s in stages.values()); trials=[]; reuse=None
    if not execute or functional:
        for seed in seeds:
            folder=out/str(seed); r=board.build_sources('cpu-pipelined' if baseline else 'fused-cpu',folder,src,execute=execute,timeout=timeout,seed=seed,reuse_map=reuse)
            if r['source_sha256']!={n:hashlib.sha256(d).hexdigest() for n,d in src.items()} or r['seed']!=seed: raise ValueError('trial identity mismatch')
            if execute and reuse is None and r['stages']['map']['status']=='pass' and r.get('mapped_sha256'): reuse=folder
            trials.append(r)
    report={'schema':1,'pair':list(pair) if pair is not None else None,'scores':scores,'identity':identity,'original_programs':ps,'rewritten_programs':qs,
            'original_steps':sum(map(len,ps)),'rewritten_steps':sum(map(len,qs)),'vectors':len(vectors.splitlines()),'vector_sha256':hashlib.sha256(vectors).hexdigest(),
            'stages':stages,'trials':trials,'qualified':functional and len(trials)==len(seeds) and all(t['qualified'] for t in trials),'physical_validation':'not_run'}
    (out/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+'\n',encoding='utf-8')
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--corpus',type=Path,required=True); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--seeds',type=int,nargs='+',default=[42,7,101]); p.add_argument('--timeout',type=int,default=600); p.add_argument('--execute',action='store_true')
    a=p.parse_args(argv); r=build(json.loads(a.corpus.read_text(encoding='utf-8')),a.out,execute=a.execute,seeds=a.seeds,timeout=a.timeout)
    print(json.dumps(r,indent=2,sort_keys=True)); return int(a.execute and not r['qualified'])


if __name__=='__main__': raise SystemExit(main())
