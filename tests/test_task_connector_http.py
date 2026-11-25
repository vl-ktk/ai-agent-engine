"""Real private HTTP test of two tool surfaces with synthetic capabilities.

All credentials are disposable test fixtures. No provider or external network.
"""
import asyncio
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

try:
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client
    import httpx2 as httpx
except ImportError:
    Client=None

from ai_agent_engine.task_connector_http import validate_worker_token


class WorkerCredentialTests(unittest.TestCase):
    def test_reused_or_weak_credential_denied(self):
        for value in ("short","a"*48,None):
            with self.assertRaisesRegex(ValueError,"DISTINCT_TASK_CONNECTOR_CREDENTIAL_REQUIRED"):
                validate_worker_token(value,other_tokens=("a"*48,))
        validate_worker_token("b"*48,other_tokens=("a"*48,))


@unittest.skipUnless(sys.platform.startswith("linux") and Client is not None,
                     "optional Linux MCP HTTP runtime")
class TaskConnectorHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_and_owner_routes_and_task_scope(self):
        child = '''
import json,sys,sqlite3
from pathlib import Path
from threading import RLock
from ai_agent_engine.agent_message_bus import AgentMessageBus,MessagePrincipal
from ai_agent_engine.task_capabilities import TaskCapabilityStore
from ai_agent_engine.browser_runtime import main
root=Path(sys.argv[1])
for name in ("db","workspaces","leases"):
 (root/name).mkdir(mode=0o700)
for name in ("workspaces","leases"):
 (root/name/"web18").mkdir(mode=0o700)
dbpath=root/"db/tasks.sqlite"
config={"database":str(dbpath),"workspaces":str(root/"workspaces"),
 "browser_leases":str(root/"leases"),"owner_id":"owner","project_id":"project",
 "worker_id":"browser-worker","cdp_endpoint":"http://127.0.0.1:9222",
 "port":int(sys.argv[2]),"grant_seconds":3600}
for name,content in (("config",json.dumps(config)),("token","a"*48),
 ("worker-token","b"*48),("mailbox-tokens",json.dumps({"gpt1":"c"*48,"gpt2":"d"*48}))):
 (root/name).write_text(content)
 (root/name).chmod(0o600)
# Seed only the disposable database and close the fixture writer before runtime.
from ai_agent_engine.task_db import SQLiteTaskStore
from ai_agent_engine.task_api import TaskInbox
from ai_agent_engine.task_assignment import WorkspaceRoot
inbox=TaskInbox(store=SQLiteTaskStore(str(dbpath)),workspace_root=WorkspaceRoot(root/"workspaces"))
db=inbox._store._db()
bus=AgentMessageBus(db,inbox._lock,owner_id="owner",project_id="project")
store=TaskCapabilityStore(bus)
sender=MessagePrincipal("owner","project","lead",frozenset({"gpt1","gpt2"}))
caps=[]
for agent in ("gpt1","gpt2"):
 task=bus.post(sender,recipient_id=agent,kind="task",body="fixture for "+agent,
               request_id="request-"+agent)["message_id"]
 c=store.issue(task,agent_id=agent,expected_generation=0)
 caps.append({"task_id":task,"capability":c.token})
db.close()
(root/"caps").write_text(json.dumps(caps))
(root/"caps").chmod(0o600)
main(["--config",str(root/"config"),"--token-file",str(root/"token"),
 "--mailbox-credentials-file",str(root/"mailbox-tokens"),"--preserve-owner-connector",
 "--task-connector-token-file",str(root/"worker-token")])
'''
        with tempfile.TemporaryDirectory() as folder:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1",0))
                port=listener.getsockname()[1]
            process=subprocess.Popen([sys.executable,"-c",child,folder,str(port)],
                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            origin=f"http://127.0.0.1:{port}"
            def headers(letter): return {"Authorization":"Bearer "+letter*48}
            try:
                async with httpx.AsyncClient(timeout=.5) as http:
                    for _ in range(120):
                        if process.poll() is not None:
                            self.fail("fixture startup failed: "+process.stderr.read().decode()[-1500:])
                        try:
                            if (await http.get(origin+"/task-mcp")).status_code==401:
                                break
                        except httpx.HTTPError:
                            pass
                        await asyncio.sleep(.05)
                    else:
                        self.fail("private task connector did not become ready")
                    for path,letter in (("/mcp","b"),("/task-mcp","a"),("/task-mcp","c"),
                                        ("/task-mcp","d"),("/task-mcp","x"),("/task-mcp/","b")):
                        self.assertEqual((await http.get(origin+path,headers=headers(letter))).status_code,401)
                a,b=json.loads((Path(folder)/"caps").read_text())
                async with httpx.AsyncClient(headers=headers("b")) as http:
                    async with Client(streamable_http_client(origin+"/task-mcp",http_client=http)) as first, \
                               Client(streamable_http_client(origin+"/task-mcp",http_client=http)) as second:
                        for client,cap,other,agent in ((first,a,b,"gpt1"),(second,b,a,"gpt2")):
                            self.assertEqual({t.name for t in (await client.list_tools()).tools},
                                             {"task_read","task_submit"})
                            read=await client.call_tool("task_read",cap)
                            self.assertFalse(read.is_error)
                            self.assertEqual(json.loads(read.content[0].text)["agent_id"],agent)
                            wrong=await client.call_tool("task_read",dict(cap,task_id=other["task_id"]))
                            self.assertTrue(wrong.is_error)
                            self.assertTrue((await client.call_tool("browser_task_status",{})).is_error)
                            done=await client.call_tool("task_submit",dict(cap,kind="result",body="done"))
                            self.assertFalse(done.is_error)
                async with httpx.AsyncClient(headers=headers("a")) as http:
                    async with Client(streamable_http_client(origin+"/mcp",http_client=http)) as owner:
                        tools={t.name for t in (await owner.list_tools()).tools}
                        self.assertIn("browser_task_status",tools)
                        self.assertNotIn("task_read",tools)
                        self.assertFalse((await owner.call_tool("browser_task_status",{})).is_error)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                process.stderr.close()
