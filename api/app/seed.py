"""Seed a SIMULATED demo portfolio for one wallet: python -m app.seed 0xWALLET"""

import sys

from sqlalchemy.orm import Session

from .auth import wallet_owner
from .db import Base, SessionLocal, engine
from .models import Asset, AuditLog, Holding
from .providers import SnapshotProvider
from .sync import sync_assets

# Demo holdings — clearly labeled 'demo' in the DB and in every API response.
DEMO: list[tuple[str, str | None, float]] = [
    ("strategic", "NVDAc", 40),
    ("strategic", "GOOGLc", 25),
    ("strategic", "AMZNc", 15),
    ("tactical", "TSLAc", 10),
    ("tactical", "METAc", 60),
    ("cash", None, 25000.0),
]


def main(wallet: str):
    Base.metadata.create_all(engine)
    db: Session = SessionLocal()
    try:
        owner_id = wallet_owner(db, wallet).id
        if db.query(Holding).filter(Holding.owner_id == owner_id).count() == 0:
            if db.query(Asset).count() == 0:
                sync_assets(db)
            syms = {a.symbol: a.contract_address for a in db.query(Asset).all()}
            for book, sym, qty in DEMO:
                addr = syms.get(sym or "")
                if book != "cash" and not addr:
                    print(f"skip {sym}: not in synced assets")
                    continue
                db.add(Holding(owner_id=owner_id, book=book, asset_address=addr,
                               quantity=qty, label="demo"))
            db.add(AuditLog(owner_id=owner_id, actor="system",
                            action="portfolio.seed_demo",
                            payload={"holdings": len(DEMO), "label": "SIMULATED / DEMO"}))
            db.commit()
            print(f"seeded demo portfolio for {wallet}")
        else:
            print("holdings already present; seed skipped")
    finally:
        db.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m app.seed 0xWALLET")
    main(sys.argv[1])
