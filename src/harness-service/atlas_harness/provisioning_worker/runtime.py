"""Bounded CLI execution and readiness probes for a local Docker Engine."""
import asyncio
import os
import signal
from pathlib import Path
from typing import Protocol

import httpx

from atlas_contracts.endpoints import same_origin_url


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


# Only https, no credential helpers or prompts, no submodules: the repository must be public. Redirects are not
# followed, so an allowlisted host cannot hand the clone on to another one.
_GIT_CONFIG = ["-c", "protocol.allow=never", "-c", "protocol.https.allow=always", "-c", "credential.helper=",
               "-c", "core.hooksPath=/dev/null", "-c", "advice.detachedHead=false", "-c", "http.followRedirects=false"]


async def fetch_git(url: str, ref: str | None, dest: Path, timeout: float) -> str:
    """Shallow-fetch one branch, tag or commit (the default branch when ref is None) into an empty `dest` and
    check it out. Returns the commit that was checked out."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(dest.parent), "GIT_TERMINAL_PROMPT": "0",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}

    async def git(*args: str) -> str:
        process = await asyncio.create_subprocess_exec(
            "git", *_GIT_CONFIG, "-C", str(dest), *args, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=env, start_new_session=True,
        )
        try:
            stdout, stderr = await process.communicate()
        except asyncio.CancelledError:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await process.communicate()
            raise
        if process.returncode:
            message = stderr.decode(errors="replace").strip()[-1000:]
            raise CommandError(f"git {args[0]} failed: {message}")
        return stdout.decode(errors="replace").strip()

    dest.mkdir(parents=True)
    async with asyncio.timeout(timeout):
        await git("init", "--quiet")
        await git("remote", "add", "origin", url)
        await git("fetch", "--quiet", "--depth", "1", "--no-tags", "origin", ref or "HEAD")
        await git("checkout", "--quiet", "FETCH_HEAD")
        return await git("rev-parse", "HEAD")


async def probe_endpoint(endpoint: str, health_path: str | None, timeout: float) -> bool:
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            if health_path is not None:
                response = await client.get(same_origin_url(endpoint, health_path))
                return 200 <= response.status_code < 400
            # Docker Desktop's port forwarder may accept TCP even if the target has no listener.
            # V1 targets serve HTTP. Require an application response; HEAD avoids downloading a body.
            # 404/405/401 still prove HTTP reachability without assuming a root/health route exists.
            response = await client.head(endpoint + "/")
            return 200 <= response.status_code < 500
    except (OSError, TimeoutError, ValueError, httpx.HTTPError):  # ValueError: the path leaves the origin
        return False
