"""Read-only WEB-18 deployment inventory; never export credentials or page text."""
import json
from pathlib import Path
import subprocess
import urllib.request

def main():
    root = Path("/opt/ai-agent-engine")
    current = (root / "current").resolve()
    units = {}
    for unit in ("ae-controller.service", "ae-backup.timer", "ae-web18-chromium.service",
                 "ae-web18-browser.service", "ae-web18-tunnel.service"):
        result = subprocess.run(["systemctl", "is-active", unit], capture_output=True,
                                text=True, timeout=10)
        units[unit] = result.stdout.strip()
    cdp = {}
    for port in (9222, 9223):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as response:
                pages = json.load(response)
            cdp[str(port)] = {"pages": sum(p.get("type") == "page" for p in pages)}
        except Exception:
            cdp[str(port)] = {"available": False}
    databases = []
    for parent in (root / "state", root / "data", Path("/var/lib/ai-agent-engine")):
        if parent.exists():
            for path in parent.rglob("*"):
                if path.is_file() and path.suffix in (".sqlite", ".sqlite3", ".db"):
                    databases.append({"path": str(path), "mode": oct(path.stat().st_mode & 0o777),
                                      "uid": path.stat().st_uid, "size": path.stat().st_size})
    print("WEB18_RUNTIME_INVENTORY " + json.dumps({
        "release": current.name, "units": units, "cdp": cdp, "databases": databases,
        "read_only": True, "browser_send": False}, sort_keys=True))
if __name__ == "__main__":
    main()
