"""Curated RTL mutation gate. A mutant must compile and fail a real assertion."""
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
MUTANTS=(
    ('multiply','engine.sv','wire [63:0] product = a * b;', 'wire [63:0] product = a + b;', 'tb_engine','vector '),
    ('illegal_fault','engine.sv','next_fault=1; write_reg=0;', 'next_fault=0; write_reg=0;', 'tb_engine','vector '),
    ('register_write','engine.sv','if(write_reg) regs[rd]<=write_value;', 'if(write_reg) regs[rd]<=0;', 'tb_engine','vector '),
    ('crc_bypass','lab_top.sv','if(rx_data==rx_crc) req<=1;', 'req<=1;', 'tb_uart','unexpected response'),
    ('pipeline_dot','engine_pipeline.sv','p1_q<=ah*bh;', 'p1_q<=ah+bh;', 'tb_engine','vector '),
    ('pipeline_validity','engine_pipeline.sv',"if(load_ok) program_valid[mem_addr]<=1'b1;", "if(load_ok) program_valid[mem_addr]<=1'b0;", 'tb_engine','vector '),
    ('pipeline_address','engine_pipeline.sv',"mem_addr<=(op==8'h15 || op==8'h10)?a[5:0]:pc;", 'mem_addr<=pc;', 'tb_engine','vector '),
    ('pipeline_busy','engine_pipeline.sv','FETCH: begin\n         fetched_valid', 'FETCH: begin\n         if(req) begin a_q<=a; b_q<=b; op_q<=op; end\n         fetched_valid', 'tb_pipeline_abort','incorrect response'),
)


def main():
    if not (ROOT/'build/vectors.txt').is_file(): raise RuntimeError('run make rtl first')
    for name,file,old,new,top,expected in MUTANTS:
        with tempfile.TemporaryDirectory(prefix='ahl-mutant-') as tmp:
            folder=Path(tmp)
            sources=[]
            for path in sorted((ROOT/'rtl').glob('*.sv')):
                src=path.read_text(encoding='utf-8')
                if path.name==file:
                    if src.count(old)!=1: raise AssertionError(f'{name}: mutation anchor changed')
                    src=src.replace(old,new,1)
                dest=folder/path.name; dest.write_bytes(src.encode('utf-8')); sources.append(str(dest))
            sim=folder/'sim'
            flags=['-DAHL_PIPELINED_CPU'] if file=='engine_pipeline.sv' and top=='tb_engine' else []
            subprocess.run(['iverilog','-g2012',*flags,'-s',top,'-o',str(sim),*sources,str(ROOT/'tests'/f'{top}.sv')],cwd=ROOT,check=True,timeout=60)
            result=subprocess.run(['vvp',str(sim)],cwd=ROOT,capture_output=True,text=True,timeout=120)
            if result.returncode==0 or 'FATAL:' not in result.stdout or expected not in result.stdout:
                raise AssertionError(f'{name}: expected assertion not observed: {result.returncode} {result.stdout} {result.stderr}')
            print(f'KILLED {name}: {result.stdout.splitlines()[0]}')
    print(f'PASS {len(MUTANTS)}/{len(MUTANTS)} curated RTL mutants killed')


if __name__=='__main__': main()
