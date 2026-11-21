"""Record kernel read events on the enumerated files of one model workspace."""

import ctypes
import os
from pathlib import Path
import struct
import select
import threading


class ReadReceipts:
    def __init__(self, workspace, names, *, checkpoint=None):
        self.names = set(names)
        self.dirs = {}
        self.seen = set()
        self.stop = threading.Event()
        self.checkpoint = checkpoint
        self.thread = None
        self.error = None
        self.lib = ctypes.CDLL(None, use_errno=True)
        self.fd = self.lib.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1")
        try:
            for parent in sorted({Path(name).parent for name in names}):
                wd = self.lib.inotify_add_watch(self.fd, os.fsencode(workspace / parent), 1)
                if wd < 0:
                    raise OSError(ctypes.get_errno(), str(parent))
                self.dirs[wd] = parent
        except BaseException:
            os.close(self.fd)
            raise

        if checkpoint is not None:
            checkpoint(self.result())
            self.thread = threading.Thread(target=self.watch, daemon=True)
            self.thread.start()

    def result(self):
        return {"read": sorted(self.seen), "missing": sorted(self.names - self.seen)}

    def watch(self):
        try:
            while not self.stop.is_set() and self.names != self.seen:
                if select.select([self.fd], [], [], 0.05)[0]:
                    before = len(self.seen)
                    self.drain()
                    if len(self.seen) != before:
                        self.checkpoint(self.result())
        except Exception as exc:
            self.error = exc

    def drain(self):
        while True:
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                return
            pos = 0
            while pos < len(data):
                wd, mask, _, length = struct.unpack_from("iIII", data, pos)
                pos += 16
                if mask & 0x4000:
                    raise RuntimeError("read event queue overflow")
                name = os.fsdecode(data[pos : pos + length].split(b"\0", 1)[0])
                pos += length
                if wd in self.dirs and mask & 1:
                    path = str(self.dirs[wd] / name)
                    if path in self.names:
                        self.seen.add(path)

    def finish(self):
        try:
            self.stop.set()
            if self.thread:
                self.thread.join()
            if self.error:
                raise self.error
            self.drain()
            return self.result()
        finally:
            os.close(self.fd)
