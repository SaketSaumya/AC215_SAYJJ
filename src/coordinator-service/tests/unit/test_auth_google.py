"""Google ID-token verification (auth/google.py) with real signatures.

The test plays Google: it makes an RSA key and certificate, signs tokens with it, and serves the certificate where
google-auth fetches Google's keys, through an httpx mock transport. So signature, issuer, audience and expiry are
checked by the real library, without the network.
"""

import datetime as dt
import json
import time

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from google.auth import crypt, jwt

from atlas_coordinator.auth.google import (
    CachingRequest,
    GoogleClaims,
    GoogleVerifier,
    InvalidToken,
    SignInUnavailable,
)

CLIENT_ID = "atlas-test.apps.googleusercontent.com"
KEY_ID = "test-key"


@pytest.fixture(scope="module")
def google_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    private_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption())
    return crypt.RSASigner.from_string(private_pem, key_id=KEY_ID), cert.public_bytes(serialization.Encoding.PEM)


def sign(signer, **overrides) -> str:
    now = int(time.time())
    payload = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": "1234567890",
               "email": "someone@gmail.com", "email_verified": True, "iat": now, "exp": now + 3600,
               "nonce": "n-1", "name": "Some One", **overrides}
    return jwt.encode(signer, payload).decode()


class KeyServer:
    """Serves the certificate like Google's key endpoint, counting fetches."""

    def __init__(self, cert_pem: bytes, status: int = 200, fail: bool = False) -> None:
        self.cert_pem, self.status, self.fail, self.fetches = cert_pem, status, fail, 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.fetches += 1
        if self.fail:
            raise httpx.ConnectError("no route to host", request=request)
        return httpx.Response(self.status, json={KEY_ID: self.cert_pem.decode()},
                              headers={"Cache-Control": "public, max-age=3600"})


def verifier_for(server: KeyServer) -> GoogleVerifier:
    return GoogleVerifier(CLIENT_ID, request=CachingRequest(httpx.Client(transport=httpx.MockTransport(server))))


async def test_a_valid_token_gives_its_claims_and_the_keys_are_fetched_once(google_key):
    signer, cert = google_key
    server = KeyServer(cert)
    verifier = verifier_for(server)
    claims = await verifier.verify(sign(signer, hd="uni.edu", email="prof@uni.edu"))
    assert claims == GoogleClaims(subject="1234567890", email="prof@uni.edu", email_verified=True,
                                  hosted_domain="uni.edu", name="Some One", nonce="n-1")
    await verifier.verify(sign(signer))
    assert server.fetches == 1  # cached for the response's max-age


@pytest.mark.parametrize("overrides", [
    {"aud": "someone-elses-app.apps.googleusercontent.com"},  # issued for another app
    {"iss": "https://evil.example"},  # not Google
    {"exp": int(time.time()) - 600, "iat": int(time.time()) - 4200},  # expired, beyond the allowed clock skew
])
async def test_tokens_for_another_app_from_another_issuer_or_expired_are_refused(google_key, overrides):
    signer, cert = google_key
    with pytest.raises(InvalidToken):
        await verifier_for(KeyServer(cert)).verify(sign(signer, **overrides))


async def test_a_token_signed_by_another_key_is_refused(google_key):
    _, cert = google_key
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = other.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption())
    forged = sign(crypt.RSASigner.from_string(pem, key_id=KEY_ID))
    with pytest.raises(InvalidToken):
        await verifier_for(KeyServer(cert)).verify(forged)


async def test_garbage_is_an_invalid_token(google_key):
    _, cert = google_key
    with pytest.raises(InvalidToken):
        await verifier_for(KeyServer(cert)).verify("not-a-jwt")


@pytest.mark.parametrize("server_kwargs", [{"fail": True}, {"status": 500}])
async def test_unreachable_keys_mean_sign_in_is_unavailable(google_key, server_kwargs):
    signer, cert = google_key
    with pytest.raises(SignInUnavailable):
        await verifier_for(KeyServer(cert, **server_kwargs)).verify(sign(signer))


def test_claims_accept_email_verified_as_a_string_and_need_a_subject_and_email():
    assert GoogleClaims.from_payload({"sub": "1", "email": "a@gmail.com", "email_verified": "true"}).email_verified
    assert not GoogleClaims.from_payload({"sub": "1", "email": "a@gmail.com"}).email_verified
    with pytest.raises(InvalidToken):
        GoogleClaims.from_payload({"email": "a@gmail.com"})


def test_the_cache_expires_with_max_age():
    calls = []

    def handler(request):
        calls.append(request.url)
        return httpx.Response(200, content=json.dumps({}).encode(), headers={"Cache-Control": "max-age=60"})

    now = [0.0]
    request = CachingRequest(httpx.Client(transport=httpx.MockTransport(handler)), clock=lambda: now[0])
    request("https://keys.example")
    request("https://keys.example")
    now[0] = 61
    request("https://keys.example")
    assert len(calls) == 2


def test_a_verifier_needs_a_client_id():
    with pytest.raises(ValueError):
        GoogleVerifier("")
