"""Move the staged Netcup -> Oracle migration package over one pinned SSH hop.

Runs on Netcup through the owner-admin channel, after
migration_netcup_export.py has produced the package and the one-time transfer
keypair. The Oracle host key is pinned by value, the transfer key is used for
exactly one package copy, and both copies of the private key are destroyed
after the destination digest matches.
"""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess


WORK = Path("/root/ae-migration")
PACKAGE = WORK / "netcup-to-oracle.tar.gz"
TRANSFER_KEY = WORK / "transfer_ed25519"
KNOWN_HOSTS = WORK / "oracle_known_hosts"
ORACLE_HOST = "130.61.150.220"
ORACLE_USER = "opc"
ORACLE_DIR = "/home/opc/incoming"
ORACLE_HOST_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKgcqUseJTAKv5BEe4+qlHVyvp43jLmOfSV/GMnf+pyV"
    " root@aie-primary-vnic"
)


def run(argv, timeout=900):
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


def main():
    if os.geteuid() != 0:
        raise SystemExit("OWNER_ADMIN_REQUEST_REQUIRED")
    if not PACKAGE.is_file() or not TRANSFER_KEY.is_file():
        raise SystemExit("MIGRATION_PACKAGE_MISSING")
    os.chmod(TRANSFER_KEY, 0o600)
    KNOWN_HOSTS.write_text(f"{ORACLE_HOST} {ORACLE_HOST_KEY}\n", encoding="utf-8")
    os.chmod(KNOWN_HOSTS, 0o600)
    local_digest = sha256(PACKAGE)

    options = [
        "-i", str(TRANSFER_KEY), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={KNOWN_HOSTS}",
        "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=30",
    ]
    remote = f"{ORACLE_USER}@{ORACLE_HOST}"
    run(["ssh", *options, remote, f"mkdir -p {shlex.quote(ORACLE_DIR)} && chmod 700 {shlex.quote(ORACLE_DIR)}"])
    run(["scp", *options, str(PACKAGE), f"{remote}:{ORACLE_DIR}/{PACKAGE.name}"])

    target = f"{ORACLE_DIR}/{PACKAGE.name}"
    output = run(["ssh", *options, remote, f"sha256sum {shlex.quote(target)}"])
    remote_digest = output.split()[0] if output.split() else ""
    if remote_digest != local_digest:
        raise RuntimeError("DIGEST_MISMATCH")

    # One-time key: drop the public half on Oracle and destroy the private half here.
    run(["ssh", *options, remote,
         "grep -v 'ae-migration-transfer' ~/.ssh/authorized_keys > ~/.ssh/authorized_keys.new "
         "&& mv ~/.ssh/authorized_keys.new ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"])
    TRANSFER_KEY.unlink(missing_ok=True)
    PACKAGE.unlink(missing_ok=True)
    print("MIGRATION_TRANSFER " + json.dumps({
        "package_bytes": None, "package_sha256": local_digest,
        "destination": target, "digest_verified": True,
        "transfer_key_destroyed": True,
    }, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
