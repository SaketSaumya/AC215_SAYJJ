"""Validate docker-save archives without extracting or executing their contents.

OCI exports without a Docker manifest and multi-image exports are intentionally unsupported.
Normalization strips source tags/indexes so loading cannot overwrite unrelated local tags.
"""

import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import tarfile
import tempfile
import zlib

MAX_ARCHIVE_BYTES = 2 * 1024**3
MAX_JSON_BYTES = 1024**2


def _name(value: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        raise ValueError("Image archive contains an unsafe path")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("Image archive contains an unsafe path")
    return str(path)


def inspect_image_archive(
    path: Path,
    *,
    expected_sha256: str | None = None,
    root: Path | None = None,
    output: Path | None = None,
    repo_tag: str | None = None,
    max_bytes: int = MAX_ARCHIVE_BYTES,
) -> str:
    """Return the verified image ID; optionally write a tag-free Docker load archive.

    All referenced layer bytes and their uncompressed diff_ids are verified. No archive
    path is extracted. Docker still performs its own validation when it loads the image.
    """
    try:
        path = path.resolve(strict=True)
        if root is not None and not path.is_relative_to(root.resolve()):
            raise ValueError("Image archive is outside the platform upload folder")
        if not path.is_file() or not 0 < path.stat().st_size <= max_bytes:
            raise ValueError("Image archive is empty or exceeds the 2 GiB limit")
        with path.open("rb") as raw:
            digest = hashlib.file_digest(raw, "sha256").hexdigest()
            if expected_sha256 is not None and digest != expected_sha256:
                raise ValueError("Uploaded image checksum changed; upload the file again")
            raw.seek(0)
            with tarfile.open(fileobj=raw, mode="r:") as archive:
                members = {}
                for member in archive:
                    name = _name(member.name)
                    if name in members or len(members) >= 10000:
                        raise ValueError("Image archive has duplicate paths or too many entries")
                    if not (member.isfile() or member.isdir()) or member.issparse():
                        raise ValueError("Image archive contains unsupported links or special entries")
                    members[name] = member

                def file(name):
                    name = _name(name)
                    member = members.get(name)
                    if member is None or not member.isfile():
                        raise ValueError("Image archive is missing a referenced config or layer")
                    return member

                def read_json(name):
                    member = file(name)
                    if member.size > MAX_JSON_BYTES:
                        raise ValueError("Image archive metadata is too large")
                    data = archive.extractfile(member).read()
                    return data, json.loads(data)

                _, manifest = read_json("manifest.json")
                if not isinstance(manifest, list) or len(manifest) != 1 or not isinstance(manifest[0], dict):
                    raise ValueError("Upload exactly one image exported with docker save")
                entry = manifest[0]
                config_bytes, config = read_json(entry["Config"])
                image_hash = hashlib.sha256(config_bytes).hexdigest()
                config_name = _name(entry["Config"])
                if PurePosixPath(config_name).name not in {image_hash, image_hash + ".json"}:
                    raise ValueError("Image config checksum does not match its filename")
                if not isinstance(config, dict) or not config.get("architecture") or config.get("os") != "linux":
                    raise ValueError("Upload a Linux Docker image with a valid image config")
                if not isinstance(config.get("config"), dict) or config.get("rootfs", {}).get("type") != "layers":
                    raise ValueError("Image config is missing its runtime config or root filesystem")
                layers = entry["Layers"]
                diff_ids = config["rootfs"]["diff_ids"]
                if (
                    not isinstance(layers, list)
                    or not layers
                    or not isinstance(diff_ids, list)
                    or len(layers) != len(diff_ids)
                ):
                    raise ValueError("Image archive must contain its config and all filesystem layers")

                destination = tarfile.open(output, "w") if output is not None else None
                try:

                    def add(name, data, size):
                        if destination is not None:
                            info = tarfile.TarInfo(name)
                            info.size = size
                            info.mode = 0o644
                            destination.addfile(info, data)

                    add(image_hash + ".json", io.BytesIO(config_bytes), len(config_bytes))
                    total = 0
                    normalized_layers = []
                    for index, (name, diff_id) in enumerate(zip(layers, diff_ids)):
                        member = file(name)
                        stored_hash = hashlib.sha256()
                        # First verify stored blob hashes (modern docker-save uses compressed blobs).
                        stream = archive.extractfile(member)
                        while chunk := stream.read(1024**2):
                            stored_hash.update(chunk)
                        if (
                            _name(name).startswith("blobs/sha256/")
                            and PurePosixPath(name).name != stored_hash.hexdigest()
                        ):
                            raise ValueError("Image layer blob checksum mismatch")
                        stream = archive.extractfile(member)
                        compressed = stream.read(2) == b"\x1f\x8b"
                        stream.seek(0)
                        decoded = gzip.GzipFile(fileobj=stream) if compressed else stream
                        layer_hash = hashlib.sha256()
                        with tempfile.TemporaryFile() as layer:
                            while chunk := decoded.read(1024**2):
                                total += len(chunk)
                                if total > max_bytes:
                                    raise ValueError("Uncompressed image layers exceed the 2 GiB limit")
                                layer_hash.update(chunk)
                                layer.write(chunk)
                            size = layer.tell()
                            if diff_id != "sha256:" + layer_hash.hexdigest():
                                raise ValueError("Image filesystem layer checksum mismatch")
                            layer.seek(0)
                            with tarfile.open(fileobj=layer, mode="r:") as layer_tar:
                                for item in layer_tar:
                                    # Docker interprets filesystem paths and links; never extract them here.
                                    if item.offset_data + item.size > size:
                                        raise ValueError("Image filesystem layer is truncated")
                            layer.seek(0)
                            normalized_name = f"layer-{index}.tar"
                            add(normalized_name, layer, size)
                            normalized_layers.append(normalized_name)
                    normalized = json.dumps(
                        [
                            {
                                "Config": image_hash + ".json",
                                "RepoTags": [repo_tag] if repo_tag else [],
                                "Layers": normalized_layers,
                            }
                        ]
                    ).encode()
                    add("manifest.json", io.BytesIO(normalized), len(normalized))
                finally:
                    if destination is not None:
                        destination.close()
                return "sha256:" + image_hash
    except (
        OSError,
        tarfile.TarError,
        KeyError,
        TypeError,
        AttributeError,
        UnicodeError,
        json.JSONDecodeError,
        EOFError,
        zlib.error,
        RecursionError,
    ) as exc:
        raise ValueError(
            "Invalid Docker image archive: export a real image with docker save; "
            "source-code and dummy tar files cannot run"
        ) from exc


if __name__ == "__main__":
    import sys

    try:
        print(
            inspect_image_archive(
                Path(sys.argv[1]),
                output=Path(sys.argv[2]) if sys.argv[2] else None,
                expected_sha256=sys.argv[3] or None,
                root=Path(sys.argv[4]) if sys.argv[4] else None,
                repo_tag=sys.argv[5] if len(sys.argv) > 5 else None,
            )
        )
    except ValueError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
