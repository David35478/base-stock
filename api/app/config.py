import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg2://ubuntu:ubuntu@localhost:5432/afterhours"
)
COINBASE_API_BASE = "https://api.coinbase.com/v1"
COINBASE_API_KEY = os.environ.get("COINBASE_API_KEY")
ASSETS_STALE_SECONDS = 15 * 60
SNAPSHOT_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "discovery", "tokens.json"
)
UNIVERSE_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "discovery", "universe-data.json"
)
