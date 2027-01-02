import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(sys.platform == "win32" and os.getenv("WK_TEST_PIP_UPDATE") == "1",
                     "Set WK_TEST_PIP_UPDATE=1 to test both Windows pip launchers")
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
        environment.pop("WK_UPDATE_REQUEST", None)
        config = root / "whisperkey"
        config.mkdir()
        (config / "user_settings.yaml").write_text("update:\n  mode: auto\n  check: startup\n")
        index = root / "latest.json"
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
import ctypes
from pathlib import Path

def main():
    processes = (ctypes.c_ulong * 32)()
    count = ctypes.windll.kernel32.GetConsoleProcessList(processes, len(processes))
    if "TEST_SHELL_PID" in os.environ and int(os.environ["TEST_SHELL_PID"]) not in processes[:count]:
        raise RuntimeError("Restart left the original console")
    launcher = Path(sys.argv[0]).stem
    print(f"{launcher} {get_version()} {input()}", flush=True)
""")
            subprocess.run([python, "-m", "pip", "wheel", "--no-build-isolation", "-w", root, source],
                           cwd=root, env=environment, check=True)

        for name in ("whisper-key.exe", "wk.exe"):
            with self.subTest(launcher=name):
                subprocess.run([python, "-m", "pip", "install", "whisper-key-local==99.0.1"],
                               cwd=root, env=environment, check=True)
                launcher = scripts / name
                original = launcher.read_bytes()
                index.write_text('{"info":{"version":"99.0.3"}}')
                failed = subprocess.run([launcher], cwd=root, env=environment, timeout=60,
                                        capture_output=True, encoding="utf-8", errors="replace")
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn("Update failed", failed.stdout, failed.stdout + failed.stderr)
                self.assertEqual(launcher.read_bytes(), original)

                index.write_text('{"info":{"version":"99.0.2"}}')
                launch = f"./{name}" if name == "wk.exe" else f"cmd.exe /d /c {name}"
                command = ["powershell.exe", "-NoProfile", "-Command",
                           f"$env:TEST_SHELL_PID=$PID; {launch}; Write-Output shell-resumed"]
                result = subprocess.run(command, cwd=scripts, env=environment, timeout=60, input="terminal-input\n",
                                        creationflags=subprocess.CREATE_NO_WINDOW,
                                        capture_output=True, encoding="utf-8", errors="replace")
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, 0, output)
                self.assertIn("Whisper Key 99.0.2 installed. Restarting...", result.stdout, output)
                self.assertEqual(result.stdout.splitlines()[-2:],
                                 [f"{launcher.stem} 99.0.2 terminal-input", "shell-resumed"], output)
                self.assertNotIn("Failed to remove", result.stderr)
                next_launch = subprocess.run([launcher], cwd=root, env=environment, timeout=60, input="next-launch\n",
                                             capture_output=True, encoding="utf-8", errors="replace", check=True)
                self.assertEqual(next_launch.stdout.strip(), f"{launcher.stem} 99.0.2 next-launch")
                self.assertFalse(launcher.with_suffix(".exe.whisper-key-previous").exists())
                package = root / "venv" / "Lib" / "site-packages" / "whisper_key"
                self.assertTrue((package / "assets/sounds/app_ready.wav").is_file())
                self.assertTrue((package / "platform/windows/assets/tray_idle.png").is_file())
                for executable in ("wk.exe", "whisper-key.exe"):
                    with (scripts / executable).open("r+b"):
                        pass


if __name__ == "__main__":
    unittest.main()
