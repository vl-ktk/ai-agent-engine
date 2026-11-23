"""WEB-18 / 7.11: bind the owner-created GPT2 Project chat from private mail.

One reviewed Netcup owner-admin operation. The OWNER provided a distinct
ChatGPT Project conversation URL via existing authenticated MCP MessageBus,
not GitHub. Read that exact owner notice with an immutable identity + URL
SHA256, open at most one new existing-Chromium tab without any model Send,
confirm a visible editor in the exact Project conversation, then bind gpt2
using the SAME existing TaskInbox SQLite writer while the addon is stopped.

Never export the URL, UUID, message body, model response or tokens. The
existing project, gpt1 tab, unsent owner drafts and old one-shot bootstrap
intent are preserved. An uncertain bind is never retried in this run.
"""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import time

HERE=Path(__file__).resolve().parent
ROOT=Path("/opt/ai-agent-engine")
STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
CORE="0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON="d083a0c5d20c6425754326bdd16a8debd7c9af34"
PROJECT_ID="g-p-6afb16c6a7e4819188b93bda33bccf59"
PIN=STATE/"owner-route-gpt2-owner-provided.json"
UNIT="ae-web18-browser.service"
TUNNEL="ae-web18-tunnel.service"
NOTICE_ID="msg_8faf7940d70c4fe9aa5a4f2d8284b812"
NOTICE_REQUEST="web18-owner-gpt2-user-url-20261124-a5cf2e1"
NOTICE_MARKER="OWNER_GPT2_PROJECT_CHAT_URL_V1\n"
EXPECTED_URL_SHA256="beb050062fead09bc24639c590b329a76f66bbf1729d57110fec8d5001706b44"


def helper(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_UNAVAILABLE")
    value=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def safe_owner_url(body,gpt1_url):
    """Parse one exact private notice, not a user-supplied arbitrary endpoint."""
    if (type(body) is not str or not body.startswith(NOTICE_MARKER)
            or body.count("\n")!=1 or len(body)>350):
        raise RuntimeError("OWNER_GPT2_NOTICE_SHAPE_HOLD")
    url=body[len(NOTICE_MARKER):]
    if (url==gpt1_url or sha256(url.encode("utf-8")).hexdigest()
            !=EXPECTED_URL_SHA256 or
            not helper("web18_gpt2_candidate_audit").valid_project_chat(url)):
        raise RuntimeError("OWNER_GPT2_URL_SCOPE_HOLD")
    return url


def private_notice(gpt1_url):
    """The MessageBus is the transport. This reader must never mutate it."""
    path="file:"+str(STATE/"tasks.sqlite")+"?mode=ro"
    try:
        with closing(sqlite3.connect(path,uri=True,timeout=5)) as db:
            db.execute("PRAGMA query_only=ON")
            rows=db.execute(
                """SELECT owner_id,project_id,sender_id,recipient_id,kind,
                          body,request_id,expires_at,acked_at
                   FROM ae_agent_messages WHERE message_id=?""",
                (NOTICE_ID,),
            ).fetchall()
        if (len(rows)!=1 or rows[0][0:5]!=(
                "vl-ktk","ai-agent-engine","gpt1","gpt2","notice")
                or rows[0][6]!=NOTICE_REQUEST or
                type(rows[0][7]) not in (float,int) or
                rows[0][7]<=time.time() or rows[0][8] is not None):
            raise RuntimeError("OWNER_GPT2_MESSAGE_NOT_PENDING")
        return safe_owner_url(rows[0][5],gpt1_url)
    except (sqlite3.Error,OSError,TypeError):
        raise RuntimeError("OWNER_GPT2_NOTICE_READ_HOLD") from None


def baseline():
    if (os.geteuid()!=0 or
            os.environ.get("AE_EXPECTED_CURRENT")!=CORE or
            not re.fullmatch(r"[0-9a-f]{32}",
                             os.environ.get("AE_REQUEST_ID","")) or
            os.readlink(ROOT/"current")!="releases/"+CORE or
            os.readlink(ROOT/"web18-mcp/current")!="releases/"+ADDON):
        raise RuntimeError("OWNER_RELEASE_CHANGED_HOLD")
    pre=helper("web18_owner_route_preflight")
    if not(pre.service_active(UNIT) and pre.service_active(TUNNEL)):
        raise RuntimeError("OWNER_SERVICE_STATE_HOLD")


def exact_baseline(gpt1_url):
    return helper("web18_gpt2_candidate_audit").inspect_route_rows()==[
        ("gpt1",PROJECT_ID,gpt1_url,1)
    ]


def owner_tabs(session,gpt1_url,gpt2_url):
    verify=helper("web18_verify_owner_chat_url")
    project=helper("web18_live_tab_route")
    tabs=session.local_pages()
    if not 1<=len(tabs)<=32:
        return False
    first=[p for p in tabs if p.get("url")==gpt1_url]
    second=[p for p in tabs if p.get("url")==gpt2_url]
    landing=[p for p in tabs if project.target_project_url(p.get("url"))]
    return (len(first)==1 and len(second)==1 and len(landing)==1 and
            verify.ui_ready(session,first[0]) and
            verify.ui_ready(session,second[0]) and
            verify.ui_ready(session,landing[0]))


def open_only_owner_chat(url,gpt1_url):
    """Never navigate the original owner tab or send a prompt."""
    session=helper("web18_verify_browser_session")
    verify=helper("web18_verify_owner_chat_url")
    project=helper("web18_live_tab_route")
    before=session.local_pages()
    previous={p.get("id"):p.get("url") for p in before}
    if (not 1<=len(before)<=30 or len(previous)!=len(before) or
            any(type(k) is not str or type(v) is not str
                for k,v in previous.items())):
        raise RuntimeError("OWNER_TABS_BASELINE_HOLD")
    first=[p for p in before if p.get("url")==gpt1_url]
    landing=[p for p in before
             if project.target_project_url(p.get("url"))]
    match=[p for p in before if p.get("url")==url]
    if (len(first)!=1 or len(landing)!=1 or len(match)>1 or
            not verify.ui_ready(session,first[0]) or
            not verify.ui_ready(session,landing[0])):
        raise RuntimeError("OWNER_ORIGINAL_UI_HOLD")
    opened=False
    if not match:
        baseline()
        if {p.get("id"):p.get("url") for p in session.local_pages()}!=previous:
            raise RuntimeError("OWNER_TABS_CHANGED_PRE_NAV_HOLD")
        tab_id=verify.open_one_chat_tab(url)
        if tab_id in previous:
            raise RuntimeError("OWNER_TAB_ID_COLLISION_HOLD")
        opened=True
    else:
        tab_id=match[0]["id"]
    for _ in range(30):
        tabs=session.local_pages()
        rows={p.get("id"):p for p in tabs}
        if any(rows.get(k,{}).get("url")!=v for k,v in previous.items()):
            raise RuntimeError("OWNER_ORIGINAL_TAB_CHANGED_HOLD")
        candidate=rows.get(tab_id)
        if (candidate is not None and candidate.get("url")==url and
                owner_tabs(session,gpt1_url,url)):
            return opened
        time.sleep(.5)
    raise RuntimeError("GPT2_CHAT_UI_NOT_VERIFIED_HOLD")


def private_owner_pin(url):
    """Persist a single 0600 pin; no bootstrap-Send intent is fabricated."""
    if PIN.exists() or PIN.is_symlink():
        raise RuntimeError("GPT2_MANUAL_PIN_ALREADY_EXISTS")
    manager=helper("web18_authorized_project_bind")
    owner=pwd.getpwnam("ae-runtime")
    doc={
        "agent_id":"gpt2",
        "chatgpt_project_id":PROJECT_ID,
        "direct_url":url,
    }
    manager.private_write(PIN,(json.dumps(doc,sort_keys=True)+"\n").encode(),
                          owner)
    directory=os.open(STATE,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(directory)
    finally:os.close(directory)


def manual_bind_script():
    """Reuse reviewed same-writer binder, only substitute trusted pin path."""
    binder=helper("web18_gpt2_bind_private_route")
    old='"owner-route-gpt2-bootstrap.json"'
    new='"owner-route-gpt2-owner-provided.json"'
    source=binder.BIND
    if type(source) is not str or source.count(old)!=1:
        raise RuntimeError("OWNER_BIND_SOURCE_CHANGED_HOLD")
    return source.replace(old,new)


def main():
    baseline()
    pre=helper("web18_owner_route_preflight")
    audit=helper("web18_gpt2_candidate_audit")
    manager=helper("web18_authorized_project_bind")
    session=helper("web18_verify_browser_session")
    project_url,gpt1_url=pre.pinned_ack()
    config=pre.owner_config()
    if (config.get("owner_id")!="vl-ktk"
            or config.get("project_id")!="ai-agent-engine"
            or audit.PREFIX not in config.get("allowed_url_prefixes",())
            or "chatgpt.com" not in config.get("allowed_hosts",())):
        raise RuntimeError("OWNER_GPT2_SCOPE_HOLD")
    if not exact_baseline(gpt1_url):
        raise RuntimeError("OWNER_ROUTE_CHANGED_HOLD")
    if PIN.exists() or PIN.is_symlink():
        raise RuntimeError("GPT2_MANUAL_PIN_ALREADY_EXISTS")
    gpt2_url=private_notice(gpt1_url)
    python=ROOT/"web18-mcp/current/venv/bin/python"
    if not python.is_file():
        raise RuntimeError("OWNER_ADDON_INTERPRETER_HOLD")
    manager.mcp_idle(python)
    binder_code=manual_bind_script()
    baseline()
    manager.compare_main()
    if not exact_baseline(gpt1_url):
        raise RuntimeError("OWNER_ROUTE_CHANGED_HOLD")
    opened=open_only_owner_chat(gpt2_url,gpt1_url)
    if not owner_tabs(session,gpt1_url,gpt2_url):
        raise RuntimeError("OWNER_CHAT_ATTESTATION_HOLD")
    baseline()
    manager.compare_main()
    manager.mcp_idle(python)
    if not exact_baseline(gpt1_url):
        raise RuntimeError("OWNER_ROUTE_RACE_HOLD")

    # Durable private owner pin exists before any SQLite writer interruption.
    private_owner_pin(gpt2_url)
    stopped=False
    try:
        manager.external(["/usr/bin/systemctl","stop",UNIT],timeout=45)
        stopped=True
        if manager.system_active(UNIT):
            raise RuntimeError("OWNER_SQLITE_WRITER_STILL_ACTIVE")
        result=manager.external(
            ["/usr/sbin/runuser","-u","ae-runtime","--",
             str(python),"-I","-c",binder_code],
            timeout=95,
            env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin",
                 "LANG":"C.UTF-8","HOME":str(STATE)})
        if result.strip()!=b"GPT2_OWNER_ROUTE_BOUND_ONCE":
            raise RuntimeError("OWNER_GPT2_BIND_RECEIPT_HOLD")
        binder=helper("web18_gpt2_bind_private_route")
        if not binder.exact_routes(gpt1_url,gpt2_url):
            raise RuntimeError("OWNER_GPT2_ROUTE_READBACK_HOLD")
        manager.external(["/usr/bin/systemctl","start",UNIT],timeout=45)
        binder.wait_services(manager,python,gpt1_url,gpt2_url)
        manager.external(["/usr/bin/systemctl","restart",UNIT],timeout=55)
        binder.wait_services(manager,python,gpt1_url,gpt2_url)
        manager.external(["/usr/bin/systemctl","restart",TUNNEL],timeout=55)
        for _ in range(20):
            if manager.system_active(TUNNEL):break
            time.sleep(.5)
        if not manager.system_active(TUNNEL):
            raise RuntimeError("OWNER_GPT2_TUNNEL_RESTART_HOLD")
        binder.wait_services(manager,python,gpt1_url,gpt2_url)
        baseline()
        if not owner_tabs(session,gpt1_url,gpt2_url):
            raise RuntimeError("OWNER_GPT2_CHAT_POSTRESTART_HOLD")
        print("WEB18_GPT2_OWNER_URL_BOUND "+json.dumps({
            "status":"OWNER_PROVIDED_GPT2_ROUTE_PERSISTED",
            "gpt1_route_preserved":True,
            "gpt2_route_registered":True,
            "registered_route_count":2,
            "gpt2_route_revision":1,
            "owner_chat_ui_verified":True,
            "new_chat_tab_opened":opened,
            "private_pin_written":True,
            "same_taskinbox_writer":True,
            "mcp_idle":True,
            "tunnel_active":True,
            "core_unchanged":True,"addon_unchanged":True,
            "original_tabs_preserved":True,
            "browser_send":False,"chat_body_read":False,
            "model_output_read":False,"private_urls_exported":False,
            "bootstrap_intent_modified":False,
            "sqlite_rows_deleted":False,
            "addon_rollback":"58fb7bfd780040ed4448f668a3c45f48f46da2c4",
        },sort_keys=True,separators=(",",":")),flush=True)
    except BaseException:
        # Preserve pin and any successfully bound route; never retry bind.
        if stopped:
            try:
                manager.external(["/usr/bin/systemctl","start",UNIT],
                                 timeout=55)
                manager.external(["/usr/bin/systemctl","restart",TUNNEL],
                                 timeout=55)
            except Exception:
                raise RuntimeError("OWNER_SERVICE_RECOVERY_HOLD") from None
        raise


if __name__=="__main__":
    main()
