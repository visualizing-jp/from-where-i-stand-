#!/usr/bin/env python3
"""神山町の境界（blocks / ward / neighbors）を作る。

使い方（リポジトリのルートで実行）:
    python3 -I scripts/kamiyama/build_boundaries.py

入力（data-src/kamiyama/）:
    estat_boundary_r2ka36342_jgd2011.zip  令和2年国勢調査 小地域境界（神山町、JGD2011 緯度経度）。人口・世帯数を含む
    ksj_N03-20250101_36_GML.zip           国土数値情報 行政区域（徳島県、2025年1月1日）
出力（site/data/kamiyama/）:
    blocks.geojson     小地域（大字）5区域。properties は key・name・pop・hh・cx・cy（年代の項目は入れない）
    ward.geojson       町の外形（小地域ポリゴンすべての和集合）。properties は code・name
    neighbors.geojson  周辺の市町村（神山町を除く）。町の外接矩形を NEIGHBOR_MARGIN_KM 広げた範囲に
                       かかる市町村を、同じ範囲を CLIP_MARGIN_KM 広げた矩形で切り取ったもの。properties は code・name

江東区（scripts/build_boundaries.py）と同じく、座標は小数第6位に丸め、ポリゴンの向きは d3-geo 流
（外周が時計回り、穴が反時計回り）にそろえる。
"""
import io
import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kmy_common as C  # noqa: E402

import shapefile  # noqa: E402  pyshp
import shapely  # noqa: E402
from shapely.geometry import MultiPolygon, Polygon, box, mapping, shape  # noqa: E402
from shapely.geometry.polygon import orient  # noqa: E402
from shapely.ops import unary_union  # noqa: E402
from shapely.validation import make_valid  # noqa: E402

NEIGHBOR_MARGIN_KM = 10.0   # この範囲にかかる市町村を入れる（地図を少し引いたときに見える範囲）
CLIP_MARGIN_KM = 15.0       # 周辺の市町村は、町の外接矩形をこれだけ広げた矩形で切り取る（ファイルを小さくするため）
SIMPLIFY_DEG = 0.0002       # 周辺の市町村の簡略化（約 20 m。隣り合う境界の共有を保つ coverage_simplify。国土数値情報と e-Stat の町境のずれ（最大 約 280 m）より十分小さい）
EXPECTED_PRJ = 'GEOGCS["GCS_JGD_2011"'


def round_ring(coords):
    out = []
    for x, y in coords:
        p = (round(x, C.NDIGITS), round(y, C.NDIGITS))
        if not out or out[-1] != p:
            out.append(p)
    if out and out[0] != out[-1]:
        out.append(out[0])
    return out


def to_polys(geom):
    if geom.is_empty:
        return []
    if geom.geom_type == 'Polygon':
        return [geom]
    if geom.geom_type in ('MultiPolygon', 'GeometryCollection'):
        res = []
        for g in geom.geoms:
            res.extend(to_polys(g))
        return res
    return []


def finalize(geom, stats, label):
    """丸め→妥当性確認→外周時計回り。MultiPolygon を返す"""
    polys = []
    for p in to_polys(geom):
        ext = round_ring(p.exterior.coords)
        holes = [h for h in (round_ring(r.coords) for r in p.interiors) if len(h) >= 4]
        if len(ext) >= 4:
            polys.append(Polygon(ext, holes))
    g = unary_union(polys) if len(polys) > 1 else (polys[0] if polys else Polygon())
    if not g.is_valid:
        stats['repaired'].append(label)
        g = make_valid(g)
        g = unary_union([Polygon(round_ring(p.exterior.coords), [round_ring(r.coords) for r in p.interiors])
                         for p in to_polys(g)])
    polys = [orient(p, sign=-1.0) for p in to_polys(g)]
    polys.sort(key=lambda p: p.exterior.coords[0])
    return MultiPolygon(polys)


def geom_to_json(mp):
    m = mapping(mp)
    return {'type': 'MultiPolygon',
            'coordinates': [[[list(pt) for pt in ring] for ring in poly] for poly in m['coordinates']]}


def read_estat_shapefile():
    z = zipfile.ZipFile(C.src(C.F_BOUNDARY))
    names = {os.path.splitext(n)[1].lower(): n for n in z.namelist()}
    prj = z.read(names['.prj']).decode('ascii')
    if not prj.startswith(EXPECTED_PRJ):
        sys.exit(f'小地域境界の測地系が想定と違います: {prj}')
    return shapefile.Reader(shp=io.BytesIO(z.read(names['.shp'])), shx=io.BytesIO(z.read(names['.shx'])),
                            dbf=io.BytesIO(z.read(names['.dbf'])), encoding='cp932')


def build_blocks(stats):
    r = read_estat_shapefile()
    feats, all_geoms = [], []
    for sr in r.iterShapeRecords():
        rec = sr.record.as_dict()
        geom = shape(sr.shape.__geo_interface__)
        if not geom.is_valid:
            geom = make_valid(geom)
        all_geoms.append(geom)
        if rec['PREF'] != '36' or rec['CITY'] != '342':
            sys.exit(f'神山町以外の小地域があります: {rec["KEY_CODE"]}')
        if rec['HCODE'] != 8101:   # 8101 = 町丁・字等（8154 などの水面は人口0で別扱い）
            sys.exit(f'想定外の HCODE {rec["HCODE"]}: {rec["KEY_CODE"]}')
        props = {
            'key': rec['KEY_CODE'],
            'name': rec['S_NAME'].strip(),
            'pop': int(rec['JINKO']),
            'hh': int(rec['SETAI']),
            'cx': round(float(rec['X_CODE']), C.NDIGITS),
            'cy': round(float(rec['Y_CODE']), C.NDIGITS),
        }
        feats.append((props, geom))
    keys = [p['key'] for p, _ in feats]
    if len(set(keys)) != len(keys):
        sys.exit('KEY_CODE が重複しています（同じ区域が複数のポリゴンに分かれている）')
    feats.sort(key=lambda t: t[0]['key'])
    out = []
    for props, geom in feats:
        mp = finalize(geom, stats, props['key'])
        out.append({'type': 'Feature', 'properties': props, 'geometry': geom_to_json(mp)})
    return out, all_geoms


def build_ward(all_geoms, stats):
    mp = finalize(unary_union(all_geoms), stats, 'ward')
    stats['ward_parts'] = len(mp.geoms)
    stats['ward_holes'] = sum(len(p.interiors) for p in mp.geoms)
    return {'type': 'Feature', 'properties': {'code': C.CITY_CODE, 'name': C.CITY_NAME}, 'geometry': geom_to_json(mp)}, mp


def km_box(bounds, km):
    x0, y0, x1, y1 = bounds
    dx = km * 1000 / C.M_PER_DEG_LON
    dy = km * 1000 / C.M_PER_DEG_LAT
    return box(x0 - dx, y0 - dy, x1 + dx, y1 + dy)


def build_neighbors(ward, stats):
    d = json.loads(C.read_zip_member(C.F_N03, '.geojson'))
    crs = d.get('crs', {}).get('properties', {}).get('name', '')
    if not crs.endswith('6668'):
        sys.exit(f'行政区域の測地系が想定と違います: {crs}')
    groups = {}
    for f in d['features']:
        p = f['properties']
        code = p['N03_007']
        if code is None:   # 所属未定地など
            stats['n03_no_code'] = stats.get('n03_no_code', 0) + 1
            continue
        name = p['N03_004'] or p['N03_003']
        g = shape(f['geometry'])
        groups.setdefault(code, {'name': name, 'geoms': []})['geoms'].append(g if g.is_valid else make_valid(g))
    # 神山町（N03）と小地域の和集合（ward）のずれ
    kmy = unary_union(groups[C.CITY_CODE]['geoms'])
    sym = kmy.symmetric_difference(ward)
    stats['n03_vs_estat_area_diff_ratio'] = round(sym.area / ward.area, 6)
    stats['n03_vs_estat_hausdorff_m'] = round(
        kmy.boundary.hausdorff_distance(ward.boundary) * C.M_PER_DEG_LAT, 1)

    sel_area = km_box(ward.bounds, NEIGHBOR_MARGIN_KM)
    clip = km_box(ward.bounds, CLIP_MARGIN_KM)
    codes, geoms, names = [], [], []
    for code in sorted(groups):
        if code == C.CITY_CODE:
            continue
        g = unary_union(groups[code]['geoms'])
        if not g.intersects(sel_area):
            continue
        codes.append(code)
        names.append(groups[code]['name'])
        geoms.append(g.intersection(clip))
    # 隣り合う境界を共有したまま簡略化する
    simp = shapely.coverage_simplify(geoms, SIMPLIFY_DEG, simplify_boundary=True)
    feats = []
    for code, name, g in zip(codes, names, simp):
        mp = finalize(g, stats, code)
        feats.append({'type': 'Feature', 'properties': {'code': code, 'name': name}, 'geometry': geom_to_json(mp)})
    # 町と接している市町村（地図に名前を添える候補）
    touch = []
    for code, name, g in zip(codes, names, geoms):
        if g.distance(kmy) < 1e-6:
            touch.append(name)
    stats['adjacent'] = touch
    return feats


def main():
    stats = {'repaired': []}
    rec = C.check_sha256(C.F_BOUNDARY)
    C.check_sha256(C.F_N03)
    blocks, all_geoms = build_blocks(stats)
    ward_feat, ward = build_ward(all_geoms, stats)
    neighbors = build_neighbors(ward, stats)

    # ---- 検査 ----
    errors = []
    pop = sum(f['properties']['pop'] for f in blocks)
    hh = sum(f['properties']['hh'] for f in blocks)
    if len(blocks) != C.EXPECTED_BLOCKS:
        errors.append(f'小地域の数 {len(blocks)} != {C.EXPECTED_BLOCKS}')
    if pop != C.EXPECTED_POP:
        errors.append(f'人口の合計 {pop} != {C.EXPECTED_POP}')
    if hh != C.EXPECTED_HH:
        errors.append(f'世帯の合計 {hh} != {C.EXPECTED_HH}')
    if stats['ward_parts'] != 1 or stats['ward_holes'] != 0:
        errors.append(f'町の外形が1つの穴のない多角形でない: parts {stats["ward_parts"]} holes {stats["ward_holes"]}')
    for f in blocks:
        p = f['properties']
        g = shape(f['geometry'])
        if not g.is_valid:
            errors.append(f'{p["name"]} のポリゴンが不正')
        from shapely.geometry import Point
        if not g.buffer(1e-9).contains(Point(p['cx'], p['cy'])):
            errors.append(f'{p["name"]} の代表点が区域の外')
    # 小地域どうしの重なり（面積比）
    gs = [shape(f['geometry']) for f in blocks]
    ov = sum(gs[i].intersection(gs[j]).area for i in range(len(gs)) for j in range(i + 1, len(gs)))
    stats['blocks_overlap_ratio'] = ov / ward.area
    if ov / ward.area > 1e-6:
        errors.append(f'小地域どうしの重なりが大きい: {ov / ward.area}')
    if errors:
        sys.exit('検査に失敗: ' + ' / '.join(errors))

    sizes = {}
    for fname, feats in (('blocks.geojson', blocks), ('ward.geojson', [ward_feat]), ('neighbors.geojson', neighbors)):
        path = C.out(fname)
        C.write_json(path, {'type': 'FeatureCollection', 'features': feats})
        sizes[fname] = os.path.getsize(path)

    report = {
        'source_boundary': rec['url'],
        'blocks': [{k: f['properties'][k] for k in ('key', 'name', 'pop', 'hh')} for f in blocks],
        'pop_total': pop, 'hh_total': hh,
        'ward_bounds': [round(v, 6) for v in ward.bounds],
        'ward_area_km2_planar': round(ward.area * C.M_PER_DEG_LON * C.M_PER_DEG_LAT / 1e6, 2),
        'blocks_overlap_ratio': stats['blocks_overlap_ratio'],
        'repaired_after_rounding': stats['repaired'],
        'neighbors': [(f['properties']['code'], f['properties']['name']) for f in neighbors],
        'adjacent_to_town': stats['adjacent'],
        'n03_vs_estat_area_diff_ratio': stats['n03_vs_estat_area_diff_ratio'],
        'n03_vs_estat_hausdorff_m_approx': stats['n03_vs_estat_hausdorff_m'],
        'bytes': sizes,
    }
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
