import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class InvalidSettingsTests(unittest.TestCase):
    def test_malformed_yaml_stops_startup_and_preserves_settings(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        directory = root / ('.whisperkey' if sys.platform == 'darwin' else 'whisperkey')
        directory.mkdir()
        settings = directory / 'user_settings.yaml'
        original = b'whisper:\n  model: small\naudio:\n  channels: [1, 2}\n'
        settings.write_bytes(original)
        environment = dict(os.environ, APPDATA=str(root), HOME=str(root))
        environment.pop('PYAPP', None)
        result = subprocess.run(
            [sys.executable, 'whisper-key.py', '--test'],
            cwd=Path(__file__).resolve().parents[2], env=environment,
            capture_output=True, encoding='utf-8', errors='replace', timeout=30,
        )
        self.assertEqual(settings.read_bytes(), original)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('user_settings.yaml', result.stdout)
        self.assertIn('Line 4, column 18', result.stdout)
        self.assertIn('restart Whisper Key', result.stdout)
        self.assertNotIn('Traceback', result.stderr)
