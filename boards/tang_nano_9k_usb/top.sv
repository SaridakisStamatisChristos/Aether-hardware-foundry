// Tang Nano 9K onboard USB-UART target. Press reset after programming.
module tang_nano_9k_usb(input wire clk, reset_n, uart_rx_pin, output wire uart_tx_pin);
 reg [1:0] reset_pipe;
 always @(posedge clk) begin
   if(!reset_n) reset_pipe<=2'b11;
   else reset_pipe<={reset_pipe[0],1'b0};
 end
 lab_top #(.CLOCK_HZ(27000000)) lab(clk,reset_pipe[1],uart_rx_pin,uart_tx_pin);
endmodule
