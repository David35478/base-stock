"""Read-only Base wallet integration.

The manager never holds keys and never signs transactions: it only reads
public on-chain balances via eth_call `balanceOf` on a Base RPC, stores them
as holdings labeled `wallet`, and drives proposals from them. Execution
stays with the user's wallet (out of MVP scope).
"""

import logging
import os
from datetime import datetime, timezone

import httpx
from eth_account import Account
from eth_account.messages import encode_defunct
from sqlalchemy import delete
from sqlalchemy.orm import Session

from .auth import owner as current_owner
from .models import Asset, AuditLog, Holding, WalletAccount

log = logging.getLogger(__name__)

BASE_RPC_URL = os.environ.get("BASE_RPC_URL", "https://mainnet.base.org")
BASE_CHAIN_ID = 8453
# Official Base USDC (circle.com/en/usdc-multichain/base). Cash leg of the book.
USDC_BASE = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
USDC_DECIMALS = 6
BALANCE_OF_SELECTOR = "0x70a08231"
WALLET_LABEL = "wallet"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def verify_signature(message: str, signature: str) -> str | None:
    """Recover the EIP-191 signer address, or None if the signature is invalid."""
    try:
        recovered = Account.recover_message(encode_defunct(text=message), signature=signature)
        return recovered.lower()
    except Exception:
        return None


def read_balances(address: str, tokens: dict[str, int], rpc_url: str = BASE_RPC_URL) -> dict[str, float]:
    """eth_call balanceOf for each token. Returns {token_address_lower: human quantity}.

    RPC failures raise; the caller decides how to surface them (never invents zeros).
    """
    address = address.lower()
    balances: dict[str, float] = {}
    with httpx.Client(timeout=15) as client:
        for token, decimals in tokens.items():
            data = BALANCE_OF_SELECTOR + address.removeprefix("0x").rjust(64, "0")
            res = client.post(rpc_url, json={
                "jsonrpc": "2.0", "id": 1, "method": "eth_call",
                "params": [{"to": token, "data": data}, "latest"],
            })
            res.raise_for_status()
            payload = res.json()
            if "error" in payload:
                raise RuntimeError(f"RPC error for {token}: {payload['error']}")
            raw = payload.get("result", "0x")
            if raw in ("0x", None):
                raw = "0x0"
            balances[token] = int(raw, 16) / (10 ** decimals)
    return balances


def sync_wallet_holdings(db: Session, address: str, owner_id: int | None = None) -> dict:
    """Replace this owner's `wallet`-labeled holdings with live on-chain balances."""
    owner_id = current_owner() if owner_id is None else owner_id
    wallet = db.query(WalletAccount).filter_by(
        address=address.lower(), owner_id=owner_id).one_or_none()
    if wallet is None:
        wallet = WalletAccount(address=address.lower(), verified=False, owner_id=owner_id)
        db.add(wallet)
        db.flush()

    assets = db.query(Asset).all()
    tokens = {a.contract_address.lower(): a.decimals for a in assets}
    tokens[USDC_BASE] = USDC_DECIMALS

    balances = read_balances(address, tokens)

    db.execute(delete(Holding).where(Holding.label == WALLET_LABEL,
                                     Holding.owner_id == owner_id))
    created = []
    for asset in assets:
        qty = balances.get(asset.contract_address.lower(), 0.0)
        if qty > 0:
            created.append(Holding(book="strategic", asset_address=asset.contract_address,
                                   quantity=qty, label=WALLET_LABEL, owner_id=owner_id))
    usdc_qty = balances.get(USDC_BASE, 0.0)
    if usdc_qty > 0:
        created.append(Holding(book="cash", asset_address=None, quantity=usdc_qty,
                               label=WALLET_LABEL, owner_id=owner_id))
    db.add_all(created)
    wallet.last_sync_at = utcnow()
    db.add(AuditLog(owner_id=owner_id, actor="wallet", action="wallet.sync", payload={
        "address": address.lower(), "positions": len(created),
        "chain": f"base:{BASE_CHAIN_ID}", "rpc": BASE_RPC_URL,
    }))
    db.commit()
    return {"address": address.lower(), "positions": len(created),
            "assets": [h.asset_address for h in created]}


def connect_wallet(db: Session, address: str, message: str | None, signature: str | None,
                   owner_id: int | None = None) -> WalletAccount:
    """Register a wallet to track. Ownership is proven with an EIP-191 signature
    when provided; balances are public data, so unverified read-only tracking works too."""
    owner_id = current_owner() if owner_id is None else owner_id
    address = address.lower()
    existing = db.query(WalletAccount).filter_by(
        address=address, owner_id=owner_id).one_or_none()
    wallet = existing or WalletAccount(address=address, owner_id=owner_id)
    wallet.verified = bool(signature and message) and verify_signature(
        message, signature) == address
    db.add(wallet)
    db.add(AuditLog(owner_id=owner_id, actor="user", action="wallet.connect", payload={
        "address": address, "verified": wallet.verified,
        "mode": "signature" if signature else "unverified_read_only",
    }))
    db.commit()
    db.refresh(wallet)
    return wallet
