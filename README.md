# forever-market

Hourly WoW Forever auction-house scanner and trade-idea engine. It reads every listing on the
PvP Alliance, Horde and Blackwater (Booty Bay) houses through Blizzard's Game Data API, keeps price
and sales history, and ranks ideas: vendor-floor buys, flips, cross-house gaps and crafts.
No game login needed. Python 3.11+, standard library only.

## Setup (Windows)
1. Create a Blizzard API client at https://develop.battle.net/access/clients.
2. `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1` (asks for the ID and secret,
   stores them in `config.local.toml`, tests the API, schedules the hourly scan).

## Commands
| Command | What it does |
|---|---|
| `python -m fm check` | Test credentials, list rulesets and houses |
| `python -m fm scan` | Fetch all houses, store history, rebuild the report |
| `python -m fm report` | Rebuild the report from stored data |
| `python -m fm recipes` | Pull Forever recipes for your professions from the API |
| `python -m fm hourly` | Scan, then push summaries to git (scheduled task) |

## Output
- `reports/latest.md`: ranked ideas, readable
- `reports/latest.json`: the same, for tools
- `reports/TradePlan.lua`: also copied into the addon folder for the in-game panel
- `data/daily/<house>/<month>.csv.gz`: one row per item per day (git-tracked)
- `data/latest/<house>.json.gz`: last snapshot summary with the cheapest listings (git-tracked)
- `data/hourly/`, `data/state/`: local only (hourly rows for 21 days, last raw dump)

## How ideas are scored
- Fair value: lower of the 7- and 3-day medians of the 25th-percentile price by quantity.
- Sales: listings that vanish with time left count as sales (times `sales_haircut`, since some are cancels).
- Score ~ gold per day: profit x min(1, sold/day x hold days / qty) / (1 + volatility).
- Position limit: `max_share_per_idea` of `bankroll_copper`, and at most `max_hold_days` of sales.

## API notes (community-mapped, undocumented by Blizzard)
- Namespace `dynamic-forever-us`; rulesets replace realms (1 = PvP).
- `/data/wow/ruleset/{id}/auctions/` (trailing slash) lists houses; `/auctions/{house}` and
  `/auctions/{house}/commodities` return listings. 110 = PvP Alliance.
- Blizzard's terms don't allow redistributing this data: keep the repo private.
