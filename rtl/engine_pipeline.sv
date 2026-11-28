// AHL-16 latency-insensitive command engine. Requests accepted only when idle.
// A physical reset aborts in-flight operations and invalidates program memory.
module engine_pipeline(input wire clk, rst, req,
 input wire [7:0] op, input wire [31:0] a,b,
 output reg valid, output reg [7:0] status, output reg [63:0] result,
 output wire busy);
 localparam [1:0] IDLE=0, FETCH=1, DECODE=2, EXECUTE=3;
 reg [1:0] phase;
 assign busy = phase!=IDLE;
 reg [7:0] op_q;
 reg [31:0] a_q,b_q;
 reg [15:0] program_mem [0:63];
 reg [63:0] program_valid;
 reg [5:0] mem_addr;
 reg [15:0] fetched_data;
 reg fetched_valid;
 wire [15:0] ins = fetched_valid ? fetched_data : 16'b0;
 wire load_ok = op_q==8'h10 && a_q<64 && b_q<65536;
 // A single synchronous port, with no reset on the data array or its output.
 // On LOAD the read value is unobservable. Other commands never write RAM.
 always @(posedge clk) begin
   if(!rst && phase==FETCH) begin
     if(load_ok) program_mem[mem_addr]<=b_q[15:0];
     else fetched_data<=program_mem[mem_addr];
   end
 end
 reg [15:0] regs [0:7];
 reg [5:0] pc;
 reg halted,fault;
 wire [3:0] code=ins[15:12];
 wire [2:0] rd=ins[11:9],rs=ins[8:6];
 reg [15:0] lhs,rhs,read_reg;
 // Stage the accelerator products separately from dot summation and response mux.
 reg [63:0] product_q;
 reg signed [31:0] p0_q,p1_q;
 reg signed [32:0] dot_q;
 wire signed [15:0] al=a_q[15:0],ah=a_q[31:16],bl=b_q[15:0],bh=b_q[31:16];
 reg [5:0] count,count_q;
 integer j,k;
 always @* begin
   count=0;
   for(j=0;j<32;j=j+1) count=count+{5'b0,a_q[j]};
 end
 function [31:0] state_word(input [5:0] p,input h,f);
   state_word={22'b0,f,h,2'b0,p};
 endfunction
 reg legal;
 reg [5:0] next_pc;
 reg next_halt,next_fault,write_reg;
 reg [15:0] write_value;
 always @* begin
   legal=1; next_pc=pc+6'd1; next_halt=0; next_fault=0; write_reg=0; write_value=0;
   case(code)
    0: begin legal=(ins==0); next_halt=1; next_pc=pc; end
    1: begin write_reg=1; write_value={7'b0,ins[8:0]}; end
    2,3,4,5,6,11,12: begin
      legal=(ins[5:0]==0); write_reg=1;
      case(code)
       2: write_value=lhs+rhs;
       3: write_value=lhs-rhs;
       4: write_value=lhs^rhs;
       5: write_value=lhs&rhs;
       6: write_value=lhs|rhs;
       11: write_value=rhs;
       12: write_value=lhs*rhs;
       default: write_value=0;
      endcase
    end
    7,8: begin legal=(ins[8:4]==0); write_reg=1;
       if(code==7) write_value=lhs<<ins[3:0]; else write_value=lhs>>ins[3:0]; end
    9: begin legal=(ins[11:6]==0); next_pc=ins[5:0]; end
    10: begin legal=(ins[8:6]==0); if(lhs!=0) next_pc=ins[5:0]; end
    13: legal=(ins==16'hd000);
    default: legal=0;
   endcase
   if(!legal) begin next_pc=pc; next_halt=1; next_fault=1; write_reg=0; end
 end
 always @(posedge clk) begin
   if(rst) begin
     phase<=IDLE; valid<=0; status<=0; result<=0;
     pc<=0; halted<=0; fault<=0; program_valid<=0; fetched_valid<=0;
     op_q<=0; a_q<=0; b_q<=0; mem_addr<=0;
     lhs<=0; rhs<=0; read_reg<=0; product_q<=0; p0_q<=0; p1_q<=0; dot_q<=0; count_q<=0;
     for(k=0;k<8;k=k+1) regs[k]<=0;
   end else begin
     valid<=0;
     case(phase)
       IDLE: if(req) begin
         op_q<=op; a_q<=a; b_q<=b;
         mem_addr<=(op==8'h15 || op==8'h10)?a[5:0]:pc;
         phase<=FETCH;
       end
       FETCH: begin
         fetched_valid<=program_valid[mem_addr];
         product_q<=a_q*b_q;
         p0_q<=al*bl; p1_q<=ah*bh;
         phase<=DECODE;
       end
       DECODE: begin
         lhs<=regs[rd]; rhs<=regs[rs]; read_reg<=regs[a_q[2:0]];
         dot_q<=$signed({p0_q[31],p0_q})+$signed({p1_q[31],p1_q});
         count_q<=count;
         phase<=EXECUTE;
       end
       EXECUTE: begin
         status<=0; result<=0; valid<=1; phase<=IDLE;
         case(op_q)
           8'h00: if(a_q==0 && b_q==0) result<=64'h000000010048574c; else status<=2;
           8'h01: result<=product_q;
           8'h02: result<={{31{dot_q[32]}},dot_q};
           8'h03: if(b_q==0) result<={58'b0,count_q}; else status<=2;
           8'h10: if(load_ok) program_valid[mem_addr]<=1'b1; else status<=2;
           8'h11: if(a_q==0 && b_q==0) begin pc<=0; halted<=0; fault<=0; for(k=0;k<8;k=k+1) regs[k]<=0; end else status<=2;
           8'h12: if(a_q==0 && b_q==0) begin
             if(halted) result<={32'b0,state_word(pc,halted,fault)};
             else begin
               pc<=next_pc; halted<=next_halt; fault<=next_fault;
               if(write_reg) regs[rd]<=write_value;
               result<={16'b0,ins,state_word(next_pc,next_halt,next_fault)};
             end
           end else status<=2;
           8'h13: if(a_q<8 && b_q==0) result<={48'b0,read_reg}; else status<=2;
           8'h14: if(a_q==0 && b_q==0) result<={32'b0,state_word(pc,halted,fault)}; else status<=2;
           8'h15: if(a_q<64 && b_q==0) result<={48'b0,ins}; else status<=2;
           default: status<=1;
         endcase
       end
     endcase
   end
 end
endmodule
