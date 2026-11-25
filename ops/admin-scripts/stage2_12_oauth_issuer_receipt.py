"""Read only the status-only OAuth trace; no raw log output."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
STAGES = {"authorize", "login", "token", "mcp"}
EVENT = re.compile(r'\btype="?((?:CODE_TO_TOKEN|CLIENT_LOGIN|LOGIN)(?:_ERROR)?)"?(?:,|\s|$)')
ERROR = re.compile(r'\berror="?(invalid_client|invalid_client_credentials|invalid_grant|invalid_code|expired_code|invalid_redirect_uri|invalid_user_credentials|user_not_found|invalid_scope|invalid_request|invalid_target|pkce_verification_failed|invalid_token|invalid_token_signature|client_not_found|code_verifier_missing|code_verifier_invalid|not_allowed|invalid_client_secret|session_not_active)"?(?:,|\s|$)')

def journal(unit):
    proc = subprocess.run(["/usr/bin/journalctl","-u",unit,"--since","2026-11-25 17:24:00 UTC",
                           "-n","6000","--no-pager","-o","json"], capture_output=True,timeout=30,check=False)
    if proc.returncode:
        raise RuntimeError("JOURNAL_UNAVAILABLE")
    for line in proc.stdout.splitlines():
        try:
            row = json.loads(line)
            msg = row.get("MESSAGE")
            if isinstance(msg,str):
                yield msg
        except (AttributeError, ValueError):
            pass

def main():
    if os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != CORE:
        raise RuntimeError("BASELINE")
    counts = Counter()
    for msg in journal("ae-oauth-edge.service"):
        try:
            row = json.loads(msg)
            stage, status = row.get("aie_stage"), row.get("status")
            if row.get("logger") == "http.log.access.aie_status_probe" and isinstance(stage,str) and stage in STAGES and type(status) is int and 100 <= status <= 599:
                counts[f"{stage}_{status}"] += 1
                disposition = row.get("aie_redirect")
                if stage in ("authorize", "login") and disposition in ("callback_code", "callback_error", "callback_other", "keycloak", "none", "other"):
                    counts[f"redirect_{disposition}"] += 1
                    issuer = row.get("aie_issuer")
                    if disposition in ("callback_code", "callback_error") and issuer in ("match", "other", "absent"):
                        counts[f"callback_issuer_{issuer}"] += 1
        except (AttributeError, ValueError):
            pass
    for msg in journal("ae-keycloak.service"):
        event, error = EVENT.search(msg), ERROR.search(msg)
        if event:
            counts["keycloak_" + event[1]] += 1
        if error:
            counts["error_" + error[1]] += 1
    print("AIE_OAUTH_RECEIPT " + json.dumps({"counts":dict(counts),
          "trace_override_present":Path("/run/systemd/system/ae-oauth-edge.service.d/90-aie-status-trace.conf").is_file()},sort_keys=True),flush=True)

if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("AIE_OAUTH_RECEIPT HOLD",flush=True)
        raise SystemExit(1) from None
