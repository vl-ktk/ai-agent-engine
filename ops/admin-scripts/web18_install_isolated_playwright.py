"""Install a hash-pinned WEB-18 Playwright runtime without touching production.

The new interpreter uses its own venv; it never alters the inactive CDP stage,
the current release, Chromium services/profile, controller, or working SQLite.
It only attaches to the existing loopback CDP endpoint to count contexts.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import pwd
import re
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
PREVIOUS_STAGE = "64d40a7980373e6fc815900319af4b2ff3855f4c"
RUNTIMES = ROOT / "web18-web-runtimes"
PLAYWRIGHT = "playwright-1.65.2-py3-none-manylinux1_x86_64.whl"
PLAYWRIGHT_SHA = "58932d35f56767ab7ebcdd3d4a733bfb3e62a1a5bc43c08e28b9fa9b3e61cf33"
GREENLET = {
    (3, 11): ("greenlet-3.5.6-cp311-cp311-manylinux_2_24_x86_64.manylinux_2_28_x86_64.whl",
              "1c20ea32a73d17b9b60e3371240e17b0068120c98a5ec01a224a7dd8c89733ba"),
    (3, 12): ("greenlet-3.5.6-cp312-cp312-manylinux_2_24_x86_64.manylinux_2_28_x86_64.whl",
              "975736b002ed080d124cf81a79cb7e05cb26d6b3f5c7a7b651c0fcce70353aa1"),
    (3, 13): ("greenlet-3.5.6-cp313-cp313-manylinux_2_24_x86_64.manylinux_2_28_x86_64.whl",
              "f98e8215e172f567ce80eeaed9107fb4d32b6c44f26983d9b8334658136a205a"),
    (3, 14): ("greenlet-3.5.6-cp314-cp314-manylinux_2_24_x86_64.manylinux_2_28_x86_64.whl",
              "9a09d59bef1db94f384b5bcc2d523694d338f3df6b757aeeaf7baca5d0c0be88"),
}

# No navigation, page creation, page inspection, cookies, Send, or browser.close.
CHILD_PROBE = '''import importlib.metadata,json
from ai_agent_engine.chatgpt_web_cdp import CDPBrowserPort
assert importlib.metadata.version("ai-agent-engine") == "0.3.42a0"
assert importlib.metadata.version("playwright") == "1.65.2"
assert importlib.metadata.version("greenlet") == "3.5.6"
from playwright.sync_api import sync_playwright
result={"adapter_import":True,"playwright_available":True,"cdp_attached":False,"one_browser_context":False}
with sync_playwright() as p:
 b=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 result["cdp_attached"]=True
 result["one_browser_context"]=len(b.contexts)==1
print("WEB18_CHILD " + json.dumps(result,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checked_wheels(directory: Path, version: tuple[int, int]) -> dict[str, str]:
    """Reject any unreviewed payload, platform, or digest from remote PyPI."""
    if version not in GREENLET:
        raise RuntimeError("unsupported greenlet Python ABI; HOLD")
    name, digest = GREENLET[version]
    expected = {PLAYWRIGHT: PLAYWRIGHT_SHA, name: digest}
    found = {file.name for file in directory.iterdir()}
    if found != set(expected):
        raise RuntimeError("unexpected Python wheels downloaded; HOLD")
    for filename, known_hash in expected.items():
        path = directory / filename
        if (path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1
                or sha256(path) != known_hash):
            raise RuntimeError("wheel SHA256 mismatch; HOLD")
    return expected


def run(args: list[str], *, timeout: int, env: dict[str, str]) -> None:
    result = subprocess.run(args, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            check=False, timeout=timeout, env=env, umask=0o022)
    if result.returncode:
        raise RuntimeError("isolated dependency operation failed; HOLD")


def normalize_new_tree(root: Path) -> None:
    """Let ae-runtime read only this newly created root-owned venv."""
    for directory, _, names in os.walk(root, followlinks=False):
        os.chmod(directory, 0o755)
        for name in names:
            path = Path(directory) / name
            if not path.is_symlink():
                os.chmod(path, 0o755 if path.stat().st_mode & 0o111 else 0o644)


def check_preconditions(source_sha: str) -> None:
    browser = module("web18_persistent_chromium")
    launcher = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", source_sha)
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))
            or os.environ.get("AE_REQUEST_SHA") is None
            or os.environ.get("AE_EVIDENCE") is None):
        raise RuntimeError("authenticated owner operation required")
    if not launcher.current_browser_healthy():
        raise RuntimeError("live owner Chromium unhealthy; HOLD")
    if not launcher.command(["/usr/bin/systemctl", "is-enabled", "--quiet",
                             launcher.UNIT]):
        raise RuntimeError("boot autostart missing; HOLD")
    old_stage = ROOT / "releases" / PREVIOUS_STAGE
    if (old_stage.is_symlink() or not old_stage.is_dir()
            or (old_stage / "release-manifest.json").is_symlink()):
        raise RuntimeError("previous immutable CDP stage changed; HOLD")
    record = json.loads((old_stage / "release-manifest.json").read_text(encoding="utf-8"))
    if record.get("source_commit") != PREVIOUS_STAGE:
        raise RuntimeError("previous immutable CDP stage identity changed; HOLD")
    if platform.machine() != "x86_64" or sys.version_info[:2] not in GREENLET:
        raise RuntimeError("unsupported wheel platform; HOLD")
    for parent in (ROOT, RUNTIMES if RUNTIMES.exists() else ROOT):
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) & 0o022):
            raise RuntimeError("runtime parent untrusted; HOLD")
    final = RUNTIMES / source_sha
    if final.exists() or final.is_symlink():
        raise RuntimeError("isolated runtime identity already exists; HOLD")
    if shutil.disk_usage(ROOT).free < 900 * 1024 * 1024:
        raise RuntimeError("insufficient isolated-runtime disk space; HOLD")


def install() -> None:
    source_sha = os.environ.get("AE_SOURCE_SHA", "")
    check_preconditions(source_sha)
    source_promotion = Path("infra/deploy/promotion.py")
    spec = importlib.util.spec_from_file_location("web18_promotion", source_promotion)
    assert spec and spec.loader
    promotion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(promotion)
    wheel, manifest = promotion.verified_bundle(Path.cwd() / "bundle", source_sha)
    if manifest["source_commit"] != source_sha or not wheel.is_file():
        raise RuntimeError("immutable owner bundle mismatched; HOLD")
    created_parent = False
    if not RUNTIMES.exists():
        RUNTIMES.mkdir(mode=0o755)
        RUNTIMES.chmod(0o755)  # owner-admin starts with umask 077
        created_parent = True
    try:
        check_preconditions(source_sha)
        with TemporaryDirectory(prefix=".staging-", dir=RUNTIMES) as temporary:
            stage = Path(temporary)
            interpreter = stage / "venv/bin/python"
            wheels = stage / "wheels"
            wheels.mkdir()
            environment = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"}
            run(["/usr/bin/python3", "-I", "-m", "venv", str(stage / "venv")],
                timeout=70, env=environment)
            if not interpreter.is_file():
                raise RuntimeError("isolated Python missing; HOLD")
            run([str(interpreter), "-I", "-m", "pip", "download",
                 "--disable-pip-version-check", "--no-input", "--no-cache-dir",
                 "--no-deps", "--only-binary=:all:", "--index-url",
                 "https://pypi.org/simple", "--retries", "1", "--timeout", "25",
                 "--dest", str(wheels), "playwright==1.65.2", "greenlet==3.5.6"],
                timeout=390, env=environment)
            hashes = checked_wheels(wheels, sys.version_info[:2])
            # Offline wheel installs: exact filenames and hashes were checked above.
            run([str(interpreter), "-I", "-m", "pip", "install", "--no-index",
                 "--no-deps", str(wheels / PLAYWRIGHT),
                 str(wheels / GREENLET[sys.version_info[:2]][0]), str(wheel)],
                timeout=145, env=environment)
            record = {"source_commit": source_sha, "adapter_version": "0.3.42a0",
                      "playwright": "1.65.2", "greenlet": "3.5.6",
                      "wheel_sha256": manifest["wheel_sha256"],
                      "dependency_sha256": hashes,
                      "production_was": EXPECTED, "active_release_switched": False}
            output = stage / "web18-runtime-manifest.json"
            output.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n",
                              encoding="utf-8")
            # Wheelhouse isn't needed after installation, and includes no user data.
            shutil.rmtree(wheels)
            normalize_new_tree(stage)
            child = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
                                    str(interpreter), "-I", "-c", CHILD_PROBE],
                                   stdin=subprocess.DEVNULL, capture_output=True,
                                   text=True, timeout=55, check=False)
            from_web = module("web18_staged_cdp_probe")
            if child.returncode:
                raise RuntimeError("unprivileged isolated CDP attachment failed; HOLD")
            flags = from_web.parse_child(child.stdout)
            if not all(flags.values()):
                raise RuntimeError("read-only CDP context validation failed; HOLD")
            check_preconditions(source_sha)  # Recheck production and live GUI.
            final = RUNTIMES / source_sha
            if final.exists() or final.is_symlink():
                raise RuntimeError("isolated runtime appeared concurrently; HOLD")
            os.rename(stage, final)  # New independent runtime; no symlink change.
        print("WEB18_ISOLATED_PLAYWRIGHT " + json.dumps({
            "status": "ISOLATED_CDP_ATTACHED_READONLY",
            "runtime_source_sha": source_sha, "adapter_version": "0.3.42a0",
            "playwright_version": "1.65.2", "greenlet_version": "3.5.6",
            "wheels_sha256_verified": True, "unprivileged_cdp_attached": True,
            "one_browser_context": True, "browser_send": False,
            "browser_navigation": False, "browser_profile_read": False,
            "current_production_unchanged": True, "production_rollback_id": EXPECTED,
        }, sort_keys=True, separators=(",", ":")), flush=True)
    finally:
        if created_parent:
            try:
                RUNTIMES.rmdir()  # Remove only a newly created, empty parent.
            except OSError:
                pass


if __name__ == "__main__":
    install()
