# forever-market

Hourly WoW Forever auction-house scanner and trade-idea engine. It reads every listing on the
PvP Alliance, Horde and Blackwater (Booty Bay) houses through Blizzard's Game Data API, keeps price
and sales history, and ranks ideas: vendor-floor buys, flips, cross-house gaps and crafts.
No game login needed. Python 3.11+, standard library only.

## Setup (Windows)
1. Create a Blizzard API client at https://develop.battle.net/access/clients.
2. `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1` (asks for the ID and secret,
   stores them in `config.local.toml`, tests the API, schedules the hourly scan).

## The ForeverMarket addon (addon/ForeverMarket, v2.0)
Copy the folder to `_forever_\Interface\AddOns\`. It replaces ForeverItemExport (remove that one).
- **Plan tab** (opens next to the auction house): ideas for the house you're at; click one to search it.
  After a search, a live line says how many units are still under the idea's max price and the profit now.
- **Sell tab**: your bags, best house to sell each item net of the cut, vs the vendor.
- **P&L tab**: wins and losses by strategy (7d / 30d / all), recent trades, open positions.
- **Gold tab**: account gold now, day/week/month change, 30-day chart, gold per character.
- Tooltips: fair value per house, sold per day, any idea, and your cost for items you hold.
- Saved: trade book (lots and closed trades), gold history, ledger, mail, spot checks of the AH.
  The pipeline copies trades and gold into `data/account/*.csv` (kept permanently, in git).

### How the trade book works
Every buy (AH buyout or won bid, vendor, trade) opens a lot with its unit cost and the strategy that
triggered it (the plan idea it matched, else "manual"). Crafting turns reagent lots into a product lot.
Every sale (AH invoice, vendor, trade) closes lots oldest-first into one trade:
profit = proceeds after the AH cut - cost of the lots - deposits lost on earlier expired/cancelled listings.
Sales with no recorded cost are "own stock" and are kept out of the strategy totals.

## Commands
| Command | What it does |
|---|---|
| `python -m fm check` | Test credentials, list rulesets and houses |
| `python -m fm scan` | Fetch all houses, store history, rebuild the report |
| `python -m fm report` | Rebuild the report from stored data |
| `python -m fm recipes` | Pull Forever recipes for your professions from the API |
| `python -m fm hourly` | Scan, then push summaries to git (scheduled task) |
| `python tests/test_sim.py` | Offline test of the pipeline with a fake API |
| `python tests/test_addon.py` | Offline test of the addon in a mock client (needs `pip install lupa`) |

## Output
- `reports/latest.md`: ranked ideas, readable
- `reports/latest.json`: the same, for tools
- `reports/TradePlan.lua`: also copied into the addon folder for the in-game panel
- `reports/pnl.md`: strategy scorecard (win rate, profit, ROI, hold time) and gold change
- `reports/sensecheck.md`: what you saw in game vs the API for the same hour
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
