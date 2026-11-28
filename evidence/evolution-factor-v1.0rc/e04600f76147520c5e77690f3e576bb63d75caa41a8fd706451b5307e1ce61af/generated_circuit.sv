module generated_circuit(input wire [3:0] in_a, input wire [3:0] in_b, input wire [3:0] in_c, output wire [3:0] result);
  wire [3:0] n0 = in_a;
  wire [3:0] n1 = in_b;
  wire [3:0] n2 = n0 * n1;
  wire [3:0] n3 = in_c;
  wire [3:0] n4 = n0 * n3;
  wire [3:0] n5 = n2 + n4;
  assign result = n5;
endmodule
