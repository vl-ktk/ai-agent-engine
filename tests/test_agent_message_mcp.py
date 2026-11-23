import asyncio
import sqlite3
import threading
import unittest
from ai_agent_engine.agent_message_bus import AgentMessageBus, MessagePrincipal
from ai_agent_engine.agent_message_mcp import register_message_tools

class MailToolsTests(unittest.TestCase):
    def test_roundtrip_dedupe_and_role_denial(self):
        try:
            import mcp
        except ImportError:
            self.skipTest("optional MCP dependency")
        class Server:
            def __init__(self): self.tools={}
            def tool(self):
                def add(fn):
                    self.tools[fn.__name__]=fn
                    return fn
                return add
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        bus=AgentMessageBus(db,threading.RLock(),owner_id="owner",project_id="project")
        server=Server()
        roles={a:MessagePrincipal("owner","project",a,frozenset({b}))
               for a,b in (("gpt1","gpt2"),("gpt2","gpt1"))}
        register_message_tools(server,bus,roles)
        self.assertEqual(set(server.tools),{"message_send","message_receive","message_ack","message_status","message_list"})
        def call(name,**args): return asyncio.run(server.tools[name](**args))
        first=call("message_send",agent_id="gpt1",recipient_id="gpt2",body="РўРѕС‡РЅС‹Р№ С‚РµРєСЃС‚",request_id="mail_test_0001")
        replay=call("message_send",agent_id="gpt1",recipient_id="gpt2",body="РўРѕС‡РЅС‹Р№ С‚РµРєСЃС‚",request_id="mail_test_0001")
        self.assertEqual(first["message_id"],replay["message_id"])
        incoming=call("message_receive",agent_id="gpt2")
        self.assertEqual(incoming["messages"][0]["body"],"РўРѕС‡РЅС‹Р№ С‚РµРєСЃС‚")
        with self.assertRaisesRegex(Exception,"MESSAGE_ROLE_DENIED"):
            call("message_receive",agent_id="outside")
        with self.assertRaisesRegex(Exception,"MESSAGE_NOT_FOUND"):
            call("message_ack",agent_id="gpt1",message_id=first["message_id"])
        call("message_ack",agent_id="gpt2",message_id=first["message_id"])
        self.assertEqual(call("message_list",agent_id="gpt2"),{"messages":[]})
        self.assertEqual(call("message_status",agent_id="gpt1",message_id=first["message_id"])["status"],"ACKED")

    def test_real_mcp_protocol_wraps_empty_and_nonempty_inbox(self):
        try:
            from mcp import Client
            from mcp.server import MCPServer
        except ImportError:
            self.skipTest("optional MCP dependency")
        import json
        async def scenario():
            db=sqlite3.connect(":memory:",check_same_thread=False)
            self.addCleanup(db.close)
            bus=AgentMessageBus(db,threading.RLock(),owner_id="o",project_id="p")
            server=MCPServer("mail-protocol")
            register_message_tools(server,bus,{a:MessagePrincipal("o","p",a,frozenset({b}))
                for a,b in (("gpt1","gpt2"),("gpt2","gpt1"))})
            async with Client(server) as client:
                async def call(name,**kwargs):
                    result=await client.call_tool(name,kwargs)
                    self.assertFalse(result.is_error)
                    self.assertEqual(len(result.content),1)
                    return json.loads(result.content[0].text)
                self.assertEqual(await call("message_receive",agent_id="gpt2"),{"messages":[]})
                sent=await call("message_send",agent_id="gpt1",recipient_id="gpt2",
                    body="Exact protocol text",request_id="protocol_test01")
                received=await call("message_receive",agent_id="gpt2")
                self.assertEqual(received["messages"][0]["message_id"],sent["message_id"])
                self.assertEqual(received["messages"][0]["body"],"Exact protocol text")
                await call("message_ack",agent_id="gpt2",message_id=sent["message_id"])
                self.assertEqual(await call("message_list",agent_id="gpt2"),{"messages":[]})
        asyncio.run(scenario())
