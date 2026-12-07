# Data alignment: API vs game vs TSM

## Sources

| Source | What | Coverage |
|---|---|---|
| Blizzard API | every listing, hourly | 72 snapshots, 12-04 02:13 UTC to 12-07 03:20 UTC |
| Addon full scans | every listing at your AH, exact time | 0 scan(s) (run /fm scan at the AH) |
| Addon searches | items you looked at | 124 |
| TSM | region-wide market value and sales | 7890 items, updated 2026-12-05 |

## Game vs API

Share of items whose cheapest price agrees within 5%, comparing what the game showed with the API snapshot taken that many hours earlier (-) or later (+). The best column is the API's delay.

| Source | Kind | -3h | -2h | -1h | +0h | +1h | +2h | +3h |
|---|---|---|---|---|---|---|---|---|
| search | stackable | 34% (n=44) | 42% (n=52) | 25% (n=68) | 15% (n=68) | 19% (n=63) | 20% (n=30) | 20% (n=30) |
| search | single item | 0% (n=6) | 50% (n=6) | 28% (n=18) | 11% (n=27) | 11% (n=27) | 14% (n=21) | 14% (n=21) |

## TSM vs API

Prices: TSM market value / API fair price on Alliance, median 1.10 over 2435 liquid items; 40% within 15%.
Sales: our 3-house estimate / TSM region sold per day, median 11.91 over 2249 items (middle half 7.54-19.81). TSM covers 15 houses, so an honest estimate for 3 of them should be well below 1.

## Verdict

- search single item: API does NOT agree with the game (50% within 5%) best at a shift of -2h.
- search stackable: API does NOT agree with the game (42% within 5%) best at a shift of -2h.
- Sales: our listing-based estimate is 11.9x TSM's region-wide figure -> unusable; use TSM for sales.
- Price levels: TSM and the API differ (40% of liquid items within 15%).
