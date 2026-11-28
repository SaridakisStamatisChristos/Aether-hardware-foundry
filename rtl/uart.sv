module uart_rx #(parameter integer DIV=234)(input wire clk,rst,rx, output reg valid, output reg [7:0] data, output reg bad);
 reg sync1,sync2;
 reg [1:0] phase;
 integer tick;
 reg [2:0] bitpos;
 reg [7:0] shift;
 always @(posedge clk) begin
  if(rst) begin sync1<=1; sync2<=1; phase<=0; tick<=0; bitpos<=0; shift<=0; valid<=0; bad<=0; data<=0; end
  else begin
   sync1<=rx; sync2<=sync1; valid<=0; bad<=0;
   case(phase)
    0: if(!sync2) begin phase<=1; tick<=DIV/2-1; end
    1: if(tick!=0) tick<=tick-1; else if(!sync2) begin phase<=2; tick<=DIV-1; bitpos<=0; end else phase<=0;
    2: if(tick!=0) tick<=tick-1; else begin shift[bitpos]<=sync2; tick<=DIV-1; if(bitpos==7) phase<=3; else bitpos<=bitpos+1'b1; end
    3: if(tick!=0) tick<=tick-1; else begin phase<=0; if(sync2) begin data<=shift; valid<=1; end else bad<=1; end
   endcase
  end
 end
endmodule
module uart_tx #(parameter integer DIV=234)(input wire clk,rst,start,input wire [7:0] data,output wire tx,output wire busy);
 reg [9:0] sh;
 integer tick;
 reg [3:0] left;
 assign busy=(left!=0);
 assign tx=busy?sh[0]:1'b1;
 always @(posedge clk) begin
  if(rst) begin sh<=10'h3ff; tick<=0; left<=0; end
  else if(!busy) begin if(start) begin sh<={1'b1,data,1'b0}; left<=10; tick<=DIV-1; end end
  else if(tick!=0) tick<=tick-1;
  else begin sh<={1'b1,sh[9:1]}; left<=left-1'b1; tick<=DIV-1; end
 end
endmodule
