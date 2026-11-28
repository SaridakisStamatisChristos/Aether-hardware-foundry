module generated_circuit(input wire [7:0] in_a, input wire [7:0] in_b, output wire [7:0] result);
  wire [7:0] n0 = in_a;
  wire [7:0] n1 = 8'h0;
  wire [7:0] n2 = n1 - n0;
  wire [7:0] n3 = n0 << 3;
  wire [7:0] n4 = in_b;
  wire [7:0] n5 = 8'hf;
  wire [7:0] n6 = n4 * n5;
  wire [7:0] n7 = n3 + n6;
  wire [7:0] n8 = n2 + n7;
  assign result = n8;
endmodule
