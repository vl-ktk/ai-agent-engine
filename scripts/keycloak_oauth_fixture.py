"""Disposable Keycloak 26.8.2 authorization-code/PKCE integration test.

Run only on an isolated CI runner with the checksum-verified release extracted.
Loopback TLS, synthetic users, no real account/connector, no production DB.
No raw tokens, passwords, OAuth response bodies or server logs in output.
"""
import base64
import hashlib
from html.parser import HTMLParser
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from ai_agent_engine.agent_oauth_resource import JWTAccessVerifier, SCOPE
from ai_agent_engine.agent_oauth_preflight import inspect_issuer_metadata

CLIENT = "fixture-mcp-client"
RESOURCE = "https://mcp.example.invalid/mcp"


class Hold(RuntimeError):
    pass


def require(value, code):
    if not value:
        raise Hold(code)


def report(code):
    print("KEYCLOAK_FIXTURE " + code, flush=True)


def realm(origin, passwords, fixture_secret):
    return {
        "realm": "fixture", "enabled": True, "sslRequired": "all",
        "registrationAllowed": False, "resetPasswordAllowed": False,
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
                "config": {"included.client.audience": "fixture-resource",
                           "access.token.claim": "true", "id.token.claim": "false"}
            }]
        }],
        "clients": [
            {"clientId": "fixture-resource", "enabled": True, "protocol": "openid-connect",
             "bearerOnly": True, "standardFlowEnabled": False,
             "directAccessGrantsEnabled": False, "serviceAccountsEnabled": False,
             "attributes": {"resource_url": RESOURCE}},
            {"clientId": CLIENT, "enabled": True, "protocol": "openid-connect",
             "publicClient": False, "clientAuthenticatorType": "client-secret",
             "secret": fixture_secret, "standardFlowEnabled": True,
             "directAccessGrantsEnabled": False, "serviceAccountsEnabled": False,
             "redirectUris": [origin+"/fixture-callback"],
             "defaultClientScopes": [SCOPE], "optionalClientScopes": [],
             "attributes": {"pkce.code.challenge.method": "S256",
                            "access.token.header.type.rfc9068": "true"},
             "protocolMappers": [{
                 "name": "client-id", "protocol": "openid-connect",
                 "protocolMapper": "oidc-hardcoded-claim-mapper",
                 "config": {"claim.name": "client_id", "claim.value": CLIENT,
                            "jsonType.label": "String", "access.token.claim": "true",
                            "id.token.claim": "false"}
             }]}
        ],
        "users": [{"username": name, "enabled": True, "emailVerified": True,
                   "firstName": "Fixture", "lastName": name,
                   "email": name+"@example.invalid",
                   "requiredActions": [],
                   "credentials": [{"type": "password", "value": password,
                                    "temporary": False}]}
                  for name,password in passwords.items()]
    }


class LoginForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.action = None
        self.hidden = {}
        self.inside = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.inside = attrs.get("id") == "kc-form-login"
            if self.inside:
                self.action = attrs.get("action")
        if self.inside and tag == "input" and attrs.get("type") == "hidden" and attrs.get("name"):
            self.hidden[attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False


class LocalRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, origin):
        self.origin = origin

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never navigate to any external site or actually invoke the callback.
        require(newurl.startswith(self.origin+"/"), "REDIRECT_OUTSIDE_FIXTURE")
        if urllib.parse.urlsplit(newurl).path == "/fixture-callback":
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def opener(origin, context):
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context),
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), LocalRedirect(origin))


def data_request(client, url, fields=None):
    body = None if fields is None else urllib.parse.urlencode(fields).encode()
    with client.open(url, data=body, timeout=10) as response:
        data = response.read(1048577)
    require(len(data) <= 1048576, "RESPONSE_TOO_LARGE")
    return json.loads(data)


def authorize(origin, issuer, context, user, password, *, resource=RESOURCE):
    client = opener(origin, context)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    fields = {"client_id": CLIENT, "response_type": "code", "scope": "openid "+SCOPE,
              "redirect_uri": origin+"/fixture-callback", "state": state,
              "code_challenge": challenge, "code_challenge_method": "S256",
              "resource": resource}
    auth = issuer+"/protocol/openid-connect/auth?"+urllib.parse.urlencode(fields)
    with client.open(auth,timeout=10) as response:
        parser = LoginForm()
        parser.feed(response.read(1048576).decode("utf-8"))
    require(parser.action and parser.action.startswith(origin+"/"), "LOGIN_FORM_MISSING")
    form = {**parser.hidden, "username": user, "password": password}
    try:
        with client.open(parser.action,data=urllib.parse.urlencode(form).encode(),timeout=10):
            raise Hold("LOGIN_CALLBACK_MISSING")
    except urllib.error.HTTPError as err:
        require(err.code in (302,303), "LOGIN_HTTP_REJECTED")
        target = err.headers.get("Location","")
        require(target.startswith(origin+"/fixture-callback?"), "LOGIN_CALLBACK_MISMATCH")
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(target).query)
        require(params.get("state") == [state] and len(params.get("code",[])) == 1,
                "LOGIN_CODE_OR_STATE_MISSING")
        return client, params["code"][0], verifier


def exchange(client, issuer, origin, code, verifier, fixture_secret, *, resource=RESOURCE):
    return data_request(client, issuer+"/protocol/openid-connect/token", {
        "grant_type": "authorization_code", "client_id": CLIENT,
        "client_secret": fixture_secret,
        "redirect_uri": origin+"/fixture-callback", "code": code,
        "code_verifier": verifier, "resource": resource})


def rejected(operation, code):
    try:
        operation()
    except urllib.error.HTTPError as err:
        require(err.code in (400,401,403), code)
        return
    raise Hold(code)


def token_diagnostics(token, public_key, issuer):
    """Fixture-only failure report. Never return or print a claim value."""
    import jwt
    from ai_agent_engine.agent_connection_binding import VerifiedConnection, AgentConnectionDenied

    try:
        header = jwt.get_unverified_header(token)
        data = jwt.decode(token, public_key, algorithms=["RS256"],
                          options={"verify_signature": True, "verify_exp": False,
                                   "verify_iat": False, "verify_nbf": False,
                                   "verify_aud": False, "verify_iss": False,
                                   "verify_sub": False, "verify_jti": False})
    except (jwt.PyJWTError, TypeError, ValueError):
        return ("SIGNATURE_OR_JWT_INVALID",)
    issues = []
    def check(ok, code):
        if not ok:
            issues.append(code)
    check(header.get("typ") in ("at+jwt", "application/at+jwt"), "HEADER_TYPE")
    check(not any(k in header for k in ("jku", "x5u", "jwk", "crit")), "HEADER_FIELDS")
    check(data.get("iss") == issuer, "ISSUER")
    aud = data.get("aud")
    check(aud == RESOURCE, "AUDIENCE_SINGLETON_ARRAY" if aud == [RESOURCE] else "AUDIENCE")
    check(data.get("client_id") == CLIENT,
          "CLIENT_ID_ABSENT" if "client_id" not in data else "CLIENT_ID")
    scope = data.get("scope")
    check(type(scope) is str and SCOPE in scope.split(), "SCOPE")
    jti = data.get("jti")
    check(type(jti) is str and 1 <= len(jti) <= 512, "JTI")
    try:
        VerifiedConnection("validation", "oauth", data.get("sub"))
    except (AgentConnectionDenied, TypeError, ValueError):
        issues.append("SUBJECT")
    exp, iat = data.get("exp"), data.get("iat")
    check(type(exp) is int and type(iat) is int and
          0 < exp - iat <= 600 and exp > time.time(), "TOKEN_LIFETIME")
    try:
        jwt.decode(token, public_key, algorithms=["RS256"], issuer=issuer,
                   audience=RESOURCE, options={"require": ["iss", "sub", "aud", "exp",
                                                           "iat", "client_id", "scope", "jti"]})
    except jwt.MissingRequiredClaimError:
        issues.append("REQUIRED_CLAIM")
    except jwt.InvalidAudienceError:
        issues.append("JWT_AUDIENCE")
    except jwt.InvalidIssuerError:
        issues.append("JWT_ISSUER")
    except jwt.ImmatureSignatureError:
        issues.append("JWT_NOT_YET_VALID")
    except jwt.ExpiredSignatureError:
        issues.append("JWT_EXPIRED")
    except (jwt.PyJWTError, TypeError, ValueError, OverflowError):
        issues.append("JWT_VALIDATION")
    return tuple(issues) or ("VERIFIER_OTHER",)


def exercise(home, root):
    import jwt
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    origin = f"https://127.0.0.1:{port}"
    issuer = origin+"/realms/fixture"
    cert, key = root/"cert.pem", root/"key.pem"
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes",
        "-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=127.0.0.1",
        "-addext","subjectAltName=IP:127.0.0.1"], check=True,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
    context = ssl.create_default_context(cafile=str(cert))
    passwords = {n: secrets.token_urlsafe(24) for n in ("alpha","beta")}
    fixture_secret = secrets.token_urlsafe(48)
    imports = home/"data/import"
    imports.mkdir(parents=True,exist_ok=True)
    config = imports/"fixture-realm.json"
    config.write_text(json.dumps(realm(origin,passwords,fixture_secret)),encoding="utf-8")
    config.chmod(0o600)
    env = dict(os.environ)
    env["JAVA_HOME"] = env["JAVA_HOME_21_X64"]
    env["PATH"] = env["JAVA_HOME"]+"/bin:"+env["PATH"]
    # The archive is disposable; no privileged install, admin bootstrap or public listener.
    process = subprocess.Popen([str(home/"bin/kc.sh"),"start-dev","--import-realm",
        "--features=resource-indicators","--http-host=127.0.0.1","--http-enabled=false",
        f"--https-port={port}",f"--hostname={origin}",
        f"--https-certificate-file={cert}",f"--https-certificate-key-file={key}"],
        env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    try:
        client = opener(origin,context)
        deadline = time.monotonic()+120
        while time.monotonic()<deadline:
            require(process.poll() is None,"SERVER_EXIT")
            try:
                metadata = data_request(client,issuer+"/.well-known/openid-configuration")
                break
            except (OSError,ValueError):
                time.sleep(1)
        else:
            raise Hold("SERVER_NOT_READY")
        report("SERVER_READY")
        protected = {"resource":RESOURCE,"authorization_servers":[issuer],"scopes_supported":[SCOPE]}
        issues = inspect_issuer_metadata(metadata,protected,issuer=issuer,resource=RESOURCE,
                                         client_auth_method="client_secret_post")
        if issues:
            report("METADATA_HOLD_"+",".join(issues))
            raise Hold("ISSUER_METADATA")
        report("DISCOVERY_PASS")
        # A wrong PKCE proof must never obtain a token. Use a fresh code for success.
        c,code,v = authorize(origin,issuer,context,"alpha",passwords["alpha"])
        rejected(lambda:exchange(c,issuer,origin,code,secrets.token_urlsafe(48),fixture_secret),
                 "PKCE_WRONG_PROOF_ACCEPTED")
        report("PKCE_REJECTION_PASS")
        c,code,v = authorize(origin,issuer,context,"alpha",passwords["alpha"])
        rejected(lambda:exchange(c,issuer,origin,code,v,secrets.token_urlsafe(48)),
                 "WRONG_CLIENT_SECRET_ACCEPTED")
        report("CLIENT_SECRET_REJECTION_PASS")
        c,code,v = authorize(origin,issuer,context,"alpha",passwords["alpha"])
        rejected(lambda:exchange(c,issuer,origin,code,v,fixture_secret,resource="https://other.example.invalid/mcp"),
                 "WRONG_RESOURCE_ACCEPTED")
        report("RESOURCE_REJECTION_PASS")
        require(metadata.get("jwks_uri","").startswith(origin+"/"),"JWKS_ORIGIN_MISMATCH")
        jwks = data_request(client,metadata["jwks_uri"])["keys"]
        subjects = []
        for name,password in passwords.items():
            c,code,v = authorize(origin,issuer,context,name,password)
            token_data = exchange(c,issuer,origin,code,v,fixture_secret)
            token = token_data["access_token"]
            header = jwt.get_unverified_header(token)
            matches = [k for k in jwks if k.get("kid")==header.get("kid") and k.get("kty")=="RSA"]
            require(len(matches)==1,"SIGNING_KEY_NOT_UNIQUE")
            public_key = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(matches[0]))
            verifier = JWTAccessVerifier(issuer=issuer,resource=RESOURCE,
                public_key_pem=public_key.public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo),
                client_ids=frozenset({CLIENT}))
            claims = verifier.claims(token)
            if claims is None:
                report("TOKEN_DIAGNOSTIC_"+",".join(token_diagnostics(token,public_key,issuer)))
                raise Hold("SIGNED_TOKEN_CONTRACT_MISMATCH")
            subjects.append(claims["sub"])
            refreshed = data_request(c,issuer+"/protocol/openid-connect/token",
                {"grant_type":"refresh_token","client_id":CLIENT,
                 "client_secret":fixture_secret,
                 "refresh_token":token_data["refresh_token"],"resource":RESOURCE})
            next_claims = verifier.claims(refreshed["access_token"])
            if next_claims is None:
                report("REFRESH_DIAGNOSTIC_"+",".join(token_diagnostics(refreshed["access_token"],public_key,issuer)))
                raise Hold("REFRESH_TOKEN_CONTRACT_MISMATCH")
            require(next_claims["sub"]==claims["sub"],"REFRESH_IDENTITY_MISMATCH")
            report("SIGNED_TOKEN_AND_REFRESH_PASS")
        require(len(set(subjects))==2,"SUBJECT_COLLISION")
        report("TWO_DISTINCT_SUBJECTS_PASS")
    finally:
        import signal
        try: os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError: pass
        try: process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid,signal.SIGKILL)
            process.wait(timeout=5)
        config.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory(prefix="ae-keycloak-fixture-") as folder:
            exercise(Path(sys.argv[1]).resolve(),Path(folder))
        report("PASS")
    except Hold as exc:
        report("HOLD "+str(exc))
        raise SystemExit(1) from None
    except Exception as exc:
        # Exception messages can contain redirect URLs, code or token values.
        report("HOLD "+type(exc).__name__)
        raise SystemExit(1) from None
