"""Offline trusted-host grant tests, not provider authentication or live MCP."""
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from ai_agent_engine.agent_connection_binding import (
    AgentConnectionBindings, AgentConnectionDenied, VerifiedConnection,
)
from ai_agent_engine.agent_message_bus import AgentMessageBus
from ai_agent_engine.chatgpt_web_routes import (
    BrowserChatObservation, ChatGPTProjectRouteRegistry,
)


class AgentConnectionBindingTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / "fixture.db"
        self.lock = threading.RLock()
        self.peers = {"alpha": frozenset({"beta"}), "beta": frozenset({"alpha"}),
                      "qa-3": frozenset()}
        self.db = sqlite3.connect(self.path)
        self.compose()
        for i, agent in enumerate(self.peers, 1):
            self.routes.bind_initial(agent_id=agent, observation=self.observation(agent, i))

    def compose(self):
        self.routes = ChatGPTProjectRouteRegistry(
            self.db, self.lock, owner_id="owner", project_id="project",
            chatgpt_project_id="external", allowed_agents=frozenset(self.peers))
        self.bindings = AgentConnectionBindings(self.routes, agent_peers=self.peers)
        self.bus = AgentMessageBus(self.db, self.lock, owner_id="owner", project_id="project")

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def observation(self, agent, i):
        cid = f"00000000-0000-4000-8000-{i:012d}"
        return BrowserChatObservation("owner", "project", agent, "external", cid,
                                      "https://chatgpt.com/c/"+cid, True)

    def identity(self, subject, owner="owner"):
        return VerifiedConnection(owner, "fixture-provider", subject)

    def grant(self, agent, identity, generation=0, revision=1):
        return self.bindings.approve(agent_id=agent, identity=identity,
            expected_generation=generation, expected_route_revision=revision)

    def test_same_host_distinct_identity_and_real_bus(self):
        a,b = self.identity("profile-a"),self.identity("profile-b")
        self.grant("alpha",a)
        self.grant("beta",b)
        self.assertIs(self.bindings._db,self.bus._db)
        self.assertIs(self.bindings._lock,self.bus._lock)
        posted = self.bindings.invoke(a, lambda p: self.bus.post(p,
            recipient_id="beta", kind="task", body="synthetic", request_id="fixture-0001"))
        received = self.bindings.invoke(b, lambda p: self.bus.inbox(p))
        self.assertEqual(received[0]["message_id"],posted["message_id"])
        before = self.db.total_changes
        with self.assertRaisesRegex(AgentConnectionDenied,"CONNECTION_AGENT_DENIED"):
            self.bindings.invoke(b, lambda p: self.fail("must not invoke"),
                                 claimed_agent_id="alpha")
        self.assertEqual(self.db.total_changes,before)

    def test_unverified_inputs_never_invoke(self):
        self.grant("alpha",self.identity("profile-a"))
        for identity in ("profile-a", {"subject":"profile-a"},
                         self.identity("profile-a","other-owner"),
                         self.identity("unknown")):
            with self.assertRaises(AgentConnectionDenied):
                self.bindings.invoke(identity,lambda p:self.fail("untrusted invocation"))

    def test_duplicate_subject_across_agents_and_projects_denied(self):
        a = self.identity("profile-a")
        self.grant("alpha",a)
        with self.assertRaisesRegex(AgentConnectionDenied,"SUBJECT_ALREADY_BOUND"):
            self.grant("beta",a)
        other = ChatGPTProjectRouteRegistry(self.db,self.lock,owner_id="owner",
            project_id="other",chatgpt_project_id="other-external",
            allowed_agents=frozenset({"alpha"}))
        cid = "00000000-0000-4000-8000-000000000099"
        other.bind_initial(agent_id="alpha",observation=BrowserChatObservation(
            "owner","other","alpha","other-external",cid,"https://chatgpt.com/c/"+cid,True))
        registry = AgentConnectionBindings(other,agent_peers={"alpha":frozenset()})
        with self.assertRaisesRegex(AgentConnectionDenied,"SUBJECT_ALREADY_BOUND"):
            registry.approve(agent_id="alpha",identity=a,expected_generation=0,
                             expected_route_revision=1)
        with self.assertRaisesRegex(AgentConnectionDenied,"GRANT_DENIED"):
            registry.invoke(a,lambda p:self.fail("cross project"))

    def test_rotate_stable_agent_revokes_stale_binding(self):
        a,b = self.identity("old-profile"),self.identity("new-profile")
        self.grant("alpha",a)
        current = self.routes.active(agent_id="alpha")
        self.routes.rotate(agent_id="alpha",observation=self.observation("alpha",9),
            expected_conversation_id=current.conversation_id,expected_revision=1,
            rotation_key="fixture-rotation")
        with self.assertRaisesRegex(AgentConnectionDenied,"ROUTE_CHANGED"):
            self.bindings.invoke(a,lambda p:self.fail("stale route"))
        with self.assertRaisesRegex(AgentConnectionDenied,"ROUTE_CHANGED"):
            self.grant("alpha",b,1,1)
        self.grant("alpha",b,1,2)
        with self.assertRaisesRegex(AgentConnectionDenied,"GRANT_DENIED"):
            self.bindings.invoke(a,lambda p:self.fail("old identity"))
        self.assertEqual(self.bindings.invoke(b,lambda p:p.agent_id),"alpha")

    def test_restart_revoke_and_cas(self):
        a = self.identity("profile-a")
        self.grant("alpha",a)
        self.db.close()
        self.db = sqlite3.connect(self.path)
        self.compose()
        self.assertEqual(self.bindings.invoke(a,lambda p:p.agent_id),"alpha")
        with self.assertRaisesRegex(AgentConnectionDenied,"GENERATION_CHANGED"):
            self.grant("alpha",self.identity("profile-new"))
        self.bindings.revoke(agent_id="alpha",expected_generation=1)
        with self.assertRaisesRegex(AgentConnectionDenied,"GRANT_DENIED"):
            self.bindings.invoke(a,lambda p:self.fail("revoked"))
        with self.assertRaisesRegex(AgentConnectionDenied,"SUBJECT_ALREADY_BOUND"):
            self.grant("beta",a)
        self.grant("alpha",a,2)
        self.assertEqual(self.bindings.invoke(a,lambda p:p.agent_id),"alpha")

    def test_third_agent_without_per_agent_source_or_plugin(self):
        identity = self.identity("third-profile")
        self.grant("qa-3",identity)
        self.assertEqual(self.bindings.invoke(identity,lambda p:(p.agent_id,p.allowed_peers)),
                         ("qa-3",frozenset()))
        with self.assertRaisesRegex(AgentConnectionDenied,"AGENT_DENIED"):
            self.grant("unregistered",self.identity("other-profile"))
        self.assertNotIn("third-profile",repr(identity))
        rows = self.db.execute("SELECT subject_digest FROM ae_agent_connection_grants").fetchall()
        self.assertNotIn("third-profile",repr(rows))
