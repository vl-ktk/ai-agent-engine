"""Validate the actual installed edge and a candidate Keycloak proxy.

Read-only for live services. No realm import, ACME order, config overwrite,
public route change, secret access, DB mutation or service restart.
"""
import importlib.util
import json
from pathlib import Path
import re
import ssl
import tempfile
import urllib.request

SOURCE = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def report(code):
    print("KEYCLOAK_PROXY_VALIDATE " + code, flush=True)


def main():
    edge = load("edge", Path(__file__).with_name("stage2_12_keycloak_https_edge.py"))
    resume = load("resume", Path(__file__).with_name("stage2_12_keycloak_https_resume.py"))
    proxy = load("proxy", SOURCE / "ai_agent_engine/agent_keycloak_proxy.py")
    edge.baseline()
    approved = json.loads((SOURCE / "ops/requests/20261124213000000000000000000001.json").read_text())
    ip = edge.public_ipv4(approved["server_ipv4"])
    for path in (edge.BIN, edge.CONF / "Caddyfile", edge.UNIT):
        resume.root_file(path)
    edge.need(edge.run("VERSION", [str(edge.BIN), "version"]).split()[0] == "v" + edge.VERSION,
              "VERSION_HOLD")
    edge.need(edge.run("EDGE_ACTIVE", ["systemctl", "show", "-p", "ActiveState", "--value",
              "ae-oauth-edge.service"]) == "active", "EDGE_NOT_ACTIVE")
    edge.need(edge.run("EDGE_ENABLED", ["systemctl", "show", "-p", "UnitFileState", "--value",
              "ae-oauth-edge.service"]) == "enabled", "EDGE_NOT_ENABLED")
    config = (edge.CONF / "Caddyfile").read_text()
    unit = edge.UNIT.read_bytes()
    edge.need(config == edge.render_config(ip) and unit == edge.render_unit().encode(),
              "LIVE_CONFIG_CHANGED")
    edge.need(edge.verify_binding(edge.listeners(443), ip) and not edge.listeners(80)
              and not edge.listeners(443, "-lun"), "LIVE_LISTENER_HOLD")
    for path in ("/", "/admin/", "/realms/master/.well-known/openid-configuration",
                 "/realms/aie-agents/.well-known/openid-configuration"):
        edge.need(edge.https_status(ip, path) == 404, "CURRENT_TLS_OR_ROUTE_HOLD")
    report("CURRENT_TLS_AND_LOCAL_KEYCLOAK_PASS")
    # Only the already-public server certificate is copied, never its private key.
    public_cert = Path("/etc/ae-keycloak/localhost.crt").read_bytes()
    edge.need(b"PRIVATE KEY" not in public_cert and len(public_cert) < 65536,
              "PUBLIC_CERT_HOLD")
    with tempfile.TemporaryDirectory(prefix="ae-proxy-validation-") as folder:
        root = Path(folder)
        cert = root / "keycloak-trust.pem"
        cert.write_bytes(public_cert)
        context = ssl.create_default_context(cafile=str(cert))
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                     urllib.request.HTTPSHandler(context=context))
        with client.open(edge.LOCAL + "/realms/master/.well-known/openid-configuration",
                         timeout=5) as response:
            edge.need(json.loads(response.read(65536)).get("issuer") ==
                      edge.LOCAL + "/realms/master", "TRUST_CERT_HOLD")
        candidate = proxy.render_agent_proxy(ip, config).replace(proxy.TRUST_PATH, str(cert))
        cfg = root / "Caddyfile"
        cfg.write_text(candidate)
        env = {**edge.ENV, "XDG_DATA_HOME": str(root / "data"), "XDG_CONFIG_HOME": str(root / "config")}
        result = edge.run("ADAPT", [str(edge.BIN), "adapt", "--config", str(cfg),
                      "--adapter", "caddyfile"], 30, env)
        adapted = json.loads(result)
        edge.need(adapted.get("admin", {}).get("disabled") is True, "ADMIN_CONFIG_HOLD")
        edge.run("VALIDATE", [str(edge.BIN), "validate", "--config", str(cfg),
                 "--adapter", "caddyfile"], 30, env)
        report("ACTUAL_CADDY_CANDIDATE_VALIDATE_PASS")
    edge.need((edge.CONF / "Caddyfile").read_text() == config and edge.UNIT.read_bytes() == unit,
              "LIVE_CONFIG_CHANGED")
    edge.baseline()
    edge.need(edge.https_status(ip, "/") == 404, "LIVE_TLS_AFTER_HOLD")
    report("PASS_NO_LIVE_CHANGES")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        code = str(exc)
        report("HOLD_" + code if re.fullmatch("[A-Z0-9_]{1,80}", code) else "HOLD_OTHER")
        raise SystemExit(1) from None
    except Exception as exc:
        name = type(exc).__name__
        report("HOLD_" + name if re.fullmatch("[A-Za-z0-9_]{1,80}", name) else "HOLD_OTHER")
        raise SystemExit(1) from None
