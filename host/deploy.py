"""Generate a standalone UART-controlled kernel image and end-to-end RTL fixture."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from host.architecture import Kernel, Architecture
from host.precision import CompactTree
from host.benchmark import workload
from host.foundry import run_tool, netlist_metrics
from pico.kernel_client import RUN

ROOT=Path(__file__).resolve().parents[1]


def identity(a):
    return int.from_bytes(hashlib.sha256(a.verilog().encode()).digest()[:8],'big')


def wrapper(a):
    k=a.kernel; pw=k.width*k.length; rw=k.result_width
    if pw>32 or rw>64: raise ValueError('UART image requires <=32 packed bits per input and <=64 output bits')
    ident=identity(a)
    invalid=[]
    if pw<32: invalid.append(f'|a[31:{pw}]')
    if len(k.ports)==2:
        if pw<32: invalid.append(f'|b[31:{pw}]')
    else: invalid.append('b != 0')
    bad=' || '.join(f'({s})' for s in invalid) or "1'b0"
    ports=f'.in_a(a[{pw-1}:0])'+(f', .in_b(b[{pw-1}:0])' if len(k.ports)==2 else '')
    return f'''module kernel_serial_top #(parameter integer CLOCK_HZ=27000000, BAUD=115200,
 parameter integer DIV=(CLOCK_HZ+BAUD/2)/BAUD, GAP=DIV*30)
 (input wire clk, rst, uart_rx_pin, output wire uart_tx_pin);
 wire req, ready, done;
 reg busy, response_valid;
 wire [7:0] op; reg [7:0] status;
 wire [31:0] a,b; reg [63:0] result;
 wire [{rw-1}:0] kernel_result;
 wire invalid_args = {bad};
 wire start = req && !busy && op==8'h{RUN:02x} && !invalid_args && ready;
 serial_frontend #(.CLOCK_HZ(CLOCK_HZ),.BAUD(BAUD),.DIV(DIV),.GAP(GAP)) serial_io
 (clk,rst,uart_rx_pin,uart_tx_pin,busy,response_valid,status,result,req,op,a,b);
 generated_kernel kernel(.clk(clk),.rst(rst),.in_valid(start),.in_ready(ready),{ports},.result(kernel_result),.out_valid(done));
 always @(posedge clk) begin
   if(rst) begin busy<=0; response_valid<=0; status<=0; result<=0; end
   else begin
     response_valid<=0;
     if(busy) begin
       if(done) begin busy<=0; response_valid<=1; status<=0; result<=kernel_result; end
     end else if(req) begin
       result<=0; status<=0;
       case(op)
         8'h00: begin response_valid<=1; if(a==0 && b==0) result<=64'h{ident:016x}; else status<=2; end
         8'h{RUN:02x}: begin
           if(invalid_args) begin status<=2; response_valid<=1; end
           else if(!ready) begin status<=3; response_valid<=1; end
           else busy<=1;
         end
         default: begin status<=1; response_valid<=1; end
       endcase
     end
   end
 end
endmodule
'''


def fixture(a):
    # Reuse the previously authored UART waveform driver, not its CPU-specific body.
    src=(ROOT/'tests/tb_uart.sv').read_text(); start=src.index(' initial begin\n'); prefix=src[:start].replace('module tb_uart;','module tb_uart_kernel;').replace(' lab_top #',' kernel_serial_top #')
    k=a.kernel; ident=identity(a); pw=k.width*k.length
    lines=[' initial begin','  repeat(5) @(negedge clk); rst=0;',f"  exchange(0,0,0,0,64'h{ident:016x});",'  exchange(0,1,0,2,0);','  exchange(255,0,0,1,0);']
    if pw<32: lines.append(f"  exchange(48,32'h{1<<pw:x},0,2,0);")
    if len(k.ports)==1: lines.append('  exchange(48,0,1,2,0);')
    elif pw<32: lines.append(f"  exchange(48,0,32'h{1<<pw:x},2,0);")
    for v in workload(k,12,42): lines.append(f"  exchange(48,32'h{v['a']:x},32'h{v.get('b',0):x},0,64'h{k.evaluate(v):x});")
    lines += ['  make_frame(48,0,0); frame[80]=~frame[80];','  fork send_frame(frame); begin repeat(DIV*100) @(negedge clk); silence; end join','  rst=1; repeat(4) @(negedge clk); rst=0;',f"  exchange(0,0,0,0,64'h{ident:016x});",'  exchange(48,0,0,0,0);','  $display("PASS generated UART kernel"); $finish;',' end',' initial begin #10000000; $fatal(1,"UART watchdog"); end','endmodule','']
    return prefix+'\n'.join(lines)


def build(a,out,*,execute=False,timeout=120):
    if type(timeout) is not int or not 1<=timeout<=3600: raise ValueError('invalid timeout')
    k=a.kernel; top=wrapper(a); tb=fixture(a); out=Path(out).resolve(); out.mkdir(parents=True,exist_ok=False)
    sources={'kernel.sv':a.verilog(),'kernel_serial_top.sv':top,'tb_uart_kernel.sv':tb,'uart.sv':(ROOT/'rtl/uart.sv').read_text(),'lab_top.sv':(ROOT/'rtl/lab_top.sv').read_text()}
    for name,src in sources.items(): (out/name).write_bytes(src.encode('utf-8'))
    # Bundle just the controller dependencies. Run client interactively on Pico; no CPU demo.
    for name in ('kernel_client.py','protocol.py','main.py'):
        text=(ROOT/'pico'/name).read_text()
        if name=='main.py': text=text[:text.index("if __name__ == '__main__':")]
        (out/name).write_bytes(text.encode('utf-8'))
    manifest={'identity':identity(a),'packed_width':k.width*k.length,'result_width':k.result_width,'two_ports':len(k.ports)==2}
    (out/'run_kernel.py').write_bytes(('from main import call\nfrom kernel_client import KernelClient\nclient = KernelClient(call, **'+repr(manifest)+')\nprint(client.run(0))\n').encode('utf-8'))
    report={'schema':1,'architecture':a.name,'kernel':asdict(k),'client':manifest,'sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir())},'stages':{s:{'status':'not_run'} for s in ('compile','simulate','synthesize')}}
    if execute:
        rtl=['uart.sv','lab_top.sv','kernel.sv','kernel_serial_top.sv']; stages=report['stages']
        stages['compile']=run_tool(out,'iverilog',['-g2012','-s','tb_uart_kernel','-o','sim',*rtl,'tb_uart_kernel.sv'],timeout)
        if stages['compile']['status']=='pass': stages['simulate']=run_tool(out,'vvp',['sim'],timeout)
        stages['synthesize']=run_tool(out,'yosys',['-p','read_verilog -sv '+' '.join(rtl)+'; synth -top kernel_serial_top; check -assert; write_json netlist.json'],timeout)
        if stages['synthesize']['status']=='pass':
            try: stages['synthesize']['netlist']=netlist_metrics(out/'netlist.json','kernel_serial_top')
            except (OSError,ValueError,TypeError,KeyError) as exc: stages['synthesize'].update(status='error',error=str(exc))
    (out/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--kind',choices=['dot','squares','fir'],default='dot'); p.add_argument('--width',type=int,default=8); p.add_argument('--length',type=int,default=4); p.add_argument('--unsigned',action='store_true'); p.add_argument('--fraction',type=int,default=0); p.add_argument('--output-width',type=int); p.add_argument('--coefficients',type=int,nargs='*',default=[]); p.add_argument('--architecture',choices=['folded','tree','compact'],default='compact'); p.add_argument('--lanes',type=int,default=1); p.add_argument('--out',required=True); p.add_argument('--execute',action='store_true'); p.add_argument('--timeout',type=int,default=120)
    a=p.parse_args(); k=Kernel(a.kind,a.width,a.length,not a.unsigned,a.fraction,a.output_width,tuple(a.coefficients)); arch=CompactTree(k,'tree',k.length) if a.architecture=='compact' else Architecture(k,a.architecture,a.lanes if a.architecture=='folded' else k.length)
    r=build(arch,a.out,execute=a.execute,timeout=a.timeout); print(json.dumps(r,indent=2)); return int(a.execute and any(s['status']!='pass' for s in r['stages'].values()))

if __name__=='__main__': raise SystemExit(main())
