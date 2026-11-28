"""Optional local Tk desktop interface. Run: python -m host.studio_gui."""
import subprocess
import sys
import tempfile
from host.studio import parser


def command(fields,run_external=False):
    """Build argument vector, never a shell command; use the CLI's validator."""
    mode=fields['mode']; args=['--ledger',fields['ledger'],mode]
    if mode=='verify': args.append(fields['id'])
    elif mode!='history':
        args+=['--out',fields['out'],'--width',fields['width']]
        if run_external: args.append('--execute')
        if mode in ('expression','evolution'):
            args+=['--samples',fields['samples'],'--',fields['expression']]
        else:
            args+=['--kind',fields['kind'],'--length',fields['length'],'--fraction',fields['fraction']]
            if fields.get('unsigned')=='yes': args.append('--unsigned')
            if fields['kind']=='fir': args+=['--coefficients',*fields['coefficients'].split()]
            if mode=='deploy': args+=['--architecture',fields['architecture'],'--lanes',fields['lanes']]
            elif mode=='benchmark': args+=['--count',fields['count']]
            else: args+=['--cycles',fields['cycles']]
    parser().parse_args(args)
    return [sys.executable,'-m','host.studio',*args]


def create_app():
    import tkinter as tk
    from tkinter import ttk, messagebox
    root=tk.Tk(); root.title('Aether Hardware Foundry 1.0 RC'); root.geometry('840x780')
    root.columnconfigure(0,weight=1); root.rowconfigure(1,weight=1)
    form=ttk.Frame(root,padding=12); form.grid(sticky='ew'); form.columnconfigure(1,weight=1)
    fields={}; entries={}
    specs=[('mode','Operation','evolution',('evolution','expression','benchmark','explore','deploy','history','verify')),
           ('ledger','Experiment database','experiments.sqlite3',()),('out','New output directory','build/studio-run',()),
           ('expression','Expression','a*b+a*c',()),('width','Operand width','8',()),('samples','Comparison samples','128',()),
           ('kind','Kernel','dot',('dot','squares','fir')),('length','Vector length','4',()),('fraction','Fractional bits','0',()),
           ('unsigned','Unsigned operands','no',('no','yes')),('coefficients','FIR coefficients','1 -2 3 4',()),
           ('architecture','Deployment architecture','compact',('compact','tree','folded')),('lanes','Folded lanes','1',()),
           ('count','Benchmark transactions','32',()),('cycles','Exploration cycles','128',()),('id','Experiment ID','',())]
    for i,(key,label,value,choices) in enumerate(specs):
        ttk.Label(form,text=label).grid(row=i,column=0,sticky='w',padx=(0,12)); var=tk.StringVar(value=value); fields[key]=var
        widget=ttk.Combobox(form,textvariable=var,values=choices,state='readonly') if choices else ttk.Entry(form,textvariable=var)
        widget.grid(row=i,column=1,sticky='ew',pady=1); entries[key]=widget
    external=tk.BooleanVar(value=False); ttk.Checkbutton(form,text='Run external RTL tools (requires Icarus and Yosys)',variable=external).grid(row=len(specs),columnspan=2,sticky='w')
    status=tk.StringVar(value='Ready — structural estimates are not physical measurements.'); ttk.Label(form,textvariable=status).grid(row=len(specs)+2,columnspan=2,sticky='w')
    output=tk.Text(root,wrap='word',height=12); output.grid(row=1,column=0,sticky='nsew',padx=12,pady=8)
    active={'process':None,'file':None}
    def poll():
        p=active['process']
        if p.poll() is None: root.after(100,poll); return
        f=active['file']; f.seek(0); output.insert('end',f.read().decode('utf-8',errors='replace')); f.close(); active.update(process=None,file=None); run.configure(state='normal'); status.set('Finished' if p.returncode==0 else f'Failed / unverified (exit {p.returncode})')
    def start():
        try: cmd=command({k:v.get() for k,v in fields.items()},external.get())
        except (SystemExit,ValueError,KeyError): messagebox.showerror('Invalid configuration','Check the input values.'); return
        f=tempfile.TemporaryFile()
        try: p=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT)
        except OSError as exc: f.close(); messagebox.showerror('Launch failed',str(exc)); return
        active.update(process=p,file=f); output.delete('1.0','end'); run.configure(state='disabled'); status.set('Running local experiment…'); root.after(100,poll)
    def close():
        if active['process'] is not None:
            messagebox.showinfo('Experiment running','Close the Studio after the local experiment finishes.'); return
        root.destroy()
    run=ttk.Button(form,text='Run operation',command=start); run.grid(row=len(specs)+1,column=1,sticky='e',pady=5)
    root.protocol('WM_DELETE_WINDOW',close)
    return root,fields,external,run,output,status,active

def main():
    root,*_=create_app(); root.mainloop()

if __name__=='__main__': main()
