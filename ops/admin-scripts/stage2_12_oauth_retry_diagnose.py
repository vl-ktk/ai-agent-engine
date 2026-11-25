"""Read-only diagnostics of the actual ChatGPT OAuth callback failure.
Emit only fixed event codes and counts, never raw journal text or credentials.
"""
import collections
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.request

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "0aaa709b60173dc752951143badb7617ebab4245"
SINCE = "2026-11-25 15:07:00 UTC"
UNTIL = "2026-11-25 15:15:00 UTC"
UNITS = ("ae-keycloak.service", "ae-oauth-edge.service", "ae-web18-browser.service", "caddy.service")
EVENTS = ("LOGIN_ERROR", "CODE_TO_TOKEN_ERROR", "REFRESH_TOKEN_ERROR", "CLIENT_LOGIN_ERROR", "LOGIN", "CODE_TO_TOKEN", "REFRESH_TOKEN")
ERRORS = ("invalid_client", "invalid_client_credentials", "invalid_grant", "invalid_code", "expired_code", "invalid_redirect_uri", "invalid_user_credentials", "user_not_found", "invalid_scope", "invalid_request", "invalid_target", "pkce_verification_failed", "invalid_token", "invalid_token_signature", "client_not_found", "code_verifier_missing", "code_verifier_invalid", "not_allowed", "invalid_client_secret", "session_not_active")
FLAGS = ("invalid_client", "invalid_grant", "invalid_target", "invalid_scope", "CONNECTION_AGENT_DENIED", "OAUTH_AUTHENTICATION_REQUIRED", "AGENT_OAUTH_SERVICE_UNAVAILABLE", "401 Unauthorized", "403 Forbidden", "421 Misdirected", "502 Bad Gateway", "agent_profile")


def main():
    assert os.geteuid() == 0 and os.environ["AE_EXPECTED_CURRENT"] == CORE
    assert os.readlink("/opt/ai-agent-engine/current") == "releases/"+CORE
    assert os.readlink("/opt/ai-agent-engine/web18-mcp/current") == "releases/"+ADDON
    spec = importlib.util.spec_from_file_location("base", Path(__file__).with_name("web18_authorized_project_bind.py"))
    base = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(base)
    base.compare_main()
    result = {"services":{u:base.system_active(u) for u in UNITS}, "journal":{}}
    for unit in UNITS:
        proc = subprocess.run(["/usr/bin/journalctl","-u",unit,"--since", SINCE, "--until", UNTIL, "--no-pager","-n","3000","-o","json"],capture_output=True,timeout=25,check=False)
        counts = collections.Counter()
        counts["journal_read_ok"] = int(proc.returncode == 0)
        counts["records"] = 0
        for line in proc.stdout.splitlines():
            try:
                row = json.loads(line)
                msg = row.get("MESSAGE","")
                if not isinstance(msg,str):
                    continue
            except (ValueError,TypeError):
                continue
            counts["records"] += 1
            # Count known route/status pairs only; never print IDs, URLs or raw lines.
            try:
                access = json.loads(msg)
                req = access.get("request", {})
                status = access.get("status")
                route = str(req.get("uri", "")).split("?", 1)[0]
                if type(status) is int and 100 <= status <= 599:
                    if route == "/mcp" or route == "/realms/aie-agents/protocol/openid-connect/token":
                        label = "mcp" if route == "/mcp" else "token"
                        counts[f"route_{label}_{status}"] += 1
            except (ValueError, TypeError, AttributeError):
                pass
            for event in EVENTS:
                if re.search(r'\btype="?'+event+r'"?(?:,|\s|$)',msg):
                    counts[event] += 1
            for error in ERRORS:
                if re.search(r'\berror="?'+error+r'"?(?:,|\s|$)',msg):
                    counts["error_"+error] += 1
            for flag in FLAGS:
                if flag in msg:
                    counts["marker_"+flag] += 1
        result["journal"][unit] = dict(counts)
    for path in ("/.well-known/oauth-protected-resource/mcp","/realms/aie-agents/.well-known/openid-configuration"):
        try:
            with urllib.request.urlopen("https://62.83.131.128"+path,timeout=10) as response:
                doc = json.load(response)
            if path.endswith("/mcp"):
                result["resource_metadata"] = {"resource_match":doc.get("resource")=="https://62.83.131.128/mcp","issuer_match":doc.get("authorization_servers")==["https://62.83.131.128/realms/aie-agents"]}
            else:
                result["issuer_metadata"] = {"issuer_match":doc.get("issuer")=="https://62.83.131.128/realms/aie-agents","post_supported":"client_secret_post" in doc.get("token_endpoint_auth_methods_supported",[]),"pkce_supported":"S256" in doc.get("code_challenge_methods_supported",[])}
        except Exception:
            result["metadata_check_failed"] = True
    print("CHATGPT_OAUTH_DIAG "+json.dumps(result,sort_keys=True),flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception:
        print("CHATGPT_OAUTH_DIAG HOLD",flush=True)
        raise SystemExit(1) from None
