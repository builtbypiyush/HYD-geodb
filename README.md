# HYD-geodb

A Hyderabad geography layer: the city cut into 1,842 named micro-areas, on top of the 300 wards, 60 circles, 12 zones and 3 corporations, India Post's PIN map, roads, lakes, parks and apartment complexes. The Hyderabad twin of [BLR-geodb](https://github.com/builtbypiyush/BLR-geodb), built with the same method. Pickup and delivery tools are built on top of it.

| Part | What it is | Where |
|---|---|---|
| Base map | Interactive vector map, no tiles. Click anywhere for its micro-area, ward, circle, zone, corporation and PIN | `site/` |
| Layers | Every layer as GeoJSON | `cities/hyderabad/geojson/` |
| Pipeline | Rebuilds every layer from the raw inputs | `pipeline/hyderabad/` |
| Playbook | How to build the next city, with Bengaluru and Hyderabad side by side | [docs/city-playbook.md](docs/city-playbook.md) |

## Coverage

GHMC, Cyberabad and Malkajgiri municipal corporations, and Secunderabad Cantonment: 2,044 km². That is the area after 27 towns joined GHMC in December 2025 and GHMC was split into three corporations in February 2026.

## How good it is

| Check | Result |
|---|---|
| Held-out addresses landing in the micro-area they name | 66% exact, 99% in it or next door (733 addresses). Nearest-point baseline: 59% |
| Buildings in a named micro-area | 92% of 7.8 lakh |
| Wards per corporation | 150 GHMC, 76 Cyberabad, 74 Malkajgiri; numbered 1 to 300 with no gaps |
| Ward overlap | 0.05 km² in total |
| PIN coverage of the city | 100%, no overlap |
| OSM addresses inside their stated PIN | 78%, 88% within 500 m |

Weak spots: the 300-ward layer is an independent digitisation, since GHMC has not released vector boundaries. OSM has 7 of KPHB Colony's 15 phases. 844 km² on the city edge is unnamed land, most of it open ground (8% of buildings).

## Layers

| File | Features | Notes |
|---|---|---|
| `micro.geojson` | 1,842 | name, area, ward, corporation, PIN, building count, built-up share |
| `areas.geojson` | 392 | micro-areas dissolved by area |
| `wards.geojson` | 300 | ward number and name, circle, zone, corporation |
| `circles.geojson`, `zones.geojson`, `corporations.geojson`, `city_outline.geojson` | 60, 12, 4, 1 | |
| `pincodes.geojson` | 126 | PINs touching the city |
| `green_blue.geojson` | 1,725 | lakes, ponds, parks, gardens, reserves |
| `communities.geojson` | 897 | named apartment complexes and gated layouts |

## Rebuild

```bash
pip install geopandas shapely pyproj pyarrow
apt install osmium-tool && npm i -g mapshaper
# 1. OpenStreetMap: Geofabrik India Southern Zone, cut to the city box
osmium extract -b 78.13,17.08,78.84,17.75 -s smart southern-zone-latest.osm.pbf -o osm/hyderabad.osm.pbf
osmium tags-filter osm/hyderabad.osm.pbf w/highway nw/place nwr/landuse nwr/natural nwr/water nwr/leisure nwr/amenity \
  nwr/shop nwr/building nwr/addr:street nwr/addr:housename nwr/railway nwr/public_transport nwr/tourism nwr/office \
  nwr/boundary=protected_area -o osm/filt.osm.pbf
osmium export osm/filt.osm.pbf -f geojsonseq -c pipeline/hyderabad/osm_export.json -o osm/all.geojsonl
# 2. pipeline, from the repo root
python pipeline/hyderabad/01_boundaries.py path/to/india-post-pincodes.parquet
python pipeline/hyderabad/02_osm_extract.py && python pipeline/hyderabad/02b_buildings.py
sh pipeline/hyderabad/03_web_boundaries.sh
python pipeline/hyderabad/04_osm_layers.py
python pipeline/hyderabad/05_faces.py && python pipeline/hyderabad/06_seeds.py
python pipeline/hyderabad/07_microareas.py && python pipeline/hyderabad/07b_fringe_and_density.py
python pipeline/hyderabad/08_validate.py && python pipeline/hyderabad/09_finalize.py
cp -r web/data/* site/data/
```

`raw/` holds the boundary and lake inputs from the Hyderabad Urban Observatory. The OSM extract is not committed; the replication timestamp used is 2026-12-18T21:21Z.

## Licence

Code MIT. Data: see [DATA-LICENSE.md](DATA-LICENSE.md).
