module generated_kernel(
  input wire clk, rst, in_valid,
  output wire in_ready,
  input wire [63:0] in_a,
  input wire [63:0] in_b,
  output reg [18:0] result,
  output reg out_valid
);
  wire signed [7:0] ma0 = in_a[0 +: 8];
  wire signed [7:0] mb0 = in_b[0 +: 8];
  wire signed [15:0] mp0 = ma0 * mb0;
  wire signed [18:0] term0 = mp0;
  wire signed [7:0] ma1 = in_a[8 +: 8];
  wire signed [7:0] mb1 = in_b[8 +: 8];
  wire signed [15:0] mp1 = ma1 * mb1;
  wire signed [18:0] term1 = mp1;
  wire signed [7:0] ma2 = in_a[16 +: 8];
  wire signed [7:0] mb2 = in_b[16 +: 8];
  wire signed [15:0] mp2 = ma2 * mb2;
  wire signed [18:0] term2 = mp2;
  wire signed [7:0] ma3 = in_a[24 +: 8];
  wire signed [7:0] mb3 = in_b[24 +: 8];
  wire signed [15:0] mp3 = ma3 * mb3;
  wire signed [18:0] term3 = mp3;
  wire signed [7:0] ma4 = in_a[32 +: 8];
  wire signed [7:0] mb4 = in_b[32 +: 8];
  wire signed [15:0] mp4 = ma4 * mb4;
  wire signed [18:0] term4 = mp4;
  wire signed [7:0] ma5 = in_a[40 +: 8];
  wire signed [7:0] mb5 = in_b[40 +: 8];
  wire signed [15:0] mp5 = ma5 * mb5;
  wire signed [18:0] term5 = mp5;
  wire signed [7:0] ma6 = in_a[48 +: 8];
  wire signed [7:0] mb6 = in_b[48 +: 8];
  wire signed [15:0] mp6 = ma6 * mb6;
  wire signed [18:0] term6 = mp6;
  wire signed [7:0] ma7 = in_a[56 +: 8];
  wire signed [7:0] mb7 = in_b[56 +: 8];
  wire signed [15:0] mp7 = ma7 * mb7;
  wire signed [18:0] term7 = mp7;
  assign in_ready = 1'b1;
  reg valid_0;
  reg signed [18:0] stage_0_0;
  reg signed [18:0] stage_0_1;
  reg signed [18:0] stage_0_2;
  reg signed [18:0] stage_0_3;
  reg signed [18:0] stage_0_4;
  reg signed [18:0] stage_0_5;
  reg signed [18:0] stage_0_6;
  reg signed [18:0] stage_0_7;
  reg valid_1;
  reg signed [18:0] stage_1_0;
  reg signed [18:0] stage_1_1;
  reg signed [18:0] stage_1_2;
  reg signed [18:0] stage_1_3;
  reg valid_2;
  reg signed [18:0] stage_2_0;
  reg signed [18:0] stage_2_1;
  reg valid_3;
  reg signed [18:0] stage_3_0;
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
      stage_1_0 <= stage_0_0 + stage_0_1;
      stage_1_1 <= stage_0_2 + stage_0_3;
      stage_1_2 <= stage_0_4 + stage_0_5;
      stage_1_3 <= stage_0_6 + stage_0_7;
      valid_2 <= valid_1;
      stage_2_0 <= stage_1_0 + stage_1_1;
      stage_2_1 <= stage_1_2 + stage_1_3;
      valid_3 <= valid_2;
      stage_3_0 <= stage_2_0 + stage_2_1;
      out_valid <= valid_3;
      if (valid_3) result <= $signed(stage_3_0) >>> 3;
    end
  end
endmodule
