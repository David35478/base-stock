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

# Remote MCP (mounted at /mcp). No token = endpoint stays disabled.
# Optional comma-separated Host allowlist; when set, DNS-rebinding protection
# is enforced against it. When unset, the bearer token is the only gate.
MCP_ALLOWED_HOSTS = os.environ.get("MCP_ALLOWED_HOSTS", "")

# Refuse to size a trade on a reference price older than this many minutes
# unless the caller explicitly opts in (allow_stale). The shipped discovery
# snapshot is refreshed by redeploying; set 0 to disable the guard.
MAX_PRICE_AGE_MINUTES = float(os.environ.get("MAX_PRICE_AGE_MINUTES", "1440"))
# Slippage tolerance carried into every prepared swap leg (min_out), in bps.
SLIPPAGE_BPS = float(os.environ.get("SLIPPAGE_BPS", "50"))
# How often the service itself checks due DCA schedules (seconds). The first
# pass waits a short delay so startup is not blocked by a slow price lookup.
STANDING_ORDERS_INTERVAL_SECONDS = float(
    os.environ.get("STANDING_ORDERS_INTERVAL_SECONDS", "300")
)
