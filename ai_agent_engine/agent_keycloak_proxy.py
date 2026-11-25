"""Render the public agent-realm proxy candidate. No live changes.

The caller must supply the unchanged, proven HTTPS-only edge config and
an approved IPv4 address. No MCP resource routes, admin routes or credentials.
Keycloak must retain its local TLS listener, enable trusted xforwarded headers
from loopback only, and use the realm frontendUrl for aie-agents.
"""
import ipaddress

REALM = "/realms/aie-agents"
PUBLIC_PATHS = (
    REALM + "/.well-known/openid-configuration",
    "/.well-known/oauth-authorization-server" + REALM,
    REALM + "/protocol/openid-connect/auth",
    REALM + "/protocol/openid-connect/token",
    REALM + "/protocol/openid-connect/certs",
    REALM + "/protocol/openid-connect/logout",
    REALM + "/login-actions/*",
    "/resources/*",
)
TRUST_PATH = "/etc/ae-oauth-edge/keycloak-trust.pem"
KEYCLOAK_PROXY_SETTINGS = "proxy-headers=xforwarded\nproxy-trusted-addresses=127.0.0.1/32\n"


def render_agent_proxy(ip, baseline):
    try:
        address = ipaddress.IPv4Address(ip)
    except (ValueError, TypeError):
        raise ValueError("PUBLIC_IPV4_REQUIRED") from None
    if str(address) != ip or not address.is_global:
        raise ValueError("PUBLIC_IPV4_REQUIRED")
    marker = "    respond 404\n}\n"
    if (type(baseline) is not str or baseline.count(marker) != 1
            or not baseline.endswith(marker)
            or ("https://" + ip + " {\n") not in baseline
            or ("    bind " + ip + "\n") not in baseline
            or "reverse_proxy" in baseline):
        raise ValueError("EXACT_HTTPS_BASELINE_REQUIRED")
    routes = """    @agent_auth path %s
    handle @agent_auth {
        reverse_proxy https://127.0.0.1:18443 {
            header_up Host %s
            header_up X-Forwarded-Host %s
            header_up X-Forwarded-Proto https
            header_up X-Forwarded-Port 443
            header_up -Forwarded
            header_up -X-Forwarded-Prefix
            header_up -X-Forwarded-Server
            header_up -X-Forwarded-Access-Token
            header_up -X-Forwarded-Client-Cert
            transport http {
                tls_trust_pool file %s
                tls_server_name 127.0.0.1
            }
        }
    }
    handle {
        respond 404
    }
}
""" % (" ".join(PUBLIC_PATHS), ip, ip, TRUST_PATH)
    return baseline[:-len(marker)] + routes
