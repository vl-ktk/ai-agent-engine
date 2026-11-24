"""Resume only the already-created dedicated PostgreSQL cluster.
No package, database, role, credential or configuration changes.
"""
import os
from pathlib import Path
import re
import subprocess

ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"}
CORE = "/opt/ai-agent-engine/current"
PORT = "15432"
CLUSTER = "aekeycloak"
DATA = "/var/lib/postgresql/17/" + CLUSTER
CONF = "/etc/postgresql/17/" + CLUSTER + "/postgresql.conf"
UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")


def run(code, args, timeout=30):
    try:
        p = subprocess.run(args, env=ENV, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=timeout, check=False,
                           cwd="/")
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(code + "_EXEC") from None
    if p.returncode:
        err = p.stderr.lower()
        # Fixed categories only; never emit actual config, paths or command output.
        category = next((name for needle, name in (
            ("permission denied", "PERMISSION"),
            ("could not change directory", "CWD"),
            ("could not access directory", "DIRECTORY"),
            ("configuration file", "CONFIG_FILE"),
            ("unrecognized configuration parameter", "PARAMETER"),
            ("no such file", "MISSING_FILE"),
            ("address already in use", "PORT_IN_USE"),
            ("certificate", "CERTIFICATE"),
        ) if needle in err), "OTHER")
        report(code + "_ERROR_" + category)
        raise RuntimeError(code + "_RC")
    return p.stdout.strip()


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


def report(code):
    print("KEYCLOAK_DB_RESUME " + code, flush=True)


def baseline():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    require(os.geteuid() == 0 and re.fullmatch("[a-f0-9]{40}", expected)
            and os.readlink(CORE) == "releases/" + expected
            and Path("/opt/ae-keycloak/releases/26.8.2/bin/kc.sh").is_file(),
            "BASELINE_HOLD")
    for unit in UNITS:
        run("CORE_UNIT", ["systemctl", "is-active", "--quiet", unit])


def main():
    baseline()
    rows = run("CLUSTER_LIST", ["pg_lsclusters", "--no-header"]).splitlines()
    require(len(rows) == 1, "CLUSTER_COUNT_HOLD")
    fields = rows[0].split()
    require(fields[:4] == ["17", CLUSTER, PORT, "down"], "CLUSTER_STATE_HOLD")
    require(Path(DATA).is_dir() and Path(CONF).is_file(), "CLUSTER_PATH_HOLD")
    require(not run("PORT_CHECK", ["ss", "-H", "-ltn", "sport", "=", ":" + PORT]),
            "PORT_OCCUPIED")
    for key, expected in (("listen_addresses", "127.0.0.1"), ("port", PORT)):
        value = run("CONFIG_" + key.upper(), ["runuser", "-u", "postgres", "--",
            "/usr/lib/postgresql/17/bin/postgres", "-D", DATA, "-c", "config_file=" + CONF,
            "-C", key])
        require(value == expected, "CONFIG_" + key.upper() + "_HOLD")
    report("DEDICATED_CONFIG_PASS")
    attempted = False
    try:
        baseline()
        attempted = True
        run("CLUSTER_START", ["pg_ctlcluster", "17", CLUSTER, "start"], 90)
        report("CLUSTER_STARTED")
        rows = run("SOCKET_CHECK", ["ss", "-H", "-ltn", "sport", "=", ":" + PORT]).splitlines()
        require(len(rows) == 1 and rows[0].split()[3] == "127.0.0.1:" + PORT,
                "NON_LOOPBACK_LISTENER")
        report("LOOPBACK_PASS")

        def sql(code, query):
            return run(code, ["runuser", "-u", "postgres", "--", "psql", "-X", "-At",
                "-v", "ON_ERROR_STOP=1", "-h", "/var/run/postgresql", "-p", PORT,
                "-d", "postgres", "-c", query])

        require(sql("SQL_LISTENER", "SHOW listen_addresses") == "127.0.0.1",
                "SQL_LISTENER_MISMATCH")
        report("SQL_CONNECTION_PASS")
        require(sql("SQL_HBA", "SELECT count(*) FROM pg_hba_file_rules WHERE error IS NOT NULL OR auth_method NOT IN ('peer','scram-sha-256')") == "0",
                "AUTH_METHOD_HOLD")
        report("SQL_AUTH_PASS")
        require(sql("SQL_DATABASES", "SELECT count(*) FROM pg_database WHERE datname NOT IN ('postgres','template0','template1')") == "0",
                "UNEXPECTED_DATABASE")
        version = sql("SQL_VERSION", "SHOW server_version_num")
        require(re.fullmatch("17[0-9]{4}", version), "VERSION_UNKNOWN")
        report("POSTGRESQL_SERVER_VERSION_NUM=" + version)
        baseline()
    except Exception:
        if attempted:
            try:
                listing = run("RECOVERY_LIST", ["pg_lsclusters", "--no-header"]).splitlines()
                if len(listing) == 1 and listing[0].split()[:3] == ["17", CLUSTER, PORT] and listing[0].split()[3].startswith("online"):
                    run("RECOVERY_STOP", ["pg_ctlcluster", "17", CLUSTER, "stop"], 90)
                    report("NEW_CLUSTER_STOPPED")
            except Exception:
                report("STOP_STATE_UNKNOWN")
        raise
    report("PASS_NO_APP_DATABASE_OR_CREDENTIALS")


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
