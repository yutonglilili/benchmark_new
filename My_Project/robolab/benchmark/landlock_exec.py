"""Run an owned Shell job with a task-workspace Landlock filesystem policy.

This is intentionally a tiny dependency-free launcher.  The parent process
opens the allowlisted roots before restrictions are installed; child processes
inherit the policy and cannot read the campaign checkout or
old task outputs through absolute paths.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import shutil


_LIBC = ctypes.CDLL(None, use_errno=True)
# Escalate inside the owned PID namespace while its trusted launcher keeps
# waiting for PID 1, preserving the whole-tree exit proof.
NAMESPACE_KILL_SIGNAL = signal.SIGUSR2


def enter_task_tmp(directory: Path, bindings: dict[Path, Path], *, readonly=(), actor_root: Path | None = None,
                   readonly_root: bool = False, expose_proc: bool = True, native_ls: Path | None = None) -> None:
    """Mount one task's persistent /tmp in this child, never in the controller.

    Only explicitly supplied paths beneath host /tmp survive the mount (for
    example a published reference or the worker's MPS socket directory).
    Sources are opened first, so covering /tmp cannot change their meaning.
    """
    if readonly_root and actor_root is None:
        raise ValueError('A readonly namespace root requires an actor root')
    libc = ctypes.CDLL(None, use_errno=True)
    def checked(result):
        if result != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
    uid, gid = os.getuid(), os.getgid()
    checked(libc.unshare(0x10000000 | 0x00020000))  # NEWUSER | NEWNS
    Path('/proc/self/setgroups').write_text('deny')
    Path('/proc/self/uid_map').write_text(f'{uid} {uid} 1\n')
    Path('/proc/self/gid_map').write_text(f'{gid} {gid} 1\n')

    def mount(source, target, flags):
        checked(libc.mount(os.fsencode(source) if source is not None else None,
                           os.fsencode(target), None, ctypes.c_ulong(flags), None))
    def make_readonly(target):
        class MountAttr(ctypes.Structure):
            _fields_ = [('attr_set', ctypes.c_uint64), ('attr_clr', ctypes.c_uint64),
                        ('propagation', ctypes.c_uint64), ('userns_fd', ctypes.c_uint64)]
        attr = MountAttr(1, 0, 0, 0)  # MOUNT_ATTR_RDONLY; preserve locked mount flags
        checked(libc.syscall(442, -100, os.fsencode(target), 0, ctypes.byref(attr), ctypes.sizeof(attr)))
    mount(None, '/', (1 << 18) | (1 << 14))  # PRIVATE | REC
    selected = {target: source for target, source in bindings.items() if target.is_relative_to('/tmp')}
    opened = [(Path('/tmp'), os.open(directory, os.O_PATH | os.O_CLOEXEC), True, False)]
    try:
        for target, source in sorted(selected.items(), key=lambda item: len(item[0].parts)):
            opened.append((target, os.open(source, os.O_PATH | os.O_CLOEXEC), source.is_dir(), target in readonly))
        for target, fd, is_dir, read_only in opened:
            if is_dir:
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    target.touch()
            mount(f'/proc/self/fd/{fd}', target, 4096)  # BIND
            if read_only:
                make_readonly(target)
    finally:
        for _, fd, _, _ in opened:
            os.close(fd)
    if actor_root is not None:
        # These namespaces belong only to this tool invocation. A pathname Unix
        # socket carries development replay requests; no host network is needed.
        checked(libc.unshare(0x40000000 | 0x20000000 | 0x08000000))  # NEWNET | NEWPID | NEWIPC
        jail = actor_root
        child = os.fork()
        if child:
            def forward(signum, _frame):
                try:
                    os.kill(child, signum)
                except ProcessLookupError:
                    pass
            signal.signal(signal.SIGTERM, forward)
            signal.signal(signal.SIGINT, forward)
            signal.signal(NAMESPACE_KILL_SIGNAL, lambda _signum, _frame: forward(signal.SIGKILL, None))
            _, status = os.waitpid(child, 0)
            code = os.waitstatus_to_exitcode(status)
            os._exit(code if code >= 0 else 128 - code)
        # PID 1 sees and can signal only its own descendants. Mount proc before
        # dropping setup capabilities, so /proc cannot reveal host processes.
        checked(libc.prctl(1, signal.SIGKILL, 0, 0, 0))  # PDEATHSIG
        signal.signal(signal.SIGTERM, lambda signum, _frame: sys.exit(128 + signum))
        signal.signal(signal.SIGINT, lambda signum, _frame: sys.exit(128 + signum))
        checked(libc.unshare(0x00020000))  # child-only mounts; parent can remove jail
        checked(libc.mount(b'proc', b'/proc', b'proc', ctypes.c_ulong(2 | 4 | 8), None))
        if readonly_root:
            # Establish the root mount before its writable child mounts. Only
            # the root will be sealed; outputs, task /tmp and /dev/shm retain
            # their explicit access modes. Otherwise chroot scaffolding dirs
            # would themselves be writable despite not being published roots.
            mount(jail, jail, 4096)
        # ABI v1 cannot restrict connections to pathname Unix sockets. Expose
        # only the task and runtime filesystem, so a guessed host socket path
        # cannot bypass the network namespace through the shared host root.
        # Bind the selected GNU utility at the stable public path. Harness
        # retains its packaged binary; Codex fingerprints the system binary.
        native_ls = native_ls or Path(os.environ.get('ROBOLAB_NATIVE_LS',
            str(Path(__file__).resolve().parents[2] / 'configs/harness/native/coreutils/ls')))
        bindings = {**bindings, Path('/usr/bin/ls'): native_ls}
        readonly = (*readonly, Path('/usr/bin/ls'))
        roots = {path: True for path in runtime_read_roots()
                 if path.exists() and (expose_proc or path != Path('/proc'))}
        roots.update({path: path in readonly for path in bindings})
        roots[Path('/tmp')] = False
        mounts = []
        try:
            for visible, read_only in sorted(roots.items(), key=lambda pair: len(pair[0].parts)):
                # /tmp bindings were already mounted above. Other aliases are
                # mounted into the jail from their explicitly supplied source.
                source = visible if visible.is_relative_to('/tmp') else bindings.get(visible, visible)
                target = jail / visible.relative_to('/')
                target.parent.mkdir(parents=True, exist_ok=True)
                if source.is_dir():
                    target.mkdir(exist_ok=True)
                else:
                    target.touch()
                mounts.append((target, os.open(source, os.O_PATH | os.O_CLOEXEC), read_only))
            for target, fd, read_only in mounts:
                mount(f'/proc/self/fd/{fd}', target, 4096)
                if read_only:
                    make_readonly(target)
            for name in ('bin', 'lib', 'lib64'):
                target = jail / name
                if not target.exists() and Path('/'+name).is_symlink():
                    target.symlink_to(Path('/'+name).readlink())
            (jail/'dev/fd').symlink_to('/proc/self/fd')
            # POSIX semaphores/shared memory are normal Python multiprocessing
            # facilities. Give this job its own backing store, not host /dev/shm.
            (jail/'dev/shm').mkdir()
            checked(libc.mount(b'tmpfs', os.fsencode(jail/'dev/shm'), b'tmpfs',
                               ctypes.c_ulong(2 | 4), b'mode=1777'))
            if readonly_root:
                make_readonly(jail)
            checked(libc.chroot(os.fsencode(jail)))
            os.chdir('/')
        finally:
            for _, fd, _ in mounts:
                os.close(fd)
    # File tools execute in this process too. Do not retain namespace setup
    # capabilities that would bypass readonly file permissions.
    class Header(ctypes.Structure):
        _fields_ = [('version', ctypes.c_uint32), ('pid', ctypes.c_int)]
    class Data(ctypes.Structure):
        _fields_ = [('effective', ctypes.c_uint32), ('permitted', ctypes.c_uint32), ('inheritable', ctypes.c_uint32)]
    checked(libc.capset(ctypes.byref(Header(0x20080522, 0)), (Data * 2)()))


# Linux x86_64 syscall numbers.  The benchmark host is x86_64; fail closed on
# other architectures rather than silently running without the filesystem gate.
_SYS_LANDLOCK_CREATE_RULESET = 444
_SYS_LANDLOCK_ADD_RULE = 445
_SYS_LANDLOCK_RESTRICT_SELF = 446
_SYS_PRCTL = 157
_PR_SET_NO_NEW_PRIVS = 38
_PR_SET_CHILD_SUBREAPER = 36
_LANDLOCK_RULE_PATH_BENEATH = 1
_LANDLOCK_CREATE_RULESET_VERSION = 1 << 0
_LANDLOCK_ACCESS_FS_EXECUTE = 1 << 0
_LANDLOCK_ACCESS_FS_WRITE_FILE = 1 << 1
_LANDLOCK_ACCESS_FS_READ_FILE = 1 << 2
_LANDLOCK_ACCESS_FS_READ_DIR = 1 << 3
_LANDLOCK_ACCESS_FS_REMOVE_DIR = 1 << 4
_LANDLOCK_ACCESS_FS_REMOVE_FILE = 1 << 5
_LANDLOCK_ACCESS_FS_MAKE_CHAR = 1 << 6
_LANDLOCK_ACCESS_FS_MAKE_DIR = 1 << 7
_LANDLOCK_ACCESS_FS_MAKE_REG = 1 << 8
_LANDLOCK_ACCESS_FS_MAKE_SOCK = 1 << 9
_LANDLOCK_ACCESS_FS_MAKE_FIFO = 1 << 10
_LANDLOCK_ACCESS_FS_MAKE_BLOCK = 1 << 11
_LANDLOCK_ACCESS_FS_REFER = 1 << 13
_LANDLOCK_ACCESS_FS_TRUNCATE = 1 << 14
_HANDLED_ACCESS_V1 = (
    _LANDLOCK_ACCESS_FS_EXECUTE
    | _LANDLOCK_ACCESS_FS_WRITE_FILE
    | _LANDLOCK_ACCESS_FS_READ_FILE
    | _LANDLOCK_ACCESS_FS_READ_DIR
    | _LANDLOCK_ACCESS_FS_REMOVE_DIR
    | _LANDLOCK_ACCESS_FS_REMOVE_FILE
    | _LANDLOCK_ACCESS_FS_MAKE_CHAR
    | _LANDLOCK_ACCESS_FS_MAKE_DIR
    | _LANDLOCK_ACCESS_FS_MAKE_REG
    | _LANDLOCK_ACCESS_FS_MAKE_SOCK
    | _LANDLOCK_ACCESS_FS_MAKE_FIFO
    | _LANDLOCK_ACCESS_FS_MAKE_BLOCK
)


def _handled_access(abi_version: int) -> int:
    """Return only filesystem rights supported by the running Landlock ABI.

    Ubuntu 22.04's stock 5.15 kernel exposes Landlock ABI v1.  ``REFER`` and
    ``TRUNCATE`` were added in later ABIs; including either in a v1 ruleset
    makes ``landlock_create_ruleset`` fail with EINVAL in a subprocess
    ``preexec_fn``.  Keep the isolation policy functional on both old and new
    benchmark hosts by negotiating the rights with the kernel.
    """
    access = _HANDLED_ACCESS_V1
    if abi_version >= 2:
        access |= _LANDLOCK_ACCESS_FS_REFER
    if abi_version >= 3:
        access |= _LANDLOCK_ACCESS_FS_TRUNCATE
    return access


class _RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64), ("handled_access_net", ctypes.c_uint64)]


class _PathBeneath(ctypes.Structure):
    _fields_ = [
        ("allowed_access", ctypes.c_uint64),
        ("parent_fd", ctypes.c_int32),
        ("reserved", ctypes.c_uint32),
    ]


def _syscall(number: int, *args: object) -> int:
    result = _LIBC.syscall(number, *args)
    if result < 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    return int(result)


def runtime_read_roots() -> tuple[Path, ...]:
    """System/interpreter references shared by Bash and the file tools."""
    roots = [Path(p) for p in ('/usr/bin', '/usr/lib', '/usr/lib64', '/usr/libexec',
        '/usr/share', '/usr/include', '/bin', '/lib', '/lib64', '/proc',
        '/etc/ld.so.cache', '/etc/localtime', '/etc/mime.types', '/etc/fonts', '/etc/ssl/certs',
        '/etc/alternatives',
        '/dev/null', '/dev/zero', '/dev/random', '/dev/urandom', '/sys/devices/system/cpu')]
    roots.extend((Path(sys.prefix), Path(sys.base_prefix)))
    node = shutil.which('node')
    if node:
        roots.append(Path(node).resolve().parent.parent)
    return tuple(dict.fromkeys(path.resolve() for path in roots))


def _install_policy(
    workspace: Path,
    *,
    private_rw_roots: tuple[Path, ...] = (),
    read_only_roots: tuple[Path, ...] = (),
) -> None:
    if sys.platform != "linux" or os.uname().machine not in {"x86_64", "amd64"}:
        raise RuntimeError("strict Codex isolation is supported only on Linux x86_64")

    # Probe availability first.  This also avoids applying a partial policy if
    # an older kernel lacks Landlock.
    try:
        abi_version = _syscall(
            _SYS_LANDLOCK_CREATE_RULESET, None, 0, _LANDLOCK_CREATE_RULESET_VERSION
        )
    except OSError as exc:
        raise RuntimeError(f"Landlock is unavailable: {exc}") from exc

    # Landlock requires no_new_privs unless the process has CAP_SYS_ADMIN.
    _syscall(_SYS_PRCTL, _PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
    handled_access = _handled_access(abi_version)
    attr = _RulesetAttr(handled_access, 0)
    ruleset_fd = _syscall(
        _SYS_LANDLOCK_CREATE_RULESET,
        ctypes.byref(attr),
        ctypes.sizeof(attr),
        0,
    )

    # Runtime binaries and basic device/proc access are needed by Node and
    # Codex.  The role workspace is the only root granted write access.
    # A role workspace is normally read-only: the Controller seals inputs and
    # published evidence before invoking the semantic CLI. Callers may opt in
    # to writable child roots (typically outputs/ and .tmp/) without granting
    # the model permission to rewrite its evidence.
    roots: list[tuple[Path, int]] = []
    if read_only_roots:
        roots.extend(
            (path, _LANDLOCK_ACCESS_FS_EXECUTE | _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR)
            for path in read_only_roots
        )
    else:
        roots.append((workspace, handled_access))
    roots.extend((path, _LANDLOCK_ACCESS_FS_EXECUTE | _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR)
                 for path in runtime_read_roots())
    roots.append((Path('/dev/null'), _LANDLOCK_ACCESS_FS_WRITE_FILE))
    roots.extend((path, handled_access) for path in private_rw_roots)

    opened: list[int] = []
    try:
        for root, access in roots:
            if not root.exists():
                continue
            fd = os.open(root, os.O_PATH | os.O_CLOEXEC)
            opened.append(fd)
            if not root.is_dir():
                # A registered evidence alias can name a single catalog file.
                # Directory-only rights on a regular file are rejected by Linux.
                access &= (_LANDLOCK_ACCESS_FS_EXECUTE | _LANDLOCK_ACCESS_FS_READ_FILE
                           | _LANDLOCK_ACCESS_FS_WRITE_FILE | _LANDLOCK_ACCESS_FS_TRUNCATE)
            rule = _PathBeneath(access, fd, 0)
            _syscall(
                _SYS_LANDLOCK_ADD_RULE,
                ruleset_fd,
                _LANDLOCK_RULE_PATH_BENEATH,
                ctypes.byref(rule),
                0,
            )
        _syscall(_SYS_LANDLOCK_RESTRICT_SELF, ruleset_fd, 0)
    finally:
        for fd in opened:
            os.close(fd)
        os.close(ruleset_fd)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument('--sandbox-root', required=True, type=Path,
                        help='Empty mount-root directory owned and removed by the tool caller')
    parser.add_argument("--file-tool", help="Execute one file tool in the same filesystem as Bash")
    parser.add_argument('--completion-record', action='store_true')
    parser.add_argument('--completion-path', type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if not args.file_tool and (not args.command or args.command[0] != "--"):
        parser.error("command must follow --")
    workspace = args.root.expanduser().resolve()
    if not workspace.is_dir():
        raise SystemExit(f"workspace is not a directory: {workspace}")
    from robolab.benchmark.readonly_evidence import reference_bindings, task_tmp_root
    from robolab.benchmark.workspace_tools import _dispatch_tool, _text_output
    references = reference_bindings(workspace)
    completion_fd = (os.open(args.completion_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                     if args.completion_path else None)
    outputs = workspace / "outputs"
    outputs.mkdir(exist_ok=True)
    bindings = {workspace: workspace, **references, outputs: outputs}
    if (workspace / 'working').exists():
        bindings[workspace / 'working'] = workspace / 'working'
    # Readonly bind mounts also protect published files beneath writable /tmp;
    # Landlock grants are additive and cannot express that exception alone.
    enter_task_tmp(task_tmp_root(workspace), bindings, readonly=(workspace, *references), actor_root=args.sandbox_root)
    Path('/tmp/scratch').mkdir(exist_ok=True)
    _install_policy(workspace, private_rw_roots=(outputs, Path("/tmp"), Path('/dev/shm'), workspace / "working"),
                    read_only_roots=(workspace, *references))
    # The wrapper itself needs the repository on PYTHONPATH, but the model's
    # child shell must not inherit that route to the project checkout.
    os.environ.pop("PYTHONPATH", None)
    os.environ.pop("ASPIRE_CODEX_WORKSPACE", None)
    os.chdir(workspace)
    if args.file_tool:
        try:
            result = _dispatch_tool(workspace, args.file_tool, json.load(sys.stdin), references=tuple(references))
        except Exception as exc:
            result = _text_output({'ok': False, 'error': f'{type(exc).__name__}: {exc}'})
        # The operation is finished; namespace destruction can be much slower
        # than the operation itself. Send an explicit completion record first.
        print(json.dumps({'completed': True, 'result': result} if args.completion_record else result,
                         ensure_ascii=False), flush=True)
        return 0
    # Keep ownership of Shell background jobs even after their immediate parent
    # exits. This launcher remains alive until all adopted descendants finish,
    # so foreground completion and background cancellation use the same lifetime.
    _syscall(_SYS_PRCTL, _PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)
    stopping = False

    def terminate_descendants(pid):
        try:
            children = Path(f'/proc/{pid}/task/{pid}/children').read_text().split()
        except FileNotFoundError:
            return
        for value in children:
            child_pid = int(value)
            terminate_descendants(child_pid)
            try:
                os.kill(child_pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def cancel(_signum, _frame):
        nonlocal stopping
        stopping = True
        terminate_descendants(os.getpid())

    signal.signal(signal.SIGTERM, cancel)
    child = subprocess.Popen(args.command[1:])
    status = None
    while True:
        if stopping:
            # Reap children orphaned by a killed Shell, including jobs that
            # created another process group with setsid.
            terminate_descendants(os.getpid())
        try:
            pid, result = os.waitpid(-1, 0)
        except ChildProcessError:
            break
        if pid == child.pid:
            status = os.waitstatus_to_exitcode(result)
            child.returncode = status
    code = 128 + signal.SIGTERM if stopping else status if status >= 0 else 128 - status
    if completion_fd is not None:
        # All descendants have been reaped. This descriptor is not inherited by
        # the Shell; its file is outside the jail and the task's writable roots.
        os.write(completion_fd, json.dumps({'returncode': code}).encode())
        os.close(completion_fd)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
