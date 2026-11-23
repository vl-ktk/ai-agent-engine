"""Install reviewed official tunnel-client binaries without creating credentials."""
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import platform
import stat
import subprocess
import urllib.request
import zipfile

TAG="v0.0.21"
ASSET="tunnel-client-v0.0.21-linux-amd64.zip"
SHA="9e91a539e3ae1c436d499f216a1d7514b3c86cc7779032f41b2a05821d74b03a"
BASE="https://github.com/openai/tunnel-client/releases/download/"+TAG+"/"
ROOT=Path("/opt/ai-agent-engine")
TOOLS=ROOT/"web18-mcp/tools"/TAG


def main():
    if (os.geteuid()!=0 or platform.machine()!="x86_64"
            or os.readlink(ROOT/"current")!="releases/"+os.environ["AE_EXPECTED_CURRENT"]):
        raise RuntimeError("WEB18_TUNNEL_BASELINE_HOLD")
    req=urllib.request.Request("https://api.github.com/repos/openai/tunnel-client/releases/latest",
                              headers={"User-Agent":"ai-agent-engine-web18"})
    with urllib.request.urlopen(req,timeout=30) as response:
        latest=json.load(response)
    if latest.get("tag_name")!=TAG:
        raise RuntimeError("WEB18_TUNNEL_LATEST_RELEASE_CHANGED")
    asset=next(x for x in latest["assets"] if x["name"]==ASSET)
    if asset.get("digest")!="sha256:"+SHA or asset["browser_download_url"]!=BASE+ASSET:
        raise RuntimeError("WEB18_TUNNEL_RELEASE_DIGEST_CHANGED")
    with urllib.request.urlopen(BASE+ASSET,timeout=120) as response:
        raw=response.read(40_000_001)
    if len(raw)>40_000_000 or hashlib.sha256(raw).hexdigest()!=SHA:
        raise RuntimeError("WEB18_TUNNEL_DOWNLOAD_INVALID")
    binaries={}
    with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
        for info in bundle.infolist():
            path=PurePosixPath(info.filename)
            if path.name not in ("tunnel-client","cloudflared"):
                continue
            if (path.is_absolute() or ".." in path.parts or info.is_dir()
                    or stat.S_ISLNK(info.external_attr>>16)
                    or info.file_size>150_000_000 or path.name in binaries):
                raise RuntimeError("WEB18_TUNNEL_ARCHIVE_INVALID")
            binaries[path.name]=bundle.read(info)
    if set(binaries)!={"tunnel-client","cloudflared"}:
        raise RuntimeError("WEB18_TUNNEL_ARCHIVE_BINARIES_MISSING")
    TOOLS.parent.mkdir(mode=0o755,exist_ok=True)
    TOOLS.parent.chmod(0o755)
    if TOOLS.exists():
        if (TOOLS.is_symlink() or not TOOLS.is_dir()
                or set(p.name for p in TOOLS.iterdir())!=set(binaries)):
            raise RuntimeError("WEB18_EXISTING_CLIENT_NOT_IDENTICAL")
        for name,data in binaries.items():
            existing=TOOLS/name
            info=existing.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022
                    or existing.read_bytes()!=data):
                raise RuntimeError("WEB18_EXISTING_CLIENT_NOT_IDENTICAL")
    else:
        TOOLS.mkdir(mode=0o755)
    TOOLS.chmod(0o755)
    hashes={}
    for name,data in binaries.items():
        path=TOOLS/name
        if not path.exists():
            path.write_bytes(data)
            path.chmod(0o755)
        hashes[name]=hashlib.sha256(data).hexdigest()
    binary=str(TOOLS/"tunnel-client")
    for label,args in (("version",["--version"]),("quickstart",["help","quickstart"]),
                       ("doctor",["help","doctor"])):
        result=subprocess.run([binary]+args,capture_output=True,timeout=20)
        (Path(os.environ["AE_EVIDENCE"])/("tunnel-"+label+".txt")).write_bytes(
            result.stdout+result.stderr)
        if result.returncode:
            raise RuntimeError("WEB18_TUNNEL_CLI_INSPECTION_FAILED")
    print("WEB18_TUNNEL_CLIENT_PREPARED "+json.dumps({
        "version":TAG,"archive_sha256":SHA,"binary_sha256":hashes,
        "official_release":True,"credentials_created":False,
        "daemon_started":False,"inference_api_used":False},sort_keys=True))


if __name__=="__main__":
    main()
