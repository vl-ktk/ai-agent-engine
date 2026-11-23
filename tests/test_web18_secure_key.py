"""Offline checks for WEB-18 protected credential input. No live secret access."""
import base64
import json
from unittest.mock import patch
import unittest
from scripts import web18_store_tunnel_key as module

try:
    from nacl.public import PrivateKey, SealedBox
except ImportError:
    PrivateKey=None

class ProtectedKeyTests(unittest.TestCase):
    def test_invalid_inputs_never_access_authentication(self):
        with patch.object(module,"github_auth") as auth:
            for value in (None,"","short","sk-"+"line\nbreak"*10):
                with self.subTest(value=type(value).__name__), self.assertRaises(ValueError):
                    module.store_secret(value)
            auth.assert_not_called()

    @unittest.skipUnless(PrivateKey is not None,"optional local key encryption library")
    def test_only_sealed_ciphertext_reaches_fixed_repository_secret(self):
        private=PrivateKey.generate()
        public=base64.b64encode(bytes(private.public_key)).decode()
        secret="sk-"+"synthetic-test-value-"*4
        captured=[]
        class Response:
            status=201
            def __enter__(self): return self
            def __exit__(self,*args): pass
        def send(request,timeout):
            captured.append(request)
            return Response()
        with patch.object(module,"github_auth",return_value={"Authorization":"Bearer test"}),              patch.object(module,"public_key",return_value={"key_id":"test-id","key":public}),              patch.object(module.urllib.request,"urlopen",side_effect=send):
            module.store_secret(secret)
        self.assertEqual(len(captured),1)
        request=captured[0]
        self.assertEqual(request.full_url,module.SECRET_URL)
        self.assertNotIn(secret.encode(),request.data)
        body=json.loads(request.data)
        self.assertEqual(body["key_id"],"test-id")
        decrypted=SealedBox(private).decrypt(base64.b64decode(body["encrypted_value"]))
        self.assertEqual(decrypted.decode(),secret)
        self.assertEqual(request.get_method(),"PUT")
