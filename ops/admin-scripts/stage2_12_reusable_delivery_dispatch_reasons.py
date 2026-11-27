"""Read the sanitized dispatch hold reasons of the live browser runtime.

The capability port reports the internal code of a refused dispatch in the
service journal of the private browser runtime. This script reads the last
lines of that journal and publishes only those codes: no text, no URL, no
capability and no conversation content leaves the host.
"""
import json
import os
from pathlib import Path
import re
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
UNIT = "ae-web18-browser.service"
ROOT = Path("/opt/ai-agent-engine")

CODE = re.compile(r"^AE_DISPATCH_HOLD ([A-Z0-9_]{1,60})$")
STEP = re.compile(r"^AE_DISPATCH_STEP ([A-Z0-9_]{1,60})$")
SIGNATURE = re.compile(r"^AE_DISPATCH_SIGNATURE (\{.*\})$")


def main():
    request = os.environ.get("AE_REQUEST_ID", "")
    if (os.geteuid() != 0 or not re.fullmatch("[0-9a-f]{40}",
            os.environ.get("AE_EXPECTED_CURRENT", ""))
            or not re.fullmatch("[0-9a-f]{32}", request)):
        raise RuntimeError("OWNER_ADMIN_REQUEST_REQUIRED")
    if os.readlink(ROOT / "current") != "releases/" + CORE:
        raise RuntimeError("CORE_CHANGED_HOLD")
    result = subprocess.run(["/usr/bin/journalctl", "-u", UNIT, "--no-pager",
        "-n", "400", "-o", "cat"], capture_output=True, timeout=60)
    codes = []
    steps = []
    signatures = []
    for line in result.stdout.decode("utf-8", "replace").splitlines():
        line = line.strip()
        match = CODE.match(line)
        if match:
            codes.append(match.group(1))
            continue
        match = STEP.match(line)
        if match:
            steps.append(match.group(1))
            continue
        match = SIGNATURE.match(line)
        if match:
            try:
                signatures.append(json.loads(match.group(1)))
            except ValueError:
                pass
    counts = {}
    for code in codes:
        counts[code] = counts.get(code, 0) + 1
    print("DISPATCH_HOLD_REASONS " + json.dumps({
        "lines": len(codes), "counts": counts, "last": codes[-10:],
        "steps": steps[-14:], "signatures": signatures[-3:],
        "journal_only": True}, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("DISPATCH_HOLD_REASONS HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
