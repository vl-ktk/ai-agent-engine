"""Resume the existing local Keycloak service, repairing only its file access.

The owner-approved service account already exists. No new accounts, database
roles, passwords, firewall or public endpoint changes. Preserve private modes
and original metadata; do not recreate the service or its database.
"""
import json
import os
from pathlib import Path
import re
import ssl
import stat
import subprocess
import time
import urllib.request

ROOT = Path("/opt/ae-keycloak/releases/26.8.2")
CONFIG = Path("/etc/ae-keycloak")
UNIT = Path("/etc/systemd/system/ae-keycloak.service")
SOURCE = Path(__file__).resolve().parents[2] / "infra/keycloak"
CORE = "/opt/ai-agent-engine/current"
LOCAL = "https://127.0.0.1:18443"
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C"}
UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")


def report(code):
    print("KEYCLOAK_LOCAL_RESUME " + code, flush=True)


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def run(code, args, timeout=30):
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=timeout, check=False, cwd="/", env=ENV)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(code + "_EXEC") from None
    need(p.returncode == 0, code + "_RC")
    return p.stdout.strip()


def baseline():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    need(os.geteuid() == 0 and re.fullmatch("[a-f0-9]{40}", expected)
         and os.readlink(CORE) == "releases/" + expected, "BASELINE_HOLD")
    for unit in UNITS:
        run("CORE_HEALTH", ["systemctl", "is-active", "--quiet", unit])


def classify_log(log):
    text = log.lower()
    patterns = {
        "CHDIR": ("step chdir", "changing to the requested working directory"),
        "EXEC_PERMISSION": ("step exec", "failed to locate executable"),
        "FILE_PERMISSION": ("permission denied", "accessdeniedexception"),
        "READ_ONLY_FS": ("read-only file system",),
        "BUILD_OPTION": ("build time options", "build-time options"),
        "DB_AUTH": ("password authentication failed",),
        "DB_CONNECTION": ("failed to obtain jdbc connection", "unable to obtain jdbc connection", "connection refused"),
        "TLS": ("failed to load certificate", "failed to load private key", "keystore"),
        "JAVA_MEMORY": ("outofmemoryerror", "oom-kill"),
        "UNKNOWN_OPTION": ("unknown option", "unmatched argument"),
        "SERVER_STARTED": ("keycloak 26.8.2", "listening on:"),
    }
    return sorted(k for k, needles in patterns.items() if any(n in text for n in needles))


def journal():
    try:
        log = run("JOURNAL", ["journalctl", "-u", "ae-keycloak.service", "-n", "200", "--no-pager", "-o", "cat"])
        report("JOURNAL_" + ("_".join(classify_log(log)) or "UNCLASSIFIED"))
    except RuntimeError:
        report("JOURNAL_UNAVAILABLE")


def metadata_plan(gid):
    # Scope strictly to files installed by this task. Do not grant access to db.env.
    paths = [ROOT.parent.parent, ROOT.parent, CONFIG]
    for base, dirs, files in os.walk(ROOT, followlinks=False):
        current = Path(base)
        if current == ROOT and "data" in dirs:
            dirs.remove("data")
        paths.append(current)
        paths.extend(current / n for n in dirs)
        paths.extend(current / n for n in files)
    paths += [CONFIG / "keycloak.conf", CONFIG / "localhost.crt", CONFIG / "localhost.key"]
    result = []
    for p in dict.fromkeys(paths):
        m = p.lstat()
        need(m.st_uid == 0 and (stat.S_ISDIR(m.st_mode) or
             (stat.S_ISREG(m.st_mode) and m.st_nlink == 1)), "FILE_LAYOUT_HOLD")
        old = stat.S_IMODE(m.st_mode)
        # Root retains ownership; service group receives only read/traverse.
        wanted = 0o050 if stat.S_ISDIR(m.st_mode) or old & 0o100 else 0o040
        mode = (old & ~0o020) | wanted
        if p == CONFIG or p == CONFIG / "localhost.key":
            mode &= ~0o007
        if (m.st_gid, old) != (gid, mode):
            result.append((p, m.st_gid, old, gid, mode))
    return result


def main():
    baseline()
    need(UNIT.is_file() and not UNIT.is_symlink()
         and UNIT.read_bytes() == (SOURCE / "ae-keycloak.service").read_bytes(), "UNIT_CHANGED")
    need((CONFIG / "keycloak.conf").read_bytes() ==
         (SOURCE / "local-keycloak.conf").read_bytes(), "CONFIG_CHANGED")
    import pwd
    import grp
    user = pwd.getpwnam("ae-keycloak")
    gid = grp.getgrnam("ae-keycloak").gr_gid
    need(user.pw_gid == gid, "USER_GROUP_HOLD")
    m = (CONFIG / "db.env").lstat()
    need(stat.S_ISREG(m.st_mode) and m.st_uid == 0 and m.st_nlink == 1
         and stat.S_IMODE(m.st_mode) == 0o600, "SECRET_METADATA_HOLD")
    data = (ROOT / "data").lstat()
    need(stat.S_ISDIR(data.st_mode) and data.st_uid == user.pw_uid
         and data.st_gid == gid and stat.S_IMODE(data.st_mode) == 0o700, "DATA_METADATA_HOLD")
    state = run("SERVICE_STATE", ["systemctl", "show", "-p", "ActiveState", "--value", "ae-keycloak.service"])
    need(state in ("inactive", "failed"), "SERVICE_NOT_STOPPED")
    need(not run("PORT", ["ss", "-H", "-ltn", "sport", "=", ":18443"]), "PORT_OCCUPIED")
    clusters = run("CLUSTERS", ["pg_lsclusters", "--no-header"]).splitlines()
    need(len(clusters) == 1 and clusters[0].split()[:4] ==
         ["17", "aekeycloak", "15432", "online"], "DB_HOLD")
    journal()
    plan = metadata_plan(gid)
    evidence = Path(os.environ["AE_EVIDENCE"])
    need(evidence.is_absolute() and evidence.is_dir() and evidence.stat().st_uid == 0, "EVIDENCE_HOLD")
    with (evidence / "keycloak-file-metadata-before.json").open("x") as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump([{"path": str(p), "gid": old_gid, "mode": old_mode}
                   for p, old_gid, old_mode, _, _ in plan], f)
        f.flush()
        os.fsync(f.fileno())
    for p, old_gid, old_mode, new_gid, new_mode in plan:
        m = p.lstat()
        need(m.st_uid == 0 and m.st_gid == old_gid
             and stat.S_IMODE(m.st_mode) == old_mode, "FILE_CHANGED")
        os.chown(p, 0, new_gid, follow_symlinks=False)
        os.chmod(p, new_mode)
    report("FILE_ACCESS_REPAIRED_COUNT=" + str(len(plan)))
    for p in (ROOT / "bin/kc.sh", ROOT / "lib", CONFIG / "keycloak.conf", CONFIG / "localhost.key"):
        run("SERVICE_READ", ["runuser", "-u", "ae-keycloak", "--", "test", "-r", str(p)])
    run("SERVICE_EXEC", ["runuser", "-u", "ae-keycloak", "--", "test", "-x", str(ROOT / "bin/kc.sh")])
    report("SERVICE_ACCOUNT_ACCESS_PASS")
    baseline()
    try:
        run("RESET_FAILED", ["systemctl", "reset-failed", "ae-keycloak.service"])
        run("START", ["systemctl", "start", "ae-keycloak.service"], 180)
        context = ssl.create_default_context(cafile=str(CONFIG / "localhost.crt"))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                             urllib.request.HTTPSHandler(context=context))
        deadline = time.monotonic() + 180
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
        rows = run("SOCKET", ["ss", "-H", "-ltn", "sport", "=", ":18443"]).splitlines()
        need(len(rows) == 1 and rows[0].split()[3] == "127.0.0.1:18443", "LISTENER_HOLD")
        run("ACTIVE", ["systemctl", "is-active", "--quiet", "ae-keycloak.service"])
        baseline()
        report("LOCAL_TLS_DISCOVERY_AND_DB_PASS")
    except Exception:
        journal()
        try:
            run("STOP", ["systemctl", "stop", "ae-keycloak.service"], 90)
        except Exception:
            report("STOP_STATE_UNKNOWN")
        raise
    report("PASS_LOCAL_ONLY")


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
