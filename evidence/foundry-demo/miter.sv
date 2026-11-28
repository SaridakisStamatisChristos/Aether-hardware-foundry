module baseline(input wire [15:0] in_a, input wire [15:0] in_b, output wire [15:0] result);
  wire [15:0] n0 = in_a;
  wire [15:0] n1 = 16'h8;
  wire [15:0] n2 = n0 * n1;
  wire [15:0] n3 = 16'h0;
  wire [15:0] n4 = n2 + n3;
  wire [15:0] n5 = in_b;
  wire [15:0] n6 = n5 - n5;
  wire [15:0] n7 = n6 | n3;
  wire [15:0] n8 = n4 ^ n7;
  assign result = n8;
endmodule
module optimized(input wire [15:0] in_a, input wire [15:0] in_b, output wire [15:0] result);
  wire [15:0] n0 = in_a;
  wire [15:0] n1 = n0 << 3;
  assign result = n1;
endmodule
module miter(input wire [15:0] in_a, input wire [15:0] in_b, output wire mismatch);
wire [15:0] x,y;
baseline a(.in_a(in_a), .in_b(in_b), .result(x));
optimized b(.in_a(in_a), .in_b(in_b), .result(y));
assign mismatch = (x != y);
endmodule
