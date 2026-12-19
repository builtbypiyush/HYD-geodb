"""Name unnamed fringe land after the large named site that covers most of it (campus, defence land,
industrial estate, reserve forest, lake), and count buildings in every micro-area.

Hyderabad's new outer wards hold large tracts with no named place nearby: the University of Hyderabad,
ICRISAT, defence land, industrial areas, reserve forests, the Osman Sagar and Himayat Sagar catchments.
A unit is renamed when one named polygon covers at least 40% of it. The rest stay "Near X".
"""
import geopandas as gpd, pandas as pd
UTM = 32644
m = gpd.read_file('build/micro_raw.geojson').to_crs(UTM)
n = gpd.read_parquet('build/osm_named.parquet')
n = n[(n['name'] != '') & n.kind.isin(['campus', 'military', 'industrial', 'commercial', 'green', 'water', 'residential'])].to_crs(UTM)
n['geometry'] = n.geometry.buffer(0)
n = n[n.area > 0.1e6]
fr = m[m.src == 'fringe_unnamed'][['id', 'geometry']]
x = gpd.overlay(fr, n[['name', 'kind', 'geometry']], how='intersection', keep_geom_type=True)
x['a'] = x.area
x = x.sort_values('a', ascending=False).drop_duplicates('id').set_index('id')
fa = fr.set_index('id').area
ren = 0
for i in x.index:
    if x.loc[i, 'a'] / fa[i] >= 0.4:
        k = m.id == i
        m.loc[k, 'name'] = x.loc[i, 'name']; m.loc[k, 'src'] = f"osm_{x.loc[i, 'kind']}"; ren += 1
b = gpd.read_parquet('build/osm_buildings.parquet').to_crs(UTM)
j = gpd.sjoin(b[['m2', 'geometry']], m[['id', 'geometry']], how='inner', predicate='within')
cnt = j.groupby('id').size(); m2 = j.groupby('id').m2.sum()
m['buildings'] = m.id.map(cnt).fillna(0).astype(int)
m['built_m2'] = m.id.map(m2).fillna(0).round(0)
m['built_share'] = (m.built_m2 / m.area).round(3)
m.to_crs(4326).to_file('build/micro_raw.geojson', driver='GeoJSON')
fr = m[m.src == 'fringe_unnamed']
print('renamed after named sites', ren)
print('still unnamed', len(fr), 'units', round(fr.area.sum() / 1e6), 'km2 |', int(fr.buildings.sum()), 'of', int(m.buildings.sum()), 'buildings',
      f"({fr.buildings.sum() / m.buildings.sum():.1%})")
print(m[m.src.str.startswith('osm_') & (m.src != 'osm_place')].sort_values('area_km2', ascending=False)[['name', 'src', 'area_km2']].head(15).to_string(index=False))
