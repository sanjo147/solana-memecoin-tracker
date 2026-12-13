"""Settings for the hourly Solana memecoin analysis agent and its website."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "snapshots.db"

# --- Claude ---------------------------------------------------------------
MODEL = "claude-opus-5-5"
EFFORT = "high"            # low | medium | high | xhigh | max  (lower = cheaper)
MAX_TOKENS = 16000
MAX_AGENT_ITERATIONS = 30  # cap on tool-call rounds per run

# --- Candidate selection --------------------------------------------------
MIN_LIQUIDITY_USD = 10_000
MIN_VOLUME_24H_USD = 50_000
MAX_CANDIDATES = 30        # tokens analysed each run

# Base tokens that are not memecoins (stables, SOL, LSTs, majors, wrapped assets).
EXCLUDED_MINTS = {
    "So11111111111111111111111111111111111111112",   # wSOL
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",  # USDT
    "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN",   # JUP
    "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL",   # JTO
    "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R",  # RAY
    "mSoLzYCxHdYgdzU16g5QSh3i5K3z3KZK7ytfqcJm7So",   # mSOL
    "J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn",  # jitoSOL
    "bSo13r4TkiE4KumL71LsHTPpL2euBYLFx6h9HP3piy1",   # bSOL
    "7vfCXTUXx5WJV5JADk17DUJ4ksgau7utNKj4b963voxs",  # wETH (Wormhole)
}
EXCLUDED_SYMBOLS = {
    "SOL", "WSOL", "USDC", "USDT", "PYUSD", "USDS", "USDG", "EURC", "JUP", "JTO",
    "RAY", "MSOL", "JITOSOL", "BSOL", "JUPSOL", "INF", "WBTC", "CBBTC", "WETH", "ETH",
    "ZEC", "KMNO", "MPLX", "CASH", "PYTH", "JLP", "W", "ORCA", "DRIFT", "HNT", "RENDER",
    "TNSR", "CLOUD", "MET", "SYRUP", "USD1", "FDUSD", "ZBTC", "XBTC", "LINK",
    "XAUT", "XAUTUSD", "PAXG",
}
# Name fragments that mark tokenized stocks, wrapped/bridged assets, etc. (case-insensitive)
EXCLUDED_NAME_PATTERNS = [
    "securities", "xstock", "tokenized", "wrapped", "bridged", "wormhole", "staked",
    "liquid staking", "stablecoin",
]

# --- Risk checks and website filter ----------------------------------------
RUGCHECK_TOP_N = 30          # tokens (by volume) that get a RugCheck safety lookup each run
HIDE_RISK_LEVELS = {"HIGH", "CRITICAL"}  # hidden from the main list by default (toggle on the site)
MIN_MCAP_USD = 0             # e.g. 100_000 to hide tiny caps from the main list
SNAPSHOT_RETENTION_DAYS = 30 # hourly history kept in data/snapshots.db for comparisons

# --- Website ----------------------------------------------------------------
WEB_PORT = 8765              # http://localhost:8765

# --- Phone site (GitHub Pages copy) ----------------------------------------
GITHUB_REPO = "sanjo147/solana-memecoin-tracker"  # "" = don't send AI briefs to the phone site
BRIEF_BRANCH = "briefs"      # branch that holds the newest AI brief
PAGES_WORKFLOW = "hourly.yml"

HTTP_TIMEOUT = 20
USER_AGENT = "memecoin-tracker/1.0"
