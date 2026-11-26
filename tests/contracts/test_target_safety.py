"""Target fields that decide where the platform sends a request: the health path stays on the target's origin, and
Git repositories come only from allowlisted hosts."""

import pytest
from pydantic import ValidationError

from atlas_contracts.campaign import Target
from atlas_contracts.endpoints import same_origin_url
from atlas_contracts.git_hosts import DEFAULT_GIT_HOSTS, git_host_allowed, git_hosts_from_env


def endpoint(health_path):
    return Target(type="endpoint", url="http://quickpizza:3333", health_path=health_path)


@pytest.mark.parametrize("path", [
    "@127.0.0.1:9999/private", "//example.com", "http://example.com", "/\\example.com", "\\\\example.com",
    "/health#x", "/a b", "/x\ny", "",
])
def test_health_paths_that_could_change_the_host_are_rejected(path):
    with pytest.raises(ValidationError):
        endpoint(path)


@pytest.mark.parametrize("path, expected", [
    ("/", "/"), ("/health", "/health"), ("/api/v3/openapi.json", "/api/v3/openapi.json"),
    ("/ready?full=1", "/ready?full=1"), ("health", "/health"), (" /health ", "/health"), ("/@me", "/@me"),
])
def test_relative_health_paths_are_kept(path, expected):
    assert endpoint(path).health_path == expected


def test_same_origin_url_refuses_a_path_that_reaches_another_host():
    assert same_origin_url("http://quickpizza:3333", "/health") == "http://quickpizza:3333/health"
    assert same_origin_url("http://quickpizza:3333/", "/health") == "http://quickpizza:3333/health"
    for path in ("@127.0.0.1:9999/private", ".evil.com/x", ":9999/x"):
        with pytest.raises(ValueError):
            same_origin_url("http://quickpizza:3333", path)


@pytest.mark.parametrize("url", [
    "https://github.com/grafana/quickpizza", "https://GitHub.com/a/b", "https://gitlab.com/a/b.git",
    "https://github.com:443/a/b",
])
def test_repositories_on_allowlisted_hosts_are_allowed(url):
    assert git_host_allowed(url, DEFAULT_GIT_HOSTS)


@pytest.mark.parametrize("url", [
    "https://127.0.0.1.nip.io/repo", "https://service.svc.cluster.local./repo", "https://github.com./a/b",
    "https://api.github.com/a/b", "https://github.com.evil.io/a/b", "https://github.com:8443/a/b",
    "http://github.com/a/b", "https://user@github.com/a/b", "https://127.0.0.1/repo", "https://localhost/repo",
])
def test_repositories_on_other_hosts_are_refused(url):
    assert not git_host_allowed(url, DEFAULT_GIT_HOSTS)


def test_git_hosts_come_from_the_environment(monkeypatch):
    monkeypatch.delenv("ATLAS_ALLOWED_GIT_HOSTS", raising=False)
    assert git_hosts_from_env() == DEFAULT_GIT_HOSTS
    monkeypatch.setenv("ATLAS_ALLOWED_GIT_HOSTS", " Git.Example.edu , github.com ")
    assert git_hosts_from_env() == ("git.example.edu", "github.com")
    assert git_host_allowed("https://git.example.edu/team/app", git_hosts_from_env())


def test_redact_sample_masks_token_shaped_values_and_sensitive_pairs():
    from atlas_contracts.flow import redact_sample
    text = 'HTTP 401: {"session_token": "s3cr3t-value", "note": "Bearer abcdefghijklmnop"} eyJabcdefghij.klmnopqrst.uv'
    out = redact_sample(text)
    assert "s3cr3t-value" not in out and "abcdefghijklmnop" not in out and "eyJabcdefghij" not in out
    assert redact_sample('{"error":"authentication failed"}') == '{"error":"authentication failed"}'
