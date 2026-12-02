"""Turn raw API auction dumps into listings, per-item summaries and estimated sales."""
from collections import defaultdict

# time_left buckets as the retail-style API reports them
TL_ORDER = {'SHORT': 0, 'MEDIUM': 1, 'LONG': 2, 'VERY_LONG': 3}


def item_key(item):
    """Group identical items. Random-suffix gear ('of the Bear') carries bonus lists / modifiers."""
    iid = item['id']
    extra = []
    if item.get('bonus_lists'):
        extra += [str(b) for b in item['bonus_lists']]
    for m in item.get('modifiers') or []:
        extra.append(f"m{m.get('type')}={m.get('value')}")
    return f'{iid}:' + '-'.join(extra) if extra else str(iid)


def listings(auctions_json, commodities_json, buyout_is_total=True):
    """Normalise both dumps into a list of dicts.

    unit = per-unit buyout in copper (None for bid-only auctions).
    buyout_is_total: retail semantics (buyout covers the whole auction). Forever's in-game search rows
    showed per-unit buyouts for stacks, so this is a config switch until checked against a real dump.
    """
    out = []
    for a in (auctions_json or {}).get('auctions') or []:
        q = a.get('quantity') or 1
        b = a.get('buyout')
        unit = None if b is None else (b / q if buyout_is_total else b)
        out.append({'id': a['id'], 'key': item_key(a['item']), 'item': a['item']['id'], 'qty': q, 'unit': unit,
                    'bid': a.get('bid'), 'tl': a.get('time_left'), 'kind': 'item'})
    for a in (commodities_json or {}).get('auctions') or []:
        out.append({'id': a['id'], 'key': str(a['item']['id']), 'item': a['item']['id'], 'qty': a.get('quantity') or 1,
                    'unit': a.get('unit_price'), 'bid': None, 'tl': a.get('time_left'), 'kind': 'commodity'})
    return out


def _qty_quantile(levels, frac):
    """levels: sorted [(unit, qty)]. Price at which `frac` of listed units cost this or less."""
    total = sum(q for _, q in levels)
    if not total:
        return None
    need, run = total * frac, 0
    for u, q in levels:
        run += q
        if run >= need:
            return u
    return levels[-1][0]


def summarise(lst):
    """Per item key: listings, qty, min, p10/p25/median by quantity, plus the cheapest 5 levels."""
    by = defaultdict(list)
    for l in lst:
        if l['unit'] is not None:
            by[l['key']].append((l['unit'], l['qty']))
    out = {}
    for k, lv in by.items():
        lv.sort()
        out[k] = {'item': int(k.split(':')[0]), 'n': len(lv), 'qty': sum(q for _, q in lv), 'min': lv[0][0],
                  'p10': _qty_quantile(lv, .10), 'p25': _qty_quantile(lv, .25), 'p50': _qty_quantile(lv, .50),
                  'book': [[round(u), q] for u, q in lv[:5]]}
    return out


def infer_sales(prev, cur, max_gap_s=2.5 * 3600):
    """Estimate sales between two snapshots of one house.

    prev/cur: {'ts': epoch, 'listings': {auction_id: [key, qty, unit, tl]}}.
    A listing that vanished while it still had MEDIUM or more time left was bought or cancelled, so this
    is an upper bound on sales. Commodity listings that shrank count the difference as sold.
    Returns {key: [qty_sold, copper_value]}.
    """
    sold = defaultdict(lambda: [0, 0])
    if not prev or not cur or cur['ts'] - prev['ts'] > max_gap_s:
        return {}
    now = cur['listings']
    for aid, (key, qty, unit, tl) in prev['listings'].items():
        if unit is None:
            continue
        c = now.get(aid)
        if c is None:
            if TL_ORDER.get(tl, 0) >= 1:   # would not have expired yet
                sold[key][0] += qty
                sold[key][1] += qty * unit
        elif c[1] < qty:
            d = qty - c[1]
            sold[key][0] += d
            sold[key][1] += d * unit
    return {k: v for k, v in sold.items()}


def state(ts, lst):
    return {'ts': ts, 'listings': {str(l['id']): [l['key'], l['qty'], l['unit'], l['tl']] for l in lst}}
