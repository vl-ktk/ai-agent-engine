import unittest

from ai_agent_engine.agent_keycloak_realm import build_realm


class AgentKeycloakRealmTest(unittest.TestCase):
    def options(self):
        return dict(issuer_origin="https://auth.example.invalid",
                    resource="https://mcp.example.invalid/mcp",
                    callback="https://chatgpt.com/connector_platform_oauth_redirect",
                    client_id="aie-chatgpt", client_secret="a" * 64)

    def test_realm_contract(self):
        inputs = self.options()
        realm = build_realm(**inputs)
        self.assertEqual(realm["realm"], "aie-agents")
        self.assertNotIn("users", realm)
        self.assertEqual(realm["attributes"]["frontendUrl"], inputs["issuer_origin"])
        self.assertFalse(realm["registrationAllowed"])
        self.assertEqual(realm["accessTokenLifespan"], 120)
        resource, client = realm["clients"]
        self.assertEqual(resource["attributes"]["resource_url"], inputs["resource"])
        self.assertEqual(client["redirectUris"], [inputs["callback"]])
        self.assertFalse(client["publicClient"])
        self.assertFalse(client["directAccessGrantsEnabled"])
        self.assertFalse(client["serviceAccountsEnabled"])
        self.assertEqual(client["attributes"]["pkce.code.challenge.method"], "S256")
        self.assertEqual(client["attributes"]["access.token.header.type.rfc9068"], "true")
        self.assertEqual(client["defaultClientScopes"], ["agent.mailbox"])
        self.assertEqual(realm["clientScopes"][0]["protocolMappers"][0]["protocolMapper"],
                         "oidc-sub-mapper")

    def test_reject_invalid_inputs(self):
        for key, value in [
            ("issuer_origin", "http://auth.example.invalid"),
            ("issuer_origin", "https://auth.example.invalid/realms/other"),
            ("resource", "https://mcp.example.invalid/other"),
            ("callback", "https://chatgpt.com/connector/oauth/*/callback"),
            ("callback", "https://evil.example.invalid/callback"),
            ("callback", "https://chatgpt.com/connector/oauth/example/callback"),
            ("callback", "https://chatgpt.com:443/connector_platform_oauth_redirect"),
            ("callback", "https://chatgpt.com/connector/oauth/%2f"),
            ("callback", "https://chatgpt.com/connector/oauth/callback?x=1"),
            ("client_id", "aie-mailbox-resource"),
            ("client_secret", "short"),
        ]:
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    build_realm(**{**self.options(), key: value})

    def test_callback_id_specific(self):
        inputs = {**self.options(), "callback": "https://chatgpt.com/connector/oauth/fixture-id_123"}
        self.assertEqual(build_realm(**inputs)["clients"][1]["redirectUris"], [inputs["callback"]])

    def test_public_ip_realm_frontend(self):
        origin = "https://8.8.8.8"
        realm = build_realm(**{**self.options(), "issuer_origin": origin})
        self.assertEqual(realm["attributes"]["frontendUrl"], origin)
