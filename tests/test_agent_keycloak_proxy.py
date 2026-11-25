import unittest

from ai_agent_engine.agent_keycloak_proxy import (
    KEYCLOAK_PROXY_SETTINGS, PUBLIC_PATHS, render_agent_proxy,
)


class AgentKeycloakProxyTest(unittest.TestCase):
    def baseline(self):
        return """{
    admin off
}
https://8.8.8.8 {
    bind 8.8.8.8
    respond 404
}
"""

    def test_public_routes(self):
        config = render_agent_proxy("8.8.8.8", self.baseline())
        for path in PUBLIC_PATHS:
            self.assertIn(path, config)
        for forbidden in ("/realms/master", "/admin/", "/metrics", "/health",
                          "/mcp", "tls_insecure_skip_verify", "/realms/*"):
            self.assertNotIn(forbidden, config)
        self.assertIn("handle {\n        respond 404", config)
        self.assertIn("tls_trust_pool file /etc/ae-oauth-edge/keycloak-trust.pem", config)
        self.assertIn("tls_server_name 127.0.0.1", config)

    def test_forwarded_headers(self):
        config = render_agent_proxy("8.8.8.8", self.baseline())
        self.assertIn("header_up X-Forwarded-Host 8.8.8.8", config)
        self.assertIn("header_up X-Forwarded-Proto https", config)
        self.assertIn("header_up X-Forwarded-Port 443", config)
        self.assertIn("header_up -Forwarded", config)
        self.assertIn("proxy-trusted-addresses=127.0.0.1/32", KEYCLOAK_PROXY_SETTINGS)

    def test_reject_wrong_baseline_or_address(self):
        for ip in ("127.0.0.1", "8.8.4.4", "8.8.8.8\n", "example.com"):
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                render_agent_proxy(ip, self.baseline())
        for text in ("", self.baseline().replace("respond 404", "respond 200"),
                     self.baseline().replace("admin off", "reverse_proxy")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                render_agent_proxy("8.8.8.8", text)
