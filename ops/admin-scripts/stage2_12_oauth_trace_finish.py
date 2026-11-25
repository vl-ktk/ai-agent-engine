"""Finish the one-shot trace, then verify the public TLS and restore status."""
import json
import socket
import ssl
import time
from pathlib import Path
import subprocess

HOST = "62.83.131.128"
UNIT = "ae-oauth-edge.service"
DROP = Path("/run/systemd/system/ae-oauth-edge.service.d/90-aie-status-trace.conf")

def state(unit):
    return subprocess.run(["/usr/bin/systemctl", "is-active", "--quiet", unit],
                          capture_output=True, timeout=8).returncode == 0

def main():
    # Finish the approved one-shot trace early via its own checked rollback.
    # The timer remains the fallback if this call cannot restore it.
    timer = "aie-oauth-status-trace-restore.timer"
    cleanup = "aie-oauth-status-trace-restore.service"
    restored_early = False
    if DROP.is_file() and state(timer):
        show = subprocess.run(["/usr/bin/systemctl", "show", "-p", "ExecStart", "--value", cleanup],
                              capture_output=True, text=True, timeout=8)
        if show.returncode == 0 and "/run/aie-oauth-status-trace/restore.py --restore" in show.stdout:
            restored_early = subprocess.run(["/usr/bin/systemctl", "start", cleanup],
                                             capture_output=True, timeout=50).returncode == 0
            if restored_early:
                subprocess.run(["/usr/bin/systemctl", "stop", timer], capture_output=True, timeout=8)
    result = {"trace_override_present": DROP.is_file(), "edge_active": state(UNIT), "restored_early": restored_early,
              "rollback_timer_active": state("aie-oauth-status-trace-restore.timer")}
    try:
        with socket.create_connection((HOST, 443), timeout=8) as sock:
            with ssl.create_default_context().wrap_socket(sock, server_hostname=HOST) as tls:
                cert = tls.getpeercert()
                result.update(tls_verified=True, ip_san_matches=("IP Address", HOST) in cert.get("subjectAltName", ()),
                              seconds_until_expiry=round(ssl.cert_time_to_seconds(cert["notAfter"])-time.time()))
    except ssl.SSLCertVerificationError as exc:
        result.update(tls_verified=False, verify_code=exc.verify_code)
    except (OSError, ValueError, KeyError):
        result.update(tls_verified=False, transport_or_metadata_error=True)
    print("AIE_OAUTH_TLS "+json.dumps(result,sort_keys=True),flush=True)
if __name__ == "__main__":
    main()
