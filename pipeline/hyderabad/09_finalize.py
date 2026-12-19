"""Simplify micro-areas with shared topology, dissolve Areas, write the web layers and label points."""
import json, os, subprocess
import geopandas as gpd
UTM = 32644
MS = os.environ.get('MAPSHAPER', 'npx mapshaper')
m = gpd.read_file('build/micro_raw.geojson')
m['named'] = m.src != 'fringe_unnamed'
m['area'] = m['area'].fillna(m['name'])
# fringe units renamed after a named site become their own area
site = m.src.str.match(r'osm_(campus|military|industrial|commercial|green|water|residential)$')
m.loc[site, 'area'] = m.loc[site, 'name']
m['unit'] = m.apply(lambda r: r['name'].split()[-1] if r.fam else '', axis=1)
m['short'] = m.apply(lambda r: r['name'][len(r['area']):].strip() if r.fam and r['name'].startswith(r['area']) else r['name'], axis=1)
cols = ['id', 'name', 'short', 'area', 'fam', 'unit', 'named', 'src', 'ward', 'ward_name', 'corp', 'pin', 'area_km2', 'buildings', 'built_share', 'geometry']
m = m[cols]
m.to_file('build/micro_final.geojson', driver='GeoJSON')
subprocess.run(f"{MS} build/micro_final.geojson -snap -clean -simplify interval=6 keep-shapes -o precision=0.00001 web/data/micro.json format=geojson", shell=True, check=True)
subprocess.run(f"{MS} build/micro_final.geojson -snap -clean -dissolve area copy-fields=fam -simplify interval=8 keep-shapes -o precision=0.00001 web/data/areas.json format=geojson", shell=True, check=True)
w = gpd.read_file('web/data/micro.json'); a = gpd.read_file('web/data/areas.json')
lp = lambda g: g.to_crs(UTM).geometry.buffer(0).representative_point().to_crs(4326)
L = {'micro': [[r.id, r['name'], r.short, r.area, bool(r.fam), bool(r.named), round(p.y, 5), round(p.x, 5)] for (_, r), p in zip(w.iterrows(), lp(w))],
     'areas': [[r.area, bool(r.fam), round(p.y, 5), round(p.x, 5)] for (_, r), p in zip(a.iterrows(), lp(a))]}
json.dump(L, open('web/data/micro_labels.json', 'w'), separators=(',', ':'))

# ward / circle / zone / corporation / PIN label points
def pts(f):
    g = gpd.read_file(f'web/data/{f}.json'); return g, lp(g)
wd, wp = pts('wards'); cd, cp = pts('circles'); zd, zp = pts('zones'); kd, kp = pts('corporations'); pd_, pp = pts('pincodes')
labels = {
    'wards': [[r.code, r['name'], r.corp, round(p.y, 5), round(p.x, 5)] for (_, r), p in zip(wd.iterrows(), wp)],
    'circles': [[r.circle, r.zone, r.corp, round(p.y, 5), round(p.x, 5)] for (_, r), p in zip(cd.iterrows(), cp)],
    'zones': [[r.zone, r.corp, round(p.y, 5), round(p.x, 5)] for (_, r), p in zip(zd.iterrows(), zp)],
    'corps': [[r.corp, round(p.y, 5), round(p.x, 5)] for (_, r), p in zip(kd.iterrows(), kp)],
    'pins': [[r.pin, round(p.y, 5), round(p.x, 5)] for (_, r), p in zip(pd_.iterrows(), pp)],
}
json.dump(labels, open('web/data/labels.json', 'w'), separators=(',', ':'))

# communities: which micro-area and area each sits in
c = gpd.read_file('build/communities_raw.geojson')
cpt = gpd.GeoDataFrame(c[['n']], geometry=gpd.points_from_xy([q[1] for q in c.lp], [q[0] for q in c.lp]), crs=4326)
j = gpd.sjoin(cpt, m[['name', 'area', 'geometry']], how='left', predicate='within')
j = j[~j.index.duplicated()]
c['in'] = j['name'].values; c['area'] = j['area'].values
c[['n', 'ha', 'in', 'area', 'src', 'lp', 'geometry']].to_file('web/data/communities.json', driver='GeoJSON', COORDINATE_PRECISION=5)
print('micro', len(w), 'invalid', int((~w.is_valid).sum()), '| areas', len(a), '| planned subdivisions', int((w.fam != '').sum()),
      '| unnamed', int((~w.named).sum()), '| communities', len(c))
subprocess.run("python3 pipeline/hyderabad/03b_fix_valid.py micro areas", shell=True, check=True)
