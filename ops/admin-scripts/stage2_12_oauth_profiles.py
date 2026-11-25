"""Provision the two owner-requested logical OAuth profiles, with live proof.

Only new aie-agents users and initial grants for existing gpt1/gpt2 routes.
Use a temporary loopback-only Keycloak bootstrap service account; remove
only that newly created account on completion. No public admin exposure,
password/token output, browser actions, or message writes.
"""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

SOURCE = Path(__file__).resolve().parents[2]
CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "ca406a95ee48cd24a7ec9daeda591fe242d8043e"
APP = Path("/opt/ai-agent-engine/web18-mcp")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
PYTHON = APP / "releases" / ADDON / "venv/bin/python"
PROFILE_FILE = Path("/etc/ae-keycloak/agent-profile-credentials.json")
ADMIN_FILE = Path("/etc/ae-keycloak/temporary-profile-admin.json")
CLIENT = "aie-chatgpt"
CALLBACK = "https://chatgpt.com/connector/oauth/NWky9qtice5e"
AGENTS = ("gpt1", "gpt2")
REALM = "aie-agents"
LOCAL = "https://127.0.0.1:18443"
UNIT = "ae-web18-browser.service"
TUNNELS = ("ae-web18-tunnel.service", "ae-web18-tunnel-gpt1.service", "ae-web18-tunnel-gpt2.service")

GRANT = r'''
import json,sys
from pathlib import Path
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.task_api import TaskInbox
from ai_agent_engine.task_storage import SQLiteTaskStore
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry
from ai_agent_engine.agent_connection_binding import AgentConnectionBindings,VerifiedConnection
from ai_agent_engine.agent_oauth_resource import connection_subject
from ai_agent_engine.agent_oauth_startup import read_oauth_config
from hashlib import sha256
data=json.load(sys.stdin)
state=Path("/var/lib/ai-agent-engine/web18-mcp")
config=json.loads(private_file(state/"config.json"))
oauth=read_oauth_config(private_file(state/"agent-oauth.json"))
assert config["owner_id"]=="vl-ktk" and config["project_id"]=="ai-agent-engine"
assert set(data["subjects"])=={"gpt1","gpt2"} and len(set(data["subjects"].values()))==2
inbox=TaskInbox(store=SQLiteTaskStore(config["database"]),workspace_root=WorkspaceRoot(Path(config["workspaces"])))
try:
    routes=ChatGPTProjectRouteRegistry(inbox._store._db(),inbox._lock,owner_id=config["owner_id"],
      project_id=config["project_id"],chatgpt_project_id=oauth.chatgpt_project_id,allowed_agents=frozenset(data["subjects"]))
    bindings=AgentConnectionBindings(routes,agent_peers={"gpt1":frozenset({"gpt2"}),"gpt2":frozenset({"gpt1"})})
    identities={}
    for agent,subject in data["subjects"].items():
        provider,sub=connection_subject(oauth.verifier.issuer,subject)
        identities[agent]=VerifiedConnection(config["owner_id"],provider,sub)
    if data["mode"]=="approve":
        assert all(bindings._current(a) is None for a in identities)
        revisions={a:routes.active(agent_id=a).revision for a in identities}
        approved=[]
        try:
            for a,identity in identities.items():
                receipt=bindings.approve(agent_id=a,identity=identity,expected_generation=0,
                                         expected_route_revision=revisions[a])
                assert receipt.generation==1 and receipt.enabled
                approved.append(a)
        except BaseException:
            for a in approved:
                bindings.revoke(agent_id=a,expected_generation=1)
            raise
    elif data["mode"]=="revoke":
        for a,identity in identities.items():
            row=bindings._current(a)
            if row is not None and row[0]==identity.provider and row[1]==sha256(identity.subject.encode()).hexdigest() and row[3:]==(1,1):
                bindings.revoke(agent_id=a,expected_generation=1)
    else:
        raise RuntimeError("UNKNOWN_MODE")
    print("PROFILE_GRANTS_"+data["mode"].upper()+"_PASS")
finally:
    inbox.close()
'''

PROBE = r'''
import asyncio,json,sys
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from ai_agent_engine.agent_oauth_startup import read_oauth_config
from ai_agent_engine.browser_runtime import private_file
from pathlib import Path
from hashlib import sha256
data=json.load(sys.stdin)
oauth=read_oauth_config(private_file(Path("/var/lib/ai-agent-engine/web18-mcp/agent-oauth.json")))
async def main():
    profiles=[]
    for name,token in data["tokens"].items():
        claims=oauth.verifier.claims(token)
        assert claims is not None
        async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token},timeout=20,follow_redirects=False) as http:
            async with Client(streamable_http_client(oauth.verifier.resource,http_client=http)) as client:
                tools={t.name for t in (await client.list_tools()).tools}
                assert tools=={"agent_profile","message_receive","message_status","message_send","message_ack"}
                result=await client.call_tool("agent_profile",{})
                assert not result.is_error
                profile=json.loads(result.content[0].text)
                assert profile=={"name":name,"id":"prf_"+sha256((oauth.verifier.issuer+"\0"+claims["sub"]).encode()).hexdigest()}
                profiles.append(profile["id"])
                wrong=await client.call_tool("message_receive",{"agent_id":"gpt2" if name=="gpt1" else "gpt1","limit":1})
                assert wrong.is_error and "CONNECTION_AGENT_DENIED" in str(wrong)
    assert len(set(profiles))==2
    print("TWO_REAL_KEYCLOAK_PROFILES_AND_CROSS_ROLE_DENIAL_PASS")
asyncio.run(main())
'''


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def load(name, path=None):
    path = path or Path(__file__).with_name(name+".py")
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def report(code):
    print("OAUTH_PROFILES "+code,flush=True)


def need(ok,code):
    if not ok:
        raise RuntimeError(code)


def request(op,url,*,method="GET",data=None,token=None,form=False,expected=200):
    headers={}
    payload=None
    if data is not None:
        headers["Content-Type"]="application/x-www-form-urlencoded" if form else "application/json"
        payload=(urllib.parse.urlencode(data) if form else json.dumps(data)).encode()
    if token:
        headers["Authorization"]="Bearer "+token
    req=urllib.request.Request(url,data=payload,headers=headers,method=method)
    with op.open(req,timeout=15) as r:
        need(r.status==expected,"ADMIN_HTTP_STATUS_HOLD")
        raw=r.read(1048577)
    need(len(raw)<=1048576,"ADMIN_RESPONSE_SIZE_HOLD")
    return json.loads(raw) if raw and expected==200 else None


def main():
    edge=load("stage2_12_keycloak_https_edge")
    local=load("stage2_12_keycloak_local")
    base=load("web18_authorized_project_bind")
    rollout=load("web18_mail_runtime_rollout")
    auth=load("stage2_12_activate_mailbox_auth")
    tunnel=load("stage2_12_connect_agent_tunnels")
    realm=load("stage2_12_keycloak_realm_activate")
    from ai_agent_engine.agent_oauth_startup import read_oauth_config
    from ai_agent_engine.agent_keycloak_proxy import render_agent_proxy,render_mcp_proxy,KEYCLOAK_PROXY_SETTINGS
    edge.baseline()
    base.compare_main()
    need(os.environ["AE_EXPECTED_CURRENT"]==CORE and os.readlink(APP/"current")=="releases/"+ADDON,
         "RELEASE_HOLD")
    need(not any(os.path.lexists(p) for p in (PROFILE_FILE,ADMIN_FILE)),"PROFILE_PRIVATE_TARGET_EXISTS")
    expected_exec=auth.AUTH_EXEC+" --agent-oauth-config-file "+str(STATE/"agent-oauth.json")
    need([line for line in auth.unit_bytes(auth.UNIT_PATH).decode().splitlines() if line.startswith("ExecStart=")]==[expected_exec],
         "RUNTIME_UNIT_HOLD")
    base.mcp_idle(PYTHON)
    routes_before=rollout.fingerprint()
    need(all(base.system_active(x) for x in (UNIT,*TUNNELS,"ae-keycloak.service","ae-oauth-edge.service")),"SERVICE_HOLD")
    for port in (9382,9383,9384):
        tunnel.ready(port,attempts=5)
    with closing(sqlite3.connect("file:"+str(STATE/"tasks.sqlite")+"?mode=ro",uri=True)) as db:
        need(db.execute("SELECT count(*) FROM ae_agent_connection_grants").fetchone()==(0,),
             "EXISTING_GRANTS_HOLD")
    ip=edge.public_ipv4(json.loads((SOURCE/"ops/requests/20261124213000000000000000000001.json").read_text())["server_ipv4"])
    origin="https://"+ip
    issuer=origin+"/realms/"+REALM
    resource=origin+"/mcp"
    oauth=read_oauth_config((STATE/"agent-oauth.json").read_bytes())
    need(oauth.verifier.issuer==issuer and oauth.verifier.resource==resource and
         oauth.verifier.client_ids==frozenset({CLIENT}),"ISSUER_CONFIG_HOLD")
    need((edge.CONF/"Caddyfile").read_text()==render_mcp_proxy(ip,render_agent_proxy(ip,edge.render_config(ip)),port=9381),
         "EDGE_CONFIG_HOLD")
    need((local.CONFIG/"keycloak.conf").read_text()==(local.SOURCE/"local-keycloak.conf").read_text()+KEYCLOAK_PROXY_SETTINGS,
         "KEYCLOAK_CONFIG_HOLD")
    need(edge.https_status(ip,"/mcp")==401 and edge.https_status(ip,"/admin/")==404,"PUBLIC_BASELINE_HOLD")
    db=local.CONFIG/"db.env"
    secret_path=local.CONFIG/"chatgpt-client.secret"
    import stat
    for f in (db,secret_path):
        st=f.lstat()
        need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and stat.S_IMODE(st.st_mode)==0o600,"SECRET_METADATA_HOLD")
    match=re.fullmatch(r"KC_DB_PASSWORD=([0-9a-f]{64})\n",db.read_text())
    need(match is not None,"DB_ENV_HOLD")
    client_secret=secret_path.read_text().strip()
    need(re.fullmatch(r"[A-Za-z0-9_-]{32,256}",client_secret) is not None,"CLIENT_SECRET_FORMAT_HOLD")
    accounts={a:{"username":a,"password":secrets.token_urlsafe(32)} for a in AGENTS}
    admin_id="aie-profile-setup-"+os.environ["AE_REQUEST_ID"]
    admin_secret=secrets.token_urlsafe(48)
    context=ssl.create_default_context(cafile=str(local.CONFIG/"localhost.crt"))
    private=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=context),NoRedirect())
    public_context=ssl.create_default_context()
    token_url=LOCAL+"/realms/master/protocol/openid-connect/token"
    admin_root=LOCAL+"/admin/realms/"
    env={**local.ENV,"KC_DB_PASSWORD":match[1],"JAVA_OPTS_KC_HEAP":"-Xms256m -Xmx1024m",
         "AE_TEMP_ADMIN_SECRET":admin_secret}
    ctl=lambda *args:base.external(["/usr/bin/systemctl",*args],timeout=180)
    admin_created=False
    admin_removed=False
    stopped=False
    created={}
    subjects={}
    grants_attempted=False

    def admin_token():
        doc=request(private,token_url,method="POST",data={"grant_type":"client_credentials",
                    "client_id":admin_id,"client_secret":admin_secret},form=True)
        return doc["access_token"]

    def api(path,*,method="GET",data=None,expected=200):
        return request(private,admin_root+path,method=method,data=data,token=admin_token(),expected=expected)

    def user(a):
        rows=api(REALM+"/users?"+urllib.parse.urlencode({"username":a,"exact":"true"}))
        need(len(rows)==1 and rows[0]["username"]==a and re.fullmatch(r"[0-9a-f-]{36}",rows[0]["id"]),
             "USER_LOOKUP_HOLD")
        return rows[0]

    def child(code,data,timeout=100):
        result=subprocess.run(["/usr/sbin/runuser","-u","ae-runtime","--",str(PYTHON),"-I","-c",code],
            input=json.dumps(data).encode(),capture_output=True,timeout=timeout,check=False,
            env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8","HOME":str(STATE)})
        need(result.returncode==0,"PROFILE_CHILD_HOLD")
        return result.stdout.strip()

    def grants(mode):
        base.compare_main()
        base.mcp_idle(PYTHON)
        ctl("stop",UNIT)
        try:
            need(not base.system_active(UNIT) and rollout.fingerprint()==routes_before,"SOLE_WRITER_HOLD")
            need(child(GRANT,{"mode":mode,"subjects":subjects})==("PROFILE_GRANTS_"+mode.upper()+"_PASS").encode(),
                 "GRANT_RECEIPT_HOLD")
        finally:
            ctl("start",UNIT)
            base.http_health()
            for name in TUNNELS:
                if not base.system_active(name):
                    ctl("start",name)
            for port in (9382,9383,9384):
                tunnel.ready(port,attempts=45)
            base.mcp_idle(PYTHON)

    def cleanup_admin():
        if not admin_created:
            return
        rows=api("master/clients?"+urllib.parse.urlencode({"clientId":admin_id}))
        need(len(rows)==1 and rows[0]["clientId"]==admin_id and
             re.fullmatch(r"[0-9a-f-]{36}",rows[0]["id"]),"TEMP_ADMIN_LOOKUP_HOLD")
        api("master/clients/"+rows[0]["id"],method="DELETE",expected=204)
        try:
            admin_token()
        except urllib.error.HTTPError as exc:
            need(exc.code in (400,401,403),"TEMP_ADMIN_REMOVAL_HOLD")
        else:
            raise RuntimeError("TEMP_ADMIN_STILL_ACTIVE")
        ADMIN_FILE.unlink()
        report("TEMP_ADMIN_REMOVED")

    # Do not archive passwords or the temporary service account secret.
    base.compare_main()
    local.write_new(PROFILE_FILE,json.dumps(accounts,sort_keys=True)+"\n",0o600)
    local.write_new(ADMIN_FILE,json.dumps({"client_id":admin_id,"secret":admin_secret})+"\n",0o600)
    try:
        base.compare_main()
        ctl("stop","ae-keycloak.service")
        stopped=True
        local.run("BOOTSTRAP_ADMIN",["runuser","-u","ae-keycloak","--",str(local.ROOT/"bin/kc.sh"),
            "--config-file="+str(local.CONFIG/"keycloak.conf"),"bootstrap-admin","service","--optimized",
            "--client-id",admin_id,"--client-secret:env=AE_TEMP_ADMIN_SECRET","--no-prompt"],timeout=180,env=env)
        admin_created=True
        ctl("start","ae-keycloak.service")
        stopped=False
        realm.wait_ready(edge)
        need(api(REALM+"/users/count")==0,"REALM_ALREADY_HAS_USERS")
        clients=api(REALM+"/clients?"+urllib.parse.urlencode({"clientId":CLIENT}))
        need(len(clients)==1 and clients[0]["clientId"]==CLIENT and clients[0]["redirectUris"]==[CALLBACK],
             "CLIENT_CALLBACK_CHANGED")
        for a in AGENTS:
            api(REALM+"/users",method="POST",expected=201,data={"username":a,"enabled":True,
                "firstName":"Agent","lastName":a,"email":a+"@agents.invalid","emailVerified":True,
                "requiredActions":[],"credentials":[{"type":"password","value":accounts[a]["password"],"temporary":False}]})
            row=user(a)
            created[a]=row["id"]
            need(row["enabled"] is True,"USER_DISABLED")
        report("TWO_NEW_USERS_CREATED_PRIVATE_PASSWORDS")
        # Reuse the real CI PKCE fixture. No actual ChatGPT redirect is followed.
        fixture=load("keycloak_oauth_fixture",SOURCE/"scripts/keycloak_oauth_fixture.py")
        fixture.CLIENT,fixture.CALLBACK,fixture.RESOURCE=CLIENT,CALLBACK,resource
        def issue(a):
            c,code,v=fixture.authorize(origin,issuer,public_context,a,accounts[a]["password"],resource=resource,scope="agent.mailbox")
            response=fixture.exchange(c,issuer,origin,code,v,client_secret,resource=resource)
            claims=oauth.verifier.claims(response["access_token"])
            need(claims is not None and claims["sub"]==created[a],"SIGNED_SUBJECT_MISMATCH")
            refreshed=fixture.data_request(c,issuer+"/protocol/openid-connect/token",{"grant_type":"refresh_token",
                "client_id":CLIENT,"client_secret":client_secret,"refresh_token":response["refresh_token"],"resource":resource})
            next_claims=oauth.verifier.claims(refreshed["access_token"])
            need(next_claims is not None and next_claims["sub"]==claims["sub"],"REFRESH_SUBJECT_HOLD")
            return claims["sub"],refreshed["access_token"]
        subjects.update({a:issue(a)[0] for a in AGENTS})
        need(len(set(subjects.values()))==2,"DISTINCT_SUBJECTS_HOLD")
        report("LIVE_PKCE_CALLBACK_SIGNED_SUBJECT_REFRESH_PASS")
        grants_attempted=True
        grants("approve")
        tokens={a:issue(a)[1] for a in AGENTS}
        need(child(PROBE,{"tokens":tokens})==b"TWO_REAL_KEYCLOAK_PROFILES_AND_CROSS_ROLE_DENIAL_PASS","PUBLIC_PROFILE_PROBE_HOLD")
        report("TWO_REAL_KEYCLOAK_PROFILES_AND_CROSS_ROLE_DENIAL_PASS")
        cleanup_admin()
        admin_removed=True
        edge.baseline()
        need(edge.https_status(ip,"/admin/")==404 and rollout.fingerprint()==routes_before
             and os.readlink(APP/"current")=="releases/"+ADDON,"FINAL_STATE_HOLD")
        report("PASS_REAL_PROFILES_NO_CHATGPT_CALLBACK_OR_CHAT_SEND")
    except BaseException:
        if stopped:
            ctl("start","ae-keycloak.service")
            realm.wait_ready(edge)
        if grants_attempted:
            try:
                grants("revoke")
                report("NEW_GRANTS_REVOKED")
            except Exception:
                report("HOLD_GRANT_RECOVERY_REQUIRED")
        if admin_created and not admin_removed:
            try:
                for a,uid in created.items():
                    row=user(a)
                    need(row["id"]==uid,"USER_CHANGED")
                    api(REALM+"/users/"+uid,method="PUT",data={"enabled":False},expected=204)
                cleanup_admin()
            except Exception:
                report("HOLD_PRIVATE_TEMP_ADMIN_RECOVERY_REQUIRED")
        report("PARTIAL_STATE_RETAINED_NO_EXISTING_ACCOUNT_CHANGED")
        raise


if __name__=="__main__":
    try:
        if Path(sys.prefix)!=PYTHON.parent.parent:
            os.execv(str(PYTHON),[str(PYTHON),"-I",str(Path(__file__).resolve())])
        main()
    except RuntimeError as exc:
        code=str(exc)
        report("HOLD_"+(code if re.fullmatch("[A-Z0-9_]{1,80}",code) else "OTHER"))
        raise SystemExit(1) from None
    except Exception as exc:
        report("HOLD_"+type(exc).__name__)
        raise SystemExit(1) from None
