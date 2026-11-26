"""Isolated MCP Apps capability probe; never imported by the live runtime.

Expose only a harmless UI resource and its render tool. No task store, browser
driver, credentials, external HTTP requests, or automatic service startup.
"""
from mcp.server import MCPServer
from mcp.types import ToolAnnotations

URI = "ui://aie/activation-probe.html"
MESSAGE = "AIE_NATIVE_UI_PROBE: reply exactly AIE_NATIVE_UI_OK"
HTML = r"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Agent Engine activation probe</title>
<body>
<h3>One-message activation test</h3>
<p>With your explicit permission, send the following visible message once in this current chat after three seconds. No other chats are targeted.</p>
<pre id="prompt">AIE_NATIVE_UI_PROBE: reply exactly AIE_NATIVE_UI_OK</pre>
<button id="arm" disabled>Authorize and send one message after 3 seconds</button>
<button id="cancel" disabled>Cancel</button>
<p id="status" role="status">Connecting to the app host...</p>
<script>
"use strict";
const arm = document.getElementById("arm");
const cancel = document.getElementById("cancel");
const status = document.getElementById("status");
const prompt = document.getElementById("prompt").textContent;
let pending = new Map(), nextId = 1, timer = null, used = false, ready = false;
function request(method, params) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    const deadline = setTimeout(() => {
      pending.delete(id);
      reject(new Error("HOST_TIMEOUT_UNKNOWN"));
    }, 15000);
    pending.set(id, {resolve, reject, deadline});
    window.parent.postMessage({jsonrpc:"2.0", id, method, params}, "*");
  });
}
window.addEventListener("message", event => {
  if (event.source !== window.parent) return;
  const m = event.data;
  if (!m || m.jsonrpc !== "2.0" || !pending.has(m.id)) return;
  const p = pending.get(m.id);
  pending.delete(m.id); clearTimeout(p.deadline);
  if (m.error) p.reject(new Error("HOST_REJECTED"));
  else p.resolve(m.result);
});
async function initialize() {
  if (window.parent === window) { status.textContent = "No MCP Apps host."; return; }
  try {
    const info = await request("ui/initialize", {
      protocolVersion:"2026-01-26", appInfo:{name:"AIE activation probe",version:"0.1.0"}, appCapabilities:{}
    });
    window.parent.postMessage({jsonrpc:"2.0",method:"ui/notifications/initialized",params:{}}, "*");
    if (!info?.hostCapabilities?.message?.text) {
      status.textContent = "Host does not advertise text messages. STOP."; return;
    }
    ready = true; arm.disabled = false;
    status.textContent = "Text messaging advertised. Awaiting explicit authorization.";
  } catch (e) { status.textContent = e.message + ". STOP."; }
}
arm.addEventListener("click", event => {
  if (!event.isTrusted || !ready || used) return;
  used = true; arm.disabled = true; cancel.disabled = false;
  status.textContent = "One visible test message authorized. Cancel within 3 seconds.";
  timer = setTimeout(async () => {
    timer = null; cancel.disabled = true;
    status.textContent = "Requesting one message from the host...";
    try {
      const reply = await request("ui/message", {
        role:"user", content:[{type:"text",text:prompt}],
        _meta:{"openai/message":{target:"active",send:true}}
      });
      status.textContent = reply?.isError ? "Host refused. STOP." :
        "Host returned without error. Verify visible user message AND model reply. No retry.";
    } catch (e) { status.textContent = e.message + ". STOP. No retry."; }
  }, 3000);
});
cancel.addEventListener("click", () => {
  if (timer !== null) {clearTimeout(timer); timer = null; cancel.disabled = true;
    status.textContent = "Cancelled. Reload only for a separately authorized test.";}
});
window.addEventListener("pagehide", () => { if (timer !== null) clearTimeout(timer); });
initialize();
</script>
</body></html>"""


def create_probe_mcp():
    server = MCPServer("AIE Native UI Message Probe")
    @server.resource(URI, mime_type="text/html;profile=mcp-app",
                     meta={"ui":{"csp":{"connectDomains":[],"resourceDomains":[]}}})
    def probe_resource() -> str:
        return HTML

    @server.tool(meta={"ui":{"resourceUri":URI}},
                 annotations=ToolAnnotations(readOnlyHint=True,openWorldHint=False))
    def render_activation_probe() -> str:
        """Render a one-message test; requires explicit user interaction in the panel."""
        return "Open the probe panel; no message has been sent. The owner may authorize one visible delayed test."
    return server
