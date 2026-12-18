"""Offline WeChat export index. Python 3.10+."""
import argparse, csv, hashlib, json, os, sqlite3, sys
import re, platform, shutil, time
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE = Path(getattr(globals().get("__loader__"),"archive",__file__)).resolve().parent
HOME = Path(os.environ.get("WECHAT_CLI_HOME") or BASE / "private")
DB = HOME / "index.sqlite3"
TZ = timezone(timedelta(hours=8))
SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(
 account TEXT, chat TEXT, name TEXT, kind TEXT, PRIMARY KEY(account,chat));
CREATE TABLE IF NOT EXISTS messages(
 account TEXT, chat TEXT, mid TEXT, ts INTEGER, seq INTEGER, sender TEXT,
 sender_id TEXT, type TEXT, content TEXT, PRIMARY KEY(account,chat,mid));
CREATE INDEX IF NOT EXISTS chronology ON messages(account,chat,ts,seq);
CREATE INDEX IF NOT EXISTS recent ON messages(ts,seq);
"""
def check(cond, msg):
    if not cond:
        raise ValueError(msg)

def stamp(v):
    s = str(v).strip()
    if s.isdigit():
        n = int(s)
        return n if n >= 10**11 else n*1000
    d = datetime.fromisoformat(s.replace("Z","+00:00"))
    return int((d if d.tzinfo else d.replace(tzinfo=TZ)).timestamp()*1000)

def iso(ts):
    return datetime.fromtimestamp(ts/1000,TZ).isoformat() if ts is not None else None

def uid(vals):
    return hashlib.sha256(json.dumps(vals,ensure_ascii=False).encode()).hexdigest()

def copied(lines,day):
    header=re.compile(r"^(.+?)(?:[：:] *|[ \t]+)(?:(\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?)\s+)?(\d{1,2}:\d{2}(?::\d{2})?)(?:[ \t]+(.*))?$")
    current=None
    seq=0
    for index,raw in enumerate(lines,1):
        line=raw.rstrip("\r\n").lstrip("\ufeff")
        match=header.fullmatch(line)
        if not match:
            if current:
                current["content"]+="\n"+line
            elif line.strip():
                raise ValueError(f"第 {index} 行缺少发送者和时间")
            continue
        if current:
            current["content"]=current["content"].strip()
            check(current["content"],"缺少消息正文")
            yield current
        sender,date,clock,body=match.groups()
        check(date or day,"时间缺少日期，请用 --date YYYY-MM-DD 指定单日")
        date=re.sub(r"[/年.月]","-",date.rstrip("日")) if date else day
        dt=datetime.strptime(date+" "+clock,"%Y-%m-%d %H:%M:%S" if clock.count(":")==2 else "%Y-%m-%d %H:%M")
        seq+=1
        current=dict(sender=sender.strip(),time=dt.isoformat(),content=body or "",sequence=seq)
    check(current and current["content"].strip(),"未识别到完整消息")
    current["content"]=current["content"].strip()
    yield current

def records(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        ext = path.suffix.lower()
        if ext == ".csv":
            yield from csv.DictReader(f)
        elif ext == ".jsonl":
            for line in f:
                if line.strip():
                    yield json.loads(line)
        elif ext == ".json":
            rows = json.load(f)
            if isinstance(rows,dict):
                rows = rows.get("messages")
            check(isinstance(rows,list),"JSON 应为数组或含 messages 数组")
            yield from rows
        else:
            raise ValueError("支持 JSON、JSONL、CSV 和 manifest.json")

def sources(a):
    p = Path(a.source).resolve()
    if p.is_dir():
        p = p/"manifest.json"
    if p.name.lower() != "manifest.json":
        yield p, {}, a.account
        return
    doc = json.loads(p.read_text(encoding="utf-8-sig"))
    account = doc.get("account") or a.account
    check(not a.account or a.account == account,"清单账号不匹配")
    groups = doc.get("groups") or doc.get("chats")
    check(groups and isinstance(groups,list),"清单缺少会话")
    for g in groups:
        # Ignore original machine's absolute paths.
        child = (p.parent/Path(g["file"]).name).resolve()
        check(child.parent == p.parent and child != p,"清单文件越界")
        yield child,g,account

def sync(db,a):
    db.executescript(SCHEMA)
    total = added = fallback = skipped = 0
    chats = {}
    with db:
        db.execute("BEGIN IMMEDIATE")
        for path,g,owner in sources(a):
            n = 0
            stream=a.pasted if getattr(a,"action",None)=="paste" else records(path)
            for n,r in enumerate(stream,1):
                check(isinstance(r,dict),f"记录 {n} 格式错误")
                account = str(r.get("account") or owner or "").strip()
                chat = str(r.get("chat_id") or g.get("username") or g.get("chat_id") or a.chat or "").strip()
                check(account and chat,f"记录 {n} 缺 account 或 chat_id")
                check(not owner or account==owner,"账号冲突")
                if a.only_chat and chat not in a.only_chat:
                    skipped += 1
                    continue
                for expected in (a.chat,g.get("username"),g.get("chat_id")):
                    check(not expected or expected==chat,"会话 ID 冲突")
                key = (account,chat)
                if key not in chats:
                    old = db.execute("SELECT name,kind FROM chats WHERE account=? AND chat=?",key).fetchone()
                    name = str(a.name or r.get("chat_name") or g.get("nick_name") or g.get("name") or (old and old[0]) or chat)
                    kind = a.kind or r.get("kind") or g.get("kind") or (old and old[1]) or ("group" if chat.endswith("@chatroom") else "direct")
                    check(kind in ("group","direct"),"kind 应为 group 或 direct")
                    check(not old or old[1]==kind,"会话类型冲突")
                    db.execute("INSERT OR REPLACE INTO chats VALUES(?,?,?,?)",(*key,name,kind))
                    chats[key] = kind
                check(not r.get("kind") or r["kind"]==chats[key],"会话类型冲突")
                ts = stamp(r.get("timestamp") or r.get("time"))
                iso(ts)
                sender = str(r.get("sender_name") or r.get("sender") or r.get("sender_id") or "")
                sid = str(r.get("sender_id") or "")
                typ = str(r.get("type") or "text")
                body = r.get("content",r.get("text"))
                check(isinstance(body,str),f"记录 {n} 缺文本 content")
                mid = r.get("message_id") or r.get("id")
                if not mid:
                    fallback += 1
                    mid = uid([ts,sid or sender,typ,body])
                seq = int(r.get("sort_seq") or r.get("sequence") or 0)
                added += db.execute("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(account,chat,mid) DO NOTHING",
                    (*key,str(mid),ts,seq,sender,sid,typ,body)).rowcount
            check(g.get("message_count",n)==n,"清单条数不符，已回滚")
            total += n
        if a.only_chat:
            check(set(a.only_chat)=={c for _,c in chats},"指定会话缺失，已回滚")
    return dict(records=total, inserted=added, duplicates=total-added-skipped, skipped=skipped, chats=len(chats),derived_ids=fallback)

def query(db,a):
    where,args = [],[]
    def add(expr,*v):
        where.append(expr)
        args.extend(v)
    def clause():
        return " WHERE "+" AND ".join(where) if where else ""
    if a.account:
        add("account=?",a.account)
    if a.action=="accounts":
        return [dict(x) for x in db.execute("SELECT account,count(*) chats FROM chats"+clause()+" GROUP BY account",args)]
    if a.action=="groups":
        a.kind="group"
    if a.kind:
        add("kind=?",a.kind)
    if a.chat:
        matches = db.execute("SELECT account,chat FROM chats"+clause()+(" AND " if where else " WHERE ")+"(chat=? OR name=?)",args+[a.chat,a.chat]).fetchall()
        check(len(matches)==1,"会话不存在或重名，请用 --account 和 --chat 指定唯一 ID")
        add("account=? AND chat=?",*matches[0])
    if a.action=="history":
        check(a.chat,"history 需要 --chat")
    if a.action in ("groups","chats"):
        if a.search:
            add("instr(lower(name),lower(?))>0 OR instr(lower(chat),lower(?))>0",a.search,a.search)
            where[-1]="("+where[-1]+")"
        sql="SELECT account,chat chat_id,name,kind,count(mid) messages,max(ts) latest FROM chats LEFT JOIN messages USING(account,chat)"+clause()+" GROUP BY account,chat ORDER BY latest DESC,account,chat"
    else:
        if a.action=="search":
            check(a.keyword,"search 需要 --keyword")
            add("instr(lower(content),lower(?))>0",a.keyword)
        if a.sender:
            add("(sender=? OR sender_id=?)",a.sender,a.sender)
        if a.type:
            add("type=?",a.type)
        if a.days:
            add("ts>=?",int(datetime.now().timestamp()*1000)-a.days*86400000)
        if a.since:
            add("ts>=?",stamp(a.since))
        if a.until:
            add("ts<?",stamp(a.until))
        sql="SELECT account,chat chat_id,name chat_name,kind,mid message_id,ts,sender,sender_id,type,content FROM messages JOIN chats USING(account,chat)"+clause()+" ORDER BY ts DESC,seq DESC,account,chat,mid"
    check(1<=a.limit<=10000 and a.offset>=0,"limit 1–10000，offset 非负")
    rows = [dict(x) for x in db.execute(sql+" LIMIT ? OFFSET ?",args+[a.limit+1,a.offset])]
    for r in rows:
        if "ts" in r:
            r["time"]=iso(r.pop("ts"))
        if "latest" in r:
            r["latest"]=iso(r["latest"])
    return dict(items=rows[:a.limit],next_offset=a.offset+a.limit if len(rows)>a.limit else None)

class Parser(argparse.ArgumentParser):
    def error(self,message):
        raise ValueError(message)

def run():
    global HOME,DB
    p=Parser(prog="wechat-cli",description="离线微信记录查询 / JSON 输出 / UTC+8")
    p.add_argument("--home",type=Path,help="选择已有数据目录或独立工作目录")
    p.add_argument("--version",action="version",version="wechat-cli 1.1")
    sub=p.add_subparsers(dest="action",required=True)
    for cmd in ("doctor","sync","paste","watch","status","stop","accounts","chats","groups","history","search"):
        q=sub.add_parser(cmd)
        if cmd in ("doctor","status","stop"):
            if cmd=="doctor":
                q.add_argument("--max-age-hours",type=float,default=24)
            continue
        if cmd=="watch":
            q.add_argument("--inbox",type=Path)
            q.add_argument("--interval",type=int,default=15)
            q.add_argument("--once",action="store_true")
            q.add_argument("--only-chat",action="append")
            q.add_argument("--account")
            continue
        q.add_argument("--account")
        if cmd=="accounts":
            continue
        q.add_argument("--chat","--group",dest="chat")
        if cmd!="groups":
            q.add_argument("--kind",choices=["direct","group"])
        if cmd in ("sync","paste"):
            if cmd=="paste":
                q.add_argument("--date")
                q.set_defaults(source="stdin.txt")
            else:
                q.add_argument("--source",required=True)
            q.add_argument("--only-chat",action="append",help="只导入指定会话 ID，可重复")
            q.add_argument("--name")
            continue
        q.add_argument("--limit",type=int,default=100)
        q.add_argument("--offset",type=int,default=0)
        if cmd in ("chats","groups"):
            q.add_argument("--search")
            continue
        for flag in ("sender","type","since","until"):
            q.add_argument("--"+flag)
        q.add_argument("--days",type=int)
        if cmd=="search":
            q.add_argument("--keyword",required=True)
    a=p.parse_args()
    if a.home:
        HOME=a.home.resolve()
        DB=HOME/"index.sqlite3"
    if a.action in ("watch","status","stop","doctor"):
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from collector import control
    if a.action=="watch" and not a.inbox:
        a.inbox=HOME/"inbox"
    if a.action in ("watch","status","stop"):
        return control(HOME.resolve(),DB.resolve(),a,sync)
    if getattr(a,"days",None) is not None:
        check(a.days>0,"days 应为正数")
    if a.action=="doctor":
        check(0<a.max_age_hours<1e7,"max-age-hours 超出范围")
        info=dict(mode="offline",python=sys.executable,index=str(DB),exists=DB.is_file(),
                  os=platform.system(),version="1.1",source="exports_or_paste",
                  live_capture=False,on_path=shutil.which("wechat-cli"),readable=False,
                  freshness="missing",max_age_hours=a.max_age_hours)
        try:
            DB.stat()
            with closing(sqlite3.connect(DB.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                info["integrity"]=db.execute("PRAGMA quick_check").fetchone()[0]
                n,t=db.execute("SELECT count(*),max(ts) FROM messages").fetchone()
                age=(time.time()-t/1000)/3600 if t is not None else None
                info.update(messages=n,latest=iso(t),readable=True,
                            freshness="empty" if age is None else "future" if age<0 else "stale" if age>a.max_age_hours else "recent")
        except FileNotFoundError:
            pass
        except (OSError,sqlite3.Error) as exc:
            info.update(freshness="unknown",index_error=str(exc))
        try:
            s=control(HOME.resolve(),DB.resolve(),argparse.Namespace(action="status"),sync)
            info["watcher"]={k:s[k] for k in ("running","last_scan","heartbeat_stale","inbox","scan") if k in s}
        except (ValueError,OSError,sqlite3.Error) as exc:
            info["watcher_error"]=str(exc)
        return info
    if a.action=="paste":
        check(a.account and a.chat,"paste 需要 --account 和 --chat")
        sys.stdin.reconfigure(encoding="utf-8-sig")
        a.pasted=list(copied(sys.stdin,a.date))
    if a.action in ("sync","paste"):
        HOME.mkdir(mode=0o700,parents=True,exist_ok=True)
        with closing(sqlite3.connect(DB,timeout=15)) as db:
            return sync(db,a)
    check(DB.is_file(),"尚未建库，请先 sync --source 导出路径")
    with closing(sqlite3.connect(DB.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        return query(db,a)

if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps({"ok":True,"data":run()},ensure_ascii=not sys.stdout.isatty()))
    except Exception as e:
        print(json.dumps({"ok":False,"error":str(e)},ensure_ascii=not sys.stdout.isatty()))
        sys.exit(2)
