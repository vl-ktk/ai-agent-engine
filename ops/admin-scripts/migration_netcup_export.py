"""Stage the Netcup -> Oracle migration package on Netcup (owner-admin channel).

Read-only against live data except for one normal, scheduled-style backup
snapshot creation and one new private transfer keypair. It never deletes,
never stops a service, never restarts a controller and never publishes
anything to GitHub. The package stays on the Netcup host until the separate
transfer script moves it to Oracle.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile


ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine")
BACKUP_ROOT = Path("/var/backups/ai-agent-engine")
SECRETS = Path("/etc/ai-agent-engine/secrets")
ETC = Path("/etc/ai-agent-engine")
UNIT_DIR = Path("/etc/systemd/system")
PROFILE = ROOT / "owner-web18-chromium-2"
WORK = Path("/root/ae-migration")
PACKAGE = WORK / "netcup-to-oracle.tar.gz"
TRANSFER_KEY = WORK / "transfer_ed25519"
TRANSFER_KEY_PUB = WORK / "transfer_ed25519.pub"

# Everything that the standard backup does not cover but the runtime needs.
# The state list is derived from the live host: every directory under
# /var/lib/ai-agent-engine except the three the standard snapshot already
# contains, plus the private configuration tree, the separate runtime state
# trees of the vault and diagnostics, the portable (pure Python) release code
# and the live browser profile.
SNAPSHOT_COVERED = ("projects", "workspaces", "artifacts")
FIXED_EXTRA_PATHS = (
    "/etc/ai-agent-engine",
    "/var/lib/ai-agent-engine-diagnostics",
    "/var/lib/ai-agent-engine-vault",
    "/opt/ai-agent-engine/owner-web18-chromium-2",
    "/opt/ai-agent-engine/diagnostic-7-7-v2",
    "/opt/ai-agent-engine-vault",
    "/usr/local/lib/ai-agent-engine-web18-boot",
)
# Architecture-specific payloads are rebuilt on the target, never copied:
# the addon venv, the playwright web runtimes and the Chromium binary.
LIBEXEC_FILES = ("ae-backup.py", "ae-diagnostic-backup.py", "ae-release")


def extra_paths():
    """Exact list of out-of-backup paths that the target must receive.

    Only the listed, portable paths are taken. The addon release directory,
    the playwright runtimes and the Chromium package are rebuilt on the
    target architecture instead of being copied.
    """
    paths = list(FIXED_EXTRA_PATHS)
    try:
        names = sorted(os.listdir(STATE))
    except OSError:
        names = []
    for name in names:
        if name in SNAPSHOT_COVERED or name.startswith("."):
            continue
        candidate = STATE / name
        if candidate.is_dir() and not candidate.is_symlink():
            paths.append(str(candidate))
    return paths


def run(argv, timeout=600, env=None):
    result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                            text=True, timeout=timeout, check=False, env=env)
    if result.returncode:
        raise RuntimeError("COMMAND_FAILED " + " ".join(argv[:3]))
    return result.stdout


def digest(path):
    """SHA-256 of one regular file."""
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def load_inventory():
    path = Path("ops/admin-scripts/migration_netcup_inventory.py")
    spec = importlib.util.spec_from_file_location("ae_inventory", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def newest_snapshot():
    names = sorted(name for name in os.listdir(BACKUP_ROOT)
                   if re.fullmatch(r"20\d{6}T\d{6}\.\d{6}Z-[0-9a-f]{8}", name))
    if not names:
        raise RuntimeError("NO_SNAPSHOT")
    return BACKUP_ROOT / names[-1]


def verify_snapshot(path):
    """Independent structural verification before the package is built.

    Uses the real manifest layout of ai_agent_engine/local_backup.py:
    version, snapshot, db_sha256, archive_sha256, db_bytes, archive_bytes.
    """
    manifest = path / "manifest.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise RuntimeError("SNAPSHOT_MANIFEST_MISSING")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if data.get("version") != 1 or data.get("snapshot") != path.name:
        raise RuntimeError("SNAPSHOT_MANIFEST_MISMATCH")
    pairs = (("engine.sqlite3", "db_sha256", "db_bytes"),
             ("files.tar.gz", "archive_sha256", "archive_bytes"))
    for name, digest_key, size_key in pairs:
        target = path / name
        if target.is_symlink() or not target.is_file():
            raise RuntimeError("SNAPSHOT_FILE_MISSING")
        if data.get(digest_key) != digest(target):
            raise RuntimeError("SNAPSHOT_DIGEST_MISMATCH")
        if data.get(size_key) != target.stat().st_size:
            raise RuntimeError("SNAPSHOT_SIZE_MISMATCH")
    with tarfile.open(path / "files.tar.gz", "r:gz") as archive:
        members = archive.getmembers()
        for member in members:
            name = member.name
            if name.startswith("/") or ".." in Path(name).parts:
                raise RuntimeError("SNAPSHOT_ARCHIVE_UNSAFE_PATH")
            if member.issym() or member.islnk() or member.isdev():
                raise RuntimeError("SNAPSHOT_ARCHIVE_UNSAFE_MEMBER")
    return {"snapshot": path.name, "file_count": data.get("file_count"),
            "created_at": data.get("created_at"),
            "db_sha256": data.get("db_sha256"),
            "archive_sha256": data.get("archive_sha256")}


def collect_units():
    # Engine units are "ae-*.service|timer"; the WEB-18 GUI family uses the
    # "aeweb18-*.service" prefix. Both belong to the runtime configuration.
    names = sorted(name for name in os.listdir(UNIT_DIR)
                   if name.startswith("ae") and name.endswith((".service", ".timer", ".socket")))
    return [str(UNIT_DIR / name) for name in names]


def collect_unit_dropins():
    """Unit drop-in directories ("*.service.d") carry live host overrides."""
    names = sorted(name for name in os.listdir(UNIT_DIR)
                   if name.startswith("ae") and name.endswith(".d")
                   and os.path.isdir(UNIT_DIR / name)
                   and not os.path.islink(UNIT_DIR / name))
    return [str(UNIT_DIR / name) for name in names]


def build_package():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(mode=0o700)
    snapshot = newest_snapshot()
    staging = WORK / "stage"
    staging.mkdir(mode=0o700)
    entries = []

    # 1. standard backup snapshot, copied verbatim
    target = staging / "snapshot" / snapshot.name
    target.mkdir(parents=True)
    for name in ("engine.sqlite3", "files.tar.gz", "manifest.json"):
        source = snapshot / name
        shutil.copy2(source, target / name)
        entries.append("snapshot/" + snapshot.name + "/" + name)

    # 2. everything outside the standard backup
    for path in extra_paths():
        source = Path(path)
        if not source.exists():
            continue
        relative = Path(*source.parts[1:])
        destination = staging / "extra" / relative
        if source.is_dir():
            shutil.copytree(source, destination, symlinks=True)
            for item in sorted(destination.rglob("*")):
                if item.is_file() and not item.is_symlink():
                    entries.append("extra/" + str(item.relative_to(staging)))
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            entries.append("extra/" + str(relative))

    # 3. systemd units as they are installed on the host, drop-ins included
    unit_dir = staging / "units"
    unit_dir.mkdir()
    for path in collect_units():
        shutil.copy2(path, unit_dir / Path(path).name)
        entries.append("units/" + Path(path).name)
    for path in collect_unit_dropins():
        destination = unit_dir / Path(path).name
        shutil.copytree(path, destination, symlinks=True)
        for item in sorted(destination.rglob("*")):
            if item.is_file() and not item.is_symlink():
                entries.append("units/" + str(item.relative_to(staging)))

    # 4. standalone root-owned code actually installed on the host
    for name in LIBEXEC_FILES:
        source = Path("/usr/local/libexec") / name
        if not source.exists():
            continue
        destination = staging / "libexec" / name
        if source.is_dir():
            shutil.copytree(source, destination, symlinks=True)
            for item in sorted(destination.rglob("*")):
                if item.is_file() and not item.is_symlink():
                    entries.append("libexec/" + str(item.relative_to(staging)))
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            entries.append("libexec/" + name)

    with tarfile.open(PACKAGE, "w:gz") as archive:
        for item in sorted(staging.rglob("*")):
            archive.add(item, arcname=str(item.relative_to(staging)), recursive=False)
    return snapshot, entries


def make_transfer_key():
    if TRANSFER_KEY.exists():
        TRANSFER_KEY.unlink()
    run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C", "ae-migration-transfer",
         "-f", str(TRANSFER_KEY)], timeout=60)
    os.chmod(TRANSFER_KEY, 0o600)
    return TRANSFER_KEY_PUB.read_text(encoding="utf-8").strip()


def main():
    if os.geteuid() != 0:
        raise SystemExit("OWNER_ADMIN_REQUEST_REQUIRED")
    expected = os.environ.get("AE_EXPECTED_CURRENT", "")
    if not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise SystemExit("OWNER_ADMIN_REQUEST_REQUIRED")
    if os.readlink(ROOT / "current") != "releases/" + expected:
        raise SystemExit("CORE_CHANGED_HOLD")

    inventory = load_inventory()
    document = inventory.collect()

    # One normal local snapshot through the installed backup code.
    run(["runuser", "-u", "ae-runtime", "--", "/usr/bin/python3",
         "/usr/local/libexec/ae-backup.py", "create"], timeout=900)
    run(["runuser", "-u", "ae-runtime", "--", "/usr/bin/python3",
         "/usr/local/libexec/ae-backup.py", "verify"], timeout=600)
    snapshot = newest_snapshot()
    verification = verify_snapshot(snapshot)

    snapshot, entries = build_package()
    digest = hashlib.sha256()
    with PACKAGE.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    public_key = make_transfer_key()

    report = {
        "package": str(PACKAGE),
        "package_bytes": PACKAGE.stat().st_size,
        "package_sha256": digest.hexdigest(),
        "entries": len(entries),
        "entry_names": sorted(entries)[:400],
        "snapshot": verification,
        "transfer_public_key": public_key,
        "inventory": document,
    }
    print("MIGRATION_PACKAGE " + json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
