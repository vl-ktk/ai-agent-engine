"""Read-only diagnosis of the existing dedicated HTTPS edge.
No new ACME orders, certificate key reads, service starts or firewall changes.
Emit only fixed categories and counts; never raw logs, IPs or secrets.
"""
import json
import os
from pathlib import Path
import re
import subprocess

ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"}
SOURCE = Path(__file__).resolve().parents[2]
UNIT = "ae-oauth-edge.service"


def run(args, timeout=20):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=timeout, check=False, cwd="/", env=ENV)


def report(code, value):
    print("KEYCLOAK_HTTPS_DIAG " + code + "=" + str(value), flush=True)


def classify(log):
    log = log.lower()
    patterns = {
        "CERT_OBTAINED": ("certificate obtained successfully", "certificate renewed successfully"),
        "CERT_STORAGE": ("unable to store", "storage is not writable", "failed to store"),
        "FILE_PERMISSION": ("permission denied", "read-only file system"),
        "IP_CA_POLICY": ("cannot have public ip certificate", "rejectedidentifier", "rejected identifier"),
        "ACME_PROFILE": ("unsupported profile", "invalid profile", "profile not found"),
        "ACME_RATE_LIMIT": ("ratelimited", "rate limit", "too many certificates"),
        "ACME_CONNECTION": ("urn:ietf:params:acme:error:connection", "timeout during connect", "connection refused"),
        "ACME_UNAUTHORIZED": ("urn:ietf:params:acme:error:unauthorized", "incorrect validation certificate"),
        "ACME_CHALLENGE": ("challenge failed", "could not solve challenge", "no solvers available", "no challenge solvers"),
        "ACME_TLS_ALPN": ("tls-alpn-01",),
        "ACME_ORDER": ("obtaining certificate", "trying to solve challenge", "acme/new-order"),
        "ACME_DNS": ("no such host", "temporary failure in name resolution"),
        "BIND_ERROR": ("address already in use", "cannot assign requested address", "failed to listen"),
        "NO_CERT": ("no certificate available", "no certificates available", "no certificate matching"),
        "TLS_HANDSHAKE": ("tls handshake error",),
        "SERVICE_FAILURE": ("failed with result", "main process exited", "start request repeated too quickly"),
        "INTERNAL_ISSUER": ("local certificate", "local authority", "pki.ca.local"),
    }
    return sorted(name for name, needles in patterns.items() if any(n in log for n in needles))


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if not (os.geteuid() == 0 and re.fullmatch("[a-f0-9]{40}", expected)
            and os.readlink("/opt/ai-agent-engine/current") == "releases/" + expected):
        raise RuntimeError("BASELINE_HOLD")
    for unit in ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer", "ae-keycloak.service"):
        if run(["systemctl", "is-active", "--quiet", unit]).returncode:
            raise RuntimeError("BASELINE_UNIT_HOLD")
    state = run(["systemctl", "show", "-p", "ActiveState", "--value", UNIT]).stdout.strip()
    report("EDGE_STATE", state if state in ("active", "inactive", "failed", "activating", "deactivating") else "UNKNOWN")
    result = run(["journalctl", "-u", UNIT, "-n", "300", "--no-pager", "-o", "cat"])
    report("JOURNAL", ",".join(classify(result.stdout)) or "UNCLASSIFIED" if result.returncode == 0 else "UNAVAILABLE")
    approved = json.loads((SOURCE / "ops/requests/20261124213000000000000000000001.json").read_text())
    ip = approved["server_ipv4"]
    # Inspect only public leaf/chain certificate files, never private keys.
    storage = Path("/var/lib/private/ae-oauth-edge/caddy/certificates")
    certs = list(storage.glob("*/*/*.crt")) if storage.is_dir() else []
    report("PUBLIC_CERT_COUNT", len(certs))
    valid = 0
    matches = 0
    for cert in certs[:20]:
        if not cert.is_file() or cert.is_symlink() or cert.stat().st_size > 131072:
            continue
        check = run(["openssl", "x509", "-in", str(cert), "-noout", "-checkip", ip])
        if check.returncode != 0 or "does match certificate" not in check.stdout:
            continue
        matches += 1
        # Verify leaf and any included intermediates against the system CA store.
        verify = run(["openssl", "verify", "-CAfile", "/etc/ssl/certs/ca-certificates.crt",
                      "-untrusted", str(cert), "-verify_ip", ip, str(cert)])
        if verify.returncode == 0:
            valid += 1
    report("MATCHING_PUBLIC_CERTS", matches)
    report("TRUSTED_PUBLIC_CERTS", valid)
    for port in ("80", "443"):
        result = run(["ss", "-H", "-ltn", "sport", "=", ":" + port])
        report("TCP_" + port + "_LISTENERS", len(result.stdout.splitlines()) if result.returncode == 0 else "UNKNOWN")
    # Do not print firewall rules, only whether a conventional ruleset is present.
    for tool, args in (("NFT", ["nft", "list", "ruleset"]), ("IPTABLES", ["iptables", "-S", "INPUT"])):
        try:
            result = run(args)
            report(tool, "PRESENT" if result.returncode == 0 and result.stdout.strip() else "ABSENT_OR_UNAVAILABLE")
        except OSError:
            report(tool, "UNAVAILABLE")
    report("PASS", "READ_ONLY")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        code = str(exc)
        report("HOLD", code if re.fullmatch("[A-Z0-9_]{1,80}", code) else "OTHER")
        raise SystemExit(1) from None
    except Exception:
        report("HOLD", "OTHER")
        raise SystemExit(1) from None
