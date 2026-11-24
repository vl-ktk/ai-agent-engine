"""Stage the tested Keycloak release only; no daemon, accounts or ingress.
Install a patched Debian Java 21 package only if apt proposes no removals/upgrades.
All existing AI Agent Engine services and data remain untouched.
"""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

VERSION = "26.8.2"
DIGEST = "dd124787283918bc597628887168333465ee2a811a389e0003569e52be7e487f"
MIN_JAVA = "21.0.13.1+2-1~deb13u1"
PACKAGE = "openjdk-21-jre-headless"
ROOT = Path("/opt/ae-keycloak")
CURRENT = Path("/opt/ai-agent-engine/current")
UNITS = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer")
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "LC_ALL": "C",
       "DEBIAN_FRONTEND": "noninteractive"}


def run(args, timeout=30):
    p = subprocess.run(args, env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, text=True, timeout=timeout, check=False)
    if p.returncode:
        raise RuntimeError("COMMAND_FAILED")
    return p.stdout


def baseline():
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch("[a-f0-9]{40}", expected)
            or os.readlink(CURRENT) != "releases/" + expected):
        raise RuntimeError("BASELINE_CHANGED")
    for unit in UNITS:
        run(["systemctl", "is-active", "--quiet", unit])


def require_patched(version):
    run(["dpkg", "--compare-versions", version, "ge", MIN_JAVA])


def install_java():
    run(["apt-get", "update"], 180)
    policy = run(["apt-cache", "policy", PACKAGE])
    match = re.search(r"^\s*Candidate: (\S+)$", policy, re.M)
    if not match or match[1] == "(none)":
        raise RuntimeError("JAVA_CANDIDATE_MISSING")
    version = match[1]
    require_patched(version)
    args = ["apt-get", "--no-install-recommends", "--no-remove", "install", PACKAGE + "=" + version]
    plan = run(["apt-get", "-s", *args[1:]], 60)
    if any(line.startswith(("Remv ", "Purg ")) or
           (line.startswith("Inst ") and "[" in line.split("(", 1)[0])
           for line in plan.splitlines()):
        raise RuntimeError("APT_EXISTING_PACKAGE_CHANGE_HOLD")
    baseline()
    run([args[0], "-y", *args[1:]], 240)
    installed = run(["dpkg-query", "-W", "-f=${Version}", PACKAGE]).strip()
    require_patched(installed)
    if not re.fullmatch(r"[0-9A-Za-z.+:~\-]+", installed):
        raise RuntimeError("JAVA_VERSION_UNKNOWN")
    print("KEYCLOAK_STAGE JAVA_PATCHED=" + installed, flush=True)
    return installed


def main():
    baseline()
    if any(os.path.lexists(p) for p in (ROOT, Path("/etc/ae-keycloak"),
            Path("/var/lib/ae-keycloak"), Path("/etc/systemd/system/ae-keycloak.service"))):
        raise RuntimeError("EXISTING_KEYCLOAK_HOLD")
    if shutil.disk_usage("/opt").free < 3 * 1024**3:
        raise RuntimeError("DISK_HOLD")
    with tempfile.TemporaryDirectory(prefix="ae-keycloak-stage-", dir="/opt") as folder:
        work = Path(folder)
        archive = work / "keycloak.tar.gz"
        url = "https://github.com/keycloak/keycloak/releases/download/" + VERSION + "/keycloak-" + VERSION + ".tar.gz"
        run(["curl", "--proto", "=https", "--tlsv1.2", "--fail", "--silent",
             "--show-error", "--location", "--max-time", "120", "-o", str(archive), url], 135)
        with archive.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != DIGEST:
                raise RuntimeError("ARCHIVE_DIGEST_HOLD")
        print("KEYCLOAK_STAGE ARCHIVE_VERIFIED", flush=True)
        prefix = "keycloak-" + VERSION
        with tarfile.open(archive, "r:gz") as tar:
            members = tar.getmembers()
            if any(Path(m.name).parts[:1] != (prefix,) or ".." in Path(m.name).parts
                   or not (m.isdir() or m.isfile()) for m in members):
                raise RuntimeError("ARCHIVE_LAYOUT_HOLD")
            tar.extractall(work, members=members, filter="data")
        release = work / prefix
        if not (release / "bin/kc.sh").is_file():
            raise RuntimeError("RELEASE_LAYOUT_HOLD")
        install_java()
        baseline()
        if os.path.lexists(ROOT):
            raise RuntimeError("TARGET_CHANGED")
        # Atomic publication of new files only; no running service or symlink switch.
        staged = work / "stage"
        (staged / "releases").mkdir(parents=True, mode=0o755)
        release.rename(staged / "releases" / VERSION)
        staged.rename(ROOT)
    baseline()
    print("KEYCLOAK_STAGE STAGED=" + VERSION, flush=True)
    print("KEYCLOAK_STAGE PASS_NO_DAEMON_OR_INGRESS", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("KEYCLOAK_STAGE HOLD_CHECK_PRIVATE_JOB_STATE", flush=True)
        raise SystemExit(1) from None
