from hashlib import sha256


def affiliate_url_fingerprint(value: str) -> str:
    """Return a non-reversible continuity marker for an affiliate URL."""
    return sha256(value.encode("utf-8")).hexdigest()
