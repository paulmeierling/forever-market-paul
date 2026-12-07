"""Your account, from the ForeverMarket addon's saved file: trades (wins/losses), gold history, holdings,
skills and recipes, plus in-game spot checks of the API data.

Permanent records (git-tracked, append-only, deduplicated):
  data/account/trades.csv      every closed trade the addon booked
  data/account/gold.csv        account gold over time
  data/account/spotchecks.csv  what the game showed vs what the API said for the same hour
Overwritten each run: data/account/positions.json (open lots), reports/pnl.md, reports/sensecheck.md
"""
import csv, hashlib, json, os, statistics, time
from collections import defaultdict
from datetime import datetime, timezone

from . import luasv

TRADE_COLS = ['id', 'at', 'date', 'char', 'item', 'name', 'qty', 'cost', 'fees', 'proceeds', 'cut', 'profit', 'roi',
              'hold_days', 'tag', 'channel', 'house', 'idea', 'no_basis']
GOLD_COLS = ['at', 'date', 'total', 'chars']
SPOT_COLS = ['at', 'date', 'house', 'item', 'kind', 'game_min', 'game_qty', 'game_n', 'api_ts', 'lag_min', 'api_min',
             'api_qty', 'api_n', 'ratio_min', 'raw_first', 'raw_first_qty']


def _d(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%d %H:%M')


def load(cfg):
    path = cfg.get('saved_variables')
    if not path or not os.path.exists(path):
        return None
    db = luasv.load(path).get('ForeverMarketDB') or {}
    chars = db.get('chars') or {}
    gold = sum((c.get('money') or 0) for c in chars.values())
    held = defaultdict(int)
    for c in chars.values():
        for part in ('bags', 'bank'):
            for k, q in (c.get(part) or {}).items():
                held[int(k)] += q
    skills = {}
    for c in chars.values():
        for prof, s in (c.get('skills') or {}).items():
            skills[prof] = max(skills.get(prof, 0), s.get('rank') or 0)
    known = set()
    for c in chars.values():
        for p in (c.get('recipes') or {}).values():
            for r in (p.get('list') or []):
                if r.get('itemID'):
                    known.add(int(r['itemID']))
    lots = {}
    for k, ls in ((db.get('book') or {}).get('lots') or {}).items():
        ls = ls if isinstance(ls, list) else list(ls.values())
        q = sum(l.get('q', 0) for l in ls)
        lots[int(k)] = {'qty': q, 'cost': sum(l.get('q', 0) * l.get('unit', 0) for l in ls),
                        'oldest': min((l.get('at') or 0) for l in ls) if ls else None}
    names = {int(k): v.get('n') for k, v in (db.get('names') or {}).items() if isinstance(v, dict)}
    sell = {int(k): v.get('s') for k, v in (db.get('names') or {}).items() if isinstance(v, dict) and v.get('s') is not None}
    trades = (db.get('book') or {}).get('trades') or []
    trades = trades if isinstance(trades, list) else list(trades.values())
    gpts = (db.get('gold') or {}).get('points') or []
    gdaily = (db.get('gold') or {}).get('daily') or {}
    spots = db.get('spot') or []
    scans = db.get('scans') or []
    scans = scans if isinstance(scans, list) else list(scans.values())
    # AH sales the addon saw by mail but couldn't tie to an item (suffix gear before 2.1): keep them as trades
    booked = {(t.get('name'), round(t.get('proceeds') or 0)) for t in (trades if isinstance(trades, list) else list(trades.values()))}
    orphans = []
    for key, m in (db.get('mail') or {}).items():
        if m.get('kind') == 'seller' and m.get('item') and m.get('price'):
            net = (m.get('price') or 0) - (m.get('ahCut') or 0)
            if (m['item'], round(net)) not in booked:
                orphans.append({'id': 'mail-' + hashlib.md5(key.encode('utf8')).hexdigest()[:10], 'at': m.get('firstSeen') or m.get('arrivedAt'),
                                'char': m.get('character'), 'item': m.get('itemID') or '', 'name': m['item'],
                                'qty': m.get('count') or 1, 'cost': 0, 'fees': 0, 'proceeds': net, 'cut': m.get('ahCut') or 0,
                                'profit': net, 'tag': 'own stock', 'channel': 'ah', 'house': m.get('house'), 'noBasis': True})
    return {'gold': gold, 'chars': {k: c.get('money') for k, c in chars.items()}, 'held': dict(held), 'skills': skills,
            'known_outputs': known, 'lots': lots, 'names': names, 'sell': sell, 'trades': trades,
            'gold_points': gpts if isinstance(gpts, list) else list(gpts.values()), 'gold_daily': gdaily,
            'spots': spots if isinstance(spots, list) else list(spots.values()), 'errors': db.get('errors') or [],
            'scans': scans, 'orphan_sales': orphans}


# ---------------------------------------------------------------- permanent csv files
def _append(path, cols, rows, key):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    have = set()
    if os.path.exists(path):
        with open(path, encoding='utf8', newline='') as f:
            have = {key(r) for r in csv.DictReader(f)}
    new = [r for r in rows if key({c: str(r.get(c, '')) for c in cols}) not in have]
    if not new:
        return 0
    write_header = not os.path.exists(path)
    with open(path, 'a', encoding='utf8', newline='') as f:
        w = csv.DictWriter(f, cols, extrasaction='ignore')
        if write_header:
            w.writeheader()
        w.writerows(new)
    return len(new)


def store(root, acct):
    trades = []
    for t in list(acct['trades']) + acct.get('orphan_sales', []):
        trades.append({'id': t.get('id'), 'at': t.get('at'), 'date': _d(t.get('at') or 0), 'char': t.get('char'),
                       'item': t.get('item'), 'name': t.get('name'), 'qty': t.get('qty'), 'cost': round(t.get('cost') or 0),
                       'fees': round(t.get('fees') or 0), 'proceeds': round(t.get('proceeds') or 0),
                       'cut': round(t.get('cut') or 0), 'profit': t.get('profit'), 'roi': t.get('roi'),
                       'hold_days': round(t['hold'] / 86400, 2) if t.get('hold') else '', 'tag': t.get('tag'),
                       'channel': t.get('channel'), 'house': t.get('house'),
                       'idea': next((l.get('idea') for l in (t.get('lots') or []) if l.get('idea')), ''),
                       'no_basis': 1 if t.get('noBasis') else 0})
    n_t = _append(os.path.join(root, 'account', 'trades.csv'), TRADE_COLS, trades, key=lambda r: str(r['id']))
    gold = [{'at': p['at'], 'date': _d(p['at']), 'total': p.get('total'), 'chars': json.dumps(p.get('chars') or {})}
            for p in acct['gold_points']]
    for day, total in (acct['gold_daily'] or {}).items():
        ts = int(datetime.strptime(day, '%Y-%m-%d').replace(hour=23, tzinfo=timezone.utc).timestamp())
        gold.append({'at': ts, 'date': day + ' close', 'total': total, 'chars': ''})
    n_g = _append(os.path.join(root, 'account', 'gold.csv'), GOLD_COLS, sorted(gold, key=lambda r: r['at']), key=lambda r: str(r['at']))
    with open(os.path.join(root, 'account', 'positions.json'), 'w', encoding='utf8') as f:
        json.dump({'at': int(time.time()), 'gold': acct['gold'], 'chars': acct['chars'], 'lots': acct['lots'],
                   'held': acct['held']}, f, indent=1)
    return n_t, n_g


def all_trades(root):
    path = os.path.join(root, 'account', 'trades.csv')
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf8', newline='') as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ('at', 'qty', 'cost', 'fees', 'proceeds', 'profit'):
            r[k] = float(r[k] or 0)
        r['hold_days'] = float(r['hold_days']) if r['hold_days'] else None
    return rows


def gold_history(root):
    path = os.path.join(root, 'account', 'gold.csv')
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf8', newline='') as f:
        return sorted(({'at': int(r['at']), 'total': int(float(r['total']))} for r in csv.DictReader(f)), key=lambda r: r['at'])


# ---------------------------------------------------------------- P&L scorecard
def scorecard(trades, since=0):
    by = defaultdict(lambda: {'n': 0, 'wins': 0, 'losses': 0, 'profit': 0, 'invested': 0, 'hold': [], 'best': None, 'worst': None})
    for t in trades:
        if t['at'] < since:
            continue
        for key in (t['tag'], '_total' if t['tag'] != 'own stock' else None):
            if key is None:
                continue
            s = by[key]
            s['n'] += 1
            s['wins'] += t['profit'] > 0
            s['losses'] += t['profit'] < 0
            s['profit'] += t['profit']
            s['invested'] += t['cost'] + t['fees']
            if t['hold_days'] is not None:
                s['hold'].append(t['hold_days'])
            if s['best'] is None or t['profit'] > s['best']['profit']:
                s['best'] = t
            if s['worst'] is None or t['profit'] < s['worst']['profit']:
                s['worst'] = t
    return by


def pnl_markdown(trades, gold, money, now):
    out = ['# Trading P&L', '', f'Updated {_d(now)} UTC. A win is a sale above its cost plus fees (lost deposits, AH cut).',
           '"Own stock" is items sold with no recorded cost (looted or bought before tracking) and is left out of the total.', '']
    for label, days in (('Last 7 days', 7), ('Last 30 days', 30), ('All time', None)):
        sc = scorecard(trades, now - days * 86400 if days else 0)
        out += [f'## {label}', '']
        if not sc:
            out += ['No trades yet.', '']
            continue
        out += ['| Strategy | Trades | Win rate | Profit | Invested | ROI | Avg hold | Best | Worst |', '|---|---|---|---|---|---|---|---|---|']
        keys = sorted((k for k in sc if k != '_total'), key=lambda k: -sc[k]['profit']) + ['_total']
        for k in keys:
            s = sc.get(k)
            if not s:
                continue
            dec = s['wins'] + s['losses']
            out.append(f"| {'**Total**' if k == '_total' else k} | {s['n']} | {s['wins'] / dec:.0%} | {money(s['profit'])} | "
                       f"{money(s['invested'])} | {(format(s['profit'] / s['invested'], '.0%')) if s['invested'] else '-'} | "
                       f"{(statistics.mean(s['hold']) if s['hold'] else 0):.1f}d | "
                       f"{s['best']['name']} {money(s['best']['profit'])} | {s['worst']['name']} {money(s['worst']['profit'])} |"
                       if dec else f"| {k} | {s['n']} | - | {money(s['profit'])} | {money(s['invested'])} | - | - | - | - |")
        out.append('')
    if gold:
        cur = gold[-1]['total']
        def change(days):
            past = [g for g in gold if g['at'] <= now - days * 86400]
            return money(cur - past[-1]['total']) if past else '-'
        out += ['## Gold', '', f'Account gold {money(cur)}. Change: 1 day {change(1)}, 7 days {change(7)}, 30 days {change(30)}.', '']
        sc30 = scorecard(trades, now - 30 * 86400).get('_total')
        if sc30:
            out.append(f"Trading profit over 30 days: {money(sc30['profit'])}; the rest of the gold change is farming, quests, vendor trash and spending.")
    return '\n'.join(out) + '\n'


# ---------------------------------------------------------------- sense check: game vs API
def spotchecks(root, acct, houses, hist, money):
    rows = []
    by_name = hist
    for s in acct['spots']:
        hist = by_name.get(s.get('house'), {})
        key = str(s.get('item'))
        cands = [r for r in hist.get(key, []) if abs(r[0] - s['at']) <= 90 * 60 and r[3] is not None]
        best = min(cands, key=lambda r: abs(r[0] - s['at'])) if cands else None
        api = {'ts': best[0], 'n': best[1], 'qty': best[2], 'min': best[3]} if best else None
        raw = (s.get('rows') or [{}])[0]
        rows.append({'at': s['at'], 'date': _d(s['at']), 'house': s.get('house'), 'item': s.get('item'), 'kind': s.get('kind'),
                     'game_min': s.get('min'), 'game_qty': s.get('qty'), 'game_n': s.get('n'),
                     'api_ts': api['ts'] if api else '', 'lag_min': round((s['at'] - api['ts']) / 60) if api else '',
                     'api_min': api['min'] if api else '', 'api_qty': api['qty'] if api else '', 'api_n': api['n'] if api else '',
                     'ratio_min': round(s['min'] / api['min'], 3) if api and api['min'] and s.get('min') else '',
                     'raw_first': raw.get('raw', raw.get('unit')), 'raw_first_qty': raw.get('qty')})
    path = os.path.join(root, 'account', 'spotchecks.csv')
    _append(path, SPOT_COLS, rows, key=lambda r: f"{r['at']}|{r['item']}|{r['house']}")
    allrows = []
    if os.path.exists(path):
        with open(path, encoding='utf8', newline='') as f:
            allrows = [r for r in csv.DictReader(f) if r['ratio_min']]
    out = ['# Sense check: game vs API', '']
    if not allrows:
        return '\n'.join(out + ['No matched spot checks yet. Search a few items at the auction house, then /reload.']) + '\n'
    out.append(f'{len(allrows)} searches matched to an API snapshot within 90 minutes.')
    out.append('')
    out += ['| Kind | House | Checks | Median game/API min | Within 5% | Stacks priced x qty? |', '|---|---|---|---|---|---|']
    groups = defaultdict(list)
    for r in allrows:
        groups[(r['kind'], r['house'])].append(r)
    for (kind, house), rs in sorted(groups.items()):
        ratios = [float(r['ratio_min']) for r in rs]
        within = sum(abs(x - 1) <= .05 for x in ratios) / len(ratios)
        stack = [r for r in rs if r['raw_first_qty'] and float(r['raw_first_qty']) > 1]
        hint = '-'
        if stack:
            m = statistics.median(float(r['ratio_min']) * 1 for r in stack)
            hint = 'yes: API buyout looks like a total' if m < 0.5 else 'no'
        out.append(f'| {kind} | {house} | {len(rs)} | {statistics.median(ratios):.2f} | {within:.0%} | {hint} |')
    lags = [float(r['lag_min']) for r in allrows if r['lag_min']]
    if lags:
        out += ['', f'Typical gap between your search and the nearest API snapshot: {statistics.median(lags):.0f} minutes.']
    bad = [r for r in allrows if abs(float(r['ratio_min']) - 1) > 0.25][-15:]
    if bad:
        out += ['', 'Biggest mismatches (prices move, so a few are normal; many mean a mapping problem):', '',
                '| When | House | Item | Game min | API min | Ratio |', '|---|---|---|---|---|---|']
        for r in bad:
            out.append(f"| {r['date']} | {r['house']} | {r['item']} | {money(float(r['game_min']))} | {money(float(r['api_min']))} | {r['ratio_min']} |")
    return '\n'.join(out) + '\n'
