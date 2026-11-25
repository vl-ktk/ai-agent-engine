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

    async def test_oauth_resource_two_verified_profiles_on_one_mcp(self):
        # Real SDK HTTP auth and signed fixture tokens on the existing runtime writer.
        child = """
import sys,uvicorn
from pathlib import Path
from tests.test_browser_runtime import fixture
from ai_agent_engine.browser_runtime import create_owner_runtime_mcp,OwnerBearerASGI
from ai_agent_engine.agent_oauth_host import create_agent_oauth_host_http
from ai_agent_engine.agent_oauth_resource import JWTAccessVerifier,connection_subject,SCOPE
from ai_agent_engine.agent_connection_binding import VerifiedConnection
from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry,BrowserChatObservation
root=Path(sys.argv[1])
runtime,_=fixture(root)
db=runtime.inbox._store._db()
lock=runtime.inbox._lock
peers={'alpha':frozenset({'beta'}),'beta':frozenset({'alpha'})}
routes=ChatGPTProjectRouteRegistry(db,lock,owner_id='owner',project_id='project',
    chatgpt_project_id='external',allowed_agents=frozenset(peers))
verifier=JWTAccessVerifier(issuer='https://issuer.example.invalid',
    resource='https://mcp.example.invalid/mcp',public_key_pem=(root/'public.pem').read_bytes(),
    client_ids=frozenset({'fixture-client'}))
legacy=OwnerBearerASGI(create_owner_runtime_mcp(runtime,agent_peers=peers).streamable_http_app(
    stateless_http=True,json_response=True),'c'*48)
app,bindings=create_agent_oauth_host_http(runtime,routes=routes,agent_peers=peers,
    verifier=verifier,legacy_app=legacy)
for i,(agent,subject) in enumerate((('alpha','profile-a'),('beta','profile-b')),1):
    cid=f'00000000-0000-4000-8000-{i:012d}'
    routes.bind_initial(agent_id=agent,observation=BrowserChatObservation(
        'owner','project',agent,'external',cid,'https://chatgpt.com/c/'+cid,True))
    provider,sub=connection_subject(verifier.issuer,subject)
    bindings.approve(agent_id=agent,identity=VerifiedConnection('owner',provider,sub),
        expected_generation=0,expected_route_revision=1)
uvicorn.run(app,
    host='127.0.0.1',port=int(sys.argv[2]),access_log=False,log_level='warning')
"""
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        def token(agent):
            now=int(time.time())
            subject={"alpha":"profile-a","beta":"profile-b","other":"other"}[agent]
            return jwt.encode(dict(iss="https://issuer.example.invalid",sub=subject,
                aud="https://mcp.example.invalid/mcp",client_id="fixture-client",
                iat=now,exp=now+120,jti="fixture-"+agent,scope="agent.mailbox"),
                key,algorithm="RS256",headers={"typ":"at+jwt"})
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder)/"public.pem").write_bytes(key.public_key().public_bytes(
                Encoding.PEM,PublicFormat.SubjectPublicKeyInfo))
            with socket.socket() as listener:
                listener.bind(("127.0.0.1",0))
                port=listener.getsockname()[1]
            process=subprocess.Popen([sys.executable,"-c",child,folder,str(port)],
                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            url=f"http://127.0.0.1:{port}/agent-oauth/mcp"
            try:
                async with httpx.AsyncClient(timeout=.5) as http:
                    for _ in range(100):
                        if process.poll() is not None:
                            self.fail(process.stderr.read().decode()[-2000:])
                        try:
                            denied=await http.get(url)
                            if denied.status_code==401: break
                        except httpx.HTTPError: pass
                        await asyncio.sleep(.05)
                    else: self.fail("OAuth fixture not ready")
                    self.assertIn("resource_metadata",denied.headers["www-authenticate"])
                    metadata=await http.get(f"http://127.0.0.1:{port}/agent-oauth/.well-known/oauth-protected-resource/mcp")
                    self.assertEqual(metadata.status_code,200)
                    self.assertEqual(metadata.json()["resource"],"https://mcp.example.invalid/mcp")
                    wrong=await http.get(url,headers={"Authorization":"Bearer invalid"})
                    self.assertEqual(wrong.status_code,401)
                owner_url=f"http://127.0.0.1:{port}/mcp"
                async with httpx.AsyncClient(headers={"Authorization":"Bearer "+"c"*48}) as http:
                    async with Client(streamable_http_client(owner_url,http_client=http)) as owner:
                        status=await owner.call_tool("browser_task_status",{})
                        self.assertFalse(status.is_error,str(status))
                        self.assertEqual(json.loads(status.content[0].text)["mailbox_binding"]["mode"],"SHARED_OWNER")
                        sent=await owner.call_tool("message_send",dict(agent_id="alpha",recipient_id="beta",
                            body="synthetic same writer",request_id="oauth-shared-writer-001"))
                        self.assertFalse(sent.is_error,str(sent))
                        mid=json.loads(sent.content[0].text)["message_id"]
                    denied=await http.get(url)
                    self.assertEqual(denied.status_code,401)
                async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token("alpha")}) as http:
                    self.assertEqual((await http.get(owner_url)).status_code,401)
                profiles=[]
                for agent in ("alpha","beta","other"):
                    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token(agent)}) as http:
                        async with Client(streamable_http_client(url,http_client=http)) as client:
                            profile=await client.call_tool("agent_profile",{})
                            if agent=="other":
                                self.assertTrue(profile.is_error)
                                continue
                            self.assertFalse(profile.is_error,str(profile))
                            item=json.loads(profile.content[0].text)
                            self.assertEqual(item["name"],agent)
                            self.assertEqual(profile.structured_content, item)
                            self.assertTrue(item["id"].strip())
                            profiles.append(item["id"])
                            tools=await client.list_tools()
                            descriptor=next(t for t in tools.tools if t.name=="agent_profile")
                            schema=descriptor.output_schema
                            self.assertEqual(schema["type"],"object")
                            self.assertEqual(schema["properties"]["id"]["type"],"string")
                            self.assertIn("id",schema["required"])
                            self.assertEqual(schema["properties"]["id"]["minLength"],1)
                            self.assertEqual(schema["properties"]["id"]["pattern"],r"\S")
                            self.assertIs(schema["additionalProperties"],False)
                            self.assertEqual(schema["properties"]["name"]["type"],"string")
                            repeated=await client.call_tool("agent_profile",{})
                            self.assertFalse(repeated.is_error)
                            self.assertEqual(repeated.structured_content,item)
                            self.assertEqual({t.name for t in tools.tools},
                                {"agent_profile","message_receive","message_status","message_send","message_ack"})
                            wrong=await client.call_tool("message_receive",{"agent_id":"beta" if agent=="alpha" else "alpha"},
                                meta={"openai/session":"forged"})
                            self.assertTrue(wrong.is_error)
                            self.assertIn("CONNECTION_AGENT_DENIED",str(wrong))
                            allowed=await client.call_tool("message_receive",{"agent_id":agent})
                            self.assertFalse(allowed.is_error)
                            if agent=="beta":
                                received=await client.call_tool("message_receive",{"agent_id":agent,"message_id":mid})
                                self.assertFalse(received.is_error,str(received))
                                self.assertEqual(json.loads(received.content[0].text)["messages"][0]["message_id"],mid)
                self.assertEqual(len(set(profiles)),2)
            finally:
                process.terminate()
                try: process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                if process.stderr is not None: process.stderr.close()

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

    async def test_oauth_private_config_cli_preserves_legacy_and_denies_unbound(self):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        issuer = "https://issuer.example.invalid/realms/aie-agents"
        resource = "https://mcp.example.invalid/mcp"
        now = int(time.time())
        token = jwt.encode(dict(iss=issuer, aud=resource, sub="unassigned",
            client_id="fixture-client", iat=now, exp=now+120, jti="unassigned-001",
            scope="agent.mailbox"), key, algorithm="RS256", headers={"typ":"at+jwt"})
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ("db", "workspaces", "leases"):
                (root/name).mkdir(mode=0o700)
            for name in ("workspaces", "leases"):
                (root/name/"web18").mkdir(mode=0o700)
            with socket.socket() as listener:
                listener.bind(("127.0.0.1",0))
                port=listener.getsockname()[1]
            config=dict(database=str(root/"db/tasks.sqlite"),workspaces=str(root/"workspaces"),
                browser_leases=str(root/"leases"),owner_id="owner",project_id="project",
                worker_id="browser-worker",cdp_endpoint="http://127.0.0.1:9222",port=port,
                grant_seconds=3600)
            oauth=dict(issuer=issuer,resource=resource,client_id="fixture-client",
                chatgpt_project_id="external",public_key_pem=key.public_key().public_bytes(
                    Encoding.PEM,PublicFormat.SubjectPublicKeyInfo).decode("ascii"))
            for name,value in (("config",json.dumps(config)),("token","c"*48),
                ("credentials",json.dumps({"gpt1":"a"*48,"gpt2":"b"*48})),
                ("oauth",json.dumps(oauth))):
                (root/name).write_text(value)
                (root/name).chmod(0o600)
            process=subprocess.Popen([sys.executable,"-m","ai_agent_engine.browser_runtime",
                "--config",str(root/"config"),"--token-file",str(root/"token"),
                "--mailbox-credentials-file",str(root/"credentials"),"--preserve-owner-connector",
                "--agent-oauth-config-file",str(root/"oauth")],
                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            origin=f"http://127.0.0.1:{port}"
            try:
                async with httpx.AsyncClient(timeout=1) as http:
                    for _ in range(100):
                        if process.poll() is not None:
                            self.fail(process.stderr.read().decode()[-2000:])
                        try:
                            response=await http.get(origin+"/agent-oauth/mcp")
                            if response.status_code==401: break
                        except httpx.HTTPError: pass
                        await asyncio.sleep(.05)
                    else: self.fail("OAuth CLI fixture did not become ready")
                    self.assertIn("resource_metadata",response.headers["www-authenticate"])
                    meta=await http.get(origin+"/agent-oauth/.well-known/oauth-protected-resource/mcp")
                    self.assertEqual(meta.json()["resource"],resource)
                    self.assertEqual(meta.json()["authorization_servers"],[issuer])
                for role,credential in (("owner","c"*48),("gpt1","a"*48),("gpt2","b"*48)):
                    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+credential}) as http:
                        async with Client(streamable_http_client(origin+"/mcp",http_client=http)) as client:
                            reply=await client.call_tool("browser_task_status",{})
                            self.assertFalse(reply.is_error,str(reply))
                            self.assertEqual(json.loads(reply.content[0].text)["mailbox_binding"]["agent_id"],
                                None if role=="owner" else role)
                        self.assertEqual((await http.get(origin+"/agent-oauth/mcp")).status_code,401)
                async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token}) as http:
                    self.assertEqual((await http.get(origin+"/mcp")).status_code,401)
                    async with Client(streamable_http_client(origin+"/agent-oauth/mcp",http_client=http)) as client:
                        reply=await client.call_tool("agent_profile",{})
                        self.assertTrue(reply.is_error)
                        self.assertIn("CONNECTION_GRANT_DENIED",str(reply))
            finally:
                process.terminate()
                try: process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                if process.stderr is not None: process.stderr.close()
