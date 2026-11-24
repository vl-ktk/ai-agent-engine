"""Validate captured public OAuth discovery before enabling the agent resource.

No network, credential handling, registration, issuer creation or live writes.
Caller obtains metadata over verified HTTPS from approved endpoints.
A pass is a metadata compatibility check, not a token or login proof.
"""
from urllib.parse import urlsplit

from .agent_oauth_resource import SCOPE, _https


def _endpoint(value, expected_origin):
    try:
        _https(value)
        parsed = urlsplit(value)
        return (parsed.scheme, parsed.hostname, parsed.port or 443) == expected_origin
    except (ValueError, TypeError):
        return False


def _contains(document, key, value):
    items = document.get(key)
    return (type(items) is list and all(type(item) is str for item in items)
            and value in items)


def inspect_issuer_metadata(metadata, protected, *, issuer, resource,
                            client_auth_method="none"):
    """Check the pre-registered-client path against the pinned resource contract.

    Intentionally require one approved issuer, same-origin HTTPS AS endpoints,
    S256, authorization code, refresh, scope and client auth metadata. DCR/CIMD
    are not required for a provided client. No metadata URLs are followed here.
    Only fixed error codes returned; no raw documents or secrets.
    """
    _https(issuer)
    _https(resource, resource=True)
    if client_auth_method not in ("none", "client_secret_basic", "client_secret_post"):
        raise ValueError("OAUTH_CLIENT_METHOD_UNSUPPORTED")
    if type(metadata) is not dict or type(protected) is not dict:
        return ("OAUTH_METADATA_INVALID",)
    u = urlsplit(issuer)
    origin = (u.scheme, u.hostname, u.port or 443)
    checks = (
        (metadata.get("issuer") == issuer, "OAUTH_ISSUER_MISMATCH"),
        (protected.get("resource") == resource, "OAUTH_RESOURCE_MISMATCH"),
        (protected.get("authorization_servers") == [issuer], "OAUTH_AS_MISMATCH"),
        (_contains(protected, "scopes_supported", SCOPE), "OAUTH_RESOURCE_SCOPE_MISSING"),
        (_endpoint(metadata.get("authorization_endpoint"), origin), "OAUTH_AUTHORIZE_ENDPOINT_INVALID"),
        (_endpoint(metadata.get("token_endpoint"), origin), "OAUTH_TOKEN_ENDPOINT_INVALID"),
        (_endpoint(metadata.get("jwks_uri"), origin), "OAUTH_JWKS_ENDPOINT_INVALID"),
        (_contains(metadata, "code_challenge_methods_supported", "S256"), "OAUTH_PKCE_MISSING"),
        (_contains(metadata, "response_types_supported", "code"), "OAUTH_CODE_RESPONSE_MISSING"),
        (_contains(metadata, "grant_types_supported", "authorization_code"), "OAUTH_CODE_GRANT_MISSING"),
        (_contains(metadata, "grant_types_supported", "refresh_token"), "OAUTH_REFRESH_MISSING"),
        (_contains(metadata, "token_endpoint_auth_methods_supported", client_auth_method),
         "OAUTH_CLIENT_METHOD_MISSING"),
        (_contains(metadata, "scopes_supported", SCOPE), "OAUTH_ISSUER_SCOPE_MISSING"),
    )
    return tuple(code for ok, code in checks if not ok)
