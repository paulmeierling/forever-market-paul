# Data alignment: API vs game vs TSM

## Sources

| Source | What | Coverage |
|---|---|---|
| Blizzard API | every listing, hourly | 73 snapshots, 12-04 02:13 UTC to 12-07 04:20 UTC |
| Addon full scans | every listing at your AH, exact time | 0 scan(s) (run /fm scan at the AH) |
| Addon searches | items you looked at | 152 |
| TSM | region-wide market value and sales | 7890 items, updated 2026-12-05 |

## Game vs API

Share of items whose cheapest price agrees within 5%, comparing what the game showed with the API snapshot taken that many hours earlier (-) or later (+). The best column is the API's delay.

| Source | Kind | -3h | -2h | -1h | +0h | +1h | +2h | +3h |
|---|---|---|---|---|---|---|---|---|
| search | stackable | 40% (n=63) | 45% (n=71) | 31% (n=87) | 23% (n=87) | 30% (n=84) | 24% (n=63) | 20% (n=30) |
| search | single item | 20% (n=15) | 40% (n=15) | 30% (n=27) | 17% (n=36) | 11% (n=27) | 11% (n=27) | 14% (n=21) |

## TSM vs API

Prices: TSM market value / API fair price on Alliance, median 1.10 over 2448 liquid items; 40% within 15%.
Sales: our 3-house estimate / TSM region sold per day, median 11.94 over 2249 items (middle half 7.53-19.84). TSM covers 15 houses, so an honest estimate for 3 of them should be well below 1.

## Verdict

- search single item: API does NOT agree with the game (40% within 5%) best at a shift of -2h.
- search stackable: API does NOT agree with the game (45% within 5%) best at a shift of -2h.
- Sales: our listing-based estimate is 11.9x TSM's region-wide figure -> unusable; use TSM for sales.
- Price levels: TSM and the API differ (40% of liquid items within 15%).
