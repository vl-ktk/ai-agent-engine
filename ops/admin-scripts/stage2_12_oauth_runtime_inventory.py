"""Read-only exact runtime/edge inventory before OAuth rollout.

No secrets, raw unit configuration, private chat URLs, or message contents
are printed. No service, database, browser, or credential modifications.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import urllib.request
import urllib.error
import sys

SOURCE = Path(__file__).resolve().parents[2]
APP = Path("/opt/ai-agent-engine/web18-mcp")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"


def load(name):
    path = Path(__file__).with_name(name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    edge = load("stage2_12_keycloak_https_edge")
    base = load("web18_authorized_project_bind")
    edge.baseline()
    base.compare_main()
    target = os.readlink(APP / "current")
    edge.need(re.fullmatch(r"releases/[0-9a-f]{40}", target) is not None, "ADDON_RELEASE_HOLD")
    interpreter = APP / target / "venv/bin/python"
    edge.need(interpreter.is_file(), "ADDON_INTERPRETER_HOLD")
    base.mcp_idle(interpreter)
    auth = load("stage2_12_activate_mailbox_auth")
    raw = auth.unit_bytes(auth.UNIT_PATH)
    exec_lines = [line for line in raw.decode().splitlines() if line.startswith("ExecStart=")]
    edge.need(len(exec_lines) == 1 and exec_lines[0] == auth.AUTH_EXEC, "ADDON_UNIT_SHAPE_HOLD")
    fields = base.external(["/usr/bin/systemctl", "show", UNIT, "--no-pager",
                            "--property=FragmentPath", "--property=DropInPaths"]).decode().splitlines()
    edge.need(set(fields) == {"FragmentPath=" + str(auth.UNIT_PATH), "DropInPaths="}, "UNIT_OVERRIDE_HOLD")
    provision = load("stage2_12_provision_mailbox_credentials")
    import pwd
    provision.existing(STATE / "mailbox-credentials.json", pwd.getpwnam("ae-runtime"))
    rollout = load("web18_mail_runtime_rollout")
    rollout.fingerprint()
    sys.path.insert(0, str(SOURCE))
    from ai_agent_engine.agent_keycloak_proxy import render_agent_proxy
    ip = edge.public_ipv4(json.loads((SOURCE / "ops/requests/20261124213000000000000000000001.json").read_text())["server_ipv4"])
    edge.need((edge.CONF / "Caddyfile").read_text() == render_agent_proxy(ip, edge.render_config(ip)),
              "EDGE_CONFIG_HOLD")
    origin = "https://" + ip
    issuer = origin + "/realms/aie-agents"
    public = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with public.open(issuer + "/.well-known/openid-configuration", timeout=8) as response:
        doc = json.loads(response.read(65536))
    edge.need(doc.get("issuer") == issuer and doc.get("jwks_uri") == issuer +
              "/protocol/openid-connect/certs", "ISSUER_METADATA_HOLD")
    with public.open(doc["jwks_uri"], timeout=8) as response:
        jwks = json.loads(response.read(65536))
    keys = [k for k in jwks.get("keys", []) if k.get("kty") == "RSA" and
            k.get("use") == "sig" and k.get("alg") == "RS256"]
    edge.need(len(keys) == 1, "ISSUER_SIGNING_KEY_HOLD")
    edge.need(edge.https_status(ip, "/mcp") == 404, "MCP_ALREADY_EXPOSED")
    secret = Path("/etc/ae-keycloak/chatgpt-client.secret")
    info = secret.lstat()
    edge.need(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and
              stat.S_IMODE(info.st_mode) == 0o600, "CLIENT_SECRET_METADATA_HOLD")
    edge.need(not os.path.lexists(STATE / "agent-oauth.json"), "OAUTH_CONFIG_ALREADY_EXISTS")
    services = {unit: base.system_active(unit) for unit in (
        UNIT, base.TUNNEL, "ae-web18-chromium.service", "ae-keycloak.service",
        "ae-oauth-edge.service", "ae-web18-tunnel-gpt1.service", "ae-web18-tunnel-gpt2.service")}
    print("OAUTH_RUNTIME_SERVICES " + json.dumps(dict(addon_release=target.split("/")[-1],
          services=services), sort_keys=True), flush=True)
    # Chromium is a separate dispatcher prerequisite, not part of the OAuth
    # mailbox listener. Preserve its state; do not start, stop or attach it.
    edge.need(all(services[unit] for unit in (UNIT, base.TUNNEL, "ae-keycloak.service",
              "ae-oauth-edge.service")), "REQUIRED_OAUTH_UNIT_HOLD")
    base.compare_main()
    print("OAUTH_RUNTIME_INVENTORY " + json.dumps(dict(
        addon_release=target.split("/")[-1], exact_legacy_auth_unit=True,
        existing_routes_verified=True, legacy_owner_idle=True, issuer_metadata=True,
        signing_key_unique=True, public_mcp_not_exposed=True, client_secret_private=True,
        oauth_config_absent=True, read_only=True), sort_keys=True), flush=True)
    return target.split("/")[-1], services, ip, keys[0]


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        code = str(exc)
        print("OAUTH_RUNTIME_INVENTORY HOLD_" + (code if re.fullmatch("[A-Z0-9_]{1,80}", code) else "OTHER"), flush=True)
        raise SystemExit(1) from None
    except Exception as exc:
        print("OAUTH_RUNTIME_INVENTORY HOLD_" + type(exc).__name__, flush=True)
        raise SystemExit(1) from None
