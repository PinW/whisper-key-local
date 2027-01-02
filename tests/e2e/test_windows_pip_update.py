import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == "win32" and os.getenv("WK_TEST_PIP_UPDATE") == "1",
                     "Set WK_TEST_PIP_UPDATE=1 to test both Windows launchers in new console windows")
class WindowsPipUpdateTests(unittest.TestCase):
    def test_installed_launchers_update_and_restart(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        project = Path(__file__).resolve().parents[2]
        scripts = root / "venv" / "Scripts"
        python = scripts / "python.exe"
        subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", root / "venv"], check=True)
        environment = dict(os.environ, APPDATA=str(root), PIP_REQUIRE_VIRTUALENV="1", PIP_NO_INDEX="1", PIP_NO_DEPS="1",
                           PIP_FIND_LINKS=root.as_uri(), PIP_DISABLE_PIP_VERSION_CHECK="1")
        environment.pop("PYAPP", None)
        config = root / "whisperkey"
        config.mkdir()
        (config / "user_settings.yaml").write_text("update:\n  mode: auto\n  check: startup\n")
        index = root / "latest.json"
        index.write_text('{"info":{"version":"99.0.2"}}')
        marker = root / "restarted"
        for version in ("99.0.1", "99.0.2"):
            source = root / version
            package = source / "src" / "whisper_key"
            shutil.copytree(project / "src" / "whisper_key", package, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy(project / "README.md", source)
            metadata = (project / "pyproject.toml").read_text(encoding="utf-8")
            (source / "pyproject.toml").write_text(
                re.sub(r'(?m)^version = .*$', f'version = "{version}"', metadata), encoding="utf-8")
            main = package / "main.py"
            if version == "99.0.1":
                main.write_text(main.read_text(encoding="utf-8").replace(
                    '"WhisperKeyLocal"', f'"WhisperKeyUpdateTest{os.getpid()}"'), encoding="utf-8")
                with (package / "update_checker.py").open("a") as checker:
                    checker.write(f"\nPYPI_URL = {index.as_uri()!r}\n")
            else:
                with main.open("a", encoding="utf-8") as entrypoint:
                    entrypoint.write("""
from pathlib import Path

def main():
    launcher = Path(sys.argv[0]).stem
    marker = Path(os.environ["APPDATA"]) / "restarted"
    marker.write_text(f"{launcher} {get_version()}")
""")
            subprocess.run([python, "-m", "pip", "wheel", "--no-build-isolation", "-w", root, source],
                           cwd=root, env=environment, check=True)

        for name in ("whisper-key.exe", "wk.exe"):
            with self.subTest(launcher=name):
                subprocess.run([python, "-m", "pip", "install", "whisper-key-local==99.0.1"],
                               cwd=root, env=environment, check=True)
                result = subprocess.run([scripts / name], cwd=root, env=environment, timeout=30,
                                        capture_output=True, encoding="utf-8", errors="replace")
                self.assertIn("Finishing the update", result.stdout, result.stdout + result.stderr)
                deadline = time.monotonic() + 45
                while not marker.exists() and time.monotonic() < deadline:
                    time.sleep(0.2)
                self.assertTrue(marker.exists(), "Updated launcher did not restart")
                self.assertEqual(marker.read_text(), f"{Path(name).stem} 99.0.2")
                marker.unlink()
                package = root / "venv" / "Lib" / "site-packages" / "whisper_key"
                self.assertTrue((package / "assets/sounds/app_ready.wav").is_file())
                self.assertTrue((package / "platform/windows/assets/tray_idle.png").is_file())
                for launcher in ("wk.exe", "whisper-key.exe"):
                    while True:
                        try:
                            with (scripts / launcher).open("r+b"):
                                break
                        except PermissionError:
                            if time.monotonic() >= deadline:
                                raise
                            time.sleep(0.1)


if __name__ == "__main__":
    unittest.main()
