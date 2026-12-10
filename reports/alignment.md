# Data alignment: API vs game vs TSM

## Sources

| Source | What | Coverage |
|---|---|---|
| Blizzard API | every listing, hourly | 83 snapshots, 12-04 02:13 UTC to 12-10 10:20 UTC |
| Addon full scans | every listing at your AH, exact time | 0 scan(s) (run /fm scan at the AH) |
| Addon searches | items you looked at | 171 |
| TSM | region-wide market value and sales | 7904 items, updated 2026-12-09 |

## Game vs API

Share of items whose cheapest price agrees within 5%, comparing what the game showed with the API snapshot taken that many hours earlier (-) or later (+). The best column is the API's delay.

| Source | Kind | -3h | -2h | -1h | +0h | +1h | +2h | +3h |
|---|---|---|---|---|---|---|---|---|
| search | stackable | 40% (n=63) | 43% (n=74) | 27% (n=100) | 31% (n=106) | 33% (n=103) | 29% (n=82) | 31% (n=49) |
| search | single item | 20% (n=15) | 40% (n=15) | 30% (n=27) | 17% (n=36) | 11% (n=27) | 11% (n=27) | 14% (n=21) |

## TSM vs API

Prices: TSM market value / API fair price on Alliance, median 1.00 over 2319 liquid items; 30% within 15%.
Sales: our 3-house estimate / TSM region sold per day, median 7.09 over 2221 items (middle half 4.28-11.19). TSM covers 15 houses, so an honest estimate for 3 of them should be well below 1.

## Verdict

- search single item: API does NOT agree with the game (40% within 5%) best at a shift of -2h.
- search stackable: API does NOT agree with the game (43% within 5%) best at a shift of -2h.
- Sales: our listing-based estimate is 7.1x TSM's region-wide figure -> unusable; use TSM for sales.
- Price levels: TSM and the API differ (30% of liquid items within 15%).
