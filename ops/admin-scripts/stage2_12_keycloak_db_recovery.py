"""Read-only recovery inventory after the dedicated PostgreSQL staging HOLD."""
import json
import os
from pathlib import Path
import re
import subprocess

ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"}


def run(args):
    try:
        p = subprocess.run(args, env=ENV, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=15, check=False)
        return p.returncode, p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""


def main():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch("[a-f0-9]{40}", expected)
            or os.readlink("/opt/ai-agent-engine/current") != "releases/" + expected):
        raise RuntimeError("BASELINE_HOLD")
    units = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")
    if any(run(["systemctl", "is-active", "--quiet", unit])[0] for unit in units):
        raise RuntimeError("BASELINE_UNHEALTHY")
    packages = {}
    for name in ("postgresql-common", "postgresql-client-common", "postgresql-17",
                 "postgresql-client-17", "openjdk-21-jre-headless"):
        rc, value = run(["dpkg-query", "-W", "-f=${db:Status-Abbrev}", name])
        packages[name] = value if rc == 0 and re.fullmatch("[a-zA-Z? ]{1,3}", value) else "not-confirmed"
    rc, output = run(["pg_lsclusters", "--no-header"])
    clusters = []
    if rc == 0:
        for line in output.splitlines():
            parts = line.split()
            if len(parts) < 4 or not parts[0].isdigit() or not parts[2].isdigit():
                raise RuntimeError("CLUSTER_FORMAT")
            clusters.append({"version": parts[0],
                             "dedicated": parts[1] == "aekeycloak",
                             "default_main": parts[1] == "main",
                             "port": int(parts[2]),
                             "online": parts[3].startswith("online")})
    conf = Path("/etc/postgresql-common/createcluster.conf")
    config = "absent"
    if conf.is_file():
        values = re.findall(r"(?m)^\s*create_main_cluster\s*=\s*(\w+)", conf.read_text())
        config = ("default" if not values else values[0]
                  if len(values) == 1 and values[0] in ("true", "false") else "other")
    rc, audit = run(["dpkg", "--audit"])
    rc2, listeners = run(["ss", "-H", "-ltn"])
    if rc2:
        raise RuntimeError("LISTENER_INVENTORY_HOLD")
    ports = {}
    for port in (5432, 15432):
        matches = [line.split()[3] for line in listeners.splitlines()
                   if len(line.split()) >= 5 and line.split()[3].rsplit(":", 1)[-1] == str(port)]
        ports[str(port)] = {"occupied": bool(matches),
                            "loopback_only": bool(matches) and all(
                                a in ("127.0.0.1:" + str(port), "[::1]:" + str(port)) for a in matches)}
    result = {"packages": packages, "cluster_listing_available": rc2 == 0 and run(["pg_lsclusters", "--no-header"])[0] == 0,
              "clusters": clusters, "create_main_cluster": config,
              "dpkg_clean": rc == 0 and not audit, "ports": ports,
              "paths": {p: os.path.lexists(p) for p in (
                  "/etc/postgresql", "/etc/postgresql-common", "/var/lib/postgresql",
                  "/usr/lib/postgresql", "/etc/postgresql/17/aekeycloak",
                  "/var/lib/postgresql/17/aekeycloak")},
              "keycloak_staged": Path("/opt/ae-keycloak/releases/26.8.2/bin/kc.sh").is_file(),
              "core": expected}
    print("KEYCLOAK_DB_RECOVERY=" + json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("KEYCLOAK_DB_RECOVERY HOLD", flush=True)
        raise SystemExit(1) from None
