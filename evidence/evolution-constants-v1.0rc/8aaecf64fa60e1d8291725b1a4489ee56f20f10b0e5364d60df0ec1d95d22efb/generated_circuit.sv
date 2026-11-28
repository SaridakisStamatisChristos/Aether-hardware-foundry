module generated_circuit(input wire [7:0] in_a, input wire [7:0] in_b, output wire [7:0] result);
  wire [7:0] n0 = in_a;
  wire [7:0] n1 = 8'h0;
  wire [7:0] n2 = n1 - n0;
  wire [7:0] n3 = n0 << 3;
  wire [7:0] n4 = in_b;
  wire [7:0] n5 = n1 - n4;
  wire [7:0] n6 = n4 << 4;
  wire [7:0] n7 = n2 + n3;
  wire [7:0] n8 = n5 + n6;
  wire [7:0] n9 = n7 + n8;
  assign result = n9;
endmodule
