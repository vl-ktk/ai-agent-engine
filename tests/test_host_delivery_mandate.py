"""Owner mandate format tests; no live provider, browser or permission change."""
import json
import unittest

from ai_agent_engine.host_delivery_binding import build_mandate, parse_mandate
from ai_agent_engine.task_chain_delivery import ChainDeliveryAuthorization


def authorization(**overrides):
    values = {
        "owner_id": "vl-ktk",
        "project_id": "ai-agent-engine",
        "chain_id": "chain_" + "a" * 32,
        "spec_sha256": "b" * 64,
        "planner_id": "gpt1",
        "executor_id": "gpt2",
        "planner_route_revision": 1,
        "executor_route_revision": 2,
        "expires_at": 1800000000.0,
    }
    values.update(overrides)
    return ChainDeliveryAuthorization(**values)


class HostDeliveryMandateTests(unittest.TestCase):
    def test_round_trip_preserves_the_exact_scope(self):
        scope = authorization()
        raw = build_mandate(authorization=scope, browser_task_id="task_1",
                            chatgpt_project_id="g-p-example")
        digest, doc, parsed = parse_mandate(raw)
        self.assertEqual(len(digest), 32)
        self.assertEqual(parsed, scope)
        self.assertEqual(doc["browser_task_id"], "task_1")
        self.assertEqual(doc["chatgpt_project_id"], "g-p-example")

    def test_identical_scope_serializes_identically(self):
        first = build_mandate(authorization=authorization(), browser_task_id="task_1",
                              chatgpt_project_id="g-p-example")
        second = build_mandate(authorization=authorization(), browser_task_id="task_1",
                               chatgpt_project_id="g-p-example")
        self.assertEqual(first, second)

    def test_mandate_carries_no_command_text(self):
        raw = build_mandate(authorization=authorization(), browser_task_id="task_1",
                            chatgpt_project_id="g-p-example")
        doc = json.loads(raw.decode("utf-8"))
        self.assertEqual(set(doc), {"authorization", "browser_task_id",
                                    "chatgpt_project_id"})
        self.assertEqual(set(doc["authorization"]), {
            "owner_id", "project_id", "chain_id", "spec_sha256", "planner_id",
            "executor_id", "planner_route_revision", "executor_route_revision",
            "expires_at"})

    def test_build_rejects_a_foreign_authorization(self):
        with self.assertRaises(ValueError):
            build_mandate(authorization={"owner_id": "vl-ktk"}, browser_task_id="t",
                          chatgpt_project_id="g-p-example")

    def test_parse_rejects_unexpected_or_missing_fields(self):
        raw = build_mandate(authorization=authorization(), browser_task_id="task_1",
                            chatgpt_project_id="g-p-example")
        doc = json.loads(raw.decode("utf-8"))
        for mutation in (
            lambda d: d.update({"extra": "value"}),
            lambda d: d.pop("browser_task_id"),
            lambda d: d.update({"browser_task_id": 7}),
            lambda d: d.update({"chatgpt_project_id": ""}),
            lambda d: d["authorization"].pop("expires_at"),
            lambda d: d["authorization"].update({"expires_at": "soon"}),
        ):
            broken = json.loads(raw.decode("utf-8"))
            mutation(broken)
            with self.assertRaises(ValueError):
                parse_mandate(json.dumps(broken).encode("utf-8"))

    def test_parse_rejects_duplicate_fields(self):
        raw = (b'{"authorization":{"owner_id":"vl-ktk"},"browser_task_id":"t",'
               b'"chatgpt_project_id":"g-p","browser_task_id":"u"}')
        with self.assertRaises(ValueError):
            parse_mandate(raw)

    def test_parse_rejects_non_object_and_oversized_input(self):
        with self.assertRaises(ValueError):
            parse_mandate(b"[]")
        with self.assertRaises(ValueError):
            parse_mandate(b"")


if __name__ == "__main__":
    unittest.main()
