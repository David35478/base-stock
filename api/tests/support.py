"""Shared test helpers: books are seeded in the database, not through the API.

Manual holdings are retired on the HTTP surface (the chain is the source of
truth), so tests that need a priced book write Holding rows directly.
"""

from app.db import SessionLocal
from app.models import Holding


def seed_holding(owner_id: int, book: str = "cash", quantity: float = 0.0,
                 asset_address: str | None = None, label: str = "test") -> int:
    with SessionLocal() as db:
        row = Holding(owner_id=owner_id, book=book, quantity=quantity,
                      asset_address=asset_address, label=label)
        db.add(row)
        db.commit()
        db.refresh(row)
        return row.id
