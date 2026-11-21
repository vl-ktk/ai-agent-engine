"""WEB-18 browser inventory must never inspect session/profile contents."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


PATH = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_chrome_probe.py"
spec = importlib.util.spec_from_file_location("web18_chrome_probe", PATH)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ChromeInventoryTests(unittest.TestCase):
    def test_only_three_explicit_loopback_ports(self):
        visited = []

        class Connected:
            def __enter__(self):
                return None

            def __exit__(self, *args):
                return False

        def connect(address, timeout):
            visited.append((address, timeout))
            if address[1] == 9223:
                raise ConnectionRefusedError()
            return Connected()

        with patch.object(probe.socket, "create_connection", side_effect=connect):
            self.assertEqual(probe._tcp_listeners(), [9222, 9224])
        self.assertEqual(visited, [(('127.0.0.1', port), 0.35) for port in (9222, 9223, 9224)])

    def test_unexpected_release_blocks_without_runtime_scan(self):
        with patch.object(probe.os, "geteuid", return_value=0), \
                patch.object(probe.os, "readlink", return_value="releases/" + "b" * 40), \
                patch.dict(probe.os.environ, {
                    "AE_REQUEST_SHA": "a" * 40, "AE_SOURCE_SHA": "a" * 40,
                    "AE_EVIDENCE": "/root/evidence", "AE_EXPECTED_CURRENT": "a" * 40,
                }), patch.object(probe, "_installed") as installed, \
                patch.object(probe, "_tcp_listeners") as listeners:
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                probe.main()
            installed.assert_not_called()
            listeners.assert_not_called()


if __name__ == "__main__":
    unittest.main()
