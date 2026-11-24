"""Create a fresh dedicated PostgreSQL 17 cluster, not an application DB.
No existing PostgreSQL installation, core database, real credential or public
listener is modified. The cluster stays manual-start until service integration.
"""
import os
from pathlib import Path
import re
import subprocess

CORE = Path("/opt/ai-agent-engine/current")
KC = Path("/opt/ae-keycloak/releases/26.8.2/bin/kc.sh")
CONF = Path("/etc/postgresql-common/createcluster.conf")
CLUSTER = "aekeycloak"
PORT = "15432"
UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C",
       "DEBIAN_FRONTEND": "noninteractive"}


def run(args, timeout=30):
    p = subprocess.run(args, env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, text=True, timeout=timeout, check=False)
    if p.returncode:
        raise RuntimeError("COMMAND_FAILED")
    return p.stdout.strip()


def baseline():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch("[a-f0-9]{40}", expected)
            or os.readlink(CORE) != "releases/" + expected or not KC.is_file()):
        raise RuntimeError("BASELINE_HOLD")
    for unit in UNITS:
        run(["systemctl", "is-active", "--quiet", unit])


def require_empty_port():
    if run(["ss", "-H", "-ltn", "sport", "=", ":" + PORT]):
        raise RuntimeError("PORT_OCCUPIED")


def install(*packages):
    args = ["--no-install-recommends", "--no-remove", "install", *packages]
    plan = run(["apt-get", "-s", *args], 60)
    if any(line.startswith(("Remv ", "Purg ")) or
           (line.startswith("Inst ") and "[" in line.split("(", 1)[0])
           for line in plan.splitlines()):
        raise RuntimeError("EXISTING_PACKAGE_CHANGE")
    baseline()
    run(["apt-get", "-y", *args], 240)


def main():
    baseline()
    require_empty_port()
    if any(os.path.lexists(p) for p in ("/etc/postgresql", "/etc/postgresql-common",
                                       "/var/lib/postgresql", "/usr/lib/postgresql")):
        raise RuntimeError("EXISTING_POSTGRESQL_HOLD")
    run(["apt-get", "update"], 180)
    install("postgresql-common")
    if run(["pg_lsclusters", "--no-header"]):
        raise RuntimeError("EXISTING_CLUSTER_HOLD")
    original = CONF.read_bytes()
    if re.search(rb"(?m)^\s*create_main_cluster\s*=", original):
        raise RuntimeError("CUSTOM_CLUSTER_DEFAULT_HOLD")
    # Fresh package only: suppress implicit main cluster during server install.
    try:
        CONF.write_bytes(original + b"\ncreate_main_cluster = false\n")
        install("postgresql-17")
    finally:
        CONF.write_bytes(original)
    if run(["pg_lsclusters", "--no-header"]):
        raise RuntimeError("UNEXPECTED_CLUSTER_HOLD")
    baseline()
    require_empty_port()
    run(["pg_createcluster", "--start-conf=manual", "--port=" + PORT,
         "-o", "listen_addresses=127.0.0.1", "-o", "shared_buffers=128MB",
         "17", CLUSTER, "--", "--auth-local=peer", "--auth-host=scram-sha-256"], 120)
    run(["pg_ctlcluster", "17", CLUSTER, "start"], 90)
    try:
        rows = run(["ss", "-H", "-ltn", "sport", "=", ":" + PORT]).splitlines()
        if len(rows) != 1 or rows[0].split()[3] != "127.0.0.1:" + PORT:
            raise RuntimeError("NON_LOOPBACK_LISTENER")
        def sql(query):
            return run(["runuser", "-u", "postgres", "--", "psql", "-X", "-At",
                        "-v", "ON_ERROR_STOP=1", "-h", "/var/run/postgresql",
                        "-p", PORT, "-d", "postgres", "-c", query])
        if sql("SHOW listen_addresses") != "127.0.0.1":
            raise RuntimeError("LISTENER_MISMATCH")
        if sql("SELECT count(*) FROM pg_hba_file_rules WHERE error IS NOT NULL OR auth_method NOT IN ('peer','scram-sha-256')") != "0":
            raise RuntimeError("AUTH_METHOD_HOLD")
        if sql("SELECT count(*) FROM pg_database WHERE datname NOT IN ('postgres','template0','template1')") != "0":
            raise RuntimeError("UNEXPECTED_DATABASE")
        version = sql("SHOW server_version")
        if not re.fullmatch(r"17\.[0-9]+(?:\s+\([^\r\n]{1,80}\))?", version):
            raise RuntimeError("VERSION_UNKNOWN")
        baseline()
        print("KEYCLOAK_DB POSTGRESQL_VERSION=" + version, flush=True)
        print("KEYCLOAK_DB LOOPBACK_AND_AUTH_PASS", flush=True)
    except Exception:
        run(["pg_ctlcluster", "17", CLUSTER, "stop"], 90)
        raise
    print("KEYCLOAK_DB CLUSTER_READY_NO_APP_DATABASE_OR_CREDENTIALS", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("KEYCLOAK_DB HOLD_CHECK_PRIVATE_JOB_STATE", flush=True)
        raise SystemExit(1) from None
