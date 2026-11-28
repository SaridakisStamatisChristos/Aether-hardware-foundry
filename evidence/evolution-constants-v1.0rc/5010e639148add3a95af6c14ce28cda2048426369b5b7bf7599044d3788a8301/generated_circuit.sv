module generated_circuit(input wire [7:0] in_a, input wire [7:0] in_b, output wire [7:0] result);
  wire [7:0] n0 = in_a;
  wire [7:0] n1 = 8'h7;
  wire [7:0] n2 = n0 * n1;
  wire [7:0] n3 = in_b;
  wire [7:0] n4 = 8'h0;
  wire [7:0] n5 = n4 - n3;
  wire [7:0] n6 = n3 << 4;
  wire [7:0] n7 = n2 + n6;
  wire [7:0] n8 = n5 + n7;
  assign result = n8;
endmodule
