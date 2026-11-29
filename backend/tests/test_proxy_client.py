import pytest
from starlette.requests import Request

from app.core import proxy_client
from app.core.limiter import rate_limit_key

CLIENT = "3dbb8a674291c99850ca08ad272386d6f46c9cd1194aed3eca6a5a1e4530c985"
# Fixed fixture from the corresponding web proxy test.
PROOF = f"1800000000:{CLIENT}:77677f923af0a6299cc0006e65ec6994ce97147ec3b7943001b20e6d67135c8c"


@pytest.fixture(autouse=True)
def configure_verifier(monkeypatch):
    monkeypatch.setattr(proxy_client, "_key", bytes.fromhex("12" * 32))
    monkeypatch.setattr(proxy_client, "time", lambda: 1_800_000_000)


def request_for(proof=None, method="POST", path="/api/v1/auth/login"):
    return Request(
        {
            "type": "http",
            "method": method,
            "path": path,
            "headers": [(b"x-careerhub-proxy-client", proof.encode())] if proof else [],
            "client": ("192.0.2.80", 1234),
        }
    )


def test_vercel_proof_selects_an_opaque_rate_limit_key():
    assert rate_limit_key(request_for(PROOF)) == f"vercel:{CLIENT}"


def test_direct_or_unverified_clients_use_the_existing_rate_limit_key():
    assert rate_limit_key(request_for()) == "192.0.2.80"
    assert rate_limit_key(request_for(PROOF.replace(CLIENT, "a" * 64))) == "192.0.2.80"
    assert rate_limit_key(request_for(PROOF, method="GET")) == "192.0.2.80"
    assert rate_limit_key(request_for(PROOF, path="/api/v1/auth/refresh")) == "192.0.2.80"


def test_expired_proof_cannot_select_a_rate_limit_key(monkeypatch):
    monkeypatch.setattr(proxy_client, "time", lambda: 1_800_000_061)
    assert rate_limit_key(request_for(PROOF)) == "192.0.2.80"
