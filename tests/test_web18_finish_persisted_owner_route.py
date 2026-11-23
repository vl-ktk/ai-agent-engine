"""Synthetic verification for finishing an already persisted owner route."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


FILE = (Path(__file__).resolve().parents[1] /
        "ops/admin-scripts/web18_finish_persisted_owner_route.py")
SPEC = importlib.util.spec_from_file_location(
    "web18_finish_persisted_owner_route", FILE,
)
assert SPEC is not None and SPEC.loader is not None
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class PersistedOwnerRouteActivationTests(unittest.TestCase):
    def test_reuses_only_staged_source_release(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            launcher = root / "releases" / mod.STAGED_ADDON / "venv/bin/python"
            launcher.parent.mkdir(parents=True)
            launcher.write_text("synthetic venv launcher")
            external = mock.Mock(return_value=b"STAGED_OWNER_ADDON_READY\n")
            base = SimpleNamespace(APP=root, STATE=root, external=external)
            self.assertEqual(mod.staged_source(base), launcher)
            call = external.call_args
            self.assertIn("/usr/sbin/runuser", call.args[0])
            self.assertIn("ae-runtime", call.args[0])
            self.assertIn(str(launcher), call.args[0])

    def test_missing_or_symlinked_release_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            base = SimpleNamespace(APP=root, STATE=root,
                                   external=mock.Mock())
            with self.assertRaisesRegex(
                RuntimeError, "OWNER_STAGED_RELEASE_HOLD",
            ):
                mod.staged_source(base)
            (root / "releases").mkdir()
            (root / "releases" / mod.STAGED_ADDON).symlink_to(root)
            with self.assertRaisesRegex(
                RuntimeError, "OWNER_STAGED_RELEASE_HOLD",
            ):
                mod.staged_source(base)
            base.external.assert_not_called()

    def test_tunnel_poll_checks_existing_unit(self):
        base = SimpleNamespace(
            TUNNEL="ae-web18-tunnel.service",
            system_active=mock.Mock(side_effect=[False, False, True]),
        )
        with mock.patch.object(mod.time, "sleep") as delay:
            self.assertTrue(mod.tunnel_ready(base))
            self.assertEqual(delay.call_count, 2)
        self.assertEqual(base.system_active.call_count, 3)
        base.system_active.assert_called_with(base.TUNNEL)

    def test_persisted_binding_is_not_repeated(self):
        source = FILE.read_text(encoding="utf-8")
        self.assertIn("OWNER_EXISTING_ROUTE_REQUIRED_HOLD", source)
        self.assertIn("routes_verified(urls[1])", source)
        self.assertIn('"restart", base.TUNNEL', source)
        self.assertIn("OWNER_ROUTE_LOST_AFTER_TUNNEL_HOLD", source)
        self.assertNotIn("base.bind_once(", source)
        self.assertNotIn("browser_send(", source)
        self.assertNotIn("message_send(", source)
        self.assertNotIn("browser_fill(", source)
        self.assertNotIn("browser_navigate(", source)


if __name__ == "__main__":
    unittest.main()
