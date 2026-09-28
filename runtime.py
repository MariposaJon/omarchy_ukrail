#!/usr/bin/python3 -I
"""Bounded Linux worker runner for Rail's data and read-only lock requests.

The QML host invokes this with /usr/bin/python3 -I -S and a cleared environment.
Workers get their own process group. The parent retains the group leader until
TERM/grace/KILL cleanup is complete, avoiding PID reuse during cleanup.
"""
import ctypes
import io
import json
import os
from pathlib import Path
import runpy
import selectors
import signal
import stat
import sys
import time

REQUEST_LIMIT = 65_536
STDOUT_LIMIT = 4_000_000
STDERR_LIMIT = 65_536
DEADLINE = 10.0
TERM_GRACE = 0.25
HERE = Path(__file__).resolve().parent
cancelled = False


class RuntimeFailure(Exception):
    pass


def trusted_tool(path):
    """Accept only system-owned executables under system-owned directories."""
    resolved = Path(path).resolve(strict=True)
    for node in (resolved, *resolved.parents):
        info = node.stat()
        if info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeFailure('Untrusted system executable.')
    if not stat.S_ISREG(resolved.stat().st_mode) or not os.access(resolved, os.X_OK):
        raise RuntimeFailure('System executable unavailable.')
    return str(resolved)


def clean_environment():
    env = {'PATH': '/usr/bin', 'LANG': 'C.UTF-8'}
    # These identify the existing desktop's IPC socket; no loader, Python,
    # proxy, certificate, Qt plugin, or shell startup variables are inherited.
    for key in ('XDG_RUNTIME_DIR', 'WAYLAND_DISPLAY'):
        if key in os.environ:
            env[key] = os.environ[key]
    return env


def request_input():
    data = bytearray()
    deadline = time.monotonic() + 2
    with selectors.DefaultSelector() as selector:
        selector.register(sys.stdin.fileno(), selectors.EVENT_READ)
        while not cancelled and time.monotonic() < deadline:
            if not selector.select(0.05):
                continue
            chunk = os.read(sys.stdin.fileno(), min(4096, REQUEST_LIMIT + 1 - len(data)))
            data.extend(chunk)
            if len(data) > REQUEST_LIMIT:
                raise RuntimeFailure('Request exceeds the size limit.')
            if b'\n' in data or not chunk:
                request = json.loads(data)
                if not isinstance(request, dict):
                    raise RuntimeFailure('Invalid request.')
                return request
    raise RuntimeFailure('Request timed out.')


def worker(action, request):
    if action == 'lock':
        tool = trusted_tool('/usr/bin/quickshell')
        os.execve(tool, [tool, 'ipc', '-n', '-p', '/usr/share/omarchy/shell',
                         'call', '--', 'lock', 'isLocked'], clean_environment())
    elif action == 'rail':
        sys.stdin = io.StringIO(json.dumps(request) + '\n')
        runpy.run_path(str(HERE / 'rail.py'), run_name='__main__')
    else:
        raise RuntimeFailure('Unknown worker.')


def supervise(function, *, timeout=DEADLINE, stdout_limit=STDOUT_LIMIT,
              stderr_limit=STDERR_LIMIT, grace=TERM_GRACE):
    """Capture bounded byte streams; always clean the whole worker group."""
    out_read, out_write = os.pipe()
    err_read, err_write = os.pipe()
    parent = os.getpid()
    host = os.getppid()
    sys.stdout.flush()
    sys.stderr.flush()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(out_read)
            os.close(err_read)
            os.setsid()
            # Also kill the worker if its supervisor is abruptly killed.
            libc = ctypes.CDLL(None, use_errno=True)
            if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent:
                os._exit(125)
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            os.dup2(out_write, 1)
            os.dup2(err_write, 2)
            os.close(out_write)
            os.close(err_write)
            function()
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(0)
        except BaseException:
            os._exit(125)

    os.close(out_write)
    os.close(err_write)
    streams = {out_read: bytearray(), err_read: bytearray()}
    limits = {out_read: stdout_limit, err_read: stderr_limit}
    deadline = time.monotonic() + timeout
    status = None
    try:
        with selectors.DefaultSelector() as selector:
            for fd in streams:
                selector.register(fd, selectors.EVENT_READ)
            while True:
                if cancelled or os.getppid() != host:
                    raise RuntimeFailure('Request cancelled.')
                if time.monotonic() >= deadline:
                    raise RuntimeFailure('Rail request timed out.')
                for key, _ in selector.select(min(0.05, max(0, deadline - time.monotonic()))):
                    fd = key.fd
                    chunk = os.read(fd, min(65536, limits[fd] + 1 - len(streams[fd])))
                    if not chunk:
                        selector.unregister(fd)
                    else:
                        streams[fd].extend(chunk)
                        if len(streams[fd]) > limits[fd]:
                            raise RuntimeFailure('Worker output exceeds the size limit.')
                # WNOWAIT keeps the leader's PID reserved until group cleanup.
                status = os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                if status is not None and not selector.get_map():
                    break
        if status.si_code != os.CLD_EXITED or status.si_status != 0:
            raise RuntimeFailure('Rail worker failed.')
        return bytes(streams[out_read])
    finally:
        # The child may not have reached setsid yet when cancellation arrives.
        # Signal it directly too; retain it unreaped through the final KILL.
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(pid, sig)
            except ProcessLookupError:
                pass
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass
            if sig == signal.SIGTERM:
                time.sleep(grace)
        os.waitpid(pid, 0)
        os.close(out_read)
        os.close(err_read)


def cancel(_signal, _frame):
    global cancelled
    cancelled = True


def main():
    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGINT, cancel)
    action = sys.argv[1] if len(sys.argv) == 2 else ''
    try:
        if os.geteuid() == 0:
            raise RuntimeFailure('Run Rail as your desktop user.')
        if action not in ('rail', 'lock'):
            raise RuntimeFailure('Unknown worker.')
        request = request_input() if action == 'rail' else None
        output = supervise(lambda: worker(action, request),
                           timeout=3 if action == 'lock' else DEADLINE,
                           stdout_limit=1024 if action == 'lock' else STDOUT_LIMIT)
        if action == 'lock':
            if output.strip() not in (b'true', b'false'):
                raise RuntimeFailure('Lock state unavailable.')
        else:
            result = json.loads(output)
            if not isinstance(result, dict) or not isinstance(result.get('ok'), bool):
                raise RuntimeFailure('Invalid worker response.')
        sys.stdout.buffer.write(output)
        sys.stdout.buffer.flush()
        return 0
    except (RuntimeFailure, OSError, ValueError):
        # Do not pass untrusted worker stderr or provider content to shell logs.
        if action == 'lock':
            print('true', flush=True)
        else:
            print(json.dumps({'ok': False, 'error': 'Rail request failed or exceeded its limits. Try refreshing.',
                              'kind': 'backend', 'retry': 30}), flush=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
