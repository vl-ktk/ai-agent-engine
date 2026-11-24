"""Short-lived TCP443 connectivity probe for the approved Netcup host.

No ACME, no firewall changes, no credentials, no HTTP or proxy access.
Only an exact fixed marker is accepted; all other connections are closed.
The socket is closed on exit, whether the probe succeeds or times out.
"""
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time

SOURCE = Path(__file__).resolve().parents[2]
CORE = "/opt/ai-agent-engine/current"
MARKER = b"AIE_HTTPS_INGRESS_PROBE_20261125"
REPLY = b"AIE_HTTPS_INGRESS_OK"


def report(code):
    print("HTTPS_INGRESS_PROBE " + code, flush=True)


def run(*args):
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                            text=True, timeout=15, check=True)
    return result.stdout.strip()


def baseline():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if not (os.geteuid() == 0 and re.fullmatch("[a-f0-9]{40}", expected)
            and os.readlink(CORE) == "releases/" + expected):
        raise RuntimeError("BASELINE_HOLD")
    for unit in ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer", "ae-keycloak.service"):
        run("systemctl", "is-active", "--quiet", unit)


def main():
    baseline()
    state = run("systemctl", "show", "-p", "ActiveState", "--value", "ae-oauth-edge.service")
    if state != "inactive":
        raise RuntimeError("EDGE_NOT_STOPPED")
    ip = json.loads((SOURCE / "ops/requests/20261124213000000000000000000001.json").read_text())["server_ipv4"]
    parsed = ipaddress.IPv4Address(ip)
    if not parsed.is_global or str(parsed) != ip:
        raise RuntimeError("IP_HOLD")
    if run("ss", "-H", "-ltn", "sport", "=", ":443"):
        raise RuntimeError("PORT_OCCUPIED")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((ip, 443))
        listener.listen(8)
        listener.settimeout(2)
        report("LISTENER_READY")
        deadline = time.monotonic() + 180
        matched = False
        while time.monotonic() < deadline:
            try:
                conn, _ = listener.accept()
            except TimeoutError:
                continue
            with conn:
                conn.settimeout(1)
                try:
                    data = b""
                    while len(data) < len(MARKER):
                        part = conn.recv(len(MARKER) - len(data))
                        if not part:
                            break
                        data += part
                    if data == MARKER:
                        conn.sendall(REPLY)
                        matched = True
                        break
                except OSError:
                    pass
        report("MATCHED_EXTERNAL_PROBE" if matched else "NO_MATCHED_PROBE")
    baseline()
    if run("ss", "-H", "-ltn", "sport", "=", ":443"):
        raise RuntimeError("PORT_NOT_RELEASED")
    report("PORT_RELEASED")
    if not matched:
        raise RuntimeError("EXTERNAL_INGRESS_UNVERIFIED")
    report("PASS")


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
