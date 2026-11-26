"""Real private HTTP test of two tool surfaces with synthetic capabilities.

All credentials are disposable test fixtures. No provider or external network.
"""
import asyncio
import json
from hashlib import sha256
import time
import os
from pathlib import Path
import socket
import sqlite3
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
import json,sys
from pathlib import Path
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
                # Use the real authenticated owner interface, not a second
                # writer or a pre-seeded token file. Only synthetic tasks.
                caps=[]
                async with httpx.AsyncClient(headers=headers("a")) as http:
                    async with Client(streamable_http_client(origin+"/mcp",http_client=http)) as owner:
                        for sender,recipient in (("gpt2","gpt1"),("gpt1","gpt2")):
                            queued=await owner.call_tool("task_assign",{
                                "agent_id":sender,"recipient_id":recipient,
                                "body":"fixture for "+recipient,"request_id":"task-fixture-"+recipient})
                            self.assertFalse(queued.is_error)
                            task=json.loads(queued.content[0].text)["task_id"]
                            denied=await owner.call_tool("task_delegate",{
                                "task_id":task,"agent_id":sender,"expected_generation":0})
                            self.assertTrue(denied.is_error)
                            granted=await owner.call_tool("task_delegate",{
                                "task_id":task,"agent_id":recipient,"expected_generation":0})
                            self.assertFalse(granted.is_error)
                            cap=json.loads(granted.content[0].text)
                            caps.append({"task_id":cap["task_id"],"capability":cap["capability"]})
                        chain_args={"request_id":"http-chain-fixture","planner_id":"gpt1",
                            "executor_id":"gpt2","objective":"Calculate synthetic sum and mean.",
                            "max_cycles":2}
                        admitted_chain=await owner.call_tool("task_chain_admit",chain_args)
                        self.assertFalse(admitted_chain.is_error,str(admitted_chain))
                        chain_state=json.loads(admitted_chain.content[0].text)
                        chain_id=chain_state["chain_id"]
                        self.assertEqual(chain_state["phase"],"DISPATCH_PLANNING")
                        self.assertEqual(chain_state["recipient_id"],"gpt1")
                        self.assertNotIn("capability",chain_state)
                        replay=await owner.call_tool("task_chain_admit",chain_args)
                        self.assertFalse(replay.is_error)
                        self.assertEqual(json.loads(replay.content[0].text),chain_state)
                        self.assertTrue((await owner.call_tool("task_chain_admit",
                            dict(chain_args,objective="Different objective"))).is_error)
                        chain_cap_response=await owner.call_tool("task_delegate",{
                            "task_id":chain_state["next_task_id"],"agent_id":"gpt1","expected_generation":0})
                        self.assertFalse(chain_cap_response.is_error)
                        chain_grant=json.loads(chain_cap_response.content[0].text)
                        chain_cap={"task_id":chain_grant["task_id"],"capability":chain_grant["capability"]}
                        plan_body=json.dumps({"type":"agent_task_planning",
                                "recipient_id":"gpt2","objective":"Design a test exercise"})
                        plan=await owner.call_tool("task_assign",{
                            "agent_id":"gpt2","recipient_id":"gpt1",
                            "body":plan_body,
                            "request_id":"task-proposal-fixture"})
                        self.assertFalse(plan.is_error)
                        plan_id=json.loads(plan.content[0].text)["task_id"]
                        state=await owner.call_tool("task_exchange_status",{"planning_task_id":plan_id})
                        self.assertFalse(state.is_error,str(state))
                        snapshot=json.loads(state.content[0].text)
                        self.assertEqual(snapshot["phase"],"DISPATCH_PLANNING")
                        self.assertEqual(snapshot["next_task_id"],plan_id)
                        self.assertNotIn("capability",snapshot)
                        admission={"planning_task_id":plan_id,
                            "planning_body_sha256":sha256(plan_body.encode()).hexdigest(),
                            "planner_id":"gpt1","executor_id":"gpt2",
                            "planner_route_revision":1,"executor_route_revision":1,
                            "approved_task":"Calculate 29 * 17.","expires_at":time.time()+800}
                        admitted=await owner.call_tool("task_exchange_admit",admission)
                        self.assertFalse(admitted.is_error,str(admitted))
                        self.assertEqual(json.loads(admitted.content[0].text)["status"],"RECORDED")
                        denied=await owner.call_tool("task_exchange_admit",
                            dict(admission,approved_task="Different task"))
                        self.assertTrue(denied.is_error)
                        denied=await owner.call_tool("task_exchange_advance",{
                            "planning_task_id":plan_id,"expected_phase":"APPROVE_PROPOSAL",
                            "approved_result_digest":"0"*64})
                        self.assertTrue(denied.is_error)
                        grant=await owner.call_tool("task_delegate",{
                            "task_id":plan_id,"agent_id":"gpt1","expected_generation":0})
                        self.assertFalse(grant.is_error)
                        cap=json.loads(grant.content[0].text)
                        plan_cap={"task_id":plan_id,"capability":cap["capability"]}
                a,b=caps
                # Legacy agent credentials must never gain the owner tools.
                for letter in ("c","d"):
                    async with httpx.AsyncClient(headers=headers(letter)) as http:
                        async with Client(streamable_http_client(origin+"/mcp",http_client=http)) as legacy:
                            names={t.name for t in (await legacy.list_tools()).tools}
                            self.assertFalse(names & {"task_assign","task_delegate","task_revoke","task_collect","task_reserve_return","task_reserve_proposal","task_exchange_status","task_exchange_advance","task_exchange_admit","task_chain_admit","task_chain_status","panel_lifecycle_status","browser_rotate_registered_chat","browser_dispatch_capability_task"})
                            self.assertTrue((await legacy.call_tool("task_collect",{"task_id":a["task_id"]})).is_error)
                            self.assertTrue((await legacy.call_tool("task_reserve_return",{
                                "parent_task_id":a["task_id"],"agent_id":"gpt1","recipient_id":"gpt2",
                                "approved_result_digest":"0"*64})).is_error)
                async with httpx.AsyncClient(headers=headers("b")) as http:
                    async with Client(streamable_http_client(origin+"/task-mcp",http_client=http)) as first, \
                               Client(streamable_http_client(origin+"/task-mcp",http_client=http)) as second:
                        for client,cap,other,agent in ((first,a,b,"gpt1"),(second,b,a,"gpt2")):
                            self.assertEqual({t.name for t in (await client.list_tools()).tools},
                                             {"task_read","task_submit","render_activation_probe","render_panel_lifecycle_probe","sample_panel_lifecycle"})
                            probe=await client.call_tool("render_activation_probe",{})
                            self.assertFalse(probe.is_error,str(probe))
                            resource=await client.read_resource("ui://aie/activation-probe.html")
                            self.assertIn("AIE_NATIVE_UI_PROBE",str(resource))
                            sample=await client.call_tool("sample_panel_lifecycle",{})
                            self.assertFalse(sample.is_error,str(sample))
                            self.assertEqual(json.loads(sample.content[0].text)["marker"],"AIE_PANEL_SAMPLE")
                            diagnostic=await client.call_tool("sample_panel_lifecycle",{"run_id":("a" if agent=="gpt1" else "b")*32,"sequence":1,"visibility":"visible"})
                            self.assertFalse(diagnostic.is_error,str(diagnostic))
                            self.assertTrue((await client.call_tool("panel_lifecycle_status",{})).is_error)
                            read=await client.call_tool("task_read",cap)
                            self.assertFalse(read.is_error)
                            self.assertEqual(json.loads(read.content[0].text)["agent_id"],agent)
                            wrong=await client.call_tool("task_read",dict(cap,task_id=other["task_id"]))
                            self.assertTrue(wrong.is_error)
                            self.assertTrue((await client.call_tool("browser_task_status",{})).is_error)
                            self.assertTrue((await client.call_tool("browser_dispatch_capability_task",{
                                "task_id":cap["task_id"],"recipient_id":agent,
                                "expected_revision":1,"operation_id":"worker-denied-01"})).is_error)
                            self.assertTrue((await client.call_tool("task_reserve_return",{
                                "parent_task_id":cap["task_id"],"agent_id":agent,"recipient_id":"gpt2",
                                "approved_result_digest":"0"*64})).is_error)
                            done=await client.call_tool("task_submit",dict(cap,kind="result",body="done"))
                            self.assertFalse(done.is_error)
                        self.assertTrue((await first.call_tool("task_exchange_status",
                            {"planning_task_id":plan_id})).is_error)
                        self.assertTrue((await first.call_tool("task_exchange_advance",{
                            "planning_task_id":plan_id,"expected_phase":"APPROVE_PROPOSAL",
                            "approved_result_digest":"0"*64})).is_error)
                        self.assertTrue((await first.call_tool("task_exchange_admit",admission)).is_error)
                        self.assertTrue((await first.call_tool("task_chain_admit",chain_args)).is_error)
                        self.assertTrue((await first.call_tool("task_chain_status",{"chain_id":chain_id})).is_error)
                        chain_read=await first.call_tool("task_read",chain_cap)
                        self.assertFalse(chain_read.is_error)
                        self.assertIn("Calculate synthetic sum and mean.",
                                      json.loads(chain_read.content[0].text)["body"])
                        self.assertFalse((await first.call_tool("task_submit",dict(chain_cap,kind="result",
                            body=json.dumps({"type":"agent_task_proposal","recipient_id":"gpt2","task":"Sum values"})))).is_error)
                        plan_read=await first.call_tool("task_read",plan_cap)
                        self.assertFalse(plan_read.is_error)
                        self.assertEqual(json.loads(plan_read.content[0].text)["agent_id"],"gpt1")
                        denied=await first.call_tool("task_reserve_proposal",{
                            "parent_task_id":plan_id,"agent_id":"gpt1","recipient_id":"gpt2",
                            "approved_result_digest":"0"*64})
                        self.assertTrue(denied.is_error)
                        authored=json.dumps({"type":"agent_task_proposal","recipient_id":"gpt2",
                                             "task":"Calculate 29 * 17."})
                        self.assertFalse((await first.call_tool("task_submit",
                            dict(plan_cap,kind="result",body=authored))).is_error)
                async with httpx.AsyncClient(headers=headers("a")) as http:
                    async with Client(streamable_http_client(origin+"/mcp",http_client=http)) as owner:
                        tools={t.name for t in (await owner.list_tools()).tools}
                        self.assertIn("browser_task_status",tools)
                        self.assertNotIn("task_read",tools)
                        self.assertNotIn("render_activation_probe",tools)
                        self.assertTrue({"task_assign","task_delegate","task_revoke","task_collect","task_reserve_return","task_reserve_proposal","task_exchange_status","task_exchange_advance","task_exchange_admit","task_chain_admit","task_chain_status","browser_open_registered_chat","browser_rotate_registered_chat","browser_dispatch_capability_task"} <= tools)
                        self.assertEqual(len(tools),42)
                        diagnostic=await owner.call_tool("panel_lifecycle_status",{})
                        self.assertFalse(diagnostic.is_error,str(diagnostic))
                        report=json.loads(diagnostic.content[0].text)
                        self.assertEqual({x["run_id"] for x in report["runs"]},{"a"*32,"b"*32})
                        self.assertFalse(report["identity_verified"])
                        chain_check=await owner.call_tool("task_chain_status",{"chain_id":chain_id})
                        self.assertFalse(chain_check.is_error)
                        snapshot_chain=json.loads(chain_check.content[0].text)
                        self.assertEqual((snapshot_chain["phase"],snapshot_chain["reason"]),
                                         ("HOLD","UNTRACKED_RECEIPT"))
                        denied=await owner.call_tool("browser_dispatch_capability_task",{
                            "task_id":a["task_id"],"recipient_id":"gpt1",
                            "expected_revision":1,"operation_id":"dispatch-idle-01"})
                        self.assertTrue(denied.is_error)
                        for cap in (a,b):
                            result=await owner.call_tool("task_collect",{"task_id":cap["task_id"]})
                            self.assertFalse(result.is_error)
                            self.assertEqual(json.loads(result.content[0].text)["result"]["body"],"done")
                        parent=await owner.call_tool("task_collect",{"task_id":a["task_id"]})
                        receipt=json.loads(parent.content[0].text)
                        args={"parent_task_id":a["task_id"],"agent_id":"gpt1",
                              "recipient_id":"gpt2","approved_result_digest":receipt["result_digest"]}
                        self.assertTrue((await owner.call_tool("task_reserve_return",
                            dict(args,approved_result_digest="0"*64))).is_error)
                        self.assertTrue((await owner.call_tool("task_reserve_return",
                            dict(args,agent_id="gpt2",recipient_id="gpt1"))).is_error)
                        reserved=await owner.call_tool("task_reserve_return",args)
                        self.assertFalse(reserved.is_error,str(reserved))
                        child=json.loads(reserved.content[0].text)
                        self.assertEqual(child["in_reply_to"],a["task_id"])
                        self.assertEqual(child["recipient_id"],"gpt2")
                        self.assertNotIn("capability",child)
                        self.assertNotEqual(child["task_id"],a["task_id"])
                        again=await owner.call_tool("task_reserve_return",args)
                        self.assertFalse(again.is_error)
                        self.assertEqual(json.loads(again.content[0].text)["task_id"],child["task_id"])
                        pending=await owner.call_tool("task_collect",{"task_id":child["task_id"]})
                        self.assertIsNone(json.loads(pending.content[0].text)["result_digest"])
                        grant=await owner.call_tool("task_delegate",{"task_id":child["task_id"],
                            "agent_id":"gpt2","expected_generation":0})
                        self.assertFalse(grant.is_error)
                        cap=json.loads(grant.content[0].text)
                        reverse_cap={"task_id":cap["task_id"],"capability":cap["capability"]}
                        state=await owner.call_tool("task_exchange_status",{"planning_task_id":plan_id})
                        self.assertFalse(state.is_error,str(state))
                        snapshot=json.loads(state.content[0].text)
                        self.assertEqual((snapshot["phase"],snapshot["reason"]),
                                         ("HOLD","UNTRACKED_RECEIPT"))
                        denied=await owner.call_tool("task_exchange_advance",{
                            "planning_task_id":plan_id,"expected_phase":"APPROVE_PROPOSAL",
                            "approved_result_digest":"0"*64})
                        self.assertTrue(denied.is_error)
                        plan_receipt=await owner.call_tool("task_collect",{"task_id":plan_id})
                        self.assertFalse(plan_receipt.is_error)
                        plan_result=json.loads(plan_receipt.content[0].text)
                        self.assertEqual(plan_result["result"]["body"],authored)
                        proposal_args={"parent_task_id":plan_id,"agent_id":"gpt1",
                            "recipient_id":"gpt2","approved_result_digest":plan_result["result_digest"]}
                        self.assertTrue((await owner.call_tool("task_reserve_proposal",
                            dict(proposal_args,approved_result_digest="0"*64))).is_error)
                        self.assertTrue((await owner.call_tool("task_reserve_proposal",
                            dict(proposal_args,agent_id="gpt2",recipient_id="gpt1"))).is_error)
                        proposed=await owner.call_tool("task_reserve_proposal",proposal_args)
                        self.assertFalse(proposed.is_error,str(proposed))
                        proposal=json.loads(proposed.content[0].text)
                        self.assertEqual(proposal["in_reply_to"],plan_id)
                        self.assertEqual(proposal["recipient_id"],"gpt2")
                        self.assertNotIn("capability",proposal)
                        replay=await owner.call_tool("task_reserve_proposal",proposal_args)
                        self.assertFalse(replay.is_error)
                        self.assertEqual(json.loads(replay.content[0].text)["task_id"],proposal["task_id"])
                        grant=await owner.call_tool("task_delegate",{"task_id":proposal["task_id"],
                            "agent_id":"gpt2","expected_generation":0})
                        self.assertFalse(grant.is_error)
                        cap=json.loads(grant.content[0].text)
                        proposal_cap={"task_id":cap["task_id"],"capability":cap["capability"]}
                        self.assertFalse((await owner.call_tool("browser_task_status",{})).is_error)
                async with httpx.AsyncClient(headers=headers("b")) as http:
                    async with Client(streamable_http_client(origin+"/task-mcp",http_client=http)) as worker:
                        response=await worker.call_tool("task_read",reverse_cap)
                        self.assertFalse(response.is_error)
                        returned=json.loads(json.loads(response.content[0].text)["body"])
                        self.assertEqual(returned["in_reply_to"],a["task_id"])
                        self.assertEqual(returned["result_body"],"done")
                        self.assertEqual(returned["from_agent"],"gpt1")
                        self.assertFalse((await worker.call_tool("task_submit",
                            dict(reverse_cap,kind="result",body="received"))).is_error)
                        proposed_read=await worker.call_tool("task_read",proposal_cap)
                        self.assertFalse(proposed_read.is_error)
                        proposed_task=json.loads(json.loads(proposed_read.content[0].text)["body"])
                        self.assertEqual(proposed_task,{"type":"approved_agent_task",
                            "in_reply_to":plan_id,"from_agent":"gpt1","task":"Calculate 29 * 17."})
                        self.assertFalse((await worker.call_tool("task_submit",
                            dict(proposal_cap,kind="result",body="493"))).is_error)
                async with httpx.AsyncClient(headers=headers("a")) as http:
                    async with Client(streamable_http_client(origin+"/mcp",http_client=http)) as owner:
                        receipt=await owner.call_tool("task_collect",{"task_id":proposal_cap["task_id"]})
                        self.assertFalse(receipt.is_error)
                        self.assertEqual(json.loads(receipt.content[0].text)["result"]["body"],"493")
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                process.stderr.close()
            # After shutdown, inspect the disposable database without a second live writer.
            with sqlite3.connect(str(Path(folder)/"db/tasks.sqlite")) as db:
                self.assertEqual(db.execute("SELECT agent_id FROM ae_logical_agent_registry "
                    "WHERE owner_id='owner' AND project_id='project' ORDER BY agent_id").fetchall(),
                    [("gpt1",),("gpt2",)])
