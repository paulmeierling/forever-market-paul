"""Do the three data sources agree? Blizzard API snapshots vs what the game showed (full scans and searches
from the addon) vs TSM's daily region file. Writes reports/alignment.md and returns a short verdict.

- Game vs API is checked at time shifts of -3..+3 hours: the shift where they agree best is the API's delay.
- Stackables (commodities) and single items are scored separately: they come from different API endpoints.
- TSM is region-wide (all 15 houses), so its prices are compared as levels and its sales as a ratio.
"""
import statistics
from collections import defaultdict
from datetime import datetime, timezone

SHIFTS = [-3, -2, -1, 0, 1, 2, 3]


def _d(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%m-%d %H:%M UTC')


def _within(a, b, tol=0.05):
    return a and b and abs(a / b - 1) <= tol


def _api_at(hist_house, times):
    """{target_ts: (snapshot_ts, {key: (ts, n, qty, min, p25, sold)})} for the snapshot nearest each target."""
    all_ts = sorted({r[0] for rows in hist_house.values() for r in rows})
    want = {}
    for t in times:
        if not all_ts:
            break
        best = min(all_ts, key=lambda x: abs(x - t))
        if abs(best - t) <= 35 * 60:
            want[t] = best
    snaps = {ts: {} for ts in set(want.values())}
    for key, rows in hist_house.items():
        if ':' in key:
            continue
        for r in rows:
            if r[0] in snaps:
                snaps[r[0]][key] = r
    return {t: (ts, snaps[ts]) for t, ts in want.items()}


def _score(pairs):
    """pairs: [(game_min, api_min, game_p25, api_p25, game_qty, api_qty)]"""
    if not pairs:
        return None
    n = len(pairs)
    return {'n': n,
            'min5': sum(1 for g, a, *_ in pairs if _within(g, a)) / n,
            'p25_5': sum(1 for _, _, gp, ap, *_ in pairs if _within(gp, ap)) / n,
            'qty_ratio': statistics.median(gq / aq for *_, gq, aq in pairs if aq)}


def game_vs_api(acct, hist, houses):
    """Rows: (source, kind, shift) -> score. Uses full scans and searches."""
    out = defaultdict(list)
    obs = []                                   # (house, at, item, game_min, game_p25, game_qty, stackable)
    for sc in acct.get('scans') or []:
        for item, line in (sc.get('d') or {}).items():
            try:
                mn, qty, n, p10, p25, p50, raw_min, raw_qty = (float(x) for x in str(line).split(','))
            except ValueError:
                continue
            obs.append(('scan', sc.get('house'), sc['at'], str(item), mn, p25, qty, qty / max(n, 1) > 1.2))
    for s in acct.get('spots') or []:
        if s.get('min'):
            obs.append(('search', s.get('house'), s['at'], str(s.get('item')), s['min'], None, s.get('qty') or 0,
                        s.get('kind') == 'commodity'))
    by_house = defaultdict(list)
    for o in obs:
        by_house[o[1]].append(o)
    results = defaultdict(list)
    for house, os_ in by_house.items():
        hh = hist.get(house)
        if not hh:
            continue
        times = sorted({o[2] + sh * 3600 for o in os_ for sh in SHIFTS})
        snaps = _api_at(hh, times)
        for src, _, at, key, gmin, gp25, gqty, stack in os_:
            for sh in SHIFTS:
                got = snaps.get(at + sh * 3600)
                if not got:
                    continue
                r = got[1].get(key)
                if r and r[3]:
                    results[(src, 'stackable' if stack else 'single item', sh)].append((gmin, r[3], gp25, r[4], gqty, r[2]))
    return {k: _score(v) for k, v in results.items()}


def tsm_vs_api(tsm, cur, stats):
    """TSM market value vs API fair price on Alliance; TSM region sales vs our 3-house estimate."""
    price, sales = [], []
    a_cur, a_st = cur.get('alliance', {}), stats.get('alliance', {})
    for item, t in tsm.items():
        k = str(item)
        s = a_cur.get(k)
        if s and t['market'] and s['qty'] >= 20:
            st = a_st.get(k)
            ref = (st and (st.get('ref3') or st.get('ref7'))) or s['p25']
            price.append(t['market'] / ref)
        ours = sum((stats.get(h, {}).get(k) or {}).get('spd') or 0 for h in stats)
        if t['sold_per_day'] >= 5 and ours > 0:
            sales.append(ours / t['sold_per_day'])
    res = {}
    if price:
        res['price'] = {'n': len(price), 'median': statistics.median(price),
                        'within15': sum(1 for x in price if abs(x - 1) <= .15) / len(price)}
    if sales:
        res['sales'] = {'n': len(sales), 'median': statistics.median(sales),
                        'q25': statistics.quantiles(sales, n=4)[0] if len(sales) >= 4 else None,
                        'q75': statistics.quantiles(sales, n=4)[2] if len(sales) >= 4 else None}
    return res


def report(acct, hist, houses, tsm, tsm_date, cur, stats):
    lines = ['# Data alignment: API vs game vs TSM', '']
    # sources
    api_ts = sorted({r[0] for hh in hist.values() for rows in hh.values() for r in rows})
    scans = acct.get('scans') or [] if acct else []
    spots = acct.get('spots') or [] if acct else []
    lines += ['## Sources', '', '| Source | What | Coverage |', '|---|---|---|',
              f"| Blizzard API | every listing, hourly | {len(api_ts)} snapshots, {_d(api_ts[0]) if api_ts else '-'} to {_d(api_ts[-1]) if api_ts else '-'} |",
              f"| Addon full scans | every listing at your AH, exact time | {len(scans)} scan(s){': ' + ', '.join(_d(s['at']) + ' ' + str(s.get('house')) for s in scans) if scans else ' (run /fm scan at the AH)'} |",
              f"| Addon searches | items you looked at | {len(spots)} |",
              f"| TSM | region-wide market value and sales | {len(tsm)} items, updated {tsm_date or '-'} |", '']
    verdict = {}
    # game vs API
    gv = game_vs_api(acct or {}, hist, houses)
    lines += ['## Game vs API', '',
              'Share of items whose cheapest price agrees within 5%, comparing what the game showed with the API snapshot '
              'taken that many hours earlier (-) or later (+). The best column is the API\'s delay.', '']
    for src in ('scan', 'search'):
        for kind in ('stackable', 'single item'):
            row = {sh: gv.get((src, kind, sh)) for sh in SHIFTS}
            if not any(row.values()):
                continue
            cells = [f"{v['min5']:.0%} (n={v['n']})" if v else '-' for v in row.values()]
            if not lines[-1].startswith('|'):
                lines += ['| Source | Kind | ' + ' | '.join(f'{s:+d}h' for s in SHIFTS) + ' |', '|---|---|' + '---|' * len(SHIFTS)]
            lines.append(f'| {src} | {kind} | ' + ' | '.join(cells) + ' |')
            best = max((v['min5'], sh) for sh, v in row.items() if v and v['n'] >= 5) if any(v and v['n'] >= 5 for v in row.values()) else None
            if best:
                verdict[f'{src} {kind}'] = best
    if not gv:
        lines.append('No game observations matched an API snapshot yet. Run /fm scan at the auction house, then /reload.')
    lines.append('')
    # TSM
    tv = tsm_vs_api(tsm, cur, stats) if tsm else {}
    lines += ['## TSM vs API', '']
    if tv.get('price'):
        p = tv['price']
        lines.append(f"Prices: TSM market value / API fair price on Alliance, median {p['median']:.2f} over {p['n']} liquid items; "
                     f"{p['within15']:.0%} within 15%.")
    if tv.get('sales'):
        s = tv['sales']
        lines.append(f"Sales: our 3-house estimate / TSM region sold per day, median {s['median']:.2f} over {s['n']} items "
                     f"(middle half {s['q25']:.2f}-{s['q75']:.2f}). TSM covers 15 houses, so an honest estimate for 3 of them "
                     f"should be well below 1.")
    if not tv:
        lines.append('No TSM data yet.')
    lines.append('')
    # verdict
    lines += ['## Verdict', '']
    for name, (score, sh) in sorted(verdict.items()):
        ok = 'agrees' if score >= 0.7 else 'does NOT agree'
        lines.append(f"- {name}: API {ok} with the game ({score:.0%} within 5%) best at a shift of {sh:+d}h.")
    if tv.get('sales'):
        m = tv['sales']['median']
        lines.append(f"- Sales: our listing-based estimate is {m:.1f}x TSM's region-wide figure"
                     + (" -> unusable; use TSM for sales." if m > 1 else " -> plausible."))
    if tv.get('price'):
        lines.append(f"- Price levels: TSM and the API {'agree' if tv['price']['within15'] >= .6 else 'differ'} "
                     f"({tv['price']['within15']:.0%} of liquid items within 15%).")
    return '\n'.join(lines) + '\n', {'game': verdict, 'tsm': tv}
