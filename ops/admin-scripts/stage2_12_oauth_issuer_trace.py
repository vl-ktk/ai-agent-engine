"""Temporary OAuth stage and issuer classification; never log raw callback or request data."""
import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

UNIT = "ae-oauth-edge.service"
BIN = "/opt/ae-oauth-edge/releases/2.11.9/caddy"
BASE = Path("/etc/ae-oauth-edge/Caddyfile")
RUN = Path("/run/aie-oauth-status-trace")
DROP = Path("/run/systemd/system/ae-oauth-edge.service.d/90-aie-status-trace.conf")
CAND = RUN / "Caddyfile"
TIMER = "aie-oauth-status-trace-restore"
CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "0aaa709b60173dc752951143badb7617ebab4245"
LOGIN = "/realms/aie-agents/login-actions/*"
LOGIN_TEST = "/realms/aie-agents/login-actions/authenticate"
TOKEN = "/realms/aie-agents/protocol/openid-connect/token"
AUTH = "/realms/aie-agents/protocol/openid-connect/auth"
MCP = "/mcp"
ROUTES = {"token": TOKEN, "authorize": AUTH, "login": LOGIN, "mcp": MCP}
ORIGIN = "https://62.83.131.128"
LOG = '''
    log aie_status_probe {
        output stdout
        format filter {
            wrap json
            fields {
                request delete
                resp_headers delete
                user_id delete
                duration delete
                bytes_read delete
                size delete
            }
        }
    }
    @aie_trace_skip not path TOKEN_PATH AUTH_PATH LOGIN_PATH /mcp
    log_skip @aie_trace_skip
    @aie_trace_token path TOKEN_PATH
    @aie_trace_authorize path AUTH_PATH
    @aie_trace_login path LOGIN_PATH
    @aie_trace_redirect path AUTH_PATH LOGIN_PATH
    @aie_trace_mcp path /mcp
    map {http.response.header.Location} {aie_redirect_class} {
        ~^https://chatgpt[.]com/connector/oauth/NWky9qtice5e[?]([^#]*&)?error= callback_error
        ~^https://chatgpt[.]com/connector/oauth/NWky9qtice5e[?]([^#]*&)?code= callback_code
        ~^https://chatgpt[.]com/connector/oauth/NWky9qtice5e([?#]|$) callback_other
        ~^(https://62[.]83[.]131[.]128)?/realms/aie-agents/ keycloak
        ~^$ none
        default other
    }
    map {http.response.header.Location} {aie_issuer_class} {
        ~[?&]iss=https(%3[Aa]|:)(%2[Ff]|/)(%2[Ff]|/)62[.]83[.]131[.]128(%2[Ff]|/)realms(%2[Ff]|/)aie-agents(&|$) match
        ~[?&]iss= other
        default absent
    }
    log_append @aie_trace_redirect aie_redirect {aie_redirect_class}
    log_append @aie_trace_redirect aie_issuer {aie_issuer_class}
    log_append @aie_trace_token <aie_stage token
    log_append @aie_trace_authorize <aie_stage authorize
    log_append @aie_trace_login <aie_stage login
    log_append @aie_trace_mcp <aie_stage mcp
'''.replace("TOKEN_PATH", TOKEN).replace("AUTH_PATH", AUTH).replace("LOGIN_PATH", LOGIN)
DROP_TEXT = f"[Service]\nExecStart=\nExecStart={BIN} run --config {CAND} --adapter caddyfile\n"

def check(ok, code):
    if not ok:
        raise RuntimeError(code)

def run(*args, timeout=25):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)

def unit(*args):
    return run("/usr/bin/systemctl", *args).returncode == 0

def status(path):
    try:
        with urllib.request.urlopen(ORIGIN + path, timeout=4) as response:
            return response.status
    except urllib.error.HTTPError as err:
        return err.code
    except Exception:
        return 0

def healthy():
    for _ in range(12):
        if unit("is-active", UNIT) and status("/.well-known/oauth-protected-resource/mcp") == 200 and status("/admin/") == 404:
            return True
        time.sleep(.5)
    return False

def remove_override():
    if DROP.exists():
        check(not DROP.is_symlink() and DROP.read_text() == DROP_TEXT, "OVERRIDE_CHANGED")
        DROP.unlink()
    check(unit("daemon-reload"), "ROLLBACK_RELOAD")
    check(unit("restart", UNIT), "ROLLBACK_RESTART")
    check(healthy(), "ROLLBACK_HEALTH")
    shutil.rmtree(RUN)

def selftest():
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    canary = "AIE_FAKE_SECRET_CANARY"
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "Caddyfile"
        callback = "https://chatgpt.com/connector/oauth/NWky9qtice5e"
        p.write_text(f"{{\n    admin off\n}}\nhttp://127.0.0.1:{port} {{\n" + LOG +
                     f"    @fake_error {{\n        path {AUTH}\n        query variant=error\n    }}\n"
                     f"    redir @fake_error {callback}?state={canary}&error=access_denied 302\n"
                     f"    redir @aie_trace_authorize {callback}?code={canary}&state={canary}&iss=https%3A%2F%2F62.83.131.128%2Frealms%2Faie-agents 302\n"
                     f"    redir @aie_trace_login {callback}?code={canary}&state={canary}&iss=https%3A%2F%2Fexample.invalid 302\n"
                     f'    header X-Probe "{canary}"\n    respond 204\n}}\n')
        with tempfile.TemporaryFile() as output:
            proc = subprocess.Popen([BIN, "run", "--config", str(p), "--adapter", "caddyfile"],
                                    stdout=output, stderr=output)
            try:
                for i in range(20):
                    try:
                        c = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                        for path, variant, expected in [(AUTH, "code", 302), (AUTH, "error", 302),
                                                        (LOGIN_TEST, "code", 302), (TOKEN, "none", 204), (MCP, "none", 204),
                                                        ("/not-collected", "none", 204)]:
                            c.request("GET", path + "?variant=" + variant + "&code=" + canary,
                                      headers={"X-Probe": canary, "Authorization": "Bearer " + canary})
                            resp = c.getresponse()
                            check(resp.status == expected, "SELFTEST_RESPONSE")
                            if path in (AUTH, LOGIN_TEST):
                                check(resp.getheader("Location", "").startswith(callback + "?"), "SELFTEST_REDIRECT")
                            resp.read()
                        c.close()
                        break
                    except ConnectionError:
                        time.sleep(.15)
                else:
                    raise RuntimeError("SELFTEST_CONNECT")
            finally:
                proc.terminate()
                proc.wait(timeout=10)
            output.seek(0)
            raw = output.read().decode(errors="replace")
    check(canary not in raw, "SENSITIVE_FIELD_DETECTED")
    seen = []
    redirect_classes = []
    issuer_classes = []
    for line in raw.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("logger", "").startswith("http.log.access"):
            check(set(row) <= {"level", "ts", "logger", "msg", "aie_stage", "aie_redirect", "aie_issuer", "status"}, "UNEXPECTED_LOG_FIELDS")
            check(row.get("status") == (302 if row.get("aie_stage") in ("authorize", "login") else 204), "STATUS_FIELD_MISSING")
            if row.get("aie_stage") in ("authorize", "login"):
                redirect_classes.append(row.get("aie_redirect"))
                issuer_classes.append(row.get("aie_issuer"))
            seen.append(row.get("aie_stage"))
    check(sorted(seen) == sorted([*ROUTES, "authorize"]), "SCOPE_OR_STAGE_MISMATCH")
    check(sorted(redirect_classes) == ["callback_code", "callback_code", "callback_error"], "REDIRECT_CLASS_MISMATCH")
    check(sorted(issuer_classes) == ["absent", "match", "other"], "ISSUER_CLASS_MISMATCH")

def main():
    check(os.geteuid() == 0, "ROOT_REQUIRED")
    if sys.argv[1:] == ["--restore"]:
        if RUN.exists():
            remove_override()
        print("AIE_OAUTH_TRACE RESTORED", flush=True)
        return
    check(not sys.argv[1:] and os.environ.get("AE_EXPECTED_CURRENT") == CORE, "CORE_CHANGED")
    check(os.readlink("/opt/ai-agent-engine/current") == "releases/" + CORE and os.readlink("/opt/ai-agent-engine/web18-mcp/current") == "releases/" + ADDON, "RELEASE_CHANGED")
    check(healthy() and not RUN.exists() and not DROP.exists(), "BASELINE_OR_TRACE_ACTIVE")
    check(BASE.is_file() and not BASE.is_symlink() and BASE.stat().st_uid == 0, "BASE_FILE")
    old = BASE.read_text()
    site = ORIGIN + " {\n"
    check(old.count(site) == 1 and "    admin off\n" in old and
          all(x in old for x in (TOKEN, AUTH, LOGIN, "@agent_mcp path /mcp")) and
          not any(x in old for x in ("log_skip", "log_append", "log_credentials", "\n    log")), "UNEXPECTED_BASELINE")
    selftest()
    print("AIE_OAUTH_TRACE PRIVACY_SELFTEST_PASS", flush=True)
    RUN.mkdir(mode=0o755)
    RUN.chmod(0o755)  # The edge DynamicUser must traverse this non-secret directory.
    CAND.write_text(old.replace(site, site + LOG, 1))
    CAND.chmod(0o644)
    helper = RUN / "restore.py"
    helper.write_bytes(Path(__file__).read_bytes())
    helper.chmod(0o700)
    try:
        check(run(BIN, "validate", "--config", str(CAND), "--adapter", "caddyfile").returncode == 0, "CANDIDATE_VALIDATE")
        check(run("/usr/bin/systemd-run", "--unit=" + TIMER, "--on-active=12m",
                  "/usr/bin/python3", "-I", str(helper), "--restore").returncode == 0 and
              unit("is-active", TIMER + ".timer"), "ROLLBACK_TIMER_NOT_ARMED")
    except Exception:
        unit("stop", TIMER + ".timer")
        shutil.rmtree(RUN)
        raise
    try:
        DROP.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        with DROP.open("x") as f:
            f.write(DROP_TEXT)
        check(unit("daemon-reload"), "RELOAD_FAILED")
        check(unit("restart", UNIT) and healthy(), "TRACE_EDGE_UNHEALTHY")
        check(str(CAND) in run("/usr/bin/systemctl", "show", "-p", "ExecStart", "--value", UNIT).stdout, "OVERRIDE_NOT_LOADED")
    except Exception:
        remove_override()
        raise
    print("AIE_OAUTH_TRACE ISSUER_CLASSES_ACTIVE_12_MINUTES", flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("AIE_OAUTH_TRACE HOLD_" + (code if code.isascii() and code.replace("_", "").isalnum() and code.isupper() else "UNEXPECTED"), flush=True)
        raise SystemExit(1) from None
