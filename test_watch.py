import json, os, subprocess, sys, tempfile, time
from pathlib import Path

with tempfile.TemporaryDirectory() as folder:
    root=Path(folder)
    env=dict(os.environ,WECHAT_CLI_HOME=folder)
    cmd=[sys.executable,"-I","-B",str(Path(__file__).resolve().with_name("wechat_cli.py"))]
    def run(*args):
        return json.loads(subprocess.check_output(cmd+list(args),env=env))["data"]
    def wait_for(test):
        for _ in range(35):
            state=run("status")
            if test(state):
                return state
            time.sleep(.25)
        raise AssertionError(state)
    proc=subprocess.Popen(cmd+["watch","--interval","1"],env=env,stdout=subprocess.PIPE)
    try:
        wait_for(lambda s:s["running"])
        box=root/"inbox"
        def put(name,data):
            tmp=box/".partial"
            tmp.write_text(data,encoding="utf-8")
            tmp.replace(box/name)
        msg=dict(account="test",chat_id="one",timestamp=int(time.time()),content="同步测试",id="1")
        put("bad.json","[")
        put("ok.jsonl",json.dumps(msg))
        wait_for(lambda s:s.get("messages")==1 and s["scan"]["errors"])
        put("bad.json",json.dumps([dict(msg,id="2")]))
        wait_for(lambda s:s.get("messages")==2 and not s["scan"]["errors"])
        assert run("stop")["stop_requested"]
        assert proc.wait(timeout=5)==0
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
    assert run("watch","--once")["scan"]["unchanged"]==2
    put("ok.jsonl",json.dumps(msg)+"\n"+json.dumps(dict(msg,id="3")))
    assert run("watch","--once")["scan"]["inserted"]==1
    assert len(run("search","--keyword","同步测试")["items"])==3
    assert not run("status")["older_than_24h"]
    print("PASS")
