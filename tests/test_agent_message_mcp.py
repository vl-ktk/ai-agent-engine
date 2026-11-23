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
        first=call("message_send",agent_id="gpt1",recipient_id="gpt2",body="Точный текст",request_id="mail_test_0001")
        replay=call("message_send",agent_id="gpt1",recipient_id="gpt2",body="Точный текст",request_id="mail_test_0001")
        self.assertEqual(first["message_id"],replay["message_id"])
        incoming=call("message_receive",agent_id="gpt2")
        self.assertEqual(incoming[0]["body"],"Точный текст")
        with self.assertRaisesRegex(Exception,"MESSAGE_ROLE_DENIED"):
            call("message_receive",agent_id="outside")
        with self.assertRaisesRegex(Exception,"MESSAGE_NOT_FOUND"):
            call("message_ack",agent_id="gpt1",message_id=first["message_id"])
        call("message_ack",agent_id="gpt2",message_id=first["message_id"])
        self.assertEqual(call("message_list",agent_id="gpt2"),[])
        self.assertEqual(call("message_status",agent_id="gpt1",message_id=first["message_id"])["status"],"ACKED")
