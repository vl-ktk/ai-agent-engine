"""Read-only probe of the live ChatGPT composers of GPT1 and GPT2.

The probe answers one question: why did the last owner-admitted chains stop
with NOT_SENT? It only reads the DOM of the two already routed conversations
through the local CDP read helper and reports bounded booleans and counters:
whether the editor is empty, whether the residual draft is our own prompt,
whether the chat is still generating, and whether the prompt of an uncertain
delivery is present in the conversation transcript.

Nothing is clicked, typed, sent, cleared, granted, changed or deleted. No
conversation text, no URL, no capability and no credential leaves Chromium:
only counts and booleans are published.
"""
import json
import os
from pathlib import Path
import re
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
VERSION = "0.3.72a0"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
OWNER_ID = "vl-ktk"
PROJECT_ID = "ai-agent-engine"

CHILD = r'''
import json, os, runpy, sqlite3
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


def expression(ids):
    return """(() => {
      const IDS = """ + json.dumps(ids) + """;
      const MARKER = """ + json.dumps(MARKER) + """;
      const shown = e => !!e && e.getClientRects().length > 0 &&
        getComputedStyle(e).visibility !== 'hidden';
      const editors = [...document.querySelectorAll(
        '[contenteditable="true"][role="textbox"]')].filter(shown);
      const editor = editors.length === 1 ? editors[0] : null;
      const editorText = editor ? (editor.innerText || '') : '';
      const trimmed = editorText.trim();
      const buttons = [...document.querySelectorAll('button')].filter(shown);
      const aria = b => (((b.getAttribute('aria-label') || '') + ' ' +
        (b.getAttribute('data-testid') || '')).toLowerCase());
      const stop = buttons.filter(b =>
        /stop generating|остановить генерац/.test(aria(b))).length;
      const cont = buttons.filter(b =>
        /continue generating|продолжить генерац/.test(aria(b))).length;
      const send = buttons.filter(b => /send|отправ/.test(aria(b)));
      const inEditor = n => !!n.parentElement &&
        !!n.parentElement.closest('[contenteditable="true"]');
      const walker = document.createTreeWalker(
        document.body, NodeFilter.SHOW_TEXT);
      let n = 0;
      let transcriptMarker = 0;
      const transcriptIds = {};
      const editorIds = {};
      while (walker && n < 8000) {
        const node = walker.nextNode();
        if (!node) break;
        n++;
        const value = node.nodeValue || '';
        if (!value) continue;
        const inside = inEditor(node);
        if (!inside && value.includes(MARKER)) transcriptMarker++;
        for (const id of IDS) {
          if (!value.includes(id)) continue;
          if (inside) {
            if (!(id in editorIds)) editorIds[id] = true;
          } else if (!(id in transcriptIds)) {
            transcriptIds[id] = true;
          }
        }
      }
      return {
        editor_count: Math.min(99, editors.length),
        editor_text_length: Math.min(9999, trimmed.length),
        editor_empty: editor ? trimmed.length === 0 : null,
        editor_is_our_prompt: editor ? trimmed.startsWith(MARKER) : null,
        editor_has_task_read: editor ? trimmed.includes('task_read') : null,
        stop_generating_buttons: Math.min(99, stop),
        continue_generating_buttons: Math.min(99, cont),
        send_button_count: Math.min(99, send.length),
        send_button_enabled: send.some(b => !b.disabled),
        transcript_marker_nodes: Math.min(99, transcriptMarker),
        transcript_our_prompt_ids: transcriptIds,
        editor_our_prompt_ids: editorIds,
        role_message_count: Math.min(999, document.querySelectorAll(
          '[data-message-author-role]').length),
        origin_valid: location.origin === 'https://chatgpt.com',
        path_is_conversation: /\\/c\\/[0-9a-f-]{32,36}\\/?$/.test(location.pathname)
      };
    })()"""


def main():
    helpers = runpy.run_path(str(Path(os.environ["AE_ADMIN_SCRIPT_DIR"]) /
        "web18_verify_browser_session.py"), run_name="web18_cdp_helpers")
    local_pages = helpers["local_pages"]
    safe_target = helpers["safe_target"]
    evaluate = helpers["cdp_read_only_evaluate"]
    routes = {}
    for agent_id, conversation_id, project_id in rows(
            "SELECT agent_id,conversation_id,chatgpt_project_id FROM "
            "ae_chatgpt_routes WHERE owner_id=? AND project_id=? ORDER BY revision DESC",
            (OWNER, PROJECT)):
        routes.setdefault(agent_id, (conversation_id, project_id))
    recent = [row[0] for row in rows(
        "SELECT task_id FROM ae_task_assignments WHERE owner_id=? AND project_id=? "
        "ORDER BY rowid DESC LIMIT 16", (OWNER, PROJECT))]
    pages = local_pages()
    report = {"routes": {}, "targets": 0, "conversation_targets": 0}
    for agent_id, (conversation_id, project_id) in sorted(routes.items()):
        report["routes"][agent_id] = {"conversation_id": conversation_id,
                                      "chatgpt_project_id": project_id}
    seen = {}
    for page in pages:
        url = page.get("url")
        if not isinstance(url, str):
            continue
        match = re.search(r"/c/([0-9a-f-]{32,36})", url)
        if not match:
            continue
        conversation_id = match.group(1)
        agent_id = next((key for key, value in routes.items()
                         if value[0] == conversation_id), None)
        if agent_id is None:
            continue
        target = safe_target(page)
        if target is None:
            continue
        report["conversation_targets"] += 1
        facts = evaluate(target, expression(recent))
        facts["agent_id"] = agent_id
        facts["route_matches"] = True
        seen[agent_id] = facts
    report["composers"] = seen
    report["probe_only"] = True
    print("COMPOSER_PROBE " + json.dumps(report, sort_keys=True, ensure_ascii=False))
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
    interpreter = APP / "current" / "venv/bin/python"
    version = subprocess.run([str(interpreter), "-I", "-c",
        "from importlib.metadata import version; print(version('ai-agent-engine'))"],
        capture_output=True, timeout=60, check=True).stdout.decode().strip()
    if version != VERSION:
        raise RuntimeError("ADDON_VERSION_HOLD")
    unit = subprocess.run(["/usr/bin/systemctl", "show", UNIT, "--no-pager",
        "--property=ActiveState"], capture_output=True, text=True,
        timeout=20, check=True).stdout
    fields = dict(line.split("=", 1) for line in unit.splitlines() if "=" in line)
    if fields.get("ActiveState") != "active":
        raise RuntimeError("BROWSER_SERVICE_HOLD")
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "HOME": str(STATE), "AE_REQUEST_ID": request,
           "AE_ADMIN_SCRIPT_DIR": str(Path(__file__).resolve().parent)}
    result = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
        "/usr/bin/python3", "-I", "-c", CHILD], env=env, capture_output=True,
        timeout=300)
    (Path(os.environ["AE_EVIDENCE"]) / "composer-probe-stderr").write_bytes(
        result.stderr)
    if result.returncode:
        kinds = re.findall(rb"([A-Za-z_.]*(?:Error|Exception)): ", result.stderr)
        print("COMPOSER_PROBE HOLD_CHILD_FAILED_" +
              (kinds[-1].decode().replace(".", "_") if kinds else "UNKNOWN"),
              flush=True)
        raise SystemExit(1)
    line = next((x for x in result.stdout.decode().splitlines()
                 if x.startswith("COMPOSER_PROBE ")), None)
    if line is None:
        raise RuntimeError("LIVE_RECEIPT_MISSING")
    print(line, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("COMPOSER_PROBE HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
