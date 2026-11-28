`timescale 1ns/1ps
module tb_uart;
 localparam DIV=16;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,rx=1; wire tx;
 lab_top #(.DIV(DIV),.GAP(DIV*30)) dut(clk,rst,rx,tx);
 reg [87:0] frame;
 reg [87:0] observed;
 integer i;
 function [7:0] crc(input [79:0] data);
  reg [7:0] c; integer k,j;
  begin c=0; for(k=0;k<10;k=k+1) begin c=c^data[k*8+:8]; for(j=0;j<8;j=j+1) begin if(c[7]) c=(c<<1)^7; else c=c<<1; end end crc=c; end
 endfunction
 task send_byte(input [7:0] value);
  integer j;
  begin @(negedge clk); rx=0; repeat(DIV) @(negedge clk);
   for(j=0;j<8;j=j+1) begin rx=value[j]; repeat(DIV) @(negedge clk); end
   rx=1; repeat(DIV) @(negedge clk);
  end
 endtask
 task recv_byte(output reg [7:0] value);
  integer j;
  begin wait(tx===0); repeat(DIV+DIV/2) @(negedge clk);
   for(j=0;j<8;j=j+1) begin value[j]=tx; repeat(DIV) @(negedge clk); end
   if(tx!==1) $fatal(1,"bad response stop bit");
  end
 endtask
 task send_frame(input [87:0] f);
  integer j; begin for(j=0;j<11;j=j+1) send_byte(f[j*8+:8]); end
 endtask
 task receive_frame;
  integer j; reg [7:0] byteval;
  begin for(j=0;j<11;j=j+1) begin recv_byte(byteval); observed[j*8+:8]=byteval; end end
 endtask
 task make_frame(input [7:0] op,input [31:0] a,b);
  begin frame[79:0]={b,a,op,8'ha5}; frame[87:80]=crc(frame[79:0]); end
 endtask
 task exchange(input [7:0] op,input [31:0] a,b,input [7:0] status,input [63:0] result);
  begin make_frame(op,a,b);
   fork send_frame(frame); receive_frame; join
   if(observed[79:0]!=={result,status,8'h5a} || observed[87:80]!==crc(observed[79:0])) $fatal(1,"bad response op=%h observed=%h",op,observed);
   repeat(DIV*3) @(negedge clk);
  end
 endtask
 task silence;
  integer j; begin for(j=0;j<DIV*150;j=j+1) begin @(negedge clk); if(tx!==1) $fatal(1,"unexpected response"); end end
 endtask
 initial begin
  repeat(5) @(negedge clk); rst=0;
  exchange(0,0,0,0,64'h10048574c);
  exchange(1,32'hffffffff,32'hffffffff,0,64'hfffffffe00000001);
  exchange(2,32'h80008000,32'h80008000,0,64'h80000000);
  exchange(2,32'h80008000,32'h7fff7fff,0,64'hffffffff80010000);
  exchange(3,32'hffffffff,0,0,32);
  exchange(16,0,32'h1005,0,0); exchange(17,0,0,0,0); exchange(18,0,0,0,64'h0000100500000001); exchange(19,0,0,0,5);
  exchange(255,0,0,1,0); exchange(16,64,0,2,0);
  make_frame(16,0,32'h1009); frame[80]=~frame[80];
  fork send_frame(frame); begin repeat(DIV*100) @(negedge clk); silence; end join
  exchange(21,0,0,0,32'h1005);
  send_byte(8'ha5); send_byte(16); repeat(DIV*40) @(negedge clk);
  exchange(0,0,0,0,64'h10048574c);
  // Framing error mid-packet, then recover with idle gap.
  send_byte(8'ha5); @(negedge clk); rx=0; repeat(DIV*10) @(negedge clk); rx=1; repeat(DIV*40) @(negedge clk);
  exchange(0,0,0,0,64'h10048574c);
  rst=1; repeat(4) @(negedge clk); rst=0;
  exchange(21,0,0,0,0); exchange(20,0,0,0,0);
  // Reset abandons a partial frame and any response already in flight.
  send_byte(8'ha5); send_byte(16);
  rst=1; repeat(4) @(negedge clk); rst=0;
  exchange(0,0,0,0,64'h10048574c);
  make_frame(0,0,0);
  fork
   send_frame(frame);
   begin wait(tx===0); @(negedge clk); rst=1; repeat(DIV*12) @(negedge clk); rst=0; end
  join
  silence;
  exchange(0,0,0,0,64'h10048574c);
  $display("PASS UART end-to-end checks"); $finish;
 end
 initial begin #10000000; $fatal(1,"UART watchdog"); end
endmodule
