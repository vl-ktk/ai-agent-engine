"""Signed synthetic OAuth access-token tests. No real issuer or secrets."""
import importlib.util
import time
import unittest

from ai_agent_engine.agent_oauth_resource import JWTAccessVerifier, SCOPE, connection_subject


@unittest.skipUnless(importlib.util.find_spec("jwt") is not None and
                     importlib.util.find_spec("cryptography") is not None,
                     "optional OAuth verifier dependencies")
class OAuthAccessVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        cls.key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.other = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.pem = cls.key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo)

    def setUp(self):
        self.issuer = "https://issuer.example.invalid"
        self.resource = "https://mcp.example.invalid/mcp"
        self.verifier = JWTAccessVerifier(issuer=self.issuer,resource=self.resource,
            public_key_pem=self.pem,client_ids=frozenset({"fixture-client"}))

    def make(self, *, key=None, headers=None, **changes):
        import jwt
        now = int(time.time())
        data = dict(iss=self.issuer,sub="opaque-profile-a",aud=self.resource,
                    client_id="fixture-client",iat=now,exp=now+120,jti="fixture-id",scope=SCOPE)
        data.update(changes)
        return jwt.encode(data,key or self.key,algorithm="RS256",
                          headers={"typ":"at+jwt",**(headers or {})})

    def test_verified_subject_and_refresh(self):
        for jti in ("fixture-one","fixture-two"):
            result = self.verifier.claims(self.make(jti=jti))
            self.assertEqual(result["sub"],"opaque-profile-a")
            self.assertEqual(result["client_id"],"fixture-client")
            self.assertEqual(result["scope"],[SCOPE])
        a = connection_subject(self.issuer,"opaque-profile-a")
        self.assertNotEqual(a,connection_subject(self.issuer,"opaque-profile-b"))
        self.assertNotEqual(a,connection_subject("https://other.example.invalid","opaque-profile-a"))

    def test_wrong_signature_issuer_audience_and_type(self):
        tokens = [self.make(key=self.other),self.make(iss="https://other.example.invalid"),
                  self.make(aud="https://other.example.invalid/mcp"),
                  self.make(aud=[self.resource,"other"]),self.make(headers={"typ":"JWT"}),
                  self.make(headers={"jku":"https://other.example.invalid/keys"}),
                  "not-a-token"]
        for token in tokens:
            self.assertIsNone(self.verifier.claims(token))

    def test_invalid_scope_client_and_lifetime(self):
        now = int(time.time())
        for claims in ({"scope":"other"}, {"client_id":"wrong"}, {"sub":""},
                       {"sub":"invalid subject"}, {"exp":now-1,"iat":now-120},
                       {"iat":now+3600,"exp":now+3700}, {"exp":now+3600},
                       {"exp":str(now+120)}, {"jti":""}):
            self.assertIsNone(self.verifier.claims(self.make(**claims)))

    def test_configuration_rejects_insecure_urls_and_key(self):
        for issuer,resource,pem,clients in [
                ("http://issuer.example.invalid",self.resource,self.pem,{"fixture-client"}),
                (self.issuer,"https://mcp.example.invalid/other",self.pem,{"fixture-client"}),
                (self.issuer,self.resource,b"not-a-public-key",{"fixture-client"}),
                (self.issuer,self.resource,self.pem,set())]:
            with self.assertRaises(ValueError):
                JWTAccessVerifier(issuer=issuer,resource=resource,public_key_pem=pem,
                                  client_ids=frozenset(clients))
