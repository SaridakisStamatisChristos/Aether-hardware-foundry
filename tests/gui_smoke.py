"""Real Tk integration smoke test (requires a display or xvfb-run)."""
import tempfile
import time
from pathlib import Path
from host.studio_gui import create_app
from host.ledger import Ledger


def main():
    with tempfile.TemporaryDirectory() as temp:
        root,fields,external,run,output,status,active=create_app()
        try:
            fields['ledger'].set(str(Path(temp)/'ledger.sqlite')); fields['out'].set(str(Path(temp)/'experiment')); fields['width'].set('4')
            root.update(); run.invoke(); deadline=time.monotonic()+15
            while active['process'] is not None and time.monotonic()<deadline:
                root.update(); time.sleep(.02)
            assert active['process'] is None, 'GUI experiment did not finish'
            assert status.get()=='Finished',output.get('1.0','end')
            ledger=Ledger(fields['ledger'].get()); rows=ledger.list(); assert len(rows)==1 and ledger.verify(rows[0]['id'])
            fields['mode'].set('history'); run.invoke(); deadline=time.monotonic()+15
            while active['process'] is not None and time.monotonic()<deadline:
                root.update(); time.sleep(.02)
            assert active['process'] is None and rows[0]['id'] in output.get('1.0','end')
            print('PASS: Tk launch, user action, subprocess, ledger and history')
        finally: root.destroy()

if __name__=='__main__': main()
