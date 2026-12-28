import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from io import BytesIO
import subprocess
import setup


class InstallationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        folder = home / "aban-local-v1"
        paths = patch.multiple(setup, home=home, folder=folder, cfg=home/"config.toml",
                               profile=home/"aban.config.toml", exe=folder/"AbanCodex.exe",
                               vault=folder/"credentials.bin")
        paths.start()
        self.addCleanup(paths.stop)
        self.original = b'model = "example"\r\n'
        setup.cfg.write_bytes(self.original)

    def test_existing_profile_is_preserved(self):
        setup.profile.write_bytes(b"existing")
        with self.assertRaises(ValueError):
            setup.setup("", "")
        self.assertEqual(setup.profile.read_bytes(), b"existing")

    def test_bad_key_is_rejected(self):
        with self.assertRaises(ValueError):
            setup.setup("", "example")
        self.assertFalse(setup.folder.exists())

    def test_roundtrip(self):
        key = "sk-aban-" + "test-only"
        with patch.object(setup.secrets, "token_hex", return_value="token"), \
             patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout=b"token")), \
             patch.object(setup.urllib.request, "build_opener") as client:
            client.return_value.open.return_value = BytesIO(b"ABAN_OK response.completed")
            setup.setup(key, "example")
        self.assertNotIn(key.encode(), setup.cfg.read_bytes()+setup.profile.read_bytes())
        self.assertTrue(setup.cfg.read_bytes().startswith(self.original))
        setup.setup("", "", remove=True)
        self.assertEqual(setup.cfg.read_bytes(), self.original)
        self.assertFalse(setup.folder.exists())
