"""Trade ideas from current listings + history.

Every idea answers: what to buy, where, up to what unit price, how many, where/for how much to sell,
expected net profit after the AH cut, how long it should take to sell, and a score (~gold per day).
"""
import statistics
from collections import defaultdict

DAY = 86400


# ---------------------------------------------------------------- stats ---
SALES_VALID_FROM = 0 if __import__("os").environ.get("FM_NOW") else 1796443200      # 2026-12-04 23:00 UTC: sales counted before this used a broken estimator


def key_stats(rows, now, sales_haircut):
    """rows: hourly history rows for one key in one house."""
    if not rows:
        return None
    last7 = [r for r in rows if r['ts'] >= now - 7 * DAY and r['p25'] is not None]
    last3 = [r for r in rows if r['ts'] >= now - 3 * DAY and r['p25'] is not None]
    allp = [r for r in rows if r['p25'] is not None]
    srows = [r for r in rows if r['ts'] >= SALES_VALID_FROM]
    span_h = max(1.0, (srows[-1]['ts'] - srows[0]['ts']) / 3600 + 1) if srows else 0
    sold = sum((r['sold_qty'] or 0) for r in srows)
    st = {
        'obs': len(allp),
        'hours': span_h,
        'ref7': statistics.median([r['p25'] for r in last7]) if len(last7) >= 6 else None,
        'ref3': statistics.median([r['p25'] for r in last3]) if len(last3) >= 6 else None,
        'ref14': statistics.median([r['p25'] for r in allp]) if len(allp) >= 12 else None,
        'spd': sold / (span_h / 24) * sales_haircut if span_h >= 12 else None,
    }
    # volatility: coefficient of variation of daily medians of p25
    daily = defaultdict(list)
    for r in allp:
        daily[int(r['ts'] // DAY)].append(r['p25'])
    dm = [statistics.median(v) for v in daily.values()]
    st['vol'] = (statistics.pstdev(dm) / statistics.mean(dm)) if len(dm) >= 3 and statistics.mean(dm) else 0.25
    return st


def reference(st, cur):
    """Fair value: lower of the 7-day and 3-day medians of the 25th-percentile price; else current p25."""
    if st:
        refs = [x for x in (st['ref7'], st['ref3']) if x]
        if refs:
            return min(refs), 'history'
        if st['ref14']:
            return st['ref14'], 'history'
    return (cur['p25'], 'snapshot') if cur else (None, None)


# ---------------------------------------------------------------- ideas ---
class Engine:
    def __init__(self, cfg, items, recipes):
        self.cfg, self.items, self.recipes = cfg, items, recipes
        self.houses = cfg['houses']          # {name: {'id':110, 'cut':0.05, 'reach':True}}
        self.min_profit = cfg.get('min_profit_copper', 300)
        self.min_roi = cfg.get('min_roi', 0.15)
        self.hold = cfg.get('max_hold_days', 3)
        self.haircut = cfg.get('sales_haircut', 0.6)
        bank = cfg.get('bankroll_copper', 300000)
        self.max_cost = bank * cfg.get('max_share_per_idea', 0.15)

    def name(self, item):
        return (self.items.get(str(item)) or {}).get('n') or f'#{item}'

    def build(self, now, cur, listings, hist):
        """cur[house] = summary; listings[house] = list; hist[house] = {key: rows}."""
        stats = {h: {k: key_stats(rows, now, self.haircut) for k, rows in hist.get(h, {}).items()} for h in self.houses}
        self.stats = stats
        books = {h: self._books(listings.get(h, [])) for h in self.houses}
        ideas = []
        for h in self.houses:
            if not self.houses[h].get('reach', True):
                continue
            ideas += self.vendor_floor(h, listings.get(h, []))
            ideas += self.flips(h, cur.get(h, {}), books[h], stats[h])
            ideas += self.crafts(h, cur.get(h, {}), books[h], stats[h])
        ideas += self.house_gaps(cur, books, stats)
        movers = self.movers(cur, stats)
        for i in ideas:
            i['name'] = self.name(i['item'])
        ideas.sort(key=lambda i: -i['score'])
        return ideas, movers

    @staticmethod
    def _books(lst):
        b = defaultdict(list)
        for l in lst:
            if l['unit'] is not None:
                b[l['key']].append((l['unit'], l['qty']))
        for v in b.values():
            v.sort()
        return b

    def _take(self, book, max_unit, qty_cap, cost_cap):
        """Walk the cheapest listings up to max_unit. Returns (qty, cost, worst_unit)."""
        q = c = 0
        worst = None
        for u, n in book:
            if u > max_unit or q >= qty_cap:
                break
            n = min(n, qty_cap - q)
            if c + u * n > cost_cap:
                n = int((cost_cap - c) // u)
                if n <= 0:
                    break
            q, c, worst = q + n, c + u * n, u
        return q, c, worst

    # vendor floor: listings priced under what a vendor pays -------------------
    def vendor_floor(self, h, lst):
        acc = {}
        for l in lst:
            s = (self.items.get(str(l['item'])) or {}).get('s') or 0
            if l['unit'] is None or not s or l['unit'] >= s:
                continue
            a = acc.setdefault(l['item'], {'qty': 0, 'cost': 0, 'max': 0, 'n': 0, 'key': l['key'], 's': s})
            a['qty'] += l['qty']; a['cost'] += l['unit'] * l['qty']; a['max'] = max(a['max'], l['unit']); a['n'] += 1
        out = []
        for item, a in acc.items():
            # stay inside the per-idea budget
            prof = a['s'] * a['qty'] - a['cost']
            if a['cost'] > self.max_cost:
                scale = self.max_cost / a['cost']
                a['qty'], a['cost'], prof = int(a['qty'] * scale), a['cost'] * scale, prof * scale
            if a['qty'] < 1 or prof < self.cfg.get('min_vendor_profit_copper', 50) or prof < a['cost'] * self.cfg.get('min_vendor_roi', 0.08):
                continue
            out.append({'type': 'vendor', 'item': item, 'key': a['key'], 'buy_house': h, 'sell_house': 'vendor',
                        'qty': a['qty'], 'buy_max': round(a['max']), 'cost': round(a['cost']), 'target': a['s'],
                        'profit': round(prof), 'days': 0, 'score': round(prof * 2), 'confidence': 'certain',
                        'why': f"{a['n']} listing(s) up to {a['max']:.0f}c, vendor pays {a['s']}c"})
        return out

    # same-house flips: buy below fair value, relist at fair value --------------
    def _flip(self, kind, item, key, book, buy_h, sell_h, target, st, why_extra=''):
        cut = self.houses[sell_h]['cut']
        net_unit_sale = target * (1 - cut)
        max_unit = min(net_unit_sale - self.min_profit / 5, net_unit_sale / (1 + self.min_roi))
        if max_unit <= 0 or not book or book[0][0] > max_unit:
            return None
        spd = st.get('spd') if st else None
        qty_cap = max(1, int(spd * self.hold)) if spd else self.cfg.get('qty_cap_no_history', 3)
        q, c, worst = self._take(book, max_unit, qty_cap, self.max_cost)
        if not q:
            return None
        profit = net_unit_sale * q - c
        if profit < self.min_profit:
            return None
        days = q / spd if spd else None
        vol = st['vol'] if st else 0.25
        fill = min(1, spd * self.hold / q) if spd else 0.3
        score = profit * fill / (1 + vol) / max(1, days or self.hold)
        conf = 'history' if (st and st.get('ref7')) else 'thin'
        return {'type': kind, 'item': item, 'key': key, 'buy_house': buy_h, 'sell_house': sell_h, 'qty': q,
                'buy_max': round(worst), 'cost': round(c), 'target': round(target), 'profit': round(profit),
                'days': round(days, 1) if days else None, 'spd': round(spd, 1) if spd else None,
                'score': round(score), 'confidence': conf, 'why': why_extra}

    def flips(self, h, cur, books, stats):
        out = []
        for key, s in cur.items():
            st = stats.get(key)
            ref, src = reference(st, s)
            if not ref or src != 'history':
                continue   # same-house flips need history; a snapshot alone just echoes itself
            if s['n'] < self.cfg.get('flip_min_listings', 8):
                continue   # a handful of listings: the 'fair value' is just someone's asking price
            meta = self.items.get(str(s['item'])) or {}
            if meta.get('s') and ref > 40 * meta['s'] and ref > 50000:
                continue   # far above vendor value on a thin item: troll pricing
            # target: fair value, but not above the next real listing after what we buy
            idea = self._flip('flip', s['item'], key, books.get(key, []), h, h, ref * 0.97, st,
                              f'fair value {ref:.0f}c (median of 25th pct), cheapest {s["min"]:.0f}c')
            if idea:
                out.append(idea)
        return out

    # cross-house: buy where cheap, sell where dear ----------------------------
    def house_gaps(self, cur, books, stats):
        out = []
        reach = [h for h in self.houses if self.houses[h].get('reach', True)]
        min_listings = self.cfg.get('gap_min_listings', 3)
        min_spd = self.cfg.get('gap_min_sold_per_day', 0.5)
        for src in reach:
            for dst in reach:
                if src == dst:
                    continue
                for key, s_dst in cur.get(dst, {}).items():
                    book = books[src].get(key)
                    if not book:
                        continue
                    st = stats[dst].get(key)
                    has_hist = bool(st and st.get('ref7'))
                    spd = st.get('spd') if st else None
                    if has_hist:
                        if not spd or spd < min_spd:
                            continue        # it doesn't actually sell there
                    elif self.cfg.get('require_history', True) or s_dst['n'] < min_listings:
                        continue            # no sales seen yet: listings are only asking prices
                    ref, _ = reference(st, s_dst)
                    target = min(ref or s_dst['p25'], s_dst['min'] if has_hist else s_dst['p25']) * 0.99
                    # sanity cap: no more than 3x what the item costs in the other houses
                    others = [cur[h][key]['p25'] for h in self.houses if h != dst and key in cur.get(h, {})]
                    if others:
                        target = min(target, 3 * min(others))
                    idea = self._flip('gap', s_dst['item'], key, book, src, dst, target, st,
                                      f'{dst}: {s_dst["n"]} listed, 25th pct {s_dst["p25"]:.0f}c; {src} from {book[0][0]:.0f}c')
                    if idea:
                        if not has_hist:
                            idea['confidence'] = 'no sales data yet'
                            idea['score'] = round(idea['score'] * 0.3)
                        idea['route'] = self.cfg.get('routes', {}).get(f'{src}>{dst}', 'carry it yourself')
                        out.append(idea)
        return out

    # crafting -------------------------------------------------------------------
    def crafts(self, h, cur, books, stats):
        out = []
        profs = self.cfg.get('professions', {})          # {'Leatherworking': 142}
        known = self.cfg.get('_known_outputs') if self.cfg.get('craft_known_only') else None
        for r in self.recipes:
            if known and r['out'] not in known:
                continue
            skill = profs.get(r['prof'])
            if skill is None or (r.get('skill') or 0) > skill + self.cfg.get('craft_skill_lookahead', 0):
                continue
            meta = self.items.get(str(r['out'])) or {}
            if meta.get('b') == 1:      # binds on pickup: cannot be sold
                continue
            outk = str(r['out'])
            s = cur.get(outk)
            if not s:
                continue
            st = stats.get(outk)
            ref, src = reference(st, s)
            if not ref or (src != 'history' and self.cfg.get('require_history', True)):
                continue
            if self.cfg.get('require_history', True) and not (st and st.get('spd')):
                continue                    # no evidence anyone buys it
            cost, missing, parts = 0, [], []
            for rid, n in r['reag']:
                v = (self.items.get(str(rid)) or {}).get('v')
                q, c, _ = self._take(books.get(str(rid), []), 10 ** 12, n, 10 ** 12)
                ah = c / q if q >= n else None
                unit = min(x for x in (ah, v) if x) if (ah or v) else None
                if unit is None:
                    missing.append(self.name(rid))
                    continue
                cost += unit * n
                parts.append(f'{n}x {self.name(rid)} @{unit:.0f}c{" (vendor)" if v and unit == v else ""}')
            if missing:
                continue
            made = r.get('made') or 1
            net = ref * 0.97 * made * (1 - self.houses[h]['cut'])
            profit = net - cost
            if profit < self.min_profit or profit < cost * self.min_roi:
                continue
            spd = st.get('spd') if st else None
            vol = st['vol'] if st else 0.25
            n_craft = max(1, min(int(spd * self.hold) if spd else 1, int(self.max_cost // max(cost, 1))))
            out.append({'type': 'craft', 'item': r['out'], 'key': outk, 'buy_house': h, 'sell_house': h,
                        'qty': n_craft, 'buy_max': None, 'cost': round(cost * n_craft), 'target': round(ref * 0.97),
                        'profit': round(profit * n_craft), 'days': round(n_craft / spd, 1) if spd else None,
                        'spd': round(spd, 1) if spd else None,
                        'score': round(profit * n_craft * (min(1, spd * self.hold / n_craft) if spd else .3) / (1 + vol)),
                        'confidence': 'history' if src == 'history' else 'thin', 'why': '; '.join(parts),
                        'prof': r['prof'], 'recipe_src': r.get('src'), 'reagents': [rid for rid, _ in r['reag']]})
        return out

    # movers: information, not trades --------------------------------------------
    def movers(self, cur, stats):
        out = []
        for h in self.houses:
            for key, s in cur.get(h, {}).items():
                st = stats[h].get(key)
                if not st or not st.get('ref7') or not st.get('spd') or st['spd'] < 1:
                    continue
                chg = s['p25'] / st['ref7'] - 1
                if abs(chg) >= self.cfg.get('mover_threshold', 0.25):
                    out.append({'house': h, 'item': s['item'], 'name': self.name(s['item']), 'now': round(s['p25']),
                                'ref7': round(st['ref7']), 'change': round(chg, 3), 'spd': round(st['spd'], 1),
                                'listed': s['qty']})
        out.sort(key=lambda m: -abs(m['change']) * m['spd'])
        return out[:50]
