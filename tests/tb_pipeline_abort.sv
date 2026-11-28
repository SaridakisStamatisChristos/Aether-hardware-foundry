`timescale 1ns/1ps
module tb_pipeline_abort;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,req=0; reg [7:0] op=0; reg [31:0] a=0,b=0;
 wire valid,busy; wire [7:0] status; wire [63:0] result;
 engine_pipeline dut(clk,rst,req,op,a,b,valid,status,result,busy);
 integer phase;
 task start(input [7:0] o,input [31:0] x,y);
  begin
   if(busy!==0) $fatal(1,"start when busy");
   op=o; a=x; b=y; req=1; @(negedge clk); req=0;
   if(busy!==1 || valid!==0) $fatal(1,"missing acceptance");
  end
 endtask
 task finish_cmd(input [7:0] s,input [63:0] r);
  begin
   repeat(2) begin @(negedge clk); if(busy!==1 || valid!==0) $fatal(1,"early result"); end
   @(negedge clk);
   if(busy!==0 || valid!==1 || status!==s || result!==r) $fatal(1,"incorrect response: %h:%h",status,result);
  end
 endtask
 initial begin
  repeat(3) @(negedge clk); rst=0;
  // Reset during each in-flight stage: no ghost response, no stale program word.
  for(phase=0;phase<3;phase=phase+1) begin
   start(16,3,32'h1009); finish_cmd(0,0);
   start(16,3,32'h1007); repeat(phase) @(negedge clk);
   rst=1; req=1; op=16; a=4; b=32'h1008;
   @(negedge clk); rst=0; req=0;
   repeat(5) begin @(negedge clk); if(busy!==0 || valid!==0) $fatal(1,"ghost completion after reset"); end
   start(21,3,0); finish_cmd(0,0);
   start(21,4,0); finish_cmd(0,0);
   start(20,0,0); finish_cmd(0,0);
  end
  // Request asserted while busy must neither overwrite latched input nor queue.
  start(1,32'hffffffff,32'hffffffff);
  req=1; op=16; a=7; b=32'h1234;
  finish_cmd(0,64'hfffffffe00000001); req=0;
  repeat(5) begin @(negedge clk); if(busy!==0 || valid!==0) $fatal(1,"unexpected queued request"); end
  start(21,7,0); finish_cmd(0,0);
  start(0,0,0); finish_cmd(0,64'h10048574c);
  $display("PASS pipeline reset and busy lifecycle"); $finish;
 end
 initial begin #100000; $fatal(1,"pipeline watchdog"); end
endmodule
