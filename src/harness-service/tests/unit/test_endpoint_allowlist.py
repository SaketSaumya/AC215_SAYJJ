"""The running-endpoint allowlist: configured entries plus an administrator's additions, enforced by the harness."""

import pytest

from atlas_contracts.endpoints import AddAllowedEndpoint
from atlas_harness.endpoint_allowlist import AllowlistError, EndpointAllowlist, configured_endpoints_from_env


def allowlist(tmp_path, configured=("http://quickpizza:3333",), editable=True):
    return EndpointAllowlist(tmp_path / "allowlist" / "endpoints.json", lambda: configured, editable)


def add(url, note="", by="admin@atlas.local"):
    return AddAllowedEndpoint(url=url, note=note, added_by=by)


def test_configured_entries_are_listed_and_cannot_be_removed(tmp_path):
    a = allowlist(tmp_path, configured=("HTTP://QuickPizza:3333/", "not a url"))
    assert a.origins() == ("http://quickpizza:3333",)  # normalized; a malformed entry allows nothing
    assert a.entries()[0].source == "config"
    with pytest.raises(AllowlistError, match="configuration"):
        a.remove("http://quickpizza:3333")


def test_an_administrators_additions_are_kept_normalized_and_survive_a_restart(tmp_path):
    a = allowlist(tmp_path)
    entry = a.add(add("HTTPS://Staging.Example.com/", note="shop team", by="ana@atlas.local"))
    assert entry.origin == "https://staging.example.com" and entry.source == "admin"
    assert entry.added_by == "ana@atlas.local" and entry.note == "shop team" and entry.added_at
    again = allowlist(tmp_path)  # a new harness process reads the same file
    assert again.origins() == ("http://quickpizza:3333", "https://staging.example.com")
    again.remove("https://staging.example.com/")
    assert allowlist(tmp_path).origins() == ("http://quickpizza:3333",)


@pytest.mark.parametrize("url", ["https://staging.example.com/api", "https://user:pw@example.com", "ftp://example.com",
                                 "https://example.com?x=1", "staging.example.com"])
def test_only_origins_can_be_added(tmp_path, url):
    with pytest.raises(AllowlistError):
        allowlist(tmp_path).add(add(url))


def test_duplicates_and_unknown_removals_are_refused(tmp_path):
    a = allowlist(tmp_path)
    with pytest.raises(AllowlistError, match="already allowed"):
        a.add(add("http://quickpizza:3333"))
    a.add(add("https://staging.example.com"))
    with pytest.raises(AllowlistError, match="already allowed"):
        a.add(add("https://STAGING.example.com"))
    with pytest.raises(AllowlistError, match="not on the allowlist"):
        a.remove("https://other.example.com")


def test_a_read_only_allowlist_refuses_changes_but_keeps_earlier_additions(tmp_path):
    allowlist(tmp_path).add(add("https://staging.example.com"))
    a = allowlist(tmp_path, editable=False)
    assert "https://staging.example.com" in a.origins()
    with pytest.raises(AllowlistError, match="configuration"):
        a.add(add("https://other.example.com"))
    with pytest.raises(AllowlistError, match="configuration"):
        a.remove("https://staging.example.com")


def test_an_unreadable_file_allows_nothing_extra(tmp_path):
    a = allowlist(tmp_path)
    a.path.parent.mkdir(parents=True)
    a.path.write_text("{not json")
    assert a.origins() == ("http://quickpizza:3333",)


def test_configured_endpoints_come_from_the_environment(monkeypatch):
    monkeypatch.delenv("ATLAS_ALLOWED_ENDPOINTS", raising=False)
    monkeypatch.delenv("ATLAS_SAMPLE_ENDPOINTS", raising=False)
    assert configured_endpoints_from_env() == ("http://quickpizza:3333",)  # unset: the local sample service
    monkeypatch.setenv("ATLAS_ALLOWED_ENDPOINTS", "")
    assert configured_endpoints_from_env() == ()  # set but empty: nothing configured
    monkeypatch.setenv("ATLAS_ALLOWED_ENDPOINTS", " http://a:1 , https://b ")
    assert configured_endpoints_from_env() == ("http://a:1", "https://b")
