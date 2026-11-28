module engine(input wire clk, input wire rst, input wire req,
 input wire [7:0] op, input wire [31:0] a,b,
 output reg valid, output reg [7:0] status, output reg [63:0] result);
 reg [15:0] program_mem [0:63];
 reg [15:0] regs [0:7];
 reg [5:0] pc;
 reg halted, fault;
`ifdef AHL_COMPACT_CPU
 // Only one program-memory read is observable per command. Physical reset
 // invalidates all words; protocol RESET retains them. Data RAM is never reset.
 reg [63:0] program_valid;
 wire [5:0] program_addr = (op == 8'h15) ? a[5:0] : pc;
 wire [15:0] program_word = program_valid[program_addr] ? program_mem[program_addr] : 16'b0;
 wire [15:0] ins = program_word;
 always @(posedge clk) begin
   if(!rst && req && op==8'h10 && a<64 && b<65536)
      program_mem[a[5:0]] <= b[15:0];
 end
`else
 wire [15:0] ins = program_mem[pc];
`endif
 wire [3:0] code = ins[15:12];
 wire [2:0] rd = ins[11:9], rs = ins[8:6];
 wire [63:0] product = a * b;
 wire signed [15:0] al = a[15:0], ah = a[31:16], bl = b[15:0], bh = b[31:16];
 wire signed [31:0] p0 = al * bl, p1 = ah * bh;
 wire signed [32:0] dot = $signed({p0[31],p0}) + $signed({p1[31],p1});
 reg [5:0] count;
 integer j,k;
 always @* begin
   count=0;
   for(j=0;j<32;j=j+1) count=count+{5'b0,a[j]};
 end
 function [31:0] state_word(input [5:0] p, input h,f);
   state_word={22'b0,f,h,2'b0,p};
 endfunction
 reg legal;
 reg [5:0] next_pc;
 reg next_halt,next_fault, write_reg;
 reg [15:0] write_value;
 always @* begin
   legal=1; next_pc=pc+6'd1; next_halt=0; next_fault=0; write_reg=0; write_value=0;
   case(code)
    0: begin legal=(ins==0); next_halt=1; next_pc=pc; end
    1: begin write_reg=1; write_value={7'b0,ins[8:0]}; end
    2,3,4,5,6,11,12: begin
      legal=(ins[5:0]==0); write_reg=1;
      case(code)
       2: write_value=regs[rd]+regs[rs];
       3: write_value=regs[rd]-regs[rs];
       4: write_value=regs[rd]^regs[rs];
       5: write_value=regs[rd]&regs[rs];
       6: write_value=regs[rd]|regs[rs];
       11: write_value=regs[rs];
       12: write_value=regs[rd]*regs[rs];
       default: write_value=0;
      endcase
    end
    7,8: begin legal=(ins[8:4]==0); write_reg=1;
       if(code==7) write_value=regs[rd]<<ins[3:0]; else write_value=regs[rd]>>ins[3:0]; end
    9: begin legal=(ins[11:6]==0); next_pc=ins[5:0]; end
    10: begin legal=(ins[8:6]==0); if(regs[rd]!=0) next_pc=ins[5:0]; end
    13: legal=(ins==16'hd000);
    default: legal=0;
   endcase
   if(!legal) begin next_pc=pc; next_halt=1; next_fault=1; write_reg=0; end
 end
 always @(posedge clk) begin
   if(rst) begin
    pc<=0; halted<=0; fault<=0; valid<=0; status<=0; result<=0;
    for(k=0;k<8;k=k+1) regs[k]<=0;
`ifdef AHL_COMPACT_CPU
    program_valid<=0;
`else
    for(k=0;k<64;k=k+1) program_mem[k]<=0;
`endif
   end else begin
    valid<=req;
    if(req) begin
      status<=0; result<=0;
      case(op)
       8'h00: if(a==0 && b==0) result<=64'h000000010048574c; else status<=2;
       8'h01: result<=product;
       8'h02: result<={{31{dot[32]}},dot};
       8'h03: if(b==0) result<={58'b0,count}; else status<=2;
       8'h10: if(a<64 && b<65536) begin
`ifdef AHL_COMPACT_CPU
          program_valid[a[5:0]]<=1'b1;
`else
          program_mem[a[5:0]]<=b[15:0];
`endif
       end else status<=2;
       8'h11: if(a==0 && b==0) begin pc<=0; halted<=0; fault<=0; for(k=0;k<8;k=k+1) regs[k]<=0; end else status<=2;
       8'h12: if(a==0 && b==0) begin
          if(halted) result<={32'b0,state_word(pc,halted,fault)};
          else begin pc<=next_pc; halted<=next_halt; fault<=next_fault;
             if(write_reg) regs[rd]<=write_value;
             result<={16'b0,ins,state_word(next_pc,next_halt,next_fault)}; end
       end else status<=2;
       8'h13: if(a<8 && b==0) result<={48'b0,regs[a[2:0]]}; else status<=2;
       8'h14: if(a==0 && b==0) result<={32'b0,state_word(pc,halted,fault)}; else status<=2;
       8'h15: if(a<64 && b==0) begin
`ifdef AHL_COMPACT_CPU
          result<={48'b0,program_word};
`else
          result<={48'b0,program_mem[a[5:0]]};
`endif
       end else status<=2;
       default: status<=1;
      endcase
    end
   end
 end
endmodule
