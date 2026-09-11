"""Exec a child process with a task-workspace Landlock filesystem policy.

This is intentionally a tiny dependency-free launcher.  The parent process
opens the allowlisted roots before restrictions are installed; after exec,
all descendants inherit the policy and cannot read the campaign checkout or
old task outputs through absolute paths.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import os
from pathlib import Path
import sys


# Linux x86_64 syscall numbers.  The benchmark host is x86_64; fail closed on
# other architectures rather than silently running without the filesystem gate.
_SYS_LANDLOCK_CREATE_RULESET = 444
_SYS_LANDLOCK_ADD_RULE = 445
_SYS_LANDLOCK_RESTRICT_SELF = 446
_SYS_PRCTL = 157
_PR_SET_NO_NEW_PRIVS = 38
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
    libc_path = ctypes.util.find_library("c")
    if not libc_path:
        raise RuntimeError("libc is unavailable; cannot install Landlock")
    libc = ctypes.CDLL(libc_path, use_errno=True)
    result = libc.syscall(number, *args)
    if result < 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    return int(result)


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
    roots.extend([
        (Path("/usr"), _LANDLOCK_ACCESS_FS_EXECUTE | _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
        (Path("/bin"), _LANDLOCK_ACCESS_FS_EXECUTE | _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
        (Path("/lib"), _LANDLOCK_ACCESS_FS_EXECUTE | _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
        (Path("/lib64"), _LANDLOCK_ACCESS_FS_EXECUTE | _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
        (Path("/etc"), _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
        (Path("/dev"), _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
        (Path("/dev/null"), _LANDLOCK_ACCESS_FS_WRITE_FILE),
        (Path("/proc"), _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
        (Path("/proc/sys"), _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
        (Path("/proc/sys/kernel"), _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
        (Path("/sys"), _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR),
    ])
    roots.extend((path, handled_access) for path in private_rw_roots)
    # The installed Node runtime may live under the user's nvm directory.
    nvm_root = Path.home() / ".nvm"
    if nvm_root.is_dir():
        roots.append((nvm_root, _LANDLOCK_ACCESS_FS_EXECUTE | _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR))
    python_env = Path(sys.executable).resolve().parent.parent
    if python_env.is_dir():
        roots.append((python_env, _LANDLOCK_ACCESS_FS_EXECUTE | _LANDLOCK_ACCESS_FS_READ_FILE | _LANDLOCK_ACCESS_FS_READ_DIR))
    # A virtualenv launcher may be a symlink into another interpreter
    # installation.  On re-exec Python reads the launcher's pyvenv.cfg before
    # importing the module, so allow that metadata directory read-only as
    # well.  Do not grant the surrounding project root unless it is itself the
    # interpreter environment.
    lexical_executable = Path(sys.executable).expanduser()
    if not lexical_executable.is_absolute():
        lexical_executable = Path.cwd() / lexical_executable
    lexical_env = lexical_executable.absolute().parent.parent
    if (
        lexical_env != python_env
        and (lexical_env / "pyvenv.cfg").is_file()
        and lexical_env.is_dir()
    ):
        roots.append(
            (
                lexical_env,
                _LANDLOCK_ACCESS_FS_EXECUTE
                | _LANDLOCK_ACCESS_FS_READ_FILE
                | _LANDLOCK_ACCESS_FS_READ_DIR,
            )
        )

    opened: list[int] = []
    try:
        for root, access in roots:
            if not root.exists():
                continue
            fd = os.open(root, os.O_PATH | os.O_CLOEXEC)
            opened.append(fd)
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
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if not args.command or args.command[0] != "--":
        parser.error("command must follow --")
    workspace = args.root.expanduser().resolve()
    if not workspace.is_dir():
        raise SystemExit(f"workspace is not a directory: {workspace}")
    _install_policy(workspace)
    # The wrapper itself needs the repository on PYTHONPATH, but the model's
    # child shell must not inherit that route to the project checkout.
    os.environ.pop("PYTHONPATH", None)
    os.environ.pop("ASPIRE_CODEX_WORKSPACE", None)
    os.chdir(workspace)
    os.execvp(args.command[1], args.command[1:])
    return 127


if __name__ == "__main__":
    raise SystemExit(main())
