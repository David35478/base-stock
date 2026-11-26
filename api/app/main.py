import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from . import calc
from .config import UNIVERSE_PATH
from .db import Base, SessionLocal, engine
from .models import Asset, AuditLog, Holding
from .schemas import AssetOut, HoldingIn, HoldingOut, PortfolioOut
from .sync import assets_are_stale, sync_assets

logging.basicConfig(level=logging.INFO)

_fastapi_docs = {
    "title": "Portfolio Manager API",
    "version": "0.1.0",
    "description": (
        "Read-only market data for Coinbase tokenized stocks (B20) on Base, "
        "plus a clearly labeled SIMULATED demo portfolio. Reference prices are "
        "not executable market prices. No trading, no custody, no wallet keys."
    ),
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(**_fastapi_docs, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


def _reference_prices() -> tuple[dict[str, float], str, str]:
    """DEX reference prices from the discovery snapshot (labeled, not executable)."""
    try:
        with open(UNIVERSE_PATH) as f:
            rows = json.load(f)
        prices = {r["address"].lower(): float(r["dex_price"]) for r in rows if "dex_price" in r}
        return prices, "discovery_snapshot", "snapshot"
    except Exception:
        return {}, "unavailable", "unavailable"


@app.get("/health")
def health():
    with SessionLocal():
        pass
    return {"ok": True}


@app.get("/api/assets", response_model=list[AssetOut])
def list_assets(search: str = "", refresh: bool = False):
    with SessionLocal() as db:
        if refresh or assets_are_stale(db):
            sync_assets(db)
        q = db.query(Asset).order_by(Asset.symbol)
        if search:
            q = q.filter(Asset.symbol.ilike(f"%{search}%") | Asset.name.ilike(f"%{search}%"))
        return [AssetOut.model_validate(a, from_attributes=True) for a in q.all()]


@app.get("/api/assets/{address}", response_model=AssetOut)
def get_asset(address: str):
    with SessionLocal() as db:
        a = db.get(Asset, address.lower()) or db.get(Asset, address)
        if not a:
            raise HTTPException(404, "asset not found; sync assets first")
        return AssetOut.model_validate(a, from_attributes=True)


def _positions(db) -> list[tuple[Holding, calc.Position]]:
    prices, source, _ = _reference_prices()
    addresses = [h.asset_address for h in db.query(Holding).all() if h.asset_address]
    assets = {a.contract_address: a for a in db.query(Asset).filter(Asset.contract_address.in_(addresses or [""]))}
    out = []
    for h in db.query(Holding).order_by(Holding.id).all():
        price = None
        sym = None
        fetched = None
        if h.book == "cash":
            price = calc.CASH_USD_PRICE
            sym = "USDC"
            source_h = "static_cash_usd"
        else:
            a = assets.get(h.asset_address)
            sym = a.symbol if a else None
            price = prices.get((h.asset_address or "").lower())
            source_h = source if price is not None else None
        out.append((h, calc.Position(book=h.book, asset_address=h.asset_address, symbol=sym,
                                     quantity=float(h.quantity), reference_price=price,
                                     price_source=source_h, price_fetched_at=fetched)))
    return out


@app.get("/api/portfolio", response_model=PortfolioOut)
def get_portfolio():
    with SessionLocal() as db:
        pairs = _positions(db)
        if not pairs:
            raise HTTPException(404, "portfolio empty; run the seed script")
        try:
            summary = calc.portfolio_summary([p for _, p in pairs])
        except ValueError as e:
            raise HTTPException(503, str(e))
        holdings = [
            HoldingOut(
                id=h.id, book=h.book, asset_address=h.asset_address, symbol=p.symbol,
                quantity=float(h.quantity), label=h.label,
                reference_price=p.reference_price, price_source=p.price_source,
                value_usd=calc.position_value(p),
            )
            for h, p in pairs
        ]
        return PortfolioOut(label="SIMULATED / DEMO", holdings=holdings, **{
            k: summary[k] for k in ("total_value_usd", "unpriced_positions", "allocation_usd", "weights")
        })


@app.post("/api/portfolio/holdings", response_model=HoldingOut, status_code=201)
def add_holding(body: HoldingIn):
    with SessionLocal() as db:
        if body.book != "cash":
            asset = db.get(Asset, body.asset_address or "")
            if not asset:
                raise HTTPException(400, "unknown asset_address; pick one from /api/assets")
        h = Holding(book=body.book, asset_address=body.asset_address if body.book != "cash" else None,
                    quantity=body.quantity, label="demo")
        db.add(h)
        db.add(AuditLog(actor="user", action="holding.create",
                        payload={"book": body.book, "asset": body.asset_address, "quantity": body.quantity}))
        db.commit()
        db.refresh(h)
        pairs = _positions(db)
        _, p = next((hh, pp) for hh, pp in pairs if hh.id == h.id)
        return HoldingOut(id=h.id, book=h.book, asset_address=h.asset_address, symbol=p.symbol,
                          quantity=float(h.quantity), label=h.label, reference_price=p.reference_price,
                          price_source=p.price_source, value_usd=calc.position_value(p))


@app.delete("/api/portfolio/holdings/{holding_id}", status_code=204)
def delete_holding(holding_id: int):
    with SessionLocal() as db:
        h = db.get(Holding, holding_id)
        if not h:
            raise HTTPException(404, "holding not found")
        db.delete(h)
        db.add(AuditLog(actor="user", action="holding.delete", payload={"id": holding_id}))
        db.commit()
