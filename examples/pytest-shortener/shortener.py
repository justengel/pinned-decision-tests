"""Tiny textbook URL shortener: fixed-length opaque codes."""

from __future__ import annotations

import hashlib

CODE_LEN = 7


def code_for(url: str, length: int = CODE_LEN) -> str:
    if not url.startswith(("http://", "https://")):
        raise ValueError("url must be http(s)")
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return digest[:length]
