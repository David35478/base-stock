import logging

import httpx

from ..config import COINBASE_API_BASE, COINBASE_API_KEY
from .base import AssetRecord

logger = logging.getLogger(__name__)


class CoinbaseProvider:
    name = "coinbase_api"

    def __init__(self, base_url: str = COINBASE_API_BASE, api_key: str | None = COINBASE_API_KEY):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def _headers(self) -> dict:
        if not self.api_key:
            return {}
        # Key material never leaves the server process.
        return {"Authorization": f"Bearer {self.api_key}"}

    def fetch_assets(self) -> list[AssetRecord]:
        records: list[AssetRecord] = []
        page_token: str | None = None
        with httpx.Client(timeout=30, headers=self._headers()) as client:
            while True:
                params = {"page_size": 500}
                if page_token:
                    # The API ignores `next_page_token=`; the cursor param is `page_token`.
                    params["page_token"] = page_token
                resp = client.get(f"{self.base_url}/tokenized-stocks", params=params)
                resp.raise_for_status()
                body = resp.json()
                for item in body.get("tokens", []):
                    addr = item.get("contract_address")
                    if not addr:
                        continue
                    records.append(
                        AssetRecord(
                            contract_address=addr,
                            symbol=item.get("symbol", ""),
                            name=item.get("name", ""),
                            decimals=int(item.get("decimals", 8)),
                            icon_url=item.get("icon_url"),
                            isin=item.get("isin"),
                            description=item.get("description"),
                            total_supply=item.get("total_supply"),
                            raw=item,
                        )
                    )
                page_token = body.get("next_page_token")
                if not page_token:
                    break
        logger.info("coinbase provider: %d assets", len(records))
        return records
