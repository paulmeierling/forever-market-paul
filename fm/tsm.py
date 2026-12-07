"""TSM's free daily price file for WoW Forever (region-wide: all 15 houses together).

Columns: itemId, name, marketValue, historical, avgSalePrice, saleRate, soldPerDay, updatedAt.
Saved once per TSM update to data/tsm/<date>.csv.gz (git-tracked, ~200 KB a day).
"""
import csv, gzip, io, os, time, urllib.request

URL = 'https://public-data.tradeskillmaster.com/forever/{region}/region/items.csv'


def fetch(root, region='us', min_age_h=6, log=print):
    """Download if the newest stored file is older than min_age_h. Returns the path of the newest file."""
    folder = os.path.join(root, 'tsm')
    os.makedirs(folder, exist_ok=True)
    have = sorted(f for f in os.listdir(folder) if f.endswith('.csv.gz'))
    if have and time.time() - os.path.getmtime(os.path.join(folder, have[-1])) < min_age_h * 3600:
        return os.path.join(folder, have[-1])
    req = urllib.request.Request(URL.format(region=region), headers={'User-Agent': 'forever-market/1.0'})
    with urllib.request.urlopen(req, timeout=60) as r:
        text = r.read().decode('utf8')
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise RuntimeError('TSM file was empty')
    updated = max(r['updatedAt'] for r in rows)[:10]
    path = os.path.join(folder, f'{updated}.csv.gz')
    if not os.path.exists(path):
        with gzip.open(path, 'wt', encoding='utf8', newline='') as f:
            f.write(text)
        log(f'TSM: saved {len(rows)} items updated {updated}')
    else:
        os.utime(path)
    return path


def load(root):
    """{itemId: {name, market, historical, avg_sale, sale_rate, sold_per_day, updated}} from the newest file."""
    folder = os.path.join(root, 'tsm')
    if not os.path.isdir(folder):
        return {}, None
    have = sorted(f for f in os.listdir(folder) if f.endswith('.csv.gz'))
    if not have:
        return {}, None
    out = {}
    with gzip.open(os.path.join(folder, have[-1]), 'rt', encoding='utf8') as f:
        for r in csv.DictReader(f):
            try:
                out[int(r['itemId'])] = {'name': r['name'], 'market': float(r['marketValue'] or 0),
                                         'historical': float(r['historical'] or 0), 'avg_sale': float(r['avgSalePrice'] or 0),
                                         'sale_rate': float(r['saleRate'] or 0), 'sold_per_day': float(r['soldPerDay'] or 0),
                                         'updated': r['updatedAt']}
            except (ValueError, KeyError):
                continue
    return out, have[-1][:10]
