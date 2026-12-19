# City base map playbook

How to build an accurate base map for an Indian city, down to the colony, sector or phase. Written from the Bengaluru build (BLR-geodb) and the Hyderabad build (this repo). Use it for the next city.

The output is the same every time: a vector map where every square metre of the city belongs to exactly one micro-area with a name people actually use, sitting on top of the official ward, zone and corporation map and India Post's PIN map. Delivery and pickup tools are built on top of it.

## The steps

| # | Step | Script (Hyderabad) | What it produces | Time |
|---|---|---|---|---|
| 1 | Boundaries | `01_boundaries.py` | Wards, circles, zones, corporations, city outline, PINs, with checks | 10 min |
| 2 | OSM extract | `02_osm_extract.py`, `02b_buildings.py` | Roads, place points, named polygons, POIs, addresses, building footprints | 5 min |
| 3 | Web boundaries | `03_web_boundaries.sh` | Topology-safe simplified boundaries | 1 min |
| 4 | Map layers | `04_osm_layers.py` | Roads by class, minor-road tiles, place names, landmarks, lakes and parks, complexes | 1 min |
| 5 | Street blocks | `05_faces.py` | Every street block, and superblocks bounded by main roads | 2 min |
| 6 | Seeds | `06_seeds.py` | Named points that will own land: places, layout subdivisions, ward names | 1 min |
| 7 | Micro-areas | `07_microareas.py`, `07b_fringe_and_density.py` | Street blocks assigned to seeds and dissolved; fringe land; building counts | 1 min |
| 8 | Validate | `08_validate.py` | Hold-out address test against a baseline | 1 min |
| 9 | Finalize | `09_finalize.py` | Web micro-areas, areas, label points, complexes tagged with their micro-area | 1 min |

The steps take about 25 minutes of compute. The real time goes on finding the inputs (step 0 below) and on step 6, which is the only step that needs knowledge of the city.

## Step 0: find the inputs

Three inputs. Everything else is derived.

| Input | Bengaluru | Hyderabad | Where to look for the next city |
|---|---|---|---|
| Ward, zone and corporation boundaries | GBA final delimitation, 19 Nov 2025, via OpenCity and Bharat Atlas | 300 wards after the Dec 2025 delimitation and the Feb 2026 split into GHMC, Cyberabad and Malkajgiri. No official vector release; the Hyderabad Urban Observatory digitised GHMC's published maps | The corporation's delimitation notification; OpenCity (data.opencity.in); DataMeet Municipal_Spatial_Data; Bharat Atlas; city observatories and university GIS labs |
| PIN boundaries | India Post 2025, data.gov.in | Same file | Same file: India Post All India Pincode Boundary, 19,312 PINs, mirrored in github.com/yashveeeeeeer/india-geodata |
| OpenStreetMap | GitHub mirrors (Bengaluru Road Watch, Bengaluru Life Index) | Geofabrik India Southern Zone extract, cut to the city box with osmium | Geofabrik India zones (download.geofabrik.de/asia/india.html). Cut with `osmium extract -b W,S,E,N -s smart` |

**Check the civic map is current before anything else.** Hyderabad changed twice in three months: 150 wards became 300 in December 2025, then GHMC was split into three corporations in February 2026. A map on the old 150 wards would have been wrong from day one.

**If the workspace can't download from a site,** download it on your own computer and copy it in. The South India extract is 536 MB, over the 400 MB copy limit, so it was split into two parts on the laptop, copied, joined, and checked against its MD5 before use.

## Step 1: boundaries, and the checks that matter

Clean the ward file (valid polygons only), then check four things before moving on:

| Check | Bengaluru | Hyderabad |
|---|---|---|
| Wards per corporation against the notification | 63 · 50 · 72 · 72 · 112, exact | 150 · 76 · 74 (GHMC, Cyberabad, Malkajgiri), ward numbers 1 to 300 with no gaps |
| Total area against the official figure | 717 vs 712 km² | 2,044 km² vs "nearly 2,000 km²", including Secunderabad Cantonment (45 km²) |
| Ward overlap | under 1 m² | 0.05 km² |
| PIN coverage and overlap | 99.99%, no overlap | 100%, no overlap |

Land that no ward covers is real, not an error: in Hyderabad it is Secunderabad Cantonment, the airport and BHEL (88 km² in all). Keep it in the city outline so micro-areas cover it.

## Step 4: map layers

- **Roads** split into arterial (motorway to secondary), tertiary, and minor (residential, living street, unclassified). Minor roads are tiled on a 0.04° grid and load from zoom 15. Service roads stay out.
- **Lakes**: OpenStreetMap water first. Where the city has an official lake survey, add its outlines only where OSM has none (overlap under 20%). Hyderabad: 526 OSM water bodies plus 520 from the Telangana full-tank-level survey.
- **Complexes**: named residential land use, plus named apartment buildings grouped into one complex when they share a name within 400 m. Hyderabad has 897; Bengaluru had 1,725. OSM coverage of complexes varies a lot by city.

## Step 6: seeds, the only city-specific step

A seed is a named point that will own land. Sources, in order:

1. **OSM place points**: suburb, quarter, neighbourhood, village, locality, hamlet. Check how the city's main names are tagged: Secunderabad is tagged `place=city` and had to be kept as a town.
2. **Planned-layout subdivisions** (the `FAM` table). Bengaluru has 17 layouts split into sectors, blocks, stages and phases. Hyderabad has almost none: KPHB Colony and Kavuri Hills use phases, the rest of the city names colonies and nagars. To find them, search place names and addresses for "phase", "sector", "block", "stage" and count by prefix.
3. **Subdivisions inferred from addresses**: when at least 6 addresses name a subdivision OSM lacks and they sit tightly together (median spread under 0.9 km), place it at their median. KPHB Colony 1st Phase came from 10 addresses.
4. **Ward names** (added for Hyderabad): ward names are official locality names. When OSM has no place point of that name within 3 km, the ward's name becomes a seed at the ward's centre. 121 were added; Kompally, a major locality, has no OSM place point at all.

**Parent points of planned layouts are dropped only when the layout is fully subdivided.** Bengaluru's HSR Layout has all 7 sectors, so "HSR Layout" goes. KPHB Colony has 7 of 15 phases in OSM, so "KPHB Colony" stays as a catch-all for the rest. Dropping it would hand phases 2, 4 and 8 to their neighbours.

## Step 7: micro-areas

Each street block goes to a seed:

- a superblock (bounded by main roads) under 0.8 km² with one seed goes to it whole, so main roads become the boundary;
- otherwise each block goes to the nearest seed or address point of a seed;
- blocks too far from any evidence of their owner become unnamed "Near X" units;
- every unit is forced into one connected piece, and slivers rejoin their neighbour.

**The fringe cut-off scales with how far apart the city's place points are.** Bengaluru uses 700 m. Hyderabad's points sit about 1.6 times further apart (1,610 seeds over 2,044 km², against about 1,400 over 717 km²), so it uses 1.2 km. At 700 m, 55% of the land inside the Outer Ring Road came out unnamed.

**Name the rest of the fringe after the big named site that covers it.** Unnamed land that one named polygon covers 40% of or more takes its name: lakes (Osman Sagar, Himayat Sagar), campuses (University of Hyderabad, ISB), defence land, industrial estates, reserve forests.

**Measure the fringe by buildings, not by area.** Hyderabad's unnamed land is 844 km², 41% of the city, but holds 8% of its 7.8 lakh buildings. The named micro-areas hold 92%. That is the number that matters for delivery.

## Step 8: validate

Split the addresses that name a place in half by a hash of their ID. The build only ever sees the training half. Score the test half:

| | Bengaluru | Hyderabad |
|---|---|---|
| Test addresses | 721 | 733 |
| Land in the micro-area they name | 60% | 66% |
| In it or the one next door | 96% | 99% |
| Plain nearest-point baseline | 49% | 59% |
| Planned subdivisions, exact | 62% | 56%, KPHB only (n = 18) |

Also score PINs against addresses that carry one. In Hyderabad, 78% of 6,835 OSM addresses land in their stated PIN's polygon and 88% within 500 m. A pincode is not a neighbourhood, so never key a delivery cluster on PIN alone.

## What to change for the next city

1. Find the current ward map first, and check it against the latest notification.
2. Set the UTM zone (`32643` for Bengaluru, `32644` for Hyderabad; Mumbai 32643, Delhi 32643, Chennai 32644, Kolkata 32645).
3. Fill the `FAM` table from a search of place names and addresses. Mumbai, Delhi, Gurugram and Navi Mumbai use sectors, blocks, pockets and phases heavily, so this table matters more there.
4. Scale the fringe cut-off with seed spacing: 700 m for Bengaluru, 1.2 km for Hyderabad. Check the unnamed share inside the main ring road; if it is above a quarter, the cut-off is too tight.
5. Update the map engine's anchors (the 12 names shown when zoomed out), bounds and credit line.
6. Run the validation and compare it with the table above before shipping.
