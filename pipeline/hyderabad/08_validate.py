"""Hold-out test: POIs whose street address names a sector/block/stage/phase (or a neighbourhood), never used
in the build, should fall inside the micro-area of that name.
Exact = inside the named polygon. Adjacent = inside a polygon that touches it (a border miss, within a street or two).
"""
import json, collections
import geopandas as gpd
from shapely.geometry import Point

m = gpd.read_file('build/micro_raw.geojson')
T = json.load(open('build/address_points.json'))['test']
S = {s['id']: s for s in json.load(open('build/seeds.json'))['seeds']}
pts = gpd.GeoDataFrame(T, geometry=[Point(r['lon'], r['lat']) for r in T], crs=4326)
j = gpd.sjoin(pts, m[['id', 'name', 'geometry']], how='left', predicate='within')
j = j[~j.index.duplicated()]
mi = m.set_index('id')
touch = {i: set(m[m.touches(g) | m.intersects(g.buffer(0.0003))].id) for i, g in zip(m.id, m.geometry)}

res = collections.defaultdict(lambda: [0, 0, 0])
inferred_fams = {('kphb', 1)}
for _, r in j.iterrows():
    want = r['seed']; got = r['id']
    s = S[want]
    fam = s['fam'] or ''
    grp = 'inferred subdivisions' if (s['fam'], s['n']) in inferred_fams else (('planned: ' + s['area']) if fam else 'neighbourhood names')
    c = res[grp]; c[0] += 1
    if got == want:
        c[1] += 1
    elif isinstance(got, str) and want in touch.get(got, ()):
        c[2] += 1
rows = sorted(res.items(), key=lambda x: (-x[1][0]))
tot = [0, 0, 0]
print(f"{'group':<34}{'n':>5}{'exact':>8}{'exact+adj':>11}")
for g, (n, e, a) in rows:
    print(f"{g:<34}{n:>5}{e / n:>8.0%}{(e + a) / n:>11.0%}")
    if not g.startswith('inferred'):
        tot = [tot[0] + n, tot[1] + e, tot[2] + a]
fam_tot = [sum(v[i] for g, v in res.items() if g.startswith('planned')) for i in range(3)]
print(f"\nplanned layouts (OSM seeds): n={fam_tot[0]} exact {fam_tot[1]/fam_tot[0]:.0%}, exact+adjacent {(fam_tot[1]+fam_tot[2])/fam_tot[0]:.0%}")
print(f"all (excl. inferred):        n={tot[0]} exact {tot[1]/tot[0]:.0%}, exact+adjacent {(tot[1]+tot[2])/tot[0]:.0%}")

# geometry checks
u = m.to_crs(32644)
gba = gpd.read_file('build/city_clean.geojson').to_crs(32644).geometry.iloc[0]
print('\ncoverage of city', f"{u.union_all().intersection(gba).area / gba.area:.4%}", '| units', len(m),
      '| multipart', int((m.geom_type == 'MultiPolygon').sum()), '| unnamed fringe units', int((m.src == 'fringe_unnamed').sum()),
      f"| fringe area {u[m.src == 'fringe_unnamed'].area.sum() / 1e6:.0f} km2")
json.dump({g: v for g, v in res.items()}, open('build/validation.json', 'w'), indent=1)
