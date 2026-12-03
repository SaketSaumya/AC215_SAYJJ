"""Store image uploads; public clients receive an opaque ID, never choose server paths."""
import asyncio
import hashlib
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from starlette.concurrency import run_in_threadpool

from atlas_contracts.campaign import Upload, UploadKind
from atlas_contracts.image_archive import MAX_ARCHIVE_BYTES
from atlas_coordinator.api.deps import User, current_user, get_settings
from atlas_coordinator.api.errors import ApiError
from atlas_coordinator.config import Settings

router = APIRouter(prefix="/api/v1/uploads", tags=["uploads"])


def _directory(settings: Settings, owner: str) -> Path:
    return Path(settings.upload_root) / hashlib.sha256(owner.encode()).hexdigest()


def resolve_upload(settings: Settings, owner: str, upload_id: str | None) -> Upload | None:
    if upload_id is None:
        return None
    if not re.fullmatch(r"[a-f0-9]{32}", upload_id):
        raise ApiError(404, "UPLOAD_NOT_FOUND", "Image upload was not found; upload it again.")
    directory = _directory(settings, owner)
    try:
        metadata = json.loads((directory / f"{upload_id}.json").read_text())
        path = directory / f"{upload_id}.tar"
        if not path.is_file():
            raise FileNotFoundError()
        return Upload(kind=UploadKind.IMAGE_TAR, path=str(path.resolve()), sha256=metadata["sha256"])
    except (OSError, ValueError, KeyError) as exc:
        raise ApiError(404, "UPLOAD_NOT_FOUND", "Image upload was not found; upload it again.") from exc


@router.post("", status_code=201)
async def upload_image(request: Request, user: User = Depends(current_user),
                       settings: Settings = Depends(get_settings)):
    directory = _directory(settings, user.id)
    directory.mkdir(parents=True, exist_ok=True)
    upload_id = uuid4().hex
    pending = directory / f"{upload_id}.part"
    final = directory / f"{upload_id}.tar"
    metadata = directory / f"{upload_id}.json"
    digest = hashlib.sha256()
    size = 0
    process = None
    try:
        with pending.open("xb") as file:
            async with asyncio.timeout(300):
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_ARCHIVE_BYTES:
                        raise ApiError(413, "UPLOAD_TOO_LARGE", "Image uploads must be at most 2 GiB.")
                    digest.update(chunk)
                    await run_in_threadpool(file.write, chunk)
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "atlas_contracts.image_archive", str(pending), "", digest.hexdigest(), str(directory),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(process.communicate(), 120)
        if process.returncode:
            raise ApiError(422, "UPLOAD_INVALID", stderr.decode().strip()[-2000:] or "Invalid Docker image archive.")
        pending.replace(final)
        metadata.write_text(json.dumps({"sha256": digest.hexdigest(), "size_bytes": size}))
        return {"upload_id": upload_id, "kind": "image_tar", "size_bytes": size,
                "sha256": digest.hexdigest(), "image_config_digest": stdout.decode().strip()}
    except TimeoutError as exc:
        raise ApiError(408, "UPLOAD_TIMEOUT", "Upload or image validation timed out; please try again.") from exc
    finally:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        pending.unlink(missing_ok=True)
        if not metadata.exists():
            final.unlink(missing_ok=True)
