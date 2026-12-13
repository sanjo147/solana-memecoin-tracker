"""Zero-cost mode: no AI, no API key.

Enriches the candidates with RugCheck, applies rule-based risk and momentum checks, and
builds the hourly market report that the website shows (stored in the local database).
"""

from __future__ import annotations

import time

import config
import data_sources as ds

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MED": 2, "LOW": 3}


def _flags(t: dict) -> list[tuple[str, str]]:
    """Return [(severity, message)]. Severity: CRITICAL > HIGH > MED > LOW."""
    out: list[tuple[str, str]] = []
    liq, mcap, vol = t.get("liquidity_usd"), t.get("market_cap") or t.get("fdv"), t.get("volume_24h")
    buys, sells = t.get("buys_24h") or 0, t.get("sells_24h") or 0

    if liq and mcap and liq / mcap < 0.05:
        out.append(("MED", f"thin liquidity ({liq / mcap:.1%} of mcap)"))
    if liq and vol and vol / liq > 100:
        out.append(("MED", f"volume {vol / liq:.0f}x liquidity (possible wash trading)"))
    if sells > buys * 1.2 and sells > 100:
        out.append(("MED", f"sell pressure ({sells:,} sells vs {buys:,} buys)"))
    if (t.get("pair_age_hours") or 9e9) < 24:
        out.append(("LOW", f"new pair ({t['pair_age_hours']:.0f}h old)"))
    if (t.get("change_24h") or 0) <= -50:
        out.append(("MED", f"down {t['change_24h']:.0f}% in 24h"))
    if t.get("has_website") is False and not t.get("socials"):
        out.append(("LOW", "no website or socials"))

    rc = t.get("rugcheck")
    if not rc or rc.get("error"):
        # Unknown safety is not low risk: new tokens often have no RugCheck report yet.
        out.append(("MED", "safety not verified (RugCheck has no report for it)"))
        return out
    if rc.get("rugged"):
        out.append(("CRITICAL", "RugCheck marks it RUGGED"))
    if rc.get("mint_authority_renounced") is False:
        out.append(("HIGH", "mint authority not renounced"))
    if rc.get("freeze_authority_renounced") is False:
        out.append(("HIGH", "freeze authority not renounced"))
    if (rc.get("transfer_fee") or {}).get("pct"):
        out.append(("HIGH", f"transfer fee {rc['transfer_fee']['pct']}%"))
    top10 = rc.get("top10_holders_pct") or 0
    if top10 > 50:
        out.append(("HIGH", f"top 10 holders own {top10:.0f}%"))
    elif top10 > 30:
        out.append(("MED", f"top 10 holders own {top10:.0f}%"))
    insider = rc.get("insider_supply_pct") or 0
    if insider > 10:
        out.append(("HIGH" if insider > 20 else "MED", f"insider wallets among top holders own {insider:.0f}%"))
    score = rc.get("score_normalised")
    if score is not None and score >= 50:
        out.append(("HIGH", f"RugCheck score {score}/100"))
    for r in rc.get("risks") or []:
        if r.get("level") == "danger":
            out.append(("HIGH", f"{r.get('name')}"))
    if rc.get("metadata_mutable"):
        out.append(("LOW", "metadata mutable"))
    return out


def _risk_level(flags: list[tuple[str, str]]) -> str:
    if not flags:
        return "LOW"
    worst = min(flags, key=lambda f: SEVERITY_ORDER[f[0]])[0]
    highs = sum(1 for s, _ in flags if s in ("CRITICAL", "HIGH"))
    return "CRITICAL" if worst == "CRITICAL" or highs >= 3 else worst


def enrich(candidates: list[dict]) -> list[dict]:
    print(f"Running RugCheck on top {config.RUGCHECK_TOP_N} tokens...")
    for t in candidates[: config.RUGCHECK_TOP_N]:
        try:
            t["rugcheck"] = ds.rugcheck_report(t["mint"])
        except Exception as exc:
            t["rugcheck"] = {"error": f"{type(exc).__name__}: {exc}"}
        time.sleep(0.5)  # be polite to the free API
    for t in candidates:
        flags = _flags(t)
        t["flags"] = [{"severity": s, "message": m} for s, m in flags]
        t["risk_level"] = _risk_level(flags)
        buys, sells = t.get("buys_24h") or 0, t.get("sells_24h") or 0
        t["buy_sell_ratio"] = round(buys / sells, 2) if sells else None
    return candidates


def passes_filter(t: dict) -> bool:
    if t["risk_level"] in config.HIDE_RISK_LEVELS:
        return False
    return (t.get("market_cap") or t.get("fdv") or 0) >= config.MIN_MCAP_USD


def _token_row(t: dict, prev: dict[str, dict]) -> dict:
    rc = t.get("rugcheck") or {}
    ok = rc and not rc.get("error")
    old = prev.get(t["mint"])
    since_last = None
    if old and old.get("price_usd") and t.get("price_usd"):
        since_last = round((t["price_usd"] - old["price_usd"]) / old["price_usd"] * 100, 1)
    return {
        "mint": t["mint"],
        "symbol": t.get("symbol"),
        "name": t.get("name"),
        "url": t.get("url"),
        "dex": t.get("dex"),
        "price_usd": t.get("price_usd"),
        "market_cap": t.get("market_cap") or t.get("fdv"),
        "liquidity_usd": t.get("liquidity_usd"),
        "volume_24h": t.get("volume_24h"),
        "change_1h": t.get("change_1h"),
        "change_24h": t.get("change_24h"),
        "since_last_pct": since_last,
        "buys_24h": t.get("buys_24h"),
        "sells_24h": t.get("sells_24h"),
        "buy_sell_ratio": t.get("buy_sell_ratio"),
        "pair_age_hours": t.get("pair_age_hours"),
        "launchpad": t.get("launchpad_hint") or (rc.get("launchpad") if ok else None),
        "days_tracked": t.get("days_previously_tracked"),
        "is_new": bool(prev) and t["mint"] not in prev,
        "risk_level": t["risk_level"],
        "shown": passes_filter(t),
        "flags": t["flags"],
        "rugcheck": None if not ok else {
            "score": rc.get("score_normalised"),
            "top10_pct": rc.get("top10_holders_pct"),
            "insider_pct": rc.get("insider_supply_pct"),
            "holders": rc.get("total_holders"),
            "mint_renounced": rc.get("mint_authority_renounced"),
            "freeze_renounced": rc.get("freeze_authority_renounced"),
        },
    }


def build_report(candidates: list[dict], prev: dict[str, dict]) -> dict:
    """The hourly market report the website shows (all tokens; the page applies the filter)."""
    mints = {t["mint"] for t in candidates}
    dropped = [{"mint": m, "symbol": p.get("symbol")} for m, p in prev.items() if m not in mints]
    tokens = [_token_row(t, prev) for t in candidates]
    up = sum(1 for t in candidates if (t.get("change_24h") or 0) > 0)
    return {
        "summary": {
            "tokens": len(candidates),
            "volume_24h": sum(t.get("volume_24h") or 0 for t in candidates),
            "up": up,
            "down": len(candidates) - up,
            "joined": sum(1 for t in tokens if t["is_new"]),
            "dropped": len(dropped),
            "high_risk": sum(1 for t in tokens if not t["shown"]),
            "previous_snapshot": next(iter(prev.values()))["day"] if prev else None,
        },
        "tokens": tokens,
        "dropped": dropped,
    }
