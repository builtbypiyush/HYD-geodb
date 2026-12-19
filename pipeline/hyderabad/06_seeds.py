"""Seed points for micro-areas (same method as Bengaluru 07_seeds.py).

Sources: OSM place points (suburb, quarter, neighbourhood, village, locality, hamlet) inside the city,
snapshot 2026-12-18. Addresses: every OSM object with addr:* tags.
Planned layouts ("families") are split only by their own subdivisions. Hyderabad uses far fewer numbered
subdivisions than Bengaluru: colonies and nagars carry their own names. The ones that do number:
  KPHB Colony (Kukatpally Housing Board) phases, Kavuri Hills phases.
Bare "Phase 3" style names are attached to KPHB by location (all sit inside KPHB, checked by hand).
Subdivisions missing from OSM are inferred from addresses (median of >= 6 addresses naming it, tight spread).
"""
import json, re, math, collections, zlib
import geopandas as gpd
from shapely.geometry import Point, MultiPoint

city = gpd.read_file('build/city_clean.geojson').to_crs(4326).geometry.iloc[0].buffer(0)
PL = {'town': 1, 'suburb': 1, 'quarter': 2, 'neighbourhood': 3, 'village': 3, 'locality': 4, 'hamlet': 4}
P = gpd.read_parquet('build/osm_places.parquet')
P.loc[(P.kind == 'city') & (P['name'] != 'Hyderabad'), 'kind'] = 'town'   # Secunderabad is tagged as a city
P = P[P.kind.isin(PL) & P.within(city)]
A = gpd.read_parquet('build/osm_addr.parquet')
A = A[A.within(city)].copy()
ACOLS = [c for c in ['a_housename', 'a_street', 'a_place', 'a_neighbourhood', 'a_suburb', 'a_full'] if c in A.columns]
A['text'] = A[ACOLS].fillna('').astype(str).agg(', '.join, axis=1).str.replace(r'(,\s*)+', ', ', regex=True).str.strip(', ')
A = A[A.text != '']

ORD = {'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5, 'sixth': 6, 'seventh': 7, 'eighth': 8, 'ninth': 9,
       'i': 1, 'ii': 2, 'iii': 3, 'iv': 4, 'v': 5, 'vi': 6, 'vii': 7, 'viii': 8, 'ix': 9}
def num(s):
    s = s.lower().strip('. ')
    m = re.match(r'(\d+)', s)
    return int(m.group(1)) if m else ORD.get(s)
N = r'(\d{1,2}(?:st|nd|rd|th)?|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|i{1,3}|iv|vi{0,3}|ix)'

FAM = {  # family key -> (display parent, unit word, regex for parent name, unit regex)
    'kphb':  ('KPHB Colony', 'Phase', r'\bk\.?\s?p\.?\s?(h\.?\s?b|b\.?\s?h)\b|kukatpally housing board', 'phase'),
    'kavu':  ('Kavuri Hills', 'Phase', r'kavuri\s?hills', 'phase'),
}

def parse_addr(text):
    t = text.lower()
    for k, (_, _, pr, ur) in FAM.items():
        if not re.search(pr, t):
            continue
        m = re.search(rf'(?:{ur})[\s-]*(?:no\.?\s*)?{N}\b', t) or re.search(rf'\b{N}[\s-]*(?:{ur})\b', t)
        if m:
            n = num(m.group(1))
            if n and n <= 20:
                return k, n
    return None

def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1:'st',2:'nd',3:'rd'}.get(n % 10, 'th')}"
def label(k, n):
    parent, unit, _, _ = FAM[k]
    return f"{parent} {ordinal(n)} {unit}"
def km(a, b, c, d):
    return math.hypot((d - b) * math.cos(math.radians(a)) * 111.32, (c - a) * 111.32)

# families whose subdivisions are (nearly) all present; only these lose their parent point
COMPLETE = set()
GENERIC = [(r'phase[\s-]*(\d{1,2})', 17.484, 78.389, 1.8, 'kphb')]

# ---------- 1. place seeds ----------
seeds = []
for _, p in P.iterrows():
    name = p['name'].strip(); lat, lon = p.geometry.y, p.geometry.x
    fam = parse_addr(name)
    if not fam:
        for rx, la, lo, r, k in GENERIC:
            m = re.fullmatch(rx, name, re.I)
            if m and km(la, lo, lat, lon) < r:
                fam = (k, int(m.group(1))); break
    s = {'name': name, 'lat': lat, 'lon': lon, 'kind': p['kind'].capitalize(), 'rank': PL[p['kind']], 'src': 'osm_place', 'oid': p['oid']}
    if fam:
        k, n = fam
        s.update(fam=k, n=n, label=label(k, n), key=f"{k}:{n}")
    else:
        s.update(fam=None, n=None, label=name, key=f"p:{name.lower()}")
    seeds.append(s)

# ward names are official locality names. Where OSM has no place point of that name within 3 km
# (Kompally is the big one), the ward's own name becomes a seed at the ward's centre.
W = gpd.read_file('build/wards_clean.geojson').to_crs(32644)
wpt = W.geometry.representative_point().to_crs(4326)
def nrm(x): return re.sub(r'[^a-z]', '', x.lower())
added_w = []
for (_, w), pt in zip(W.iterrows(), wpt):
    nm = re.sub(r'\s*\(.*?\)\s*', ' ', w['name']).strip()
    if len(nrm(nm)) < 4 or any(nrm(s['name']) == nrm(nm) and km(pt.y, pt.x, s['lat'], s['lon']) < 3 for s in seeds):
        continue
    s0 = {'name': nm, 'lat': pt.y, 'lon': pt.x, 'kind': 'Ward', 'rank': 2, 'src': 'ward_name', 'oid': w['code'],
          'fam': None, 'n': None, 'label': nm, 'key': f"p:{nm.lower()}"}
    seeds.append(s0); added_w.append(nm)

merged = {}
for s in seeds:
    if s['key'] in merged:
        m = merged[s['key']]; c = m.setdefault('_c', 1) + 1
        m['lat'] = (m['lat'] * (c - 1) + s['lat']) / c; m['lon'] = (m['lon'] * (c - 1) + s['lon']) / c; m['_c'] = c
    else:
        merged[s['key']] = dict(s)
seeds = list(merged.values())

# ---------- 2. infer missing subdivisions from addresses ----------
pois = collections.defaultdict(list)
for _, a in A.iterrows():
    f = parse_addr(a.text)
    if f:
        pois[f].append((a.geometry.y, a.geometry.x))
have = {(s['fam'], s['n']) for s in seeds if s['fam']}
inferred = []
for (k, n), pts in sorted(pois.items()):
    if (k, n) in have or len(pts) < 6:
        continue
    la = sorted(q[0] for q in pts)[len(pts) // 2]; lo = sorted(q[1] for q in pts)[len(pts) // 2]
    spread = sorted(km(la, lo, a, b) for a, b in pts)[len(pts) // 2]
    if spread > 0.9 or not city.contains(Point(lo, la)):
        continue
    inferred.append({'name': label(k, n), 'lat': la, 'lon': lo, 'kind': 'Inferred', 'rank': 3, 'src': f'inferred_from_{len(pts)}_addresses',
                     'fam': k, 'n': n, 'label': label(k, n), 'key': f'{k}:{n}', 'spread_km': round(spread, 2)})
seeds += inferred

# ---------- 3. family footprints: drop parent points and other places inside them ----------
fam_hull = {}
for k in {s['fam'] for s in seeds if s['fam']}:
    pts = [Point(s['lon'], s['lat']) for s in seeds if s['fam'] == k]
    if len(pts) >= 3:
        fam_hull[k] = MultiPoint(pts).convex_hull
dropped, keep = [], []
for s in seeds:
    if s['fam']:
        keep.append(s); continue
    pt = Point(s['lon'], s['lat']); hit = None
    for k, (parent, _, _, _) in FAM.items():
        if k not in COMPLETE:   # family only partly subdivided in OSM: keep its parent point as a catch-all
            continue
        mem = [f for f in seeds if f['fam'] == k]
        if mem and s['name'].lower().replace(' ', '') == parent.lower().replace(' ', '') and \
                min(km(s['lat'], s['lon'], f['lat'], f['lon']) for f in mem) < 2.0:
            hit = k; break
    if not hit:
        for k, h in fam_hull.items():
            if k in COMPLETE and h.buffer(-0.0012).contains(pt):
                near = min(km(s['lat'], s['lon'], f['lat'], f['lon']) for f in seeds if f['fam'] == k)
                if near < 0.7:
                    hit = k; break
    if hit:
        dropped.append((s['name'], FAM[hit][0]))
    else:
        keep.append(s)
seeds = keep

# ---------- 4. parent area for every seed ----------
area_seeds = [s for s in seeds if not s['fam'] and s['rank'] <= 2]
for s in seeds:
    if s['fam']:
        s['area'] = FAM[s['fam']][0]
    elif s['rank'] <= 2:
        s['area'] = s['name']
    else:
        best = min(area_seeds, key=lambda a: km(s['lat'], s['lon'], a['lat'], a['lon']))
        s['area'] = best['name'] if km(s['lat'], s['lon'], best['lat'], best['lon']) < 2.5 else s['name']
for i, s in enumerate(seeds):
    s['id'] = f"M{i:04d}"

# ---------- 5. address satellites (train half) and hold-out (test half) ----------
def norm(x): return re.sub(r'[^a-z0-9]', '', x.lower())
by_key = {s['key']: s for s in seeds}
by_name = {}
for s in seeds:
    if not s['fam']:
        by_name.setdefault(norm(s['name']), []).append(s)
train, test = [], []
for _, a in A.iterrows():
    lat, lon = a.geometry.y, a.geometry.x
    tgt = None
    f = parse_addr(a.text)
    if f:
        tgt = by_key.get(f"{f[0]}:{f[1]}")
    else:
        for part in re.split(r'[,;]', a.text):
            c = by_name.get(norm(part))
            if c and len(norm(part)) >= 5:
                tgt = min(c, key=lambda s: km(lat, lon, s['lat'], s['lon'])); break
    if not tgt or km(lat, lon, tgt['lat'], tgt['lon']) > 1.2:
        continue
    d_own = km(lat, lon, tgt['lat'], tgt['lon'])
    if tgt['fam']:
        sib = [km(lat, lon, s['lat'], s['lon']) for s in seeds if s['fam'] == tgt['fam'] and s is not tgt]
        if sib and d_own > 1.6 * min(sib):
            continue
    elif sum(1 for s in seeds if s is not tgt and km(lat, lon, s['lat'], s['lon']) < d_own) > 2:
        continue
    rec = {'seed': tgt['id'], 'label': tgt['label'], 'fam': tgt['fam'], 'lat': lat, 'lon': lon, 'addr': a.text, 'poi': a['name'] or ''}
    (train if zlib.crc32(a['oid'].encode()) % 2 == 0 else test).append(rec)
json.dump({'train': train, 'test': test}, open('build/address_points.json', 'w'))
json.dump({'seeds': seeds, 'dropped': dropped, 'inferred': inferred}, open('build/seeds.json', 'w'), indent=0, default=str)

byfam = collections.defaultdict(list)
for s in seeds:
    if s['fam']:
        byfam[s['fam']].append((str(s['n']), s['src'][:8]))
print('places in city', len(P), '| addresses', len(A), '| ward-name seeds added', len(added_w), added_w[:25])
print('seeds', len(seeds), '| family subdivisions', sum(len(v) for v in byfam.values()), '| inferred', len(inferred), '| dropped inside families', len(dropped))
for k, v in sorted(byfam.items()):
    print(f"  {FAM[k][0]:<14}", sorted(v, key=lambda x: (len(x[0]), x[0])))
print('inferred:', [(i['label'], i['src'], i['spread_km']) for i in inferred])
print('dropped:', dropped[:30])
print('address points: train', len(train), 'test', len(test), '| subdivision ones', sum(1 for r in train if r['fam']), '/', sum(1 for r in test if r['fam']))
