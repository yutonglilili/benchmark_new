"""Hash a sealed publication batch by inode; never cache subsequent verification."""
import hashlib
import os
from pathlib import Path


class FileDigests:
    def __call__(self, path):
        with Path(path).open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def batch(self, paths, *, memo=None):
        # Group aliases inside this one synchronous publication only. Timestamp
        # granularity is insufficient to cache across calls or verification reads.
        result, groups = {}, {}
        for path in paths:
            path = Path(path)
            stat = path.stat()
            groups.setdefault((stat.st_dev, stat.st_ino), []).append(path)
        for inode, aliases in groups.items():
            signature = lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
            cached=memo.get(inode) if memo is not None else None
            if cached is not None:
                expected,digest=cached
                current=aliases[0].stat()
                if signature(current)!=expected or any(signature(path.stat())!=signature(current) for path in aliases):
                    raise RuntimeError('evidence alias changed within publication')
                for path in aliases:result[str(path)]=digest
                continue
            with aliases[0].open("rb") as stream:
                before = os.fstat(stream.fileno())
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                after = os.fstat(stream.fileno())
            if signature(before) != signature(after):
                raise RuntimeError("evidence changed while hashing")
            for path in aliases:
                if signature(path.stat()) != signature(after):
                    raise RuntimeError("evidence alias changed while publishing")
                result[str(path)] = digest
            if memo is not None:memo[inode]=(signature(after),digest)
        return result
