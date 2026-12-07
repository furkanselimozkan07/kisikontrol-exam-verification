"""Stream tokens: unguessable, bound to one session, stored only as a hash."""

from __future__ import annotations

import hashlib
import hmac
import secrets

TOKEN_PREFIX = "kk_st_"  # noqa: S105 - a public prefix, not a secret


def new_stream_token() -> str:
    # 192 bits of randomness (NFR-SEC-03 requires >= 128).
    return TOKEN_PREFIX + secrets.token_urlsafe(24)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def api_key_matches(provided: str | None, expected: str) -> bool:
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
