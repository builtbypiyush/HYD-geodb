"""Build clean boundary layers for the Hyderabad base map.

Inputs (raw/):
  ghmc_wards_2026.parquet   300 wards after the Dec 2025 delimitation (G.O.Ms. 291/292, 24 Dec 2025)
  circles_2026.parquet      60 circles
  zones_2026.parquet        12 zones
  corporations_2026.parquet GHMC, Cyberabad, Malkajgiri (split 11 Feb 2026) and Secunderabad Cantonment
                            All four: Hyderabad Urban Observatory, independent digitisation of GHMC's
                            published maps (github.com/hulf-observatory/hyderabad-data, CC BY 4.0)
  datagov.parquet           India Post pincode boundaries, data.gov.in 2025 release
                            (mirrored in yashveeeeeeer/india-geodata, tag postal/boundaries)
Outputs (build/): wards_clean.geojson, circles_clean.geojson, zones_clean.geojson,
                  corporations_clean.geojson, city_clean.geojson, pincodes_clean.geojson, boundary_summary.json
"""
import json, sys
import geopandas as gpd
import pandas as pd
from shapely.validation import make_valid
from shapely.geometry import MultiPolygon

RAW, OUT = "raw", "build"
PIN_FILE = sys.argv[1] if len(sys.argv) > 1 else "raw/datagov.parquet"
UTM = 32644  # metres, for areas

CORP = {  # short code, display name
    "Greater Hyderabad Municipal Corporation": ("G", "GHMC"),
    "Greater Hyderabad Municipal Corporation (GHMC)": ("G", "GHMC"),
    "Cyberabad Corporation": ("C", "Cyberabad"),
    "Malkajgiri Municipal Corporation": ("M", "Malkajgiri"),
    "Secunderabad Cantonment Board (SCB)": ("S", "Secunderabad Cantonment"),
}


def polys_only(g):
    g = make_valid(g)
    if g.geom_type in ("Polygon", "MultiPolygon"):
        return g
    flat = []
    for p in getattr(g, "geoms", []):
        if p.geom_type == "Polygon":
            flat.append(p)
        elif p.geom_type == "MultiPolygon":
            flat.extend(p.geoms)
    return MultiPolygon(flat) if len(flat) > 1 else flat[0]


def area(g):
    return (g.to_crs(UTM).area / 1e6).round(2)


def clean(f):
    g = gpd.read_parquet(f"{RAW}/{f}.parquet").to_crs(4326)
    g["geometry"] = g.geometry.apply(polys_only)
    return g


# ---------- wards ----------
w = clean("ghmc_wards_2026")
w["wid"] = w["Ward No"].astype(int)
w["code"] = w.wid.map(lambda n: f"W{n:03d}")
w["name"] = w["Ward"].str.strip()
w["corp"] = w["Corporation"].map(lambda c: CORP[c][1])
w["zone"] = w["Zone"].str.strip()
w["circle"] = w["Circle"].str.strip()
w["circle_no"] = w["Circle No"].astype(int)
w["area_km2"] = area(w)
w = w[["code", "wid", "name", "circle", "circle_no", "zone", "corp", "area_km2", "geometry"]].sort_values("wid")
w.to_file(f"{OUT}/wards_clean.geojson", driver="GeoJSON")

# ---------- circles, zones, corporations ----------
c = clean("circles_2026")
c["circle"] = c["Circle"].str.strip(); c["circle_no"] = c["Circle No"].astype(int)
c["zone"] = c["Zone"].str.strip(); c["corp"] = c["Corporation"].map(lambda x: CORP[x][1]); c["area_km2"] = area(c)
c[["circle_no", "circle", "zone", "corp", "area_km2", "geometry"]].to_file(f"{OUT}/circles_clean.geojson", driver="GeoJSON")

z = clean("zones_2026")
z["zone"] = z["Zone"].str.strip(); z["corp"] = z["Corporation"].map(lambda x: CORP[x][1]); z["area_km2"] = area(z)
z[["zone", "corp", "area_km2", "geometry"]].to_file(f"{OUT}/zones_clean.geojson", driver="GeoJSON")

k = clean("corporations_2026")
k["corp"] = k["Corporation"].map(lambda x: CORP[x][1]); k["code"] = k["Corporation"].map(lambda x: CORP[x][0]); k["area_km2"] = area(k)
k[["code", "corp", "area_km2", "geometry"]].to_file(f"{OUT}/corporations_clean.geojson", driver="GeoJSON")

# city = all four bodies (the three corporations plus the cantonment)
city_geom = make_valid(k.to_crs(UTM).geometry.buffer(0.5).union_all().buffer(-0.5))
city = gpd.GeoDataFrame({"name": ["Hyderabad (GHMC + Cyberabad + Malkajgiri + SCB)"]}, geometry=[city_geom], crs=UTM).to_crs(4326)
city["area_km2"] = area(city)
city.to_file(f"{OUT}/city_clean.geojson", driver="GeoJSON")

# land inside the corporations that no ward covers (cantonment, airport, BHEL ...)
wu = make_valid(w.to_crs(UTM).geometry.buffer(0.5).union_all().buffer(-0.5))
gap = city_geom.difference(wu)
gaps = gpd.GeoDataFrame(geometry=[gap], crs=UTM).explode(index_parts=False)
gaps = gaps[gaps.area > 0.5e6]

# ---------- pincodes ----------
p = gpd.read_parquet(PIN_FILE).set_crs(4326, allow_override=True)
p = p.cx[78.0:79.0, 17.0:17.9].copy()
p["geometry"] = p.geometry.apply(polys_only)
pu = p.to_crs(UTM)
p["in_city_km2"] = (pu.geometry.intersection(city_geom).area / 1e6).round(2)
p["area_km2"] = (pu.area / 1e6).round(2)
p = p[p.in_city_km2 >= 0.05].copy()
p["pin"] = p["Pincode"].astype(str).str.strip()
p["office"] = p["Office_Name"].str.strip()
p["division"] = p["Division"].str.strip()
p = p[["pin", "office", "division", "area_km2", "in_city_km2", "geometry"]]
p.to_file(f"{OUT}/pincodes_clean.geojson", driver="GeoJSON")

pin_cover = pu.loc[p.index].geometry.union_all().intersection(city_geom).area / city_geom.area
overlap = (pu.loc[p.index].area.sum() - pu.loc[p.index].geometry.union_all().area) / 1e6

summary = {
    "wards": len(w),
    "wards_by_corp": w.corp.value_counts().to_dict(),
    "circles": int(c.circle.nunique()), "zones": int(z.zone.nunique()),
    "zones_circles_wards_by_corp": {k_: {"zones": int(g.zone.nunique()), "circles": int(g.circle.nunique()), "wards": len(g)}
                                    for k_, g in w.groupby("corp")},
    "ward_ids_1_to_300": sorted(w.wid.tolist()) == list(range(1, 301)),
    "city_area_km2": round(float(city.area_km2.iloc[0]), 1),
    "ward_area_km2": round(wu.area / 1e6, 1),
    "ward_overlap_km2": round((w.to_crs(UTM).area.sum() - wu.area) / 1e6, 3),
    "land_without_ward_km2": round(gap.area / 1e6, 1),
    "land_without_ward_pieces_over_0.5km2": [round(a / 1e6, 1) for a in sorted(gaps.area, reverse=True)],
    "corp_area_km2": dict(zip(k.corp, k.area_km2.astype(float))),
    "pincodes_touching_city": len(p),
    "pincode_dupes": int(p.pin.duplicated().sum()),
    "pincode_cover_of_city": round(pin_cover, 4),
    "pincode_overlap_km2": round(overlap, 2),
}
json.dump(summary, open(f"{OUT}/boundary_summary.json", "w"), indent=1)
print(json.dumps(summary, indent=1))
