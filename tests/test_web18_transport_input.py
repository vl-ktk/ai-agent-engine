"""Synthetic checks of the WEB-18 transport secret boundary; no real credentials."""
import base64
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location("web18_key_input",Path(__file__).parents[1]/"scripts/web18_store_tunnel_key.py")
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class TransportInputTests(unittest.TestCase):
    def test_invalid_input_never_reads_github_credentials(self):
        with patch.object(module,"github_auth") as auth:
            for value in ("",None,"sk-short","sk-"+("x"*50)+"\nsecret","sk-"+("x"*4097)):
                with self.subTest(value_type=type(value).__name__):
                    with self.assertRaises(ValueError):
                        module.store_secret(value)
            auth.assert_not_called()

    def test_github_receives_only_public_key_sealed_ciphertext(self):
        try:
            from nacl.public import PrivateKey,SealedBox
        except ImportError:
            self.skipTest("Optional PyNaCl secure local input dependency")
        private=PrivateKey.generate()
        sentinel="sk-"+("synthetic_transport_boundary_"*3)
        captured=[]
        class Response:
            status=201
            def __enter__(self): return self
            def __exit__(self,*args): pass
        def send(request,**kwargs):
            captured.append(request)
            return Response()
        with patch.object(module,"github_auth",return_value={"Authorization":"Bearer synthetic-github"}), \
             patch.object(module,"public_key",return_value={"key_id":"synthetic","key":base64.b64encode(bytes(private.public_key)).decode()}), \
             patch.object(module.urllib.request,"urlopen",side_effect=send):
            module.store_secret(sentinel)
        self.assertEqual(len(captured),1)
        request=captured[0]
        self.assertEqual(request.full_url,module.SECRET_URL)
        self.assertEqual(request.method,"PUT")
        self.assertNotIn(sentinel.encode(),request.data)
        body=json.loads(request.data)
        self.assertEqual(set(body),{"encrypted_value","key_id"})
        self.assertEqual(SealedBox(private).decrypt(base64.b64decode(body["encrypted_value"])),sentinel.encode())
