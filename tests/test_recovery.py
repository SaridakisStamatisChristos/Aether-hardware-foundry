"""Adversarial recovery checks; mock tools only for deterministic fault injection."""
import json
import os
from pathlib import Path
import sys
import pytest

from host import campaign as c, recovery as r
from host.ledger import Ledger
from tests.test_campaign import plan, mock_engines

pytestmark = pytest.mark.skipif(os.name!='posix', reason='POSIX recovery backend')


class Cut(BaseException):
    pass


@pytest.fixture
def lab(tmp_path, monkeypatch):
    calls=mock_engines(monkeypatch)
    monkeypatch.setattr(r,'tool_identity',lambda execute:{'tools':'test', 'execute':execute})
    # In-process fixture exercises real dispatch and report verification.
    # Real independent worker and FPGA tools are covered separately.
    def execute(root,job,number,fd):
        j=r.load(root)
        jobs,_=c.normalize(r.read(root/'plan.json'))
        by_id={x['id']:x for x in jobs}
        sources={e['id']:(root/e['result']['report']).parent
                 for e in j['jobs'] if e['state']=='pass'}
        folder=r.attempt_path(root,job,number)
        try:
            result=c.perform(job,folder,by_id,plan()['limits'],j['identity']['execute'],source_paths=sources)
        except Exception as exc:
            result={'status':'error','error_type':type(exc).__name__,'error':str(exc)}
        r.atomic(folder/'result.json',result)
    monkeypatch.setattr(r,'execute_attempt',execute)
    root=tmp_path/'run'; ledger=tmp_path/'ledger.db'
    return root,ledger,calls,execute


def launch(lab, *, resume=False, execute=True, p=None):
    return r.run(plan() if p is None else p,lab[0],lab[1],execute=execute,resume=resume)


@pytest.mark.parametrize('phase',['mid','artifact','journal'])
def test_cut_and_recover(lab,monkeypatch,phase):
    root,ledger,calls,execute=lab
    def cut(root,job,number,fd):
        if job['id']=='portable':
            if phase=='mid':
                (r.attempt_path(root,job,number)/'partial').write_text('unfinished')
            elif phase=='artifact':
                execute(root,job,number,fd)
            raise Cut()
        execute(root,job,number,fd)
    if phase=='journal':
        original=r.save
        def save(root,journal):
            original(root,journal)
            if journal['jobs'][1]['state']=='pass':
                raise Cut()
        monkeypatch.setattr(r,'save',save)
    else:
        monkeypatch.setattr(r,'execute_attempt',cut)
    with pytest.raises(Cut): launch(lab)
    assert not Ledger(ledger).list()
    assert not (root/'report.json').exists()
    monkeypatch.setattr(r,'execute_attempt',execute)
    if phase=='journal':
        monkeypatch.setattr(r,'save',original)
    report,key=launch(lab,resume=True)
    assert report['status']=='pass' and c.verify(ledger,key)
    assert calls.count('dot')==1 and calls.count('pcb')==1 and calls.count('joint')==1
    assert calls.count('portable')==(2 if phase=='artifact' else 1)
    j=r.load(root)
    attempts=j['jobs'][1]['attempts']
    assert [a['state'] for a in attempts]==(['completed'] if phase=='journal' else ['interrupted','completed'])
    assert report['recovery']['charged_route_trials']==(8 if phase=='journal' else 10)
    assert report['recovery']['attempt_route_bound']==16
    assert (root/report['jobs'][1]['report']).is_file()
    before=r.inventory(root)
    assert launch(lab,resume=True)==(report,key)
    assert r.inventory(root)==before
    with pytest.raises(FileExistsError): launch(lab)
    with pytest.raises(ValueError): launch(lab,resume=True,execute=False)
    (root/report['jobs'][1]['report']).write_text('tampered')
    with pytest.raises(ValueError,match='sealed campaign'): launch(lab,resume=True)


@pytest.mark.parametrize('after_commit',[False,True])
def test_seal_cut(lab,monkeypatch,after_commit):
    root,ledger,calls,_=lab
    original=Ledger.record
    def cut(self,*args):
        if after_commit: original(self,*args)
        raise Cut()
    monkeypatch.setattr(Ledger,'record',cut)
    with pytest.raises(Cut): launch(lab)
    assert (root/'report.json').is_file()
    assert len(Ledger(ledger).list())==int(after_commit)
    monkeypatch.setattr(Ledger,'record',original)
    report,key=launch(lab,resume=True)
    assert report['status']=='pass' and c.verify(ledger,key)
    assert calls==['dot','portable','pcb','joint']


def cut_after_dot(lab,monkeypatch):
    original=lab[3]
    def cut(root,job,number,fd):
        if job['id']=='portable': raise Cut()
        original(root,job,number,fd)
    monkeypatch.setattr(r,'execute_attempt',cut)
    with pytest.raises(Cut): launch(lab)
    monkeypatch.setattr(r,'execute_attempt',original)


@pytest.mark.parametrize('damage',[
    'plan','mode','source','tool','checkpoint','checksum','artifact','extra','symlink',
    'fifo','journal_state','journal_result','journal_order','journal_attempt','root_extra',
    'premature_final','snapshot','ledger','missing_attempt'])
def test_fail_closed(lab,monkeypatch,tmp_path,damage):
    cut_after_dot(lab,monkeypatch)
    root,ledger,calls,_=lab
    p=plan(); execute=True
    journal=r.load(root)
    if damage=='plan':
        p['limits']['timeout']+=1
    elif damage=='mode':
        execute=False
    elif damage=='source':
        monkeypatch.setattr(c,'source_manifest',lambda:{'changed':'x'})
    elif damage=='tool':
        monkeypatch.setattr(r,'tool_identity',lambda execute:{'changed':True})
    elif damage=='checkpoint':
        (root/'checkpoint.json').write_text('{')
    elif damage=='checksum':
        r.atomic(root/'checkpoint.json',{'body':journal,'sha256':'0'*64})
    elif damage=='artifact':
        (root/journal['jobs'][0]['result']['report']).write_text('altered')
    elif damage=='extra':
        (root/'attempts/dot/1/extra').write_text('untracked')
    elif damage=='symlink':
        (root/'attempts/dot/1/link').symlink_to(tmp_path)
    elif damage=='fifo':
        os.mkfifo(root/'attempts/dot/1/fifo')
    elif damage=='journal_state':
        journal['jobs'][0]['state']='preview'; r.save(root,journal)
    elif damage=='journal_result':
        journal['jobs'][0]['result']['report']='../../escape'; r.save(root,journal)
    elif damage=='journal_order':
        journal['jobs'][2]['state']='running'; r.save(root,journal)
    elif damage=='journal_attempt':
        journal['jobs'][0]['attempts'][0]['number']=True; r.save(root,journal)
    elif damage=='root_extra':
        (root/'foreign').write_text('unowned')
    elif damage=='premature_final':
        r.atomic(root/'report.json',{'status':'pass'})
    elif damage=='snapshot':
        r.atomic(root/'sources.json',{})
    elif damage=='ledger':
        ledger=tmp_path/'other.db'
    elif damage=='missing_attempt':
        import shutil
        shutil.rmtree(root/'attempts/dot/1')
    with pytest.raises((ValueError,OSError,KeyError)):
        r.run(p,root,ledger,execute=execute,resume=True)
    assert calls==['dot']
    assert not ledger.exists() or not Ledger(ledger).list()


def test_attempt_exhaustion(lab,monkeypatch):
    root,ledger,calls,_=lab
    def cut(*args): raise Cut()
    monkeypatch.setattr(r,'execute_attempt',cut)
    with pytest.raises(Cut): launch(lab)
    with pytest.raises(Cut): launch(lab,resume=True)
    with pytest.raises(ValueError,match='budget exhausted'): launch(lab,resume=True)
    assert not calls and not Ledger(ledger).list()
    j=r.load(root)
    assert [a['state'] for a in j['jobs'][0]['attempts']]==['interrupted','interrupted']


def test_failure_no_retry(lab,monkeypatch):
    calls=mock_engines(monkeypatch,fail='dot')
    report,key=launch(lab)
    assert report['status']=='fail'
    assert [x['status'] for x in report['jobs']]==['fail','blocked','blocked','pass']
    assert launch(lab,resume=True)==(report,key)
    assert calls==['dot','joint']


def test_lock_and_path_guards(lab,tmp_path):
    root,ledger,calls,_=lab
    lock=root.with_name('.'+root.name+'.recovery.lock')
    with r.lock(lock):
        with pytest.raises(ValueError,match='writer'): launch(lab)
    # Persistent lock file does not prevent recovery once descriptor closes.
    assert lock.is_file()
    with pytest.raises(ValueError): r.run(plan(),root,root/'db')
    link=tmp_path/'link'; link.symlink_to(tmp_path,target_is_directory=True)
    with pytest.raises(ValueError,match='symlink'): r.run(plan(),link/'nested',ledger)
    with pytest.raises(ValueError): r.run(plan(),root,ledger,execute=1)
    with pytest.raises(ValueError): r.run(plan(),root,ledger,resume=True)
    launch(lab)
    with pytest.raises(ValueError,match='overlaps'): r.run(plan(),root/'nested'/'deeper',ledger)
    assert not (root/'nested').exists()
    assert calls==['dot','portable','pcb','joint']


def test_group_still_live(lab,monkeypatch):
    root,_,_,_=lab
    cut_after_dot(lab,monkeypatch)
    folder=root/'attempts/portable/1'
    r.atomic(folder/'worker.json',{'pgid':os.getpgrp()})
    with pytest.raises(ValueError,match='process group still active'): launch(lab,resume=True)
    (folder/'worker.json').unlink()
    assert launch(lab,resume=True)[0]['status']=='pass'


def test_real_preview_subprocess(tmp_path):
    p=plan(); root=tmp_path/'preview'; ledger=tmp_path/'ledger.db'
    clean,key=c.run(p,tmp_path/'clean',ledger)
    report,rkey=r.run(p,root,ledger)
    assert report['status']==clean['status']=='preview'
    assert [x['status'] for x in report['jobs']]==[x['status'] for x in clean['jobs']]
    assert c.verify(ledger,rkey) and c.verify(ledger,key)
    assert r.run(p,root,ledger,resume=True)==(report,rkey)
    assert report['recovery']['charged_route_trials']==0


def test_recovery_cli(lab,tmp_path,capsys):
    root,ledger,_,_=lab
    p=tmp_path/'plan.json'; r.atomic(p,plan())
    args=['--plan',str(p),'--out',str(root),'--ledger',str(ledger),'--execute']
    assert r.main(args)==0
    key=json.loads(capsys.readouterr().out)['campaign_id']
    assert r.main(args+['--resume'])==0
    assert json.loads(capsys.readouterr().out)['campaign_id']==key


def test_tool_identity(tmp_path,monkeypatch):
    for name in r.TOOLS:
        p=tmp_path/name
        p.write_text(name)
        p.chmod(0o700)
    monkeypatch.setenv('PATH',str(tmp_path))
    first=r.tool_identity(True)
    assert set(first['tools'])==set(r.TOOLS)
    (tmp_path/r.TOOLS[0]).write_text('different')
    assert first!=r.tool_identity(True)
    (tmp_path/r.TOOLS[0]).unlink()
    with pytest.raises(ValueError,match='missing recovery tool'): r.tool_identity(True)


def test_atomic_tmp_and_noncanonical(tmp_path):
    p=tmp_path/'data.json'
    p.with_suffix('.json.tmp').write_text('interrupted')
    r.atomic(p,{'x':1})
    assert r.read(p)=={'x':1}
    p.write_text('{"x": 1}')
    with pytest.raises(ValueError,match='noncanonical'): r.read(p)
    p.with_suffix('.json.tmp').symlink_to(p)
    with pytest.raises(ValueError): r.atomic(p,{'x':2})


def test_worker_guard(lab,monkeypatch):
    cut_after_dot(lab,monkeypatch)
    with pytest.raises(ValueError,match='not authorized'): r.worker(lab[0],'portable',2)


def test_sealed_empty_directory_tamper(lab):
    root,ledger,_,_=lab
    _,key=launch(lab)
    (root/'attempts/dot/1/untracked-empty').mkdir()
    # The low-level ledger hashes files; the campaign verifier must additionally
    # enforce the recovery directory inventory.
    assert Ledger(ledger).verify(key)
    assert not c.verify(ledger,key)
    with pytest.raises(ValueError,match='manifest mismatch'): launch(lab,resume=True)


@pytest.mark.parametrize('bad',['hash','path','status','extra'])
def test_invalid_worker_result(lab,monkeypatch,bad):
    root,ledger,calls,original=lab
    def execute(root,job,number,fd):
        original(root,job,number,fd)
        path=r.attempt_path(root,job,number)/'result.json'
        row=r.read(path)
        if bad=='hash': row['report_sha256']='bad'
        elif bad=='path': row['report']='../outside'
        elif bad=='status': row['status']='preview'
        else: row['unexpected']=True
        r.atomic(path,row)
    monkeypatch.setattr(r,'execute_attempt',execute)
    with pytest.raises(ValueError): launch(lab)
    assert calls==['dot'] and not Ledger(ledger).list()


def test_worker_in_process(lab,monkeypatch):
    root,ledger,calls,_=lab
    # The private worker is tested directly as well as in the actual preview
    # subprocess. Mock only the process-group check because this fixture runs
    # in the test process.
    monkeypatch.setattr(r,'group_quiet',lambda folder:None)
    monkeypatch.setattr(r,'execute_attempt',lambda root,job,n,fd:r.worker(str(root),job['id'],n))
    report,key=launch(lab)
    assert report['status']=='pass' and c.verify(ledger,key)
    assert calls==['dot','portable','pcb','joint']


def test_worker_normal_failure_is_terminal(lab,monkeypatch):
    root,ledger,_,_=lab
    mock_engines(monkeypatch,fail='error')
    monkeypatch.setattr(r,'group_quiet',lambda folder:None)
    monkeypatch.setattr(r,'execute_attempt',lambda root,job,n,fd:r.worker(str(root),job['id'],n))
    report,key=launch(lab)
    assert report['status']=='fail' and report['jobs'][0]['status']=='error'
    assert report['jobs'][0]['error_type']=='OSError'
    assert c.verify(ledger,key)


def test_inherited_lock_survives_controller(tmp_path):
    import subprocess
    lock_path=tmp_path/'lock'
    ready=tmp_path/'ready'
    release=tmp_path/'release'
    code=("import sys,time; from pathlib import Path; "
          "Path(sys.argv[1]).touch(); "
          "exec('while not Path(sys.argv[2]).exists():\\n time.sleep(.01)')")
    with r.lock(lock_path) as fd:
        child=subprocess.Popen([sys.executable,'-c',code,str(ready),str(release)],pass_fds=(fd,))
    try:
        import time
        deadline=time.monotonic()+10
        while not ready.exists() and child.poll() is None and time.monotonic()<deadline:
            time.sleep(.01)
        assert ready.exists()
        with pytest.raises(ValueError,match='writer'):
            with r.lock(lock_path): pass
    finally:
        release.touch()
        try: child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill(); child.wait()
    with r.lock(lock_path): pass


@pytest.mark.parametrize('bad', [
    'job_set','unknown_state','attemptless_pass','attempt_phase','running_manifest',
    'running_mismatch','completed_reason','completed_nonterminal','blocked_without_dep',
    'blocked_with_attempt','nonterminal_result','attempt_dir_extra','attempt_root_extra',
    'attempt_root_file','attempt_parent_file','running_folder_file','symlink_dir'])
def test_structural_journal_faults(lab,monkeypatch,bad):
    cut_after_dot(lab,monkeypatch)
    root,ledger,calls,_=lab
    j=r.load(root)
    dot,portable,pcb,joint=j['jobs']
    if bad=='job_set': j['jobs'].pop()
    elif bad=='unknown_state': dot['state']='unknown'
    elif bad=='attemptless_pass': dot['attempts']=[]
    elif bad=='attempt_phase': dot['attempts'][0]['state']='unknown'
    elif bad=='running_manifest': portable['attempts'][0]['manifest']={}
    elif bad=='running_mismatch':
        portable['state']='pending'
    elif bad=='completed_reason': dot['attempts'][0]['reason']='fake'
    elif bad=='completed_nonterminal': dot['state']='pending'
    elif bad=='blocked_without_dep':
        dot.update(state='blocked',attempts=[])
    elif bad=='blocked_with_attempt':
        # The first job genuinely failed, so portable must not have run.
        dot['state']='fail'
        result_path=root/'attempts/dot/1/dot/report.json'
        report=json.loads(result_path.read_text()); report['comparison_ready']=False
        c.write_json(result_path,report)
        raw=r.read(root/'attempts/dot/1/result.json')
        raw.update(status='fail',report_sha256=r.file_digest(result_path))
        r.atomic(root/'attempts/dot/1/result.json',raw)
        dot['attempts'][0]['manifest']=r.inventory(root/'attempts/dot/1')
        dot['result'].update(status='fail',report_sha256=raw['report_sha256'])
    elif bad=='nonterminal_result': portable['result']={'status':'pass'}
    elif bad=='attempt_dir_extra': (root/'attempts/dot/2').mkdir(); (root/'attempts/dot/3').mkdir()
    elif bad=='attempt_root_extra': (root/'attempts/unknown').mkdir()
    elif bad=='attempt_root_file':
        (root/'attempts').rename(root/'old-attempts')
        (root/'attempts').write_text('not a directory')
    elif bad=='attempt_parent_file':
        (root/'attempts/portable/1').rmdir()
        (root/'attempts/portable').rmdir()
        (root/'attempts/portable').write_text('not a directory')
    elif bad=='running_folder_file':
        (root/'attempts/portable/1').rmdir()
        (root/'attempts/portable/1').write_text('not a directory')
    elif bad=='symlink_dir': (root/'attempts/dot/1/linked').symlink_to(root/'attempts/portable',target_is_directory=True)
    r.save(root,j)
    with pytest.raises((ValueError,OSError,KeyError)): launch(lab,resume=True)
    assert calls==['dot'] and not Ledger(ledger).list()


def test_interrupted_reason_and_phase(lab,monkeypatch):
    root,ledger,calls,_=lab
    def cut(*args): raise Cut()
    monkeypatch.setattr(r,'execute_attempt',cut)
    with pytest.raises(Cut): launch(lab)
    with pytest.raises(Cut): launch(lab,resume=True)
    j=r.load(root)
    j['jobs'][0]['attempts'][0]['reason']='unexpected'
    r.save(root,j)
    with pytest.raises(ValueError,match='interruption reason'): launch(lab,resume=True)
    assert not calls and not Ledger(ledger).list()


def test_cut_before_attempt_mkdir(lab,monkeypatch):
    root,ledger,calls,_=lab
    original=r.save
    def cut(root,journal):
        original(root,journal)
        if journal['jobs'][0]['state']=='running': raise Cut()
    monkeypatch.setattr(r,'save',cut)
    with pytest.raises(Cut): launch(lab)
    assert not (root/'attempts/dot').exists()
    monkeypatch.setattr(r,'save',original)
    report,key=launch(lab,resume=True)
    assert c.verify(ledger,key) and report['status']=='pass'
    assert calls==['dot','portable','pcb','joint']
    attempts=r.load(root)['jobs'][0]['attempts']
    assert attempts[0]['manifest']=={} and attempts[0]['state']=='interrupted'


def test_stale_temp_cleanup(lab,monkeypatch):
    cut_after_dot(lab,monkeypatch)
    root,ledger,_,_=lab
    (root/'checkpoint.json.tmp').write_text('incomplete')
    report,key=launch(lab,resume=True)
    assert report['status']=='pass' and c.verify(ledger,key)
    assert not (root/'checkpoint.json.tmp').exists()


@pytest.mark.parametrize('damage',['source','tool','plan_file','source_file','checkpoint_file'])
def test_drift_before_seal(lab,monkeypatch,damage):
    root,ledger,calls,original=lab
    def execute(root,job,number,fd):
        original(root,job,number,fd)
        if job['id']=='joint':
            if damage=='source': monkeypatch.setattr(c,'source_manifest',lambda:{'changed':'hash'})
            elif damage=='tool': monkeypatch.setattr(r,'tool_identity',lambda execute:{'changed':True})
            elif damage=='plan_file':
                p=plan(); p['limits']['timeout']+=1; r.atomic(root/'plan.json',p)
            elif damage=='source_file': r.atomic(root/'sources.json',{})
    original_save=r.save
    def save(root,journal):
        original_save(root,journal)
        if damage=='checkpoint_file' and journal['jobs'][-1]['state']=='pass':
            r.atomic(root/'checkpoint.json',{'body':{},'sha256':r.digest(c.canonical({}))})
    monkeypatch.setattr(r,'execute_attempt',execute)
    monkeypatch.setattr(r,'save',save)
    with pytest.raises(ValueError,match='changed'): launch(lab)
    assert calls==['dot','portable','pcb','joint']
    assert not Ledger(ledger).list() and not (root/'report.json').exists()


@pytest.mark.parametrize('name',['report.json','progress.json'])
def test_existing_final_mismatch(lab,monkeypatch,name):
    root,ledger,calls,_=lab
    original=Ledger.record
    def cut(*args): raise Cut()
    monkeypatch.setattr(Ledger,'record',cut)
    with pytest.raises(Cut): launch(lab)
    r.atomic(root/name,{'status':'forged'})
    monkeypatch.setattr(Ledger,'record',original)
    with pytest.raises(ValueError,match='existing final evidence differs'): launch(lab,resume=True)
    assert calls==['dot','portable','pcb','joint'] and not Ledger(ledger).list()


@pytest.mark.parametrize('field,value',[
    ('execute',1),('status','fail'),('schema','invalid'),('sources_unchanged',False),
    ('routing_trials_bound',True),('routing_trials_bound',99),('limits',{}),
    ('manufacturing_authorized',True),('physical_validation','pass'),
    ('plan_sha256','bad'),('source_manifest_sha256','bad'),('jobs',[]),('recovery',{})])
def test_sealed_report_contract(lab,field,value):
    root,ledger,_,_=lab
    report,_=launch(lab)
    with pytest.raises(ValueError):
        r.sealed_journal(root,plan(),{**report,field:value},ledger)


def test_sealed_plan_mismatch_and_extra_root(lab):
    root,ledger,_,_=lab
    report,key=launch(lab)
    p=plan(); p['limits']['timeout']+=1
    with pytest.raises(ValueError,match='snapshot mismatch'):
        r.sealed_journal(root,p,report,ledger)
    (root/'foreign-empty').mkdir()
    assert Ledger(ledger).verify(key) and not c.verify(ledger,key)
    with pytest.raises(ValueError,match='unexpected sealed'):
        launch(lab,resume=True)


@pytest.mark.parametrize('damage',['status_flip','error_type','error_text'])
def test_worker_result_semantics(lab,monkeypatch,damage):
    root,ledger,calls,original=lab
    def execute(root,job,number,fd):
        original(root,job,number,fd)
        path=r.attempt_path(root,job,number)/'result.json'
        row=r.read(path)
        if damage=='status_flip': row['status']='fail'
        elif damage=='error_type': row={'status':'error','error_type':42,'error':'x'}
        else: row={'status':'error','error_type':'OSError','error':False}
        r.atomic(path,row)
    monkeypatch.setattr(r,'execute_attempt',execute)
    with pytest.raises(ValueError,match='qualification status mismatch|invalid error evidence'): launch(lab)
    assert calls==['dot'] and not Ledger(ledger).list()


def test_worker_rechecks_plan_before_dispatch(lab,monkeypatch):
    root,ledger,calls,_=lab
    cut_after_dot(lab,monkeypatch)
    p=plan(); p['limits']['timeout']+=1; r.atomic(root/'plan.json',p)
    with pytest.raises(ValueError,match='worker plan or source'):
        r.worker(str(root),'portable',1)
    assert calls==['dot']


def test_tool_libexec_fingerprint(tmp_path,monkeypatch):
    bin_dir=tmp_path/'bin'; bin_dir.mkdir()
    lib=tmp_path/'libexec'; lib.mkdir()
    for name in r.TOOLS:
        p=bin_dir/name; p.write_text(name); p.chmod(0o700)
    binary=lib/r.TOOLS[0]; binary.write_text('v1')
    monkeypatch.setenv('PATH',str(bin_dir))
    before=r.tool_identity(True)
    assert before['tools'][r.TOOLS[0]]['libexec'][0]==str(binary)
    binary.write_text('v2')
    assert r.tool_identity(True)!=before


def test_path_and_lock_collisions(lab,tmp_path):
    root,ledger,_,_=lab
    lock_path=root.with_name('.'+root.name+'.recovery.lock')
    with pytest.raises(ValueError,match='overlaps'): r.run(plan(),root,lock_path)
    assert not lock_path.exists()
    file=tmp_path/'file'; file.write_text('x')
    with pytest.raises(ValueError,match='non-directory'): r.safe_path(file/'child')
    with pytest.raises(ValueError,match='traversal'): r.safe_path(root/'..'/'child')
    folder=tmp_path/'not-a-db'; folder.mkdir()
    with pytest.raises(ValueError,match='nonregular'): r.run(plan(),root,folder)
    os.link(file,lock_path)
    with pytest.raises(ValueError,match='linked'):
        with r.lock(lock_path): pass
    assert file.read_text()=='x'


def test_worker_group_permission_denial(tmp_path,monkeypatch):
    r.atomic(tmp_path/'worker.json',{'pgid':123})
    def deny(*args): raise PermissionError()
    monkeypatch.setattr(r.os,'killpg',deny)
    with pytest.raises(ValueError,match='cannot confirm'): r.group_quiet(tmp_path)


def test_adaptive_recovered_decisions_match_clean(lab,monkeypatch,tmp_path):
    from host import adaptive, board, portable
    root,ledger,_,_=lab
    p=plan()
    p['jobs']=[p['jobs'][1]]
    p['jobs'][0]['depends_on']=[]
    def qualify(target,out,**kw):
        report={'schema':1,'target':target,'seeds':kw['seeds'],
                'all_requested_qualified':True,
                'boards':[{'board':bid,'device':board.board_parameters(bid)[1],
                           'family':board.board_parameters(bid)[2],
                           'clock_mhz':board.board_parameters(bid)[3],
                           'qualified':True,'measurement':{'min_fmax_mhz':board.board_parameters(bid)[3]*1.5}}
                          for bid in kw['boards']]}
        out.mkdir(); c.write_json(out/'report.json',report)
        return report
    monkeypatch.setattr(portable,'qualify',qualify)
    report,key=launch(lab,p=p)
    clean,clean_key=c.run(p,tmp_path/'clean',ledger,execute=True)
    assert report['status']==clean['status']=='pass'
    follow=adaptive.derive(ledger,key,budget=2,pool=[42,7])
    oracle=adaptive.derive(ledger,clean_key,budget=2,pool=[42,7])
    assert follow['plan']==oracle['plan']
    assert follow['decisions']==oracle['decisions']
    assert follow['decisions'][0]['decision']=='schedule'
    assert follow['decisions'][0]['followup_job']=='follow-01'
    exhausted=adaptive.derive(ledger,key,budget=1,pool=[7])
    assert exhausted['decisions'][0]['reason']=='insufficient_remaining_budget'
    out=tmp_path/'proposal'
    adaptive.generate(ledger,key,out,budget=2,pool=[42,7])
    assert adaptive.check(ledger,out)
    (root/'attempts/portable/1/extra-empty').mkdir()
    with pytest.raises(ValueError,match='integrity'): adaptive.derive(ledger,key)


def test_failed_preview_and_cli(lab,monkeypatch,tmp_path,capsys):
    root,ledger,_,_=lab
    mock_engines(monkeypatch,fail='error')
    report,key=launch(lab,execute=False)
    assert report['status']=='fail' and report['jobs'][0]['status']=='error'
    assert c.verify(ledger,key)
    p=tmp_path/'plan.json'; r.atomic(p,plan())
    assert r.main(['--plan',str(p),'--out',str(root),'--ledger',str(ledger),'--resume'])==1
    assert json.loads(capsys.readouterr().out)['campaign_id']==key


def test_resume_missing_ledger(tmp_path):
    with pytest.raises(ValueError,match='missing recovery ledger'):
        r.run(plan(),tmp_path/'missing',tmp_path/'absent.db',resume=True)
    assert not (tmp_path/'absent.db').exists()


def test_platform_rejection_before_side_effects(tmp_path,monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(r,'os',SimpleNamespace(name='nt'))
    with pytest.raises(ValueError,match='POSIX'): r.run(plan(),tmp_path/'run',tmp_path/'db')
    with pytest.raises(ValueError,match='POSIX'):
        with r.lock(tmp_path/'lock'): pass
    assert not list(tmp_path.iterdir())


def test_inventory_walk_error(tmp_path,monkeypatch):
    def broken(folder,*,followlinks,onerror):
        onerror(PermissionError('directory enumeration failed'))
    monkeypatch.setattr(r.os,'walk',broken)
    with pytest.raises(PermissionError,match='enumeration'): r.inventory(tmp_path)


def test_wrong_ledger_kind(lab):
    root,ledger,_,_=lab
    root.mkdir(); c.write_json(root/'report.json',{})
    Ledger(ledger).record('benchmark',root)
    with pytest.raises(ValueError,match='sealed campaign'): launch(lab,resume=True)


def test_final_verification_failure(lab,monkeypatch):
    root,ledger,_,_=lab
    monkeypatch.setattr(c,'verify',lambda *args:False)
    with pytest.raises(RuntimeError,match='seal verification failed'): launch(lab)
    assert len(Ledger(ledger).list())==1


def test_recovery_entrypoint(tmp_path,monkeypatch):
    import runpy
    # Cover the actual module entry point on a tiny genuine preview.
    p=plan(); p['jobs']=[p['jobs'][0]]
    plan_path=tmp_path/'plan.json'; r.atomic(plan_path,p)
    root=tmp_path/'run'; ledger=tmp_path/'db'
    monkeypatch.setattr(sys,'argv',['host.recovery','--plan',str(plan_path),
                                  '--out',str(root),'--ledger',str(ledger)])
    # runpy warns because the module is already imported by these tests.
    with pytest.warns(RuntimeWarning,match='found in sys.modules'):
        with pytest.raises(SystemExit) as exc:
            runpy.run_module('host.recovery',run_name='__main__')
    assert exc.value.code==0
    assert c.verify(ledger,Ledger(ledger).list()[0]['id'])
