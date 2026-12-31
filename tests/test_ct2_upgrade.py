import unittest
from unittest.mock import Mock, patch

from src.whisper_key import main, onboarding


class CTranslateUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.config = Mock()
        self.config.config = {'onboarding': {'gpu': 'complete', 'gpu_class': 'amd_rdna2+'}}
        self.whisper = {'device': 'cuda', 'compute_type': 'int8_float16', 'model': 'tiny'}
        self.variant = self.enterContext(patch.object(onboarding.gpu, 'detect_ct2_variant', return_value='cuda'))
        self.runtime = self.enterContext(patch.object(onboarding.gpu, 'has_compatible_rocm_runtime', return_value=True))
        self.install_runtime = self.enterContext(patch.object(onboarding, '_pip_install', return_value=True))
        self.prompt = self.enterContext(patch.object(onboarding, 'prompt_choice', return_value=1))
        self.install = self.enterContext(patch.object(onboarding, '_install_rocm_wheel', return_value=True))
        self.restart = self.enterContext(patch.object(onboarding, 'restart_or_exit', side_effect=SystemExit))

    def test_upgrade_replaces_pypi_wheel_without_changing_precision(self):
        with self.assertRaises(SystemExit):
            main.run_gpu_onboarding(self.config, self.whisper)
        self.install.assert_called_once_with()
        self.install_runtime.assert_not_called()
        self.restart.assert_called_once()
        self.config.update_user_setting.assert_not_called()

    def test_missing_runtime_is_restored_before_wheel(self):
        self.runtime.return_value = False
        self.install_runtime.return_value = False
        result = main.run_gpu_onboarding(self.config, self.whisper)
        self.install_runtime.assert_called_once_with(onboarding.ROCM_72_PACKAGES)
        self.install.assert_not_called()
        self.assertEqual(result['device'], 'cpu')

    def test_already_using_rocm(self):
        self.variant.return_value = 'rocm'
        self.assertIs(main.run_gpu_onboarding(self.config, self.whisper), self.whisper)
        self.prompt.assert_not_called()

    def test_skip_or_failed_install_only_uses_cpu_this_session(self):
        self.install.return_value = False
        for choice in (2, 1):
            self.prompt.return_value = choice
            result = main.run_gpu_onboarding(self.config, self.whisper)
            self.assertEqual(result, {'device': 'cpu', 'compute_type': 'int8', 'model': 'tiny'})
            self.assertEqual(self.whisper['device'], 'cuda')
        self.install.assert_called_once()
        self.restart.assert_not_called()
        self.config.update_user_setting.assert_not_called()

    def test_other_setups_are_untouched(self):
        for gpu_class, device in [('nvidia', 'cuda'), ('amd_rdna1', 'cuda'), ('amd_rdna2+', 'cpu')]:
            self.config.config['onboarding']['gpu_class'] = gpu_class
            self.whisper['device'] = device
            self.assertIs(main.run_gpu_onboarding(self.config, self.whisper), self.whisper)
        self.variant.assert_not_called()


class AmdWheelTests(unittest.TestCase):
    def test_release_matches_pinned_version_and_python_abi(self):
        import tomllib
        from pathlib import Path

        project = tomllib.loads((Path(__file__).resolve().parents[1] / 'pyproject.toml').read_text(encoding='utf-8'))
        self.assertIn(f'ctranslate2=={onboarding._CT2_VERSION}', project['project']['dependencies'])
        for threaded, abi in [(0, 'cp314'), (1, 'cp314t')]:
            with patch.object(onboarding, '_PY_TAG', 'cp314'), \
                    patch.object(onboarding.sysconfig, 'get_config_var', return_value=threaded), \
                    patch.object(onboarding.subprocess, 'run', return_value=Mock(returncode=0)) as run:
                self.assertTrue(onboarding._install_rocm_wheel())
                url = run.call_args.args[0][-1]
                self.assertTrue(url.endswith(f'/v4.9.5/ctranslate2-4.9.5-cp314-{abi}-win_amd64.whl'))
