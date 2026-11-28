module generated_circuit(input wire [7:0] in_a, input wire [7:0] in_b, output wire [7:0] result);
  wire [7:0] n0 = in_a;
  wire [7:0] n1 = 8'h7;
  wire [7:0] n2 = n0 * n1;
  wire [7:0] n3 = in_b;
  wire [7:0] n4 = 8'hf;
  wire [7:0] n5 = n3 * n4;
  wire [7:0] n6 = n2 + n5;
  assign result = n6;
endmodule
