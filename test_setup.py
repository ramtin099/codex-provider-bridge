import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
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
        with patch.object(setup, "chat", return_value={"choices":[{"message":{"content":"ABAN_OK"}}]}):
            setup.setup(key, "example")
            setup.exe.write_bytes(b"old")
            with patch.object(setup.time, "sleep"):
                setup.setup(key, "example")
            self.assertEqual(setup.exe.read_bytes(), Path(setup.sys.executable).read_bytes())
            self.assertIn(b'auth-profile', setup.profile.read_bytes())
        self.assertNotIn(key.encode(), setup.cfg.read_bytes()+setup.profile.read_bytes())
        self.assertTrue(setup.cfg.read_bytes().startswith(self.original))
        setup.setup("", "", remove=True)
        self.assertEqual(setup.cfg.read_bytes(), self.original)
        self.assertFalse(setup.folder.exists())
