"""forever-market command line.

  python -m fm check        test credentials, list rulesets and your ruleset's houses
  python -m fm scan         fetch every configured house, store history, rebuild the report
  python -m fm report       rebuild the report from stored history (no API calls)
  python -m fm recipes     pull Forever recipes for your professions from the API (once, slow)
  python -m fm sync         commit data/daily, data/latest and reports to git and push
  python -m fm hourly       scan + sync (what the scheduled task runs)
"""
import gzip, json, os, subprocess, sys, time, tomllib
from datetime import datetime, timezone

from . import report, snapshot
from .blizzard import ApiError, Blizzard
from .signals import Engine
from .store import Store, day


def fm_now():
    return float(os.environ.get('FM_NOW') or time.time())

CODE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.environ.get('FM_ROOT', CODE)


def load_config():
    cfg = {}
    for name in ('config.toml', 'config.local.toml'):
        path = os.path.join(CODE, name)
        if os.path.exists(path):
            with open(path, 'rb') as f:
                _merge(cfg, tomllib.load(f))
    env = {'client_id': os.environ.get('BLIZZARD_CLIENT_ID'), 'client_secret': os.environ.get('BLIZZARD_CLIENT_SECRET')}
    cfg.setdefault('api', {}).update({k: v for k, v in env.items() if v})
    return cfg


def _merge(a, b):
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            _merge(a[k], v)
        else:
            a[k] = v


def static():
    with gzip.open(os.path.join(CODE, 'data', 'static', 'items.json.gz'), 'rt', encoding='utf8') as f:
        items = json.load(f)
    with gzip.open(os.path.join(CODE, 'data', 'static', 'recipes.json.gz'), 'rt', encoding='utf8') as f:
        recipes = json.load(f)
    extra = os.path.join(CODE, 'data', 'static', 'recipes_forever.json')
    if os.path.exists(extra):           # hand-checked Forever recipes override everything
        with open(extra, encoding='utf8') as f:
            over = {(r['prof'], r['out']): r for r in json.load(f)}
        recipes = [r for r in recipes if (r['prof'], r['out']) not in over] + list(over.values())
    return items, recipes


def client(cfg):
    a = cfg.get('api', {})
    if not a.get('client_id') or not a.get('client_secret'):
        sys.exit('No API credentials: put client_id and client_secret under [api] in config.local.toml')
    return Blizzard(a['client_id'], a['client_secret'], a.get('region', 'us'))


def log(msg):
    os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
    line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(os.path.join(ROOT, 'data', 'scan.log'), 'a', encoding='utf8') as f:
        f.write(line + '\n')


# ------------------------------------------------------------------ commands
def cmd_check(cfg):
    b = client(cfg)
    rs = b.rulesets()
    print('Rulesets:', json.dumps(rs.get('rulesets', rs), indent=1)[:1500])
    rid = cfg.get('ruleset', 1)
    idx = b.houses(rid)
    print(f'\nHouses under ruleset {rid}:')
    for h in idx.get('auctions', []):
        print(f"  {h.get('id'):>4}  {h.get('name')}")
    print('\nConfigured houses:', {k: v['id'] for k, v in cfg['houses'].items()})


def cmd_scan(cfg):
    b, st = client(cfg), Store(os.path.join(ROOT, 'data'))
    rid, now = cfg.get('ruleset', 1), int(fm_now())
    meta = st.read_json('meta.json', default={}) or {}
    cur, lst_all, counts = {}, {}, {}
    for name, h in cfg['houses'].items():
        hid = h['id']
        lm = meta.get('last_modified', {}).get(str(hid), {})
        try:
            a, a_lm = b.auctions(rid, hid, lm.get('a'))
            c, c_lm = b.commodities(rid, hid, lm.get('c'))
        except ApiError as e:
            log(f'{name} ({hid}): {e}')
            continue
        if a is None and c is None:
            log(f'{name} ({hid}): no new snapshot since {lm.get("a")}')
            continue
        prev = st.read_json('state', f'{hid}.json.gz')
        if a is None or c is None:         # one half unchanged: reuse the stored raw half
            raw = st.read_json('state', f'{hid}.raw.json.gz', default={}) or {}
            a = a if a is not None else raw.get('a')
            c = c if c is not None else raw.get('c')
        st.write_json({'a': a, 'c': c}, 'state', f'{hid}.raw.json.gz')
        lst = snapshot.listings(a, c, cfg.get('auction_buyout_is_total', True))
        summ = snapshot.summarise(lst)
        cur_state = snapshot.state(now, lst)
        sales = snapshot.infer_sales(prev, cur_state)
        st.append_hourly(hid, now, summ, sales)
        st.write_json(cur_state, 'state', f'{hid}.json.gz')
        st.write_json({'ts': now, 'house': name, 'id': hid, 'items': summ}, 'latest', f'{name}.json.gz')
        meta.setdefault('last_modified', {})[str(hid)] = {'a': a_lm, 'c': c_lm}
        cur[name], lst_all[name], counts[name] = summ, lst, len(lst)
        log(f'{name} ({hid}): {len(lst)} listings, {len(summ)} items, {sum(v[0] for v in sales.values())} units sold since last scan')
        # roll up finished days into the git-tracked daily files
        done = meta.setdefault('rolled', {}).setdefault(str(hid), '')
        yday = day(now - 86400)
        if done < yday:
            st.rollup_day(hid, yday)
            meta['rolled'][str(hid)] = yday
        st.prune_hourly(hid, cfg.get('keep_hourly_days', 21), now)
    st.write_json(meta, 'meta.json')
    if cur:
        build_report(cfg, now, cur, lst_all)
    return bool(cur)


def build_report(cfg, now=None, cur=None, lst_all=None):
    st = Store(os.path.join(ROOT, 'data'))
    now = now or int(fm_now())
    items, recipes = static()
    if cur is None:                         # report-only: rebuild from stored state
        cur, lst_all = {}, {}
        for name, h in cfg['houses'].items():
            raw = st.read_json('state', f"{h['id']}.raw.json.gz")
            if raw:
                lst_all[name] = snapshot.listings(raw.get('a'), raw.get('c'), cfg.get('auction_buyout_is_total', True))
                cur[name] = snapshot.summarise(lst_all[name])
    hist = {name: st.hourly(h['id'], 14, now) for name, h in cfg['houses'].items()}
    eng = Engine(cfg, items, recipes)
    ideas, movers = eng.build(now, cur, lst_all, hist)
    hours = max((len({r['ts'] for rows in hh.values() for r in rows}) for hh in hist.values()), default=0)
    meta = {'ts': now, 'listings': {h: len(v) for h, v in lst_all.items()}, 'history_hours': hours,
            'bankroll': cfg.get('bankroll_copper', 0), 'max_cost': eng.max_cost}
    report.write_all(ROOT, ideas, movers, meta, cfg.get('addon_dir'))
    log(f'report: {len(ideas)} ideas, {len(movers)} movers')


def cmd_sync(cfg):
    if not cfg.get('git', {}).get('push', False):
        return
    paths = ['data/daily', 'data/latest', 'reports']
    run = lambda *a: subprocess.run(['git', *a], cwd=CODE, capture_output=True, text=True)
    run('add', *paths)
    if run('diff', '--cached', '--quiet').returncode == 0:
        return
    run('commit', '-m', f'snapshot {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC')
    r = run('push')
    log('git push ' + ('ok' if r.returncode == 0 else 'failed: ' + r.stderr.strip()[:200]))


def main(argv=None):
    argv = argv or sys.argv[1:]
    cmd = argv[0] if argv else 'help'
    cfg = load_config()
    if cmd == 'check':
        cmd_check(cfg)
    elif cmd == 'scan':
        cmd_scan(cfg)
    elif cmd == 'report':
        build_report(cfg)
    elif cmd == 'recipes':
        rs = client(cfg).recipes(set(cfg.get('professions', {})), log)
        with open(os.path.join(CODE, 'data', 'static', 'recipes_api.json'), 'w', encoding='utf8') as f:
            json.dump(rs, f, indent=0)
        log(f'saved {len(rs)} Forever recipes')
    elif cmd == 'sync':
        cmd_sync(cfg)
    elif cmd == 'hourly':
        if cmd_scan(cfg):
            cmd_sync(cfg)
    else:
        print(__doc__)


if __name__ == '__main__':
    main()
