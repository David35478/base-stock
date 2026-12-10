"""Outbound notifications: one webhook per owner, best-effort.

Called after a proposal is filed or a drift breach is detected so the user does
not have to keep a tab open. A send failure is recorded in the audit log and
never breaks the request that triggered it.
"""

import logging

import httpx
from sqlalchemy.orm import Session

from . import policy
from .models import AuditLog

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 5.0


def notify(db: Session, owner_id: int, event: str, payload: dict) -> bool:
    """POST {event, ...payload} to the owner's webhook. True when delivered."""
    url = policy.webhook(db, owner_id)
    if not url:
        return False
    body = {"event": event, "owner_id": owner_id, **payload}
    try:
        resp = httpx.post(url, json=body, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
    except Exception as e:  # noqa: BLE001 - a webhook must never break the caller
        log.warning("webhook delivery failed for owner %s: %s", owner_id, e)
        db.add(AuditLog(owner_id=owner_id, actor="notify",
                        action="notification.failed",
                        payload={"event": event, "error": str(e)[:200]}))
        db.commit()
        return False
    db.add(AuditLog(owner_id=owner_id, actor="notify", action="notification.sent",
                    payload={"event": event, "status": resp.status_code}))
    db.commit()
    return True
