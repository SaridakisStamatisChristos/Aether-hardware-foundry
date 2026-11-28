module serial_frontend #(parameter integer CLOCK_HZ=27000000, BAUD=115200,
 parameter integer DIV=(CLOCK_HZ+BAUD/2)/BAUD, GAP=DIV*30)
 (input wire clk, rst, uart_rx_pin, output wire uart_tx_pin,
  input wire engine_busy, response_valid, input wire [7:0] status, input wire [63:0] result,
  output reg req, output wire [7:0] op, output wire [31:0] a,b);
 function [7:0] crc_byte(input [7:0] old,input [7:0] value);
   integer i; reg [7:0] c;
   begin c=old^value; for(i=0;i<8;i=i+1) c=c[7]?((c<<1)^8'h07):(c<<1); crc_byte=c; end
 endfunction
 function [7:0] crc_packet(input [79:0] packet);
   integer i; reg [7:0] c;
   begin c=0; for(i=0;i<10;i=i+1) c=crc_byte(c,packet[i*8+:8]); crc_packet=c; end
 endfunction
 wire rx_valid,rx_bad; wire [7:0] rx_data;
 uart_rx #(.DIV(DIV)) rx_unit(clk,rst,uart_rx_pin,rx_valid,rx_data,rx_bad);
 reg [79:0] incoming;
 reg [3:0] rx_index;
 reg [7:0] rx_crc;
 integer gap_count;
 assign op=incoming[15:8]; assign a=incoming[47:16]; assign b=incoming[79:48];
 reg [87:0] outgoing;
 reg [3:0] send_index;
 reg sending;
 wire tx_busy;
 wire tx_start=sending&&!tx_busy;
 wire [7:0] tx_data=outgoing[7:0];
 uart_tx #(.DIV(DIV)) tx_unit(clk,rst,tx_start,tx_data,uart_tx_pin,tx_busy);
 wire [79:0] payload={result,status,8'h5a};
 always @(posedge clk) begin
  if(rst) begin incoming<=0; rx_index<=0; rx_crc<=0; gap_count<=0; req<=0; outgoing<=0; send_index<=0; sending<=0; end
  else begin
   req<=0;
   if(sending||tx_busy||req||response_valid||engine_busy) begin rx_index<=0; gap_count<=0; end
   else if(rx_bad) begin rx_index<=0; gap_count<=0; end
   else if(rx_valid) begin
     gap_count<=0;
     if(rx_index==0) begin if(rx_data==8'ha5) begin incoming[7:0]<=rx_data; rx_crc<=crc_byte(0,rx_data); rx_index<=1; end end
     else if(rx_index==10) begin if(rx_data==rx_crc) req<=1; rx_index<=0; end
     else begin incoming[rx_index*8+:8]<=rx_data; rx_crc<=crc_byte(rx_crc,rx_data); rx_index<=rx_index+1'b1; end
   end else if(rx_index!=0) begin
     if(gap_count>=GAP-1) begin rx_index<=0; gap_count<=0; end else gap_count<=gap_count+1;
   end
   if(response_valid) begin outgoing<={crc_packet(payload),payload}; sending<=1; send_index<=0; end
   else if(tx_start) begin outgoing<={8'b0,outgoing[87:8]}; if(send_index==10) sending<=0; else send_index<=send_index+1'b1; end
  end
 end
endmodule

module lab_top #(parameter integer CLOCK_HZ=27000000, BAUD=115200,
 parameter integer DIV=(CLOCK_HZ+BAUD/2)/BAUD, GAP=DIV*30)
 (input wire clk, rst, uart_rx_pin, output wire uart_tx_pin);
 wire req, response_valid; wire [7:0] op,status; wire [31:0] a,b; wire [63:0] result;
`ifdef AHL_PIPELINED_CPU
 wire busy;
 serial_frontend #(.CLOCK_HZ(CLOCK_HZ),.BAUD(BAUD),.DIV(DIV),.GAP(GAP)) serial_io
 (clk,rst,uart_rx_pin,uart_tx_pin,busy,response_valid,status,result,req,op,a,b);
 engine_pipeline core(clk,rst,req,op,a,b,response_valid,status,result,busy);
`else
 serial_frontend #(.CLOCK_HZ(CLOCK_HZ),.BAUD(BAUD),.DIV(DIV),.GAP(GAP)) serial_io
 (clk,rst,uart_rx_pin,uart_tx_pin,1'b0,response_valid,status,result,req,op,a,b);
 engine core(clk,rst,req,op,a,b,response_valid,status,result);
`endif
endmodule
