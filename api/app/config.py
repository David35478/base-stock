import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg2://ubuntu:ubuntu@localhost:5432/afterhours"
)
# Hosts hand out plain postgresql:// URLs; pin the installed driver (psycopg2).
if DATABASE_URL.startswith(("postgresql://", "postgres://")):
    DATABASE_URL = DATABASE_URL.replace(
        "postgresql://", "postgresql+psycopg2://", 1
    ).replace("postgres://", "postgresql+psycopg2://", 1)
COINBASE_API_BASE = "https://api.coinbase.com/v1"
COINBASE_API_KEY = os.environ.get("COINBASE_API_KEY")
ASSETS_STALE_SECONDS = 15 * 60
DISCOVERY_DIR = os.environ.get("DISCOVERY_DIR") or os.path.join(
    os.path.dirname(__file__), "..", "..", "discovery"
)
SNAPSHOT_PATH = os.path.join(DISCOVERY_DIR, "tokens.json")
UNIVERSE_PATH = os.path.join(DISCOVERY_DIR, "universe-data.json")
