#!/bin/sh
# Topology-preserving simplification (shared edges stay shared). Run from the repo root.
set -e
MS="${MAPSHAPER:-npx mapshaper}"
for f in wards circles zones corporations; do
  $MS build/${f}_clean.geojson -snap -clean -simplify interval=6 keep-shapes -o precision=0.00001 web/data/$f.json format=geojson
done
$MS build/city_clean.geojson -snap -clean -simplify interval=6 keep-shapes -o precision=0.00001 web/data/city_outline.json format=geojson
$MS build/pincodes_clean.geojson -snap -clean -simplify interval=8 keep-shapes -o precision=0.00001 web/data/pincodes.json format=geojson
python3 pipeline/hyderabad/03b_fix_valid.py
