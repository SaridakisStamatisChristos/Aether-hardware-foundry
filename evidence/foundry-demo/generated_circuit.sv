module generated_circuit(input wire [15:0] in_a, input wire [15:0] in_b, output wire [15:0] result);
  wire [15:0] n0 = in_a;
  wire [15:0] n1 = n0 << 3;
  assign result = n1;
endmodule
