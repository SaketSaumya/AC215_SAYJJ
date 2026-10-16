"""Single-host durable operation records and cross-process deployment locks."""
import asyncio
from contextlib import asynccontextmanager
import fcntl
import os
from pathlib import Path
import tempfile
import time

from pydantic import BaseModel, ConfigDict

from atlas_contracts.provisioning import AuthorizedProvisioning, ProvisioningWorkerResult


class DeploymentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    authorized: AuthorizedProvisioning
    result: ProvisioningWorkerResult


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
    try:
        with os.fdopen(fd, "w") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class DeploymentStore:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def directory(self, project: str) -> Path:
        # project names are derived by deployment_names(), never raw input ids.
        return self.root / project

    def read(self, project: str) -> DeploymentRecord | None:
        path = self.directory(project) / "record.json"
        return DeploymentRecord.model_validate_json(path.read_text()) if path.exists() else None

    def write(self, project: str, record: DeploymentRecord) -> None:
        atomic_write(self.directory(project) / "record.json", record.model_dump_json(indent=2))

    @asynccontextmanager
    async def lock(self, project: str, timeout: float):
        directory = self.directory(project)
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / ".lock").open("a") as file:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Another operation still holds this deployment lock")
                    await asyncio.sleep(0.05)
            try:
                yield
            finally:
                fcntl.flock(file.fileno(), fcntl.LOCK_UN)
