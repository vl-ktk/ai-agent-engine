"""Activate only a staged isolated-task release, with stopped-writer drains.

No credential rotation, config change, browser interaction or task creation.
Run only via a separately approved owner administrative request.
"""
import json
import os
import re
import stat
from pathlib import Path
import importlib.util


def helper(name):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+".py"))
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def load_receipt(path, *, old, core, version, uid=0):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"r",encoding="utf-8") as f:
        s=os.fstat(f.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_uid==uid
             and stat.S_IMODE(s.st_mode)==0o600 and s.st_size<=1024,
             "STAGED_RECEIPT_HOLD")
        receipt=json.load(f)
    need(type(receipt) is dict and set(receipt)=={"source","version","old","core"}
         and receipt["old"]==old and receipt["core"]==core
         and receipt["version"]==version and type(receipt["source"]) is str
         and re.fullmatch("[0-9a-f]{40}",receipt["source"])
         and receipt["source"] not in (old,core),"STAGED_RECEIPT_HOLD")
    return receipt["source"]


def new_probe(old_probe):
    before='admin={"task_assign","task_delegate","task_revoke","task_collect","browser_open_registered_chat","browser_rotate_registered_chat","browser_dispatch_capability_task","task_reserve_return","task_reserve_proposal","task_exchange_status","task_exchange_advance","task_exchange_admit"}'
    after=before[:-1]+',"task_chain_admit","task_chain_status"}'
    count="len(names)==39"
    need(old_probe.count(before)==1 and old_probe.count(count)==1,"PROBE_DRIFT")
    return old_probe.replace(before,after).replace(count,"len(names)==41")


def verify_registry(path):
    """Read only: verify both existing logical IDs registered by startup."""
    from contextlib import closing
    import sqlite3
    need(path.is_file() and not path.is_symlink(),"REGISTRY_DB_HOLD")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        rows=db.execute("""SELECT agent_id,first_registered_at FROM ae_logical_agent_registry
            WHERE owner_id=? AND project_id=? ORDER BY agent_id""",
            ("vl-ktk","ai-agent-engine")).fetchall()
        need([row[0] for row in rows]==["gpt1","gpt2"]
             and all(type(row[1]) in (int,float) and row[1]>0 for row in rows),
             "CONFIGURED_REGISTRY_HOLD")


def probe_with_ui(old_probe):
    before='   assert {t.name for t in (await client.list_tools()).tools}=={"task_read","task_submit"}'
    after='''   tools=(await client.list_tools()).tools
   assert {t.name for t in tools}=={"task_read","task_submit","render_activation_probe"}
   tool=next(t for t in tools if t.name=="render_activation_probe")
   assert "ui://aie/activation-probe.html" in str(tool)
   assert not tool.input_schema.get("properties")
   result=await client.call_tool("render_activation_probe",{})
   assert not result.is_error and "no message has been sent" in str(result)
   resource=await client.read_resource("ui://aie/activation-probe.html")
   assert "AIE_NATIVE_UI_PROBE" in str(resource)'''
    need(old_probe.count(before)==1,"UI_PROBE_DRIFT")
    return old_probe.replace(before,after)


def probe_with_lifecycle(old_probe):
    before='   assert {t.name for t in tools}=={"task_read","task_submit","render_activation_probe"}'
    after='   assert {t.name for t in tools}=={"task_read","task_submit","render_activation_probe","render_panel_lifecycle_probe","sample_panel_lifecycle"}'
    marker='   assert "AIE_NATIVE_UI_PROBE" in str(resource)'
    extra=marker+'''
   tool=next(t for t in tools if t.name=="render_panel_lifecycle_probe")
   assert "ui://aie/panel-lifecycle-probe.html" in str(tool)
   sample=next(t for t in tools if t.name=="sample_panel_lifecycle")
   assert not sample.input_schema.get("properties")
   assert "visibility" in str(sample) and "app" in str(sample)
   result=await client.call_tool("sample_panel_lifecycle",{})
   assert not result.is_error and "AIE_PANEL_SAMPLE" in str(result)
   resource=await client.read_resource("ui://aie/panel-lifecycle-probe.html")
   assert "sample_panel_lifecycle" in str(resource)
   assert "ui/message" not in str(resource)'''
    need(old_probe.count(before)==1 and old_probe.count(marker)==1,"LIFECYCLE_PROBE_DRIFT")
    return old_probe.replace(before,after).replace(marker,extra)


def probe_with_readback(old_probe):
    before='   assert not sample.input_schema.get("properties")'
    after='   assert set(sample.input_schema.get("properties",{}))=={"run_id","sequence","visibility"}'
    marker='    result=await client.call_tool("browser_task_status",{})'
    extra='''    if role=="owner":
     report=await client.call_tool("panel_lifecycle_status",{})
     assert not report.is_error
     data=json.loads(report.content[0].text)
     assert data["storage"]=="process_local" and data["identity_verified"] is False
     assert isinstance(data["runs"],list)
    else:
     assert "panel_lifecycle_status" not in names
'''+marker
    need(old_probe.count(before)==1 and old_probe.count(marker)==1
         and old_probe.count("len(names)==41")==1,"READBACK_PROBE_DRIFT")
    return old_probe.replace(before,after).replace(marker,extra).replace(
        "len(names)==41","len(names)==42").replace(
        '   assert (await client.call_tool("browser_task_status",{})).is_error',
        '   assert (await client.call_tool("panel_lifecycle_status",{})).is_error\n'
        '   assert (await client.call_tool("browser_task_status",{})).is_error')


def main():
    stage=helper("stage2_12_panel_readback_stage")
    guard=helper("stage2_12_task_release_guard")
    base=helper("web18_authorized_project_bind")
    auth=helper("stage2_12_activate_mailbox_auth")
    worker=helper("stage2_12_enable_task_connector")
    old_probe=helper("stage2_12_chat_rotation_activate").new_probe(
        helper("stage2_12_registered_chat_activate").new_probe(
            helper("stage2_12_isolated_task_activate").new_probe(worker.PROBE)))
    old_probe=helper("stage2_12_owner_dispatch_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_correlated_return_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_agent_proposal_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_exchange_state_activate").new_probe(old_probe)
    old_probe=helper("stage2_12_exchange_recovery_activate").new_probe(old_probe)
    old_probe=probe_with_lifecycle(probe_with_ui(new_probe(old_probe)))
    rollout=helper("web18_mail_runtime_rollout")
    tunnel=helper("stage2_12_connect_agent_tunnels")
    import pwd
    need(os.geteuid()==0 and os.environ.get("AE_EXPECTED_CURRENT")==stage.CORE
         and re.fullmatch("[0-9a-f]{32}",os.environ.get("AE_REQUEST_ID","")),
         "ACTIVATION_REQUEST_HOLD")
    old=stage.OLD
    new=load_receipt(stage.RECEIPT,old=old,core=stage.CORE,version=stage.VERSION)
    need(new=="9a6eacda0bcb65edd55c1be2986fac05ca2162ad","STAGED_SOURCE_DRIFT")
    owner=pwd.getpwnam("ae-runtime")
    read=lambda p:tunnel.private_file(p,owner,read=True)
    raw=auth.unit_bytes(auth.UNIT_PATH)
    need([s for s in raw.decode().splitlines() if s.startswith("ExecStart=")]
         ==[auth.AUTH_EXEC+worker.FLAG],"WORKER_UNIT_HOLD")
    configs={p:read(p) for p in (stage.STATE/"config.json",stage.STATE/"tunnel/config.yaml",
                  stage.STATE/"tunnel-gpt1/config.yaml",worker.CONFIG)}
    need(worker.URL_NEW in configs[worker.CONFIG] and
         worker.HEADER_NEW in configs[worker.CONFIG],"WORKER_CONFIG_HOLD")
    routes=rollout.fingerprint()
    services=(*worker.KEEP,worker.UNIT,*worker.TUNNELS)
    before={u:base.system_active(u) for u in services}
    need(all(before[u] for u in (*worker.KEEP[:3],worker.UNIT,*worker.TUNNELS)),
         "BASELINE_SERVICE_HOLD")
    env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8","HOME":str(stage.STATE)}
    ctl=lambda *args:base.external(["/usr/bin/systemctl",*args],timeout=90)
    def current():
        value=os.readlink(stage.APP/"current")
        need(value in ("releases/"+old,"releases/"+new),"ADDON_POINTER_HOLD")
        return value.split("/",1)[1]
    def unchanged():
        fields=base.external(["/usr/bin/systemctl","show",worker.UNIT,"--no-pager",
            "--property=FragmentPath","--property=DropInPaths"]).decode().splitlines()
        need(set(fields)=={"FragmentPath="+str(auth.UNIT_PATH),"DropInPaths="}
             and os.readlink(stage.ROOT/"current")=="releases/"+stage.CORE
             and auth.unit_bytes(auth.UNIT_PATH)==raw
             and all(read(p)==v for p,v in configs.items())
             and rollout.fingerprint()==routes
             and all(base.system_active(u)==before[u] for u in worker.KEEP),
             "LIVE_STATE_CHANGED")
    def stop():
        ctl("stop",*worker.TUNNELS)
        ctl("stop",worker.UNIT)
    def stopped_check():
        unchanged()
        need(not any(base.system_active(u) for u in (worker.UNIT,*worker.TUNNELS)),
             "WRITER_STOP_HOLD")
    def drain(direction):
        guard.check_drain(stage.STATE/"tasks.sqlite",direction)
    def local(target):
        unchanged()
        need(current()==target and base.system_active(worker.UNIT),"LOCAL_RELEASE_HOLD")
        base.http_health()
        interpreter=stage.APP/"releases"/target/"venv/bin/python"
        probe=old_probe if target==old else probe_with_readback(old_probe)
        out=base.external(["/usr/sbin/runuser","-u","ae-runtime","--",str(interpreter),
            "-I","-c",probe],timeout=100,env=env)
        need(out.strip()==b"WORKER_LOCAL_ISOLATION_PASS","LOCAL_PROBE_HOLD")
        if target==new:
            verify_registry(stage.STATE/"tasks.sqlite")
    def ingress(target):
        unchanged()
        need(current()==target and all(base.system_active(u) for u in worker.TUNNELS),
             "INGRESS_HOLD")
        for port in (9382,9383,9384):
            tunnel.ready(port,attempts=20)
    need(current()==old,"BASELINE_ADDON_HOLD")
    release=stage.APP/"releases"/new
    s=release.lstat()
    need(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,
         "STAGED_RELEASE_HOLD")
    interpreter=release/"venv/bin/python"
    result=base.external([str(interpreter),"-I","-c",
        "from importlib.metadata import version; "
        "from ai_agent_engine.task_capabilities import TaskCapabilityStore; "
        "print(version('ai-agent-engine'))"],timeout=40)
    need(result.strip().decode()==stage.VERSION,"STAGED_VERSION_HOLD")
    base.compare_main()
    local(old)
    ingress(old)
    base.compare_main()
    def swap(target):
        if target==new:
            base.compare_main()
            need(current()==old,"ADDON_DRIFT")
        else:
            need(current()==new,"ADDON_DRIFT")
        rollout.swap(target)
    guard.switch(old=old,new=new,stop=stop,
        start_local=lambda:ctl("start",worker.UNIT),
        start_ingress=lambda:ctl("start",*worker.TUNNELS),
        current=current,swap=swap,stopped_check=stopped_check,drain=drain,
        verify_local=local,verify_ingress=ingress)
    print("PANEL_READBACK_ACTIVATE "+json.dumps({"status":"ACTIVATED_PASS",
        "version":stage.VERSION,"addon":new,"rollback":old,"core":stage.CORE,
        "worker_connector_enabled":True,"worker_tools":5,"owner_tools":42,
        "routes_preserved":True,"configured_agents":2,"registry_verified":True,"ui_resource_verified":True,"lifecycle_sample_verified":True,"owner_readback_verified":True,
        "config_changed":False,"credentials_changed":False},
        sort_keys=True),flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        code=str(exc)
        print("PANEL_READBACK_ACTIVATE HOLD_"+(code if re.fullmatch("[A-Z0-9_]{1,120}",code)
              else type(exc).__name__),flush=True)
        raise SystemExit(1) from None
