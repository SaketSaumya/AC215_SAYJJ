"""Sign-in with Google (ATLAS_AUTH_MODE=google).

- google.py: verifies Google ID tokens (signature, issuer, audience, expiry) with Google's library.
- policy.py: who may sign in and who is an administrator, from configuration, decided on every request.
- sessions.py: session and nonce tokens and their cookies; only a token's SHA-256 is stored.
- origin.py: refuses state-changing requests from other sites.
- ratelimit.py: limits sign-in attempts per client.
- service.py: the sign-in, session lookup and sign-out steps the API routes and `current_user` call.

In development mode (the default) none of this is used and the X-Dev-User / X-Dev-Role headers apply (api/deps.py).
"""
