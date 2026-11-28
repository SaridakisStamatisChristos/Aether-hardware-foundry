module generated_kernel(
  input wire clk, rst, in_valid,
  output wire in_ready,
  input wire [63:0] in_a,
  input wire [63:0] in_b,
  output reg [18:0] result,
  output reg out_valid
);
  reg [63:0] hold_a;
  reg [63:0] hold_b;
  reg [0:0] group_index;
  reg busy;
  reg signed [18:0] acc;
  assign in_ready = !busy;
  reg [7:0] la0, lb0;
  always @* begin
    la0 = 8'd0; lb0 = 8'd0;
    case (group_index)
      1'd0: begin la0 = hold_a[0 +: 8]; lb0 = hold_b[0 +: 8]; end
      default: begin end
    endcase
  end
  wire signed [7:0] ma0 = la0;
  wire signed [7:0] mb0 = lb0;
  wire signed [15:0] mp0 = ma0 * mb0;
  wire signed [18:0] term0 = mp0;
  reg [7:0] la1, lb1;
  always @* begin
    la1 = 8'd0; lb1 = 8'd0;
    case (group_index)
      1'd0: begin la1 = hold_a[8 +: 8]; lb1 = hold_b[8 +: 8]; end
      default: begin end
    endcase
  end
  wire signed [7:0] ma1 = la1;
  wire signed [7:0] mb1 = lb1;
  wire signed [15:0] mp1 = ma1 * mb1;
  wire signed [18:0] term1 = mp1;
  reg [7:0] la2, lb2;
  always @* begin
    la2 = 8'd0; lb2 = 8'd0;
    case (group_index)
      1'd0: begin la2 = hold_a[16 +: 8]; lb2 = hold_b[16 +: 8]; end
      default: begin end
    endcase
  end
  wire signed [7:0] ma2 = la2;
  wire signed [7:0] mb2 = lb2;
  wire signed [15:0] mp2 = ma2 * mb2;
  wire signed [18:0] term2 = mp2;
  reg [7:0] la3, lb3;
  always @* begin
    la3 = 8'd0; lb3 = 8'd0;
    case (group_index)
      1'd0: begin la3 = hold_a[24 +: 8]; lb3 = hold_b[24 +: 8]; end
      default: begin end
    endcase
  end
  wire signed [7:0] ma3 = la3;
  wire signed [7:0] mb3 = lb3;
  wire signed [15:0] mp3 = ma3 * mb3;
  wire signed [18:0] term3 = mp3;
  reg [7:0] la4, lb4;
  always @* begin
    la4 = 8'd0; lb4 = 8'd0;
    case (group_index)
      1'd0: begin la4 = hold_a[32 +: 8]; lb4 = hold_b[32 +: 8]; end
      default: begin end
    endcase
  end
  wire signed [7:0] ma4 = la4;
  wire signed [7:0] mb4 = lb4;
  wire signed [15:0] mp4 = ma4 * mb4;
  wire signed [18:0] term4 = mp4;
  reg [7:0] la5, lb5;
  always @* begin
    la5 = 8'd0; lb5 = 8'd0;
    case (group_index)
      1'd0: begin la5 = hold_a[40 +: 8]; lb5 = hold_b[40 +: 8]; end
      default: begin end
    endcase
  end
  wire signed [7:0] ma5 = la5;
  wire signed [7:0] mb5 = lb5;
  wire signed [15:0] mp5 = ma5 * mb5;
  wire signed [18:0] term5 = mp5;
  reg [7:0] la6, lb6;
  always @* begin
    la6 = 8'd0; lb6 = 8'd0;
    case (group_index)
      1'd0: begin la6 = hold_a[48 +: 8]; lb6 = hold_b[48 +: 8]; end
      default: begin end
    endcase
  end
  wire signed [7:0] ma6 = la6;
  wire signed [7:0] mb6 = lb6;
  wire signed [15:0] mp6 = ma6 * mb6;
  wire signed [18:0] term6 = mp6;
  reg [7:0] la7, lb7;
  always @* begin
    la7 = 8'd0; lb7 = 8'd0;
    case (group_index)
      1'd0: begin la7 = hold_a[56 +: 8]; lb7 = hold_b[56 +: 8]; end
      default: begin end
    endcase
  end
  wire signed [7:0] ma7 = la7;
  wire signed [7:0] mb7 = lb7;
  wire signed [15:0] mp7 = ma7 * mb7;
  wire signed [18:0] term7 = mp7;
  wire signed [18:0] chunk_0_0 = term0 + term1;
  wire signed [18:0] chunk_0_1 = term2 + term3;
  wire signed [18:0] chunk_0_2 = term4 + term5;
  wire signed [18:0] chunk_0_3 = term6 + term7;
  wire signed [18:0] chunk_1_0 = chunk_0_0 + chunk_0_1;
  wire signed [18:0] chunk_1_1 = chunk_0_2 + chunk_0_3;
  wire signed [18:0] chunk_2_0 = chunk_1_0 + chunk_1_1;
  wire signed [18:0] total = acc + chunk_2_0;
  always @(posedge clk) begin
    if (rst) begin
      busy <= 0; group_index <= 0; acc <= 0; result <= 0; out_valid <= 0;
      hold_a <= 0;
      hold_b <= 0;
    end else begin
      out_valid <= 0;
      if (busy) begin
        if (group_index == 1'd0) begin
          result <= $signed(total) >>> 3; out_valid <= 1; busy <= 0;
        end else begin
          group_index <= group_index + 1'b1; acc <= total;
        end
      end else if (in_valid) begin
        busy <= 1; group_index <= 0; acc <= 0;
        hold_a <= in_a;
        hold_b <= in_b;
      end
    end
  end
endmodule
