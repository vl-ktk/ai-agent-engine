"""Classify only private WEB-18 Tunnel Client log error types, never export logs.

Reads a bounded tail of the dedicated tunnel runtime.ndjson using O_NOFOLLOW.
Does not read owner API keys, main TaskInbox SQLite, Chrome, or other journals.
Every returned value is a fixed code, boolean, or bounded integer.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess

ROOT = Path("/opt/ai-agent-engine/current")
LOG = Path("/var/lib/ai-agent-engine/web18-mcp/tunnel/runtime.ndjson")
UNIT = "ae-web18-tunnel.service"
PATTERNS = (
    ("FLAG_OR_COMMAND", re.compile(r"unknown flag|unknown command|unrecognized option|invalid argument", re.I)),
    ("CONFIG_INVALID", re.compile(r"configuration.*invalid|invalid.*config|config.*parse|yaml:|parse.*config", re.I)),
    ("KEY_REJECTED", re.compile(r"unauthori[sz]ed|invalid api key|invalid key|\b401\b|\b403\b|authentication failed", re.I)),
    ("FILE_ACCESS", re.compile(r"permission denied|operation not permitted|read-only file system|access denied", re.I)),
    ("FILE_MISSING", re.compile(r"no such file or directory|file not found|unable to open.*file", re.I)),
    ("BIND_CONFLICT", re.compile(r"address already in use|bind.*in use|port already.*use", re.I)),
    ("TUNNEL_CONTROL_PLANE", re.compile(r"control[- ]plane.*(?:error|fail|disconnect|unavailable)|tunnel.*(?:not found|rejected|invalid)", re.I)),
    ("CLOUDFLARED", re.compile(r"cloudflared.*(?:error|fail|exit|not found|start)|failed.*cloudflared", re.I)),
    ("MCP_UPSTREAM", re.compile(r"mcp.*(?:error|fail|unreachable|connect)|upstream.*(?:error|fail|unreachable)", re.I)),
    ("DNS_TLS", re.compile(r"certificate|x509:|tls.*(?:error|fail)|no such host|dns.*(?:fail|error)", re.I)),
    ("NETWORK", re.compile(r"connection refused|network unreachable|connection reset|could not connect|failed to connect", re.I)),
    ("TIMEOUT", re.compile(r"timeout|timed out|deadline exceeded", re.I)),
    ("RATE_LIMIT", re.compile(r"rate limit|too many requests|\b429\b", re.I)),
    ("PANIC", re.compile(r"panic:|fatal error|runtime error", re.I)),
)


def categorize(lines: list[str]) -> dict:
    hits: dict[str, int] = {}
    levels = {"error": 0, "warn": 0}
    for line in lines[-500:]:
        try:
            record = json.loads(line)
        except (ValueError, TypeError):
            record = {}
        if isinstance(record, dict):
            level = record.get("level")
            if level in ("error", "warn"):
                levels[level] += 1
        for code, pattern in PATTERNS:
            if pattern.search(line):
                hits[code] = min(500, hits.get(code, 0) + 1)
                break
    return {
        "lines_sampled": min(len(lines), 500),
        "level_counts": levels,
        "category_counts": hits,
        "other_error_levels": max(0, levels["error"] - sum(hits.values())),
    }


def main():
    baseline = os.environ.get("AE_EXPECTED_CURRENT", "")
    if (os.geteuid() != 0 or not re.fullmatch(r"[0-9a-f]{40}", baseline)
            or os.readlink(ROOT) != "releases/" + baseline):
        raise RuntimeError("WEB18_TUNNEL_LOG_BASELINE_HOLD")
    active = subprocess.run(
        ("/usr/bin/systemctl", "is-active", "--quiet", UNIT),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, timeout=10, check=False)
    if active.returncode == 0:
        raise RuntimeError("WEB18_TUNNEL_LOG_SERVICE_ACTIVE_HOLD")
    if not LOG.exists() and not LOG.is_symlink():
        result = {"log_present": False, "raw_lines_exported": False,
                  "credentials_exported": False, "runtime_changed": False}
    else:
        flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
        fd = os.open(LOG, flags)
        try:
            meta = os.fstat(fd)
            uid = pwd.getpwnam("ae-runtime").pw_uid
            if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != uid
                    or meta.st_nlink != 1
                    or stat.S_IMODE(meta.st_mode) & 0o077):
                raise RuntimeError("WEB18_TUNNEL_PRIVATE_LOG_METADATA_HOLD")
            # Never read the entire possibly large log into memory.
            with os.fdopen(fd, "rb", closefd=False) as fp:
                fp.seek(max(0, meta.st_size - 524288))
                data = fp.read(524289)
            if len(data) > 524288:
                raise RuntimeError("WEB18_TUNNEL_LOG_SIZE_HOLD")
            raw = data.decode("utf-8", errors="replace")
            if meta.st_size > 524288:
                raw = raw.split("\n", 1)[-1]
            result = {"log_present": True, "sample": categorize(raw.splitlines()),
                      "raw_lines_exported": False, "credentials_exported": False,
                      "runtime_changed": False}
        finally:
            os.close(fd)
    if os.readlink(ROOT) != "releases/" + baseline:
        raise RuntimeError("WEB18_TUNNEL_LOG_BASELINE_CHANGED")
    print("WEB18_TUNNEL_PRIVATE_LOG_CODES " + json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
