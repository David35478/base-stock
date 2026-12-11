"""Per-user agent wallet: a separate hot wallet the manager signs with.

The user brings their own agent wallet — funded for trading and kept apart from
their main wallet — and registers its private key once. The key is stored as an
eth-account keystore (scrypt) and never returned by any endpoint. With it
registered, proposals execute on their own: the manager signs each swap and
sends it to Base, so no per-trade signature in a wallet app is needed.

Removing it (DELETE /api/agent-wallet) drops the key; funds stay put.
"""

import hashlib
import json
import os

from eth_account import Account
from sqlalchemy.orm import Session

from .config import DATABASE_URL
from .models import AgentWallet, AuditLog, WalletAccount, utcnow


class WalletKeyError(RuntimeError):
    pass


def _password() -> str:
    """Keystore password: AGENT_WALLET_SECRET, else a value derived from the
    database URL (already a deployment secret). Changing either makes stored
    keys undecryptable, which fails loudly instead of silently."""
    secret = os.environ.get("AGENT_WALLET_SECRET", "").strip()
    if secret:
        return secret
    return hashlib.sha256(("agent-wallet:" + DATABASE_URL).encode()).hexdigest()


def normalize_private_key(raw: str) -> str:
    key = (raw or "").strip()
    if key.lower().startswith("0x"):
        key = key[2:]
    if len(key) != 64:
        raise WalletKeyError(
            "agent wallet key must be 32 bytes of hex (64 characters)")
    try:
        int(key, 16)
    except ValueError:
        raise WalletKeyError("agent wallet key must be hex")
    return "0x" + key.lower()


def get(db: Session, owner_id: int) -> AgentWallet | None:
    return db.query(AgentWallet).filter_by(owner_id=owner_id).one_or_none()


def public(row: AgentWallet | None) -> dict:
    if row is None:
        return {"registered": False, "address": None, "enabled": False}
    return {
        "registered": True,
        "address": row.address,
        "enabled": bool(row.enabled),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
        "note": ("the manager signs swaps from this wallet; it is separate from "
                 "the main wallet you track"),
    }


def register(db: Session, owner_id: int, private_key: str,
             enabled: bool = True) -> dict:
    key = normalize_private_key(private_key)
    try:
        acct = Account.from_key(key)
    except Exception as e:  # noqa: BLE001 - any parse failure is a bad key
        raise WalletKeyError(f"not a valid private key: {e}")
    keystore = json.dumps(Account.encrypt(key, _password()))
    address = acct.address.lower()

    row = get(db, owner_id)
    if row is None:
        row = AgentWallet(owner_id=owner_id, address=address, keystore=keystore)
        db.add(row)
    row.address = address
    row.keystore = keystore
    row.enabled = bool(enabled)

    # The book now trades this account: point the tracked wallet at it and mark
    # it verified, since possession of the key proves the address.
    tracked = db.query(WalletAccount).filter_by(owner_id=owner_id).one_or_none()
    if tracked is None:
        tracked = WalletAccount(owner_id=owner_id, address=address, verified=True)
        db.add(tracked)
    else:
        tracked.address = address
        tracked.verified = True

    db.add(AuditLog(owner_id=owner_id, actor="user",
                    action="agent_wallet.registered",
                    payload={"address": address, "enabled": bool(enabled)}))
    db.commit()
    db.refresh(row)
    return public(row)


def set_enabled(db: Session, owner_id: int, enabled: bool) -> dict:
    row = get(db, owner_id)
    if row is None:
        raise WalletKeyError("no agent wallet registered")
    row.enabled = bool(enabled)
    db.add(AuditLog(owner_id=owner_id, actor="user",
                    action="agent_wallet.enabled" if enabled
                    else "agent_wallet.disabled",
                    payload={"address": row.address}))
    db.commit()
    return public(row)


def remove(db: Session, owner_id: int) -> dict:
    row = get(db, owner_id)
    if row is None:
        return public(None)
    address = row.address
    db.delete(row)
    db.add(AuditLog(owner_id=owner_id, actor="user",
                    action="agent_wallet.removed", payload={"address": address}))
    db.commit()
    return {**public(None), "removed": address}


def enabled_for(db: Session, owner_id: int) -> AgentWallet | None:
    """The agent wallet to execute with, or None when automatic execution is off."""
    row = get(db, owner_id)
    return row if row is not None and row.enabled else None


def account(db: Session, owner_id: int):
    row = get(db, owner_id)
    if row is None:
        raise WalletKeyError("no agent wallet registered")
    try:
        key = Account.decrypt(json.loads(row.keystore), _password())
        return Account.from_key(key)
    except Exception:  # noqa: BLE001
        raise WalletKeyError(
            "the stored agent wallet key cannot be decrypted; the encryption "
            "secret changed — register the key again")


def mark_used(db: Session, owner_id: int) -> None:
    row = get(db, owner_id)
    if row is not None:
        row.last_used_at = utcnow()
        db.commit()
