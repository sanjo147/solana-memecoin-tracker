# Solana Memecoin Tracker

Every hour while the computer is on, this tracker checks Solana memecoins and saves a report.
You read the reports on a website: **http://localhost:8765** on this PC, and on your phone at
**https://sanjo147.github.io/solana-memecoin-tracker/** (works even when the PC is off).
The website keeps 14 days of hourly reports in `data/snapshots.db`. No report files are written.

> Research tool only, not financial advice. Memecoins are extremely high risk, and a clean-looking
> token can still go to zero.

## What the website shows

- **Risk mix bar**: how many of this hour's tokens are low, medium, high or critical risk.
- **AI brief**: Claude's write-up of the hour: market pulse, top movers, narratives, risk alerts and
  a watchlist. A new brief is written every hour while the Claude app is open.
- **Tokens this hour**: market cap, liquidity, volume, 24h and 1h change, change since last hour,
  buy/sell ratio and RugCheck score. High- and critical-risk tokens are hidden until you tick
  *Show high-risk tokens*. Tap a token to see why it got its risk level, holder concentration,
  mint and freeze authority, and links to its chart and RugCheck report.
- **Hour picker**: open any earlier hour from the last 14 days.

A token with no RugCheck report (common for brand-new tokens) is marked medium risk at least,
because its safety hasn't been checked.

## Schedules (all run only while the PC is on)

| What | When | Cost |
|---|---|---|
| Windows task `SolanaMemecoinAgent`: market report (`run_hourly.ps1`) | Every hour on the hour. A run missed while the PC was off happens once when it's back | Free |
| Claude app task "Solana memecoin AI brief": AI brief | Every hour, a few minutes past the hour, while the Claude app is open | Your Claude plan's usage, no API credits |
| Windows task `SolanaMemecoinWebsite`: the website | Starts when you sign in to Windows | Free |
| Windows task `SolanaMemecoinGitPush`: pushes code changes to GitHub (`push_daily.ps1`) | Daily at 23:30, or as soon as the PC is back on if it was off | Free |

To set the tasks up again, run `.\schedule_hourly.ps1` and `.\schedule_website.ps1`.
To remove one, run `Unregister-ScheduledTask -TaskName <name> -Confirm:$false`.
The logs are `logs\agent.log`, `logs\website.log` and `logs\git_push.log`.

The daily push commits every changed file that `.gitignore` doesn't exclude (the database, logs,
old reports, `.env` and `.venv` stay on this PC). If the changes contain anything that looks like
an API key or token, it stops without committing and says so in `logs\git_push.log`.

Running Claude every hour uses a good share of your plan's limits. To run it less often, edit the
task on its page in the Claude app and choose a longer interval.

## On your phone

- **When the PC is on and the phone is on the same Wi-Fi**: in `schedule_website.ps1`, change
  `website.py serve` to `website.py serve --lan`, then run the script again. Windows asks once
  whether to let Python through the firewall. The website log, `logs\website.log`, shows the
  address to open on your phone.
- **Anywhere, even when the PC is off**: https://sanjo147.github.io/solana-memecoin-tracker/
  - `.github/workflows/hourly.yml` runs the free agent on GitHub's servers every hour and publishes
    the same website on GitHub Pages (free). The repository is **public**, because free accounts
    only get Pages on public repos, so anyone with the link can see the data and briefs.
  - Each time the PC saves an AI brief, `cloud_sync.py` uploads it to the repo's `briefs` branch
    and republishes the site, so the brief appears on the phone about a minute later. While the PC
    is off, the phone site keeps updating the market data and shows the last brief the PC wrote.
  - This uses the GitHub CLI's saved sign-in (`gh auth status`). Set `GITHUB_REPO = ""` in
    `config.py` to stop sending briefs.
  - GitHub turns off scheduled runs in a repository that has had no activity for 60 days. The
    hourly brief uploads count as activity; if runs do stop, re-enable them from the Actions tab.

## Commands

```powershell
.venv\Scripts\python agent.py --free             # save a market report now
.venv\Scripts\python agent.py --free --preview   # print the report instead of saving it
.venv\Scripts\python agent.py                    # report + AI brief via the Claude API (needs an API key with credit)
.venv\Scripts\python website.py serve            # run the website by hand
.venv\Scripts\python lookup.py rugcheck <mint>   # also: detail, history, newpools, search
```

## Settings (`config.py`)

| Setting | Default | Meaning |
|---|---|---|
| `MIN_LIQUIDITY_USD` / `MIN_VOLUME_24H_USD` | 10k / 50k | Minimum for a token to be tracked at all |
| `MAX_CANDIDATES` | 30 | Tokens per hourly report |
| `RUGCHECK_TOP_N` | 30 | Tokens that get a RugCheck safety check each run |
| `EXCLUDED_SYMBOLS` / `EXCLUDED_NAME_PATTERNS` | stables, majors, tokenized stocks | Non-memecoins to ignore |
| `WEB_PORT` | 8765 | Website port |

## Data sources (no keys needed)

GeckoTerminal (trending and top-volume pools), DexScreener (boosted tokens, richer pair data) and
RugCheck (contract and holder safety). If DexScreener can't be reached (some networks block it),
the tracker uses GeckoTerminal's data instead.

## Files

| File | Purpose |
|---|---|
| `agent.py` | Collects data, saves the market report, and saves AI briefs |
| `free_report.py` | Risk rules and the market report |
| `website.py` + `web/` | The website (server, page, styles, script) and the static export for GitHub Pages |
| `data_sources.py` | GeckoTerminal / DexScreener / RugCheck clients |
| `storage.py` | Database: hourly snapshots (30 days) and website reports (14 days) |
| `lookup.py` | Command-line data lookups (used by the AI task) |
| `config.py` | Settings and filters |
| `run_hourly.ps1` / `schedule_hourly.ps1` / `schedule_website.ps1` | Task scripts and their registration |
| `push_daily.ps1` / `schedule_git_push.ps1` | Daily GitHub push with a secret check, and its registration |
| `.github/workflows/hourly.yml` | Cloud copy on GitHub Pages (hourly market scan, brief republish) |
| `cloud_sync.py` | Uploads each AI brief to the phone site (`python cloud_sync.py` resends the newest) |
