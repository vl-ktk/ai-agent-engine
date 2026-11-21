"""Inspect the failed WEB-18 pre-send UI without clicking or sending.

In the verified empty owner project, type the fixed test draft, report only
booleans/counts about the editor and button, then clear the draft. No chat
messages, labels, secrets, or URLs are returned to GitHub Actions.
"""

from __future__ import annotations

import json
from pathlib import Path
import runpy
import time


def probe_js(prompt: str) -> str:
    return """(() => {
      const expected = """ + json.dumps(prompt) + """;
      const shown = e => !!e && e.getClientRects().length > 0 &&
        getComputedStyle(e).visibility !== 'hidden';
      const editors = [...document.querySelectorAll(
        '[contenteditable="true"][role="textbox"]')].filter(shown);
      const editor = editors.length === 1 ? editors[0] : null;
      const buttons = [...document.querySelectorAll('button')].filter(shown);
      const sendTestid = buttons.filter(b =>
        /send|submit/i.test(b.getAttribute('data-testid') || ''));
      const sendAria = buttons.filter(b =>
        /send|submit|отправ/i.test(b.getAttribute('aria-label') || ''));
      const composer = buttons.filter(b =>
        /composer/i.test(b.getAttribute('data-testid') || ''));
      const recognized = [...document.querySelectorAll(
        'button[data-testid="send-button"], button[aria-label="Send prompt"]')]
        .filter(shown);
      return {
        editor_count: Math.min(99, editors.length),
        editor_text_matches: !!editor && editor.innerText.trim() === expected,
        editor_content_matches: !!editor && editor.textContent.trim() === expected,
        editor_text_length: Math.min(999, editor ? editor.innerText.trim().length : 0),
        editor_focused: !!editor && document.activeElement === editor,
        editor_inside_form: !!editor && !!editor.closest('form'),
        send_testid_count: Math.min(99, sendTestid.length),
        send_aria_count: Math.min(99, sendAria.length),
        composer_button_count: Math.min(99, composer.length),
        recognized_send_count: Math.min(99, recognized.length),
        send_testid_enabled: sendTestid.some(e => !e.disabled),
        send_aria_enabled: sendAria.some(e => !e.disabled),
        recognized_send_enabled: recognized.some(e => !e.disabled),
        visible_form_count: Math.min(99, [...document.querySelectorAll('form')]
          .filter(shown).length)
      };
    })()"""


def validate(data) -> dict:
    counts = {"editor_count", "editor_text_length", "send_testid_count",
              "send_aria_count", "composer_button_count",
              "recognized_send_count", "visible_form_count"}
    bools = {"editor_text_matches", "editor_content_matches",
             "editor_focused", "editor_inside_form",
             "send_testid_enabled", "send_aria_enabled",
             "recognized_send_enabled"}
    if (type(data) is not dict or set(data) != counts | bools
            or any(type(data[k]) is not bool for k in bools)
            or any(type(data[k]) is not int or
                   not 0 <= data[k] <= (999 if k == "editor_text_length" else 99)
                   for k in counts)):
        raise RuntimeError("unexpected privacy-bounded draft check")
    return data


def main() -> None:
    nav = runpy.run_path(str(Path(__file__).with_name(
        "web18_open_project_tab.py")), run_name="web18_navigation_guards")
    smoke = runpy.run_path(str(Path(__file__).with_name(
        "web18_once_live_smoke.py")), run_name="web18_draft_helpers")
    nav["baseline"]()
    funcs = nav["helpers"]()
    tabs = funcs["local_pages"]()
    owner = [p for p in tabs if type(p.get("url")) is str and
             p["url"].startswith("https://chatgpt.com/g/" + smoke["PROJECT_ID"])
             and p["url"].split("?", 1)[0].endswith("/project")
             and funcs["safe_target"](p)]
    if len(tabs) > 8 or len(owner) != 1:
        raise RuntimeError("not exactly one owner project; HOLD")
    ws = funcs["safe_target"](owner[0])
    if smoke["evaluate"](ws, funcs, smoke["focus_js"]()) is not True:
        raise RuntimeError("owner project model or blank editor changed; HOLD")
    smoke["cdpcall"](ws, "Input.insertText", {"text": smoke["PROMPT"]}, funcs)
    time.sleep(1)
    inspection = validate(smoke["evaluate"](
        ws, funcs, probe_js(smoke["PROMPT"])))
    cleared = smoke["evaluate"](ws, funcs, smoke["clear_draft_js"]())
    nav["baseline"]()
    print("WEB18_DRAFT_DIAGNOSTIC " + json.dumps({
        "status": "DRAFT_PROBE_COMPLETE" if cleared is True else
                  "DRAFT_CLEANUP_UNVERIFIED",
        "editor_and_button": inspection,
        "draft_cleared": cleared is True,
        "browser_send": False,
        "production_unchanged": True,
        "raw_text_and_secrets_not_logged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
