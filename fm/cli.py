"""forever-market command line.

  python -m fm check        test credentials, list rulesets and your ruleset's houses
  python -m fm scan         fetch every configured house, store history, rebuild the report
  python -m fm report       rebuild the report from stored history (no API calls)
  python -m fm probe [ids]  show items in every house of every ruleset (maps houses to the game)
  python -m fm recipes     pull Forever recipes for your professions from the API (once, slow)
  python -m fm sync         commit data/daily, data/latest and reports to git and push
  python -m fm hourly       scan + sync (what the scheduled task runs)
"""
import gzip, json, os, subprocess, sys, time, tomllib
from datetime import datetime, timezone

from . import account, align, report, snapshot, tsm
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
                text = f.read().decode('utf-8-sig')      # PowerShell writes a byte-order mark
            _merge(cfg, tomllib.loads(text))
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


def cmd_probe(cfg, ids):
    """Show the given items' commodity and item listings in every house of every ruleset, to map houses to the game."""
    b = client(cfg)
    seen = set()
    for rid in (cfg.get('ruleset', 1),):   # every ruleset lists the same 15 houses
        try:
            idx = b.houses(rid)
        except ApiError as e:
            print(f'ruleset {rid}: {e}'); continue
        for h in idx.get('auctions', []):
            hid = h.get('id')
            for kind, fetch in (('commodities', b.commodities),):
                try:
                    data, lm = fetch(rid, hid)
                except ApiError as e:
                    print(f'  ruleset {rid} house {hid} {kind}: {e.status}'); continue
                rows = (data or {}).get('auctions') or []
                sig = (kind, len(rows), lm)
                dup = ' (same as an earlier house)' if sig in seen else ''
                seen.add(sig)
                for i in ids:
                    mine = [r for r in rows if r['item']['id'] == i]
                    if mine:
                        units = lambda r: r.get('unit_price') or (r.get('buyout') or 0) / (r.get('quantity') or 1)
                        mine.sort(key=units)
                        print(f"ruleset {rid:>2} house {hid:>4} {h.get('name', '')[:28]:28} {kind:11} item {i}: "
                              f"{sum(r.get('quantity', 1) for r in mine):>6} units, cheapest {units(mine[0]):.0f}c "
                              f"x{mine[0].get('quantity', 1)}, next {[round(units(r)) for r in mine[1:4]]}{dup}  [{lm}]")
            sys.stdout.flush()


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
    try:
        tsm.fetch(os.path.join(ROOT, 'data'), cfg.get('api', {}).get('region', 'us'), log=log)
    except Exception as e:
        log(f'TSM download failed: {e}')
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
    # your account (from the addon's saved file): bankroll, skills, holdings, trades, gold
    acct = None
    try:
        acct = account.load(cfg)
    except Exception as e:                  # a half-written file while the game saves: try again next hour
        log(f'account: could not read saved variables ({e})')
    run_cfg = dict(cfg)
    if acct:
        account.store(os.path.join(ROOT, 'data'), acct)
        if cfg.get('bankroll_from_gold', True) and acct['gold']:
            run_cfg['bankroll_copper'] = acct['gold']
        profs = dict(cfg.get('professions', {}))
        for prof, rank in acct['skills'].items():
            if prof in profs or prof in ('Leatherworking', 'Tailoring', 'Blacksmithing', 'Alchemy', 'Engineering', 'Enchanting',
                                         'Cooking', 'First Aid', 'Jewelcrafting', 'Inscription'):
                profs[prof] = rank
        run_cfg['professions'] = profs
        run_cfg['_known_outputs'] = acct['known_outputs']
        for i, n in acct['names'].items():
            items.setdefault(str(i), {})['n'] = items.get(str(i), {}).get('n') or n
        for i, sp in acct['sell'].items():           # vendor prices read in game are the truth
            items.setdefault(str(i), {})['s'] = sp
            items[str(i)]['s_ok'] = True
    hist = {name: st.hourly(h['id'], 14, now) for name, h in cfg['houses'].items()}
    eng = Engine(run_cfg, items, recipes)
    ideas, movers = eng.build(now, cur, lst_all, hist)
    # vendor-floor ideas rest on the vendor price: confirm each one against Forever's own item data
    if verify_sell_prices(cfg, items, [i['item'] for i in ideas if i['type'] == 'vendor']):
        ideas, movers = eng.build(now, cur, lst_all, hist)
    ideas = [i for i in ideas if i['type'] != 'vendor' or (items.get(str(i['item'])) or {}).get('s_ok')]
    prices, unnamed = price_table(eng, cur, ideas, acct, items)
    hours = max((len({r[0] for rows in hh.values() for r in rows}) for hh in hist.values()), default=0)
    meta = {'ts': now, 'listings': {h: len(v) for h, v in lst_all.items()}, 'history_hours': hours,
            'bankroll': run_cfg.get('bankroll_copper', 0), 'max_cost': eng.max_cost,
            'reach_horde': cfg['houses'].get('horde', {}).get('reach', False), 'unnamed': unnamed[:300]}
    extra = {}
    if acct:
        trades = account.all_trades(os.path.join(ROOT, 'data'))
        extra['pnl.md'] = account.pnl_markdown(trades, account.gold_history(os.path.join(ROOT, 'data')), report.money, now)
        extra['sensecheck.md'] = account.spotchecks(os.path.join(ROOT, 'data'), acct, cfg['houses'], hist, report.money)
    try:
        tsm_items, tsm_date = tsm.load(os.path.join(ROOT, 'data'))
        extra['alignment.md'], _ = align.report(acct, hist, cfg['houses'], tsm_items, tsm_date, cur, eng.stats)
    except Exception:
        import traceback
        log('alignment report failed:\n' + traceback.format_exc())
    report.write_all(ROOT, ideas, movers, meta, cfg.get('addon_dir'), prices, extra)
    log(f'report: {len(ideas)} ideas, {len(movers)} movers, {len(prices)} prices' + (f", {len(acct['trades'])} trades in the addon" if acct else ''))


def verify_sell_prices(cfg, items, ids):
    """Look up sell prices in the Forever API (cached). Returns True if any price changed."""
    path = os.path.join(CODE, 'data', 'static', 'sell_prices.json')
    cache = {}
    if os.path.exists(path):
        with open(path, encoding='utf8') as f:
            cache = json.load(f)
    todo = [i for i in dict.fromkeys(ids) if str(i) not in cache and not (items.get(str(i)) or {}).get('s_ok')]
    if todo and cfg.get('api', {}).get('client_secret'):
        b = client(cfg)
        for i in todo[:200]:
            try:
                d = b.item(i)
                cache[str(i)] = d.get('sell_price')
            except ApiError as e:
                cache[str(i)] = None if e.status == 404 else cache.get(str(i))
        with open(path, 'w', encoding='utf8') as f:
            json.dump(cache, f)
    changed = False
    for k, sp in cache.items():
        it = items.setdefault(k, {})
        if it.get('s_ok'):
            continue                        # the addon already read it in game
        if sp is None:
            continue                        # unknown to the API: idea stays unconfirmed and is dropped
        if it.get('s') != sp:
            changed = True
        it['s'], it['s_ok'] = sp, True
    return changed


def price_table(eng, cur, ideas, acct, items, top_n=400):
    """Fair value, cheapest listing and sold/day per house for the items the addon needs to show."""
    want = {i['item'] for i in ideas[:80]}
    for i in ideas[:80]:
        want.update(i.get('reagents') or [])
    if acct:
        want.update(acct['held']); want.update(acct['lots'])
    for h, stats in eng.stats.items():
        ranked = sorted(((st.get('spd') or 0, k) for k, st in stats.items() if st and ':' not in k), reverse=True)[:top_n]
        want.update(int(k) for _, k in ranked)
    from .signals import reference
    out = {}
    for item in want:
        k = str(item)
        per = {}
        for h in eng.houses:
            s = cur.get(h, {}).get(k)
            st = eng.stats.get(h, {}).get(k)
            ref, _ = reference(st, s)
            if ref or s:
                per[h] = {x: y for x, y in (('f', round(ref) if ref else None), ('m', round(s['min']) if s else None),
                                            ('s', round(st['spd'], 1) if st and st.get('spd') else None)) if y is not None}
        if per:
            out[item] = per
    unnamed = sorted(i for i in set(out) | {i['item'] for i in ideas} if not (items.get(str(i)) or {}).get('n'))
    return out, unnamed


def cmd_sync(cfg):
    if not cfg.get('git', {}).get('push', False):
        return
    paths = ['data/daily', 'data/latest', 'data/tsm', 'reports']
    run = lambda *a: subprocess.run(['git', *a], cwd=CODE, capture_output=True, text=True)
    run('add', '--', *[p for p in paths + ['data/account'] if os.path.exists(os.path.join(CODE, p))])
    if run('diff', '--cached', '--quiet').returncode == 0:
        return
    run('commit', '-m', f'snapshot {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC')
    r = run('push')
    log('git push ' + ('ok' if r.returncode == 0 else 'failed: ' + r.stderr.strip()[:200]))


def self_update():
    """Pull code fixes from GitHub before the hourly run; restart once if the code changed."""
    git = lambda *a: subprocess.run(['git', *a], cwd=CODE, capture_output=True, text=True)
    before = git('rev-parse', 'HEAD').stdout.strip()
    r = git('pull', '--rebase', '--autostash', '-q')
    if r.returncode != 0:
        log('git pull failed: ' + (r.stderr or r.stdout).strip()[:300])
        git('rebase', '--abort')
        return False
    after = git('rev-parse', 'HEAD').stdout.strip()
    if after != before:
        log(f'updated code {before[:7]} -> {after[:7]}')
        return True
    return False


def main(argv=None):
    argv = argv or sys.argv[1:]
    cmd = argv[0] if argv else 'help'
    try:
        _main(cmd, argv)
    except SystemExit:
        raise
    except Exception:
        import traceback
        log(f'ERROR in {cmd}:\n' + traceback.format_exc())
        raise


def _main(cmd, argv):
    if cmd == 'hourly' and '--no-update' not in argv and load_config().get('git', {}).get('push', False):
        if self_update():                    # new code: run it in a fresh process
            sys.exit(subprocess.call([sys.executable, '-m', 'fm', 'hourly', '--no-update'], cwd=CODE))
    cfg = load_config()
    if cmd == 'hourly' and not cfg.get('hourly_enabled', True):
        return                               # switched off: do nothing (no download, no processing)
    if cmd == 'check':
        cmd_check(cfg)
    elif cmd == 'scan':
        cmd_scan(cfg)
    elif cmd == 'report':
        build_report(cfg)
    elif cmd == 'probe':
        cmd_probe(cfg, [int(x) for x in argv[1:]] or [279968, 2452])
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
