import unittest
from ai_agent_engine.agent_message_binding import host_agent_peers, parse_host_agent_peers


class HostAgentPeerTests(unittest.TestCase):
    def test_many_agents_and_provider_neutral_names(self):
        peers = {'manager': frozenset({'claude.review','local:qwen','gpt.worker'})}
        peers.update({a:frozenset({'manager'}) for a in peers['manager']})
        self.assertEqual(host_agent_peers(peers),peers)
        self.assertEqual(parse_host_agent_peers({a:list(p) for a,p in peers.items()}),peers)
        self.assertNotIn('local:qwen',peers['claude.review'])  # no implicit all-to-all

    def test_unknown_self_and_invalid_graph_rejected(self):
        for graph in ({'a':frozenset({'missing'})}, {'a':frozenset({'a'})},
                      {'a':['b'],'b':[]}, {'../a':frozenset()}, {}, []):
            with self.assertRaises(ValueError):
                host_agent_peers(graph)

    def test_json_peer_duplicates_and_untyped_values_rejected(self):
        for graph in ({'a':['b','b'],'b':[]}, {'a':'b'}, {'a':[5]}, {'a':{}}):
            with self.assertRaises(ValueError):
                parse_host_agent_peers(graph)

    def test_default_is_compatibility_copy_and_empty_peers_are_allowed(self):
        first = host_agent_peers()
        first.clear()
        self.assertEqual(set(host_agent_peers()),{'gpt1','gpt2'})
        self.assertEqual(host_agent_peers({'solo':frozenset()}),{'solo':frozenset()})
