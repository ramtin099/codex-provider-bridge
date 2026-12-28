"""Exercise the packaged Windows binary without a network request or real key."""
import json
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import win32crypt


def check():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        folder = home / "aban-local-v1"
        folder.mkdir()
        exe = folder / "AbanCodex.exe"
        shutil.copyfile("dist/AbanCodex.exe", exe)
        config = home / "config.toml"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        data = json.dumps(["unused", "test-token", port]).encode()
        vault = folder / "credentials.bin"
        vault.write_bytes(win32crypt.CryptProtectData(data, None, None, None, None, 1))

        config.write_text('model_provider = "openai"')
        denied = subprocess.run([exe, "auth"], capture_output=True, timeout=30)
        assert denied.returncode != 0 and not denied.stdout
        config.write_text('model_provider = "aban"')
        try:
            assert subprocess.check_output([exe, "auth"], timeout=35).strip() == b"test-token"
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                pass
        finally:
            config.write_text('model_provider = "openai"')
            for _ in range(50):
                try:
                    exe.unlink()
                    break
                except PermissionError:
                    time.sleep(.1)
            else:
                raise AssertionError("Bridge did not exit after switching providers")
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1", port)) != 0


if __name__ == "__main__":
    check()
