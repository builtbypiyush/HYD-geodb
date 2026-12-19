"""Hyderabad port of Bengaluru 08_microareas.py (same rules).
Assign street blocks to seeds, road-first, then dissolve into micro-areas.

Rule per main-road superblock:
  exactly 1 seed inside  -> every street block in it goes to that seed (the main roads are the boundary)
  2+ seeds inside        -> each street block goes to the nearest of those seeds
  no seed inside         -> each street block goes to the nearest seed overall
Leftover slivers (road surface, faces < 20 m2) join the micro-area they touch most.
"""
import json
import geopandas as gpd, pandas as pd
from shapely.geometry import Point

UTM = 32644
S = json.load(open('build/seeds.json'))['seeds']
seeds0 = gpd.GeoDataFrame(S, geometry=[Point(s['lon'], s['lat']) for s in S], crs=4326).to_crs(UTM)
# address satellites (train half) act as extra points carrying their seed's id
AP = json.load(open('build/address_points.json'))['train']
sat = gpd.GeoDataFrame({'id': [r['seed'] for r in AP]}, geometry=[Point(r['lon'], r['lat']) for r in AP], crs=4326).to_crs(UTM)
seeds = pd.concat([seeds0[['id', 'geometry']], sat], ignore_index=True)
seeds['pid'] = seeds.index
gba = gpd.read_file('build/city_clean.geojson').to_crs(UTM).geometry.iloc[0].buffer(0)
sb = gpd.read_parquet('build/faces_all.parquet').reset_index(drop=True)
sup = gpd.read_parquet('build/faces_major.parquet').reset_index(drop=True)
sup['sup'] = sup.index

# superblock of each street block, and seeds per superblock
rp = gpd.GeoDataFrame(geometry=sb.representative_point(), crs=UTM)
sb['sup'] = gpd.sjoin(rp, sup[['sup', 'geometry']], how='left', predicate='within')['sup'].groupby(level=0).first()
sj = gpd.sjoin(seeds[['pid', 'id', 'geometry']], sup[['sup', 'geometry']], how='left', predicate='within')
sup_area = sup.area.to_dict()
seeds_in = sj.dropna(subset=['sup']).groupby('sup')['pid'].apply(list).to_dict()

pt_xy = seeds.geometry; pt_id = seeds['id']
owner = []
for i, r in sb.iterrows():
    cand = seeds_in.get(r['sup']) if pd.notna(r['sup']) else None
    c = rp.geometry.iloc[i]
    ids = {pt_id[k] for k in cand} if cand else set()
    if len(ids) == 1 and sup_area.get(r['sup'], 9e9) < 0.8e6:
        owner.append(next(iter(ids)))
    elif cand:
        owner.append(pt_id[min(cand, key=lambda k: pt_xy[k].distance(c))])
    else:
        owner.append(None)
sb['owner'] = owner
miss = sb['owner'].isna()
near = gpd.sjoin_nearest(rp[miss], seeds[['id', 'geometry']], how='left')
sb.loc[miss, 'owner'] = near['id'].groupby(level=0).first()

# fringe: street blocks more than 1 km from any point (seed or address) of their owner are not claimed
pts_by_owner = seeds.groupby('id').geometry.apply(lambda g: g.union_all())
dist = [rp.geometry.iloc[i].distance(pts_by_owner[o]) for i, o in enumerate(sb['owner'])]
FRINGE_M = float(__import__("os").environ.get("FRINGE_M", 1200))
sb["fringe"] = [d > FRINGE_M for d in dist]
sb.loc[sb.fringe, 'owner'] = 'F:' + sb.loc[sb.fringe, 'owner']
print('fringe street blocks', int(sb.fringe.sum()), 'area km2', round(sb[sb.fringe].area.sum() / 1e6, 1))
micro = sb.dissolve('owner').reset_index()
# split fringe groups into connected pieces, each its own unit
fr = micro[micro.owner.str.startswith('F:')].explode(index_parts=False).reset_index(drop=True)
small = fr.area < 0.15e6          # small unnamed pieces simply rejoin the area they hang off
fr.loc[small, 'owner'] = fr.loc[small, 'owner'].str[2:]
fr.loc[~small, 'owner'] = [f"{o}#{i}" for i, o in zip(fr.index[~small], fr.owner[~small])]
micro = pd.concat([micro[~micro.owner.str.startswith('F:')][['owner', 'geometry']], fr[['owner', 'geometry']]], ignore_index=True).dissolve('owner').reset_index()

# fill slivers: GBA minus the union of micro-areas
gaps = gpd.GeoDataFrame(geometry=[gba.difference(micro.union_all())], crs=UTM).explode(index_parts=False)
gaps = gaps[gaps.area > 1]
if len(gaps):
    touch = gpd.sjoin_nearest(gaps, micro[['owner', 'geometry']], how='left').groupby(level=0)['owner'].first()
    gaps['owner'] = touch
    micro = pd.concat([micro[['owner', 'geometry']], gaps[['owner', 'geometry']]]).dissolve('owner').reset_index()

# contiguity cleanup, repeated until stable
seed_pt = seeds0.set_index('id').geometry
for it in range(4):
    parts = micro[['owner', 'geometry']].explode(index_parts=False).reset_index(drop=True)
    parts['a'] = parts.area
    sp = [seed_pt.get(o) for o in parts['owner']]
    parts['has_seed'] = [g.buffer(1).contains(p) if p is not None else False for g, p in zip(parts.geometry, sp)]
    parts['main'] = False
    for o, grp in parts.groupby('owner'):
        idx = grp.index[grp.has_seed].tolist() or [grp['a'].idxmax()]
        parts.loc[idx[0], 'main'] = True
    stray = parts[~parts.main]
    if not len(stray):
        break
    mains = parts[parts.main]
    new_owner = {}
    for i, r in stray.iterrows():
        nb = mains[mains.intersects(r.geometry.buffer(2)) & (mains.owner != r.owner)]
        if len(nb):
            shared = nb.geometry.apply(lambda g: g.buffer(2).intersection(r.geometry.boundary).length)
            new_owner[i] = nb.loc[shared.idxmax(), 'owner']
        else:
            new_owner[i] = r.owner
    parts.loc[list(new_owner), 'owner'] = list(new_owner.values())
    micro = parts[['owner', 'geometry']].dissolve('owner').reset_index()
    print('contiguity pass', it, 'stray parts', len(stray))

# seeds that won no street block (two seeds inside one block) simply drop out
meta = pd.DataFrame(S).set_index('id')
micro['base'] = micro['owner'].str.replace(r'^F:', '', regex=True).str.replace(r'#\d+$', '', regex=True)
micro = micro.join(meta[['label', 'area', 'fam', 'n', 'src', 'kind', 'rank']], on='base')
isf = micro.owner.str.startswith('F:')
micro.loc[isf, 'label'] = 'Near ' + micro.loc[isf, 'label']
micro.loc[isf, ['fam', 'n']] = ['', None]
micro.loc[isf, 'src'] = 'fringe_unnamed'
micro.loc[isf, 'owner'] = ['U' + o.split('#')[1].zfill(4) for o in micro.loc[isf, 'owner']]
micro['area_km2'] = (micro.area / 1e6).round(3)

# ward, corporation and pincode by largest overlap
def majority(polys, layer, cols):
    L = gpd.read_file(f'web/data/{layer}.json').to_crs(UTM)[cols + ['geometry']]
    x = gpd.overlay(polys[['owner', 'geometry']], L, how='intersection', keep_geom_type=True)
    x['a'] = x.area
    x = x.sort_values('a', ascending=False).drop_duplicates('owner').set_index('owner')
    return x[cols]
micro = micro.join(majority(micro, 'wards', ['code', 'name', 'corp']).rename(columns={'code': 'ward', 'name': 'ward_name'}), on='owner')
micro = micro.join(majority(micro, 'pincodes', ['pin']), on='owner')
micro = micro.rename(columns={'owner': 'id', 'label': 'name'})
micro['fam'] = micro['fam'].fillna('')
micro['n'] = micro['n'].astype(str).replace({'None': '', 'nan': ''})

out = micro.to_crs(4326)[['id', 'name', 'area', 'fam', 'n', 'src', 'kind', 'ward', 'ward_name', 'corp', 'pin', 'area_km2', 'geometry']]
out.to_file('build/micro_raw.geojson', driver='GeoJSON')
print('micro-areas', len(out), '| seeds unused', len(S) - len(out), '| total km2', round(micro.area.sum() / 1e6, 1))
print('median km2', out.area_km2.median(), '| p90', out.area_km2.quantile(.9).round(2), '| max', out.area_km2.max(), out.sort_values('area_km2').iloc[-1]['name'])
fam = out[out.fam != ''].sort_values(['fam', 'name'])
print(fam[['name', 'area_km2', 'ward', 'pin', 'src']].to_string(index=False))
