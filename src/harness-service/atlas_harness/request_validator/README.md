# Request Validator

**Owner:** Jiaqing (Remi).

Implement this deterministic harness component here. Use `atlas_contracts` for network payloads and the shared persistence/storage packages where needed. The coordinator invokes operations through the harness internal API. Persist operation state with stable identifiers for retries.

There is deliberately no separate manifest-validation component in this scaffold. Its ownership and approved deployment contract remain open issues #3 and #12; do not assume they have been assigned to this component.
