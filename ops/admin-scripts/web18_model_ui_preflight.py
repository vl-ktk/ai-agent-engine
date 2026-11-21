"""Read only the active model and reasoning controls of the verified project.

Only short ASCII labels of the specifically identified model-switcher button
are returned; no conversation, profile, prompt or arbitrary DOM text is logged.
"""

from __future__ import annotations

import json
from pathlib import Path
import runpy


def expression() -> str:
    return """(() => {
      const id = 'g-p-6afb16c6a7e4819188b93bda33bccf59';
      const prefix = '/g/' + id;
      const owned = location.pathname === prefix ||
        location.pathname.startsWith(prefix + '-') ||
        location.pathname.startsWith(prefix + '/');
      const shown = e => !!e && e.getClientRects().length > 0 &&
        getComputedStyle(e).visibility !== 'hidden';
      const safeLabel = s => typeof s === 'string' && s.length <= 70 &&
        /^[A-Za-z0-9 ._+:/-]*$/.test(s.trim()) ? s.trim() : null;
      const models = [...document.querySelectorAll(
        'button[data-testid*="model"], button[aria-label*="model"]')]
        .filter(shown);
      const model = models.length === 1 ? models[0] : null;
      const composer = [...document.querySelectorAll(
        '[contenteditable="true"][role="textbox"]')].filter(shown);
      const editor = composer.length === 1 ? composer[0] : null;
      const buttons = [...document.querySelectorAll('button')].filter(shown);
      const buttonText = e => (e.innerText || '').trim();
      return {
        owner_project_page: owned && location.pathname.endsWith('/project'),
        model_control_count: Math.min(models.length, 99),
        model_control_label: model ? safeLabel(buttonText(model)) : null,
        model_control_aria: model ? safeLabel(model.getAttribute('aria-label')) : null,
        model_testid_recognized: !!model &&
          /^[A-Za-z0-9_-]{1,80}$/.test(model.getAttribute('data-testid') || ''),
        editor_count: Math.min(composer.length, 99),
        editor_blank: !!editor && editor.innerText.trim().length === 0,
        existing_messages: Math.min(document.querySelectorAll(
          '[data-message-author-role="assistant"], ' +
          '[data-message-author-role="user"]').length, 99),
        visible_thinking_control: buttons.some(e =>
          /^(thinking|extended thinking|глубокое рассуждение)$/i.test(buttonText(e))),
        visible_instant_control: buttons.some(e =>
          /^(instant|быстрый)$/i.test(buttonText(e))),
        visible_auto_control: buttons.some(e =>
          /^(auto|авто)$/i.test(buttonText(e))),
        visible_effort_aria_control: buttons.some(e =>
          /reasoning|thinking time|effort/i.test(e.getAttribute('aria-label') || '')),
        title_challenge: /just a moment|attention required|checking your browser/i
          .test(document.title)
      };
    })()"""


def validate(result) -> dict:
    bool_keys = {"owner_project_page", "model_testid_recognized",
                 "editor_blank", "visible_thinking_control",
                 "visible_instant_control", "visible_auto_control",
                 "visible_effort_aria_control", "title_challenge"}
    count_keys = {"model_control_count", "editor_count", "existing_messages"}
    text_keys = {"model_control_label", "model_control_aria"}
    if (type(result) is not dict or set(result) !=
            bool_keys | count_keys | text_keys
            or any(type(result[k]) is not bool for k in bool_keys)
            or any(type(result[k]) is not int or not 0 <= result[k] <= 99
                   for k in count_keys)
            or any(result[k] is not None and
                   (type(result[k]) is not str or len(result[k]) > 70 or
                    not result[k].isascii()) for k in text_keys)):
        raise RuntimeError("unexpected model UI probe payload")
    return result


def main() -> None:
    navigation = runpy.run_path(str(Path(__file__).with_name(
        "web18_open_project_tab.py")), run_name="web18_navigation_guards")
    navigation["baseline"]()
    funcs = navigation["helpers"]()
    tabs = funcs["local_pages"]()
    if len(tabs) > 8:
        raise RuntimeError("too many owner browser tabs; HOLD")
    results = []
    for page in tabs:
        ws = funcs["safe_target"](page)
        if ws:
            item = validate(funcs["cdp_read_only_evaluate"](ws, expression()))
            if item["owner_project_page"]:
                results.append(item)
    navigation["baseline"]()
    ready = (len(results) == 1 and results[0]["model_control_count"] == 1
             and results[0]["editor_count"] == 1 and results[0]["editor_blank"]
             and results[0]["existing_messages"] == 0
             and not results[0]["title_challenge"])
    print("WEB18_MODEL_PREFLIGHT " + json.dumps({
        "status": "EMPTY_OWNER_PROJECT_COMPOSER_READY" if ready else
                  "MODEL_PREFLIGHT_HOLD",
        "owner_project_tabs": results,
        "browser_navigation": False,
        "browser_send": False,
        "production_unchanged": True,
        "messages_and_secrets_not_logged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
