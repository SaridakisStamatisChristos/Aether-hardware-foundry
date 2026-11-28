`timescale 1ns/1ps
module tb_engine;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,req=0; reg [7:0] op; reg [31:0] a,b;
 wire valid; wire [7:0] status; wire [63:0] result;
 reg [7:0] expected_status; reg [63:0] expected_result;
 integer f,n,scanned;
 engine dut(clk,rst,req,op,a,b,valid,status,result);
 initial begin
  repeat(3) @(negedge clk); rst=0;
  f=$fopen("build/vectors.txt","r"); if(!f) $fatal(1,"missing vectors");
  n=0;
  while(!$feof(f)) begin
   scanned=$fscanf(f,"%h %h %h %h %h\n",op,a,b,expected_status,expected_result);
   if(scanned==5) begin
    req=1; @(negedge clk); req=0;
    if(valid!==1 || status!==expected_status || result!==expected_result)
     $fatal(1,"vector %0d op=%h a=%h b=%h got %h:%h expected %h:%h",n,op,a,b,status,result,expected_status,expected_result);
    @(negedge clk); if(valid!==0) $fatal(1,"valid not cleared"); n=n+1;
   end else if(scanned!=-1) $fatal(1,"malformed vector");
  end
  $fclose(f); if(n<10000) $fatal(1,"too few vectors");
  $display("PASS %0d RTL command vectors",n); $finish;
 end
 initial begin #10000000; $fatal(1,"watchdog"); end
endmodule
