"""Shared published media must not share mutable native replay files."""
import shutil
import json

from PIL import Image

from robolab.benchmark.aspire_workspace import (
    _copy_if_changed,
    _make_tree_read_only,
    _make_tree_writable,
    _publish_stage0_entrypoint,
)


def test_cached_media_isolated_from_source_updates_and_workspace_rebuild(tmp_path):
    source = tmp_path / "depth.npy"
    source.write_bytes(b"original depth bytes")
    first = tmp_path / "reasoning/fix/evidence/depth.npy"
    second = tmp_path / "reasoning/evolution/evidence/depth.npy"
    for target in (first, second):
        target.parent.mkdir(parents=True)
        _copy_if_changed(source, target)
        _make_tree_read_only(target.parent)
    assert first.stat().st_ino == second.stat().st_ino
    assert first.stat().st_ino != source.stat().st_ino
    source.write_bytes(b"new depth bytes")
    assert first.read_bytes() == second.read_bytes() == b"original depth bytes"
    _make_tree_writable(first.parent)
    assert second.stat().st_mode & 0o222 == 0
    _copy_if_changed(source, first)
    assert first.read_bytes() == b"new depth bytes"
    assert second.read_bytes() == b"original depth bytes"
    assert first.stat().st_ino != second.stat().st_ino
    shutil.rmtree(first.parent)
    assert second.read_bytes() == b"original depth bytes"
    assert source.read_bytes() == b"new depth bytes"


def test_published_copy_outside_reasoning_replaced_atomically(tmp_path):
    source = tmp_path / "source.npy"
    target = tmp_path / "target.npy"
    source.write_bytes(b"old")
    _copy_if_changed(source, target)
    target.chmod(0o444)
    source.write_bytes(b"new")
    _copy_if_changed(source, target)
    assert target.read_bytes() == b"new"


def test_stage0_refresh_does_not_overwrite_shared_media(tmp_path):
    destination = tmp_path / 'reasoning/fix/evidence'
    root = destination / 'attempt/agent_evidence'
    camera = root / 'observations/first/head_camera'
    camera.mkdir(parents=True)
    (root.parent / 'attempt-manifest.json').write_text(json.dumps({'purpose': 'stage0-exploration'}))
    (root / 'trace.json').write_text(json.dumps([{'observation_before': 'observations/first/observation.json'}]))
    (camera.parent / 'observation.json').write_text('{}')
    Image.new('RGB', (4, 4), 'red').save(camera / 'rgb.png')
    assert _publish_stage0_entrypoint(destination, root)
    first = destination / 'stage0/scene_snapshot_head.jpg'
    second = tmp_path / 'reasoning/evolution/evidence/scene.jpg'
    second.parent.mkdir(parents=True)
    _copy_if_changed(first, second)
    before = second.read_bytes()
    assert first.stat().st_ino == second.stat().st_ino
    Image.new('RGB', (4, 4), 'blue').save(camera / 'rgb.png')
    assert _publish_stage0_entrypoint(destination, root)
    assert first.read_bytes() != before
    assert second.read_bytes() == before
    assert second.stat().st_mode & 0o222 == 0


def test_existing_media_migration_preserves_bytes_and_native_inode(tmp_path):
    source = tmp_path / 'native.npy'
    source.write_bytes(b'raw camera depth' * 1024)
    targets = [tmp_path / f'reasoning/{role}/evidence/depth.npy'
               for role in ('development', 'evolution')]
    native_inode = source.stat().st_ino
    for target in targets:
        target.parent.mkdir(parents=True)
        shutil.copy2(source, target)
        target.chmod(0o444)
        _copy_if_changed(target, target, deduplicate_existing=True)
    assert targets[0].stat().st_ino == targets[1].stat().st_ino
    assert targets[0].stat().st_ino != native_inode
    assert source.stat().st_ino == native_inode
    assert all(target.read_bytes() == source.read_bytes() for target in targets)
    # Repeating a completed migration is safe and does not allocate a new blob.
    inode = targets[0].stat().st_ino
    _copy_if_changed(targets[0], targets[0], deduplicate_existing=True)
    assert targets[0].stat().st_ino == inode
