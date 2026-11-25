"""Build the dedicated Keycloak realm configuration from approved deployment inputs.

No network, account creation, filesystem writes or deployment. The caller provides
the actual pre-registered client secret through a private channel and must never
log the returned dictionary. No users or admin accounts are created here.
Derived from the successful real Keycloak 26.8.2 fixture, CI 45491301726.
"""
import re
from urllib.parse import urlsplit

from .agent_oauth_resource import SCOPE, _https


def build_realm(*, issuer_origin, resource, callback, client_id, client_secret):
    for value in (issuer_origin, resource, callback):
        _https(value)
        if "*" in value or "\\" in value:
            raise ValueError("KEYCLOAK_EXACT_URL_REQUIRED")
    _https(resource, resource=True)
    origin = urlsplit(issuer_origin)
    if origin.path or issuer_origin.endswith("/"):
        raise ValueError("KEYCLOAK_ORIGIN_REQUIRED")
    cb = urlsplit(callback)
    # OpenAI production callback forms, not a wildcard redirect allowlist.
    if cb.netloc != "chatgpt.com" or not (
            cb.path == "/connector_platform_oauth_redirect"
            or re.fullmatch(r"/connector/oauth/[A-Za-z0-9_-]{1,256}", cb.path)):
        raise ValueError("KEYCLOAK_CHATGPT_CALLBACK_REQUIRED")
    if type(client_id) is not str or not re.fullmatch("[A-Za-z0-9_.-]{1,128}", client_id) or client_id == "aie-mailbox-resource":
        raise ValueError("KEYCLOAK_CLIENT_ID_REQUIRED")
    if type(client_secret) is not str or not re.fullmatch("[A-Za-z0-9_-]{32,256}", client_secret):
        raise ValueError("KEYCLOAK_PRIVATE_CLIENT_SECRET_REQUIRED")
    return {
        "realm": "aie-agents", "enabled": True, "sslRequired": "all",
        "registrationAllowed": False, "resetPasswordAllowed": False,
        # Realm-specific frontend keeps the master realm on its local hostname.
        "attributes": {"frontendUrl": issuer_origin},
        "accessTokenLifespan": 120,
        "clientScopes": [{
            "name": SCOPE, "protocol": "openid-connect",
            "attributes": {"include.in.token.scope": "true"},
            "protocolMappers": [{
                "name": "authenticated-subject", "protocol": "openid-connect",
                "protocolMapper": "oidc-sub-mapper",
                "config": {"access.token.claim": "true", "introspection.token.claim": "true"}
            }, {
                "name": "resource-audience", "protocol": "openid-connect",
                "protocolMapper": "oidc-audience-mapper",
                "config": {"included.client.audience": "aie-mailbox-resource",
                           "access.token.claim": "true", "id.token.claim": "false"}
            }]
        }],
        "clients": [
            {"clientId": "aie-mailbox-resource", "enabled": True, "protocol": "openid-connect",
             "bearerOnly": True, "standardFlowEnabled": False,
             "directAccessGrantsEnabled": False, "serviceAccountsEnabled": False,
             "attributes": {"resource_url": resource}},
            {"clientId": client_id, "enabled": True, "protocol": "openid-connect",
             "publicClient": False, "clientAuthenticatorType": "client-secret",
             "secret": client_secret, "standardFlowEnabled": True,
             "directAccessGrantsEnabled": False, "serviceAccountsEnabled": False,
             "redirectUris": [callback], "defaultClientScopes": [SCOPE], "optionalClientScopes": [],
             "attributes": {"pkce.code.challenge.method": "S256",
                            "access.token.header.type.rfc9068": "true"},
             "protocolMappers": [{
                 "name": "client-id", "protocol": "openid-connect",
                 "protocolMapper": "oidc-hardcoded-claim-mapper",
                 "config": {"claim.name": "client_id", "claim.value": client_id,
                            "jsonType.label": "String", "access.token.claim": "true",
                            "id.token.claim": "false"}
             }]}
        ]
    }
