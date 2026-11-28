module kernel_serial_top #(parameter integer CLOCK_HZ=27000000, BAUD=115200,
 parameter integer DIV=(CLOCK_HZ+BAUD/2)/BAUD, GAP=DIV*30)
 (input wire clk, rst, uart_rx_pin, output wire uart_tx_pin);
 wire req, ready, done;
 reg busy, response_valid;
 wire [7:0] op; reg [7:0] status;
 wire [31:0] a,b; reg [63:0] result;
 wire [17:0] kernel_result;
 wire invalid_args = 1'b0;
 wire start = req && !busy && op==8'h30 && !invalid_args && ready;
 serial_frontend #(.CLOCK_HZ(CLOCK_HZ),.BAUD(BAUD),.DIV(DIV),.GAP(GAP)) serial_io
 (clk,rst,uart_rx_pin,uart_tx_pin,busy,response_valid,status,result,req,op,a,b);
 generated_kernel kernel(.clk(clk),.rst(rst),.in_valid(start),.in_ready(ready),.in_a(a[31:0]), .in_b(b[31:0]),.result(kernel_result),.out_valid(done));
 always @(posedge clk) begin
   if(rst) begin busy<=0; response_valid<=0; status<=0; result<=0; end
   else begin
     response_valid<=0;
     if(busy) begin
       if(done) begin busy<=0; response_valid<=1; status<=0; result<=kernel_result; end
     end else if(req) begin
       result<=0; status<=0;
       case(op)
         8'h00: begin response_valid<=1; if(a==0 && b==0) result<=64'ha1e64b8210d0ff91; else status<=2; end
         8'h30: begin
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
