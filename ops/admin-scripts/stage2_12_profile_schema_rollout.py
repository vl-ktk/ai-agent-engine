"""Activate only the tested authenticated-profile schema fix in the MCP addon.
Keep Keycloak, Caddy, core, grants, credentials, routes and Chromium unchanged.
No model turns, owner credential reads or new user sessions. Roll back on failure.
"""
import hashlib
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.error
import urllib.request

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
OLD = "ca406a95ee48cd24a7ec9daeda591fe242d8043e"
CANDIDATE = "7f2d8a686e980f0e7a92bc3bc86ef1f8ecdf578d"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
SOURCE = Path(__file__).resolve().parents[2]
UNIT = "ae-web18-browser.service"
TUNNELS = ("ae-web18-tunnel.service","ae-web18-tunnel-gpt1.service","ae-web18-tunnel-gpt2.service")
SERVICES = (UNIT,"ae-controller.service","ae-backup.timer","ae-keycloak.service","ae-oauth-edge.service",
            "ae-web18-chromium.service",*TUNNELS)
ORIGIN = "https://62.83.131.128"
META = "/.well-known/oauth-protected-resource/mcp"

def load(name):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+".py"))
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def need(ok, code):
    if not ok:
        raise RuntimeError(code)

def report(code):
    print("PROFILE_FIX "+code,flush=True)

def main():
    source=os.environ["AE_SOURCE_SHA"]
    need(os.geteuid()==0 and os.environ["AE_EXPECTED_CURRENT"]==CORE
         and re.fullmatch(r"[0-9a-f]{40}",source) is not None,"REQUEST_HOLD")
    base=load("web18_authorized_project_bind")
    auth=load("stage2_12_activate_mailbox_auth")
    rollout=load("web18_mail_runtime_rollout")
    probe=load("stage2_12_oauth_contract_probe")
    edge=load("stage2_12_keycloak_https_edge")
    tunnel=load("stage2_12_connect_agent_tunnels")
    old_python=APP/"releases"/OLD/"venv/bin/python"
    env={"PATH":"/usr/sbin:/usr/bin:/bin","LANG":"C.UTF-8","HOME":str(STATE)}
    ctl=lambda *args:base.external(["/usr/bin/systemctl",*args],timeout=60)
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),probe.NoRedirect())
    def public_checks():
        for headers in ({},{"Authorization":"Bearer invalid"}):
            try:
                op.open(urllib.request.Request(ORIGIN+"/mcp",headers=headers),timeout=8)
                raise RuntimeError("PUBLIC_UNAUTHENTICATED_ACCEPTED")
            except urllib.error.HTTPError as e:
                need(e.code==401 and ORIGIN+META in e.headers.get("WWW-Authenticate",""),"PUBLIC_CHALLENGE_HOLD")
        meta=probe.fetch(op,ORIGIN+META)
        need(meta.get("resource")==ORIGIN+"/mcp" and
             meta.get("authorization_servers")==[ORIGIN+"/realms/aie-agents"] and
             "agent.mailbox" in meta.get("scopes_supported",[]),"PUBLIC_METADATA_HOLD")
    def schema(python, fixed):
        out=base.external(["/usr/sbin/runuser","-u","ae-runtime","--",str(python),"-I","-B","-c",probe.PROFILE_PROBE],
                          env=env,timeout=60).decode().strip().splitlines()
        lines=[x for x in out if x.startswith("PROFILE_SCHEMA ")]
        need(len(lines)==1,"PROFILE_SCHEMA_RECEIPT_HOLD")
        row=json.loads(lines[0][len("PROFILE_SCHEMA "):])
        keys=("id_declared_string","id_required","additional_properties_false","name_declared_string")
        need(row.get("output_schema_present") is True and row.get("object_type") is True
             and all(row.get(k) is fixed for k in keys),"PROFILE_SCHEMA_EXPECTATION_HOLD")
    paths=(auth.UNIT_PATH,edge.CONF/"Caddyfile",STATE/"config.json",STATE/"agent-oauth.json")
    def fixed_state():
        return (os.readlink(ROOT/"current"),tuple(hashlib.sha256(p.read_bytes()).hexdigest() for p in paths),
                rollout.fingerprint(),tuple(base.system_active(u) for u in SERVICES if u!=UNIT and u not in TUNNELS))
    need(os.readlink(APP/"current")=="releases/"+OLD,"ADDON_RELEASE_HOLD")
    need(os.readlink(ROOT/"current")=="releases/"+CORE,"CORE_RELEASE_HOLD")
    need(all(base.system_active(u) for u in (UNIT,"ae-controller.service","ae-backup.timer","ae-keycloak.service","ae-oauth-edge.service")),"SERVICE_BASELINE_HOLD")
    need([x for x in auth.unit_bytes(auth.UNIT_PATH).decode().splitlines() if x.startswith("ExecStart=")]
         ==[auth.AUTH_EXEC+" --agent-oauth-config-file "+str(STATE/"agent-oauth.json")],"UNIT_EXEC_HOLD")
    before=fixed_state()
    base.compare_main()
    base.mcp_idle(old_python)
    public_checks()
    # Prior accepted profile setup required all three tunnels active. The failed
    # rollout stopped their Requires= MCP dependency; restore only the enabled
    # units with an inactive transition in that specific failed attempt.
    start=datetime(2026,11,25,14,38,53,tzinfo=timezone.utc).timestamp()
    end=datetime(2026,11,25,14,39,6,tzinfo=timezone.utc).timestamp()
    def unit_value(unit, field):
        return base.external(["/usr/bin/systemctl","show",unit,"--property="+field,"--value"],timeout=12).decode().strip()
    observed={u:base.system_active(u) for u in TUNNELS}
    report("PRE_RECOVERY "+json.dumps({"addon_old":True,"mcp_active":True,"tunnels":observed},sort_keys=True))
    for unit in TUNNELS:
        if observed[unit]:
            continue
        need(unit_value(unit,"ActiveState")=="inactive" and unit_value(unit,"UnitFileState")=="enabled",
             "TUNNEL_NOT_PRIOR_ENABLED_INACTIVE_HOLD")
        stamp=unit_value(unit,"InactiveEnterTimestamp")
        epoch=int(base.external(["/usr/bin/date","-d",stamp,"+%s"],timeout=10).decode().strip())
        need(start<=epoch<=end,"TUNNEL_STOP_NOT_FROM_FAILED_ROLLOUT_HOLD")
        dependencies=unit_value(unit,"Requires").split()
        need(UNIT in dependencies,"TUNNEL_DEPENDENCY_CHANGED_HOLD")
    def restore_tunnels():
        for unit,port in zip(TUNNELS,(9382,9383,9384)):
            if not base.system_active(unit):
                ctl("start",unit)
            tunnel.ready(port,attempts=45)
            need(base.system_active(unit),"TUNNEL_RESTORE_HOLD")
    base.compare_main()
    restore_tunnels()
    need(fixed_state()==before,"RECOVERY_BASELINE_HOLD")
    report("ALL_THREE_EXISTING_TUNNELS_READY")
    schema(old_python,False)
    report("BASELINE_OLD_DEFECT_CONFIRMED")
    # Bind exact tested package files, not merely a version string.
    req=urllib.request.Request("https://api.github.com/repos/vl-ktk/ai-agent-engine/git/trees/"+CANDIDATE+"?recursive=1",
                               headers={"User-Agent":"ai-agent-engine-profile-fix"})
    with urllib.request.urlopen(req,timeout=20) as response:
        tree=json.load(response)
    need(not tree.get("truncated"),"CANDIDATE_TREE_HOLD")
    expected={x["path"]:x["sha"] for x in tree["tree"] if x["type"]=="blob" and
              (x["path"].startswith("ai_agent_engine/") or x["path"]=="pyproject.toml")}
    def blob(path):
        content=path.read_bytes()
        return hashlib.sha1(b"blob "+str(len(content)).encode()+b"\0"+content).hexdigest()
    files={str(p.relative_to(SOURCE)) for p in (SOURCE/"ai_agent_engine").rglob("*") if p.is_file()}
    files.add("pyproject.toml")
    need(files==set(expected) and all(blob(SOURCE/p)==sha for p,sha in expected.items()),"TESTED_PACKAGE_CHANGED_HOLD")
    interpreter=base.stage_new_release(source)
    base.external([str(interpreter),"-m","pip","install","--disable-pip-version-check","PyJWT==2.15.1"],timeout=120)
    schema(interpreter,True)
    report("INSTALLED_CANDIDATE_SCHEMA_PASS")
    def checks(python):
        base.http_health()
        base.mcp_idle(python)
        legacy=base.external(["/usr/sbin/runuser","-u","ae-runtime","--",str(python),"-I","-c",auth.PROBE],env=env,timeout=100)
        need(legacy.strip()==b"MAILBOX_AUTH_LOCAL_3_PASS","LEGACY_AUTH_HOLD")
        public_checks()
        for unit,port in zip(TUNNELS,(9382,9383,9384)):
            need(base.system_active(unit),"TUNNEL_STATE_HOLD")
            tunnel.ready(port,attempts=20)
        need(fixed_state()==before,"BASELINE_CHANGED_HOLD")
    base.compare_main()
    base.mcp_idle(old_python)
    need(fixed_state()==before and os.readlink(APP/"current")=="releases/"+OLD,"PRE_SWITCH_HOLD")
    stopped=switched=False
    try:
        stopped=True
        ctl("stop",UNIT)
        need(not base.system_active(UNIT),"SOLE_WRITER_HOLD")
        need(fixed_state()==before,"STOPPED_BASELINE_HOLD")
        rollout.swap(source)
        switched=True
        ctl("start",UNIT)
        restore_tunnels()
        checks(interpreter)
        schema(interpreter,True)
        base.compare_main()
        need(os.readlink(APP/"current")=="releases/"+source,"FINAL_RELEASE_HOLD")
        report(json.dumps({"status":"PASS","addon_release":source,"addon_rollback":OLD,
                           "core_unchanged":True,"legacy_preserved":True,"profile_schema_fixed":True,
                           "actual_chatgpt_connection_verified":False},sort_keys=True))
    except BaseException:
        if stopped:
            ctl("stop",UNIT)
            if switched:
                rollout.swap(OLD)
            ctl("start",UNIT)
            restore_tunnels()
            checks(old_python)
            report("ROLLBACK_OLD_ADDON_RESTORED")
        raise

if __name__=="__main__":
    try:
        main()
    except Exception as e:
        code=str(e)
        report("HOLD_"+(code if re.fullmatch(r"[A-Z0-9_]{1,100}",code) else type(e).__name__))
        raise SystemExit(1) from None
