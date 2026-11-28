#!/usr/bin/env python3
"""江東区の背景地図用GeoJSON（blocks / ward / neighbors）を作る。

使い方:
  python3 -I scripts/build_boundaries.py \
      --shp data-src/estat_boundary/r2ka13108.shp \
      --topojson data-src/tokyo_municipalities/13a.topojson \
      --out-dir site/data

出力はすべて UTF-8・改行なし1行・座標は小数第6位丸め。
ポリゴンの向きは D3 (d3-geo) 流：外周が時計回り、穴が反時計回り。
"""
import argparse
import json
import os
import sys

import shapefile  # pyshp
from shapely.geometry import MultiPolygon, Polygon, mapping
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from shapely.validation import explain_validity, make_valid

NDIGITS = 6
WARD_CODE = "13108"
WARD_NAME = "江東区"
EXPECTED_POP = 524310


def log(msg):
    print(msg, file=sys.stderr)


# ---------------------------------------------------------------- geometry utils
def round_ring(coords):
    """座標を丸め、連続する重複点を除く。閉じた環として返す。"""
    out = []
    for x, y in coords:
        p = (round(x, NDIGITS), round(y, NDIGITS))
        if not out or out[-1] != p:
            out.append(p)
    if out and out[0] != out[-1]:
        out.append(out[0])
    return out


def round_polygon(poly):
    ext = round_ring(poly.exterior.coords)
    holes = [round_ring(r.coords) for r in poly.interiors]
    holes = [h for h in holes if len(h) >= 4]
    if len(ext) < 4:
        return None
    return Polygon(ext, holes)


def to_polys(geom):
    if geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    if geom.geom_type in ("MultiPolygon", "GeometryCollection"):
        out = []
        for g in geom.geoms:
            out.extend(to_polys(g))
        return out
    return []  # 点・線は捨てる


def finalize(geom, stats, label):
    """丸め→妥当性確認→D3向き(外周時計回り)にそろえる。MultiPolygonを返す。"""
    polys = []
    for p in to_polys(geom):
        rp = round_polygon(p)
        if rp is not None:
            polys.append(rp)
    g = unary_union(polys) if len(polys) > 1 else (polys[0] if polys else Polygon())
    # 丸めで不正になった場合のみ修復する
    if not g.is_valid:
        stats["repaired"].append((label, explain_validity(g)))
        g = make_valid(g)
        g = unary_union([round_polygon(p) for p in to_polys(g) if round_polygon(p)])
    polys = [orient(p, sign=-1.0) for p in to_polys(g)]  # sign=-1: 外周CW・穴CCW
    polys.sort(key=lambda p: p.exterior.coords[0])
    return MultiPolygon(polys)


def geom_to_json(mp, as_multi=True):
    m = mapping(mp)
    coords = [[[list(pt) for pt in ring] for ring in poly] for poly in m["coordinates"]]
    if as_multi or len(coords) != 1:
        return {"type": "MultiPolygon", "coordinates": coords}
    return {"type": "Polygon", "coordinates": coords[0]}


# ---------------------------------------------------------------- shapefile
def shape_to_polygon(shape):
    """pyshpのPolygon形状（複数リング）をshapelyのMultiPolygonへ。

    シェープファイルは外周=時計回り、穴=反時計回り。符号付き面積で外周と穴を分け、
    穴は含む外周へ割り当てる。
    """
    pts = shape.points
    parts = list(shape.parts) + [len(pts)]
    exteriors, holes = [], []
    for i in range(len(parts) - 1):
        ring = pts[parts[i]:parts[i + 1]]
        if len(ring) < 4:
            continue
        area2 = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))
        (exteriors if area2 < 0 else holes).append(ring)  # 面積<0 = 時計回り = 外周
    polys = [Polygon(r) for r in exteriors]
    shell_holes = [[] for _ in polys]
    for h in holes:
        hp = Polygon(h)
        for i, sp in enumerate(polys):
            if sp.contains(hp.representative_point()):
                shell_holes[i].append(h)
                break
        else:
            raise ValueError("穴リングの親外周が見つからない")
    result = [Polygon(r, hs) for r, hs in zip(exteriors, shell_holes)]
    return unary_union([p if p.is_valid else make_valid(p) for p in result])


def build_blocks(shp_path, stats):
    reader = shapefile.Reader(shp_path, encoding="cp932")
    all_polys = []  # ward用（空名も含む全ポリゴン）
    groups = {}     # KEY_CODE -> {"attrs":..., "geoms":[...]}
    n_total = 0
    n_empty = 0
    for sr in reader.iterShapeRecords():
        n_total += 1
        rec = sr.record.as_dict()
        geom = shape_to_polygon(sr.shape)
        all_polys.append(geom)
        name = (rec["S_NAME"] or "").strip()
        if not name:
            n_empty += 1
            continue
        key = rec["KEY_CODE"]
        attrs = {
            "key": key,
            "name": name,
            "pop": int(rec["JINKO"]),
            "hh": int(rec["SETAI"]),
            "cx": round(float(rec["X_CODE"]), NDIGITS),
            "cy": round(float(rec["Y_CODE"]), NDIGITS),
        }
        g = groups.setdefault(key, {"attrs": attrs, "geoms": []})
        if g["attrs"] != attrs:
            stats["attr_conflicts"].append((key, g["attrs"], attrs))
        g["geoms"].append(geom)
    stats["n_polygons"] = n_total
    stats["n_empty"] = n_empty
    stats["n_split_keys"] = sum(1 for v in groups.values() if len(v["geoms"]) > 1)

    features = []
    for key in sorted(groups):
        g = groups[key]
        mp = finalize(unary_union(g["geoms"]), stats, key)
        features.append({
            "type": "Feature",
            "properties": g["attrs"],  # 属性は1回だけ採用（分割ポリゴンぶんを足さない）
            "geometry": geom_to_json(mp),
        })
    return features, all_polys


def build_ward(features_all_polys, stats):
    # 丸め後の和集合：全173ポリゴン（水面などの無名ポリゴンを含む）
    rounded = []
    for g in features_all_polys:
        for p in to_polys(g):
            rp = round_polygon(p)
            if rp is not None:
                rounded.append(rp if rp.is_valid else make_valid(rp))
    u = unary_union(rounded)
    mp = finalize(u, stats, "ward")
    stats["ward_parts"] = len(mp.geoms)
    stats["ward_holes"] = sum(len(p.interiors) for p in mp.geoms)
    return {
        "type": "Feature",
        "properties": {"code": WARD_CODE, "name": WARD_NAME},
        "geometry": geom_to_json(mp),
    }


# ---------------------------------------------------------------- topojson
def decode_topology(topo):
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def arc_pts(i):
        return arcs[i] if i >= 0 else arcs[~i][::-1]

    def ring(arc_ids):
        pts = []
        for i in arc_ids:
            seg = arc_pts(i)
            pts.extend(seg if not pts else seg[1:])
        return pts

    def polygon(rings):
        rs = [ring(r) for r in rings]
        return Polygon(rs[0], rs[1:])

    def geometry(g):
        if g["type"] == "Polygon":
            return polygon(g["arcs"])
        if g["type"] == "MultiPolygon":
            return MultiPolygon([polygon(p) for p in g["arcs"]])
        raise ValueError("未対応のtype: " + g["type"])

    return geometry


def build_neighbors(topo_path, stats):
    with open(topo_path, encoding="utf-8") as f:
        topo = json.load(f)
    geometry = decode_topology(topo)
    features = []
    skipped = []
    for g in topo["objects"]["data"]["geometries"]:
        code = g["properties"]["N03_007"]
        name = g["properties"]["nam_ja"]
        if code == WARD_CODE:
            skipped.append(name)
            continue
        geom = geometry(g)
        if not geom.is_valid:
            stats["repaired"].append((code, explain_validity(geom)))
            geom = make_valid(geom)
        mp = finalize(geom, stats, code)
        features.append({
            "type": "Feature",
            "properties": {"code": code, "name": name},
            "geometry": geom_to_json(mp),
        })
    stats["neighbors_skipped"] = skipped
    features.sort(key=lambda f: f["properties"]["code"])
    return features


# ---------------------------------------------------------------- main
def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    return os.path.getsize(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shp", required=True, help="e-Stat町丁目境界 .shp（同じ場所に .dbf .shx .prj）")
    ap.add_argument("--topojson", required=True, help="東京都市区町村 13a.topojson")
    ap.add_argument("--out-dir", required=True, help="出力先（blocks/ward/neighbors.geojson）")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    stats = {"repaired": [], "attr_conflicts": []}

    block_feats, all_polys = build_blocks(args.shp, stats)
    ward_feat = build_ward(all_polys, stats)
    nb_feats = build_neighbors(args.topojson, stats)

    sizes = {}
    for fname, feats in (
        ("blocks.geojson", block_feats),
        ("ward.geojson", [ward_feat]),
        ("neighbors.geojson", nb_feats),
    ):
        sizes[fname] = write_json(
            os.path.join(args.out_dir, fname),
            {"type": "FeatureCollection", "features": feats},
        )

    pop = sum(f["properties"]["pop"] for f in block_feats)
    hh = sum(f["properties"]["hh"] for f in block_feats)
    log(f"入力ポリゴン数: {stats['n_polygons']} / 無名(S_NAME空): {stats['n_empty']}")
    log(f"blocks Feature数: {len(block_feats)} / 複数ポリゴンに分かれていたKEY_CODE: {stats['n_split_keys']}")
    log(f"人口合計: {pop} / 世帯合計: {hh} / 期待値 {EXPECTED_POP}: {'一致' if pop == EXPECTED_POP else '不一致'}")
    log(f"属性衝突: {len(stats['attr_conflicts'])} / 丸め後の修復: {len(stats['repaired'])}")
    for r in stats["repaired"]:
        log(f"  repaired: {r}")
    log(f"ward: parts={stats['ward_parts']} holes={stats['ward_holes']}")
    log(f"neighbors Feature数: {len(nb_feats)} / 除外: {stats['neighbors_skipped']}")
    for k, v in sizes.items():
        log(f"{k}: {v} bytes")
    if pop != EXPECTED_POP:
        sys.exit(1)


if __name__ == "__main__":
    main()
