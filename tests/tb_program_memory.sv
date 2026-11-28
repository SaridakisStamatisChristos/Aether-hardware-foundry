`timescale 1ns/1ps
module tb_program_memory;
 reg clk=0; always #5 clk=~clk;
 reg rst=1, req=0;
 reg [7:0] op=0;
 reg [31:0] a=0,b=0;
 wire valid; wire [7:0] status; wire [63:0] result;
 integer i;
`ifdef AHL_PIPELINED_CPU
 wire busy;
 engine_pipeline dut(clk,rst,req,op,a,b,valid,status,result,busy);
`else
 engine dut(clk,rst,req,op,a,b,valid,status,result);
`endif
 task command(input [7:0] o,input [31:0] x,y,input [7:0] s,input [63:0] r);
  begin
   op=o; a=x; b=y; req=1;
   @(negedge clk);
`ifdef AHL_PIPELINED_CPU
   req=0;
   repeat(3) @(negedge clk);
   if(busy!==0) $fatal(1,"memory command stuck busy");
`endif
   if(valid!==1 || status!==s || result!==r)
      $fatal(1,"memory command %h %h %h expected %h:%h got %h:%h",o,x,y,s,r,status,result);
   req=0;
  end
 endtask
 initial begin
  repeat(3) @(negedge clk); rst=0;
  for(i=0;i<64;i=i+1) command(21,i,0,0,0);
  for(i=0;i<64;i=i+1) command(16,i,32'h1000+i,0,0);
  command(17,0,0,0,0); // protocol reset preserves memory
  for(i=0;i<64;i=i+1) begin
   command(21,63-i,0,0,64'h1000+63-i);
   command(18,0,0,0,((64'h1000+i)<<32)|((i+1)%64));
   command(19,0,0,0,i);
  end
  // A write coincident with physical reset must not resurrect stale memory.
  rst=1; req=1; op=16; a=63; b=32'hffff;
  @(negedge clk); rst=0; req=0;
  for(i=0;i<64;i=i+1) command(21,i,0,0,0);
  command(16,0,65536,2,0); command(16,64,1,2,0);
  command(21,0,0,0,0); command(21,63,0,0,0);
  command(16,63,32'h1007,0,0); command(16,0,32'h903f,0,0);
  command(18,0,0,0,64'h0000903f0000003f);
  command(21,0,0,0,64'h903f);
  command(18,0,0,0,64'h0000100700000000);
  command(19,0,0,0,7);
  // Repeated reset clears validity even after partial reload.
  rst=1; @(negedge clk); rst=0;
  command(21,63,0,0,0); command(18,0,0,0,64'h100);
  $display("PASS program memory lifecycle"); $finish;
 end
 initial begin #100000; $fatal(1,"memory watchdog"); end
endmodule
