import ctypes
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import runtime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        runtime.cancelled = False
        # Reap the adversarial fixtures' grandchildren inside the test runner.
        self.assertEqual(ctypes.CDLL(None).prctl(36, 1, 0, 0, 0), 0)

    def tearDown(self):
        runtime.cancelled = False
        while True:
            try:
                if os.waitpid(-1, os.WNOHANG)[0] == 0:
                    break
            except ChildProcessError:
                break

    def test_captures_exact_output(self):
        self.assertEqual(runtime.supervise(lambda: os.write(1, b'hello'), grace=0.01), b'hello')

    def test_caps_both_byte_streams_without_newlines(self):
        for fd in (1, 2):
            with self.subTest(fd=fd), self.assertRaisesRegex(runtime.RuntimeFailure, 'size limit'):
                runtime.supervise(lambda: os.write(fd, b'x' * 8192),
                                  stdout_limit=1024, stderr_limit=1024, grace=0.01)

    def test_exact_byte_limit_is_allowed(self):
        self.assertEqual(len(runtime.supervise(lambda: os.write(1, b'x' * 1024),
                                              stdout_limit=1024, grace=0.01)), 1024)

    def test_nonzero_worker_exit_is_failure(self):
        with self.assertRaisesRegex(runtime.RuntimeFailure, 'worker failed'):
            runtime.supervise(lambda: os._exit(2), grace=0.01)

    def fixture(self, directory, leader_exits=False):
        def run():
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            Path(directory, 'leader').write_text(str(os.getpid()))
            child = os.fork()
            if child == 0:
                Path(directory, 'descendant').write_text(str(os.getpid()))
                if leader_exits:
                    os.close(1)
                    os.close(2)
                while True:
                    signal.pause()
            if leader_exits:
                # Wait until the child has recorded its PID and inherited SIG_IGN.
                while not Path(directory, 'descendant').exists():
                    time.sleep(0.001)
                return
            while True:
                signal.pause()
        return run

    def assert_stopped(self, directory):
        for name in ('leader', 'descendant'):
            pid = int(Path(directory, name).read_text())
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                proc = Path('/proc', str(pid), 'stat')
                if not proc.exists() or proc.read_text().split(') ', 1)[1].startswith('Z'):
                    break
                time.sleep(0.01)
            else:
                os.kill(pid, signal.SIGKILL)
                self.fail(f'{name} survived process-group cleanup')

    def test_timeout_kills_term_resistant_descendants(self):
        with tempfile.TemporaryDirectory() as directory:
            start = time.monotonic()
            with self.assertRaisesRegex(runtime.RuntimeFailure, 'timed out'):
                runtime.supervise(self.fixture(directory), timeout=0.2, grace=0.03)
            self.assertLess(time.monotonic() - start, 1)
            self.assert_stopped(directory)

    def test_cancellation_kills_term_resistant_descendants(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = signal.signal(signal.SIGALRM, runtime.cancel)
            signal.setitimer(signal.ITIMER_REAL, 0.2)
            try:
                with self.assertRaisesRegex(runtime.RuntimeFailure, 'cancelled'):
                    runtime.supervise(self.fixture(directory), timeout=2, grace=0.03)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, previous)
            self.assert_stopped(directory)

    def test_success_still_cleans_leftover_descendants(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(runtime.supervise(self.fixture(directory, leader_exits=True),
                                               timeout=2, grace=0.03), b'')
            self.assert_stopped(directory)

    def test_environment_allowlist(self):
        with patch.dict(os.environ, {'LD_PRELOAD': 'evil', 'PYTHONPATH': 'evil',
                                     'QT_PLUGIN_PATH': 'evil', 'BASH_ENV': 'evil',
                                     'https_proxy': 'evil', 'PATH': '/evil'}, clear=True):
            self.assertEqual(runtime.clean_environment(), {'PATH': '/usr/bin', 'LANG': 'C.UTF-8'})

    def test_rejects_user_owned_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, 'quickshell')
            path.write_text('#!/bin/sh\nexit 0\n')
            path.chmod(0o755)
            with self.assertRaises(runtime.RuntimeFailure):
                runtime.trusted_tool(path)
        self.assertTrue(runtime.trusted_tool('/usr/bin/quickshell').startswith('/usr/'))

    def invoke(self, request, env=None, cwd=None, action='rail'):
        return subprocess.run(['/usr/bin/python3', '-I', '-S', str(runtime.HERE / 'runtime.py'), action],
                              input=request, capture_output=True, timeout=5, env=env, cwd=cwd)

    def test_path_pythonpath_and_local_module_shadowing(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory, 'executed')
            for name in ('python3', 'quickshell', 'omarchy-shell'):
                fake = Path(directory, name)
                fake.write_text(f'#!/bin/sh\necho bad > {marker}\nexit 99\n')
                fake.chmod(0o755)
            for name in ('sitecustomize.py', 'json.py'):
                Path(directory, name).write_text(f'open({str(marker)!r}, "w").write("bad")\nraise RuntimeError()\n')
            env = dict(os.environ, PATH=directory, PYTHONPATH=directory, PYTHONHOME=directory)
            request = json.dumps({'action': 'board', 'origin': 'RDG', 'destination': 'PAD',
                                  'horizon': 120, 'demo': True}).encode()
            response = self.invoke(request, env=env, cwd=directory)
            self.assertEqual(response.returncode, 0, response.stderr)
            self.assertTrue(json.loads(response.stdout)['ok'])
            response = self.invoke(b'', env=env, cwd=directory, action='lock')
            self.assertIn(response.stdout.strip(), (b'true', b'false'))
            self.assertFalse(marker.exists())

    def test_oversize_input_fails_closed(self):
        response = self.invoke(b'x' * (runtime.REQUEST_LIMIT + 1))
        self.assertNotEqual(response.returncode, 0)
        self.assertFalse(json.loads(response.stdout)['ok'])

    def test_missing_lock_socket_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            response = self.invoke(b'', action='lock', env={'XDG_RUNTIME_DIR': directory})
        self.assertNotEqual(response.returncode, 0)
        self.assertEqual(response.stdout.strip(), b'true')
        self.assertEqual(response.stderr, b'')

    def test_sigterm_from_host_cleans_worker_group(self):
        with tempfile.TemporaryDirectory() as directory:
            shutil.copy2(runtime.HERE / 'runtime.py', Path(directory, 'runtime.py'))
            Path(directory, 'rail.py').write_text('''
import os, signal, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
Path(__file__).with_name('leader').write_text(str(os.getpid()))
if os.fork() == 0:
    Path(__file__).with_name('descendant').write_text(str(os.getpid()))
while True:
    time.sleep(1)
''')
            process = subprocess.Popen(['/usr/bin/python3', '-I', '-S',
                                        str(Path(directory, 'runtime.py')), 'rail'],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE)
            try:
                process.stdin.write(b'{}\n')
                process.stdin.flush()
                deadline = time.monotonic() + 2
                while not Path(directory, 'descendant').exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(Path(directory, 'descendant').exists())
                process.terminate()
                stdout, stderr = process.communicate(timeout=2)
                self.assertNotEqual(process.returncode, 0)
                self.assertFalse(json.loads(stdout)['ok'])
                self.assertEqual(stderr, b'')
                self.assert_stopped(directory)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()


if __name__ == '__main__':
    unittest.main()
