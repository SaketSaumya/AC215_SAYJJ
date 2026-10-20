import hashlib
import io
import json
import tarfile

import pytest

from atlas_contracts.image_archive import inspect_image_archive


@pytest.mark.parametrize("compressed", [False, True])
def test_valid_archive_normalizes_and_removes_original_tags(image_archive, tmp_path, compressed):
    path = image_archive(compressed=compressed)
    normalized = tmp_path / "normalized.tar"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    identity = inspect_image_archive(path, expected_sha256=digest, output=normalized)
    assert identity.startswith("sha256:")
    assert inspect_image_archive(normalized) == identity
    with tarfile.open(normalized) as tar:
        manifest = json.load(tar.extractfile("manifest.json"))
        assert manifest[0]["RepoTags"] == []
        assert "index.json" not in tar.getnames()


@pytest.mark.parametrize("mutation", [
    lambda e: e.update({"manifest.json": b"[]"}),
    lambda e: e.update({"manifest.json": b"not JSON"}),
    lambda e: e.pop("layer.tar"),
    lambda e: e.update({"layer.tar": b"dummy"}),
    lambda e: e.update({"../escape": b"bad"}),
    lambda e: e.update({"manifest.json": json.dumps(json.loads(e["manifest.json"]) * 2).encode()}),
    lambda e: e.update({next(k for k in e if k.endswith('.json') and k != 'manifest.json'): b'{}'}),
])
def test_invalid_or_dummy_archives_rejected(image_archive, mutation):
    with pytest.raises(ValueError):
        inspect_image_archive(image_archive(mutate=mutation))


def test_tampered_archive_root_and_size_limits(image_archive, tmp_path):
    path = image_archive(compressed=True)
    for options in ({"expected_sha256": "0" * 64}, {"root": tmp_path / "another-owner"}, {"max_bytes": 100}):
        with pytest.raises(ValueError):
            inspect_image_archive(path, **options)


def test_duplicate_and_symlink_entries_rejected(image_archive):
    path = image_archive()
    with tarfile.open(path, "a") as tar:
        tar.addfile(tarfile.TarInfo("manifest.json"), io.BytesIO())
    with pytest.raises(ValueError, match="duplicate"):
        inspect_image_archive(path)
    path = image_archive()
    with tarfile.open(path, "a") as tar:
        info = tarfile.TarInfo("link")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tar.addfile(info)
    with pytest.raises(ValueError, match="links"):
        inspect_image_archive(path)


def test_decompression_limit(image_archive):
    path = image_archive(compressed=True)
    with pytest.raises(ValueError, match="Uncompressed"):
        inspect_image_archive(path, max_bytes=path.stat().st_size)
