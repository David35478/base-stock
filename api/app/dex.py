"""Signing and sending Base swaps from the user's own agent wallet.

Only the primitives live here: an Ethereum JSON-RPC client, Aerodrome route
discovery for a tokenized stock (the pool's own `stable()` flag is read on
chain, never guessed) and the two calls a swap needs — `approve` then
`swapExactTokensForTokens`. `execution.py` decides which legs to send.

Nothing here holds a key: the account object is passed in from
`agent_wallet.account()` and only signs the transaction it is given.
"""

import json
import logging
import os
import time
from pathlib import Path

import httpx
from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode
from eth_utils import keccak, to_checksum_address

log = logging.getLogger(__name__)

BASE_CHAIN_ID = 8453
BASE_RPC_URL = os.environ.get("BASE_RPC_URL", "https://mainnet.base.org")
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
AERO_ROUTER = "0xcf77a3ba9a5ca399b7c97c74d54e5b1beb874e43"
AERO_FACTORY = "0x420dd381b31aef6683db6b902084cb0ffece40da"

POOLS_PATH = Path(__file__).resolve().parents[2] / "discovery" / "pools.json"

SEL_APPROVE = keccak(text="approve(address,uint256)")[:4]
SEL_ALLOWANCE = keccak(text="allowance(address,address)")[:4]
SEL_STABLE = keccak(text="stable()")[:4]
SEL_TOKEN0 = keccak(text="token0()")[:4]
SEL_TOKEN1 = keccak(text="token1()")[:4]
SEL_SWAP = keccak(
    text="swapExactTokensForTokens(uint256,uint256,"
         "(address,address,bool,address)[],address,uint256)")[:4]

ROUTE_TYPE = "(address,address,bool,address)[]"


class DexError(RuntimeError):
    pass


class BaseRpc:
    """Minimal JSON-RPC over HTTP; one request per call, no retries on writes."""

    def __init__(self, url: str = "", timeout: float = 30.0):
        self.url = url or BASE_RPC_URL
        self.timeout = timeout

    def call(self, method: str, params: list) -> object:
        try:
            r = httpx.post(self.url, json={"jsonrpc": "2.0", "id": 1,
                                           "method": method, "params": params},
                           timeout=self.timeout)
            body = r.json()
        except Exception as e:  # noqa: BLE001 - network or bad JSON
            raise DexError(f"Base RPC unreachable ({self.url}): {e}")
        if "error" in body:
            err = body["error"]
            raise DexError(err.get("message", str(err))
                           if isinstance(err, dict) else str(err))
        return body.get("result")

    def eth_call(self, to: str, data: bytes) -> bytes:
        result = self.call("eth_call", [{"to": to, "data": "0x" + data.hex()},
                                        "latest"])
        return bytes.fromhex((result or "0x")[2:])

    def receipt(self, tx_hash: str, timeout: float = 120.0,
                poll: float = 2.0) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rec = self.call("eth_getTransactionReceipt", [tx_hash])
            if rec:
                return rec
            time.sleep(poll)
        raise DexError(f"timed out waiting for {tx_hash} on Base")


def _pools_for(token: str) -> list[dict]:
    """Aerodrome pools for one token from the discovery snapshot."""
    token = token.lower()
    try:
        rows = json.loads(POOLS_PATH.read_text())
    except Exception as e:  # noqa: BLE001
        raise DexError(f"cannot read pool discovery data: {e}")
    out = []
    for row in rows:
        if (row.get("address") or "").lower() != token:
            continue
        for p in row.get("pools", []):
            if p.get("dex") in ("aero", "aerodrome") and len(p.get("pool", "")) == 42:
                out.append(p)
    return sorted(out, key=lambda p: float(p.get("liq_usd") or 0), reverse=True)


def route_for(token: str, rpc: BaseRpc) -> dict:
    """USDC -> token route on its deepest Aerodrome pool.

    The pool's `stable()` flag and both token addresses come from the chain so
    the router builds the same pool it is priced from.
    """
    token = token.lower()
    if token == USDC:
        raise DexError("USDC is the quote asset; there is nothing to swap")
    pools = _pools_for(token)
    if not pools:
        raise DexError(f"no Aerodrome pool on Base for {token}; "
                       "refusing to invent a route")
    errors = []
    for p in pools:
        pool = to_checksum_address(p["pool"])
        try:
            token0 = "0x" + rpc.eth_call(pool, SEL_TOKEN0)[-20:].hex()
            token1 = "0x" + rpc.eth_call(pool, SEL_TOKEN1)[-20:].hex()
            stable = bool(abi_decode(["bool"], rpc.eth_call(pool, SEL_STABLE))[0])
        except DexError as e:
            errors.append(f"{pool}: {e}")
            continue
        pair = {token0.lower(), token1.lower()}
        if pair != {token, USDC}:
            errors.append(f"{pool}: holds {token0}/{token1}, not USDC/{token}")
            continue
        return {"from": USDC, "to": token, "stable": stable,
                "factory": AERO_FACTORY, "pool": pool.lower(),
                "liquidity_usd": p.get("liq_usd")}
    raise DexError(f"no usable Aerodrome pool for {token}: " + "; ".join(errors[:3]))


def approve_data(spender: str, amount: int) -> bytes:
    return SEL_APPROVE + abi_encode(["address", "uint256"],
                                    [to_checksum_address(spender), amount])


def swap_data(route: dict, amount_in: int, min_out: int, to: str,
              deadline: int) -> bytes:
    hop = (to_checksum_address(route["from"]), to_checksum_address(route["to"]),
           bool(route["stable"]), to_checksum_address(route["factory"]))
    return SEL_SWAP + abi_encode(
        ["uint256", "uint256", ROUTE_TYPE, "address", "uint256"],
        [amount_in, min_out, [hop], to_checksum_address(to), deadline])


def allowance(rpc: BaseRpc, token: str, owner: str, spender: str) -> int:
    data = SEL_ALLOWANCE + abi_encode(["address", "address"],
                                      [to_checksum_address(owner),
                                       to_checksum_address(spender)])
    raw = rpc.eth_call(to_checksum_address(token), data)
    if len(raw) < 32:
        return 0
    return int.from_bytes(raw[:32], "big")


def send(rpc: BaseRpc, account, to: str, data: bytes, gas_slack: float = 1.25) -> str:
    """Sign and broadcast one transaction, returning its hash."""
    frm = account.address
    to = to_checksum_address(to)
    nonce = int(rpc.call("eth_getTransactionCount", [frm, "pending"]), 16)
    gas_price = int(rpc.call("eth_gasPrice", []), 16)
    estimate = int(rpc.call("eth_estimateGas", [{
        "from": frm, "to": to, "data": "0x" + data.hex()}]), 16)
    tx = {
        "to": to,
        "data": "0x" + data.hex(),
        "value": 0,
        "nonce": nonce,
        "gas": int(estimate * gas_slack),
        "gasPrice": gas_price,
        "chainId": BASE_CHAIN_ID,
    }
    signed = account.sign_transaction(tx)
    raw = getattr(signed, "raw_transaction", None) or signed.rawTransaction
    tx_hash = rpc.call("eth_sendRawTransaction",
                       ["0x" + bytes(raw).hex()])
    if not tx_hash:
        raise DexError("the node returned no transaction hash")
    return tx_hash


def confirm(rpc: BaseRpc, tx_hash: str, what: str) -> dict:
    rec = rpc.receipt(tx_hash)
    if int(rec.get("status", "0x0"), 16) != 1:
        raise DexError(f"{what} reverted on chain ({tx_hash})")
    return rec


def ensure_allowance(rpc: BaseRpc, account, token: str, spender: str,
                     amount: int) -> str | None:
    """Approve exactly `amount` when the current allowance is short."""
    current = allowance(rpc, token, account.address, spender)
    if current >= amount:
        return None
    tx = send(rpc, account, to_checksum_address(token),
              approve_data(spender, amount))
    confirm(rpc, tx, f"approve {token}")
    log.info("approved %s for %s: %s", token, spender, tx)
    return tx


def swap(rpc: BaseRpc, account, token_in: str, token_out: str,
         amount_in: int, min_out: int) -> str:
    route = route_for(token_out, rpc)
    if token_in.lower() != route["from"]:
        raise DexError(f"only USDC legs are routed (asked {token_in} -> {token_out})")
    ensure_allowance(rpc, account, token_in, AERO_ROUTER, amount_in)
    deadline = int(time.time()) + 600
    tx = send(rpc, account, to_checksum_address(AERO_ROUTER),
              swap_data(route, amount_in, min_out, account.address, deadline))
    confirm(rpc, tx, f"swap {amount_in} of {token_in} -> {token_out}")
    return tx
