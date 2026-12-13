"""Public, key-free market data sources for Solana tokens.

- DexScreener   https://docs.dexscreener.com/api/reference
- GeckoTerminal https://www.geckoterminal.com/dex-api   (30 req/min)
- RugCheck      https://api.rugcheck.xyz/swagger/index.html
"""

from __future__ import annotations

import time
from typing import Any

import requests

import config

_session = requests.Session()
_session.headers.update({"Accept": "application/json", "User-Agent": config.USER_AGENT})

DEXSCREENER = "https://api.dexscreener.com"
GECKOTERMINAL = "https://api.geckoterminal.com/api/v2"
RUGCHECK = "https://api.rugcheck.xyz/v1"


def _get(url: str, params: dict | None = None, retries: int = 3) -> Any:
    for attempt in range(retries):
        resp = _session.get(url, params=params, timeout=config.HTTP_TIMEOUT)
        if resp.status_code == 429 and attempt < retries - 1:
            time.sleep(2 * (attempt + 1) * 5)  # GeckoTerminal is 30 req/min
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"Rate limited: {url}")


def _num(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def is_excluded(mint: str, symbol: str | None, name: str | None = None) -> bool:
    if mint in config.EXCLUDED_MINTS or (symbol or "").upper() in config.EXCLUDED_SYMBOLS:
        return True
    lowered = (name or "").lower()
    return any(p in lowered for p in config.EXCLUDED_NAME_PATTERNS)


def launchpad_hint(mint: str) -> str | None:
    """Vanity mint suffixes used by meme launchpads."""
    for suffix, pad in (("pump", "pump.fun"), ("bonk", "letsbonk"), ("BAGS", "bags"), ("moon", "moonshot")):
        if mint.endswith(suffix):
            return pad
    return None


# --- Discovery ------------------------------------------------------------

# Market data from GeckoTerminal pools, used when DexScreener is unreachable. {mint: summary}
GT_METRICS: dict[str, dict] = {}


def _gt_summary(pool: dict, tokens: dict[str, dict]) -> dict:
    a = pool["attributes"]
    mint = pool["relationships"]["base_token"]["data"]["id"].split("_", 1)[1]
    tok = tokens.get(mint, {})
    created = a.get("pool_created_at")
    age = None
    if created:
        from datetime import datetime, timezone

        age = round((datetime.now(timezone.utc) - datetime.fromisoformat(created.replace("Z", "+00:00")))
                    .total_seconds() / 3600, 1)
    tx24 = (a.get("transactions") or {}).get("h24") or {}
    vol = a.get("volume_usd") or {}
    chg = a.get("price_change_percentage") or {}
    return {
        "mint": mint,
        "symbol": tok.get("symbol") or (a.get("name") or "?").split(" / ")[0],
        "name": tok.get("name"),
        "dex": ((pool["relationships"].get("dex") or {}).get("data") or {}).get("id"),
        "pair_address": a.get("address"),
        "price_usd": _num(a.get("base_token_price_usd")),
        "market_cap": _num(a.get("market_cap_usd")) or _num(a.get("fdv_usd")),
        "fdv": _num(a.get("fdv_usd")),
        "liquidity_usd": _num(a.get("reserve_in_usd")),
        "volume_24h": _num(vol.get("h24")),
        "volume_1h": _num(vol.get("h1")),
        "change_1h": _num(chg.get("h1")),
        "change_6h": _num(chg.get("h6")),
        "change_24h": _num(chg.get("h24")),
        "buys_24h": tx24.get("buys"),
        "sells_24h": tx24.get("sells"),
        "pair_age_hours": age,
        "launchpad_hint": launchpad_hint(mint),
        "boosts_active": 0,
        "has_website": None,  # unknown from GeckoTerminal
        "socials": None,
        "url": f"https://www.geckoterminal.com/solana/pools/{a.get('address')}",
        "pair_count": 1,
        "data_source": "geckoterminal",
    }


def _gt_pool_mints(path: str, params: dict | None = None) -> list[str]:
    data = _get(f"{GECKOTERMINAL}{path}", {**(params or {}), "include": "base_token"})
    tokens = {
        t["attributes"]["address"]: t["attributes"]
        for t in data.get("included", []) if t.get("type") == "token"
    }
    mints = []
    for pool in data.get("data", []):
        summary = _gt_summary(pool, tokens)
        mint = summary["mint"]
        mints.append(mint)
        old = GT_METRICS.get(mint)
        if not old or (summary["liquidity_usd"] or 0) > (old["liquidity_usd"] or 0):
            GT_METRICS[mint] = summary
    return mints


def discover_candidate_mints() -> dict[str, set[str]]:
    """Return {mint: {sources...}} from trending / top-volume / boosted lists."""
    found: dict[str, set[str]] = {}

    def add(mints: list[str], source: str) -> None:
        for m in mints:
            found.setdefault(m, set()).add(source)

    sources = [
        ("gt_trending_24h", lambda: _gt_pool_mints("/networks/solana/trending_pools", {"duration": "24h"})),
        ("gt_trending_1h", lambda: _gt_pool_mints("/networks/solana/trending_pools", {"duration": "1h"})),
        ("gt_top_volume", lambda: _gt_pool_mints("/networks/solana/pools", {"sort": "h24_volume_usd_desc"})),
        ("gt_top_volume_p2", lambda: _gt_pool_mints("/networks/solana/pools", {"sort": "h24_volume_usd_desc", "page": 2})),
        ("dex_boosted", lambda: [b["tokenAddress"] for b in _get(f"{DEXSCREENER}/token-boosts/top/v1")
                                 if b.get("chainId") == "solana"]),
        ("dex_new_profiles", lambda: [p["tokenAddress"] for p in _get(f"{DEXSCREENER}/token-profiles/latest/v1")
                                      if p.get("chainId") == "solana"]),
    ]
    for name, fetch in sources:
        try:
            add(fetch(), name)
        except Exception as exc:  # one source failing should not kill the run
            print(f"[warn] source {name} failed: {type(exc).__name__}")
    return found


# --- Per-token market data ------------------------------------------------

def _best_pair(pairs: list[dict]) -> dict | None:
    sol_pairs = [p for p in pairs if p.get("chainId") == "solana"]
    if not sol_pairs:
        return None
    return max(sol_pairs, key=lambda p: _num((p.get("liquidity") or {}).get("usd")) or 0)


def summarize_pair(pair: dict, total_volume_24h: float | None = None) -> dict:
    txns = pair.get("txns") or {}
    vol = pair.get("volume") or {}
    chg = pair.get("priceChange") or {}
    info = pair.get("info") or {}
    created = pair.get("pairCreatedAt")
    age_hours = round((time.time() * 1000 - created) / 3_600_000, 1) if created else None
    return {
        "mint": pair["baseToken"]["address"],
        "symbol": pair["baseToken"].get("symbol"),
        "name": pair["baseToken"].get("name"),
        "dex": pair.get("dexId"),
        "pair_address": pair.get("pairAddress"),
        "price_usd": _num(pair.get("priceUsd")),
        "market_cap": _num(pair.get("marketCap")),
        "fdv": _num(pair.get("fdv")),
        "liquidity_usd": _num((pair.get("liquidity") or {}).get("usd")),
        "volume_24h": total_volume_24h if total_volume_24h is not None else _num(vol.get("h24")),
        "volume_1h": _num(vol.get("h1")),
        "change_1h": _num(chg.get("h1")),
        "change_6h": _num(chg.get("h6")),
        "change_24h": _num(chg.get("h24")),
        "buys_24h": (txns.get("h24") or {}).get("buys"),
        "sells_24h": (txns.get("h24") or {}).get("sells"),
        "pair_age_hours": age_hours,
        "launchpad_hint": launchpad_hint(pair["baseToken"]["address"]),
        "boosts_active": (pair.get("boosts") or {}).get("active", 0),
        "has_website": bool(info.get("websites")),
        "socials": [s.get("type") for s in info.get("socials", [])],
        "url": pair.get("url"),
    }


def fetch_token_metrics(mints: list[str]) -> dict[str, dict]:
    """Batch-fetch DexScreener data (30 mints per call). Returns {mint: summary}.
    Tokens DexScreener can't supply fall back to the GeckoTerminal pool data from discovery."""
    out: dict[str, dict] = {}
    dex_failed = False
    for i in range(0, len(mints), 30):
        chunk = mints[i:i + 30]
        try:
            pairs = _get(f"{DEXSCREENER}/tokens/v1/solana/{','.join(chunk)}")
        except Exception as exc:
            dex_failed = True
            print(f"[warn] dexscreener batch failed: {type(exc).__name__}")
            continue
        by_mint: dict[str, list[dict]] = {}
        for p in pairs:
            by_mint.setdefault(p["baseToken"]["address"], []).append(p)
        for mint, plist in by_mint.items():
            best = _best_pair(plist)
            if best:
                total_vol = sum(_num((p.get("volume") or {}).get("h24")) or 0 for p in plist)
                summary = summarize_pair(best, total_vol)
                summary["pair_count"] = len(plist)
                out[mint] = summary
    missing = [m for m in mints if m not in out and m in GT_METRICS]
    for m in missing:
        out[m] = GT_METRICS[m]
    if dex_failed and missing:
        print(f"  used GeckoTerminal data for {len(missing)} tokens (DexScreener unreachable)")
    return out


def token_detail(mint: str) -> dict:
    """All pairs for one token, plus project links."""
    pairs = _get(f"{DEXSCREENER}/token-pairs/v1/solana/{mint}")
    if not pairs:
        return {"mint": mint, "error": "no pairs found on DexScreener"}
    best = _best_pair(pairs) or pairs[0]
    info = best.get("info") or {}
    return {
        "best_pair": summarize_pair(best),
        "all_pairs": [
            {
                "dex": p.get("dexId"),
                "quote": (p.get("quoteToken") or {}).get("symbol"),
                "liquidity_usd": _num((p.get("liquidity") or {}).get("usd")),
                "volume_24h": _num((p.get("volume") or {}).get("h24")),
            }
            for p in pairs[:10]
        ],
        "txns": best.get("txns"),
        "price_change": best.get("priceChange"),
        "websites": [w.get("url") for w in info.get("websites", [])],
        "socials": [{"type": s.get("type"), "url": s.get("url")} for s in info.get("socials", [])],
    }


def rugcheck_report(mint: str) -> dict:
    """Condensed RugCheck safety report."""
    r = _get(f"{RUGCHECK}/tokens/{mint}/report")
    holders = r.get("topHolders") or []
    top10 = sum(h.get("pct") or 0 for h in holders[:10])
    insiders = sum(1 for h in holders if h.get("insider"))
    meta = r.get("tokenMeta") or {}
    networks = r.get("insiderNetworks") or []
    # Share of supply held by top holders that RugCheck tags as insiders. (Summing the
    # insiderNetworks totals is unreliable: one network can report more than the whole supply.)
    insider_pct = round(sum(h.get("pct") or 0 for h in holders if h.get("insider")), 2)
    return {
        "score_normalised": r.get("score_normalised"),  # higher = riskier (0-100)
        "rugged": r.get("rugged"),
        "mint_authority_renounced": r.get("mintAuthority") is None,
        "freeze_authority_renounced": r.get("freezeAuthority") is None,
        "metadata_mutable": meta.get("mutable"),
        "total_holders": r.get("totalHolders"),
        "top10_holders_pct": round(top10, 2),
        "insider_wallets_in_top_holders": insiders,
        "insider_networks": len(networks),
        "insider_wallets": r.get("graphInsidersDetected"),
        "insider_supply_pct": insider_pct,  # % of supply held by top holders tagged as insiders
        "creator_balance": r.get("creatorBalance"),
        "lp_providers": r.get("totalLPProviders"),
        "market_liquidity_usd": r.get("totalMarketLiquidity"),
        "transfer_fee": r.get("transferFee"),
        "launchpad": r.get("launchpad") or r.get("deployPlatform"),
        "risks": [
            {"name": x.get("name"), "level": x.get("level"), "value": x.get("value"),
             "description": x.get("description")}
            for x in r.get("risks") or []
        ],
    }


def new_pools(limit: int = 20) -> list[dict]:
    data = _get(f"{GECKOTERMINAL}/networks/solana/new_pools")
    out = []
    for pool in data.get("data", [])[:limit]:
        a = pool["attributes"]
        out.append({
            "name": a.get("name"),
            "mint": pool["relationships"]["base_token"]["data"]["id"].split("_", 1)[1],
            "created_at": a.get("pool_created_at"),
            "fdv_usd": _num(a.get("fdv_usd")),
            "liquidity_usd": _num(a.get("reserve_in_usd")),
            "volume_24h": _num((a.get("volume_usd") or {}).get("h24")),
            "change_1h": _num((a.get("price_change_percentage") or {}).get("h1")),
        })
    return out


def search(query: str) -> list[dict]:
    data = _get(f"{DEXSCREENER}/latest/dex/search", {"q": query})
    pairs = [p for p in data.get("pairs") or [] if p.get("chainId") == "solana"]
    return [summarize_pair(p) for p in pairs[:10]]
