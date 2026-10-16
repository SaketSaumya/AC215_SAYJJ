"""Bounded CLI execution and readiness probes for a local Docker Engine."""
import asyncio
import os
import signal
from typing import Protocol

import httpx


class CommandError(RuntimeError):
    pass


class CommandRunner(Protocol):
    async def run(self, args: list[str], timeout: float) -> str: ...


class DockerCLI:
    async def run(self, args: list[str], timeout: float) -> str:
        process = await asyncio.create_subprocess_exec(
            "docker", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
        except (TimeoutError, asyncio.CancelledError):
            # Compose may spawn child processes; do not leave the CLI running after cancellation.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await process.communicate()
            raise
        if process.returncode:
            message = stderr.decode(errors="replace").strip()[-2000:]
            raise CommandError(f"Docker command failed ({process.returncode}): {message}")
        return stdout.decode(errors="replace").strip()


async def probe_endpoint(endpoint: str, health_path: str | None, timeout: float) -> bool:
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            if health_path is not None:
                response = await client.get(endpoint + health_path)
                return 200 <= response.status_code < 400
            # Docker Desktop's port forwarder may accept TCP even if the target has no listener.
            # V1 targets serve HTTP. Require an application response; HEAD avoids downloading a body.
            # 404/405/401 still prove HTTP reachability without assuming a root/health route exists.
            response = await client.head(endpoint + "/")
            return 200 <= response.status_code < 500
    except (OSError, TimeoutError, httpx.HTTPError):
        return False
