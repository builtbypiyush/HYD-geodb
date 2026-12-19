"""Building footprints from the OSM extract: one point per building with its footprint area and levels.
Used to tell built-up land from open land, and later as a demand base for delivery models."""
import json
import numpy as np, pandas as pd, geopandas as gpd
from shapely.geometry import shape
rows = []
with open('osm/all.geojsonl') as fh:
    for line in fh:
        if '"building"' not in line:
            continue
        f = json.loads(line.lstrip('\x1e')); p = f['properties']; g = f['geometry']
        if not p.get('building') or g['type'] not in ('Polygon', 'MultiPolygon'):
            continue
        s = shape(g); c = s.centroid
        lv = p.get('building:levels')
        try:
            lv = float(str(lv).split(';')[0])
        except Exception:
            lv = np.nan
        rows.append((c.x, c.y, s.area, p['building'], lv))
d = pd.DataFrame(rows, columns=['lon', 'lat', 'a_deg', 'btype', 'levels'])
d['m2'] = (d.a_deg * (111320 ** 2) * np.cos(np.radians(d.lat))).round(1)
g = gpd.GeoDataFrame(d.drop(columns='a_deg'), geometry=gpd.points_from_xy(d.lon, d.lat), crs=4326)
g.to_parquet('build/osm_buildings.parquet')
print('buildings', len(g), '| median m2', g.m2.median(), '| with levels', int(g.levels.notna().sum()))
