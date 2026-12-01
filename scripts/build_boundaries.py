#!/usr/bin/env python3
"""江東区の背景地図用GeoJSON（blocks / ward / neighbors）を作る。

使い方:
  python3 -I scripts/build_boundaries.py \
      --shp data-src/estat_boundary/r2ka13108.shp \
      --topojson data-src/tokyo_municipalities/13a.topojson \
      --age-zip data-src/estat_population/T001082_13.zip \
      --out-dir site/data/koto

出力はすべて UTF-8・改行なし1行・座標は小数第6位丸め。
ポリゴンの向きは D3 (d3-geo) 流：外周が時計回り、穴が反時計回り。
"""
import argparse
import csv
import io
import json
import os
import sys
import zipfile

import shapefile  # pyshp
from shapely.geometry import MultiPolygon, Polygon, mapping
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
from shapely.validation import explain_validity, make_valid

NDIGITS = 6
WARD_CODE = "13108"
WARD_NAME = "江東区"
EXPECTED_POP = 524310

# 年代別人口（令和2年国勢調査 小地域集計 統計表 T001082）
AGE_ZIP_MEMBER = "tblT001082C13.txt"
AGE_COLUMNS = {  # age のキー -> 統計表の項目コード（総数）
    "u15": "T001082017",     # 15歳未満
    "a15_64": "T001082018",  # 15〜64歳
    "a65": "T001082019",     # 65歳以上
    "a75": "T001082020",     # 75歳以上（a65 の内数）
}
# 江東区全体の行（KEY_CODE = 13108）の値と照合する
EXPECTED_AGE = {"u15": 66472, "a15_64": 341716, "a65": 110002, "a75": 54659}

# 統計表の列：T001082001（総数）、T001082002〜016（5歳階級）、T001082017〜020（4区分）。
# 2行目の項目名が、ここに書いた「総数」の年代であること（男・女の列でないこと）を確かめる。
AGE_TOTAL_COL = "T001082001"
AGE_5Y_LABELS = [  # T001082002〜T001082016 の順。項目名は「総数」＋年代（全角）
    "０～４歳", "５～９歳", "１０～１４歳", "１５～１９歳", "２０～２４歳", "２５～２９歳",
    "３０～３４歳", "３５～３９歳", "４０～４４歳", "４５～４９歳", "５０～５４歳", "５５～５９歳",
    "６０～６４歳", "６５～６９歳", "７０～７４歳",
]
AGE_5Y_COLUMNS = [f"T001082{n:03d}" for n in range(2, 17)]
EXPECTED_COLUMN_NAMES = {AGE_TOTAL_COL: "総数、年齢「不詳」含む"}
EXPECTED_COLUMN_NAMES.update({c: "総数" + lab for c, lab in zip(AGE_5Y_COLUMNS, AGE_5Y_LABELS)})
EXPECTED_COLUMN_NAMES.update({
    "T001082017": "総数１５歳未満",
    "T001082018": "総数１５～６４歳",
    "T001082019": "総数６５歳以上",
    "T001082020": "総数７５歳以上",
})
CHECK_COLUMNS = [AGE_TOTAL_COL] + AGE_5Y_COLUMNS + list(AGE_COLUMNS.values())  # 001〜020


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


# ---------------------------------------------------------------- 年代別人口
def read_age_table(zip_path):
    """T001082 のzip（展開しない）から江東区の行を読む。KEY_CODE -> {列名: 値} の辞書。"""
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        if names != [AGE_ZIP_MEMBER]:
            raise SystemExit(f"エラー: {zip_path} の中身が想定と違う: {names}")
        text = z.read(AGE_ZIP_MEMBER).decode("cp932")
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[0]  # 1行目=項目コード、2行目=項目名、3行目以降=データ
    need = ["KEY_CODE", "HYOSYO", "NAME", "HTKSYORI", "HTKSAKI", "GASSAN"] + CHECK_COLUMNS
    missing = [c for c in need if c not in header]
    if missing:
        raise SystemExit(f"エラー: 統計表に項目がない: {missing}")
    idx = {c: header.index(c) for c in need}
    # 項目名の確認（2行目）：使う列が、想定どおりの年代の「総数」であること
    wrong = []
    for c in CHECK_COLUMNS:
        got = rows[1][idx[c]] if len(rows) > 1 and len(rows[1]) > idx[c] else None
        if got != EXPECTED_COLUMN_NAMES[c]:
            wrong.append(f"{c}: 想定 {EXPECTED_COLUMN_NAMES[c]!r} / 実際 {got!r}")
    if wrong:
        for w in wrong:
            log("エラー: 項目名が想定と違う " + w)
        raise SystemExit("統計表の項目名の確認に失敗したため、何も書き出さずに止めた")
    table = {}
    for r in rows[2:]:
        if not r or not r[idx["KEY_CODE"]].startswith(WARD_CODE):
            continue
        key = r[idx["KEY_CODE"]]
        if key in table:
            raise SystemExit(f"エラー: 統計表に KEY_CODE の重複: {key}")
        table[key] = {c: r[i] for c, i in idx.items()}
    return table


def parse_age_value(v, key, col):
    """数字ならint、'X'(秘匿)ならNone、'-'(該当なし)なら0。それ以外はエラー。"""
    if v == "X":
        return None
    if v == "-":
        return 0
    if v.isdigit():
        return int(v)
    raise SystemExit(f"エラー: {key} の {col} に想定外の値: {v!r}")


def check_table_consistency(table, errors, stats):
    """統計表の内部の整合（江東区の行すべて）。

    総数（001）、5歳階級（002〜016）、4区分（017〜020）の間に次の関係があること。
      15歳未満 = 0〜4歳 + 5〜9歳 + 10〜14歳
      15〜64歳 = 15〜19歳 + ... + 60〜64歳
      75歳以上 <= 65歳以上
      65歳以上 - 75歳以上 = 65〜69歳 + 70〜74歳
      15歳未満 + 15〜64歳 + 65歳以上 <= 総数
    20個の値がすべて数値の行は5つの関係すべてを確かめる（strict）。
    '-'（該当なし）を含み 'X' を含まない行も、'-' を0として5つの関係すべてを確かめる（lax）。
    'X'（秘匿）の行は確かめない。
    """
    c5 = AGE_5Y_COLUMNS  # 002〜016
    u15c, a1564c, a65c, a75c = (AGE_COLUMNS[k] for k in ("u15", "a15_64", "a65", "a75"))
    relations = [  # (名前, 使う列, 判定)
        ("15歳未満", [u15c] + c5[0:3], lambda g: g[u15c] == sum(g[c] for c in c5[0:3])),
        ("15〜64歳", [a1564c] + c5[3:13], lambda g: g[a1564c] == sum(g[c] for c in c5[3:13])),
        ("75歳以上<=65歳以上", [a75c, a65c], lambda g: g[a75c] <= g[a65c]),
        ("65歳以上-75歳以上", [a65c, a75c] + c5[13:15], lambda g: g[a65c] - g[a75c] == sum(g[c] for c in c5[13:15])),
        ("3区分の和<=総数", [AGE_TOTAL_COL, u15c, a1564c, a65c], lambda g: g[u15c] + g[a1564c] + g[a65c] <= g[AGE_TOTAL_COL]),
    ]
    n_strict = n_lax = n_skipped = n_rel = 0
    for key in sorted(table):
        row = table[key]
        raw = {c: row[c] for c in CHECK_COLUMNS}
        if any(v == "X" for v in raw.values()):
            n_skipped += 1
            continue
        if all(v.isdigit() for v in raw.values()):
            n_strict += 1
        elif all(v.isdigit() or v == "-" for v in raw.values()):
            n_lax += 1
        else:
            bad = {c: v for c, v in raw.items() if not (v.isdigit() or v in ("X", "-"))}
            errors.append(f"統計表 {key} {row['NAME']}: 想定外の値 {bad}")
            continue
        g = {c: (int(v) if v.isdigit() else 0) for c, v in raw.items()}
        for name, cols, ok in relations:
            if not ok(g):
                vals = {c[-3:]: raw[c] for c in cols}
                errors.append(f"統計表 {key} {row['NAME']}: 「{name}」が成り立たない {vals}")
            n_rel += 1
    stats["table_rows"] = len(table)
    stats["table_strict"] = n_strict
    stats["table_lax"] = n_lax
    stats["table_skipped"] = n_skipped
    stats["table_relations"] = n_rel


def check_totals(block_feats, table, secret, town_dests, errors, stats):
    """町丁目ごとの総数（T001082001）と境界データの pop の照合。

    食い違いを通すのは、次の場合だけ。
      - 統計表の値が '-' で pop が 0（該当なし）
      - 統計表の値が 'X' で、秘匿の合算元（HTKSYORI=2）として扱っている町丁目
      - 合算先の町丁目：統計表の総数 = pop + 合算元の町丁目の pop の合計。
        合算元の一覧が、合算先の行の GASSAN と一致すること
    合算先が町名の単位のときは、町名の行の総数 = 町名に属する町丁目の公表値（X と - は0）の合計
    + 合算元の町丁目の pop の合計、も確かめる。
    """
    pop_of = {f["properties"]["key"]: f["properties"]["pop"] for f in block_feats}
    sources = {}  # 合算先 KEY_CODE -> [合算元 KEY_CODE]
    for key, _name, dest in secret:
        sources.setdefault(dest, []).append(key)
    secret_keys = {key for key, _n, _d in secret}
    exact = dash_zero = 0
    explained = []  # (key, name, pop, 統計表の総数, 理由)
    for f in block_feats:
        p = f["properties"]
        key, pop = p["key"], p["pop"]
        label = f"{key} {p['name']}"
        tv = table[key][AGE_TOTAL_COL]
        srcs = sources.get(key, [])
        if tv == "X":
            if key not in secret_keys:
                errors.append(f"総数の照合 {label}: 統計表の総数が X だが、秘匿の合算元として扱っていない")
            else:
                explained.append((key, p["name"], pop, "X", f"秘匿の合算元。{table[key]['HTKSAKI']} に合算されて公表"))
        elif key in secret_keys:
            errors.append(f"総数の照合 {label}: 年代別の値は X だが、総数が {tv!r} で X でない")
        elif tv == "-":
            if pop != 0 or srcs:
                errors.append(f"総数の照合 {label}: 統計表の総数が '-' だが pop={pop}")
            else:
                dash_zero += 1
                explained.append((key, p["name"], pop, "-", "該当なし。pop も 0"))
        elif tv.isdigit():
            if srcs:
                want = pop + sum(pop_of[s] for s in srcs)
                gassan = set(table[key]["GASSAN"].split(";")) - {""}
                if gassan != {s[len(WARD_CODE):] for s in srcs}:
                    errors.append(f"総数の照合 {label}: 合算元 {sorted(srcs)} が GASSAN {table[key]['GASSAN']!r} と一致しない")
                if int(tv) != want:
                    errors.append(f"総数の照合 {label}: 統計表の総数 {tv} ≠ pop {pop} + 合算元の pop の合計 {want - pop}")
                else:
                    detail = " + ".join(f"{pop_of[s]}（{s}）" for s in srcs)
                    explained.append((key, p["name"], pop, int(tv), f"合算先。総数 {tv} = pop {pop} + 合算元の pop {detail}"))
            elif int(tv) != pop:
                errors.append(f"総数の照合 {label}: 統計表の総数 {tv} ≠ pop {pop}")
            else:
                exact += 1
        else:
            errors.append(f"総数の照合 {label}: 統計表の総数に想定外の値 {tv!r}")
    # 合算先が blocks.geojson にない町名の単位：町名の行の総数を、公表値と合算元の pop から組み立てて確かめる
    for dest_key in sorted(town_dests):
        row = table[dest_key]
        srcs = sources.get(dest_key, [])
        if not row[AGE_TOTAL_COL].isdigit():
            errors.append(f"総数の照合 {dest_key} {row['NAME']}: 町名の行の総数が数値でない: {row[AGE_TOTAL_COL]!r}")
            continue
        prefix = dest_key[:-1]
        published = sum(int(r[AGE_TOTAL_COL]) for k, r in table.items()
                        if r["HYOSYO"] == "4" and k.startswith(prefix) and r[AGE_TOTAL_COL].isdigit())
        want = published + sum(pop_of[s] for s in srcs)
        gassan = set(row["GASSAN"].split(";")) - {""}
        if gassan != {s[len(WARD_CODE):] for s in srcs}:
            errors.append(f"総数の照合 {dest_key} {row['NAME']}: 合算元 {sorted(srcs)} が GASSAN {row['GASSAN']!r} と一致しない")
        if int(row[AGE_TOTAL_COL]) != want:
            errors.append(f"総数の照合 {dest_key} {row['NAME']}: 町名の行の総数 {row[AGE_TOTAL_COL]} ≠ 町丁目の公表値の合計 {published} + 合算元の pop の合計 {want - published}")
        stats.setdefault("town_total_checks", []).append(
            (dest_key, row["NAME"], int(row[AGE_TOTAL_COL]), published, want - published))
    stats["total_exact"] = exact
    stats["total_dash_zero"] = dash_zero
    stats["total_explained"] = explained


def check_output_age(block_feats, secret, table, errors, stats):
    """出力する age の整合：a75 <= a65。u15 + a15_64 + a65 が pop を超えるのは、秘匿の合算先だけ。

    合算先でも、超えてよいのは統計表の総数（= pop + 合算元の pop）まで。
    """
    dests = {dest for _k, _n, dest in secret}
    n_checked = 0
    over = []
    for f in block_feats:
        p = f["properties"]
        a = p.get("age")
        if a is None:
            continue  # 年代別人口の組み立てに失敗した町丁目。すでにエラーになっている
        n_checked += 1
        label = f"{p['key']} {p['name']}"
        if a["a75"] > a["a65"]:
            errors.append(f"出力の整合 {label}: a75 {a['a75']} > a65 {a['a65']}")
        s = a["u15"] + a["a15_64"] + a["a65"]
        if s > p["pop"]:
            if p["key"] not in dests:
                errors.append(f"出力の整合 {label}: u15+a15_64+a65 = {s} が pop {p['pop']} を超える（秘匿の合算先ではない）")
            elif s > int(table[p["key"]][AGE_TOTAL_COL]):
                errors.append(f"出力の整合 {label}: u15+a15_64+a65 = {s} が統計表の総数 {table[p['key']][AGE_TOTAL_COL]} を超える")
            else:
                over.append((p["key"], p["name"], s, p["pop"]))
    stats["out_checked"] = n_checked
    stats["out_over"] = over


def attach_age(block_feats, table, stats):
    """各町丁目に age（と、秘匿なら age_merged_into）を付ける。

    秘匿(HTKSYORI=2, 値X)の町丁目は age を全部0にし、HTKSAKI（合算先の町丁字コード。
    先頭に市区町村コード 13108 を付けると KEY_CODE になる）を age_merged_into に入れる。
    検査にひとつでも失敗したら、何も書かずに止める。
    """
    block_keys = {f["properties"]["key"] for f in block_feats}
    unmatched = sorted(block_keys - set(table))
    if unmatched:
        raise SystemExit(f"エラー: 統計表に結びつかない町丁目 {len(unmatched)}件: {unmatched}")

    secret = []      # (key, name, dest_key)
    town_dests = set()  # 合算先が町名の単位（blocks.geojson にない）の KEY_CODE
    n_na_all = 0     # 4つとも '-' の町丁目
    n_na_part = 0    # 一部の項目だけ '-' の町丁目
    n_na_values = 0  # '-' の値の総数
    errors = []
    for f in block_feats:
        p = f["properties"]
        row = table[p["key"]]
        vals = {k: parse_age_value(row[c], p["key"], c) for k, c in AGE_COLUMNS.items()}
        n_secret = sum(v is None for v in vals.values())
        htk = row["HTKSYORI"]
        if n_secret not in (0, len(vals)):
            errors.append(f"{p['key']} {p['name']}: 秘匿(X)が一部の項目だけ")
            continue
        if n_secret:  # 秘匿
            dest = row["HTKSAKI"]
            if htk != "2" or not dest:
                errors.append(f"{p['key']} {p['name']}: 値はXだが HTKSYORI={htk!r} HTKSAKI={dest!r}")
                continue
            dest_key = WARD_CODE + dest
            drow = table.get(dest_key)
            if drow is None:
                errors.append(f"{p['key']} {p['name']}: 合算先 {dest_key} が統計表にない")
            elif drow["HTKSYORI"] != "1" or p["key"][len(WARD_CODE):] not in drow["GASSAN"].split(";"):
                errors.append(f"{p['key']} {p['name']}: 合算先 {dest_key} の HTKSYORI/GASSAN が合わない")
            if dest_key not in block_keys:
                # 町丁目でないなら、統計表の町名の単位（HYOSYO=3）の行でなければならない
                if drow is None or drow["HYOSYO"] != "3":
                    errors.append(f"{p['key']} {p['name']}: 合算先 {dest_key} は blocks.geojson にも統計表の町名の行にもない")
                else:
                    town_dests.add(dest_key)
            secret.append((p["key"], p["name"], dest_key))
            p["age"] = {k: 0 for k in AGE_COLUMNS}
            p["age_merged_into"] = dest_key
        else:
            if htk == "2":
                errors.append(f"{p['key']} {p['name']}: HTKSYORI=2 なのに値がXでない")
                continue
            na = sum(1 for c in AGE_COLUMNS.values() if row[c] == "-")
            n_na_values += na
            if na == len(AGE_COLUMNS):
                n_na_all += 1
            elif na:
                n_na_part += 1
            p["age"] = vals
    stats["secret"] = secret
    stats["na_all"] = n_na_all
    stats["na_part"] = n_na_part
    stats["na_values"] = n_na_values

    # 町名の単位に合算された分 = 合算先の町名の行の値 - その町名に属する町丁目の公表値の合計
    # （町丁目の値は X と - を0として足す。町丁目の KEY_CODE は町名の KEY_CODE の末尾の0を除いた部分で始まる）
    town_merged = {k: 0 for k in AGE_COLUMNS}
    stats["town_merged_detail"] = []
    for dest_key in sorted(town_dests):
        prefix = dest_key[:-1]
        children = [r for kk, r in table.items() if r["HYOSYO"] == "4" and kk.startswith(prefix)]
        detail = {}
        for k, c in AGE_COLUMNS.items():
            published = sum(parse_age_value(r[c], r["KEY_CODE"], c) or 0 for r in children)
            amount = parse_age_value(table[dest_key][c], dest_key, c) - published
            if amount < 0:
                errors.append(f"{dest_key} {table[dest_key]['NAME']}: {k} の町名の値が町丁目の公表値の合計より小さい")
            detail[k] = amount
            town_merged[k] += amount
        stats["town_merged_detail"].append((dest_key, table[dest_key]["NAME"], detail))
    stats["town_merged"] = town_merged

    # 各年代の「全町丁目の合計 + 町名の単位に合算された分」を、統計表の江東区全体の行(13108)と照合する
    ward_row = table.get(WARD_CODE)
    sums = {k: sum(f["properties"]["age"][k] for f in block_feats) for k in AGE_COLUMNS}
    stats["age_sums"] = sums
    stats["age_ward_row"] = {k: parse_age_value(ward_row[c], WARD_CODE, c) for k, c in AGE_COLUMNS.items()}
    for k in AGE_COLUMNS:
        if stats["age_ward_row"][k] != EXPECTED_AGE[k]:
            errors.append(f"統計表の江東区全体の行 {k}={stats['age_ward_row'][k]} が期待値 {EXPECTED_AGE[k]} と違う")
        if sums[k] + town_merged[k] != EXPECTED_AGE[k]:
            errors.append(f"{k}: 町丁目の合計 {sums[k]} + 町名の単位に合算された分 {town_merged[k]} が江東区全体の値 {EXPECTED_AGE[k]} と一致しない")
    # 追加の検査：統計表の内部の整合、町丁目ごとの総数の照合、出力の整合
    check_table_consistency(table, errors, stats)
    check_totals(block_feats, table, secret, town_dests, errors, stats)
    check_output_age(block_feats, secret, table, errors, stats)
    if errors:
        for e in errors:
            log("エラー: " + e)
        raise SystemExit("年代別人口の検査に失敗したため、何も書き出さずに止めた")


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
    ap.add_argument("--age-zip", required=True, help="年代別人口 T001082（東京都分）のzip。展開せず直接読む")
    ap.add_argument("--out-dir", required=True, help="出力先（blocks/ward/neighbors.geojson）")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    stats = {"repaired": [], "attr_conflicts": []}

    block_feats, all_polys = build_blocks(args.shp, stats)
    attach_age(block_feats, read_age_table(args.age_zip), stats)  # 失敗したら書き出す前に止まる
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
    a = stats["age_sums"]
    t = stats["town_merged"]
    log(f"年代別人口の町丁目の合計: 15歳未満 {a['u15']} / 15〜64歳 {a['a15_64']} / 65歳以上 {a['a65']} / 75歳以上 {a['a75']}")
    log(f"町名の単位に合算された分: 15歳未満 {t['u15']} / 15〜64歳 {t['a15_64']} / 65歳以上 {t['a65']} / 75歳以上 {t['a75']}")
    for dk, dn, d in stats["town_merged_detail"]:
        log(f"  {dk} {dn}: {d}")
    log("  （両者の和は江東区全体の行の値と一致）")
    log(f"年齢「不詳」: 区全体の行から {pop - sum(stats['age_ward_row'][k] for k in ('u15', 'a15_64', 'a65'))}人（pop合計 - 区全体の行の3区分合計）"
        f" / 町丁目のageから {pop - a['u15'] - a['a15_64'] - a['a65']}人（町名の単位に合算された分を含む）")
    log(f"秘匿(X)の町丁目 {len(stats['secret'])}件:")
    for key, name, dest in stats["secret"]:
        log(f"  {key} {name} -> {dest}")
    log(f"検査1 町丁目ごとの総数(T001082001)とpopの照合: {len(block_feats)}件 = 一致 {stats['total_exact']}"
        f" + 該当なし('-')でpop 0 {stats['total_dash_zero']} + 秘匿の合算で説明できる食い違い・秘匿 {len(stats['total_explained']) - stats['total_dash_zero']}")
    for key, name, popv, tv, why in stats["total_explained"]:
        if tv != "-":
            log(f"  {key} {name}: pop {popv} / 統計表 {tv} / {why}")
    for dk, dn, tot, published, merged in stats.get("town_total_checks", []):
        log(f"  町名の行 {dk} {dn}: 総数 {tot} = 町丁目の公表値の合計 {published} + 合算元のpopの合計 {merged}")
    log(f"検査2 項目名の確認: {len(CHECK_COLUMNS)}列（T001082001〜020）すべて想定どおりの「総数」")
    log(f"検査3 統計表の内部の整合: 江東区の行 {stats['table_rows']}行 = 全値が数値 {stats['table_strict']}"
        f" + '-'を含む {stats['table_lax']}（'-'は0として確認） + 秘匿X（対象外） {stats['table_skipped']}。"
        f" 関係の確認 {stats['table_relations']}回、すべて成立")
    log(f"検査4 出力の整合: age のある町丁目 {stats['out_checked']}件で a75 <= a65。"
        f" u15+a15_64+a65 が pop を超える町丁目 {len(stats['out_over'])}件: "
        + (", ".join(f"{k} {n}（{s} > pop {p}）" for k, n, s, p in stats["out_over"]) or "なし"))
    log(f"該当なし('-')のみの町丁目: {stats['na_all']}件 / 一部の項目だけ'-': {stats['na_part']}件 / '-'の値: {stats['na_values']}個")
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
