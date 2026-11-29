"""Per-user API keys: one key = one isolated portfolio book.

Research (market data, agent runs, CIO decisions) is shared by everyone.
Anything that reads or changes a portfolio, a proposal or a tracked wallet is
scoped to the key that owns it, so many people can use one deployment without
seeing or touching each other's book.

Owners are plain integers:

* ``id > 0``  a row in ``api_keys``, created by ``POST /api/keys`` or the MCP
  ``register_key`` tool;
* ``0``       the legacy shared demo book (no key, e.g. local REST use);
* ``-1``      an anonymous MCP caller: public research tools only.
"""

import hashlib
import secrets
import time
from contextvars import ContextVar
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from .models import ApiKey

ANONYMOUS = -1
LEGACY_DEMO = 0
KEY_NAMESPACE = "bsk_"

current_owner: ContextVar[int] = ContextVar("current_owner", default=LEGACY_DEMO)
current_key: ContextVar[str] = ContextVar("current_key", default="")
current_client_ip: ContextVar[str] = ContextVar("current_client_ip", default="")


def owner() -> int:
    """The owner for the request in flight."""
    return current_owner.get()


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.strip().encode()).hexdigest()


def create_key(db: Session, label: str = "") -> tuple[str, ApiKey]:
    """Mint a new personal key. The raw key is returned once and never stored."""
    raw = KEY_NAMESPACE + secrets.token_urlsafe(32)
    row = ApiKey(key_hash=hash_key(raw), prefix=raw[:12],
                 label=(label or "").strip()[:64])
    db.add(row)
    db.commit()
    db.refresh(row)
    return raw, row


def resolve(db: Session, raw: str) -> ApiKey | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    row = (
        db.query(ApiKey)
        .filter(ApiKey.key_hash == hash_key(raw), ApiKey.revoked.is_(False))
        .one_or_none()
    )
    if row is None:
        return None
    now = datetime.now(timezone.utc)
    last = row.last_used_at
    if last is None or (now - last.replace(tzinfo=timezone.utc)).total_seconds() > 300:
        row.last_used_at = now
        db.commit()
    return row


_buckets: dict[str, list[float]] = {}


def rate_limited(bucket: str, limit: int, window_seconds: float) -> bool:
    """In-process fixed-window limiter for the few anonymous entry points."""
    now = time.monotonic()
    hits = [t for t in _buckets.get(bucket, ()) if now - t < window_seconds]
    if len(hits) >= limit:
        _buckets[bucket] = hits
        return True
    hits.append(now)
    _buckets[bucket] = hits
    return False


def reset_rate_limits() -> None:
    _buckets.clear()
