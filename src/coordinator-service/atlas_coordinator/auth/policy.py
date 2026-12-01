"""Who may sign in and who is an administrator.

Both come from configuration and are checked on every request, so removing an address takes effect at once.

An email only matches a list entry when Google is authoritative for it (Google's ID-token guidance):
- a Gmail address;
- a Google Workspace account, which Google marks with the `hd` (hosted domain) claim;
- a service account, whose address Google issues.

Any other address was verified by Google once, when the account was created, but may since belong to someone else, so
it never matches an entry. `@domain` entries match the `hd` claim, never the end of the email.
"""

from dataclasses import dataclass

from atlas_coordinator.config import Settings

SERVICE_ACCOUNT_SUFFIX = ".iam.gserviceaccount.com"


def parse_list(raw: str) -> frozenset[str]:
    """Comma-separated, case-insensitive entries."""
    return frozenset(entry.strip().lower() for entry in raw.split(",") if entry.strip())


@dataclass(frozen=True)
class Identity:
    email: str
    hosted_domain: str | None = None  # the token's `hd`: set only for Google Workspace accounts

    @property
    def normalized_email(self) -> str:
        return self.email.strip().lower()

    @property
    def domain(self) -> str:
        return (self.hosted_domain or "").strip().lower()


def authoritative(identity: Identity) -> bool:
    email = identity.normalized_email
    return email.endswith("@gmail.com") or email.endswith(SERVICE_ACCOUNT_SUFFIX) or bool(identity.domain)


def matches(identity: Identity, entries: frozenset[str]) -> bool:
    if not authoritative(identity):
        return False
    if identity.normalized_email in entries:
        return True
    return bool(identity.domain) and f"@{identity.domain}" in entries


class AccessPolicy:
    def __init__(self, allowed: str = "", admins: str = "", services: str = "") -> None:
        self.allowed = parse_list(allowed)
        self.admins = parse_list(admins)
        self.services = frozenset(e for e in parse_list(services) if e.endswith(SERVICE_ACCOUNT_SUFFIX))

    @classmethod
    def from_settings(cls, settings: Settings) -> "AccessPolicy":
        return cls(settings.allowed_sign_in, settings.admin_emails, settings.service_sign_in)

    def is_service_account(self, identity: Identity) -> bool:
        """A service account listed in ATLAS_SERVICE_SIGN_IN (signs in without a nonce)."""
        return identity.normalized_email in self.services

    def may_sign_in(self, identity: Identity) -> bool:
        if self.is_service_account(identity):
            return True
        return not self.allowed or matches(identity, self.allowed)

    def is_admin(self, identity: Identity) -> bool:
        return matches(identity, self.admins)

    def role(self, identity: Identity) -> str:
        return "admin" if self.is_admin(identity) else "user"
