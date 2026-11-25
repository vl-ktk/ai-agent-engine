"""Owner-requested dedicated agent realm and OAuth-only edge activation.

Use the existing isolated database/service and exact confirmed callback.
Never overwrite an existing realm, expose admin/master, or print credentials.
No changes to the existing MCP or its writer. Preserve new realm on failure
for investigation; rollback restores the original local-only proxy configs.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

SOURCE = Path(__file__).resolve().parents[2]
CALLBACK = "https://chatgpt.com/connector/oauth/NWky9qtice5e"
CLIENT = "aie-chatgpt"
REALM = "aie-agents"
SECRET = Path("/etc/ae-keycloak/chatgpt-client.secret")
KC_UNIT = "ae-keycloak.service"
EDGE_UNIT = "ae-oauth-edge.service"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def report(code):
    print("KEYCLOAK_REALM_ACTIVATE " + code, flush=True)


def atomic(path, content, mode, gid=0):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            os.fchown(f.fileno(), 0, gid)
            os.fchmod(f.fileno(), mode)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def fetch_json(client, url):
    with client.open(url, timeout=8) as response:
        raw = response.read(1048577)
    if len(raw) > 1048576:
        raise RuntimeError("METADATA_SIZE_HOLD")
    return json.loads(raw)


def status(client, url):
    try:
        with client.open(url, timeout=8) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def wait_ready(edge):
    for _ in range(75):
        try:
            edge.baseline()
            return
        except (OSError, RuntimeError, ValueError):
            time.sleep(2)
    raise RuntimeError("KEYCLOAK_RESTART_HOLD")


def main():
    edge = load("edge", Path(__file__).with_name("stage2_12_keycloak_https_edge.py"))
    local = load("local", Path(__file__).with_name("stage2_12_keycloak_local.py"))
    base = load("main_gate", Path(__file__).with_name("web18_authorized_project_bind.py"))
    sys.path.insert(0, str(SOURCE))
    from ai_agent_engine.agent_keycloak_realm import build_realm
    from ai_agent_engine.agent_keycloak_proxy import render_agent_proxy, KEYCLOAK_PROXY_SETTINGS, TRUST_PATH
    from ai_agent_engine.agent_oauth_preflight import inspect_issuer_metadata
    edge.baseline()
    base.compare_main()
    ip = edge.public_ipv4(json.loads((SOURCE / "ops/requests/20261124213000000000000000000001.json").read_text())["server_ipv4"])
    origin = "https://" + ip
    issuer = origin + "/realms/" + REALM
    resource = origin + "/mcp"
    kc_conf = local.CONFIG / "keycloak.conf"
    caddy_conf = edge.CONF / "Caddyfile"
    trust = Path(TRUST_PATH)
    original_kc = kc_conf.read_bytes()
    original_edge = caddy_conf.read_bytes()
    gid = kc_conf.stat().st_gid
    edge.need(original_kc == (local.SOURCE / "local-keycloak.conf").read_bytes()
              and local.UNIT.read_bytes() == (local.SOURCE / "ae-keycloak.service").read_bytes(),
              "KEYCLOAK_CONFIG_CHANGED")
    edge.need(original_edge == edge.render_config(ip).encode()
              and edge.UNIT.read_bytes() == edge.render_unit().encode(), "EDGE_CONFIG_CHANGED")
    edge.need(not os.path.lexists(SECRET) and not os.path.lexists(trust), "PRIVATE_TARGET_EXISTS")
    edge.need(edge.https_status(ip, "/") == 404 and edge.https_status(ip, "/mcp") == 404,
              "EDGE_BASELINE_HOLD")
    edge.need(edge.verify_binding(edge.listeners(443), ip)
              and not edge.listeners(80) and not edge.listeners(443, "-lun"), "LISTENER_HOLD")
    context = ssl.create_default_context(cafile=str(local.CONFIG / "localhost.crt"))
    private = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
    edge.need(status(private, edge.LOCAL + "/realms/" + REALM + "/.well-known/openid-configuration") == 404,
              "REALM_ALREADY_EXISTS")
    dbfile = local.CONFIG / "db.env"
    st = dbfile.lstat()
    edge.need(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and stat.S_IMODE(st.st_mode) == 0o600,
              "DB_ENV_TRUST_HOLD")
    match = re.fullmatch(r"KC_DB_PASSWORD=([0-9a-f]{64})\n", dbfile.read_text())
    edge.need(match is not None, "DB_ENV_FORMAT_HOLD")
    password = match[1]
    client_secret = secrets.token_urlsafe(48)
    realm = build_realm(issuer_origin=origin, resource=resource, callback=CALLBACK,
                        client_id=CLIENT, client_secret=client_secret)
    # No users/admin accounts and no mailbox grants in this activation.
    edge.need("users" not in realm, "REALM_USER_HOLD")
    candidate_kc = original_kc + KEYCLOAK_PROXY_SETTINGS.encode()
    candidate_edge = render_agent_proxy(ip, original_edge.decode()).encode()
    public_cert = (local.CONFIG / "localhost.crt").read_bytes()
    edge.need(b"PRIVATE KEY" not in public_cert and len(public_cert) < 65536, "CERT_HOLD")
    import pwd
    account = pwd.getpwnam("ae-keycloak")
    # Validate using a disposable copy of the public certificate.
    with tempfile.TemporaryDirectory(prefix="ae-realm-validate-") as folder:
        root = Path(folder)
        (root / "trust.pem").write_bytes(public_cert)
        config = root / "Caddyfile"
        config.write_bytes(candidate_edge.replace(str(trust).encode(), str(root / "trust.pem").encode()))
        env = {**edge.ENV, "XDG_DATA_HOME": str(root / "data"), "XDG_CONFIG_HOME": str(root / "config")}
        edge.run("CANDIDATE_VALIDATE", [str(edge.BIN), "validate", "--config", str(config),
                 "--adapter", "caddyfile"], 30, env)
    base.compare_main()
    edge.baseline()
    edge.need(kc_conf.read_bytes() == original_kc and caddy_conf.read_bytes() == original_edge
              and not os.path.lexists(SECRET) and not os.path.lexists(trust), "TARGET_CHANGED")
    local.write_new(SECRET, client_secret + "\n", 0o600)
    report("CLIENT_SECRET_STORED_ROOT_ONLY")
    del client_secret
    changed_kc = False
    stopped = False
    changed_edge = False
    try:
        # Import with no overwrite while the single isolated Keycloak is stopped.
        # Transient realm JSON in /run is removed even on failure, never archived.
        with tempfile.TemporaryDirectory(prefix="ae-realm-import-", dir="/run") as folder:
            root = Path(folder)
            os.chown(root, account.pw_uid, account.pw_gid)
            root.chmod(0o700)
            document = root / "aie-agents-realm.json"
            document.write_text(json.dumps(realm), encoding="utf-8")
            os.chown(document, account.pw_uid, account.pw_gid)
            document.chmod(0o600)
            del realm
            base.compare_main()
            edge.run("KEYCLOAK_STOP", ["systemctl", "stop", KC_UNIT], 90)
            stopped = True
            env = {**local.ENV, "KC_DB_PASSWORD": password, "JAVA_OPTS_KC_HEAP": "-Xms256m -Xmx1024m"}
            local.run("REALM_IMPORT", ["runuser", "-u", "ae-keycloak", "--",
                      str(local.ROOT / "bin/kc.sh"), "--config-file=" + str(kc_conf),
                      "import", "--optimized", "--file", str(document), "--override", "false"],
                      timeout=180, env=env)
            del env, password
        report("REALM_IMPORT_PASS")
        atomic(kc_conf, candidate_kc, 0o640, gid)
        changed_kc = True
        edge.run("KEYCLOAK_START", ["systemctl", "start", KC_UNIT], 180)
        stopped = False
        wait_ready(edge)
        doc = fetch_json(private, edge.LOCAL + "/realms/" + REALM + "/.well-known/openid-configuration")
        edge.need(not inspect_issuer_metadata(doc,
            {"resource": resource, "authorization_servers": [issuer], "scopes_supported": ["agent.mailbox"]},
            issuer=issuer, resource=resource, client_auth_method="client_secret_post"),
            "LOCAL_REALM_METADATA_HOLD")
        report("REALM_LOCAL_DISCOVERY_PASS")
        base.compare_main()
        edge.need(caddy_conf.read_bytes() == original_edge, "EDGE_CHANGED")
        local.write_new(trust, public_cert.decode("ascii"), 0o644)
        atomic(caddy_conf, candidate_edge, 0o644)
        changed_edge = True
        edge.run("EDGE_RESTART", ["systemctl", "restart", EDGE_UNIT], 30)
        public = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(40):
            try:
                doc = fetch_json(public, issuer + "/.well-known/openid-configuration")
                if doc.get("issuer") == issuer:
                    break
            except (OSError, ValueError):
                pass
            time.sleep(2)
        else:
            raise RuntimeError("PUBLIC_REALM_DISCOVERY_HOLD")
        edge.need(not inspect_issuer_metadata(doc,
            {"resource": resource, "authorization_servers": [issuer], "scopes_supported": ["agent.mailbox"]},
            issuer=issuer, resource=resource, client_auth_method="client_secret_post"),
            "PUBLIC_REALM_METADATA_HOLD")
        edge.need(doc.get("authorization_response_iss_parameter_supported") is True, "RFC9207_HOLD")
        edge.need(bool(fetch_json(public, doc["jwks_uri"]).get("keys")), "JWKS_HOLD")
        for route in ("/", "/admin/", "/realms/master/.well-known/openid-configuration",
                      "/realms/master/protocol/openid-connect/token", "/mcp",
                      "/health", "/metrics"):
            edge.need(status(public, origin + route) == 404, "UNAPPROVED_ROUTE_HOLD")
        edge.need(edge.verify_binding(edge.listeners(443), ip) and not edge.listeners(80)
                  and not edge.listeners(443, "-lun"), "PUBLIC_LISTENER_HOLD")
        edge.baseline()
        report("PUBLIC_REALM_DISCOVERY_JWKS_PASS")
        report("MASTER_ADMIN_AND_MCP_NOT_EXPOSED_PASS")
        report("PASS_REALM_AND_CLIENT_NO_USERS_OR_MCP_CHANGE")
    except BaseException:
        # Retain the newly imported realm and root-only client secret. No DB
        # delete or rollback to stale DB data. Restore only known prior configs.
        if changed_edge:
            atomic(caddy_conf, original_edge, 0o644)
            edge.run("EDGE_ROLLBACK", ["systemctl", "restart", EDGE_UNIT], 30)
        if changed_kc:
            atomic(kc_conf, original_kc, 0o640, gid)
        if stopped or changed_kc:
            edge.run("KEYCLOAK_ROLLBACK", ["systemctl", "restart", KC_UNIT], 180)
            wait_ready(edge)
        report("ROLLBACK_CONFIGS_RESTORED_NEW_REALM_STATE_RETAINED")
        raise


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        code = str(exc)
        report("HOLD_" + code if re.fullmatch("[A-Z0-9_]{1,80}", code) else "HOLD_OTHER")
        raise SystemExit(1) from None
    except Exception as exc:
        report("HOLD_" + type(exc).__name__)
        raise SystemExit(1) from None
