"""Repair rings that simplification left self-touching, then round to 5 decimals (~1 m)."""
import json, geopandas as gpd
from shapely.validation import make_valid
from shapely import set_precision
import sys
for f in (sys.argv[1:] or ["wards", "circles", "zones", "corporations", "city_outline", "pincodes"]):
    g = gpd.read_file(f"web/data/{f}.json")
    bad = int((~g.is_valid).sum())
    def fix(x):
        x = make_valid(x)
        if x.geom_type == "GeometryCollection":
            from shapely.geometry import MultiPolygon
            ps = [p for p in x.geoms if p.geom_type in ("Polygon", "MultiPolygon")]
            x = ps[0] if len(ps) == 1 else MultiPolygon([q for p in ps for q in (p.geoms if p.geom_type == "MultiPolygon" else [p])])
        return x
    g["geometry"] = g.geometry.apply(fix)
    gj = json.loads(g.to_json(drop_id=True))
    def rnd(c):
        return [rnd(x) for x in c] if isinstance(c[0], list) else [round(c[0], 5), round(c[1], 5)]
    for ft in gj["features"]:
        ft["geometry"]["coordinates"] = rnd(ft["geometry"]["coordinates"])
    json.dump(gj, open(f"web/data/{f}.json", "w"), separators=(",", ":"))
    g2 = gpd.read_file(f"web/data/{f}.json")
    print(f, "fixed", bad, "-> invalid now", int((~g2.is_valid).sum()), "features", len(g2))
