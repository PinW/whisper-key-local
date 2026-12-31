import io
import unittest
from importlib.metadata import PackageNotFoundError
from unittest.mock import patch

from src.whisper_key import dependencies


class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.installed = self.enterContext(patch.object(dependencies, 'is_installed_package', return_value=True))
        self.requirements = self.enterContext(patch.object(dependencies.metadata, 'requires'))
        self.version = self.enterContext(patch.object(dependencies.metadata, 'version'))
        self.output = self.enterContext(patch('sys.stdout', new_callable=io.StringIO))

    def test_installed_mismatches_print_once_and_return_plain_log_message(self):
        self.requirements.return_value = ['ctranslate2==4.9.5', 'numpy>=1.24', 'other<2']
        self.version.side_effect = ['4.7.1', PackageNotFoundError('numpy'), '3.0']
        message = dependencies.warn_dependency_mismatches()
        self.requirements.assert_called_once_with('whisper-key-local')
        warning = self.output.getvalue()
        self.assertEqual(warning.count('Dependency mismatch'), 1)
        self.assertIn('ctranslate2    4.7.1 installed, 4.9.5 required', warning)
        self.assertIn('numpy    not installed, >=1.24 required', warning)
        self.assertIn('other    3.0 installed, <2 required', warning)
        self.assertEqual(warning, f"\n ⚠︎ {message}\n\n")

    def test_matching_versions_and_other_platform_are_silent(self):
        self.requirements.return_value = ['library>=1.0', 'backend==4.9.5', "unused; sys_platform == 'other'"]
        self.version.side_effect = ['1.1', '4.9.5+rocm']
        dependencies.warn_dependency_mismatches()
        self.assertEqual(self.version.call_count, 2)
        self.assertEqual(self.output.getvalue(), '')

    def test_checkout_uses_project_dependencies(self):
        self.installed.return_value = False
        requirements = dependencies.project_requirements()
        self.assertTrue(any(spec.startswith('ctranslate2==') for spec in requirements))
        self.requirements.assert_not_called()

    def test_unavailable_metadata_does_not_block_startup(self):
        self.requirements.side_effect = PackageNotFoundError('whisper-key-local')
        with self.assertLogs(dependencies.__name__, level='WARNING'):
            dependencies.warn_dependency_mismatches()
        self.version.assert_not_called()
