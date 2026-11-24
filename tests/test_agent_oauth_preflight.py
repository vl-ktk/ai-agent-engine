import unittest
from ai_agent_engine.agent_oauth_preflight import inspect_issuer_metadata
from ai_agent_engine.agent_oauth_resource import SCOPE


class OAuthIssuerPreflightTests(unittest.TestCase):
    def setUp(self):
        self.issuer = "https://issuer.example.invalid/realms/fixture"
        self.resource = "https://mcp.example.invalid/mcp"
        self.metadata = {
            "issuer": self.issuer,
            "authorization_endpoint": self.issuer + "/authorize",
            "token_endpoint": self.issuer + "/token",
            "jwks_uri": self.issuer + "/keys",
            "code_challenge_methods_supported": ["S256"],
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": [SCOPE],
        }
        self.protected = {"resource": self.resource, "authorization_servers": [self.issuer],
                          "scopes_supported": [SCOPE]}

    def check(self):
        return inspect_issuer_metadata(self.metadata, self.protected,
            issuer=self.issuer, resource=self.resource)

    def test_provided_client_does_not_require_dcr_or_cimd(self):
        self.assertEqual(self.check(), ())

    def test_provided_confidential_client_requires_advertised_exact_method(self):
        self.metadata["token_endpoint_auth_methods_supported"] = ["client_secret_post"]
        self.assertEqual(self.check(), ("OAUTH_CLIENT_METHOD_MISSING",))
        self.assertEqual(inspect_issuer_metadata(self.metadata, self.protected,
            issuer=self.issuer, resource=self.resource,
            client_auth_method="client_secret_post"), ())
        self.assertEqual(inspect_issuer_metadata(self.metadata, self.protected,
            issuer=self.issuer, resource=self.resource,
            client_auth_method="client_secret_basic"), ("OAUTH_CLIENT_METHOD_MISSING",))

    def test_wrong_issuer_resource_and_missing_pkce(self):
        self.metadata["issuer"] += "/other"
        self.metadata["code_challenge_methods_supported"] = ["plain"]
        self.protected["resource"] += "/other"
        self.assertEqual(set(self.check()), {"OAUTH_ISSUER_MISMATCH", "OAUTH_RESOURCE_MISMATCH",
                                            "OAUTH_PKCE_MISSING"})

    def test_endpoint_origin_must_be_pinned(self):
        for value in ("http://issuer.example.invalid/token",
                      "https://other.example.invalid/token",
                      "https://issuer.example.invalid:8443/token",
                      "https://user@issuer.example.invalid/token"):
            self.metadata["token_endpoint"] = value
            self.assertEqual(self.check(), ("OAUTH_TOKEN_ENDPOINT_INVALID",))

    def test_missing_scopes_and_refresh(self):
        self.metadata["scopes_supported"] = []
        self.metadata["grant_types_supported"] = ["authorization_code"]
        self.protected["scopes_supported"] = []
        self.assertEqual(set(self.check()), {"OAUTH_RESOURCE_SCOPE_MISSING",
                                            "OAUTH_ISSUER_SCOPE_MISSING", "OAUTH_REFRESH_MISSING"})
