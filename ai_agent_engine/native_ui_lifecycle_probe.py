"""Bounded, explicitly authorized panel liveness diagnostic.

No access to task data, no model message submission, no external network.
A successful server sample proves a live tool round trip, not chat activation.
"""
import time
from mcp.types import ToolAnnotations

URI = "ui://aie/panel-lifecycle-probe.html"
MARKER = "AIE_PANEL_SAMPLE"
HTML = r"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Agent Engine panel liveness</title>
<body>
<h3>Panel liveness diagnostic</h3>
<p>Authorize three server clock samples recorded in the diagnostic journal at 0, 10 and 30 seconds. You may switch tabs during the test. This does not send chat messages, access tasks or restart a closed panel.</p>
<button id="start" disabled>Start one 30-second diagnostic</button>
<button id="stop" disabled>Stop</button>
<p id="status" role="status">Connecting to host...</p>
<ol id="samples"></ol>
<script>
"use strict";
const start = document.getElementById("start");
const stop = document.getElementById("stop");
const status = document.getElementById("status");
const samples = document.getElementById("samples");
const offsets = [0, 10000, 30000];
const pending = new Map();
let runId = null;
let nextId = 1, timer = null, used = false, running = false, started = 0;
function request(method, params) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    const deadline = setTimeout(() => {
      pending.delete(id); reject(new Error("HOST_TIMEOUT"));
    }, 10000);
    pending.set(id, {resolve, reject, deadline});
    window.parent.postMessage({jsonrpc:"2.0",id,method,params}, "*");
  });
}
function halt(message) {
  running = false; start.disabled = true; stop.disabled = true;
  if (timer !== null) clearTimeout(timer);
  timer = null; status.textContent = message;
}
window.addEventListener("message", event => {
  if (event.source !== window.parent) return;
  const m = event.data;
  if (!m || m.jsonrpc !== "2.0") return;
  if (m.method === "ui/resource-teardown") {
    halt("Host closed panel. No restart.");
    if (m.id !== undefined) window.parent.postMessage({jsonrpc:"2.0",id:m.id,result:{}}, "*");
    return;
  }
  if (!pending.has(m.id)) return;
  const p = pending.get(m.id); pending.delete(m.id); clearTimeout(p.deadline);
  if (m.error) p.reject(new Error("HOST_REJECTED")); else p.resolve(m.result);
});
async function initialize() {
  if (window.parent === window) {halt("No MCP Apps host."); return;}
  try {
    await request("ui/initialize", {
      protocolVersion:"2026-01-26",
      appInfo:{name:"AIE panel liveness",version:"0.1.0"},appCapabilities:{}
    });
    window.parent.postMessage({jsonrpc:"2.0",method:"ui/notifications/initialized",params:{}}, "*");
    if (!used) {start.disabled = false; status.textContent = "Ready. Awaiting explicit authorization.";}
  } catch (e) {halt(e.message + ". No retry.");}
}
function schedule(i) {
  if (!running) return;
  const elapsed = performance.now() - started;
  if (elapsed > 45000) {halt("Diagnostic expired. No retry."); return;}
  timer = setTimeout(() => {timer = null; sample(i);}, Math.max(0, offsets[i] - elapsed));
}
async function sample(i) {
  if (!running) return;
  if (performance.now() - started > 45000) {halt("Diagnostic expired. No retry."); return;}
  const elapsed = Math.round(performance.now() - started);
  const visibility = document.visibilityState;
  try {
    const response = await request("tools/call",{name:"sample_panel_lifecycle",arguments:{run_id:runId,sequence:i+1,visibility}});
    if (!running) return;
    if (response?.isError) throw new Error("TOOL_REFUSED");
    let value = response?.structuredContent;
    if (!value?.marker) value = JSON.parse(response?.content?.[0]?.text || "{}");
    if (value.marker !== "AIE_PANEL_SAMPLE" || value.run_id !== runId || value.sequence !== i+1 || !Number.isSafeInteger(value.server_unix_ms))
      throw new Error("INVALID_SAMPLE");
    const li = document.createElement("li");
    li.textContent = "Sample " + (i+1) + ": elapsed " + elapsed + " ms; visibility " +
      visibility + "; server timestamp " + value.server_unix_ms;
    samples.appendChild(li);
    if (i+1 === offsets.length) {halt("Complete: 3 server replies. No chat message sent."); return;}
    status.textContent = "Sample " + (i+1) + " received.";
    schedule(i+1);
  } catch (e) {if (running) halt(e.message + ". No retry.");}
}
start.addEventListener("click", event => {
  if (!event.isTrusted || used || start.disabled) return;
  try {runId = Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2,'0')).join('');}
  catch (_) {used = true; halt('Random source unavailable. No retry.'); return;}
  used = true; running = true; started = performance.now();
  start.disabled = true; stop.disabled = false;
  schedule(0);
});
stop.addEventListener("click", () => halt("Stopped by user. No retry."));
window.addEventListener("pagehide", () => {used = true; halt("Page closed. No restart.");});
initialize();
</script>
</body></html>"""


def sample_clock():
    return {"marker": MARKER, "server_unix_ms": time.time_ns() // 1_000_000}


def register_lifecycle_probe(server, journal):
    @server.resource(URI, mime_type="text/html;profile=mcp-app",
                     meta={"ui":{"csp":{"connectDomains":[],"resourceDomains":[]}}})
    def lifecycle_resource() -> str:
        return HTML

    @server.tool(meta={"ui":{"resourceUri":URI}},
                 annotations=ToolAnnotations(readOnlyHint=True,openWorldHint=False))
    def render_panel_lifecycle_probe() -> str:
        """Render the optional one-shot panel liveness diagnostic; no chat message."""
        return "Panel ready. No diagnostic calls until the user starts it."

    @server.tool(meta={"ui":{"visibility":["app"]}},
                 annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,openWorldHint=False))
    def sample_panel_lifecycle(run_id: str = "", sequence: int = 0, visibility: str = "") -> dict:
        """Record one diagnostic sample, or return an unrecorded clock smoke check with no arguments."""
        if (run_id, sequence, visibility) == ("", 0, ""):
            return sample_clock()
        from mcp.server.mcpserver.exceptions import ToolError
        try:
            return journal.sample(run_id, sequence, visibility)
        except ValueError as exc:
            raise ToolError(str(exc)) from None
