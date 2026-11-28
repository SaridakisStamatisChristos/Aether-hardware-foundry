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
            subprocess.run(['iverilog','-g2012','-s',top,'-o',str(sim),*sources,str(ROOT/'tests'/f'{top}.sv')],cwd=ROOT,check=True,timeout=60)
            result=subprocess.run(['vvp',str(sim)],cwd=ROOT,capture_output=True,text=True,timeout=120)
            if result.returncode==0 or 'FATAL:' not in result.stdout or expected not in result.stdout:
                raise AssertionError(f'{name}: expected assertion not observed: {result.returncode} {result.stdout} {result.stderr}')
            print(f'KILLED {name}: {result.stdout.splitlines()[0]}')
    print(f'PASS {len(MUTANTS)}/{len(MUTANTS)} curated RTL mutants killed')


if __name__=='__main__': main()
