"""Append-only experiment index. A hash verifies local artifact integrity, not trust."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def manifest(folder):
    folder=Path(folder)
    if folder.is_symlink(): raise ValueError('symlink experiment root')
    folder=folder.resolve()
    if not (folder/'report.json').is_file(): raise ValueError('missing experiment report')
    files={}
    for p in sorted(folder.rglob('*')):
        if p.is_symlink(): raise ValueError('symlink in experiment')
        if p.is_file(): files[p.relative_to(folder).as_posix()]=sha(p)
        elif not p.is_dir(): raise ValueError('nonregular experiment artifact')
    return files


class Ledger:
    def __init__(self,path):
        self.path=Path(path).resolve(); self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS experiments (id TEXT PRIMARY KEY, kind TEXT NOT NULL, folder TEXT NOT NULL UNIQUE, manifest TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
            db.execute("CREATE TRIGGER IF NOT EXISTS no_update BEFORE UPDATE ON experiments BEGIN SELECT RAISE(ABORT,'immutable experiment'); END")
            db.execute("CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON experiments BEGIN SELECT RAISE(ABORT,'immutable experiment'); END")
            db.execute("CREATE TRIGGER IF NOT EXISTS no_replace BEFORE INSERT ON experiments WHEN EXISTS (SELECT 1 FROM experiments WHERE id=NEW.id OR folder=NEW.folder) BEGIN SELECT RAISE(ABORT,'immutable experiment'); END")
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=10)
        try:
            with db: yield db
        finally: db.close()
    def record(self,kind,folder):
        if kind not in ('evolution','expression','benchmark','explore','deploy','campaign','lineage','partition','laboratory','coevolution'): raise ValueError('unknown experiment kind')
        folder=Path(folder)
        if folder.is_symlink(): raise ValueError('symlink experiment root')
        folder=folder.resolve()
        if self.path.is_relative_to(folder): raise ValueError('ledger must be outside experiment')
        files=manifest(folder); raw=json.dumps(files,sort_keys=True,separators=(',',':'))
        key=hashlib.sha256(json.dumps([kind,str(folder),raw],separators=(',',':')).encode()).hexdigest()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute('SELECT id FROM experiments WHERE folder=?',(str(folder),)).fetchone()
            if old:
                if old[0]!=key: raise ValueError('recorded folder changed')
                return key
            db.execute('INSERT INTO experiments(id,kind,folder,manifest) VALUES(?,?,?,?)',(key,kind,str(folder),raw))
        return key
    def list(self):
        with self.connect() as db:
            return [dict(zip(('id','kind','folder','created'),r)) for r in db.execute('SELECT id,kind,folder,created FROM experiments ORDER BY created,id')]
    def verify(self,key):
        with self.connect() as db: row=db.execute('SELECT folder,manifest FROM experiments WHERE id=?',(key,)).fetchone()
        if row is None: raise KeyError(key)
        expected=json.loads(row[1]); folder=Path(row[0]);
        try: actual=manifest(folder)
        except (OSError,ValueError): return False
        return actual==expected
