"""Offline end-to-end test: a fake Blizzard API feeds 72 hourly snapshots through scan/report.

Run: python tests/test_sim.py
"""
import os, random, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
TMP = tempfile.mkdtemp(prefix='fm_sim_')
os.environ['FM_ROOT'] = TMP

from fm import cli  # noqa: E402

random.seed(7)
COMMOD = {2318: 90, 2319: 125, 2321: 98, 2997: 570, 4234: 300, 6470: 200, 6471: 1730, 4231: 177}
GEAR = {6468: 23800, 5958: 2050, 6467: 5776, 5965: 5600}
HOUSE_MULT = {110: 1.0, 113: 0.7, 116: 1.25}
START = 1796000000


class Market:
    def __init__(self):
        self.next_id = 1
        self.book = {h: [] for h in HOUSE_MULT}
        for h in HOUSE_MULT:
            for _ in range(6):
                self.post(h)

    def post(self, h):
        for iid, base in list(COMMOD.items()) + list(GEAR.items()):
            mult = HOUSE_MULT[h] * (0.6 if (iid == 6471 and h == 116) else 1)   # PDS cheap in Booty Bay
            for _ in range(random.randint(0, 3)):
                unit = int(base * mult * random.uniform(0.9, 1.4))
                qty = random.choice([1, 5, 20]) if iid in COMMOD else 1
                self.book[h].append({'id': self.next_id, 'item': iid, 'qty': qty, 'unit': unit,
                                     'tl': random.choice(['LONG', 'VERY_LONG']), 'commodity': iid in COMMOD})
                self.next_id += 1

    def hour(self, h, k):
        b = self.book[h]
        b.sort(key=lambda a: a['unit'])
        # buyers take a few of the cheapest per item; some listings age out
        seen = {}
        for a in list(b):
            seen[a['item']] = seen.get(a['item'], 0) + 1
            if seen[a['item']] <= 2 and random.random() < 0.5:
                b.remove(a)
            elif random.random() < 0.03:
                a['tl'] = 'SHORT'
        b[:] = [a for a in b if not (a['tl'] == 'SHORT' and random.random() < 0.5)]
        self.post(h)
        if k == 71 and h == 110:   # planted: cheap belt + heavy leather under vendor price
            self.book[h].append({'id': self.next_id, 'item': 6468, 'qty': 1, 'unit': 11000, 'tl': 'VERY_LONG', 'commodity': False})
            self.book[h].append({'id': self.next_id + 1, 'item': 4234, 'qty': 20, 'unit': 100, 'tl': 'VERY_LONG', 'commodity': True})
            self.next_id += 2

    def dumps(self, h):
        a = [{'id': x['id'], 'item': {'id': x['item']}, 'buyout': x['unit'] * x['qty'], 'quantity': x['qty'],
              'time_left': x['tl']} for x in self.book[h] if not x['commodity']]
        c = [{'id': x['id'], 'item': {'id': x['item']}, 'unit_price': x['unit'], 'quantity': x['qty'],
              'time_left': x['tl']} for x in self.book[h] if x['commodity']]
        return {'auctions': a}, {'auctions': c}


class FakeApi:
    def __init__(self, m):
        self.m, self.cache = m, {}

    def auctions(self, rid, h, since=None):
        return self.cache[h][0], f'hour-{self.k}'

    def commodities(self, rid, h, since=None):
        return self.cache[h][1], f'hour-{self.k}'

    def item(self, item_id):          # Forever's item data: Heavy Leather vendors for 150c
        return {'sell_price': 150 if item_id == 4234 else 0}


def main():
    m = Market()
    api = FakeApi(m)
    cfg = cli.load_config()
    cfg['houses']['horde']['reach'] = True       # exercise all routes in the test
    cfg['sales_valid_from'] = 0
    sv = os.path.join(HERE, 'mock', 'ForeverMarket_test_SV.lua')
    if os.path.exists(sv):
        cfg['saved_variables'] = sv
    cli.client = lambda c: api
    cfg.setdefault('api', {})['client_secret'] = 'test'
    cli.CODE = TMP                            # keep the sell-price cache out of the repo
    import shutil; shutil.copytree(os.path.join(os.path.dirname(HERE), 'data', 'static'), os.path.join(TMP, 'data', 'static'))
    for k in range(72):
        api.k = k
        for h in HOUSE_MULT:
            m.hour(h, k)
            api.cache[h] = m.dumps(h)
        os.environ['FM_NOW'] = str(START + k * 3600)
        cli.cmd_scan(cfg)
    import json
    rep = json.load(open(os.path.join(TMP, 'reports', 'latest.json')))
    types = {i['type'] for i in rep['ideas']}
    print('ideas by type:', {t: sum(i['type'] == t for i in rep['ideas']) for t in types})
    for i in rep['ideas'][:8]:
        print(f"  {i['type']:6} {i['name'][:24]:24} {i['buy_house']:>10}->{i['sell_house']:<10} qty {i['qty']:>3} "
              f"profit {i['profit']:>7} score {i['score']:>7} {i['confidence']}")
    assert 'vendor' in types, 'planted heavy leather under vendor price not found'
    assert any(i['type'] == 'flip' and i['item'] == 6468 for i in rep['ideas']), 'planted cheap belt not found'
    assert any(i['type'] == 'gap' and i['item'] == 6471 and i['buy_house'] == 'blackwater' for i in rep['ideas']) or \
        any(i['type'] == 'gap' and i['item'] == 6471 for i in rep['ideas']), 'PDS house gap not found'
    daily = os.listdir(os.path.join(TMP, 'data', 'daily', '110'))
    assert daily, 'no daily rollup'
    lua = open(os.path.join(TMP, 'reports', 'TradePlan.lua')).read()
    assert lua.startswith('-- generated') and 'ForeverTradePlan' in lua
    print('history hours:', rep['meta']['history_hours'], '| movers:', len(rep['movers']), '| daily files:', daily)
    if cfg.get('saved_variables'):
        for name in ('pnl.md', 'sensecheck.md'):
            assert os.path.exists(os.path.join(TMP, 'reports', name)), name
        print(open(os.path.join(TMP, 'reports', 'pnl.md')).read()[:1400])
        assert os.path.exists(os.path.join(TMP, 'data', 'account', 'trades.csv'))
    print('OK', TMP)


if __name__ == '__main__':
    main()
