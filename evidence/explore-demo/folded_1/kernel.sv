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
  reg [2:0] group_index;
  reg busy;
  reg signed [18:0] acc;
  assign in_ready = !busy;
  reg [7:0] la0, lb0;
  always @* begin
    la0 = 8'd0; lb0 = 8'd0;
    case (group_index)
      3'd0: begin la0 = hold_a[0 +: 8]; lb0 = hold_b[0 +: 8]; end
      3'd1: begin la0 = hold_a[8 +: 8]; lb0 = hold_b[8 +: 8]; end
      3'd2: begin la0 = hold_a[16 +: 8]; lb0 = hold_b[16 +: 8]; end
      3'd3: begin la0 = hold_a[24 +: 8]; lb0 = hold_b[24 +: 8]; end
      3'd4: begin la0 = hold_a[32 +: 8]; lb0 = hold_b[32 +: 8]; end
      3'd5: begin la0 = hold_a[40 +: 8]; lb0 = hold_b[40 +: 8]; end
      3'd6: begin la0 = hold_a[48 +: 8]; lb0 = hold_b[48 +: 8]; end
      3'd7: begin la0 = hold_a[56 +: 8]; lb0 = hold_b[56 +: 8]; end
      default: begin end
    endcase
  end
  wire signed [7:0] ma0 = la0;
  wire signed [7:0] mb0 = lb0;
  wire signed [15:0] mp0 = ma0 * mb0;
  wire signed [18:0] term0 = mp0;
  wire signed [18:0] total = acc + term0;
  always @(posedge clk) begin
    if (rst) begin
      busy <= 0; group_index <= 0; acc <= 0; result <= 0; out_valid <= 0;
      hold_a <= 0;
      hold_b <= 0;
    end else begin
      out_valid <= 0;
      if (busy) begin
        if (group_index == 3'd7) begin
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
