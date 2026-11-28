#!/usr/bin/env python3
"""Receive and validate the Netcup -> Oracle migration package on Oracle.

Run as root on the Oracle host. It never touches the source host, never
publishes anything, and refuses to write into a non-empty live runtime root.
Order follows infra/backup/DISASTER_RECOVERY.md section 4: verify, isolated
rehearsal in a fresh empty path, then the controlled data switch.
"""
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile


WORK = Path("/var/tmp/ae-migration")
STAGE = WORK / "stage"
REHEARSAL = WORK / "rehearsal"
PACKAGE = Path("/home/opc/incoming/netcup-to-oracle.tar.gz")
RELEASE_ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine")
BACKUP_ROOT = Path("/var/backups/ai-agent-engine")
PROFILE = RELEASE_ROOT / "owner-web18-chromium-2"
UNIT_DIR = Path("/etc/systemd/system")
RUNTIME = "ae-runtime"
SNAPSHOT_FILES = ("engine.sqlite3", "files.tar.gz", "manifest.json")


def run(argv, timeout=600):
    result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                            text=True, timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError("COMMAND_FAILED " + Path(argv[0]).name)
    return result.stdout


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_members(archive):
    for member in archive.getmembers():
        name = member.name
        if name.startswith("/") or ".." in Path(name).parts:
            raise RuntimeError("UNSAFE_ARCHIVE_PATH")
        if member.issym() or member.islnk() or member.isdev() or member.isfifo():
            raise RuntimeError("UNSAFE_ARCHIVE_MEMBER")
        if not (member.isfile() or member.isdir()):
            raise RuntimeError("UNEXPECTED_ARCHIVE_MEMBER")


def unpack_package():
    if not PACKAGE.is_file():
        raise RuntimeError("PACKAGE_MISSING")
    if WORK.exists():
        shutil.rmtree(WORK)
    STAGE.mkdir(mode=0o700)
    with tarfile.open(PACKAGE, "r:gz") as archive:
        safe_members(archive)
        archive.extractall(STAGE, filter="data")
    for item in STAGE.rglob("*"):
        if item.is_symlink():
            item.unlink()
    return sha256(PACKAGE)


def snapshot_dir():
    root = STAGE / "snapshot"
    if not root.is_dir():
        raise RuntimeError("SNAPSHOT_MISSING")
    candidates = [path for path in root.iterdir() if path.is_dir()]
    if len(candidates) != 1:
        raise RuntimeError("SNAPSHOT_AMBIGUOUS")
    return candidates[0]


def verify_snapshot(path):
    for name in SNAPSHOT_FILES:
        target = path / name
        if target.is_symlink() or not target.is_file():
            raise RuntimeError("SNAPSHOT_FILE_MISSING")
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    for name in ("engine.sqlite3", "files.tar.gz"):
        entry = manifest.get(name)
        if isinstance(entry, dict) and entry.get("sha256"):
            if sha256(path / name) != entry["sha256"]:
                raise RuntimeError("SNAPSHOT_DIGEST_MISMATCH")
    with tarfile.open(path / "files.tar.gz", "r:gz") as archive:
        safe_members(archive)
        names = archive.getnames()
    for name in names:
        top = Path(name).parts[0] if Path(name).parts else ""
        if top not in ("projects", "workspaces", "artifacts"):
            raise RuntimeError("SNAPSHOT_ARCHIVE_UNEXPECTED_ROOT")
    connection = sqlite3.connect(f"file:{(path / 'engine.sqlite3')}?mode=ro", uri=True)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        version = connection.execute("PRAGMA user_version").fetchone()[0]
    finally:
        connection.close()
    if integrity != "ok":
        raise RuntimeError("SQLITE_INTEGRITY_FAILED")
    return {"integrity": integrity, "user_version": version,
            "archive_entries": len(names), "manifest": manifest}


def rehearsal(path):
    """Isolated dry run in a fresh empty path, exactly as in DISASTER_RECOVERY 4.4."""
    if REHEARSAL.exists():
        shutil.rmtree(REHEARSAL)
    REHEARSAL.mkdir(mode=0o700)
    shutil.copy2(path / "engine.sqlite3", REHEARSAL / "engine.sqlite3")
    run(["tar", "-xzf", str(path / "files.tar.gz"), "-C", str(REHEARSAL), "--no-same-owner"])
    run(["cmp", str(path / "engine.sqlite3"), str(REHEARSAL / "engine.sqlite3")])
    run(["tar", "-dzf", str(path / "files.tar.gz"), "-C", str(REHEARSAL)])
    connection = sqlite3.connect(f"file:{REHEARSAL / 'engine.sqlite3'}?mode=ro", uri=True)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        version = connection.execute("PRAGMA user_version").fetchone()[0]
    finally:
        connection.close()
    if integrity != "ok":
        raise RuntimeError("REHEARSAL_SQLITE_INTEGRITY_FAILED")
    return {"rehearsal": str(REHEARSAL), "integrity": integrity, "user_version": version}


def publish_snapshot(path):
    destination = BACKUP_ROOT / path.name
    if destination.exists():
        raise RuntimeError("SNAPSHOT_PATH_OCCUPIED")
    shutil.copytree(path, destination)
    owner = pwd.getpwnam(RUNTIME)
    os.chown(destination, owner.pw_uid, owner.pw_gid)
    os.chmod(destination, 0o700)
    for item in destination.iterdir():
        os.chown(item, owner.pw_uid, owner.pw_gid)
        os.chmod(item, 0o600)


def install_extras():
    owner = pwd.getpwnam(RUNTIME)
    installed = []
    extra = STAGE / "extra"

    # /etc/ai-agent-engine (configuration and secrets) stays root-owned and private.
    source_etc = extra / "etc" / "ai-agent-engine"
    if source_etc.is_dir():
        destination = Path("/etc/ai-agent-engine")
        destination.mkdir(parents=True, exist_ok=True)
        os.chmod(destination, 0o700)
        for item in source_etc.rglob("*"):
            target = destination / item.relative_to(source_etc)
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                os.chmod(target, 0o700)
            elif item.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
                os.chown(target, 0, 0)
                os.chmod(target, 0o600 if "secrets" in target.parts else 0o640)
                installed.append(str(target))

    # Runtime state of the WEB-18 addon stays private to ae-runtime.
    source_state = extra / "var" / "lib" / "ai-agent-engine" / "web18-mcp"
    if source_state.is_dir():
        destination = STATE / "web18-mcp"
        destination.mkdir(parents=True, exist_ok=True)
        for item in source_state.rglob("*"):
            target = destination / item.relative_to(source_state)
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                os.chown(target, owner.pw_uid, owner.pw_gid)
                os.chmod(target, 0o700)
            elif item.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
                os.chown(target, owner.pw_uid, owner.pw_gid)
                os.chmod(target, 0o600)
                installed.append(str(target))
        os.chown(destination, owner.pw_uid, owner.pw_gid)
        os.chmod(destination, 0o700)

    # Browser profile: owner-private, same path as on Netcup.
    source_profile = extra / "opt" / "ai-agent-engine" / "owner-web18-chromium-2"
    if source_profile.is_dir():
        PROFILE.mkdir(parents=True, exist_ok=True)
        for item in source_profile.rglob("*"):
            target = PROFILE / item.relative_to(source_profile)
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                os.chown(target, owner.pw_uid, owner.pw_gid)
                os.chmod(target, 0o700)
            elif item.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)
                os.chown(target, owner.pw_uid, owner.pw_gid)
                os.chmod(target, 0o600)
                installed.append(str(target))
        os.chown(PROFILE, owner.pw_uid, owner.pw_gid)
        os.chmod(PROFILE, 0o700)

    # systemd units and the standalone backup code.
    units = STAGE / "units"
    if units.is_dir():
        for item in units.iterdir():
            if item.is_file():
                target = UNIT_DIR / item.name
                shutil.copy2(item, target)
                os.chown(target, 0, 0)
                os.chmod(target, 0o644)
                installed.append(str(target))
    backup_code = STAGE / "ae-backup.py"
    if backup_code.is_file():
        target = Path("/usr/local/libexec/ae-backup.py")
        shutil.copy2(backup_code, target)
        os.chown(target, 0, 0)
        os.chmod(target, 0o755)
        installed.append(str(target))
    return installed


def switch_data(path):
    """Controlled data switch into the empty live runtime root (DISASTER_RECOVERY 4.5)."""
    owner = pwd.getpwnam(RUNTIME)
    for name in ("projects", "workspaces", "artifacts"):
        destination = STATE / name
        if destination.exists() and any(destination.iterdir()):
            raise RuntimeError("LIVE_DATA_NOT_EMPTY")
    with tarfile.open(path / "files.tar.gz", "r:gz") as archive:
        archive.extractall(STATE, filter="data")
    shutil.copy2(path / "engine.sqlite3", STATE / "projects" / "engine.sqlite3")
    for name in ("projects", "workspaces", "artifacts"):
        directory = STATE / name
        directory.mkdir(parents=True, exist_ok=True)
        os.chown(directory, owner.pw_uid, owner.pw_gid)
        os.chmod(directory, 0o700)
        for item in directory.rglob("*"):
            if item.is_dir():
                os.chown(item, owner.pw_uid, owner.pw_gid)
                os.chmod(item, 0o700)
            elif item.is_file():
                os.chown(item, owner.pw_uid, owner.pw_gid)
                os.chmod(item, 0o600)
    database = STATE / "projects" / "engine.sqlite3"
    os.chown(database, owner.pw_uid, owner.pw_gid)
    os.chmod(database, 0o600)
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        connection.close()
    if integrity != "ok":
        raise RuntimeError("LIVE_SQLITE_INTEGRITY_FAILED")
    return {"live_integrity": integrity, "live_database": str(database)}


def main():
    if os.geteuid() != 0:
        raise SystemExit("ROOT_REQUIRED")
    report = {}
    report["package_sha256"] = unpack_package()
    path = snapshot_dir()
    report["snapshot"] = verify_snapshot(path)
    report["rehearsal"] = rehearsal(path)
    report["installed"] = install_extras()
    report["published_snapshot"] = publish_snapshot(path)
    report["data_switch"] = switch_data(path)
    run(["systemctl", "daemon-reload"])
    print("MIGRATION_RESTORE " + json.dumps(report, sort_keys=True, default=str), flush=True)


if __name__ == "__main__":
    main()
