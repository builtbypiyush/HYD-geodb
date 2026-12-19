"""Split the Hyderabad OpenStreetMap extract into the layers the rest of the pipeline uses.

Input:  osm/all.geojsonl  (osmium export of a 78.13,17.08 to 78.84,17.75 box cut from Geofabrik's
        India Southern Zone extract, replication timestamp 2026-12-18T21:21Z, ODbL)
        Made with:
          osmium extract -b 78.13,17.08,78.84,17.75 -s smart southern-zone-latest.osm.pbf -o hyderabad.osm.pbf
          osmium tags-filter hyderabad.osm.pbf w/highway nw/place nwr/landuse nwr/natural nwr/water nwr/leisure \
            nwr/amenity nwr/shop nwr/building nwr/addr:street nwr/addr:housename nwr/railway nwr/public_transport \
            nwr/tourism nwr/office nwr/boundary=protected_area -o filt.osm.pbf
          osmium export filt.osm.pbf -f geojsonseq -c export.json -o all.geojsonl
Output (build/): osm_roads, osm_places, osm_named (named polygons: residential, buildings, water, green),
                 osm_pois (named points), osm_addr (anything with an address), osm_buildings_count.json
"""
import json, sys, collections
import geopandas as gpd
from shapely.geometry import shape

SRC = sys.argv[1] if len(sys.argv) > 1 else "osm/all.geojsonl"
OUT = "build"
city = gpd.read_file(f"{OUT}/city_clean.geojson").to_crs(32644).geometry.iloc[0]
box = gpd.GeoSeries([city.buffer(1500)], crs=32644).to_crs(4326).iloc[0]
minx, miny, maxx, maxy = box.bounds

ROAD = {"motorway", "trunk", "primary", "secondary", "tertiary", "residential", "living_street", "unclassified",
        "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link", "service"}
PLACE = {"city", "town", "suburb", "quarter", "neighbourhood", "village", "hamlet", "locality", "isolated_dwelling"}
ADDR = ("addr:street", "addr:housename", "addr:housenumber", "addr:suburb", "addr:city", "addr:postcode",
        "addr:place", "addr:neighbourhood", "addr:district", "addr:full")

roads, places, named, pois, addr = [], [], [], [], []
nb = collections.Counter()
with open(SRC) as fh:
    for line in fh:
        f = json.loads(line.lstrip("\x1e"))
        p, g = f["properties"], f["geometry"]
        t = g["type"]
        c = g["coordinates"]
        # cheap box test on the first coordinate
        xy = c if t == "Point" else c[0] if t == "LineString" else c[0][0] if t == "Polygon" else c[0][0][0]
        if not (minx <= xy[0] <= maxx and miny <= xy[1] <= maxy):
            continue
        oid = f"{p.get('@type','?')[0]}{p.get('@id')}"
        name = (p.get("name:en") or p.get("name") or "").strip()
        hw = p.get("highway")
        if t == "LineString" and hw in ROAD:
            roads.append({"oid": oid, "cls": hw, "name": name, "ref": p.get("ref", ""), "geometry": shape(g)})
            continue
        if p.get("building"):
            nb[p["building"]] += 1
        a = {k.split(":", 1)[1]: p[k] for k in ADDR if p.get(k)}
        if p.get("place") in PLACE and name:
            places.append({"oid": oid, "kind": p["place"], "name": name, "name_te": p.get("name:te", ""),
                           "geometry": shape(g).representative_point() if t != "Point" else shape(g),
                           "poly": t in ("Polygon", "MultiPolygon")})
        kind = None
        if p.get("landuse") in ("residential",) and name:
            kind = "residential"
        elif p.get("building") in ("apartments", "residential", "house", "yes", "dormitory") and name and t != "Point":
            kind = "building_named"
        elif p.get("natural") == "water" or p.get("water") or p.get("landuse") in ("reservoir", "basin"):
            kind = "water"
        elif p.get("leisure") in ("park", "garden", "golf_course", "nature_reserve", "recreation_ground") or \
                p.get("landuse") in ("forest", "recreation_ground", "grass", "village_green") or \
                p.get("boundary") == "protected_area" or p.get("natural") in ("wood", "scrub"):
            kind = "green"
        elif p.get("amenity") in ("university", "college", "hospital", "school") and t != "Point" and name:
            kind = "campus"
        elif p.get("landuse") in ("military", "industrial", "commercial", "retail") and t != "Point":
            kind = p["landuse"]
        if kind and t in ("Polygon", "MultiPolygon"):
            named.append({"oid": oid, "kind": kind, "name": name,
                          "sub": p.get("water") or p.get("leisure") or p.get("landuse") or p.get("natural") or p.get("building") or p.get("amenity") or "",
                          "geometry": shape(g)})
        if name and (p.get("amenity") or p.get("shop") or p.get("tourism") or p.get("office") or p.get("railway") in ("station", "halt")
                     or p.get("public_transport") == "station" or p.get("leisure") or p.get("building")):
            pois.append({"oid": oid, "name": name, "amenity": p.get("amenity", ""), "shop": p.get("shop", ""),
                         "railway": p.get("railway", ""), "station": p.get("station", ""), "leisure": p.get("leisure", ""),
                         "building": p.get("building", ""), "tourism": p.get("tourism", ""),
                         "geometry": shape(g) if t == "Point" else shape(g).representative_point()})
        if a:
            addr.append({"oid": oid, "name": name, **{f"a_{k}": v for k, v in a.items()},
                         "geometry": shape(g) if t == "Point" else shape(g).representative_point()})


def save(rows, n):
    g = gpd.GeoDataFrame(rows, geometry="geometry", crs=4326)
    g = g[g.intersects(box)]
    g.to_parquet(f"{OUT}/osm_{n}.parquet")
    return len(g)


out = {n: save(r, n) for n, r in [("roads", roads), ("places", places), ("named", named), ("pois", pois), ("addr", addr)]}
out["buildings"] = sum(nb.values())
out["buildings_by_type"] = dict(nb.most_common(12))
json.dump(out, open(f"{OUT}/osm_counts.json", "w"), indent=1)
print(json.dumps(out, indent=1))
