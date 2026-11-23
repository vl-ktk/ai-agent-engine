"""Read-only verification of the existing WEB-18 owner Chromium session.

No cookies, tokens, credentials, page text or chat messages are read. A bounded
local Chrome DevTools query returns only UI booleans and route *categories*.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
from urllib.parse import urlsplit


EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ROOT = Path("/opt/ai-agent-engine")
PORT = 9222
PERSISTENT_UNIT = "ae-web18-chromium.service"
GUI_UNITS = (
    "aeweb18-cde71037-xorg.service",
    "aeweb18-cde71037-openbox.service",
    "aeweb18-cde71037-chromium.service",
)
BASELINE_UNITS = ("ae-controller.service", "ae-backup.timer",
                  "ae-host-check.timer")


def command(args: list[str]) -> bool:
    try:
        return subprocess.run(args, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=10,
                              check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def baseline() -> None:
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[a-f0-9]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner inspection required")
    if os.readlink(ROOT / "current") != "releases/" + EXPECTED:
        raise RuntimeError("active controller changed; HOLD")
    if not all(command(["/usr/bin/systemctl", "is-active", "--quiet", unit])
               for unit in BASELINE_UNITS):
        raise RuntimeError("production health changed; HOLD")


def local_pages() -> list[dict]:
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    try:
        connection.request("GET", "/json/list")
        response = connection.getresponse()
        body = response.read(65537)
        if response.status != 200 or len(body) > 65536:
            raise RuntimeError("local CDP target inventory unavailable")
        data = json.loads(body)
        if type(data) is not list or len(data) > 32:
            raise RuntimeError("unexpected CDP target inventory")
        return [p for p in data if type(p) is dict and p.get("type") == "page"]
    finally:
        connection.close()


def safe_target(page: dict) -> str | None:
    """Return only a verified loopback WS URL; never print its target id."""
    url = page.get("url")
    debugger = page.get("webSocketDebuggerUrl")
    if type(url) is not str or type(debugger) is not str:
        return None
    parsed = urlsplit(url)
    ws = urlsplit(debugger)
    if (parsed.scheme != "https" or parsed.netloc != "chatgpt.com"
            or ws.scheme != "ws" or ws.netloc != "127.0.0.1:9222"
            or not re.fullmatch(r"/devtools/page/[A-Za-z0-9-]{8,100}", ws.path)
            or ws.query or ws.fragment):
        return None
    return debugger


def read_exact(stream, length: int) -> bytes:
    data = stream.read(length)
    if data is None or len(data) != length:
        raise RuntimeError("incomplete local CDP frame")
    return data


def send_frame(sock: socket.socket, payload: bytes) -> None:
    # Current fixed, audited UI selector probe serializes to over 4 KiB.
    # Permit bounded protocol frames, never arbitrary-size CDP commands.
    if len(payload) > 8192:
        raise RuntimeError("CDP request too large")
    mask = os.urandom(4)
    header = b"\x81"
    if len(payload) < 126:
        header += bytes((0x80 | len(payload),))
    else:
        header += b"\xfe" + struct.pack("!H", len(payload))
    masked = bytes(ch ^ mask[i % 4] for i, ch in enumerate(payload))
    sock.sendall(header + mask + masked)


def receive_frame(stream) -> dict | None:
    first, second = read_exact(stream, 2)
    if first & 0x80 == 0 or second & 0x80:
        raise RuntimeError("unexpected Chrome CDP framing")
    opcode = first & 15
    length = second & 127
    if length == 126:
        length = struct.unpack("!H", read_exact(stream, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", read_exact(stream, 8))[0]
    if length > 65536:
        raise RuntimeError("CDP response too large")
    payload = read_exact(stream, length)
    if opcode in (8, 9, 10):
        return None
    if opcode != 1:
        raise RuntimeError("unexpected Chrome CDP opcode")
    result = json.loads(payload)
    return result if type(result) is dict else None


def cdp_read_only_evaluate(websocket_url: str, expression: str):
    """Run a fixed, source-reviewed selector expression on local Chromium."""
    parsed = urlsplit(websocket_url)
    if (parsed.scheme != "ws" or parsed.netloc != "127.0.0.1:9222"
            or not re.fullmatch(r"/devtools/page/[A-Za-z0-9-]{8,100}", parsed.path)
            or parsed.query or parsed.fragment):
        raise RuntimeError("untrusted local CDP evaluation target")
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    expected_accept = base64.b64encode(hashlib.sha1(
        (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")
    ).digest()).decode("ascii")
    with socket.create_connection(("127.0.0.1", PORT), timeout=8) as sock:
        sock.settimeout(8)
        with sock.makefile("rb") as stream:
            request = (f"GET {parsed.path} HTTP/1.1\r\n"
                       f"Host: 127.0.0.1:{PORT}\r\n"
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
                    raise RuntimeError("invalid local CDP upgrade")
                name, value = line.split(b":", 1)
                headers[name.decode("ascii").lower()] = value.strip().decode("ascii")
            if (b" 101 " not in status or headers.get("sec-websocket-accept")
                    != expected_accept):
                raise RuntimeError("local CDP websocket refused inspection")
            payload = {"id": 918, "method": "Runtime.evaluate", "params": {
                "expression": expression, "returnByValue": True,
                "awaitPromise": False, "silent": True}}
            send_frame(sock, json.dumps(payload).encode("utf-8"))
            for _ in range(24):
                reply = receive_frame(stream)
                if reply is None or reply.get("id") != 918:
                    continue
                if "exceptionDetails" in reply.get("result", {}):
                    raise RuntimeError("local CDP selector expression failed")
                return reply.get("result", {}).get("result", {}).get("value")
    raise RuntimeError("local CDP UI verification timed out")


def probe_ui(websocket_url: str) -> dict:
    """Evaluate only selector presence/visibility, without page text."""
    expression = """(() => {
      const shown = e => !!e && e.getClientRects().length > 0 &&
        getComputedStyle(e).visibility !== 'hidden';
      const match = selectors => selectors.some(s =>
        [...document.querySelectorAll(s)].some(shown));
      const editables = [...document.querySelectorAll(
        '[contenteditable="true"], textarea, [role="textbox"]')];
      const editor = editables.length === 1 ? editables[0] : null;
      const sendish = [...document.querySelectorAll(
        'button[data-testid*="send"], button[data-testid*="submit"], ' +
        'button[aria-label*="Send"], button[aria-label*="Отправить"]')];
      return {
        valid_origin: location.origin === 'https://chatgpt.com',
        home_route: location.pathname === '/',
        auth_route: /^\\/auth(\\/|$)/.test(location.pathname),
        project_route: location.pathname.includes('/g-p-') ||
          location.pathname.startsWith('/g/g-p-'),
        conversation_route: /\\/c\\/[0-9a-f-]{32,36}$/.test(location.pathname),
        title_chatgpt: document.title === 'ChatGPT',
        title_challenge: /just a moment|attention required|checking your browser/i
          .test(document.title),
        title_login: /log in|sign in|welcome back/i.test(document.title),
        app_root_present: !!document.querySelector('#__next, #root, #app'),
        main_present: !!document.querySelector('main'),
        nav_present: !!document.querySelector('nav'),
        challenge_marker_present: !!document.querySelector(
          '#challenge-running, #cf-challenge-running, [id^="cf-chl"]'),
        generic_editable_count: Math.min(99, document.querySelectorAll(
          '[contenteditable="true"], textarea, [role="textbox"]').length),
        generic_editor_visible: shown(editor),
        editor_is_div: !!editor && editor.tagName === 'DIV',
        editor_role_textbox: !!editor && editor.getAttribute('role') === 'textbox',
        editor_data_lexical: !!editor && editor.hasAttribute('data-lexical-editor'),
        editor_inside_form: !!editor && !!editor.closest('form'),
        editor_is_prosemirror: !!editor && editor.classList.contains('ProseMirror'),
        sendish_button_count: Math.min(99, sendish.length),
        sendish_button_visible: sendish.some(shown),
        sendish_button_disabled: sendish.some(e => e.disabled === true),
        project_sidebar_links: Math.min(99, document.querySelectorAll(
          'a[href*="/g/g-p-"], a[href*="/project/"]').length),
        current_engine_project_link: !!document.querySelector(
          'a[href*="g-p-6afb16c6a7e4819188b93bda33bccf59"]'),
        model_controls: Math.min(99, document.querySelectorAll(
          'button[data-testid*="model"], button[aria-label*="model"]').length),
        new_chat_named_controls: Math.min(99, document.querySelectorAll(
          'button[aria-label="New chat"], a[aria-label="New chat"], ' +
          'button[aria-label="Новый чат"], a[aria-label="Новый чат"]').length),
        new_chat_testid_controls: Math.min(99, document.querySelectorAll(
          '[data-testid*="new-chat"], [data-testid*="create-chat"]').length),
        project_new_chat_links: Math.min(99, document.querySelectorAll(
          'a[href*="/g/g-p-"][href*="/new"], ' +
          'a[href*="/project/"][href*="/new"]').length),
        form_count: Math.min(99, document.querySelectorAll('form').length),
        iframe_count: Math.min(99, document.querySelectorAll('iframe').length),
        button_count: Math.min(99, document.querySelectorAll('button').length),
        script_count: Math.min(99, document.querySelectorAll('script').length),
        user_menu_marker_present: !!document.querySelector(
          '[data-testid="profile-button"], [data-testid="user-menu-button"]'),
        composer_visible: match(['#prompt-textarea',
          '[data-testid="prompt-textarea"]',
          'div[contenteditable="true"][data-lexical-editor="true"]']),
        send_button_visible: match(['button[data-testid="send-button"]',
          'button[aria-label="Send prompt"]']),
        login_button_visible: match(['a[href*="/auth/login"]',
          'button[data-testid="login-button"]']),
        document_ready: document.readyState === 'complete'
      };
    })()"""
    result = cdp_read_only_evaluate(websocket_url, expression)
    integer_fields = {"generic_editable_count", "form_count", "iframe_count",
                      "button_count", "script_count", "sendish_button_count",
                      "project_sidebar_links", "model_controls",
                      "new_chat_named_controls", "new_chat_testid_controls",
                      "project_new_chat_links"}
    bool_fields = {
        "valid_origin", "home_route", "auth_route", "project_route",
        "conversation_route", "title_chatgpt", "title_challenge",
        "title_login", "app_root_present", "main_present", "nav_present",
        "challenge_marker_present", "user_menu_marker_present",
        "composer_visible", "send_button_visible", "login_button_visible",
        "document_ready", "generic_editor_visible", "editor_is_div",
        "editor_role_textbox", "editor_data_lexical", "editor_inside_form",
        "editor_is_prosemirror", "sendish_button_visible",
        "sendish_button_disabled", "current_engine_project_link"}
    if (type(result) is not dict or set(result) !=
            bool_fields | integer_fields
            or any(type(result[field]) is not bool for field in bool_fields)
            or any(type(result[field]) is not int or not 0 <= result[field] <= 99
                   for field in integer_fields)):
        raise RuntimeError("unexpected CDP UI verification response")
    return result


def main() -> None:
    baseline()
    # The original time-limited GUI units were later superseded by the
    # owner-authenticated persistent systemd Chromium. Read-only inspect both.
    persistent_running = command(["/usr/bin/systemctl", "is-active",
                                  "--quiet", PERSISTENT_UNIT])
    temporary_running = all(command(["/usr/bin/systemctl", "is-active",
                                     "--quiet", unit]) for unit in GUI_UNITS)
    running = persistent_running or temporary_running
    pages = local_pages() if running else []
    targets = [target for page in pages if (target := safe_target(page))]
    evidence = None
    for target in targets[:4]:
        result = probe_ui(target)
        if result["composer_visible"] and result["valid_origin"]:
            evidence = result
            break
        evidence = result
    baseline()
    result = {
        "status": ("CHATGPT_COMPOSER_VISIBLE" if evidence and
                   evidence["composer_visible"] and evidence["valid_origin"]
                   and not evidence["login_button_visible"] else
                   "LOGIN_NOT_VERIFIED"),
        "chromium_running": running,
        "persistent_browser_active": persistent_running,
        "chatgpt_tabs": len(targets),
        "ui": evidence,
        "production_unchanged": True,
        "credentials_or_page_text_read": False,
        "browser_send": False,
    }
    print("WEB18_BROWSER_SESSION_CHECK " + json.dumps(result,
          sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
