"""Immutable numerical evidence has one payload, without weaker integrity."""
import hashlib
import os

import pytest

from policies.ours.inner.evidence import _copy_recorded_file


def test_published_array_shares_bytes_but_preserves_integrity_checks(tmp_path):
    root=tmp_path/'native';root.mkdir()
    source=root/'arrays.npz';source.write_bytes(b'finalized-numeric-payload')
    digest=hashlib.sha256(source.read_bytes()).hexdigest()
    destination=tmp_path/'developer/inputs/arrays.npz'
    _copy_recorded_file(source,destination,root,digest)
    assert os.path.samefile(source,destination)
    assert not destination.stat().st_mode & 0o222
    _copy_recorded_file(source,destination,root,digest)
    with pytest.raises(ValueError,match='recorded evidence changed'):
        _copy_recorded_file(source,destination,root,'wrong hash')
    other=tmp_path/'outside.npz';other.write_bytes(source.read_bytes())
    link=root/'alias.npz';link.symlink_to(other)
    with pytest.raises(ValueError,match='escaped'):
        _copy_recorded_file(link,destination,root,digest)


def test_cross_filesystem_publication_keeps_lossless_fallback(tmp_path,monkeypatch):
    source=tmp_path/'native/arrays.npy';source.parent.mkdir()
    source.write_bytes(b'exact-payload')
    def unsupported(*args,**kwargs):raise OSError('cross filesystem')
    monkeypatch.setattr(os,'link',unsupported)
    destination=tmp_path/'developer/arrays.npy'
    _copy_recorded_file(source,destination,source.parent)
    assert destination.read_bytes()==source.read_bytes()
    assert not os.path.samefile(source,destination)
