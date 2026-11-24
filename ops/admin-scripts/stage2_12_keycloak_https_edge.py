"""Provision a dedicated HTTPS edge on the approved Netcup IPv4:443.

No reverse proxy to Keycloak yet, no admin endpoints, no changes to existing
firewall, DNS, OAuth or MCP credentials. All requests return 404. Caddy obtains
and renews a free short-lived Let's Encrypt IP certificate via TLS-ALPN only.
"""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import shutil
import ssl
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

VERSION = "2.11.9"
ASSETS = {
    "x86_64": ("amd64", "5b8cb7faf8726a2028ad96a66e54e6e81e8f361bc6175e5d22bbd997cc5177fb"),
    "aarch64": ("arm64", "5e377cff994fc9362a6fcf695c53f226cfca3a3ef85bd3a3687cf252d6310165"),
}
ROOT = Path("/opt/ae-oauth-edge")
CONF = Path("/etc/ae-oauth-edge")
UNIT = Path("/etc/systemd/system/ae-oauth-edge.service")
STATE = Path("/var/lib/ae-oauth-edge")
BIN = ROOT / "releases" / VERSION / "caddy"
SOURCE = Path(__file__).resolve().parents[2]
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"}
CORE_UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer", "ae-keycloak.service")
LOCAL = "https://127.0.0.1:18443"


def report(code):
    print("KEYCLOAK_HTTPS_EDGE " + code, flush=True)


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def run(code, args, timeout=30, env=None):
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=timeout, check=False, cwd="/", env=env or ENV)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(code + "_EXEC") from None
    need(p.returncode == 0, code + "_RC")
    return p.stdout.strip()


def baseline():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    need(os.geteuid() == 0 and re.fullmatch("[a-f0-9]{40}", expected)
         and os.readlink("/opt/ai-agent-engine/current") == "releases/" + expected,
         "BASELINE_HOLD")
    for unit in CORE_UNITS:
        run("BASELINE_SERVICE", ["systemctl", "is-active", "--quiet", unit])
    context = ssl.create_default_context(cafile="/etc/ae-keycloak/localhost.crt")
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                     urllib.request.HTTPSHandler(context=context))
    with op.open(LOCAL + "/realms/master/.well-known/openid-configuration", timeout=5) as response:
        need(json.loads(response.read(65536)).get("issuer") == LOCAL + "/realms/master",
             "LOCAL_DISCOVERY_HOLD")


def public_ipv4(value):
    ip = ipaddress.IPv4Address(value)
    need(ip.is_global and str(ip) == value, "APPROVED_IPV4_HOLD")
    return str(ip)


def render_config(value):
    ip = public_ipv4(value)
    return """{
    admin off
    auto_https disable_redirects
    default_sni %s
    servers {
        protocols h1 h2
    }
}
https://%s {
    bind %s
    tls {
        issuer acme {
            dir https://acme-v02.api.letsencrypt.org/directory
            profile shortlived
            disable_http_challenge
        }
    }
    respond 404
}
""" % (ip, ip, ip)


def render_unit():
    return """[Unit]
Description=AI Agent Engine dedicated HTTPS edge (no OAuth routing yet)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
DynamicUser=true
StateDirectory=ae-oauth-edge
StateDirectoryMode=0700
Environment=XDG_DATA_HOME=/var/lib/ae-oauth-edge
Environment=XDG_CONFIG_HOME=/var/lib/ae-oauth-edge
Environment=HOME=/var/lib/ae-oauth-edge
ExecStart=/opt/ae-oauth-edge/releases/2.11.9/caddy run --config /etc/ae-oauth-edge/Caddyfile --adapter caddyfile
Restart=on-failure
RestartSec=10
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
MemoryMax=512M
TasksMax=256

[Install]
WantedBy=multi-user.target
"""


def write_new(path, content, mode):
    with path.open("x") as f:
        os.fchmod(f.fileno(), mode)
        f.write(content)
        f.flush()
        os.fsync(f.fileno())


def listeners(port, flag="-ltn"):
    return run("SOCKETS", ["ss", "-H", flag, "sport", "=", ":" + str(port)]).splitlines()


def verify_binding(rows, ip):
    expected = ipaddress.IPv4Address(ip)
    if not rows:
        return False
    for row in rows:
        parts = row.split()
        if len(parts) < 5 or parts[0] != "LISTEN":
            return False
        address, _, port = parts[3].rpartition(":")
        if port != "443":
            return False
        try:
            parsed = ipaddress.ip_address(address.strip("[]"))
        except ValueError:
            return False
        if parsed != expected and not (isinstance(parsed, ipaddress.IPv6Address)
                                       and parsed.ipv4_mapped == expected):
            return False
    return True


def fetch_binary(folder):
    need(platform.machine() in ASSETS, "ARCH_HOLD")
    arch, digest = ASSETS[platform.machine()]
    filename = "caddy_" + VERSION + "_linux_" + arch + ".tar.gz"
    archive = folder / filename
    url = "https://github.com/caddyserver/caddy/releases/download/v" + VERSION + "/" + filename
    run("DOWNLOAD", ["curl", "--proto", "=https", "--tlsv1.2", "--fail", "--silent",
         "--show-error", "--location", "--max-time", "90", "-o", str(archive), url], 100)
    with archive.open("rb") as f:
        need(hashlib.file_digest(f, "sha256").hexdigest() == digest, "ARCHIVE_DIGEST_HOLD")
    with tarfile.open(archive, "r:gz") as tar:
        member = tar.getmember("caddy")
        need(member.isfile() and 0 < member.size < 128 * 1024 * 1024, "ARCHIVE_LAYOUT_HOLD")
        dest = folder / "caddy"
        with tar.extractfile(member) as source, dest.open("xb") as out:
            shutil.copyfileobj(source, out)
        dest.chmod(0o755)
    need(run("VERSION", [str(dest), "version"]).split()[0] == "v" + VERSION,
         "VERSION_HOLD")
    return dest


def https_status(ip, path):
    # Real system trust store and exact IP hostname validation, no bypass.
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with op.open("https://" + ip + path, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as err:
        return err.code
    except (OSError, ValueError):
        return None


def main():
    baseline()
    approved = json.loads((SOURCE / "ops/requests/20261124213000000000000000000001.json").read_text())
    ip = public_ipv4(approved["server_ipv4"])
    interfaces = json.loads(run("IP_INVENTORY", ["ip", "-j", "-4", "address", "show"]))
    need(any(a.get("local") == ip for i in interfaces for a in i.get("addr_info", [])),
         "APPROVED_IP_NOT_ASSIGNED")
    need(not any(os.path.lexists(x) for x in (ROOT, CONF, UNIT, STATE, Path("/var/lib/private/ae-oauth-edge"))),
         "EXISTING_EDGE_HOLD")
    need(not listeners(443) and not listeners(80) and not listeners(443, "-lun"), "PORT_OCCUPIED")
    with tempfile.TemporaryDirectory(prefix="ae-oauth-edge-", dir="/opt") as folder:
        work = Path(folder)
        binary = fetch_binary(work)
        report("ARCHIVE_AND_VERSION_PASS")
        candidate = work / "Caddyfile"
        candidate.write_text(render_config(ip))
        env = {**ENV, "XDG_DATA_HOME": str(work / "data"), "XDG_CONFIG_HOME": str(work / "config")}
        run("CONFIG_VALIDATE", [str(binary), "validate", "--config", str(candidate),
                                 "--adapter", "caddyfile"], 60, env)
        report("CONFIG_VALIDATE_PASS")
        baseline()
        need(not listeners(443) and not listeners(80) and not listeners(443, "-lun"), "PORT_CHANGED")
        need(not any(os.path.lexists(x) for x in (ROOT, CONF, UNIT, STATE)), "TARGET_CHANGED")
        for path in (ROOT, ROOT / "releases", BIN.parent, CONF):
            path.mkdir(mode=0o755)
            path.chmod(0o755)
        shutil.copyfile(binary, BIN)
        BIN.chmod(0o755)
        write_new(CONF / "Caddyfile", render_config(ip), 0o644)
        write_new(UNIT, render_unit(), 0o644)
    run("SYSTEMD_RELOAD", ["systemctl", "daemon-reload"])
    try:
        baseline()
        run("EDGE_START", ["systemctl", "start", "ae-oauth-edge.service"], 30)
        report("START_ACCEPTED")
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            need(not listeners(80) and not listeners(443, "-lun"), "UNAPPROVED_LISTENER")
            rows = listeners(443)
            if rows:
                need(verify_binding(rows, ip), "BINDING_HOLD")
                if https_status(ip, "/") == 404:
                    break
            time.sleep(3)
        else:
            raise RuntimeError("PUBLIC_TLS_NOT_READY")
        for path in ("/admin/", "/realms/master/.well-known/openid-configuration",
                     "/realms/aie-agents/.well-known/openid-configuration"):
            need(https_status(ip, path) == 404, "ROUTE_EXPOSURE_HOLD")
        run("EDGE_ACTIVE", ["systemctl", "is-active", "--quiet", "ae-oauth-edge.service"])
        baseline()
        report("PUBLIC_TRUSTED_IP_TLS_PASS")
        report("NO_KEYCLOAK_ROUTES_PORT443_ONLY")
        run("EDGE_ENABLE", ["systemctl", "enable", "ae-oauth-edge.service"])
        report("AUTO_RENEWAL_SERVICE_ENABLED")
    except Exception:
        try:
            run("EDGE_STOP", ["systemctl", "stop", "ae-oauth-edge.service"])
        except Exception:
            report("STOP_STATE_UNKNOWN")
        raise
    report("PASS_HTTPS_ONLY")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        code = str(exc)
        report("HOLD_" + code if re.fullmatch("[A-Z0-9_]{1,80}", code) else "HOLD_OTHER")
        raise SystemExit(1) from None
    except Exception:
        report("HOLD_OTHER")
        raise SystemExit(1) from None
