`timescale 1ns/1ps
module tb_uart_kernel;
 localparam DIV=16;
 reg clk=0; always #5 clk=~clk;
 reg rst=1,rx=1; wire tx;
 kernel_serial_top #(.DIV(DIV),.GAP(DIV*30)) dut(clk,rst,rx,tx);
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
  exchange(0,0,0,0,64'ha1e64b8210d0ff91);
  exchange(0,1,0,2,0);
  exchange(255,0,0,1,0);
  exchange(48,32'h80007f80,32'h8080007f,0,64'h80);
  exchange(48,32'h8080007f,32'h7f808000,0,64'h80);
  exchange(48,32'h7f808000,32'h7f8080,0,64'h80);
  exchange(48,32'h7f8080,32'h80007f80,0,64'h80);
  exchange(48,32'h80007f80,32'h8080007f,0,64'h80);
  exchange(48,32'h8080007f,32'h7f808000,0,64'h80);
  exchange(48,32'h7f808000,32'h7f8080,0,64'h80);
  exchange(48,32'h7f8080,32'h80007f80,0,64'h80);
  exchange(48,32'h80007f80,32'h8080007f,0,64'h80);
  exchange(48,32'h8080007f,32'h7f808000,0,64'h80);
  exchange(48,32'h7f808000,32'h7f8080,0,64'h80);
  exchange(48,32'h7f8080,32'h80007f80,0,64'h80);
  make_frame(48,0,0); frame[80]=~frame[80];
  fork send_frame(frame); begin repeat(DIV*100) @(negedge clk); silence; end join
  rst=1; repeat(4) @(negedge clk); rst=0;
  exchange(0,0,0,0,64'ha1e64b8210d0ff91);
  exchange(48,0,0,0,0);
  $display("PASS generated UART kernel"); $finish;
 end
 initial begin #10000000; $fatal(1,"UART watchdog"); end
endmodule
