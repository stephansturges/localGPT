"""Offline Python computation candidate. Not registered as a native tool.

Bubblewrap supplies an isolated, read-only filesystem and fresh namespaces;
seccomp denies process creation and sockets. No host-code fallback is permitted.
See https://github.com/containers/bubblewrap#sandbox-security for the caller's
responsibility to define the sandbox policy.
"""
import asyncio
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import signal

CODE_BYTES = 32768
INPUT_BYTES = 131072
OUTPUT_BYTES = 16384
WALL_SECONDS = 5

RUNNER = b'''import json, sys
payload = json.loads(sys.stdin.buffer.read(131073))
namespace = {"__name__": "__main__", "data": payload["data"]}
exec(compile(payload["code"], "<analysis>", "exec"), namespace)
'''

DENIED_SYSCALLS = (
    'clone', 'clone3', 'fork', 'vfork', 'unshare', 'setns',
    'socket', 'socketpair', 'connect', 'bind', 'listen', 'accept', 'accept4',
    'mount', 'umount2', 'pivot_root', 'move_mount', 'open_tree', 'fsopen',
    'fsconfig', 'fsmount', 'mount_setattr', 'ptrace', 'process_vm_readv',
    'process_vm_writev', 'process_madvise', 'pidfd_getfd', 'bpf',
    'perf_event_open', 'userfaultfd', 'io_uring_setup', 'io_uring_enter',
    'io_uring_register', 'keyctl', 'add_key', 'request_key', 'open_by_handle_at',
    'name_to_handle_at', 'reboot', 'kexec_load', 'kexec_file_load',
    'init_module', 'finit_module', 'delete_module', 'swapon', 'swapoff')


def _memfd(name, content=b''):
    fd = os.memfd_create(name, os.MFD_CLOEXEC)
    try:
        if content:
            os.write(fd, content)
        os.lseek(fd, 0, os.SEEK_SET)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _seccomp_fd():
    """Compile a filter with the installed libseccomp, before starting code."""
    lib = ctypes.CDLL('libseccomp.so.2', use_errno=True)
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_rule_add.restype = ctypes.c_int
    lib.seccomp_export_bpf.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.seccomp_export_bpf.restype = ctypes.c_int
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    context = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW; unknown architectures are killed.
    if not context:
        raise RuntimeError('Cannot initialize seccomp')
    fd = None
    try:
        for name in DENIED_SYSCALLS:
            syscall = lib.seccomp_syscall_resolve_name(name.encode('ascii'))
            if syscall == -1:
                raise RuntimeError('Installed seccomp does not recognize required rule: ' + name)
            result = lib.seccomp_rule_add(context, 0x00050000 | errno.EPERM, syscall, 0)
            if result != 0:
                raise RuntimeError('Cannot install required seccomp rule: ' + name)
        fd = _memfd('analysis-filter')
        if lib.seccomp_export_bpf(context, fd) != 0:
            raise RuntimeError('Cannot export seccomp filter')
        os.lseek(fd, 0, os.SEEK_SET)
        return fd
    except BaseException:
        if fd is not None:
            os.close(fd)
        raise
    finally:
        lib.seccomp_release(context)


class OutputLimit(Exception):
    pass


async def run_python(code, data=None):
    """Run one bounded standard-library program with supplied in-memory data."""
    try:
        if not isinstance(code, str) or not code.strip() or len(code.encode('utf-8')) > CODE_BYTES:
            raise ValueError('Provide nonempty Python code of at most 32768 UTF-8 bytes')
        payload = json.dumps({'code': code, 'data': data}, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(payload) > INPUT_BYTES:
            raise ValueError('Code and input data exceed 131072 UTF-8 bytes')
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        return {'status': 'invalid_input', 'error': str(exc), 'stdout': '', 'stderr': ''}

    descriptors = []
    try:
        # These are fixed host paths, never model-controlled mount arguments.
        executable = Path('/usr/bin/python3').resolve()
        if executable.parent != Path('/usr/bin') or not re.fullmatch(r'python3\.\d+', executable.name):
            raise RuntimeError('Unrecognized system Python runtime layout')
        standard_library = Path('/usr/lib') / executable.name
        # Mount just the interpreter, its standard library and runtime libraries,
        # rather than exposing all installed commands or /usr/local applications.
        runtime_mounts = [(str(executable), '/usr/bin/python3'),
            ('/usr/bin/prlimit', '/usr/bin/prlimit'), (str(standard_library), str(standard_library)),
            ('/lib/x86_64-linux-gnu', '/lib/x86_64-linux-gnu'),
            ('/usr/lib/x86_64-linux-gnu', '/usr/lib/x86_64-linux-gnu'), ('/lib64', '/lib64')]
        for path in ['/usr/bin/bwrap', *[source for source, target in runtime_mounts]]:
            if not Path(path).exists():
                raise RuntimeError('Required sandbox component is unavailable: ' + path)
        filter_fd = _seccomp_fd(); descriptors.append(filter_fd)
        runner_fd = _memfd('analysis-runner', RUNNER); descriptors.append(runner_fd)
        command = ['/usr/bin/bwrap', '--unshare-all', '--die-with-parent', '--new-session',
            '--clearenv', '--cap-drop', 'ALL']
        for source, target in runtime_mounts:
            command.extend(['--ro-bind', source, target])
        if Path('/usr/share/zoneinfo').is_dir():
            command.extend(['--ro-bind', '/usr/share/zoneinfo', '/usr/share/zoneinfo'])
        command.extend([
            '--proc', '/proc', '--remount-ro', '/proc', '--dev', '/dev', '--remount-ro', '/dev',
            '--dir', '/tmp', '--dir', '/work', '--ro-bind-data', str(runner_fd), '/work/runner.py',
            '--chdir', '/work', '--setenv', 'PATH', '/usr/bin', '--setenv', 'LANG', 'C.UTF-8',
            '--remount-ro', '/', '--seccomp', str(filter_fd),
            '/usr/bin/prlimit', '--cpu=2:2', '--as=268435456:268435456', '--fsize=0:0',
            '--core=0:0', '--nofile=64:64', '--nproc=1:1', '--',
            '/usr/bin/python3', '-I', '-S', '-B', '/work/runner.py'])
        process = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            env={'PATH': '/usr/bin', 'LANG': 'C.UTF-8'}, close_fds=True,
            pass_fds=tuple(descriptors), start_new_session=True, limit=4096)
    except (OSError, RuntimeError) as exc:
        return {'status': 'sandbox_unavailable', 'error': str(exc), 'stdout': '', 'stderr': ''}
    finally:
        for fd in descriptors:
            os.close(fd)

    captured = {'stdout': bytearray(), 'stderr': bytearray()}
    byte_count = 0

    async def collect(stream, key):
        nonlocal byte_count
        while chunk := await stream.read(4096):
            remaining = max(0, OUTPUT_BYTES - byte_count)
            captured[key].extend(chunk[:remaining]); byte_count += len(chunk)
            if byte_count > OUTPUT_BYTES:
                raise OutputLimit()

    async def send():
        try:
            process.stdin.write(payload)
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            process.stdin.close()

    tasks = [asyncio.create_task(collect(process.stdout, 'stdout')),
             asyncio.create_task(collect(process.stderr, 'stderr')), asyncio.create_task(send())]

    async def finish():
        await asyncio.gather(*tasks)
        return await process.wait()

    async def stop():
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        # Process.wait() can wait for pipe transport closure even after SIGKILL.
        # Resume paused readers and discard buffered output before awaiting it.
        async def discard(stream):
            while await stream.read(4096):
                pass
        await asyncio.gather(discard(process.stdout), discard(process.stderr), process.wait())

    status = 'failed'
    try:
        returncode = await asyncio.wait_for(finish(), WALL_SECONDS)
        status = 'completed' if returncode == 0 else 'failed'
    except asyncio.TimeoutError:
        status = 'wall_timeout'; await stop()
    except OutputLimit:
        status = 'output_limit'; await stop()
    except BaseException:
        await stop(); raise
    return {'status': status, 'exit_code': process.returncode,
        'runtime': executable.name, 'policy_version': 'runtime-only-v2',
        **{key: value.decode('utf-8', errors='replace') for key, value in captured.items()},
        'output_truncated': status == 'output_limit',
        'scope': 'Executed only this program and input data. Execution does not establish that its assumptions correctly represent the sources.'}
