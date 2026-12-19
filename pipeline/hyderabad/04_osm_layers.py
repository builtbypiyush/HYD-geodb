"""Web map layers from the OpenStreetMap extract (ODbL, snapshot 2026-12-18).

roads_arterial  motorway, trunk, primary, secondary (+ links)
roads_tertiary  tertiary (+ links)
minor/i_j.json  residential, living_street, unclassified, tiled on a 0.04 degree grid, loaded from zoom 15
places.json     place points (suburb, quarter, neighbourhood, village, hamlet, locality) + landmarks
green_blue.json lakes, ponds, reservoirs (OSM water, plus Telangana lake FTL polygons where OSM has none) and parks
communities.json named apartment complexes and gated layouts
coverage.json   the map's coverage outline
Every layer is clipped to the city outline plus 1.5 km.
"""
import json, math, os, re, collections
import geopandas as gpd, pandas as pd
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

OUT, B = "web/data", "build"
SNAP = "2026-12-18"
SRC = f"OpenStreetMap contributors (ODbL), Geofabrik extract {SNAP}"
os.makedirs(f"{OUT}/minor", exist_ok=True)
UTM = 32644
city = gpd.read_file(f"{B}/city_clean.geojson").to_crs(UTM).geometry.iloc[0]
clip = gpd.GeoSeries([city.buffer(1500)], crs=UTM).to_crs(4326).iloc[0]
city_ll = gpd.GeoSeries([city], crs=UTM).to_crs(4326).iloc[0]


def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1e-12
    dmax, idx = 0, 0
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / L
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        return rdp(pts[: idx + 1], eps)[:-1] + rdp(pts[idx:], eps)
    return [pts[0], pts[-1]]


def pack(line, eps=0.000025):
    out = []
    for x, y in rdp(list(line.coords), eps):
        out += [round(y, 5), round(x, 5)]  # lat, lon for Leaflet
    return out


CLASS = ["motorway", "trunk", "primary", "secondary", "tertiary", "residential", "living_street", "unclassified"]
r = gpd.read_parquet(f"{B}/osm_roads.parquet")
r = r[r.cls != "service"]
r = r[r.intersects(clip)].copy()
r["geometry"] = r.geometry.intersection(clip)
r = r.explode(index_parts=False)
r = r[r.geom_type == "LineString"]
r["base"] = r.cls.str.replace("_link", "", regex=False)
r["ci"] = r.base.map(CLASS.index)
r["link"] = r.cls.str.endswith("_link").astype(int)
r.to_parquet(f"{B}/roads_clean.parquet")

names, nix = [], {}
def nid(n):
    if n not in nix:
        nix[n] = len(names); names.append(n)
    return nix[n]
tiers = {"arterial": [], "tertiary": []}
for _, x in r[r.ci <= 4].iterrows():
    tiers["tertiary" if x.ci == 4 else "arterial"].append([int(x.ci), int(x.link), nid(x["name"] or ""), x.ref or "", pack(x.geometry)])
for k, v in tiers.items():
    json.dump({"source": SRC, "classes": CLASS, "names": names, "roads": v}, open(f"{OUT}/roads_{k}.json", "w"), separators=(",", ":"))
json.dump({"source": SRC, "classes": CLASS, "names": [], "roads": []}, open(f"{OUT}/roads_corridor.json", "w"))

ORIGIN, CELL = [17.08, 78.13], 0.04
tiles = collections.defaultdict(lambda: {"names": [], "ix": {}, "roads": []})
for _, x in r[r.ci >= 5].iterrows():
    c = x.geometry.centroid
    key = f"{int((c.y - ORIGIN[0]) // CELL)}_{int((c.x - ORIGIN[1]) // CELL)}"
    t = tiles[key]; n = x["name"] or ""
    if n not in t["ix"]:
        t["ix"][n] = len(t["names"]); t["names"].append(n)
    t["roads"].append([int(x.ci), t["ix"][n], pack(x.geometry)])
for k, t in tiles.items():
    json.dump({"names": t["names"], "roads": t["roads"]}, open(f"{OUT}/minor/{k}.json", "w"), separators=(",", ":"))
json.dump({"origin": ORIGIN, "cell": CELL, "tiles": {k: len(t["roads"]) for k, t in tiles.items()}}, open(f"{OUT}/minor/index.json", "w"))

# ---------- places ----------
p = gpd.read_parquet(f"{B}/osm_places.parquet")
p = p[p.within(clip)]
RANK = {"city": 1,  "town": 1, "suburb": 1, "quarter": 2, "neighbourhood": 3, "village": 3, "locality": 4, "hamlet": 4, "isolated_dwelling": 4}
KIND = {k: k.capitalize() for k in RANK}; KIND["city"] = "Town"
seen = {}
for _, x in p.iterrows():
    rk = RANK[x.kind]
    if x.kind == "city" and x["name"] == "Hyderabad":
        continue
    key = x["name"].strip().lower()
    if key in seen and seen[key]["r"] <= rk:
        continue
    seen[key] = {"n": x["name"].strip(), "r": rk, "k": KIND[x.kind], "lat": round(x.geometry.y, 5), "lon": round(x.geometry.x, 5)}
places = sorted(seen.values(), key=lambda q: q["r"])

poi = gpd.read_parquet(f"{B}/osm_pois.parquet")
poi = poi[poi.within(clip)]
lm = []
def add(rows, c):
    for _, x in rows.iterrows():
        lm.append({"n": x["name"], "c": c, "lat": round(x.geometry.y, 5), "lon": round(x.geometry.x, 5)})
add(poi[(poi.shop == "mall") | poi.name.str.contains(r"\bMall\b", regex=True)], "mall")
add(poi[(poi.railway.isin(["station", "halt"])) & (poi.station != "subway")], "rail")
add(poi[poi.amenity == "bus_station"], "bus_station")
lm = list({(q["n"], q["c"]): q for q in lm}.values())

# ---------- green and blue ----------
n = gpd.read_parquet(f"{B}/osm_named.parquet")
n = n[n.intersects(clip)].copy()
n["geometry"] = n.geometry.intersection(clip)
nu = n.to_crs(UTM); n["ha"] = nu.area / 1e4
def kind_of(x):
    if x.kind == "water":
        if x["sub"] in ("reservoir", "basin") or "reservoir" in x["name"].lower() or "sagar" in x["name"].lower():
            return "lake"
        return "lake" if x.ha >= 2 else "pond"
    s = x["sub"]
    return {"golf_course": "golf", "garden": "garden", "forest": "reserve", "nature_reserve": "reserve", "wood": "reserve"}.get(s, "park")
gb = n[n.kind.isin(["water", "green"]) & (n.ha >= 0.2)].copy()
gb = gb[~((gb.kind == "green") & gb["sub"].isin(["grass", "scrub"]) & (gb["name"] == ""))]
gb["k"] = gb.apply(kind_of, axis=1)
gb["src"] = gb.kind.map({"water": "osm_water", "green": "osm_green"})
# Telangana lake full-tank-level polygons (via Hyderabad Urban Observatory) fill lakes OSM does not map
lk = gpd.read_parquet("raw/lakes_tanks.parquet").to_crs(4326)
lk = lk[lk.intersects(clip)].copy()
lk["geometry"] = lk.geometry.make_valid().intersection(clip)
water_u = unary_union(list(gb[gb.kind == "water"].to_crs(UTM).geometry.buffer(0)))
lku = lk.to_crs(UTM)
lk["new"] = [g.intersection(water_u).area / max(g.area, 1) < 0.2 for g in lku.geometry]
lk = lk[lk["new"] & (lku.area > 2000)]
lk["n"] = lk["Lake_Name"].fillna("").astype(str).str.strip().replace({"None": "", "nan": "", "0": ""})
lk["ha"] = lk.to_crs(UTM).area / 1e4
lk["k"] = ["lake" if h >= 2 else "pond" for h in lk.ha]
lk["src"] = "ts_lakes_ftl"
gb = gb.rename(columns={"name": "n"})
g2 = pd.concat([gb[["n", "k", "ha", "src", "geometry"]], lk[["n", "k", "ha", "src", "geometry"]]], ignore_index=True)
g2 = gpd.GeoDataFrame(g2, geometry="geometry", crs=4326)
g2["geometry"] = g2.geometry.simplify(0.00003, preserve_topology=True)
g2 = g2[g2.geom_type.isin(["Polygon", "MultiPolygon"]) & ~g2.is_empty]
g2["ha"] = g2.ha.round(2)
lp = g2.to_crs(UTM).representative_point().to_crs(4326)
g2["lp"] = [[round(q.y, 5), round(q.x, 5)] for q in lp]
g2.to_file(f"{OUT}/green_blue.json", driver="GeoJSON", COORDINATE_PRECISION=5)
for _, x in g2[(g2.k == "lake") & (g2.n != "")].iterrows():
    lm.append({"n": x.n, "c": "lake", "lat": x.lp[0], "lon": x.lp[1]})

json.dump({"source": SRC, "places": places, "landmarks": lm,
           "airport": {"name": "Rajiv Gandhi International Airport", "lat": 17.2403, "lon": 78.4294}},
          open(f"{OUT}/places.json", "w"), separators=(",", ":"))

# ---------- communities: named gated layouts and apartment complexes ----------
GENERIC = re.compile(r"^(a|b|c|d|e|f|g|h)?\s*(block|tower|wing|building|buliding|house|club ?house|hostel|villa|flats?|apartments?)\s*[a-z0-9-]*$", re.I)
res = n[n.kind == "residential"].copy()
bld = n[(n.kind == "building_named") & n["sub"].isin(["apartments", "residential", "dormitory"])].copy()
bld["base"] = bld["name"].str.replace(r"(?i)\b(block|tower|wing|phase)\s*[-:]?\s*[A-Z0-9]{1,3}\b", "", regex=True).str.strip(" -,:()")
bld = bld[(bld.base.str.len() >= 4) & ~bld.base.str.match(GENERIC)]
resu = unary_union(list(res.to_crs(UTM).geometry.buffer(0)))
bu = bld.to_crs(UTM)
bld = bld[[not resu.contains(g.centroid) for g in bu.geometry]]
groups = []
bu = bld.to_crs(UTM)
for base, grp in bu.groupby(bu.base.str.lower()):
    pts = grp.geometry
    # complexes with the same name more than 400 m apart are separate places
    used = set()
    for i, g in pts.items():
        if i in used:
            continue
        near = [j for j, h in pts.items() if j not in used and g.centroid.distance(h.centroid) < 400]
        used.update(near)
        hull = unary_union([pts[j] for j in near]).convex_hull.buffer(6)
        groups.append({"n": grp.loc[near[0], "base"], "geometry": hull, "src": "osm_buildings", "parts": len(near)})
cb = gpd.GeoDataFrame(groups, geometry="geometry", crs=UTM)
cr = res.to_crs(UTM).rename(columns={"name": "n"})[["n", "geometry"]]
cr["src"], cr["parts"] = "osm_landuse", 1
com = pd.concat([cr, cb], ignore_index=True)
com = gpd.GeoDataFrame(com, geometry="geometry", crs=UTM)
com["ha"] = (com.area / 1e4).round(2)
com = com[(com.ha >= 0.1) & (com.ha <= 300)]
com = com[com.representative_point().within(city)]
lp = com.representative_point().to_crs(4326)
com = com.to_crs(4326)
com["geometry"] = com.geometry.simplify(0.00002, preserve_topology=True)
com["lp"] = [[round(q.y, 5), round(q.x, 5)] for q in lp]
com[["n", "ha", "src", "parts", "lp", "geometry"]].to_file(f"{B}/communities_raw.geojson", driver="GeoJSON")

gpd.GeoDataFrame({"name": ["Map coverage: GHMC, Cyberabad, Malkajgiri and Secunderabad Cantonment"]},
                 geometry=[city_ll], crs=4326).to_file(f"{OUT}/coverage.json", driver="GeoJSON", COORDINATE_PRECISION=5)

print("arterial", len(tiers["arterial"]), "tertiary", len(tiers["tertiary"]), "minor tiles", len(tiles), sum(len(t["roads"]) for t in tiles.values()))
print("places", len(places), "landmarks", len(lm), collections.Counter(q["c"] for q in lm))
print("green/blue", len(g2), g2.groupby(["k", "src"]).size().to_dict())
print("communities", len(com), com.src.value_counts().to_dict(), "named area ha", round(com.ha.sum()))
