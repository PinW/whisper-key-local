import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

if sys.platform == 'win32':
    from src.whisper_key import onboarding, utils
    from src.whisper_key.platform.windows import gpu


@unittest.skipUnless(sys.platform == 'win32', 'Windows CUDA setup')
class CudaOnboardingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'PATH': ''}, clear=True))
        self.enterContext(patch('site.getsitepackages', return_value=[str(self.root)]))
        self.enterContext(patch('site.getusersitepackages', return_value=str(self.root / 'user')))

    def test_pip_libraries_and_user_runtime_are_available_after_restart(self):
        cublas = self.root / 'nvidia/cublas/bin'
        runtime = self.root / 'user/nvidia/cu13/bin/x86_64'
        cublas.mkdir(parents=True)
        runtime.mkdir(parents=True)
        utils.setup_nvidia_dll_path()
        utils.setup_nvidia_dll_path()
        directories = os.environ['PATH'].split(os.pathsep)
        self.assertEqual(directories.count(str(cublas)), 1)
        self.assertEqual(directories.count(str(runtime)), 1)

    def test_nvidia_checks_only_required_libraries(self):
        (self.root / 'cudart64_13.dll').touch()
        os.environ['PATH'] = str(self.root)
        self.enterContext(patch.object(gpu, '_detect_gpu', return_value=('nvidia', 'RTX')))
        self.enterContext(patch.object(gpu, 'detect_ct2_variant', return_value='cuda'))
        self.enterContext(patch('ctranslate2.get_supported_compute_types', return_value={'float16'}))
        with patch.object(gpu.ctypes, 'CDLL') as load:
            self.assertEqual(gpu.detect_and_print('cuda'), ('nvidia', 'RTX', True))
            self.assertEqual(load.call_args_list, [
                call('cublas64_12.dll', winmode=0),
                call('cublasLt64_12.dll', winmode=0),
            ])

    def test_ct2_failure_reports_cause(self):
        with patch('ctranslate2.get_supported_compute_types', side_effect=RuntimeError('driver error')), \
                patch.object(gpu, '_status') as status:
            self.assertFalse(gpu._test_ct2_gpu('cuda'))
            self.assertIn('driver error', status.call_args.args[0])

    def test_side_by_side_toolkits(self):
        os.environ['CUDA_PATH'] = str(self.root / 'v13')
        os.environ['CUDA_PATH_V12_9'] = str(self.root / 'v12')
        for directory in ('v13/bin/x64', 'v12/bin'):
            (self.root / directory).mkdir(parents=True)
        utils.setup_nvidia_dll_path()
        for directory in ('v13/bin/x64', 'v12/bin'):
            self.assertIn(str(self.root / directory), os.environ['PATH'].split(os.pathsep))

    def test_cuda_13_needs_both_cuda_12_libraries(self):
        self.enterContext(patch('ctranslate2.get_supported_compute_types', return_value={'float16'}))
        for index, name in enumerate(('cublas64_12.dll', 'cublasLt64_12.dll')):
            results = [Mock(), Mock()]
            results[index] = OSError('access denied')
            with self.subTest(name=name), patch.object(gpu.ctypes, 'CDLL', side_effect=results), \
                    patch.object(gpu, '_status') as status:
                self.assertFalse(gpu._test_ct2_gpu('cuda'))
                message = status.call_args_list[0].args[0]
                self.assertIn(name, message)
                self.assertIn('access denied', message)

    def test_nvidia_install_uses_cuda_12_without_cudnn(self):
        with patch.object(onboarding, '_pip_install', return_value=True) as install, \
                patch.object(onboarding, 'restart_or_exit'), patch('builtins.print'):
            onboarding._install_gpu_packages('nvidia', 'RTX', Mock())
        install.assert_called_once_with(['nvidia-cuda-runtime-cu12', 'nvidia-cublas-cu12'])
