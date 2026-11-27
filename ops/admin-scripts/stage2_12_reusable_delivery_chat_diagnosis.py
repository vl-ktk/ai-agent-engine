"""Read-only diagnosis of the ordinary chats and of the runtime journal.

The script answers three questions about the live Netcup runtime:

* does the private browser runtime write its own lines to the journal, so a
  sanitized dispatch hold code can be read there;
* did our own dispatch prompts actually reach the conversation of a chat;
* what does the composer of a chat hold right now.

Nothing is clicked, typed, sent, cleared, granted, changed or deleted. Only
counts, booleans and sanitized codes leave the host: no conversation text,
no URL, no capability and no credential.
"""
import json
import os
from pathlib import Path
import re
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
UNIT_PATH = Path("/etc/systemd/system") / UNIT

CHILD = r'''
import importlib.util, json, os, runpy, sqlite3
from contextlib import closing
from pathlib import Path

STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
DB = STATE / "tasks.sqlite"
OWNER = "vl-ktk"
PROJECT = "ai-agent-engine"
MARKER = "Поручение владельца AI Agent Engine для"


def rows(query, params=()):
    with closing(sqlite3.connect(DB.resolve().as_uri()+"?mode=ro", uri=True,
                                 timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchone()!=("ok",):
            raise RuntimeError("OWNER_DB_INTEGRITY_HOLD")
        return db.execute(query, params).fetchall()


def residual_module():
    path = Path(os.environ["AE_ADMIN_SOURCE_DIR"]) / "ai_agent_engine" / \
        "chatgpt_web_residual_draft.py"
    spec = importlib.util.spec_from_file_location("ae_residual_draft", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DELIVERY_JS = """(() => {
  const MARKER = %s;
  const shown = e => !!e && e.getClientRects().length > 0 &&
    getComputedStyle(e).visibility !== 'hidden';
  const editors = [...document.querySelectorAll(
    '[contenteditable="true"][role="textbox"]')].filter(shown);
  const editor = editors.length === 1 ? editors[0] : null;
  const editorText = editor ? (editor.innerText || '').trim() : '';
  const walker = document.createTreeWalker(
    document.body, NodeFilter.SHOW_TEXT);
  let n = 0;
  let markerNodes = 0;
  let markerInEditor = 0;
  while (walker && n < 8000) {
    const node = walker.nextNode();
    if (!node) break;
    n++;
    const value = node.nodeValue || '';
    if (!value || !value.includes(MARKER)) continue;
    const inside = !!node.parentElement &&
      !!node.parentElement.closest('[contenteditable="true"]');
    if (inside) markerInEditor++;
    else markerNodes++;
  }
  const turns = [...document.querySelectorAll('[data-message-author-role]')];
  const roles = turns.map(t => (t.getAttribute('data-message-author-role') || '')
    .slice(0, 12));
  const last = roles.length ? roles[roles.length - 1] : null;
  const buttons = [...document.querySelectorAll('button')].filter(shown);
  const aria = b => (((b.getAttribute('aria-label') || '') + ' ' +
    (b.getAttribute('data-testid') || '')).toLowerCase());
  const sending = buttons.filter(b => /stop sending|send message/.test(aria(b))).length;
  return {
    editor_count: Math.min(99, editors.length),
    editor_length: Math.min(9999, editorText.length),
    editor_has_marker: editorText.includes(MARKER),
    transcript_marker_nodes: Math.min(999, markerNodes),
    editor_marker_nodes: Math.min(99, markerInEditor),
    turn_count: Math.min(9999, turns.length),
    last_role: last,
    last_role_is_assistant: last === 'assistant',
    stop_sending_buttons: Math.min(99, sending),
    origin_valid: location.origin === 'https://chatgpt.com',
    path_is_conversation: /\\/c\\/[0-9a-f-]{32,36}\\/?$/.test(location.pathname)
  };
})()""" % json.dumps(MARKER, ensure_ascii=False)


def main():
    module = residual_module()
    helpers = runpy.run_path(str(Path(os.environ["AE_ADMIN_SCRIPT_DIR"]) /
        "web18_verify_browser_session.py"), run_name="web18_cdp_helpers")
    local_pages = helpers["local_pages"]
    safe_target = helpers["safe_target"]
    evaluate = helpers["cdp_read_only_evaluate"]
    routes = {}
    for agent_id, conversation_id in rows(
            "SELECT agent_id,conversation_id FROM ae_chatgpt_routes "
            "WHERE owner_id=? AND project_id=? ORDER BY revision DESC",
            (OWNER, PROJECT)):
        routes.setdefault(agent_id, conversation_id)
    report = {"routes": {}, "chats": {}}
    for agent_id, conversation_id in sorted(routes.items()):
        report["routes"][agent_id] = {"conversation_id": conversation_id}
    for page in local_pages():
        url = page.get("url")
        if not isinstance(url, str):
            continue
        agent_id = next((key for key, value in routes.items()
                         if "/c/" + value in url), None)
        if agent_id is None:
            continue
        target = safe_target(page)
        if target is None:
            continue
        facts = evaluate(target, DELIVERY_JS)
        if type(facts) is not dict:
            raise RuntimeError("DELIVERY_FACTS_UNVERIFIED")
        facts["agent_id"] = agent_id
        report["chats"][agent_id] = facts
    report["probe_only"] = True
    print("CHAT_DELIVERY_PROBE " + json.dumps(report, sort_keys=True,
                                              ensure_ascii=False))
main()
'''


def main():
    request = os.environ.get("AE_REQUEST_ID", "")
    if (os.geteuid() != 0 or not re.fullmatch("[0-9a-f]{40}",
            os.environ.get("AE_EXPECTED_CURRENT", ""))
            or not re.fullmatch("[0-9a-f]{32}", request)):
        raise RuntimeError("OWNER_ADMIN_REQUEST_REQUIRED")
    if os.readlink(ROOT / "current") != "releases/" + CORE:
        raise RuntimeError("CORE_CHANGED_HOLD")
    unit_bytes = UNIT_PATH.read_bytes().decode("utf-8", "replace")
    standard = [line.strip() for line in unit_bytes.splitlines()
                if line.strip().startswith(("StandardOutput=",
                                            "StandardError="))]
    journal = subprocess.run(["/usr/bin/journalctl", "-u", UNIT, "--no-pager",
        "-n", "2000", "-o", "cat"], capture_output=True, timeout=120)
    lines = journal.stdout.decode("utf-8", "replace").splitlines()
    hold_codes = [line.strip() for line in lines
                  if line.strip().startswith("AE_DISPATCH_HOLD ")]
    report = {
        "unit_standard_output": standard or ["default"],
        "journal_lines": len(lines),
        "journal_has_dispatch_holds": bool(hold_codes),
        "dispatch_hold_codes": hold_codes[-10:],
        "journal_tail_codes": [line.strip() for line in lines[-5:]
                               if re.fullmatch(r"[A-Z0-9_]{1,60}", line.strip())],
    }
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "HOME": str(STATE), "AE_REQUEST_ID": request,
           "AE_ADMIN_SCRIPT_DIR": str(Path(__file__).resolve().parent),
           "AE_ADMIN_SOURCE_DIR": str(Path(__file__).resolve().parents[2])}
    result = subprocess.run(["/usr/bin/python3", "-I", "-c", CHILD], env=env,
        capture_output=True, timeout=300)
    (Path(os.environ["AE_EVIDENCE"]) / "chat-delivery-stderr").write_bytes(
        result.stderr)
    if result.returncode:
        report["child_failed"] = True
    else:
        line = next((x for x in result.stdout.decode().splitlines()
                     if x.startswith("CHAT_DELIVERY_PROBE ")), None)
        if line is None:
            raise RuntimeError("LIVE_RECEIPT_MISSING")
        report["chats"] = json.loads(line[len("CHAT_DELIVERY_PROBE "):])
    print("CHAT_DELIVERY_DIAG " + json.dumps(report, sort_keys=True,
                                             ensure_ascii=False), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("CHAT_DELIVERY_DIAG HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
