"""Read-only prerequisites for an isolated Keycloak instance on Netcup.
Never inspect credential contents, install software, bind sockets or modify services.
Only fixed, non-secret inventory is emitted. Run via the existing owner-admin channel.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

CURRENT = Path("/opt/ai-agent-engine/current")
UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")


def run(args):
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, timeout=10, check=False)
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired):
        return 127, "", ""


def active(unit):
    return run(["/usr/bin/systemctl", "is-active", "--quiet", unit])[0] == 0


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch("[a-f0-9]{40}", expected)
            or os.readlink(CURRENT) != "releases/" + expected
            or not all(active(unit) for unit in UNITS)):
        raise RuntimeError("BASELINE_HOLD")
    memory = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        match = re.fullmatch(r"(MemTotal|MemAvailable):\s+(\d+) kB", line)
        if match:
            memory[match[1]] = int(match[2]) // 1024
    if set(memory) != {"MemTotal", "MemAvailable"}:
        raise RuntimeError("MEMORY_UNKNOWN")
    java = set()
    for candidate in ["/usr/bin/java", *Path("/usr/lib/jvm").glob("*/bin/java")]:
        if not Path(candidate).is_file():
            continue
        rc, out, err = run([str(candidate), "-version"])
        match = re.search(r'version "(\d+)(?:[."]|$)', out + err)
        if rc == 0 and match:
            java.add(int(match[1]))
    rc, out, _ = run(["/usr/bin/ss", "-H", "-ltn"])
    if rc:
        raise RuntimeError("LISTENERS_UNKNOWN")
    ports = set()
    for line in out.splitlines():
        fields = line.split()
        if len(fields) < 5:
            raise RuntimeError("LISTENERS_FORMAT_UNKNOWN")
        port = fields[3].rsplit(":", 1)[-1]
        if port.isdigit():
            ports.add(int(port))
    rc, out, _ = run(["/usr/bin/dpkg-query", "-W", "-f=${db:Status-Abbrev}", "openjdk-21-jre-headless"])
    result = {
        "status": "READ_ONLY_PASS",
        "current_core": expected,
        "cpu_count": os.cpu_count(),
        "memory_mib": memory,
        "free_mib": {p: shutil.disk_usage(p).free // 1048576 for p in ("/opt", "/var/lib")},
        "java_major_versions": sorted(java),
        "java21_debian_package": rc == 0 and out.startswith("ii"),
        "fixed_ports_in_use": {str(p): p in ports for p in (80, 443, 5432, 8080, 8443, 18080, 18443, 19000)},
        "active_units": {unit: active(unit) for unit in (
            "nginx.service", "caddy.service", "apache2.service", "postgresql.service",
            "docker.service", "podman.service", "ae-keycloak.service")},
        "candidate_paths_exist": {p: os.path.lexists(p) for p in (
            "/opt/ae-keycloak", "/var/lib/ae-keycloak", "/etc/ae-keycloak",
            "/etc/systemd/system/ae-keycloak.service")},
    }
    if os.readlink(CURRENT) != "releases/" + expected or not all(active(u) for u in UNITS):
        raise RuntimeError("BASELINE_CHANGED")
    print("KEYCLOAK_NETCUP_PREFLIGHT=" + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("KEYCLOAK_NETCUP_PREFLIGHT=HOLD")
        raise SystemExit(1) from None
