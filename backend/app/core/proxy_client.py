"""Verify client identity asserted by the Vercel server-side proxy."""

import hmac
import os
import re
from time import time

from starlette.requests import Request

_HEADER = "x-careerhub-proxy-client"
_PROOF = re.compile(r"([0-9]{10}):([0-9a-f]{64}):([0-9a-f]{64})")
_MAX_CLOCK_SKEW = 60
_secret = os.getenv("CAREER_HUB_PROXY_KEY", "")
_key = bytes.fromhex(_secret) if re.fullmatch(r"[0-9a-f]{64}", _secret) else b""


def trusted_proxy_client(request: Request) -> str | None:
    if not _key:
        return None

    match = _PROOF.fullmatch(request.headers.get(_HEADER, ""))
    if not match:
        return None
    timestamp, client, signature = match.groups()
    if abs(int(time()) - int(timestamp)) > _MAX_CLOCK_SKEW:
        return None

    payload = "\n".join(("rate-limit-proof", timestamp, client, request.method, request.url.path))
    expected = hmac.digest(_key, payload.encode(), "sha256").hex()
    return f"vercel:{client}" if hmac.compare_digest(signature, expected) else None
