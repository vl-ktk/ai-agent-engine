"""One owner-approved real ChatGPT WEB-18 message in a *blank* Project.

No paid API, profile access, existing chat changes, release switch, or retry.
The only message is a fixed harmless test prompt; no reply text is logged.
All browser writes and the outcome are scoped to a verified live owner tab.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import socket
import time
from urllib.parse import urlsplit


PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
ACK = "WEB18_OK_7f4e97d3c218"
PROMPT = ("This is an authorized one-message connection check in the "
          "AI Agent Engine project. Reply with exactly this token and "
          "nothing else: " + ACK)
SELECTOR = '[contenteditable="true"][role="textbox"]'
MODEL = 'button[data-testid*="model"], button[aria-label*="model"]'
# The live 21.11.2026 draft probe found one enabled aria-labeled Send
# control, but neither legacy exact "Send prompt" nor data-testid="send-button".
# Still require precisely ONE visible enabled candidate at dispatch time.
SEND = ('button[data-testid="send-button"], '
        'button[aria-label*="Send"], button[aria-label*="Отправ"]')


def cdpcall(ws: str, method: str, params: dict, funcs: dict):
    """Bounded CDP call, restricted to this reviewed test's two commands."""
    if method not in ("Runtime.evaluate", "Input.insertText"):
        raise RuntimeError("unapproved CDP operation")
    p = urlsplit(ws)
    if (p.scheme != "ws" or p.netloc != "127.0.0.1:9222"
            or not re.fullmatch(r"/devtools/page/[A-Za-z0-9-]{8,100}", p.path)
            or p.query or p.fragment):
        raise RuntimeError("untrusted CDP target")
    if method == "Input.insertText" and params != {"text": PROMPT}:
        raise RuntimeError("unapproved browser input")
    if method == "Runtime.evaluate" and (
            set(params) != {"expression", "returnByValue", "silent"}
            or params["returnByValue"] is not True
            or params["silent"] is not True
            or type(params["expression"]) is not str):
        raise RuntimeError("unexpected browser evaluation options")
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    accept = base64.b64encode(hashlib.sha1(
        (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")
    ).digest()).decode("ascii")
    with socket.create_connection(("127.0.0.1", 9222), timeout=8) as sock:
        sock.settimeout(8)
        with sock.makefile("rb") as stream:
            request = (f"GET {p.path} HTTP/1.1\r\nHost: 127.0.0.1:9222\r\n"
                       "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                       f"Sec-WebSocket-Key: {key}\r\n"
                       "Sec-WebSocket-Version: 13\r\n\r\n")
            sock.sendall(request.encode("ascii"))
            status = stream.readline(1024)
            headers = {}
            for _ in range(32):
                line = stream.readline(2048)
                if line in (b"\r\n", b"\n"):
                    break
                if b":" not in line:
                    raise RuntimeError("unexpected CDP websocket header")
                name, value = line.split(b":", 1)
                headers[name.decode("ascii").lower()] = value.strip().decode("ascii")
            if b" 101 " not in status or headers.get("sec-websocket-accept") != accept:
                raise RuntimeError("CDP refused one-message test")
            funcs["send_frame"](sock, json.dumps({
                "id": 1818, "method": method, "params": params,
            }).encode("utf-8"))
            for _ in range(24):
                response = funcs["receive_frame"](stream)
                if response is None or response.get("id") != 1818:
                    continue
                if response.get("error") or response.get("result", {}).get(
                        "exceptionDetails"):
                    raise RuntimeError("browser rejected one-message operation")
                if method == "Input.insertText":
                    return True
                return response.get("result", {}).get("result", {}).get("value")
    raise RuntimeError("one-message browser operation timed out")


def evaluate(ws: str, funcs: dict, expression: str):
    return cdpcall(ws, "Runtime.evaluate", {
        "expression": expression, "returnByValue": True, "silent": True,
    }, funcs)


def common_js() -> str:
    return ("const id=" + json.dumps(PROJECT_ID) + ";"
            "const path=location.pathname;"
            "const owned=location.origin==='https://chatgpt.com' && "
            "(path==='/g/'+id || path.startsWith('/g/'+id+'-') || "
            "path.startsWith('/g/'+id+'/'));"
            "const visible=e=>!!e && e.getClientRects().length>0 && "
            "getComputedStyle(e).visibility!=='hidden';"
            "const editors=[...document.querySelectorAll(" + json.dumps(SELECTOR) + ")].filter(visible);"
            "const models=[...document.querySelectorAll(" + json.dumps(MODEL) + ")].filter(visible);"
            "const modelPin=models.length===1 && models[0].innerText.trim()==='Instant';"
            "const emptyChat=document.querySelectorAll('[data-message-author-role]').length===0;"
            "const challenge=/just a moment|attention required|checking your browser/i.test(document.title);"
            "const eligible=owned && path.endsWith('/project') && "
            "editors.length===1 && modelPin && emptyChat && !challenge;")


def focus_js() -> str:
    return "(()=>{" + common_js() + (
        "const blank=eligible && editors[0].innerText.trim().length===0;"
        "if(blank)editors[0].focus();return blank;})()")


def ready_to_send_js() -> str:
    return "(()=>{" + common_js() + (
        "const send=[...document.querySelectorAll(" + json.dumps(SEND) + ")].filter(visible);"
        "return eligible && editors[0].innerText.trim()===" + json.dumps(PROMPT) +
        " && send.length===1 && !send[0].disabled;})()")


def send_once_js() -> str:
    return "(()=>{" + common_js() + (
        "const send=[...document.querySelectorAll(" + json.dumps(SEND) + ")].filter(visible);"
        "if(!(eligible && editors[0].innerText.trim()===" + json.dumps(PROMPT) +
        " && send.length===1 && !send[0].disabled))return false;"
        "send[0].click();return true;})()")


def clear_draft_js() -> str:
    return "(()=>{" + common_js() + (
        "if(!eligible)return false;editors[0].focus();"
        "document.execCommand('selectAll',false,null);"
        "document.execCommand('delete',false,null);"
        "return editors[0].innerText.trim().length===0;})()")


def outcome_js() -> str:
    return "(()=>{" + (
        "const id=" + json.dumps(PROJECT_ID) + ";"
        "const path=location.pathname;"
        "const owned=location.origin==='https://chatgpt.com' && "
        "(path.startsWith('/g/'+id+'-') || path.startsWith('/g/'+id+'/'));"
        "const as=[...document.querySelectorAll('[data-message-author-role=assistant]')];"
        "const us=[...document.querySelectorAll('[data-message-author-role=user]')];"
        "const match=as.some(e=>(e.innerText||'').includes(" + json.dumps(ACK) + "));"
        "const stop=[...document.querySelectorAll('button[data-testid=stop-button]')].some(e=>e.getClientRects().length>0);"
        "return {owned:owned,assistant_count:Math.min(as.length,99),"
        "user_count:Math.min(us.length,99),ack_matched:match,"
        "generating:stop,conversation_route:/\\/c\\/[0-9a-f-]{32,36}\\/?$/.test(path)};})()")


def validate_outcome(value) -> dict:
    bool_keys = {"owned", "ack_matched", "generating", "conversation_route"}
    int_keys = {"assistant_count", "user_count"}
    if (type(value) is not dict or set(value) != bool_keys | int_keys
            or any(type(value[k]) is not bool for k in bool_keys)
            or any(type(value[k]) is not int or not 0 <= value[k] <= 99
                   for k in int_keys)):
        raise RuntimeError("unexpected sanitized reply observation")
    return value


def result(status: str, *, sent: bool, observed: dict | None = None) -> None:
    print("WEB18_SINGLE_LIVE_SMOKE " + json.dumps({
        "status": status,
        "send_clicked_once": sent,
        "response": observed,
        "model_ui_pin": "Instant",
        "project_id_pinned": True,
        "no_retry": True,
        "no_paid_api": True,
        "credentials_or_response_text_logged": False,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


def main() -> None:
    nav = runpy.run_path(str(Path(__file__).with_name(
        "web18_open_project_tab.py")), run_name="web18_navigation_guards")
    nav["baseline"]()
    funcs = nav["helpers"]()
    tabs = funcs["local_pages"]()
    matches = [p for p in tabs if type(p.get("url")) is str
               and p["url"].startswith("https://chatgpt.com/g/" + PROJECT_ID)
               and urlsplit(p["url"]).path.endswith("/project")
               and funcs["safe_target"](p)]
    if len(tabs) > 8 or len(matches) != 1:
        result("HOLD_WRONG_PROJECT_OR_TAB_COUNT", sent=False)
        return
    ws = funcs["safe_target"](matches[0])
    if evaluate(ws, funcs, focus_js()) is not True:
        result("HOLD_PROJECT_MODEL_OR_NONEMPTY_EDITOR", sent=False)
        return
    # CDP inserts text as a real editing operation, notifying ProseMirror.
    try:
        cdpcall(ws, "Input.insertText", {"text": PROMPT}, funcs)
        # React may render the Send button on the next update; wait without
        # modifying input or clicking anything during this bounded preflight.
        send_ready = False
        for _ in range(20):
            if evaluate(ws, funcs, ready_to_send_js()) is True:
                send_ready = True
                break
            time.sleep(0.25)
        if not send_ready:
            evaluate(ws, funcs, clear_draft_js())
            result("HOLD_DRAFT_NOT_SENDABLE", sent=False)
            return
        nav["baseline"]()
    except Exception:
        # No send call has happened; never assume browser input was harmless.
        result("HOLD_UNKNOWN_DRAFT_NO_SEND", sent=False)
        return
    # Exactly one click: any exception or uncertain outcome means HOLD, no retry.
    clicked = False
    try:
        clicked = evaluate(ws, funcs, send_once_js()) is True
    except Exception:
        result("HOLD_UNKNOWN_SEND", sent=True)
        return
    if not clicked:
        result("HOLD_SEND_BUTTON_CHANGED", sent=False)
        return
    observed = None
    try:
        deadline = time.monotonic() + 80
        while time.monotonic() < deadline:
            observed = validate_outcome(evaluate(ws, funcs, outcome_js()))
            if observed["owned"] and observed["ack_matched"] and (
                    observed["assistant_count"] >= 1 and
                    observed["user_count"] == 1 and
                    observed["conversation_route"] and not observed["generating"]):
                nav["baseline"]()
                result("LIVE_GPT_REPLY_CONFIRMED", sent=True, observed=observed)
                return
            time.sleep(1)
    except Exception:
        result("HOLD_UNKNOWN_RESPONSE", sent=True, observed=observed)
        return
    result("HOLD_RESPONSE_NOT_CONFIRMED", sent=True, observed=observed)


if __name__ == "__main__":
    main()
