`timescale 1ns/1ps
module tb_engine;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,req=0; reg [7:0] op; reg [31:0] a,b;
 wire valid; wire [7:0] status; wire [63:0] result;
 reg [7:0] expected_status; reg [63:0] expected_result;
 integer f,n,scanned;
`ifdef AHL_PIPELINED_CPU
 wire busy;
 engine_pipeline dut(clk,rst,req,op,a,b,valid,status,result,busy);
 // Compare each completed transaction against the unmodified reference RTL,
 // not just against the shared Python stimulus generator.
 wire oracle_valid;
 wire [7:0] oracle_status;
 wire [63:0] oracle_result;
 reg [7:0] oracle_status_q;
 reg [63:0] oracle_result_q;
 engine oracle(clk,rst,req,op,a,b,oracle_valid,oracle_status,oracle_result);
`else
 engine dut(clk,rst,req,op,a,b,valid,status,result);
`endif
 initial begin
  repeat(3) @(negedge clk); rst=0;
  f=$fopen("build/vectors.txt","r"); if(!f) $fatal(1,"missing vectors");
  n=0;
  while(!$feof(f)) begin
   scanned=$fscanf(f,"%h %h %h %h %h\n",op,a,b,expected_status,expected_result);
   if(scanned==5) begin
    req=1; @(negedge clk); req=0;
`ifdef AHL_PIPELINED_CPU
    if(busy!==1 || valid!==0) $fatal(1,"pipeline did not accept command");
    if(oracle_valid!==1) $fatal(1,"vector %0d reference response missing",n);
    oracle_status_q=oracle_status;
    oracle_result_q=oracle_result;
    if(oracle_status_q!==expected_status || oracle_result_q!==expected_result)
     $fatal(1,"vector %0d reference disagrees with model",n);
    // Inputs belong to the caller again immediately after acceptance.
    op=255; a=32'hdeadbeef; b=32'hcafebabe;
    repeat(2) begin @(negedge clk); if(busy!==1 || valid!==0) $fatal(1,"early response"); end
    @(negedge clk); if(busy!==0) $fatal(1,"busy after response");
    if(oracle_valid!==0 || status!==oracle_status_q || result!==oracle_result_q)
     $fatal(1,"vector %0d pipeline/reference mismatch got %h:%h expected %h:%h",n,status,result,oracle_status_q,oracle_result_q);
`endif
    if(valid!==1 || status!==expected_status || result!==expected_result)
     $fatal(1,"vector %0d op=%h a=%h b=%h got %h:%h expected %h:%h",n,op,a,b,status,result,expected_status,expected_result);
    @(negedge clk); if(valid!==0) $fatal(1,"valid not cleared"); n=n+1;
   end else if(scanned!=-1) $fatal(1,"malformed vector");
  end
  $fclose(f); if(n<10000) $fatal(1,"too few vectors");
  $display("PASS %0d RTL command vectors",n); $finish;
 end
 initial begin #30000000; $fatal(1,"watchdog"); end
endmodule
