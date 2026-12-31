import unittest
from unittest.mock import Mock, patch

from src.whisper_key import main, onboarding, update_checker


class CTranslateUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.config = Mock()
        self.config.config = {'onboarding': {'gpu': 'complete', 'gpu_class': 'amd_rdna2+'}}
        self.whisper = {'device': 'cuda', 'compute_type': 'int8_float16', 'model': 'tiny'}
        self.config.get_whisper_config.return_value = self.whisper
        self.variant = self.enterContext(patch.object(onboarding.gpu, 'detect_ct2_variant', return_value='cuda'))
        self.runtime = self.enterContext(patch.object(onboarding.gpu, 'has_compatible_rocm_runtime', return_value=True))
        self.install_runtime = self.enterContext(patch.object(onboarding, '_pip_install', return_value=True))
        self.prompt = self.enterContext(patch.object(onboarding, 'prompt_choice', return_value=1))
        self.install = self.enterContext(patch.object(onboarding, '_install_rocm_wheel', return_value=True))
        self.restart = self.enterContext(patch.object(onboarding, 'restart_or_exit', side_effect=SystemExit))

    def test_upgrade_restores_before_single_restart(self):
        self.variant.side_effect = ['cuda', 'rocm']
        events = Mock()
        events.attach_mock(self.install, 'wheel')
        events.upgrade.return_value.returncode = 0
        with patch.object(update_checker.subprocess, 'run', events.upgrade), \
                patch.object(update_checker, 'restart_or_exit', events.restart):
            update_checker.run_update('0.8.5', self.config)
        self.assertEqual([event[0] for event in events.mock_calls], ['upgrade', 'wheel', 'restart'])
        self.prompt.assert_not_called()
        self.install_runtime.assert_not_called()

    def test_update_skips_wheel_for_other_users(self):
        for gpu_class, device, status in [
            ('nvidia', 'cuda', 'complete'),
            ('amd_rdna1', 'cuda', 'complete'),
            ('amd_rdna2+', 'cpu', 'complete'),
            ('amd_rdna2+', 'cuda', 'skipped'),
        ]:
            self.config.config['onboarding'] = {'gpu': status, 'gpu_class': gpu_class}
            self.whisper['device'] = device
            with patch.object(update_checker.subprocess, 'run', return_value=Mock(returncode=0)), \
                    patch.object(update_checker, 'restart_or_exit') as restart:
                update_checker.run_update('0.8.5', self.config)
                restart.assert_called_once()
        self.variant.assert_not_called()

    def test_failed_app_update_does_not_touch_gpu(self):
        with patch.object(update_checker.subprocess, 'run', return_value=Mock(returncode=1)), \
                patch.object(update_checker, 'restart_or_exit') as restart:
            update_checker.run_update('0.8.5', self.config)
        self.variant.assert_not_called()
        restart.assert_not_called()

    def test_manual_upgrade_continues_without_prompt_or_restart(self):
        self.variant.side_effect = ['cuda', 'rocm']
        self.assertIs(main.run_gpu_onboarding(self.config, self.whisper), self.whisper)
        self.install.assert_called_once_with()
        self.install_runtime.assert_not_called()
        self.prompt.assert_not_called()
        self.restart.assert_not_called()
        self.config.update_user_setting.assert_not_called()

    def test_missing_runtime_is_restored_before_wheel(self):
        self.runtime.return_value = False
        self.install_runtime.return_value = False
        self.prompt.return_value = onboarding.USE_CPU
        result = main.run_gpu_onboarding(self.config, self.whisper)
        self.install_runtime.assert_called_once_with(onboarding.ROCM_72_PACKAGES)
        self.install.assert_not_called()
        self.assertEqual(result['device'], 'cpu')

    def test_already_using_rocm(self):
        self.variant.return_value = 'rocm'
        self.assertIs(main.run_gpu_onboarding(self.config, self.whisper), self.whisper)
        self.prompt.assert_not_called()

    def test_failed_install_offers_cpu_for_this_session(self):
        self.install.return_value = False
        self.prompt.return_value = onboarding.USE_CPU
        result = main.run_gpu_onboarding(self.config, self.whisper)
        self.assertEqual(result, {'device': 'cpu', 'compute_type': 'int8', 'model': 'tiny'})
        self.assertEqual(self.whisper['device'], 'cuda')
        self.install.assert_called_once()
        self.restart.assert_not_called()
        self.config.update_user_setting.assert_not_called()

    def test_retry_after_failed_install(self):
        self.install.side_effect = [False, True]
        self.variant.side_effect = ['cuda', 'cuda', 'rocm']
        self.assertIs(main.run_gpu_onboarding(self.config, self.whisper), self.whisper)
        self.prompt.assert_called_once()
        self.assertEqual(self.install.call_count, 2)

    def test_wrong_wheel_after_install_offers_exit(self):
        self.prompt.return_value = 3
        with self.assertRaises(SystemExit):
            main.run_gpu_onboarding(self.config, self.whisper)
        self.prompt.assert_called_once()
        self.config.update_user_setting.assert_not_called()

    def test_other_setups_are_untouched(self):
        for gpu_class, device in [('nvidia', 'cuda'), ('amd_rdna1', 'cuda'), ('amd_rdna2+', 'cpu')]:
            self.config.config['onboarding']['gpu_class'] = gpu_class
            self.whisper['device'] = device
            self.assertIs(main.run_gpu_onboarding(self.config, self.whisper), self.whisper)
        self.variant.assert_not_called()


class AmdWheelTests(unittest.TestCase):
    def test_release_matches_newly_installed_version_and_python_abi(self):
        self.enterContext(patch.object(onboarding.importlib.metadata, 'version', return_value='4.9.6'))
        for threaded, abi in [(0, 'cp314'), (1, 'cp314t')]:
            with patch.object(onboarding, '_PY_TAG', 'cp314'), \
                    patch.object(onboarding.sysconfig, 'get_config_var', return_value=threaded), \
                    patch.object(onboarding.subprocess, 'run', return_value=Mock(returncode=0)) as run:
                self.assertTrue(onboarding._install_rocm_wheel())
                url = run.call_args.args[0][-1]
                self.assertTrue(url.endswith(f'/v4.9.6/ctranslate2-4.9.6-cp314-{abi}-win_amd64.whl'))
