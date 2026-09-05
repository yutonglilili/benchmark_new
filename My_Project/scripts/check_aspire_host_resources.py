#!/usr/bin/env python3
"""Check host limits that commonly abort Isaac Sim before a trial starts."""
from __future__ import annotations

from pathlib import Path
import os
import shutil


def read_int(path: str) -> int | None:
    try:
        return int(Path(path).read_text().strip())
    except (OSError, ValueError):
        return None


def main() -> int:
    watches = read_int("/proc/sys/fs/inotify/max_user_watches")
    instances = read_int("/proc/sys/fs/inotify/max_user_instances")
    free = shutil.disk_usage(os.getcwd()).free
    print(f"inotify.max_user_watches={watches}")
    print(f"inotify.max_user_instances={instances}")
    print(f"filesystem_free_bytes={free}")
    issues = []
    if watches is not None and watches < 131072:
        issues.append("inotify max_user_watches is below 131072")
    if instances is not None and instances < 256:
        issues.append("inotify max_user_instances is below 256")
    if free < 10 * 1024**3:
        issues.append("less than 10 GiB free on campaign filesystem")
    if issues:
        for issue in issues:
            print(f"RESOURCE_BLOCK: {issue}")
        return 1
    print("host resource preflight: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
