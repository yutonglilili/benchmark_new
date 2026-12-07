"""Strict content identities and immutable, crash-safe commit publication."""

import fcntl
import hashlib
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def identity(value):
    return hashlib.sha256(encode(value)).hexdigest()


def normalize_delivery(text, suffix):
    """Remove only a BOM and one unambiguous, whole-file Markdown fence.

    Original submissions remain saved; this deterministic representation fix
    never infers missing fields or chooses between alternative code blocks.
    """
    text = text.removeprefix("\ufeff")
    lines = text.strip().splitlines(keepends=True)
    languages = {
        ".json": ("", "json"),
        ".py": ("", "py", "python"),
    }
    if suffix not in languages or len(lines) < 3:
        return text
    match = re.fullmatch(r"(`{3,}|~{3,})([A-Za-z]*)", lines[0].strip())
    if (
        match
        and match[2].lower() in languages[suffix]
        and lines[-1].strip() == match[1]
        and not any(re.fullmatch(r"\s*(`{3,}|~{3,})[A-Za-z]*\s*", line) for line in lines[1:-1])
    ):
        return "".join(lines[1:-1])
    return text


def load_json(path, *, data=None):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key: " + key)
            result[key] = value
        return result

    def invalid(value):
        raise ValueError("invalid JSON number: " + value)

    return json.loads(
        normalize_delivery(Path(path).read_text(encoding="utf-8-sig") if data is None else
                           data.decode("utf-8-sig") if isinstance(data,bytes) else data, ".json"),
        object_pairs_hook=pairs,
        parse_constant=invalid,
    )


def read_json(path, *, data=None):
    """A malformed host record is an integrity fault, independent of the current submission."""
    try:
        return load_json(path,data=data)
    except (ValueError, RecursionError) as exc:
        raise RuntimeError(f"invalid stored JSON {path}: {exc}") from exc


def experiment_root(path):
    path = Path(path).resolve()
    if not path.is_relative_to("/data-training/lyt/outputs") or path == Path("/data-training/lyt/outputs"):
        raise ValueError("use a descriptive experiment directory under /data-training/lyt/outputs/")
    return path


@contextmanager
def locked(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def publish(path, value):
    """Publish once; a racing or resumed writer must agree byte for byte."""
    path = publish_bytes(path, encode(value))
    return read_json(path)


def publish_bytes(path, data):
    """Publish executable bytes without JSON reserialization or path aliases."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.is_symlink() or path.read_bytes() != data:
            raise RuntimeError("immutable file changed: " + str(path))
        return path
    temp = path.with_name("." + path.name + "." + uuid4().hex)
    try:
        with temp.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temp.chmod(0o444)
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.is_symlink() or path.read_bytes() != data:
                raise RuntimeError("immutable executable changed: " + str(path))
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temp.unlink(missing_ok=True)
    return path
