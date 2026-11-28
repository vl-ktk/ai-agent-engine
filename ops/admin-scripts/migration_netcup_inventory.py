"""Read-only live inventory of Netcup for the Oracle migration.

Runs only through the existing owner-admin channel. It changes nothing:
no writes, no service control, no database opens, no secret content export.
Only metadata (paths, sizes, modes, owners, digests, versions) is printed.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess


RELEASE_ROOT = Path("/opt/ai-agent-engine")
STATE_ROOT = Path("/var/lib/ai-agent-engine")
BACKUP_ROOT = Path("/var/backups/ai-agent-engine")
SECRETS_ROOT = Path("/etc/ai-agent-engine/secrets")
CORE_LINK = RELEASE_ROOT / "current"
ADDON_LINK = RELEASE_ROOT / "web18-mcp" / "current"
UNIT_DIR = Path("/etc/systemd/system")


def run(argv, timeout=30):
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout


def digest(path):
    try:
        info = path.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def describe(path):
    """Metadata only: never file content."""
    try:
        info = path.lstat()
    except OSError as exc:
        return {"path": str(path), "error": type(exc).__name__}
    entry = {"path": str(path), "mode": oct(stat.S_IMODE(info.st_mode)),
             "uid": info.st_uid, "gid": info.st_gid, "size": info.st_size,
             "mtime": int(info.st_mtime)}
    if stat.S_ISLNK(info.st_mode):
        entry["kind"] = "symlink"
        try:
            entry["target"] = os.readlink(path)
        except OSError:
            entry["target"] = None
    elif stat.S_ISDIR(info.st_mode):
        entry["kind"] = "directory"
    elif stat.S_ISREG(info.st_mode):
        entry["kind"] = "file"
        entry["sha256"] = digest(path)
    else:
        entry["kind"] = "special"
    return entry


def listdir(path, limit=400):
    try:
        names = sorted(os.listdir(path))
    except OSError as exc:
        return {"path": str(path), "error": type(exc).__name__, "entries": []}
    entries = []
    for name in names[:limit]:
        entries.append(describe(path / name))
    return {"path": str(path), "entries": entries, "total": len(names),
            "truncated": len(names) > limit}


def user_record(name):
    try:
        import pwd
        account = pwd.getpwnam(name)
    except (ImportError, KeyError):
        return None
    return {"name": name, "uid": account.pw_uid, "gid": account.pw_gid,
            "home": account.pw_dir, "shell": account.pw_shell,
            "groups": sorted(os.getgrouplist(name, account.pw_gid))}


def release_link(link):
    try:
        target = os.readlink(link)
    except OSError:
        return None
    match = re.fullmatch(r"releases/([0-9a-f]{40})", target)
    return {"link": str(link), "target": target,
            "sha": match.group(1) if match else None}


def venv_packages(venv):
    if not venv:
        return None
    freeze = run([str(Path(venv) / "bin" / "python"), "-m", "pip", "freeze"], timeout=120)
    if freeze is None:
        return None
    packages = []
    for line in freeze.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        packages.append(line[:120])
    version = run([str(Path(venv) / "bin" / "python"), "-V"], timeout=30)
    return {"python": (version or "").strip(), "packages": sorted(packages)[:200]}


def unit_records():
    records = []
    try:
        names = sorted(name for name in os.listdir(UNIT_DIR)
                       if name.startswith("ae") and name.endswith((".service", ".timer", ".socket")))
    except OSError:
        return records
    for name in names:
        path = UNIT_DIR / name
        record = describe(path)
        text = ""
        try:
            raw = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            raw = ""
        # Unit text is operational metadata; redact any inline secret-looking value.
        for line in raw.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if re.search(r"(?i)(password|secret|token|api[_-]?key)", stripped):
                key = stripped.split("=", 1)[0]
                text += key + "=<redacted>\n"
            else:
                text += stripped + "\n"
        record["content"] = text
        records.append(record)
    return records


def listening_ports():
    output = run(["ss", "-ltnH"], timeout=20) or ""
    ports = []
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < 4:
            continue
        ports.append(fields[3])
    return sorted(set(ports))


def firewall_summary():
    summary = {}
    ufw = run(["ufw", "status", "verbose"], timeout=20)
    if ufw is not None:
        summary["ufw"] = ufw.strip().splitlines()[:40]
    nft = run(["nft", "list", "ruleset"], timeout=25)
    if nft is not None:
        summary["nft_lines"] = len(nft.splitlines())
        summary["nft_input_accept"] = bool(re.search(r"hook input.*?policy accept", nft, re.S))
    iptables = run(["iptables", "-S"], timeout=20)
    if iptables is not None:
        summary["iptables_lines"] = len(iptables.splitlines())
    return summary


def snapshots():
    result = {"root": describe(BACKUP_ROOT), "list": []}
    try:
        names = sorted(os.listdir(BACKUP_ROOT))
    except OSError:
        return result
    for name in names:
        directory = BACKUP_ROOT / name
        entry = describe(directory)
        entry["files"] = []
        try:
            for inner in sorted(os.listdir(directory)):
                entry["files"].append(describe(directory / inner))
        except OSError:
            pass
        result["list"].append(entry)
    return result


def systemd_state():
    units = run(["systemctl", "list-units", "--all", "--no-pager", "--plain",
                 "--type=service", "--type=timer"], timeout=30) or ""
    interesting = []
    for line in units.splitlines():
        if "ae-" in line or "oci-" in line:
            interesting.append(line.strip()[:200])
    timers = run(["systemctl", "list-timers", "--all", "--no-pager"], timeout=30) or ""
    timer_lines = [line.strip()[:200] for line in timers.splitlines() if "ae-" in line]
    return {"units": interesting[:60], "timers": timer_lines[:20]}


def os_facts():
    facts = {}
    release = Path("/etc/os-release")
    if release.is_file():
        for line in release.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                facts[key.lower()] = value.strip().strip('"')
    facts["kernel"] = run(["uname", "-r"], timeout=15)
    facts["arch"] = run(["uname", "-m"], timeout=15)
    facts["hostname"] = run(["hostname"], timeout=15)
    facts["python3"] = run(["python3", "-V"], timeout=15)
    facts["date_utc"] = run(["date", "-u", "+%Y-%m-%dT%H:%M:%SZ"], timeout=15)
    facts["disk"] = run(["df", "-h", "/", "/var/lib/ai-agent-engine", "/var/backups/ai-agent-engine"],
                        timeout=20)
    facts["uptime"] = run(["uptime", "-p"], timeout=15)
    return facts


def chromium_facts():
    facts = {}
    for candidate in ("/opt/ai-agent-engine/chromium", "/opt/chrome", "/opt/chromium",
                      "/usr/bin/chromium", "/usr/bin/chromium-browser",
                      "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable"):
        path = Path(candidate)
        if path.exists():
            facts.setdefault("binaries", []).append(describe(path))
    profiles = []
    root = RELEASE_ROOT
    try:
        for name in sorted(os.listdir(root)):
            if "chrom" in name.lower() or "chrome" in name.lower():
                profiles.append(describe(root / name))
    except OSError:
        pass
    facts["profile_candidates"] = profiles
    for name in ("/opt/ai-agent-engine/owner-web18-chromium-2",):
        path = Path(name)
        if path.exists():
            facts["profile_detail"] = listdir(path, limit=60)
    return facts


def sizes(paths):
    result = {}
    for path in paths:
        output = run(["du", "-sb", str(path)], timeout=120)
        if output:
            result[str(path)] = output.strip().split()[0]
    return result


def collect():
    document = {
        "os": os_facts(),
        "users": [record for record in (user_record("ae-deploy"), user_record("ae-runtime"),
                                        user_record("root")) if record],
        "releases": {
            "root": describe(RELEASE_ROOT),
            "core": release_link(CORE_LINK),
            "addon": release_link(ADDON_LINK),
            "dirs": listdir(RELEASE_ROOT, limit=80),
        },
        "state": {
            "root": describe(STATE_ROOT),
            "dirs": listdir(STATE_ROOT, limit=80),
            "web18": listdir(STATE_ROOT / "web18-mcp", limit=80),
        },
        "secrets": {"root": describe(SECRETS_ROOT), "entries": listdir(SECRETS_ROOT, limit=80)},
        "etc_ai_agent_engine": listdir(Path("/etc/ai-agent-engine"), limit=80),
        "backups": snapshots(),
        "units": unit_records(),
        "systemd": systemd_state(),
        "listening_ports": listening_ports(),
        "firewall": firewall_summary(),
        "chromium": chromium_facts(),
        "libexec": listdir(Path("/usr/local/libexec"), limit=40),
        "sizes": sizes(["/var/lib/ai-agent-engine", "/var/lib/ai-agent-engine/projects",
                        "/var/lib/ai-agent-engine/workspaces", "/var/lib/ai-agent-engine/artifacts",
                        "/var/lib/ai-agent-engine/web18-mcp", "/var/backups/ai-agent-engine",
                        "/opt/ai-agent-engine", "/etc/ai-agent-engine"]),
        "venvs": {
            "core": venv_packages(RELEASE_ROOT / "current" / "venv"),
            "addon": venv_packages(ADDON_LINK / "venv"),
        },
    }
    return document


if __name__ == "__main__":
    if os.geteuid() != 0:
        raise SystemExit("OWNER_ADMIN_REQUEST_REQUIRED")
    print("MIGRATION_INVENTORY " + json.dumps(collect(), sort_keys=True), flush=True)
