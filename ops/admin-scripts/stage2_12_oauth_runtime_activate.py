"""Owner-requested rollout of the tested OAuth MCP on the existing writer.

First run the exact read-only baseline. Deploy only from the known installed
addon; preserve old token routes and service states. No user creation, grant
changes, model turns, browser changes, or credential export. On failure restore
the prior Caddy and systemd config and immutable addon symlink, not the DB.
"""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.request

SOURCE = Path(__file__).resolve().parents[2]
OLD = "080cb34c58d276efc0bb1d37d941f615a5ec447a"
CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
APP = Path("/opt/ai-agent-engine/web18-mcp")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
EDGE = "ae-oauth-edge.service"
CONFIG = STATE / "agent-oauth.json"
META = "/.well-known/oauth-protected-resource/mcp"
TUNNELS = ("ae-web18-tunnel.service", "ae-web18-tunnel-gpt1.service", "ae-web18-tunnel-gpt2.service")
CHROME = "ae-web18-chromium.service"

PUBLIC_NEGATIVE = r'''
import json
from pathlib import Path
import urllib.request,urllib.error,os
from ai_agent_engine.browser_runtime import private_file
state=Path("/var/lib/ai-agent-engine/web18-mcp")
origin=os.environ["AE_OAUTH_ORIGIN"]
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
owner=private_file(state/"owner-token").decode("ascii").strip()
tokens=json.loads(private_file(state/"mailbox-credentials.json"))
for token in [owner,*tokens.values()]:
    req=urllib.request.Request(origin+"/mcp",headers={"Authorization":"Bearer "+token})
    try:
        op.open(req,timeout=8)
        raise RuntimeError("PUBLIC_OLD_TOKEN_ACCEPTED")
    except urllib.error.HTTPError as e:
        assert e.code==401
print("OAUTH_PUBLIC_LEGACY_TOKEN_REJECTION_PASS")
'''


def load(name):
    path = Path(__file__).with_name(name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def report(message):
    print("OAUTH_RUNTIME_ACTIVATE " + message, flush=True)


def main():
    inventory = load("stage2_12_oauth_runtime_inventory")
    edge = load("stage2_12_keycloak_https_edge")
    base = load("web18_authorized_project_bind")
    auth = load("stage2_12_activate_mailbox_auth")
    rollout = load("web18_mail_runtime_rollout")
    realm = load("stage2_12_keycloak_realm_activate")
    tunnel = load("stage2_12_connect_agent_tunnels")
    current, services, ip, signing_key = inventory.main()
    edge.need(current == OLD, "ADDON_EXPECTED_RELEASE_HOLD")
    old_python = APP / "releases" / OLD / "venv/bin/python"
    source = os.environ["AE_SOURCE_SHA"]
    origin = "https://" + ip
    issuer = origin + "/realms/aie-agents"
    resource = origin + "/mcp"
    edge.need(os.environ["AE_EXPECTED_CURRENT"] == CORE, "CORE_EXPECTED_HOLD")
    # Preserve all previously active tunnels and do not activate unused ones.
    active_tunnels = tuple(name for name in TUNNELS if services[name])
    for name, port in zip(TUNNELS, (9382, 9383, 9384)):
        if services[name]:
            tunnel.ready(port, attempts=5)
    raw = auth.unit_bytes(auth.UNIT_PATH)
    edge.need([line for line in raw.decode().splitlines() if line.startswith("ExecStart=")]
              == [auth.AUTH_EXEC], "UNIT_EXEC_CHANGED")
    # No dependency that could start or stop Chromium incidentally.
    edge.need(b"ae-web18-chromium" not in raw, "BROWSER_DEPENDENCY_HOLD")
    desired = raw.replace((auth.AUTH_EXEC + "\n").encode(),
                          (auth.AUTH_EXEC + " --agent-oauth-config-file " + str(CONFIG) + "\n").encode(), 1)
    edge.need(desired != raw, "UNIT_DELTA_HOLD")
    config_bytes = (STATE / "config.json").read_bytes()
    cfg = json.loads(config_bytes)
    edge.need(cfg.get("owner_id") == "vl-ktk" and cfg.get("project_id") == "ai-agent-engine"
              and cfg.get("port") == 9381, "RUNTIME_CONFIG_HOLD")
    routes = rollout.fingerprint()
    with closing(sqlite3.connect("file:" + str(STATE / "tasks.sqlite") + "?mode=ro", uri=True)) as db:
        ids = db.execute("SELECT DISTINCT chatgpt_project_id FROM ae_chatgpt_routes WHERE owner_id=? AND project_id=?",
                         (cfg["owner_id"],cfg["project_id"])).fetchall()
    edge.need(ids == [(base.PROJECT_ID,)], "PROJECT_SCOPE_HOLD")
    caddy_path = edge.CONF / "Caddyfile"
    old_edge = caddy_path.read_bytes()
    sys.path.insert(0, str(SOURCE))
    from ai_agent_engine.agent_keycloak_proxy import render_agent_proxy, render_mcp_proxy
    edge.need(old_edge == render_agent_proxy(ip, edge.render_config(ip)).encode(), "EDGE_BASELINE_HOLD")
    new_edge = render_mcp_proxy(ip, old_edge.decode(), port=9381).encode()
    with tempfile.TemporaryDirectory(prefix="ae-oauth-mcp-validate-") as tmp:
        root = Path(tmp)
        candidate = root / "Caddyfile"
        candidate.write_bytes(new_edge)
        env = {**edge.ENV,"XDG_DATA_HOME":str(root/"data"),"XDG_CONFIG_HOME":str(root/"config")}
        edge.run("CADDY_VALIDATE", [str(edge.BIN), "validate", "--config", str(candidate),
                 "--adapter", "caddyfile"], 40, env)
    report("ACTUAL_CADDY_CANDIDATE_PASS")
    base.compare_main()
    # Use the exact source-pinned wheel produced by the admin workflow.
    interpreter = base.stage_new_release(source)
    previous_umask = os.umask(0o022)
    try:
        base.external([str(interpreter), "-m", "pip", "install", "--disable-pip-version-check",
                       "PyJWT==2.15.1"], timeout=120)
    finally:
        os.umask(previous_umask)
    # Convert verified public issuer JWK to PEM in the new installed runtime.
    # Only public key material crosses this subprocess boundary.
    import subprocess
    result = subprocess.run([str(interpreter), "-I", "-c",
        "import json,sys,jwt;from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat;"
        "print(jwt.algorithms.RSAAlgorithm.from_jwk(sys.stdin.read()).public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode('ascii'))"],
        input=json.dumps(signing_key).encode(),capture_output=True,timeout=15,check=False)
    edge.need(result.returncode == 0 and result.stdout.startswith(b"-----BEGIN PUBLIC KEY-----"),
              "SIGNING_KEY_CONVERSION_HOLD")
    config = json.dumps(dict(issuer=issuer,resource=resource,client_id="aie-chatgpt",
                  public_key_pem=result.stdout.decode("ascii").strip()+"\n",
                  chatgpt_project_id=base.PROJECT_ID), sort_keys=True).encode()+b"\n"
    # Validate startup config using the actual installed wheel as a non-root runtime.
    result = subprocess.run(["/usr/sbin/runuser","-u","ae-runtime","--",str(interpreter),"-I","-c",
        "import sys;from ai_agent_engine.agent_oauth_startup import read_oauth_config;read_oauth_config(sys.stdin.buffer.read())"],
        input=config,capture_output=True,timeout=15,check=False)
    edge.need(result.returncode==0, "OAUTH_CONFIG_VALIDATION_HOLD")
    owner = pwd.getpwnam("ae-runtime")
    base.compare_main()
    again, current_services, checked_ip, checked_key = inventory.main()
    edge.need(again==OLD and current_services==services and checked_ip==ip
              and checked_key==signing_key and auth.unit_bytes(auth.UNIT_PATH)==raw
              and caddy_path.read_bytes()==old_edge and (STATE/"config.json").read_bytes()==config_bytes
              and rollout.fingerprint()==routes, "BASELINE_CHANGED")
    # Store root-only recovery copies of config/unit; no client secret or DB
    # credential is copied. Existing database is never reverted.
    evidence = Path(os.environ["AE_EVIDENCE"])
    for name, content in (("original-browser-unit",raw),("original-Caddyfile",old_edge)):
        with (evidence/name).open("xb") as out:
            os.fchmod(out.fileno(),0o600)
            out.write(content)
    base.compare_main()
    base.private_write(CONFIG, config, owner)
    ctl = lambda *args: base.external(["/usr/bin/systemctl",*args],timeout=60)
    stopped = changed_unit = switched = changed_edge = False

    def start_tunnels():
        for name in active_tunnels:
            if not base.system_active(name):
                ctl("start",name)
        for name, port in zip(TUNNELS,(9382,9383,9384)):
            edge.need(base.system_active(name)==services[name], "TUNNEL_STATE_CHANGED")
            if services[name]:
                tunnel.ready(port,attempts=45)

    def probe_legacy(python):
        env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8","HOME":str(STATE)}
        output=base.external(["/usr/sbin/runuser","-u","ae-runtime","--",str(python),"-I","-c",auth.PROBE],
                             timeout=100,env=env)
        edge.need(output.strip()==b"MAILBOX_AUTH_LOCAL_3_PASS","LEGACY_AUTH_PROBE_HOLD")

    def check_resource(origin_url, internal_prefix=""):
        op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for token in (None,"invalid"):
            headers={} if token is None else {"Authorization":"Bearer "+token}
            try:
                op.open(urllib.request.Request(origin_url+internal_prefix+"/mcp",headers=headers),timeout=8)
                raise RuntimeError("UNAUTHENTICATED_MCP_ACCEPTED")
            except urllib.error.HTTPError as exc:
                edge.need(exc.code==401 and origin+META in exc.headers.get("WWW-Authenticate",""),
                          "OAUTH_CHALLENGE_HOLD")
        metadata=realm.fetch_json(op,origin_url+internal_prefix+META)
        edge.need(metadata.get("resource")==resource and metadata.get("authorization_servers")==[issuer]
                  and "agent.mailbox" in metadata.get("scopes_supported",[]),"OAUTH_METADATA_HOLD")

    try:
        base.compare_main()
        edge.need(os.readlink(APP/"current")=="releases/"+OLD and auth.unit_bytes(auth.UNIT_PATH)==raw
                  and caddy_path.read_bytes()==old_edge, "FINAL_RELEASE_HOLD")
        base.mcp_idle(old_python)
        stopped=True
        ctl("stop",UNIT)
        edge.need(not base.system_active(UNIT),"SECOND_WRITER_HOLD")
        edge.need(rollout.fingerprint()==routes,"ROUTES_CHANGED")
        auth.replace_unit(auth.UNIT_PATH,raw,desired)
        changed_unit=True
        ctl("daemon-reload")
        rollout.swap(source)
        switched=True
        ctl("start",UNIT)
        base.http_health()
        probe_legacy(interpreter)
        check_resource("http://127.0.0.1:9381","/agent-oauth")
        start_tunnels()
        report("LOCAL_OAUTH_AND_LEGACY_AUTH_PASS")
        base.compare_main()
        edge.need(caddy_path.read_bytes()==old_edge,"EDGE_CHANGED_BEFORE_ACTIVATION")
        realm.atomic(caddy_path,new_edge,0o644)
        changed_edge=True
        ctl("restart",EDGE)
        # Real CA trust, exact public endpoints; never send valid user data.
        import time
        for _ in range(30):
            if edge.https_status(ip,"/mcp")==401:
                break
            time.sleep(1)
        else:
            raise RuntimeError("PUBLIC_MCP_NOT_READY")
        check_resource(origin)
        op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for denied in ("/admin/","/realms/master/.well-known/openid-configuration","/agent-oauth/mcp",
                       "/agent-oauth/.well-known/oauth-protected-resource/mcp","/mcp/","/health"):
            edge.need(realm.status(op,origin+denied)==404,"UNAPPROVED_PUBLIC_ROUTE")
        env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8","HOME":str(STATE),"AE_OAUTH_ORIGIN":origin}
        answer=base.external(["/usr/sbin/runuser","-u","ae-runtime","--",str(interpreter),"-I","-c",PUBLIC_NEGATIVE],
                             timeout=50,env=env)
        edge.need(answer.strip()==b"OAUTH_PUBLIC_LEGACY_TOKEN_REJECTION_PASS","PUBLIC_LEGACY_DENIAL_HOLD")
        edge.baseline()
        edge.need(os.readlink(APP/"current")=="releases/"+source and rollout.fingerprint()==routes
                  and (STATE/"config.json").read_bytes()==config_bytes
                  and base.system_active(CHROME)==services[CHROME],"POST_ROLLOUT_STATE_HOLD")
        base.mcp_idle(interpreter)
        base.compare_main()
        report("PUBLIC_MCP_DISCOVERY_AND_AUTH_NEGATIVES_PASS")
        report(json.dumps(dict(status="PASS",addon_release=source,addon_rollback=OLD,
            core_unchanged=True,legacy_preserved=True,pilot_tunnels_preserved=True,
            chromium_active=services[CHROME],browser_unchanged=True,real_users_created=False,
            grants_created=False,real_chatgpt_auth_verified=False),sort_keys=True))
    except BaseException:
        if changed_edge:
            realm.atomic(caddy_path,old_edge,0o644)
            ctl("restart",EDGE)
        if stopped:
            ctl("stop",UNIT)
            if switched:
                rollout.swap(OLD)
            if changed_unit:
                auth.replace_unit(auth.UNIT_PATH,desired,raw)
                ctl("daemon-reload")
            ctl("start",UNIT)
            base.http_health()
            probe_legacy(old_python)
            start_tunnels()
        report("ROLLBACK_OLD_SOURCE_AND_CONFIGS_RESTORED_NEW_CONFIG_RETAINED")
        raise


if __name__=="__main__":
    try:
        main()
    except RuntimeError as exc:
        code=str(exc)
        report("HOLD_"+(code if re.fullmatch("[A-Z0-9_]{1,80}",code) else "OTHER"))
        raise SystemExit(1) from None
    except Exception as exc:
        report("HOLD_"+type(exc).__name__)
        raise SystemExit(1) from None
