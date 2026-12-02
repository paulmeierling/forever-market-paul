"""Minimal Blizzard Game Data API client for WoW Forever (stdlib only).

Forever has no realms: auctions live under rulesets in the dynamic-forever-{region} namespace.
  /data/wow/ruleset/index
  /data/wow/ruleset/{id}/auctions/            (trailing slash required) -> house index
  /data/wow/ruleset/{id}/auctions/{house}     -> item auctions
  /data/wow/ruleset/{id}/auctions/{house}/commodities
None of this is documented by Blizzard; it was mapped by the community in Nov 2026.
"""
import base64, gzip, json, time, urllib.error, urllib.parse, urllib.request


class ApiError(Exception):
    def __init__(self, status, url, body=''):
        super().__init__(f'HTTP {status} for {url} {body[:200]}')
        self.status = status


class Blizzard:
    def __init__(self, client_id, client_secret, region='us', timeout=120):
        self.id, self.secret, self.region, self.timeout = client_id, client_secret, region, timeout
        self.host = f'https://{region}.api.blizzard.com'
        self.token, self.token_exp = None, 0
        self.last_modified = {}

    # ---- auth -------------------------------------------------------------
    def _auth(self):
        if self.token and time.time() < self.token_exp - 60:
            return self.token
        basic = base64.b64encode(f'{self.id}:{self.secret}'.encode()).decode()
        req = urllib.request.Request('https://oauth.battle.net/token', data=b'grant_type=client_credentials',
                                     headers={'Authorization': f'Basic {basic}',
                                              'Content-Type': 'application/x-www-form-urlencoded'})
        with urllib.request.urlopen(req, timeout=30) as r:
            tok = json.load(r)
        self.token, self.token_exp = tok['access_token'], time.time() + tok.get('expires_in', 3600)
        return self.token

    # ---- requests ---------------------------------------------------------
    def get(self, path, namespace, params=None, tries=4, if_modified_since=None):
        """GET JSON. Returns (data, last_modified). data is None on 304."""
        q = {'namespace': namespace, 'locale': 'en_US', **(params or {})}
        url = f'{self.host}{path}?{urllib.parse.urlencode(q)}'
        for attempt in range(tries):
            hdr = {'Authorization': f'Bearer {self._auth()}', 'Accept-Encoding': 'gzip'}
            if if_modified_since:
                hdr['If-Modified-Since'] = if_modified_since
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=self.timeout) as r:
                    raw = r.read()
                    if r.headers.get('Content-Encoding') == 'gzip':
                        raw = gzip.decompress(raw)
                    return json.loads(raw), r.headers.get('Last-Modified')
            except urllib.error.HTTPError as e:
                if e.code == 304:
                    return None, if_modified_since
                if e.code == 401:
                    self.token = None
                if e.code in (401, 429, 500, 502, 503, 504) and attempt < tries - 1:
                    time.sleep(2 ** attempt * (3 if e.code == 429 else 1))
                    continue
                raise ApiError(e.code, url, e.read().decode('utf8', 'replace'))
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < tries - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise ApiError(0, url, str(e))

    def dyn(self):
        return f'dynamic-forever-{self.region}'

    def static(self):
        return f'static-forever-{self.region}'

    # ---- auctions ---------------------------------------------------------
    def rulesets(self):
        return self.get('/data/wow/ruleset/index', self.dyn())[0]

    def houses(self, ruleset):
        return self.get(f'/data/wow/ruleset/{ruleset}/auctions/', self.dyn())[0]

    def auctions(self, ruleset, house, since=None):
        return self.get(f'/data/wow/ruleset/{ruleset}/auctions/{house}', self.dyn(), if_modified_since=since)

    def commodities(self, ruleset, house, since=None):
        return self.get(f'/data/wow/ruleset/{ruleset}/auctions/{house}/commodities', self.dyn(), if_modified_since=since)

    # ---- static -----------------------------------------------------------
    def item(self, item_id):
        return self.get(f'/data/wow/item/{item_id}', self.static())[0]

    def recipes(self, professions=None, log=print):
        """Pull Forever recipes (reagents, output) from the static namespace. Slow: one call per recipe."""
        out = []
        idx = self.get('/data/wow/profession/index', self.static())[0]
        for p in idx.get('professions', []):
            if professions and p['name'] not in professions:
                continue
            prof = self.get(f"/data/wow/profession/{p['id']}", self.static())[0]
            for tier in prof.get('skill_tiers', []) or []:
                t = self.get(f"/data/wow/profession/{p['id']}/skill-tier/{tier['id']}", self.static())[0]
                for cat in t.get('categories', []) or []:
                    for rr in cat.get('recipes', []) or []:
                        try:
                            r = self.get(f"/data/wow/recipe/{rr['id']}", self.static())[0]
                        except ApiError as e:
                            log(f"recipe {rr['id']}: {e}")
                            continue
                        item = r.get('crafted_item') or r.get('alliance_crafted_item')
                        if not item or not r.get('reagents'):
                            continue
                        cq = r.get('crafted_quantity') or {}
                        made = cq.get('value') or ((cq.get('minimum', 1) + cq.get('maximum', 1)) / 2)
                        out.append({'prof': p['name'], 'out': item['id'], 'made': made, 'skill': None,
                                    'reag': [[g['reagent']['id'], g['quantity']] for g in r['reagents']],
                                    'src': 'forever-api', 'name': r.get('name')})
                log(f"{p['name']} {tier.get('name')}: {len(out)} recipes so far")
        return out
