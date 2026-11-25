"""Read-only public OAuth contract check; no login, token, secret, or config writes."""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import subprocess
import urllib.error
import urllib.parse
import urllib.request

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "ca406a95ee48cd24a7ec9daeda591fe242d8043e"
ORIGIN = "https://62.83.131.128"
ISSUER = ORIGIN + "/realms/aie-agents"
RESOURCE = ORIGIN + "/mcp"
CALLBACK = "https://chatgpt.com/connector/oauth/NWky9qtice5e"
CLIENT = "aie-chatgpt"
AUTH = ISSUER + "/protocol/openid-connect/auth"
STANDARD = ("openid", "profile", "email", "offline_access")
KNOWN_ERRORS = ("invalid_scope", "invalid_request", "invalid_client",
                "unauthorized_client", "invalid_redirect_uri", "access_denied",
                "server_error", "invalid_target")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def fetch(opener, url):
    with opener.open(url, timeout=12) as response:
        raw = response.read(1048577)
        if len(raw) > 1048576:
            raise ValueError("RESPONSE_LIMIT")
        return json.loads(raw)

def authorization_probe(opener, scopes):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(secrets.token_bytes(32)).digest()).rstrip(b"=").decode()
    fields = {"client_id": CLIENT, "response_type": "code",
              "redirect_uri": CALLBACK, "scope": " ".join(scopes),
              "state": secrets.token_urlsafe(24), "code_challenge": challenge,
              "code_challenge_method": "S256", "resource": RESOURCE}
    try:
        with opener.open(AUTH+"?"+urllib.parse.urlencode(fields), timeout=12) as response:
            body = response.read(524288)
            return {"http_status": response.status, "login_form_present": b"kc-form-login" in body}
    except urllib.error.HTTPError as err:
        location = urllib.parse.urlsplit(err.headers.get("Location", ""))
        query = urllib.parse.parse_qs(location.query)
        error = query.get("error", [""])[0]
        return {"http_status": err.code,
                "callback_match": urllib.parse.urlunsplit((location.scheme,location.netloc,location.path,"","")) == CALLBACK,
                "issuer_match": query.get("iss") == [ISSUER],
                "error": error if error in KNOWN_ERRORS else ("OTHER" if error else "NONE")}
    except Exception:
        return {"probe": "UNAVAILABLE"}

PROFILE_PROBE = r'''
import asyncio
import json
from types import SimpleNamespace
from mcp.client import Client
from ai_agent_engine.agent_oauth_resource import create_agent_oauth_resource

class Verifier:
    issuer = "https://issuer.example.invalid/realm"
    resource = "https://mcp.example.invalid/mcp"
    async def verify_token(self, token):
        return None

async def main():
    db, lock = object(), object()
    routes = SimpleNamespace(owner_id="fixture-owner",project_id="fixture-project")
    bindings = SimpleNamespace(_db=db,_lock=lock,_routes=routes)
    bus = SimpleNamespace(_db=db,_lock=lock,owner_id=routes.owner_id,project_id=routes.project_id)
    server = create_agent_oauth_resource(bindings,bus,verifier=Verifier())
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
        tool = next(t for t in tools if t.name == "agent_profile")
        schema = getattr(tool,"output_schema",None) or {}
        props = schema.get("properties",{})
        print("PROFILE_SCHEMA "+json.dumps({
            "output_schema_present":bool(schema),
            "object_type":schema.get("type") == "object",
            "id_declared_string":props.get("id",{}).get("type") == "string",
            "id_required":"id" in schema.get("required",[]),
            "additional_properties_false":schema.get("additionalProperties") is False,
            "name_declared_string":props.get("name",{}).get("type") == "string"
        },sort_keys=True))
asyncio.run(main())
'''

def main():
    assert os.geteuid() == 0 and os.environ["AE_EXPECTED_CURRENT"] == CORE
    assert os.readlink("/opt/ai-agent-engine/current") == "releases/"+CORE
    assert os.readlink("/opt/ai-agent-engine/web18-mcp/current") == "releases/"+ADDON
    spec = importlib.util.spec_from_file_location("base",Path(__file__).with_name("web18_authorized_project_bind.py"))
    base = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(base)
    base.compare_main()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    discovery = fetch(opener,ISSUER+"/.well-known/openid-configuration")
    resource = fetch(opener,ORIGIN+"/.well-known/oauth-protected-resource/mcp")
    advertised = discovery.get("scopes_supported") or []
    scopes = [s for s in STANDARD if s in advertised and s != "offline_access"]
    report = {"oidc_scopes_advertised":scopes,
              "offline_access_advertised":"offline_access" in advertised,
              "resource_scope_advertised":"agent.mailbox" in (resource.get("scopes_supported") or []),
              "issuer_identification":discovery.get("authorization_response_iss_parameter_supported") is True,
              "auth_endpoint_match":discovery.get("authorization_endpoint")==AUTH,
              "baseline":authorization_probe(opener,["agent.mailbox"]),
              "chatgpt_oidc_default":authorization_probe(opener,["agent.mailbox"]+scopes)}
    for scope in scopes:
        report["scope_"+scope] = authorization_probe(opener,["agent.mailbox",scope])
    print("OAUTH_CONTRACT_PROBE "+json.dumps(report,sort_keys=True),flush=True)
    python = "/opt/ai-agent-engine/web18-mcp/releases/"+ADDON+"/venv/bin/python"
    result = subprocess.run([python,"-I","-B","-c",PROFILE_PROBE],capture_output=True,
                            timeout=30,check=False,env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"})
    lines = result.stdout.decode("utf-8",errors="replace").splitlines()
    valid = [line for line in lines if line.startswith("PROFILE_SCHEMA ")]
    if result.returncode == 0 and len(valid) == 1:
        obj = json.loads(valid[0][len("PROFILE_SCHEMA "):])
        keys = ("output_schema_present","object_type","id_declared_string","id_required",
                "additional_properties_false","name_declared_string")
        assert all(type(obj.get(k)) is bool for k in keys)
        print("PROFILE_SCHEMA "+json.dumps({k:obj[k] for k in keys},sort_keys=True),flush=True)
    else:
        print("PROFILE_SCHEMA UNAVAILABLE",flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("OAUTH_CONTRACT_PROBE HOLD",flush=True)
        raise SystemExit(1) from None
