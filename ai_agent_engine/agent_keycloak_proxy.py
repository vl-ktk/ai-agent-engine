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


def render_mcp_proxy(ip, baseline, *, port):
    """Add only the two exact public OAuth resource routes to the proven edge.

    Internal legacy /mcp and all other runtime paths are not reachable from
    this edge. Host is the loopback upstream; SDK authorization is unchanged.
    """
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("MCP_LOOPBACK_PORT_REQUIRED")
    marker = "    handle {\n        respond 404\n    }\n}\n"
    if (type(baseline) is not str or not baseline.endswith(marker)
            or baseline.count(marker) != 1
            or ("https://" + ip + " {\n") not in baseline
            or ("    bind " + ip + "\n") not in baseline
            or "reverse_proxy https://127.0.0.1:18443" not in baseline
            or "agent-oauth" in baseline):
        raise ValueError("EXACT_AGENT_PROXY_REQUIRED")
    # Validate address before interpolation, not from a client argument.
    address = ipaddress.IPv4Address(ip)
    if not address.is_global or str(address) != ip:
        raise ValueError("PUBLIC_IPV4_REQUIRED")
    upstream = "127.0.0.1:" + str(port)
    routes = """    @agent_mcp path /mcp
    handle @agent_mcp {
        rewrite * /agent-oauth/mcp
        reverse_proxy %s {
            header_up Host %s
        }
    }
    @agent_mcp_metadata path /.well-known/oauth-protected-resource/mcp
    handle @agent_mcp_metadata {
        rewrite * /agent-oauth/.well-known/oauth-protected-resource/mcp
        reverse_proxy %s {
            header_up Host %s
        }
    }
""" % (upstream, upstream, upstream, upstream)
    return baseline[:-len(marker)] + routes + marker
