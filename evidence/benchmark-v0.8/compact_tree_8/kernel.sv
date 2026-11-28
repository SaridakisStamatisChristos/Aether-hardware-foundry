module generated_kernel(
  input wire clk, rst, in_valid,
  output wire in_ready,
  input wire [63:0] in_a,
  output reg [18:0] result,
  output reg out_valid
);
  assign in_ready = 1'b1;
  wire signed [7:0] x0 = in_a[0 +: 8];
  wire signed [1:0] ext0 = x0;
  wire signed [1:0] term0 = 2'd0;
  wire signed [7:0] x1 = in_a[8 +: 8];
  wire signed [7:0] ext1 = x1;
  wire signed [7:0] term1 = (ext1 << 0);
  wire signed [7:0] x2 = in_a[16 +: 8];
  wire signed [8:0] ext2 = x2;
  wire signed [8:0] term2 = (9'd0 - (ext2 << 0));
  wire signed [7:0] x3 = in_a[24 +: 8];
  wire signed [10:0] ext3 = x3;
  wire signed [10:0] term3 = (ext3 << 3);
  wire signed [7:0] x4 = in_a[32 +: 8];
  wire signed [11:0] ext4 = x4;
  wire signed [11:0] term4 = (12'd0 - (ext4 << 3));
  wire signed [7:0] x5 = in_a[40 +: 8];
  wire signed [10:0] ext5 = x5;
  wire signed [10:0] term5 = ((11'd0 - (ext5 << 0)) + (ext5 << 3));
  wire signed [7:0] x6 = in_a[48 +: 8];
  wire signed [10:0] ext6 = x6;
  wire signed [10:0] term6 = ((ext6 << 0) - (ext6 << 3));
  wire signed [7:0] x7 = in_a[56 +: 8];
  wire signed [1:0] ext7 = x7;
  wire signed [1:0] term7 = 2'd0;
  reg valid_0;
  reg signed [1:0] stage_0_0;
  reg signed [7:0] stage_0_1;
  reg signed [8:0] stage_0_2;
  reg signed [10:0] stage_0_3;
  reg signed [11:0] stage_0_4;
  reg signed [10:0] stage_0_5;
  reg signed [10:0] stage_0_6;
  reg signed [1:0] stage_0_7;
  reg valid_1;
  reg signed [7:0] stage_1_0;
  wire signed [7:0] add_1_0 = stage_0_0;
  wire signed [7:0] add_1_1 = stage_0_1;
  reg signed [11:0] stage_1_1;
  wire signed [11:0] add_1_2 = stage_0_2;
  wire signed [11:0] add_1_3 = stage_0_3;
  reg signed [11:0] stage_1_2;
  wire signed [11:0] add_1_4 = stage_0_4;
  wire signed [11:0] add_1_5 = stage_0_5;
  reg signed [10:0] stage_1_3;
  wire signed [10:0] add_1_6 = stage_0_6;
  wire signed [10:0] add_1_7 = stage_0_7;
  reg valid_2;
  reg signed [11:0] stage_2_0;
  wire signed [11:0] add_2_0 = stage_1_0;
  wire signed [11:0] add_2_1 = stage_1_1;
  reg signed [12:0] stage_2_1;
  wire signed [12:0] add_2_2 = stage_1_2;
  wire signed [12:0] add_2_3 = stage_1_3;
  reg valid_3;
  reg signed [12:0] stage_3_0;
  wire signed [12:0] add_3_0 = stage_2_0;
  wire signed [12:0] add_3_1 = stage_2_1;
  wire signed [12:0] shifted = stage_3_0 >>> 4;
  wire signed [18:0] final_result = shifted;
  always @(posedge clk) begin
    if (rst) begin
      out_valid <= 0; result <= 0;
      valid_0 <= 0;
      stage_0_0 <= 0;
      stage_0_1 <= 0;
      stage_0_2 <= 0;
      stage_0_3 <= 0;
      stage_0_4 <= 0;
      stage_0_5 <= 0;
      stage_0_6 <= 0;
      stage_0_7 <= 0;
      valid_1 <= 0;
      stage_1_0 <= 0;
      stage_1_1 <= 0;
      stage_1_2 <= 0;
      stage_1_3 <= 0;
      valid_2 <= 0;
      stage_2_0 <= 0;
      stage_2_1 <= 0;
      valid_3 <= 0;
      stage_3_0 <= 0;
    end else begin
      valid_0 <= in_valid;
      stage_0_0 <= term0;
      stage_0_1 <= term1;
      stage_0_2 <= term2;
      stage_0_3 <= term3;
      stage_0_4 <= term4;
      stage_0_5 <= term5;
      stage_0_6 <= term6;
      stage_0_7 <= term7;
      valid_1 <= valid_0;
      stage_1_0 <= add_1_0 + add_1_1;
      stage_1_1 <= add_1_2 + add_1_3;
      stage_1_2 <= add_1_4 + add_1_5;
      stage_1_3 <= add_1_6 + add_1_7;
      valid_2 <= valid_1;
      stage_2_0 <= add_2_0 + add_2_1;
      stage_2_1 <= add_2_2 + add_2_3;
      valid_3 <= valid_2;
      stage_3_0 <= add_3_0 + add_3_1;
      out_valid <= valid_3;
      if (valid_3) result <= final_result;
    end
  end
endmodule
