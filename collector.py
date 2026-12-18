"""Poll an explicit inbox of completed exports. No network or client access."""
import json, os, sqlite3, time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone, timedelta

def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")

def save(path,data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    tmp.replace(path)

def signature(p):
    files=[p]
    if p.name.lower()=="manifest.json":
        doc=json.loads(p.read_text(encoding="utf-8-sig"))
        for group in doc.get("groups") or doc.get("chats") or []:
            f=p.parent/Path(group["file"]).name
            if f.resolve().parent!=p.parent:
                raise ValueError("invalid path")
            files.append(f)
    out=[]
    for f in files:
        s=f.stat()
        out.append([f.name,s.st_mtime_ns,s.st_size])
    return out

def scan(root,seen,a,db,sync):
    if (root/"manifest.json").exists():
        raise ValueError("请将每一批清单及数据放在收件箱的独立子目录内")
    errors=[]
    pending=inserted=processed=unchanged=0
    for entry in sorted(root.iterdir()):
        if entry.name.startswith(".") or entry.resolve()!=entry:
            continue
        p=entry/"manifest.json" if entry.is_dir() else entry
        if p.suffix.lower() not in (".csv",".json",".jsonl") or not p.is_file() or p.resolve()!=p:
            continue
        try:
            sig=[a.account,a.only_chat,signature(p)]
            if seen.get(str(p))==sig:
                unchanged+=1
                continue
            if not a.once and any(time.time_ns()-s[1]<2_000_000_000 for s in sig[2]):
                pending+=1
                continue
            opts=SimpleNamespace(source=p,account=a.account,only_chat=a.only_chat,kind=None,name=None,chat=None)
            with closing(sqlite3.connect(db,timeout=15)) as conn:
                result=sync(conn,opts)
            inserted+=result["inserted"]
            processed+=1
            if signature(p)==sig[2]:
                seen[str(p)]=sig
            else:
                pending+=1
        except Exception as e:
            errors.append(dict(file=entry.name,error=type(e).__name__))
    return dict(processed=processed,inserted=inserted,unchanged=unchanged,pending=pending,errors=errors)

def acquire(lock):
    lock.seek(0)
    if os.name=="nt":
        import msvcrt
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    else:
        import fcntl
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)

def held(path):
    if not path.exists():
        return False
    with path.open("rb") as lock:
        try:
            acquire(lock)
        except OSError:
            return True
    return False

def control(home,db,a,sync):
    state=home/"watch.json"
    stop=home/"watch.stop"
    if a.action!="watch":
        data=json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
        data["running"]=bool(data.get("active") and held(home/"watch.lock"))
        data["heartbeat_stale"]=bool(data["running"] and time.time()-data["heartbeat"]>max(60,3*data["interval"]))
        if a.action=="stop":
            if data["running"]:
                stop.touch()
            return {"stop_requested":data["running"]}
        data.pop("active",None)
        data.pop("heartbeat",None)
        if db.exists():
            with closing(sqlite3.connect(db.as_uri()+"?mode=ro",uri=True)) as conn:
                n,ts=conn.execute("SELECT count(*),max(ts) FROM messages").fetchone()
                data.update(messages=n,latest=datetime.fromtimestamp(ts/1000,timezone(timedelta(hours=8))).isoformat() if ts else None,
                            older_than_24h=not ts or time.time()-ts/1000>86400)
        return data
    if not 1<=a.interval<=3600:
        raise ValueError("interval 1–3600")
    root=a.inbox.resolve()
    if root==home or root in home.parents:
        raise ValueError("请使用独立收件箱")
    home.mkdir(parents=True,exist_ok=True)
    root.mkdir(parents=True,exist_ok=True)
    cache=home/"watch-cache.json"
    with (home/"watch.lock").open("a+b") as lock:
        acquire(lock)
        stop.unlink(missing_ok=True)
        seen=json.loads(cache.read_text(encoding="utf-8")) if cache.exists() and db.exists() else {}
        data=dict(inbox=str(root),interval=a.interval,active=not a.once,started=now(),session_inserted=0)
        try:
            while not stop.exists():
                try:
                    result=scan(root,seen,a,db,sync)
                except OSError as exc:
                    result=dict(errors=[dict(error=type(exc).__name__)],processed=0,inserted=0)
                data.update(last_scan=now(),heartbeat=time.time(),scan=result)
                data["session_inserted"]+=result["inserted"]
                if result["processed"]:
                    data["last_import"]=now()
                    save(cache,seen)
                if a.once:
                    break
                save(state,data)
                for _ in range(a.interval):
                    if stop.exists():
                        break
                    time.sleep(1)
        finally:
            data.update(active=False,heartbeat=time.time())
            save(state,data)
            stop.unlink(missing_ok=True)
        return data
