"""File-based history. Hourly rows stay local; daily rollups and the latest snapshot are small enough for git."""
import csv, gzip, io, json, os, statistics, time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

HOURLY_COLS = ['ts', 'key', 'item', 'n', 'qty', 'min', 'p10', 'p25', 'p50', 'sold_qty', 'sold_val']
TS, N, QTY, MIN, P25, SOLD = range(6)        # fields of the tuples Store.hourly returns
DAILY_COLS = ['date', 'key', 'item', 'obs', 'min', 'p25', 'qty', 'n', 'sold_qty', 'sold_val']


def day(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime('%Y-%m-%d')


class Store:
    def __init__(self, root):
        self.root = root

    def p(self, *parts):
        path = os.path.join(self.root, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return path

    # ---- json helpers -----------------------------------------------------
    def read_json(self, *parts, default=None):
        path = os.path.join(self.root, *parts)
        if not os.path.exists(path):
            return default
        opener = gzip.open if path.endswith('.gz') else open
        with opener(path, 'rt', encoding='utf8') as f:
            return json.load(f)

    def write_json(self, obj, *parts):
        path = self.p(*parts)
        tmp = path + '.tmp'
        opener = gzip.open if path.endswith('.gz') else open
        with opener(tmp, 'wt', encoding='utf8') as f:
            json.dump(obj, f, separators=(',', ':'))
        os.replace(tmp, path)

    # ---- hourly -----------------------------------------------------------
    def append_hourly(self, house, ts, summary, sales):
        path = self.p('hourly', str(house), f'{day(ts)}.csv.gz')
        new = not os.path.exists(path)
        buf = io.StringIO()
        w = csv.writer(buf)
        if new:
            w.writerow(HOURLY_COLS)
        keys = set(summary) | set(sales)
        for k in sorted(keys):
            s = summary.get(k)
            sq, sv = sales.get(k, (0, 0))
            item = s['item'] if s else int(k.split(':')[0])
            if s:
                w.writerow([ts, k, item, s['n'], s['qty'], round(s['min']), round(s['p10']), round(s['p25']),
                            round(s['p50']), sq, round(sv)])
            else:  # sold out: no listing left
                w.writerow([ts, k, item, 0, 0, '', '', '', '', sq, round(sv)])
        with gzip.open(path, 'at', encoding='utf8') as f:
            f.write(buf.getvalue())

    def hourly(self, house, days=14, now=None):
        """{key: [(ts, n, qty, min, p25, sold_qty), ...] sorted by ts} for the last `days` days.
        Tuples, not dicts: a week of three houses is millions of rows."""
        now = now or time.time()
        cutoff = now - days * 86400
        out = defaultdict(list)
        num = lambda x: float(x) if x not in ('', None) else None
        for d in range(days, -1, -1):
            path = os.path.join(self.root, 'hourly', str(house), f'{day(now - d * 86400)}.csv.gz')
            if not os.path.exists(path):
                continue
            with gzip.open(path, 'rt', encoding='utf8') as f:
                for r in csv.reader(f):
                    if not r or r[0] == 'ts':
                        continue
                    ts = int(r[0])
                    if ts < cutoff:
                        continue
                    out[r[1]].append((ts, int(r[3]), int(r[4]), num(r[5]), num(r[7]), int(r[9] or 0)))
        for rows in out.values():
            rows.sort()
        return out

    def prune_hourly(self, house, keep_days=21, now=None):
        now = now or time.time()
        folder = os.path.join(self.root, 'hourly', str(house))
        if not os.path.isdir(folder):
            return
        cutoff = day(now - keep_days * 86400)
        for f in os.listdir(folder):
            if f[:10] < cutoff:
                os.remove(os.path.join(folder, f))

    # ---- daily rollup (git) -----------------------------------------------
    def rollup_day(self, house, date):
        """Collapse one day's hourly rows into one row per item; rewrite that month's daily file."""
        path = os.path.join(self.root, 'hourly', str(house), f'{date}.csv.gz')
        if not os.path.exists(path):
            return 0
        acc = defaultdict(lambda: {'obs': 0, 'min': [], 'p25': [], 'qty': [], 'n': [], 'sq': 0, 'sv': 0, 'item': 0})
        with gzip.open(path, 'rt', encoding='utf8') as f:
            for r in csv.DictReader(f):
                if r['ts'] == 'ts':
                    continue
                a = acc[r['key']]
                a['item'] = r['item']
                a['sq'] += int(float(r['sold_qty'] or 0))
                a['sv'] += int(float(r['sold_val'] or 0))
                if r['min']:
                    a['obs'] += 1
                    a['min'].append(float(r['min']))
                    a['p25'].append(float(r['p25']))
                    a['qty'].append(float(r['qty']))
                    a['n'].append(float(r['n']))
        mpath = self.p('daily', str(house), f'{date[:7]}.csv.gz')
        rows = []
        if os.path.exists(mpath):
            with gzip.open(mpath, 'rt', encoding='utf8') as f:
                rows = [r for r in csv.DictReader(f) if r['date'] != date]
        for k, a in acc.items():
            rows.append({'date': date, 'key': k, 'item': a['item'], 'obs': a['obs'],
                         'min': round(min(a['min'])) if a['min'] else '',
                         'p25': round(statistics.median(a['p25'])) if a['p25'] else '',
                         'qty': round(statistics.mean(a['qty'])) if a['qty'] else 0,
                         'n': round(statistics.mean(a['n'])) if a['n'] else 0,
                         'sold_qty': a['sq'], 'sold_val': a['sv']})
        rows.sort(key=lambda r: (r['date'], r['key']))
        with gzip.open(mpath + '.tmp', 'wt', encoding='utf8', newline='') as f:
            w = csv.DictWriter(f, DAILY_COLS)
            w.writeheader()
            w.writerows(rows)
        os.replace(mpath + '.tmp', mpath)
        return len(acc)
