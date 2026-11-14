"""Fetch a run's raw k6 metrics from the artifact bucket when the harness has no local copy.

The Kubernetes Executor uploads each run's files to GCS and reports them in
`result.remote_artifacts`; it also downloads them into its run folder, which
`result.artifacts` point to. That folder is a working copy: it is gone after a
volume loss or when the harness moves to another runtime directory. The bucket
copy is the durable one, so the Processor falls back to it.

Only the raw metrics object of this harness's own bucket and prefix is fetched.
A reference anywhere else is ignored, never followed. An object that does not
exist is not an error: the Processor then reports INVALID evidence, as it does
for any missing file. A storage failure is different. It says nothing about the
measurement, so it is raised for the caller to retry instead of being recorded
as evidence.
"""

import hashlib
from pathlib import Path
from typing import Any, Protocol

from .k6 import cached_evidence

RAW_METRICS_NAME = "metrics.json.gz"  # what the Executor's uploader names the raw k6 output


class ArtifactUnavailable(Exception):
    """The artifact store could not be read. Retry later; this is not a measurement result."""


class ObjectStore(Protocol):
    async def download(self, object_name: str, destination: Path) -> bool: ...  # False if absent


def object_name(uri: Any, bucket: str, prefix: str) -> str | None:
    """The object a gs:// reference names, or None unless it is a raw metrics file under this bucket and prefix."""
    if not isinstance(uri, str) or not uri.startswith("gs://"):
        return None
    reference_bucket, _, name = uri.removeprefix("gs://").partition("/")
    parts = name.split("/")
    if reference_bucket != bucket or any(part in ("", ".", "..") for part in parts):
        return None
    wanted = [part for part in prefix.strip("/").split("/") if part]
    if parts[: len(wanted)] != wanted or parts[-1] != RAW_METRICS_NAME or len(parts) <= len(wanted):
        return None
    return name


def _local_copy(raw: Any, root: Path) -> Path | None:
    """The local raw metrics path, if the run result names one inside the harness's artifact root."""
    if not isinstance(raw, str) or not raw:
        return None
    path = Path(raw).resolve()
    return path if path.is_relative_to(root) else None


def _usable(raw_metrics: Path) -> bool:
    """Whether the Processor can answer from this path without the bucket: the raw file, or reusable evidence."""
    return (
        raw_metrics.is_file()
        or raw_metrics.with_suffix(".json.gz").is_file()
        or cached_evidence(raw_metrics) is not None
    )


async def ensure_raw_metrics(
    request: dict[str, Any], artifacts_root: Path, store: ObjectStore | None, bucket: str, prefix: str
) -> dict[str, Any]:
    """The evidence request, with `artifacts.raw_metrics` naming a file that exists whenever one can be had.

    Returns the request unchanged when the run did not succeed, when the local
    file or evidence the Processor can reuse is already there, or when there is
    nothing acceptable to fetch. Otherwise downloads the bucket copy and returns
    a request that points to it. A damaged `evidence.json` does not count as
    there: the Processor would discard it and then need the raw file.
    """
    run = request.get("execution_result") or {}
    result = run.get("result") or {}
    if run.get("status") != "SUCCEEDED" or store is None:
        return request
    root = artifacts_root.resolve()
    local = _local_copy((result.get("artifacts") or {}).get("raw_metrics"), root)
    if local is not None and _usable(local):
        return request
    remote = (result.get("remote_artifacts") or {}).get("raw_metrics")
    name = object_name(remote, bucket, prefix)
    if name is None:
        return request

    if local is not None and local.name == RAW_METRICS_NAME:
        destination = local  # put it back where the Executor had it
    else:  # the recorded path is unusable (another runtime directory): keep one folder per object
        destination = root / "result-processor" / hashlib.sha256(remote.encode()).hexdigest()[:32] / RAW_METRICS_NAME
    if destination != local and _usable(destination):
        found = True  # fetched on an earlier call
    else:
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            found = await store.download(name, destination)
        except Exception as exc:  # noqa: BLE001 - any storage or disk failure is retryable, none is evidence
            raise ArtifactUnavailable(f"could not fetch the run's raw metrics ({type(exc).__name__})") from exc
    if not found:
        return request
    artifacts = {**(result.get("artifacts") or {}), "raw_metrics": str(destination)}
    return {**request, "execution_result": {**run, "result": {**result, "artifacts": artifacts}}}
