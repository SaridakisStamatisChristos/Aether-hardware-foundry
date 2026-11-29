"""Opt-in job-granularity durable digital campaign recovery (POSIX only).

Local consistency, not hostile-writer protection or signed attestation.
A running attempt is never promoted after interruption, even if it left a report.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

from host import campaign as c
from host.ledger import Ledger

SCHEMA = 'aether-campaign-checkpoint/1'
MAX_ATTEMPTS = 2
TOOLS = ('yosys', 'nextpnr-himbaechel', 'gowin_pack', 'nextpnr-ice40',
         'icepack', 'iverilog', 'vvp')
TERMINAL = ('pass', 'preview', 'fail', 'error', 'blocked', 'deferred')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def safe_path(path):
    """Reject symlinks in existing components, including dangling ones."""
    if '..' in Path(path).parts:
        raise ValueError('parent traversal is not a recovery path')
    path = Path(os.path.abspath(path))
    for part in reversed((path, *path.parents)):
        if part.is_symlink():
            raise ValueError('unsafe symlink: ' + str(part))
        if part.exists() and part != path and not part.is_dir():
            raise ValueError('non-directory ancestor')
    return path


def regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('unsafe nonregular or linked file: ' + str(path))


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic(path, value):
    data = c.canonical(value) + b'\n'
    tmp = path.with_name(path.name + '.tmp')
    if tmp.exists() or tmp.is_symlink():
        regular(tmp)
        tmp.unlink()
    with tmp.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)
    sync_dir(path.parent)


def read(path):
    regular(path)
    data = path.read_bytes()
    value = json.loads(data)
    if data != c.canonical(value) + b'\n':
        raise ValueError('noncanonical recovery JSON')
    return value


@contextmanager
def lock(path):
    if os.name != 'posix':
        raise ValueError('durable campaign recovery requires POSIX flock/fsync')
    import fcntl
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        regular(path)
        if (os.fstat(fd).st_dev, os.fstat(fd).st_ino) != (path.stat().st_dev, path.stat().st_ino):
            raise ValueError('lock replaced')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError('campaign already has a writer') from exc
        yield fd
    finally:
        # Do not explicitly unlock: a surviving worker inherits this open
        # description and must retain the lock after controller death.
        os.close(fd)


def tool_identity(execute):
    identity = {'python': sys.version, 'platform': sys.platform,
                'executable': file_digest(Path(sys.executable).resolve())}
    if execute:
        identity['tools'] = {}
        for name in TOOLS:
            found = shutil.which(name)
            if found is None:
                raise ValueError('missing recovery tool: ' + name)
            resolved = Path(found).resolve(strict=True)
            entry = {'launcher': str(resolved), 'sha256': file_digest(resolved)}
            # OSS CAD Suite commonly places real executables behind bin/
            # launchers. Bind those bytes too when the layout exposes them.
            executable = Path(found).absolute().parent.parent/'libexec'/name
            if executable.is_file():
                binary = executable.resolve(strict=True)
                entry['libexec'] = [str(binary),file_digest(binary)]
            identity['tools'][name] = entry
        identity['environment'] = {k: os.environ.get(k) for k in
                                   ('PATH', 'LD_LIBRARY_PATH', 'PYTHONPATH',
                                    'PYTHONHOME', 'OSS_CAD_SUITE_PATH')}
    return identity


def inventory(folder, *, durable=False):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('unsafe attempt directory')
    files = {}
    def fail(error):
        raise error
    for here, dirs, names in os.walk(folder, followlinks=False, onerror=fail):
        root = Path(here)
        for name in dirs:
            p = root/name
            if p.is_symlink() or not p.is_dir():
                raise ValueError('unsafe attempt subdirectory')
            files[p.relative_to(folder).as_posix()+'/'] = None
        for name in names:
            p = root/name
            regular(p)
            files[p.relative_to(folder).as_posix()] = file_digest(p)
            if durable:
                with p.open('rb') as stream:
                    os.fsync(stream.fileno())
        if durable:
            sync_dir(root)
    return files


def save(root, journal):
    atomic(root/'checkpoint.json',
           {'body': journal, 'sha256': digest(c.canonical(journal))})


def load(root):
    envelope = read(root/'checkpoint.json')
    c.fields(envelope, ('body', 'sha256'))
    body = envelope['body']
    if digest(c.canonical(body)) != envelope['sha256']:
        raise ValueError('checkpoint checksum mismatch')
    return body


def attempt_path(root, job, number):
    return root/'attempts'/job['id']/str(number)


def group_quiet(folder):
    marker = folder/'worker.json'
    if not marker.exists() and not marker.is_symlink():
        return
    row = read(marker)
    c.fields(row, ('pgid',))
    pid = c.integer(row['pgid'], 2, 2**31-1)
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return
    except PermissionError as exc:
        raise ValueError('cannot confirm previous attempt process group is quiet') from exc
    raise ValueError('previous attempt process group still active')


def worker(root, ident, number):
    """Private subprocess entry; receives an inherited controller lock FD."""
    root = Path(root)
    journal = load(root)
    plan = read(root/'plan.json')
    jobs, _ = c.normalize(plan)
    by_id = {j['id']: j for j in jobs}
    job = by_id[ident]
    entry = journal['jobs'][list(by_id).index(ident)]
    if entry['attempts'][-1] != {'number': number, 'state': 'running'}:
        raise ValueError('worker is not authorized by checkpoint')
    identity=journal['identity']
    if (digest(c.canonical(plan))!=identity['plan_sha256']
            or c.canonical(read(root/'sources.json'))!=c.canonical(identity['sources'])
            or c.source_manifest()!=identity['sources']):
        raise ValueError('worker plan or source identity mismatch')
    folder = attempt_path(root, job, number)
    atomic(folder/'worker.json', {'pgid': os.getpgrp()})
    sources = {}
    for other in journal['jobs']:
        if other['state'] == 'pass':
            sources[other['id']] = (root/other['result']['report']).parent
    try:
        result = c.perform(job, folder, by_id, plan['limits'],
                           journal['identity']['execute'], source_paths=sources, ledger_path=identity['ledger'])
    except Exception as exc:
        result = {'status': 'error', 'error_type': type(exc).__name__, 'error': str(exc)}
    atomic(folder/'result.json', result)


def execute_attempt(root, job, number, fd):
    # A new process group isolates orphaned FPGA tools. The worker retains
    # the flock even if the controller is killed, until its own exit.
    args = [sys.executable, '-c',
            'import sys; from host.recovery import worker; worker(sys.argv[1],sys.argv[2],int(sys.argv[3]))',
            str(root), job['id'], str(number)]
    subprocess.run(args, pass_fds=(fd,), start_new_session=True, check=True)


def check_result(folder, job, execute, manifest, identity):
    result = read(folder/'result.json')
    status = result.get('status')
    if status == 'error':
        c.fields(result, ('status', 'error_type', 'error'))
        if not all(isinstance(result[k], str) for k in ('error_type', 'error')):
            raise ValueError('invalid error evidence')
    else:
        c.fields(result, ('status', 'report', 'report_sha256'))
        expected = job['id'] + ('/handoff.json' if job['kind']=='handoff' else '/report.json')
        if (status not in (('pass', 'fail') if execute else ('preview',))
                or result['report'] != expected
                or result['report_sha256'] != manifest.get(expected)
                or not isinstance(result['report_sha256'], str)):
            raise ValueError('invalid attempt result evidence')
        report_path=folder/expected
        report=json.loads(report_path.read_bytes())
        if job['kind'] in ('evolution','partition','coevolution') and any(
                c.canonical(report[k])!=c.canonical(identity[k]) for k in ('sources','toolchain')):
            raise ValueError('expression attempt provenance mismatch')
        if c.qualification_status(job['kind'],report,report_path.parent,execute,job=job,ledger_path=identity['ledger'])!=status:
            raise ValueError('attempt qualification status mismatch')
        result = {**result, 'report': folder.relative_to(folder.parents[2]).as_posix()+'/'+expected}
    return {'id': job['id'], 'kind': job['kind'], **result}


def validate(root, journal, identity, jobs, execute, *, sealed=False):
    c.fields(journal, ('identity', 'jobs'))
    if c.canonical(journal['identity']) != c.canonical(identity):
        raise ValueError('recovery identity mismatch')
    attempt_root = root/'attempts'
    if attempt_root.is_symlink() or not attempt_root.is_dir():
        raise ValueError('unsafe attempts root')
    entries = journal['jobs']
    if not isinstance(entries, list) or len(entries) != len(jobs):
        raise ValueError('invalid checkpoint job set')
    allowed = 'pass' if execute else 'preview'
    prior = {}
    expected_dirs = set()
    nonterminal = False
    running = None
    for job, entry in zip(jobs, entries, strict=True):
        c.fields(entry, ('id', 'state', 'attempts'), ('result',))
        ident = job['id']
        state, attempts = entry['state'], entry['attempts']
        if (entry['id'] != ident or state not in (*TERMINAL, 'pending', 'running', 'interrupted')
                or not isinstance(attempts, list) or len(attempts)>MAX_ATTEMPTS):
            raise ValueError('invalid checkpoint state')
        if nonterminal and state != 'pending':
            raise ValueError('checkpoint execution order mismatch')
        if state not in TERMINAL:
            nonterminal = True
        blocked = [d for d in job['depends_on'] if prior.get(d) != allowed]
        expected = None
        if state in TERMINAL and (blocked or (not execute and job['kind'] in ('handoff','coevolution'))):
            expected = ({'status':'blocked', 'blocked_by':blocked} if blocked else
                        {'status':'deferred','reason':'requires qualified device artifacts'})
            expected = {'id':ident,'kind':job['kind'],**expected}
            if attempts:
                raise ValueError('nonexecuted job has attempts')
        elif state in ('blocked', 'deferred') or (attempts and blocked):
            raise ValueError('invalid dependency state')
        if attempts:
            expected_dirs.add(ident)
            parent = root/'attempts'/ident
            if parent.exists() or parent.is_symlink():
                if parent.is_symlink() or not parent.is_dir():
                    raise ValueError('unsafe job attempt root')
                actual_names = {p.name for p in parent.iterdir()}
                required = {str(n) for n in range(1,len(attempts))}
                permitted = required | {str(len(attempts))}
                if not required <= actual_names <= permitted:
                    raise ValueError('unexpected attempt directory')
            for n, attempt in enumerate(attempts, 1):
                c.fields(attempt, ('number','state'), ('manifest','reason'))
                phase = attempt['state']
                folder = attempt_path(root,job,n)
                if type(attempt['number']) is not int or attempt['number']!=n:
                    raise ValueError('attempt sequence mismatch')
                if phase == 'running':
                    if sealed or n!=len(attempts) or state!='running' or 'manifest' in attempt or 'reason' in attempt:
                        raise ValueError('invalid running attempt')
                    if folder.exists() or folder.is_symlink():
                        if folder.is_symlink() or not folder.is_dir():
                            raise ValueError('unsafe running attempt directory')
                        group_quiet(folder)
                    running = (job, entry, folder)
                elif phase in ('interrupted','completed'):
                    if inventory(folder)!=attempt.get('manifest'):
                        raise ValueError('attempt artifact manifest mismatch')
                    if not sealed:
                        group_quiet(folder)
                    if phase=='interrupted':
                        if attempt.get('reason')!='interruption_before_verified_commit':
                            raise ValueError('invalid interruption reason')
                    if phase=='completed':
                        if 'reason' in attempt:
                            raise ValueError('completed attempt has interruption reason')
                        if n!=len(attempts) or state not in TERMINAL:
                            raise ValueError('invalid completed attempt')
                        expected = check_result(folder,job,execute,attempt['manifest'],identity)
                else:
                    raise ValueError('unknown attempt phase')
            if ((state=='running') != (attempts[-1]['state']=='running')
                    or (state=='interrupted') != (attempts[-1]['state']=='interrupted')
                    or (state in TERMINAL) != (attempts[-1]['state']=='completed')):
                raise ValueError('job/attempt phase mismatch')
        elif state not in ('pending','blocked','deferred'):
            raise ValueError('job missing attempt')
        if state in TERMINAL:
            if (expected is None or expected['status']!=state
                    or c.canonical(entry.get('result'))!=c.canonical(expected)):
                raise ValueError('checkpoint result mismatch')
            prior[ident] = state
        elif 'result' in entry or (state=='pending' and attempts):
            raise ValueError('nonterminal job contains result')
    actual = {p.name for p in attempt_root.iterdir()}
    # A crash can happen after the running checkpoint but before mkdir.
    missing = {running[0]['id']} if running else set()
    if not expected_dirs-missing <= actual <= expected_dirs:
        raise ValueError('unexpected campaign attempts')
    if sealed and any(e['state'] not in TERMINAL for e in entries):
        raise ValueError('sealed campaign contains nonterminal state')
    return running


def sealed_journal(root, plan, report, ledger_path):
    """Check recovery-specific metadata in addition to the ledger file seal."""
    journal=load(root)
    identity=journal['identity']
    jobs,total=c.normalize(plan)
    info=root.stat()
    dbinfo=Path(ledger_path).stat()
    execute=report['execute']
    if c.canonical(read(root/'plan.json'))!=c.canonical(plan):
        raise ValueError('sealed plan snapshot mismatch')
    expected={'schema':SCHEMA,'root':str(root),'device':info.st_dev,'inode':info.st_ino,
              'ledger':str(ledger_path),'ledger_device':dbinfo.st_dev,'ledger_inode':dbinfo.st_ino,
              'execute':execute,'plan_sha256':digest(c.canonical(plan)),
              'sources':read(root/'sources.json'),'logical_route_bound':total,
              'attempt_route_bound':total*MAX_ATTEMPTS if execute else 0,
              'max_attempts_per_job':MAX_ATTEMPTS}
    c.fields(identity, (*expected,'toolchain'))
    if type(execute) is not bool or any(c.canonical(identity[k])!=c.canonical(v) for k,v in expected.items()):
        raise ValueError('sealed recovery identity mismatch')
    validate(root,journal,identity,jobs,execute,sealed=True)
    if {p.name for p in root.iterdir()}!={'attempts','plan.json','sources.json','checkpoint.json','report.json','progress.json'}:
        raise ValueError('unexpected sealed recovery root artifact')
    rows=[e['result'] for e in journal['jobs']]
    charged=sum(j['routing_trials_bound']*len(e['attempts'])
                for j,e in zip(jobs,journal['jobs'],strict=True)) if execute else 0
    status='pass' if execute and all(x['status']=='pass' for x in rows) else (
        'preview' if not execute and all(x['status'] in ('preview','deferred') for x in rows) else 'fail')
    expected_recovery={'schema':SCHEMA,'attempt_route_bound':identity['attempt_route_bound'],
                       'charged_route_trials':charged,'checkpoint_sha256':file_digest(root/'checkpoint.json')}
    if (c.canonical(report.get('recovery'))!=c.canonical(expected_recovery)
            or c.canonical(report.get('jobs'))!=c.canonical(rows)
            or c.canonical(read(root/'progress.json'))!=c.canonical(rows)
            or report.get('status')!=status
            or report.get('schema')!=c.SCHEMA
            or report.get('sources_unchanged') is not True
            or type(report.get('routing_trials_bound')) is not int
            or report.get('routing_trials_bound')!=total
            or c.canonical(report.get('limits'))!=c.canonical(plan['limits'])
            or report.get('manufacturing_authorized') is not False
            or report.get('physical_validation')!='not_run'
            or report.get('plan_sha256')!=file_digest(root/'plan.json')
            or report.get('source_manifest_sha256')!=file_digest(root/'sources.json')):
        raise ValueError('sealed recovery report mismatch')
    return journal


def put_final(path, value):
    if path.exists() or path.is_symlink():
        if c.canonical(read(path)) != c.canonical(value):
            raise ValueError('existing final evidence differs')
    else:
        atomic(path, value)


def run(plan, out, ledger_path, *, execute=False, resume=False):
    if type(execute) is not bool or type(resume) is not bool:
        raise ValueError('invalid recovery mode')
    if os.name!='posix':
        raise ValueError('durable campaign recovery requires POSIX flock/fsync')
    plan = json.loads(c.canonical(plan))
    jobs,total = c.normalize(plan)
    root, ledger_path = safe_path(out), safe_path(ledger_path)
    lock_path = root.with_name('.'+root.name+'.recovery.lock')
    if (ledger_path.is_relative_to(root) or root.is_relative_to(ledger_path)
            or ledger_path.is_relative_to(lock_path) or lock_path.is_relative_to(ledger_path)):
        raise ValueError('ledger overlaps campaign')
    if ledger_path.exists():
        regular(ledger_path)
    if resume and not ledger_path.is_file():
        raise ValueError('missing recovery ledger')
    ledger = Ledger(ledger_path)
    for row in ledger.list():
        other = Path(row['folder'])
        if other != root and (root.is_relative_to(other) or other.is_relative_to(root)
                              or lock_path.is_relative_to(other) or ledger_path.is_relative_to(other)):
            raise ValueError('recovery overlaps sealed experiment')
    root.parent.mkdir(parents=True,exist_ok=True)
    with lock(lock_path) as fd:
        sealed = next((r for r in ledger.list() if r['folder']==str(root)),None)
        if sealed is not None:
            if not resume:
                raise FileExistsError(root)
            if sealed['kind']!='campaign' or not ledger.verify(sealed['id']):
                raise ValueError('sealed campaign integrity failed')
            report=read(root/'report.json')
            if c.canonical(read(root/'plan.json'))!=c.canonical(plan) or report['execute'] is not execute:
                raise ValueError('sealed recovery identity mismatch')
            sealed_journal(root,plan,report,ledger_path)
            return report,sealed['id']
        if resume:
            if not root.is_dir():
                raise ValueError('missing recovery root')
        else:
            root.mkdir(exist_ok=False)
            (root/'attempts').mkdir()
            sync_dir(root.parent)
        info = root.stat()
        sources = c.source_manifest()
        identity = {'schema':SCHEMA,'root':str(root),'device':info.st_dev,'inode':info.st_ino,
                    'ledger':str(ledger_path),'ledger_device':ledger_path.stat().st_dev,'ledger_inode':ledger_path.stat().st_ino,
                    'execute':execute,'plan_sha256':digest(c.canonical(plan)),
                    'sources':sources,'toolchain':tool_identity(execute),
                    'logical_route_bound':total,'attempt_route_bound':total*MAX_ATTEMPTS if execute else 0,
                    'max_attempts_per_job':MAX_ATTEMPTS}
        if resume:
            journal = load(root)
            if (c.canonical(read(root/'plan.json'))!=c.canonical(plan)
                    or c.canonical(read(root/'sources.json'))!=c.canonical(sources)):
                raise ValueError('plan or source snapshot mismatch')
        else:
            atomic(root/'plan.json',plan)
            atomic(root/'sources.json',sources)
            journal = {'identity':identity,'jobs':[{'id':j['id'],'state':'pending','attempts':[]} for j in jobs]}
            save(root,journal)
        for p in root.iterdir():
            if p.name not in ('plan.json','sources.json','checkpoint.json','attempts',
                              'progress.json','report.json','checkpoint.json.tmp','progress.json.tmp','report.json.tmp'):
                raise ValueError('unexpected campaign root artifact')
            if p.name!='attempts':
                regular(p)
        running = validate(root,journal,identity,jobs,execute)
        if any(e['state'] not in TERMINAL for e in journal['jobs']):
            if any((root/name).exists() for name in ('progress.json','report.json','progress.json.tmp','report.json.tmp')):
                raise ValueError('premature final evidence')
        for name in ('checkpoint.json.tmp','progress.json.tmp','report.json.tmp'):
            p = root/name
            if p.exists():
                p.unlink()
                sync_dir(root)
        if running:
            job,entry,folder = running
            folder.mkdir(parents=True,exist_ok=True)
            sync_dir(folder.parent)
            sync_dir(folder.parent.parent)
            entry['attempts'][-1].update(state='interrupted',reason='interruption_before_verified_commit',manifest=inventory(folder,durable=True))
            entry['state']='interrupted'
            save(root,journal)
        results = {}
        for job,entry in zip(jobs,journal['jobs'],strict=True):
            ident = job['id']
            if entry['state'] in TERMINAL:
                results[ident]=entry['result']
                continue
            blocked = [d for d in job['depends_on'] if results[d]['status']!=('pass' if execute else 'preview')]
            if blocked:
                result={'id':ident,'kind':job['kind'],'status':'blocked','blocked_by':blocked}
            elif not execute and job['kind'] in ('handoff','coevolution'):
                result={'id':ident,'kind':job['kind'],'status':'deferred','reason':'requires qualified device artifacts'}
            else:
                number=len(entry['attempts'])+1
                if number>MAX_ATTEMPTS:
                    raise ValueError('interrupted job attempt budget exhausted')
                entry['state']='running'
                attempt={'number':number,'state':'running'}
                entry['attempts'].append(attempt)
                save(root,journal)  # charge the full upper bound before starting
                folder=attempt_path(root,job,number)
                folder.mkdir(parents=True,exist_ok=False)
                sync_dir(folder.parent)
                sync_dir(folder.parent.parent)
                execute_attempt(root,job,number,fd)
                group_quiet(folder)
                files=inventory(folder,durable=True)
                result=check_result(folder,job,execute,files,identity)
                attempt.update(state='completed',manifest=files)
            entry.update(state=result['status'],result=result)
            results[ident]=result
            save(root,journal)
        validate(root,journal,identity,jobs,execute)
        if c.source_manifest()!=sources or c.canonical(tool_identity(execute))!=c.canonical(identity['toolchain']):
            raise ValueError('source or toolchain changed during campaign')
        if (c.canonical(read(root/'plan.json'))!=c.canonical(plan)
                or c.canonical(read(root/'sources.json'))!=c.canonical(sources)
                or c.canonical(load(root))!=c.canonical(journal)):
            raise ValueError('final campaign snapshot changed')
        ordered=list(results.values())
        complete=all(r['status']=='pass' for r in ordered)
        preview_ok=all(r['status'] in ('preview','deferred') for r in ordered)
        report={'schema':c.SCHEMA,'status':'pass' if execute and complete else 'preview' if not execute and preview_ok else 'fail',
                'execute':execute,'plan_sha256':file_digest(root/'plan.json'),
                'source_manifest_sha256':file_digest(root/'sources.json'),
                'sources_unchanged':True,'routing_trials_bound':total,'limits':plan['limits'],
                'jobs':ordered,'physical_validation':'not_run','manufacturing_authorized':False,
                'evidence_scope':'local consistency; no signed CI or hardware attestation',
                'recovery':{'schema':SCHEMA,'attempt_route_bound':identity['attempt_route_bound'],
                            'charged_route_trials':sum(j['routing_trials_bound']*len(e['attempts'])
                                for j,e in zip(jobs,journal['jobs'],strict=True)) if execute else 0,
                            'checkpoint_sha256':file_digest(root/'checkpoint.json')}}
        put_final(root/'progress.json',ordered)
        put_final(root/'report.json',report)
        sealed_journal(root,plan,report,ledger_path)
        key=ledger.record('campaign',root)
        if not c.verify(ledger_path,key):
            raise RuntimeError('campaign seal verification failed')
        return report,key


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--ledger',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--resume',action='store_true')
    a=p.parse_args(argv)
    report,key=run(json.loads(a.plan.read_text()),a.out,a.ledger,execute=a.execute,resume=a.resume)
    print(json.dumps({'campaign_id':key,'report':report},indent=2,sort_keys=True))
    return int(report['status']=='fail')


if __name__=='__main__':
    raise SystemExit(main())
