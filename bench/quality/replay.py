"""Replay an outdoor -> indoor correction on synthetic V3 slots inside an isolated stack."""
import json
import os
from pathlib import Path
import subprocess
import time
import uuid
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

root = Path(__file__).parent
project = "scene-notice-" + uuid.uuid4().hex[:10]
os.environ["POSTGRES_PASSWORD"] = uuid.uuid4().hex


def compose(*args, data=None):
    return subprocess.check_output(["docker","compose","-p",project,"-f",str(root/"compose.yaml"),
                                    *args],text=True,input=data).strip()


def sql(script):
    return compose("exec","-T","db","psql","-XqAt","-U","scene","-v","ON_ERROR_STOP=1",data=script)


def publish(node, notice, expected, operation=None):
    data = urlencode(dict(action="notice:"+notice,expected=expected,
                          operationId=operation or uuid.uuid4())).encode()
    with urlopen(node+"/internal/publish",data,timeout=10) as r:
        return json.load(r)


def read(node,part,version=0):
    args = urlencode(dict(bbox="126.91,37.54,126.93,37.56",at="2031-01-01T12:00:00+09:00",
                          mode="P",screen="rain",version=version,kind="ALL"))
    with urlopen(node+"/api/v3/"+part+"?"+args,timeout=10) as r:
        body=json.load(r)
        return body["version"],[pin["id"] for pin in body["pins"]]


def run():
    compose("up","-d","--build","--wait","--scale","app=3")
    a,b,writer = ["http://"+compose("port","--index",str(i),"app","8080") for i in range(1,4)]
    assert len({a,b,writer})==3
    for path in ("v2/generation","v3/schema","v3/fixture"):
        sql((root.parent/(path+".sql")).read_text())
    old, correction, late = [str(uuid.uuid4()) for _ in range(3)]
    sql(f"""INSERT INTO venue_notices VALUES
      ('{old}','transfer-slot','prism','feed','2031-01-01 07:00+09','https://example.org/list'),
      ('{correction}','transfer-slot','ff','official','2031-01-01 08:00+09','https://example.org/rain'),
      ('{late}','transfer-slot','prism','feed','2031-01-01 09:00+09','https://example.org/list');""")
    v=publish(writer,old,0)["version"]
    assert read(a,"a")== (v,["prism"])
    op=uuid.uuid4()
    start=time.monotonic_ns()
    new=publish(writer,correction,v,op)["version"]
    assert read(a,"a")== (new,[]) and read(b,"b")== (new,["ff"])
    elapsed=(time.monotonic_ns()-start)/1e6
    assert read(b,"b",v)==(v,[])
    assert publish(a,correction,v,op)["replay"]
    for notice in (old,late):
        try:
            publish(b,notice,new)
        except HTTPError as error:
            assert error.code==409
        else:
            raise AssertionError("stale feed accepted")
        assert read(a,"a")== (new,[]) and read(b,"b")== (new,["ff"])
    assert sql("SELECT place_id FROM slots WHERE slot_id='title-a'")=="prism"
    print(f"JVMs=3 version={v}->{new} replay=ok rejected=2 pinned=ok latest=ff unrelated=prism publish+two_reads_ms={elapsed:.2f}")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    try:
        run()
    finally:
        compose("down","--rmi","local")
