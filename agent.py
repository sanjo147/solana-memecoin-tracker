"""Solana memecoin analysis agent: saves an hourly report for the website (website.py).

Usage:
    python agent.py               # market report + AI brief with Claude (needs an API key; falls back to --free)
    python agent.py --free        # market report only: rule-based, no AI, no cost
    python agent.py --free --preview   # print the report instead of saving it
    python agent.py --dry-run     # collect data and print the Claude prompt only
    python agent.py --print-json  # save the market report and print the data as JSON, for the Claude app task
    python agent.py --save-brief FILE  # store an AI brief (HTML) for the website, then delete FILE
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import anthropic
from anthropic import beta_tool

import config
import data_sources as ds
import storage

SYSTEM_PROMPT = """\
You are an on-chain market analyst who writes a short research brief on Solana memecoins,
shown on a personal dashboard website.

You receive a table of candidate tokens pulled from DexScreener and GeckoTerminal
(trending, top-volume and boosted lists), already filtered for minimum liquidity and volume,
with deltas against the previous snapshot where the token was seen before. The filter is heuristic: if a
candidate is clearly not a memecoin (tokenized stock, stablecoin, DeFi/protocol or utility
token), leave it out of the analysis and list it under Data notes. Use your tools to dig deeper:

- get_rugcheck_report: contract and holder safety (mint/freeze authority, holder concentration,
  insider networks, LP providers). Check this for every token you discuss in depth.
- get_token_detail: all trading pairs, buy/sell counts per timeframe, project links.
- get_token_history: this tracker's own past hourly snapshots for a token.
- get_new_pools: the newest Solana pools, to spot fresh launches gaining traction.
- search_tokens: look up a ticker or theme across Solana pairs.

Investigate the 8-12 most notable tokens (largest volume, biggest movers, repeat appearances,
anything with suspicious signals). Call independent tools in parallel.

Then write the brief with these sections, each an <h3> heading followed by a short list:
1. Market pulse - total volume of the candidate set, up vs down, how it compares with the previous snapshot.
2. Top movers - up to 8 tokens that are NOT high-risk: one line each with symbol, mcap, liquidity,
   24h vol, 24h %, buy/sell ratio, RugCheck score, plus a few words on what's driving it.
3. Narratives - the memes/topics driving activity.
4. Risk alerts - tokens with red flags and the evidence (authorities not renounced, top-10 holders
   above ~30%, high insider supply share, liquidity tiny next to mcap, volume far above liquidity,
   sell pressure, copycats sharing a ticker).
5. Watchlist - tokens to watch next and the metric to watch for each.

Format: HTML using only these tags: <h3>, <p>, <ul>, <li>, <b>, <i>, <code>, <a href="https://...">.
No Markdown, no tables, no other tags or attributes; escape any literal <, > or & as &lt; &gt; &amp;.
Keep it under 6000 characters. Put each token's full mint address in <code>.

Rules:
- Ground every claim in the data you were given or fetched; quote the numbers. If data is missing,
  say so rather than guessing.
- This is research, not financial advice. Do not tell the reader to buy or sell, and do not give
  price targets. Describe signals and risks; the reader makes their own decisions.
- End with: <p><i>Research only, not financial advice.</i></p>
- Your final message must be the complete HTML brief and nothing else.
"""


# --- Tools the agent can call ----------------------------------------------

def _as_json(fn, *args) -> str:
    try:
        return json.dumps(fn(*args), default=str)
    except Exception as exc:
        return json.dumps({"error": f"{type(exc).__name__}: {exc}"})


@beta_tool
def get_rugcheck_report(mint: str) -> str:
    """Get a condensed RugCheck.xyz safety report for a Solana token.

    Args:
        mint: The token's mint address.
    """
    return _as_json(ds.rugcheck_report, mint)


@beta_tool
def get_token_detail(mint: str) -> str:
    """Get DexScreener detail for a Solana token: all pairs, buy/sell counts by timeframe, links.

    Args:
        mint: The token's mint address.
    """
    return _as_json(ds.token_detail, mint)


@beta_tool
def get_token_history(mint: str) -> str:
    """Get this tracker's stored hourly snapshots for a token (newest first, up to 48).

    Args:
        mint: The token's mint address.
    """
    return _as_json(storage.history, mint)


@beta_tool
def get_new_pools() -> str:
    """Get the 20 newest liquidity pools on Solana from GeckoTerminal."""
    return _as_json(ds.new_pools)


@beta_tool
def search_tokens(query: str) -> str:
    """Search Solana trading pairs on DexScreener by ticker, name or theme.

    Args:
        query: Search text, e.g. a ticker like "WIF" or a theme like "cat".
    """
    return _as_json(ds.search, query)


TOOLS = [get_rugcheck_report, get_token_detail, get_token_history, get_new_pools, search_tokens]


# --- Data collection ---------------------------------------------------------

def _pct_change(new, old):
    if new is None or not old:
        return None
    return round((new - old) / old * 100, 1)


def collect_candidates(key: str) -> tuple[list[dict], dict[str, dict]]:
    """Returns (candidates, previous snapshot as {mint: row})."""
    print("Discovering tokens...")
    found = ds.discover_candidate_mints()
    print(f"  {len(found)} unique mints from discovery lists")

    metrics = ds.fetch_token_metrics(list(found))
    prev = storage.previous_snapshot(key)

    candidates = []
    for mint, m in metrics.items():
        if ds.is_excluded(mint, m.get("symbol"), m.get("name")):
            continue
        if (m.get("liquidity_usd") or 0) < config.MIN_LIQUIDITY_USD:
            continue
        if (m.get("volume_24h") or 0) < config.MIN_VOLUME_24H_USD:
            continue
        m["sources"] = ",".join(sorted(found.get(mint, [])))
        old = prev.get(mint)
        m["days_previously_tracked"] = storage.days_tracked(mint, exclude_day=key[:10])
        m["vs_prev_snapshot"] = None if not old else {
            "prev_snapshot": old["day"],
            "price_pct": _pct_change(m.get("price_usd"), old["price_usd"]),
            "volume_pct": _pct_change(m.get("volume_24h"), old["volume_24h"]),
            "liquidity_pct": _pct_change(m.get("liquidity_usd"), old["liquidity_usd"]),
        }
        candidates.append(m)

    candidates.sort(key=lambda t: t.get("volume_24h") or 0, reverse=True)
    candidates = candidates[: config.MAX_CANDIDATES]
    print(f"  {len(candidates)} candidates after filters")
    return candidates, prev


def build_user_message(key: str, candidates: list[dict]) -> str:
    return (
        f"It is {key}. Here are the current {len(candidates)} Solana memecoin candidates "
        f"(sorted by 24h volume, USD). Investigate and write the update.\n\n"
        f"```json\n{json.dumps(candidates, indent=1, default=str)}\n```"
    )


# --- Agent run -------------------------------------------------------------

def run_agent(user_message: str) -> tuple[str, dict]:
    client = anthropic.Anthropic()
    runner = client.beta.messages.tool_runner(
        model=config.MODEL,
        max_tokens=config.MAX_TOKENS,
        max_iterations=config.MAX_AGENT_ITERATIONS,
        system=SYSTEM_PROMPT,
        output_config={"effort": config.EFFORT},
        # If the model declines a request, the API retries it on a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        tools=TOOLS,
        messages=[{"role": "user", "content": user_message}],
    )

    usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "turns": 0}
    final = None
    for message in runner:
        final = message
        usage["turns"] += 1
        usage["input_tokens"] += message.usage.input_tokens or 0
        usage["output_tokens"] += message.usage.output_tokens or 0
        usage["cache_read_input_tokens"] += getattr(message.usage, "cache_read_input_tokens", 0) or 0
        calls = [f"{b.name}({json.dumps(b.input)[:60]})" for b in message.content if b.type == "tool_use"]
        if calls:
            print(f"  turn {usage['turns']}: " + ", ".join(calls))

    if final is None:
        raise RuntimeError("Agent returned no messages")
    if final.stop_reason == "refusal":
        details = getattr(final, "stop_details", None)
        raise RuntimeError(f"Model declined the request: {details}")
    if final.stop_reason == "tool_use":
        raise RuntimeError("Agent hit MAX_AGENT_ITERATIONS before finishing the report")

    text = "\n".join(b.text for b in final.content if b.type == "text").strip()
    if final.stop_reason == "max_tokens":
        text += "\n\n> _Report truncated: hit MAX_TOKENS. Raise it in config.py._"
    return text, usage


CREDENTIALS_HELP = """\
No usable Claude credentials found.
  1. Create a key at https://console.anthropic.com/settings/keys
  2. Save it (PowerShell):   setx ANTHROPIC_API_KEY "<paste your real key>"
  3. Close this terminal and open a new one - setx only affects terminals opened afterwards.
  (Or sign in with `ant auth login` if you have the ant CLI installed.)"""


def credentials_problem() -> str | None:
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key and (key.endswith("...") or key.startswith("<") or len(key) < 20):
        return "ANTHROPIC_API_KEY is set to a placeholder, not a real key."
    if key or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return None
    profile_dir = Path(os.environ.get("APPDATA", "")) / "Anthropic" / "credentials"
    if profile_dir.is_dir() and any(profile_dir.iterdir()):
        return None  # `ant auth login` profile
    return "No Claude credentials found."


def save_market_report(key: str, candidates: list[dict], prev: dict, preview: bool = False) -> dict:
    """Enrich with RugCheck + rules, then store the market report for the website."""
    import free_report

    free_report.enrich(candidates)
    rep = free_report.build_report(candidates, prev)
    if preview:
        print(json.dumps(rep, indent=1, default=str))
    else:
        storage.save_report(key, "market", rep)
        s = rep["summary"]
        print(f"Saved market report for {key}: {s['tokens']} tokens, {s['high_risk']} high-risk, "
              f"{s['joined']} joined, {s['dropped']} dropped.")
    return rep


def save_brief(html_text: str, key: str | None = None) -> None:
    import cloud_sync

    key = key or storage.run_key()
    storage.save_report(key, "ai", {"html": html_text.strip()})
    print(f"Saved AI brief for {key} ({len(html_text):,} chars).")
    print(cloud_sync.push_brief(storage.report(key, "ai")))


def save_brief_file(path: str) -> int:
    f = Path(path)
    if not f.is_file():
        print(f"No such file: {f}")
        return 2
    text = f.read_text(encoding="utf-8").strip()
    if not text:
        print("The brief is empty; nothing saved.")
        return 2
    save_brief(text)
    f.unlink()
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="collect data and print the prompt; skip Claude")
    parser.add_argument("--free", action="store_true",
                        help="rule-based update with RugCheck checks; no AI, no API key, no cost")
    parser.add_argument("--preview", action="store_true", help="print the report instead of saving it")
    parser.add_argument("--print-json", action="store_true",
                        help="save the market report and print the enriched data as JSON (used by the Claude app task)")
    parser.add_argument("--save-brief", metavar="FILE",
                        help="store an AI brief (HTML file) for the website, then delete the file")
    args = parser.parse_args()

    if args.save_brief:
        return save_brief_file(args.save_brief)

    key = storage.run_key()
    candidates, prev = collect_candidates(key)
    if not candidates:
        print("No candidates passed the filters; nothing to analyse.")
        return 1
    storage.save_snapshot(key, candidates)

    if args.print_json:
        save_market_report(key, candidates, prev)
        print("=== JSON ===")
        print(json.dumps({"snapshot": key, "previous_snapshot_mints": list(prev), "candidates": candidates},
                         default=str))
        return 0

    user_message = build_user_message(key, candidates)
    if args.dry_run:
        print(user_message[:4000])
        print(f"\n[dry run] prompt is {len(user_message):,} chars; Claude was not called.")
        return 0

    # The rule-based market report is saved every run; the AI brief is added on top when Claude is available.
    save_market_report(key, candidates, prev, args.preview)
    if args.free:
        return 0

    problem = credentials_problem()
    if problem:
        print(f"{problem} Saved the free market report only (no AI brief).")
        return 0

    print(f"Running agent ({config.MODEL}, effort={config.EFFORT})...")
    # Any Claude failure (bad key, no credit, outage) leaves the free market report in place.
    try:
        report, usage = run_agent(user_message)
    except TypeError as exc:
        if "authentication" not in str(exc).lower():
            raise
        print("No Claude credentials found. Saved the free market report only.")
        return 0
    except anthropic.AuthenticationError:
        print(f"The API rejected the key (401). Saved the free market report only.\n{CREDENTIALS_HELP}")
        return 0
    except anthropic.APIStatusError as exc:
        print(f"Claude API error {exc.status_code}: {exc.message}. Saved the free market report only.")
        return 0
    except anthropic.APIConnectionError:
        print("Network error reaching the Claude API. Saved the free market report only.")
        return 0

    print(f"Usage: {usage}")
    if args.preview:
        print(report)
    else:
        save_brief(report, key)
    return 0


if __name__ == "__main__":
    sys.exit(main())
