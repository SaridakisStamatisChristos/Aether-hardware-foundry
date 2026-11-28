module baseline(input wire [7:0] in_a, input wire [7:0] in_b, output wire [7:0] result);
  wire [7:0] n0 = in_a;
  wire [7:0] n1 = 8'h7;
  wire [7:0] n2 = n0 * n1;
  wire [7:0] n3 = in_b;
  wire [7:0] n4 = 8'hf;
  wire [7:0] n5 = n3 * n4;
  wire [7:0] n6 = n2 + n5;
  assign result = n6;
endmodule
module optimized(input wire [7:0] in_a, input wire [7:0] in_b, output wire [7:0] result);
  wire [7:0] n0 = in_a;
  wire [7:0] n1 = 8'h0;
  wire [7:0] n2 = n1 - n0;
  wire [7:0] n3 = n0 << 3;
  wire [7:0] n4 = n2 + n3;
  wire [7:0] n5 = in_b;
  wire [7:0] n6 = n1 - n5;
  wire [7:0] n7 = n5 << 4;
  wire [7:0] n8 = n6 + n7;
  wire [7:0] n9 = n4 + n8;
  assign result = n9;
endmodule
module miter(input wire [7:0] in_a, input wire [7:0] in_b, output wire mismatch);
wire [7:0] x,y;
baseline a(.in_a(in_a), .in_b(in_b), .result(x));
optimized b(.in_a(in_a), .in_b(in_b), .result(y));
assign mismatch = (x != y);
endmodule
