module generated_circuit(input wire [15:0] in_a, input wire [15:0] in_b, output wire [15:0] result);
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
