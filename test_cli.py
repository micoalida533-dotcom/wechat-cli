import json, os, subprocess, sys, tempfile
from pathlib import Path

def call(*args,ok=True):
    result=subprocess.run([sys.executable,"-I","-B",str(Path(__file__).with_name("wechat_cli.py")),*args],
        capture_output=True,encoding="utf-8",env=dict(os.environ,WECHAT_CLI_HOME=str(home)))
    doc=json.loads(result.stdout)
    assert doc["ok"]==ok and result.returncode==(0 if ok else 2),doc
    return doc.get("data")

with tempfile.TemporaryDirectory() as tmp:
    home=Path(tmp)/"测试目录"
    src=Path(tmp)/"log.jsonl"
    row=dict(account="a",chat_id="x",chat_name="同名",time="2026-12-18 11:00:00",sender="甲",text="测试%🌙",id="1")
    rows=[row,dict(row,account="b"),dict(row,chat_id="y",kind="group",id="2")]
    src.write_text("\n".join(json.dumps(r) for r in rows),encoding="utf-8")
    assert call("sync","--source",str(src),"--only-chat","y")["skipped"]==2
    assert call("sync","--source",str(src))["inserted"]==2
    assert call("sync","--source",str(src))["duplicates"]==3
    assert len(call("accounts"))==2
    assert len(call("groups")["items"])==1
    call("history","--chat","同名",ok=False)
    assert call("history","--account","a","--chat","x","--sender","甲","--since","2026-12-18","--until","2026-12-19")["items"][0]["content"]==row["text"]
    assert call("search","--keyword","%","--limit","1")["next_offset"]==1
    assert len(call("search","--keyword","🌙","--kind","direct")["items"])==2
    src.write_text(json.dumps(dict(row,id="3"))+"\n{",encoding="utf-8")
    call("sync","--source",str(src),ok=False)
    assert call("doctor")["messages"]==3
    csvfile=Path(tmp)/"log.csv"
    csvfile.write_text("timestamp,content,sender\n1797600000000,你好,乙\n",encoding="utf-8-sig")
    assert call("sync","--source",str(csvfile),"--account","c","--chat","p")["derived_ids"]==1
    doc=Path(tmp)/"log.json"
    doc.write_text(json.dumps({"messages":[dict(row,id="3")]}),encoding="utf-8")
    assert call("sync","--source",str(doc))["inserted"]==1
    assert call("doctor")["integrity"]=="ok"
    print("PASS")
