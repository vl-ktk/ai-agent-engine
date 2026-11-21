"""Read-only triage of the one uncertain WEB-18 ChatGPT submission.

No second send, no navigation. Inspect only the newly created owner-project
conversation and return bounded DOM counts and comparisons to the known test
token. Raw conversation/URLs/cookies never leave Chromium.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import runpy
from urllib.parse import urlsplit


PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
ACK = "WEB18_OK_7f4e97d3c218"


def conversation_path(url: str) -> bool:
    if type(url) is not str:
        return False
    try:
        p = urlsplit(url)
    except ValueError:
        return False
    base = "/g/" + PROJECT_ID
    return (p.scheme == "https" and p.netloc == "chatgpt.com"
            and (p.path.startswith(base + "-") or p.path.startswith(base + "/"))
            and re.search(r"/c/[0-9a-f-]{32,36}/?$", p.path) is not None)


def expression() -> str:
    return """(() => {
      const token='WEB18_OK_7f4e97d3c218';
      const main=document.querySelector('main');
      const body=main ? main.innerText : '';
      const count=(body.split(token).length-1);
      const walker=main ? document.createTreeWalker(main,NodeFilter.SHOW_TEXT) : null;
      let n=0,promptNodes=0,ackNodes=0,standaloneAckNodes=0,editorAckNodes=0;
      while(walker && n<4000) {
        const node=walker.nextNode();if(!node)break;n++;
        const v=node.nodeValue||'';
        if(v.includes(token)) {
          ackNodes++;
          if(v.includes('This is an authorized one-message connection check'))
            promptNodes++;
          if(v.trim()===token)standaloneAckNodes++;
          if(node.parentElement && node.parentElement.closest('[contenteditable="true"]'))
            editorAckNodes++;
        }
      }
      const shown=e=>!!e && e.getClientRects().length>0 &&
        getComputedStyle(e).visibility!=='hidden';
      return {
        origin_valid:location.origin==='https://chatgpt.com',
        route_is_conversation:/\\/c\\/[0-9a-f-]{32,36}\\/?$/.test(location.pathname),
        main_present:!!main,
        main_visible:shown(main),
        main_chars:Math.min(9999,body.length),
        marker_occurrences:Math.min(99,count),
        ack_text_nodes:Math.min(99,ackNodes),
        prompt_text_nodes:Math.min(99,promptNodes),
        standalone_ack_text_nodes:Math.min(99,standaloneAckNodes),
        editor_ack_text_nodes:Math.min(99,editorAckNodes),
        test_prompt_visible:body.includes('This is an authorized one-message connection check'),
        app_root:!!document.querySelector('#__next,#root,#app'),
        role_message_count:Math.min(99,document.querySelectorAll(
          '[data-message-author-role]').length),
        testid_turn_count:Math.min(99,document.querySelectorAll(
          '[data-testid*="conversation-turn"]').length),
        message_id_count:Math.min(99,document.querySelectorAll('[data-message-id]').length),
        article_count:Math.min(99,document.querySelectorAll('article').length),
        editor_count:Math.min(99,document.querySelectorAll(
          '[contenteditable="true"][role="textbox"]').length),
        challenge_visible:/just a moment|attention required|checking your browser/i
          .test(document.title),
        error_alert:!!document.querySelector('[role="alert"]'),
        document_ready:document.readyState==='complete'
      };
    })()"""


def validate(value) -> dict:
    booleans = {"origin_valid", "route_is_conversation", "main_present",
                "main_visible", "test_prompt_visible", "app_root",
                "challenge_visible", "error_alert", "document_ready"}
    counts = {"main_chars", "marker_occurrences", "role_message_count",
              "testid_turn_count", "message_id_count", "article_count",
              "editor_count", "ack_text_nodes", "prompt_text_nodes",
              "standalone_ack_text_nodes", "editor_ack_text_nodes"}
    if (type(value) is not dict or set(value) != booleans | counts
            or any(type(value[k]) is not bool for k in booleans)
            or any(type(value[k]) is not int or
                   not 0 <= value[k] <= (9999 if k == "main_chars" else 99)
                   for k in counts)):
        raise RuntimeError("unexpected sanitized conversation DOM shape")
    return value


def main() -> None:
    nav = runpy.run_path(str(Path(__file__).with_name(
        "web18_open_project_tab.py")), run_name="web18_navigation_guards")
    nav["baseline"]()
    funcs = nav["helpers"]()
    pages = funcs["local_pages"]()
    targets = [funcs["safe_target"](p) for p in pages
               if conversation_path(p.get("url")) and funcs["safe_target"](p)]
    if len(pages) > 8 or len(targets) != 1:
        raise RuntimeError("exactly one created owner test chat required; HOLD")
    observed = validate(funcs["cdp_read_only_evaluate"](
        targets[0], expression()))
    nav["baseline"]()
    print("WEB18_POSTSEND_READONLY " + json.dumps({
        "status": "OWNER_CONVERSATION_OBSERVED",
        "ui": observed,
        "browser_send": False,
        "browser_navigation": False,
        "no_retry": True,
        "raw_urls_and_text_not_logged": True,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
