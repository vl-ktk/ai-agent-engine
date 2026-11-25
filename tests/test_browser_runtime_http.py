"""Real loopback HTTP daemon, owner auth, one writer and restart; no browser."""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest

try:
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client
    import httpx2 as httpx
except ImportError as exc:
    if os.environ.get("AE_WEB18_HTTP_REQUIRED")=="1":
        raise
    Client=None

@unittest.skipUnless(sys.platform.startswith("linux") and Client is not None,
                     "optional Linux MCP HTTP runtime")
class RuntimeHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_http_auth_task_admission_and_restart_hold(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ("db","workspaces","leases"):
                (root/name).mkdir(mode=0o700)
            for name in ("workspaces","leases"):
                (root/name/"web18").mkdir(mode=0o700)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1",0))
                port=listener.getsockname()[1]
            config={"database":str(root/"db/tasks.sqlite"),
                    "workspaces":str(root/"workspaces"),"browser_leases":str(root/"leases"),
                    "owner_id":"owner","project_id":"project","worker_id":"browser-worker",
                    "cdp_endpoint":"http://127.0.0.1:9222","port":port,"grant_seconds":3600}
            (root/"config").write_text(json.dumps(config))
            (root/"config").chmod(0o600)
            token="a"*48
            (root/"token").write_text(token)
            (root/"token").chmod(0o600)
            argv=[sys.executable,"-m","ai_agent_engine.browser_runtime",
                  "--config",str(root/"config"),"--token-file",str(root/"token")]
            url=f"http://127.0.0.1:{port}/mcp"
            process=None
            def stop():
                nonlocal process
                if process is not None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
                    process=None
            async def launch():
                nonlocal process
                process=subprocess.Popen(argv,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                async with httpx.AsyncClient(timeout=.5) as check:
                    for _ in range(100):
                        if process.poll() is not None:
                            self.fail(process.stderr.read().decode()[-2000:])
                        try:
                            response=await check.get(url)
                            if response.status_code==401:
                                return
                        except httpx.HTTPError:
                            pass
                        await asyncio.sleep(.05)
                self.fail("private HTTP daemon did not become ready")
            try:
                await launch()
                async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token}) as http:
                    async with Client(streamable_http_client(url,http_client=http)) as client:
                        tools=await client.list_tools()
                        self.assertEqual(len(tools.tools),27)
                        started=await client.call_tool("browser_task_start",{
                            "request_id":"request_0001","title":"HTTP task","prompt":"Inspect approved page"})
                        self.assertFalse(started.is_error,str(started))
                        state=await client.call_tool("browser_task_status")
                        self.assertFalse(state.is_error,str(state))
                        first=json.loads(state.content[0].text)
                        self.assertEqual(first["status"],"RUNNING")
                stop()
                await launch()
                async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token}) as http:
                    async with Client(streamable_http_client(url,http_client=http)) as client:
                        state=await client.call_tool("browser_task_status")
                        restored=json.loads(state.content[0].text)
                        self.assertEqual(restored["status"],"HOLD")
                        self.assertEqual(restored["task_id"],first["task_id"])
                        self.assertEqual(restored["expires_at"],first["expires_at"])
                        ended=await client.call_tool("browser_task_end")
                        self.assertFalse(ended.is_error,str(ended))
            finally:
                stop()

    async def test_host_bound_mailbox_over_authenticated_loopback_http(self):
        # Host composition only; this does not enable a production CLI option.
        child = """
import sys,uvicorn
from pathlib import Path
from tests.test_browser_runtime import fixture
from ai_agent_engine.browser_runtime import create_owner_runtime_mcp,OwnerBearerASGI
runtime,_=fixture(Path(sys.argv[1]))
server=create_owner_runtime_mcp(runtime,bound_agent_id="gpt2")
app=OwnerBearerASGI(server.streamable_http_app(stateless_http=True,json_response=True),"b"*48)
uvicorn.run(app,host="127.0.0.1",port=int(sys.argv[2]),access_log=False,log_level="warning")
"""
        with tempfile.TemporaryDirectory() as folder:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1",0))
                port=listener.getsockname()[1]
            process=subprocess.Popen([sys.executable,"-c",child,folder,str(port)],
                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            url=f"http://127.0.0.1:{port}/mcp"
            try:
                ready=False
                async with httpx.AsyncClient(timeout=.5) as http:
                    for _ in range(100):
                        if process.poll() is not None:
                            self.fail(process.stderr.read().decode()[-2000:])
                        try:
                            response=await http.get(url)
                            if response.status_code==401:
                                ready=True
                                break
                        except httpx.HTTPError:
                            pass
                        await asyncio.sleep(.05)
                    self.assertTrue(ready,"bound HTTP server did not become ready")
                    denied=await http.post(url,headers={"Authorization":"Bearer wrong"},
                        json={"jsonrpc":"2.0","id":1,"method":"tools/list"})
                    self.assertEqual(denied.status_code,401)
                async with httpx.AsyncClient(headers={"Authorization":"Bearer "+"b"*48}) as http:
                    async with Client(streamable_http_client(url,http_client=http)) as client:
                        state=await client.call_tool("browser_task_status",{},
                            meta={"openai/session":"pretend-gpt1"})
                        self.assertFalse(state.is_error,str(state))
                        self.assertEqual(json.loads(state.content[0].text)["mailbox_binding"],
                            dict(mode="HOST_BOUND",agent_id="gpt2",conversation_attested=False))
                        denied=await client.call_tool("message_receive",{"agent_id":"gpt1"})
                        self.assertTrue(denied.is_error)
                        self.assertIn("MESSAGE_ROLE_DENIED",str(denied))
                        allowed=await client.call_tool("message_receive",{"agent_id":"gpt2"})
                        self.assertFalse(allowed.is_error,str(allowed))
                        self.assertEqual(json.loads(allowed.content[0].text),{"messages":[]})
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                if process.stderr is not None:
                    process.stderr.close()

    async def test_two_credentials_select_distinct_mailboxes_on_one_runtime(self):
        await self.credential_matrix(False)

    async def test_provider_neutral_agents_and_preserved_owner_on_one_runtime(self):
        await self.credential_matrix(True)

    async def credential_matrix(self, many):
        child = """
import sys,json
from pathlib import Path
from ai_agent_engine.browser_runtime import main
root=Path(sys.argv[1])
for name in ("db","workspaces","leases"):
 (root/name).mkdir(mode=0o700)
for name in ("workspaces","leases"):
 (root/name/"web18").mkdir(mode=0o700)
config={"database":str(root/"db/tasks.sqlite"),"workspaces":str(root/"workspaces"),
 "browser_leases":str(root/"leases"),"owner_id":"owner","project_id":"project",
 "worker_id":"browser-worker","cdp_endpoint":"http://127.0.0.1:9222",
 "port":int(sys.argv[2]),"grant_seconds":3600}
many=sys.argv[3]=="many"
tokens={"planner":"a"*48,"claude.review":"b"*48,"local:qwen":"x"*48} if many else {"gpt1":"a"*48,"gpt2":"b"*48}
for name,content in (("config",json.dumps(config)),("token","c"*48),
 ("mailbox-tokens",json.dumps(tokens))):
 (root/name).write_text(content)
 (root/name).chmod(0o600)
args=["--config",str(root/"config"),"--token-file",str(root/"token"),
      "--mailbox-credentials-file",str(root/"mailbox-tokens")]
if many:
 (root/"peers").write_text(json.dumps({"planner":["claude.review","local:qwen"],"claude.review":["planner"],"local:qwen":["planner"]}))
 (root/"peers").chmod(0o600)
 args += ["--mailbox-agent-peers-file",str(root/"peers"),"--preserve-owner-connector"]
main(args)
"""
        with tempfile.TemporaryDirectory() as folder:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            process = subprocess.Popen([sys.executable, "-c", child, folder, str(port), "many" if many else "pair"],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            url = f"http://127.0.0.1:{port}/mcp"
            try:
                async with httpx.AsyncClient(timeout=.5) as http:
                    for _ in range(100):
                        if process.poll() is not None:
                            self.fail(process.stderr.read().decode()[-2000:])
                        try:
                            if (await http.get(url)).status_code == 401:
                                break
                        except httpx.HTTPError:
                            pass
                        await asyncio.sleep(.05)
                    else:
                        self.fail("credential router did not become ready")
                    if not many:
                        old_owner = await http.get(url, headers={"Authorization":"Bearer "+"c"*48})
                        self.assertEqual(old_owner.status_code,401)  # no implicit owner fallback
                if many:
                    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+"c"*48}) as http:
                        async with Client(streamable_http_client(url,http_client=http)) as owner:
                            status=await owner.call_tool("browser_task_status",{})
                            self.assertFalse(status.is_error,str(status))
                            self.assertEqual(json.loads(status.content[0].text)["mailbox_binding"]["mode"],"SHARED_OWNER")
                    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+"x"*48}) as http:
                        async with Client(streamable_http_client(url,http_client=http)) as local:
                            status=await local.call_tool("browser_task_status",{})
                            self.assertFalse(status.is_error,str(status))
                            self.assertEqual(json.loads(status.content[0].text)["mailbox_binding"]["agent_id"],"local:qwen")
                source, target = ("planner","claude.review") if many else ("gpt1","gpt2")
                async with httpx.AsyncClient(headers={"Authorization":"Bearer "+"a"*48}) as ha, \
                           httpx.AsyncClient(headers={"Authorization":"Bearer "+"b"*48}) as hb:
                    async with Client(streamable_http_client(url,http_client=ha)) as a, \
                               Client(streamable_http_client(url,http_client=hb)) as b:
                        for client, agent, other in ((a,source,target),(b,target,source)):
                            state = await client.call_tool("browser_task_status", {},
                                meta={"openai/session":"same-forged-session"})
                            self.assertFalse(state.is_error, str(state))
                            self.assertEqual(json.loads(state.content[0].text)["mailbox_binding"],
                                dict(mode="HOST_BOUND",agent_id=agent,conversation_attested=False))
                            denied = await client.call_tool("message_receive", {"agent_id":other})
                            self.assertTrue(denied.is_error)
                            self.assertIn("MESSAGE_ROLE_DENIED", str(denied))
                        if many:
                            denied=await b.call_tool("message_send",dict(agent_id=target,
                                recipient_id="local:qwen",body="synthetic forbidden peer",request_id="forbidden-peer-001"))
                            self.assertTrue(denied.is_error)
                        sent = await a.call_tool("message_send", dict(agent_id=source,
                            recipient_id=target,body="synthetic HTTP message",kind="task",
                            request_id="two-credential-http-001"))
                        self.assertFalse(sent.is_error, str(sent))
                        mid = json.loads(sent.content[0].text)["message_id"]
                        received = await b.call_tool("message_receive", dict(agent_id=target,message_id=mid))
                        self.assertFalse(received.is_error, str(received))
                        self.assertEqual(json.loads(received.content[0].text)["messages"][0]["message_id"], mid)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                process.stderr.close()
