"""Who may sign in and who is an admin: only addresses Google is authoritative for match a list (auth/policy.py)."""

import pytest

from atlas_coordinator.auth.policy import AccessPolicy, Identity, authoritative, matches, parse_list
from atlas_coordinator.config import Settings

SMOKE = "smoke@atlas-513600.iam.gserviceaccount.com"


@pytest.mark.parametrize("identity, expected", [
    (Identity("someone@gmail.com"), True),  # Gmail
    (Identity("prof@uni.edu", "uni.edu"), True),  # Google Workspace: hd present
    (Identity(SMOKE), True),  # service account
    (Identity("prof@uni.edu"), False),  # a personal Google account using a university address: not authoritative
    (Identity("someone@outlook.com"), False),
])
def test_google_is_authoritative_only_for_gmail_workspace_and_service_accounts(identity, expected):
    assert authoritative(identity) is expected


def test_lists_are_case_insensitive_and_domains_match_the_hd_claim():
    entries = parse_list(" Admin@Gmail.com , @Uni.EDU ")
    assert entries == {"admin@gmail.com", "@uni.edu"}
    assert matches(Identity("ADMIN@gmail.com"), entries)
    assert matches(Identity("anyone@uni.edu", "uni.edu"), entries)
    assert not matches(Identity("anyone@uni.edu"), entries)  # the email ends in uni.edu, but there is no hd claim
    assert not matches(Identity("anyone@other.org", "other.org"), entries)


def test_empty_allow_list_lets_any_verified_account_sign_in_but_grants_nothing():
    policy = AccessPolicy(allowed="", admins="admin@gmail.com")
    assert policy.may_sign_in(Identity("someone@outlook.com"))
    assert policy.role(Identity("someone@outlook.com")) == "user"
    assert policy.role(Identity("admin@gmail.com")) == "admin"


def test_a_listed_address_google_does_not_vouch_for_never_becomes_admin():
    policy = AccessPolicy(admins="prof@uni.edu")
    assert policy.role(Identity("prof@uni.edu")) == "user"  # personal account claiming the address
    assert policy.role(Identity("prof@uni.edu", "uni.edu")) == "admin"  # the Workspace account itself


def test_allow_list_restricts_sign_in():
    policy = AccessPolicy(allowed="friend@gmail.com,@uni.edu")
    assert policy.may_sign_in(Identity("friend@gmail.com"))
    assert policy.may_sign_in(Identity("student@uni.edu", "uni.edu"))
    assert not policy.may_sign_in(Identity("stranger@gmail.com"))
    assert not policy.may_sign_in(Identity("student@uni.edu"))


def test_only_listed_service_accounts_count_as_service_accounts():
    policy = AccessPolicy(allowed="friend@gmail.com", services=f"{SMOKE},not-a-service-account@gmail.com")
    assert policy.is_service_account(Identity(SMOKE))
    assert policy.may_sign_in(Identity(SMOKE))  # listed service accounts are allowed even with an allow list
    assert not policy.is_service_account(Identity("not-a-service-account@gmail.com"))
    assert not policy.is_service_account(Identity("other@atlas-513600.iam.gserviceaccount.com"))


def test_policy_reads_the_settings():
    settings = Settings(admin_emails="a@gmail.com", allowed_sign_in="@uni.edu", service_sign_in=SMOKE, _env_file=None)
    policy = AccessPolicy.from_settings(settings)
    assert policy.admins == {"a@gmail.com"} and policy.allowed == {"@uni.edu"} and policy.services == {SMOKE}


def test_google_mode_refuses_to_start_without_a_client_id_or_public_origins():
    with pytest.raises(ValueError, match="ATLAS_GOOGLE_CLIENT_ID, ATLAS_PUBLIC_ORIGINS"):
        Settings(auth_mode="google", _env_file=None)
    with pytest.raises(ValueError, match="ATLAS_PUBLIC_ORIGINS"):
        Settings(auth_mode="google", google_client_id="id.apps.googleusercontent.com", _env_file=None)
    Settings(auth_mode="google", google_client_id="id.apps.googleusercontent.com",
             public_origins="https://atlas.example", _env_file=None)
