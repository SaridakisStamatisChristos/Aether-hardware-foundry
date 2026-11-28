"""Compose independent generated accelerators behind one framed UART interface."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
from host import board
from host.architecture import Kernel, Architecture
from host.precision import CompactTree
from host.datapath import DatapathTree
from host.benchmark import workload
from host.physical_explore import validate_execution


def parse(config):
    if not isinstance(config,list) or not 2<=len(config)<=16:
        raise ValueError('require 2..16 accelerator entries')
    entries=[]; names=set()
    for e in config:
        if not isinstance(e,dict) or not {'name','kernel','architecture'}<=set(e) or set(e)-{'name','kernel','architecture','lanes'}:
            raise ValueError('invalid accelerator specification')
        n=e['name']; spec=e['kernel']; family=e['architecture']
        if not isinstance(n,str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}',n) or n in names:
            raise ValueError('invalid or duplicate accelerator name')
        if not isinstance(spec,dict): raise ValueError('invalid kernel specification')
        try:
            k=Kernel(**{**spec,'coefficients':tuple(spec.get('coefficients',()))})
        except TypeError as exc:
            raise ValueError('invalid kernel specification') from exc
        if k.width*k.length>32 or k.result_width>64:
            raise ValueError('UART image requires <=32 input and <=64 output bits')
        if family=='folded': a=Architecture(k,'folded',e.get('lanes',1))
        elif 'lanes' in e: raise ValueError('lanes only valid for folded architecture')
        elif family=='tree': a=Architecture(k,'tree',k.length)
        elif family=='compact': a=CompactTree(k,'tree',k.length)
        elif family in ('datapath_source','datapath_width'): a=DatapathTree(k,'tree',k.length,family.split('_')[1])
        else: raise ValueError('unknown architecture')
        entries.append((n,a)); names.add(n)
    return tuple(entries)


def sha(data): return hashlib.sha256(data).hexdigest()


def manifest(entries):
    rows=[{'name':n,'opcode':0x30+i,'packed_width':a.kernel.width*a.kernel.length,
           'result_width':a.kernel.result_width,'two_ports':len(a.kernel.ports)==2} for i,(n,a) in enumerate(entries)]
    payload={'protocol':'ahl-multi-v1','entries':rows,'kernel_sha256':[sha(a.verilog().encode()) for _,a in entries]}
    full=sha(json.dumps(payload,sort_keys=True,separators=(',',':')).encode())
    return {'identity':int(full[:16],16),'entries':rows},full


def sources(entries):
    client,_=manifest(entries)
    src={n:(board.ROOT/'rtl'/n).read_bytes() for n in ('uart.sv','lab_top.sv')}
    width=max(1,(len(entries)-1).bit_length())
    lines=['module multi_dispatch(input wire clk,rst,req, input wire [7:0] op, input wire [31:0] a,b,',
           ' output reg busy,response_valid, output reg [7:0] status, output reg [63:0] result);',f' reg [{width-1}:0] active;']
    for i,(_,a) in enumerate(entries):
        k=a.kernel; pw=k.width*k.length; rw=k.result_width
        src[f'kernel_{i}.sv']=a.verilog().replace('module generated_kernel(',f'module multi_kernel_{i}(',1).encode()
        bad=[]
        if pw<32: bad.append(f'|a[31:{pw}]')
        if len(k.ports)==1: bad.append('b != 0')
        elif pw<32: bad.append(f'|b[31:{pw}]')
        expr=' || '.join(f'({x})' for x in bad) or "1'b0"
        ports=f'.in_a(a[{pw-1}:0])'+(f', .in_b(b[{pw-1}:0])' if len(k.ports)==2 else '')
        lines += [f' wire ready_{i},done_{i};',f' wire [{rw-1}:0] value_{i};',f' wire bad_{i} = {expr};',
                  f" wire start_{i} = !rst && req && !busy && op==8'h{0x30+i:02x} && !bad_{i} && ready_{i};",
                  f' multi_kernel_{i} k{i}(.clk(clk),.rst(rst),.in_valid(start_{i}),.in_ready(ready_{i}),{ports},.result(value_{i}),.out_valid(done_{i}));']
    lines += [' always @(posedge clk) begin','  if(rst) begin busy<=0; active<=0; response_valid<=0; status<=0; result<=0; end',
              '  else begin response_valid<=0;', '   if(busy) begin case(active)']
    for i in range(len(entries)):
        lines.append(f"    {width}'d{i}: if(done_{i}) begin busy<=0; response_valid<=1; status<=0; result<=value_{i}; end")
    lines += ['    default: begin busy<=0; response_valid<=1; status<=3; result<=0; end','   endcase end',
              '   else if(req) begin status<=0; result<=0; case(op)',
              f"    8'h00: begin response_valid<=1; if(a==0 && b==0) result<=64'h{client['identity']:016x}; else status<=2; end"]
    for i in range(len(entries)):
        lines += [f"    8'h{0x30+i:02x}: begin",f'     if(bad_{i}) begin status<=2; response_valid<=1; end',
                  f'     else if(!ready_{i}) begin status<=3; response_valid<=1; end',f"     else begin busy<=1; active<={width}'d{i}; end",'    end']
    lines += ['    default: begin status<=1; response_valid<=1; end','   endcase end','  end',' end','endmodule',
              'module multi_serial_top #(parameter integer CLOCK_HZ=27000000, BAUD=115200, DIV=(CLOCK_HZ+BAUD/2)/BAUD, GAP=DIV*30)',
              ' (input wire clk,rst,uart_rx_pin, output wire uart_tx_pin);',
              ' wire busy,response_valid,req; wire [7:0] status,op; wire [31:0] a,b; wire [63:0] result;',
              ' serial_frontend #(.CLOCK_HZ(CLOCK_HZ),.BAUD(BAUD),.DIV(DIV),.GAP(GAP)) serial_io(clk,rst,uart_rx_pin,uart_tx_pin,busy,response_valid,status,result,req,op,a,b);',
              ' multi_dispatch dispatch(clk,rst,req,op,a,b,busy,response_valid,status,result);','endmodule','']
    src['multi_serial_top.sv']='\n'.join(lines).encode()
    src['top.sv']=(board.BOARD/'top.sv').read_text(encoding='utf-8').replace('lab_top #','multi_serial_top #').encode()
    src['pins.cst']=(board.BOARD/'pins.cst').read_bytes()
    return src


def vectors(entries):
    client,_=manifest(entries)
    yield (0,0,0,0,client['identity']); yield (0,1,0,2,0)
    for op in range(1,256):
        if not 0x30<=op<0x30+len(entries): yield (op,0,0,1,0)
    for i,(_,a) in enumerate(entries):
        pw=a.kernel.width*a.kernel.length
        if pw<32: yield (0x30+i,1<<pw,0,2,0)
        if len(a.kernel.ports)==1: yield (0x30+i,0,1,2,0)
        elif pw<32: yield (0x30+i,0,1<<pw,2,0)
    # Interleave rather than running each accelerator in isolation.
    data=[list(workload(a.kernel,24,42+i)) for i,(_,a) in enumerate(entries)]
    for j in range(24):
        for i,(_,a) in enumerate(entries):
            v=data[i][j]; yield (0x30+i,v['a'],v.get('b',0),0,a.kernel.evaluate(v))


def fixtures(entries):
    client,_=manifest(entries); ident=client['identity']; cmds=list(vectors(entries))
    src=(board.ROOT/'tests/tb_uart.sv').read_text(encoding='utf-8')
    prefix=src[:src.index(' initial begin\n')].replace('module tb_uart;','module tb_multi_uart;').replace(' lab_top #',' multi_serial_top #')
    def calls(rows,task): return [f"  {task}(8'h{o:02x},32'h{a:08x},32'h{b:08x},8'h{s:02x},64'h{r:016x});" for o,a,b,s,r in rows]
    # Exhaust unknown opcodes at dispatch level; one representative over UART.
    uart=[x for x in cmds if x[3]!=1 or x[0]==255]
    uart_lines=[' initial begin','  repeat(5) @(negedge clk); rst=0;',*calls(uart,'exchange'),
                '  make_frame(48,0,0); frame[80]=~frame[80];','  fork send_frame(frame); begin repeat(DIV*100) @(negedge clk); silence; end join',
                '  rst=1; repeat(4) @(negedge clk); rst=0;',f"  exchange(0,0,0,0,64'h{ident:016x});",
                '  $display("PASS multi UART"); $finish;',' end',' initial begin #30000000; $fatal(1,"UART watchdog"); end','endmodule','']
    direct=['`timescale 1ns/1ps','module tb_multi_dispatch;', ' reg clk=0; always #5 clk=~clk;',
            ' reg rst=1,req=0; reg [7:0] op=0; reg [31:0] a=0,b=0;',
            ' wire busy,valid; wire [7:0] status; wire [63:0] result;', ' multi_dispatch dut(clk,rst,req,op,a,b,busy,valid,status,result);',
            ' task command(input [7:0] o,input [31:0] x,y,input [7:0] s,input [63:0] r);',
            ' integer ticks; begin', '  if(busy!==0) $fatal(1,"busy at entry");','  op=o; a=x; b=y; req=1; @(negedge clk); req=0;',
            '  ticks=0; while(valid!==1 && ticks<70) begin',
            '   if(busy!==1) $fatal(1,"lost transaction");',
            '   op=255; a=32\'hffffffff; b=32\'hffffffff; req=1; @(negedge clk); req=0; ticks=ticks+1;',
            '  end','  if(valid!==1 || busy!==0 || status!==s || result!==r) $fatal(1,"incorrect response op=%h",o);',
            '  @(negedge clk); if(valid!==0 || busy!==0) $fatal(1,"duplicate response");',' end endtask',
            ' initial begin','  repeat(3) @(negedge clk); rst=0;',*calls(cmds,'command')]
    for i in range(len(entries)):
        direct += [f"  op=8'h{0x30+i:02x}; a=0; b=0; req=1; @(negedge clk); req=0;",'  if(busy!==1) $fatal(1,"missing acceptance");',
                   '  rst=1; @(negedge clk); rst=0; repeat(70) begin @(negedge clk); if(busy!==0 || valid!==0) $fatal(1,"ghost completion"); end',
                   f"  command(8'h{0x30+i:02x},0,0,0,0);"]
    direct += ['  $display("PASS multi dispatch"); $finish;',' end',' initial begin #30000000; $fatal(1,"dispatch watchdog"); end','endmodule','']
    return {'tb_multi_uart.sv':(prefix+'\n'.join(uart_lines)).encode(),'tb_multi_dispatch.sv':'\n'.join(direct).encode()}


def build(config,out,*,execute=False,seeds=(42,7,101),timeout=600):
    seeds=validate_execution(seeds,timeout,1); entries=parse(config); client,design_hash=manifest(entries)
    src=sources(entries); tb=fixtures(entries)
    out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=False)
    check=out/'verify'; check.mkdir()
    for n,d in {**src,**tb}.items(): (check/n).write_bytes(d)
    (out/'multi_client.py').write_bytes((board.ROOT/'pico/multi_client.py').read_bytes())
    (out/'manifest.json').write_text(json.dumps(client,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    stages={}; rtl=[n for n in src if n.endswith('.sv') and n!='top.sv']
    for top in ('tb_multi_dispatch','tb_multi_uart'):
        c,s=top+'_compile',top+'_simulate'; stages[c]=stages[s]={'status':'not_run'}
        if execute:
            stages[c]=board.stage(check,c,['iverilog','-g2012','-s',top,'-o',top+'.sim',*rtl,top+'.sv'],timeout)
            if stages[c]['status']=='pass': stages[s]=board.stage(check,s,['vvp',top+'.sim'],timeout)
    functional=all(s['status']=='pass' for s in stages.values()); trials=[]; reuse=None
    if not execute or functional:
        for seed in seeds:
            folder=out/str(seed); r=board.build_sources('multi-accelerator',folder,src,execute=execute,timeout=timeout,seed=seed,reuse_map=reuse)
            if r['source_sha256']!={n:sha(d) for n,d in src.items()} or r['seed']!=seed: raise ValueError('trial identity mismatch')
            if execute and reuse is None and r['stages']['map']['status']=='pass' and r.get('mapped_sha256'): reuse=folder
            trials.append(r)
    report={'schema':1,'manifest':client,'design_sha256':design_hash,'config':config,'seeds':list(seeds),
            'verification_sha256':{n:sha(d) for n,d in {**src,**tb}.items()},'stages':stages,'trials':trials,
            'qualified':functional and len(trials)==len(seeds) and all(t['qualified'] for t in trials),'physical_validation':'not_run'}
    (out/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+'\n',encoding='utf-8')
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--config',type=Path,required=True); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--seeds',type=int,nargs='+',default=[42,7,101]); p.add_argument('--timeout',type=int,default=600); p.add_argument('--execute',action='store_true')
    a=p.parse_args(argv); r=build(json.loads(a.config.read_text(encoding='utf-8')),a.out,execute=a.execute,seeds=a.seeds,timeout=a.timeout)
    print(json.dumps(r,indent=2,sort_keys=True)); return int(a.execute and not r['qualified'])


if __name__=='__main__': raise SystemExit(main())
