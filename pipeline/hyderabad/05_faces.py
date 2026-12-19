"""Cut the city into street blocks (faces of the whole road network) and superblocks (faces of main roads only)."""
import time
import geopandas as gpd
from shapely.ops import polygonize, unary_union
from shapely import set_precision
t = time.time()
UTM = 32644
city = gpd.read_file('build/city_clean.geojson').to_crs(UTM).geometry.iloc[0].buffer(0)
r = gpd.read_parquet('build/roads_clean.parquet').to_crs(UTM)
def faces(lines, name):
    s = lines.intersection(city.buffer(5))
    net = set_precision(unary_union(list(s.values) + [city.boundary]), 0.5)
    fs = [p for p in polygonize(net) if p.area > 20]
    g = gpd.GeoDataFrame(geometry=fs, crs=UTM)
    g = g[g.representative_point().within(city)]
    g.to_parquet(f'build/faces_{name}.parquet')
    print(name, len(g), 'faces, area km2', round(g.area.sum() / 1e6, 1), round(time.time() - t, 1), 's')
faces(r[r.ci <= 4].geometry, 'major')
faces(r.geometry, 'all')
