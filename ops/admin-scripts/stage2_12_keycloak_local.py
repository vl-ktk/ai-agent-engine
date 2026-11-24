"""Provision the dedicated local Keycloak service after explicit owner approval.

New local role/secret and database only; do not touch any existing credential,
database or public ingress. No bootstrap admin or real OAuth profiles yet.
A partial failure leaves new state for review; never deletes data automatically.
"""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import time
import urllib.request
import ssl

CORE = "/opt/ai-agent-engine/current"
ROOT = Path("/opt/ae-keycloak/releases/26.8.2")
CONFIG = Path("/etc/ae-keycloak")
UNIT = Path("/etc/systemd/system/ae-keycloak.service")
SOURCE = Path(__file__).resolve().parents[2] / "infra" / "keycloak"
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"}
CORE_UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")
LOCAL = "https://127.0.0.1:18443"


def report(code):
    print("KEYCLOAK_LOCAL " + code, flush=True)


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def run(code, args, *, data=None, timeout=30, env=None):
    try:
        p = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, timeout=timeout, check=False, cwd="/", env=env or ENV)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(code + "_EXEC") from None
    need(p.returncode == 0, code + "_RC")
    return p.stdout.strip()


def baseline():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    need(os.geteuid() == 0 and re.fullmatch("[a-f0-9]{40}", expected)
         and os.readlink(CORE) == "releases/" + expected, "BASELINE_HOLD")
    for unit in CORE_UNITS:
        run("CORE_HEALTH", ["systemctl", "is-active", "--quiet", unit])
    need((ROOT / "bin/kc.sh").is_file(), "KEYCLOAK_MISSING")


def sql(code, query):
    return run(code, ["runuser", "-u", "postgres", "--", "psql", "-X", "-At",
                     "-v", "ON_ERROR_STOP=1", "-h", "/var/run/postgresql", "-p", "15432",
                     "-d", "postgres"], data=query + "\n")


def write_new(path, content, mode):
    with path.open("x") as f:
        os.fchmod(f.fileno(), mode)
        f.write(content)
        f.flush()
        os.fsync(f.fileno())


def database_password():
    # Fixed ASCII alphabet; safe in SQL literal and systemd EnvironmentFile.
    return secrets.token_hex(32)


def main():
    baseline()
    clusters = run("CLUSTERS", ["pg_lsclusters", "--no-header"]).splitlines()
    need(len(clusters) == 1 and clusters[0].split()[:4] ==
         ["17", "aekeycloak", "15432", "online"], "DEDICATED_DB_HOLD")
    need(sql("DB_LISTENER", "SHOW listen_addresses;") == "127.0.0.1", "DB_LISTENER_HOLD")
    need(sql("DB_EMPTY", "SELECT count(*) FROM pg_database WHERE datname NOT IN ('postgres','template0','template1');") == "0", "DB_NOT_EMPTY")
    need(sql("ROLE_ABSENT", "SELECT count(*) FROM pg_roles WHERE rolname='aekeycloak';") == "0", "ROLE_EXISTS")
    need(not any(os.path.lexists(x) for x in (CONFIG, UNIT)), "TARGET_EXISTS")
    need(not run("PORT", ["ss", "-H", "-ltn", "sport", "=", ":18443"]), "PORT_OCCUPIED")
    import pwd
    import grp
    try:
        pwd.getpwnam("ae-keycloak")
    except KeyError:
        pass
    else:
        raise RuntimeError("OS_USER_EXISTS")
    try:
        grp.getgrnam("ae-keycloak")
    except KeyError:
        pass
    else:
        raise RuntimeError("OS_GROUP_EXISTS")
    need(not (ROOT / "data").exists() or
         ((ROOT / "data").is_dir() and not any((ROOT / "data").iterdir())), "DATA_PATH_OCCUPIED")
    conf = (SOURCE / "local-keycloak.conf").read_text()
    unit = (SOURCE / "ae-keycloak.service").read_text()
    baseline()
    # Build before creating credentials; do not use start-dev.
    run("BUILD", [str(ROOT / "bin/kc.sh"), "build", "--db=postgres",
                  "--features=resource-indicators"], timeout=180)
    report("BUILD_PASS")
    run("OS_USER", ["useradd", "--system", "--user-group", "--no-create-home",
                    "--home-dir", "/nonexistent", "--shell", "/usr/sbin/nologin", "ae-keycloak"])
    uid = pwd.getpwnam("ae-keycloak").pw_uid
    gid = grp.getgrnam("ae-keycloak").gr_gid
    CONFIG.mkdir(mode=0o750)
    os.chown(CONFIG, 0, gid)
    write_new(CONFIG / "keycloak.conf", conf, 0o640)
    os.chown(CONFIG / "keycloak.conf", 0, gid)
    password = database_password()
    write_new(CONFIG / "db.env", "KC_DB_PASSWORD=" + password + "\n", 0o600)
    # Only the fresh role receives rights in its new database, no superuser.
    sql("ROLE_CREATE", "SET password_encryption='scram-sha-256'; CREATE ROLE aekeycloak LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD '" + password + "';")
    sql("DATABASE_CREATE", "CREATE DATABASE aekeycloak OWNER aekeycloak;")
    sql("DB_PRIVILEGES", "REVOKE ALL ON DATABASE aekeycloak FROM PUBLIC;")
    del password
    report("DEDICATED_DB_CREATED")
    run("LOCAL_CERT", ["openssl", "req", "-x509", "-newkey", "rsa:3072",
         "-nodes", "-days", "30", "-subj", "/CN=127.0.0.1",
         "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", str(CONFIG / "localhost.key"),
         "-out", str(CONFIG / "localhost.crt")], timeout=30)
    os.chown(CONFIG / "localhost.key", 0, gid)
    os.chmod(CONFIG / "localhost.key", 0o640)
    os.chmod(CONFIG / "localhost.crt", 0o644)
    (ROOT / "data").mkdir(exist_ok=True)
    os.chown(ROOT / "data", uid, gid)
    os.chmod(ROOT / "data", 0o700)
    write_new(UNIT, unit, 0o644)
    run("SYSTEMD_RELOAD", ["systemctl", "daemon-reload"])
    try:
        baseline()
        run("SERVICE_START", ["systemctl", "start", "ae-keycloak.service"], timeout=180)
        context = ssl.create_default_context(cafile=str(CONFIG / "localhost.crt"))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                             urllib.request.HTTPSHandler(context=context))
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            try:
                with opener.open(LOCAL + "/realms/master/.well-known/openid-configuration", timeout=5) as resp:
                    doc = json.loads(resp.read(65536))
                if doc.get("issuer") == LOCAL + "/realms/master":
                    break
            except (OSError, ValueError):
                pass
            time.sleep(2)
        else:
            raise RuntimeError("DISCOVERY_TIMEOUT")
        listeners = run("SOCKET", ["ss", "-H", "-ltn", "sport", "=", ":18443"]).splitlines()
        need(len(listeners) == 1 and listeners[0].split()[3] == "127.0.0.1:18443", "LISTENER_HOLD")
        run("SERVICE_ACTIVE", ["systemctl", "is-active", "--quiet", "ae-keycloak.service"])
        baseline()
        report("LOCAL_TLS_DISCOVERY_AND_DB_PASS")
    except Exception:
        try:
            run("SERVICE_STOP", ["systemctl", "stop", "ae-keycloak.service"], timeout=90)
        except Exception:
            report("STOP_STATE_UNKNOWN")
        raise
    # Do not enable on boot until reviewed acceptance and public integration.
    report("PASS_LOCAL_ONLY_NO_ADMIN_OR_PUBLIC_INGRESS")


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
