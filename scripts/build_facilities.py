#!/usr/bin/env python3
"""江東区「公共施設一覧」CSV から site/data/facilities.json を作る。

使い方:
  python3 -I scripts/build_facilities.py \
      --csv data-src/facilities/131083_001_public_facility.csv \
      --boundary data-src/estat_boundary/r2ka13108.shp \
      --corrections data-src/facilities/corrections.json \
      --out site/data/facilities.json \
      --report notes/facilities-report.md

処理の決まり（notes/data-contract.md 参照）:
  1. 全項目が空の行を除く
  2. 補正の一覧（--corrections）を当てる。名称と元の値の両方が一致する行だけを直し、
     一致する行がない補正が1件でもあれば（または複数の行に一致すれば）エラーで止める。
     補正は、下の3. の区内かどうかの判定より前に当てる
  3. 経度（緯度）に小数点がなく、桁をずらすと江東区の範囲に入る値は小数点を補う
  4. 町丁目境界のどのポリゴンにも含まれず、境界から30mを超える点を除く
  5. 同一座標の組は残して報告に記録する
  6. 大区分・小区分は元データのまま
"""
import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict

import shapefile  # pyshp
from shapely.geometry import Point, shape
import shapely
from shapely.ops import unary_union
from shapely.prepared import prep

LON_RANGE = (139.76, 139.86)
LAT_RANGE = (35.58, 35.72)
BUFFER_M = 30.0
NAME_COL, CAT_COL, SUB_COL, ADDR_COL = "列1", "大区分", "小区分", "所在地_連結表記"
LAT_COL, LON_COL = "緯度", "経度"


def parse_coord(text, rng):
    """座標文字列を (値, 補ったか, 元の文字列) にする。採用できなければ値は None。"""
    s = text.strip()
    try:
        v = float(s)
    except ValueError:
        return None, False
    if "." in s:
        return v, False
    # 小数点がない: 桁をずらして範囲に入る位置を探す
    sign = -1 if s.startswith("-") else 1
    digits = s.lstrip("+-")
    for k in range(1, len(digits)):
        cand = sign * float(digits[:k] + "." + digits[k:])
        if rng[0] <= cand <= rng[1]:
            return cand, True
    return None, False


def load_corrections(path, rows):
    """補正の一覧を読み、名称と元の値の両方が一致する行にだけ当てる準備をする。

    戻り値: {csv行番号: (項目, 元の値, 直した値, 理由)}。
    一致する行が1件もない補正、複数の行に一致する補正、同じ行・同じ項目を直す補正が重なるときは SystemExit。
    """
    with open(path, encoding="utf-8") as fp:
        items = json.load(fp)
    if not isinstance(items, list):
        sys.exit(f"補正の一覧 {path} は配列ではありません")
    plan = {}
    errors = []
    for n, c in enumerate(items, 1):
        try:
            name, field = c["name"], c["field"]
            original, corrected, reason = str(c["original"]).strip(), str(c["corrected"]).strip(), c["reason"]
        except KeyError as e:
            errors.append(f"補正 {n} 件目に項目 {e} がありません")
            continue
        if field not in (LAT_COL, LON_COL):
            errors.append(f"補正 {n} 件目（{name}）：項目 {field!r} は直せません（{LAT_COL}・{LON_COL} のみ）")
            continue
        hits = [line for line, r in rows
                if r[NAME_COL].strip() == name and (r[field] or "").strip() == original]
        if len(hits) != 1:
            errors.append(f"補正 {n} 件目（{name}、{field} {original} → {corrected}）に一致する行が{len(hits)}件です"
                          "（元データが更新された可能性があります。一致する行はちょうど1件のはずです）")
            continue
        if (hits[0], field) in plan:
            errors.append(f"補正 {n} 件目（{name}）は、同じ行の同じ項目を直す補正と重なっています")
            continue
        plan[(hits[0], field)] = (original, corrected, reason)
    if errors:
        for e in errors:
            print("補正エラー:", e, file=sys.stderr)
        sys.exit("補正を当てられないため中断します")
    return plan


def make_projector(lon0, lat0):
    """30m判定用の局所平面（メートル）への等距円筒近似。"""
    kx = 111_320.0 * math.cos(math.radians(lat0))
    ky = 110_574.0

    def f(geom):
        return shapely.transform(
            geom, lambda c: ((c - [lon0, lat0]) * [kx, ky]))

    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--boundary", required=True)
    ap.add_argument("--corrections", required=True,
                    help="座標の補正の一覧（JSON）。名称と元の値の両方が一致する行にだけ当て、一致しない補正があればエラーで止める")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", help="処理記録（Markdown）の出力先。省略時は書かない")
    a = ap.parse_args()

    # --- CSV 読み込み ---
    rows = []  # (csv行番号, dict)
    with open(a.csv, encoding="utf-8-sig", newline="") as fp:
        rd = csv.DictReader(fp)
        for r in rd:
            rows.append((rd.line_num, r))
    n_input = len(rows)

    # --- 町丁目境界 ---
    sf = shapefile.Reader(a.boundary, encoding="cp932")
    polys = [shape(s.__geo_interface__) for s in sf.shapes()]
    poly_names = [rec["S_NAME"] for rec in sf.records()]
    bb = sf.bbox
    proj = make_projector((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
    union_m = unary_union([proj(p) for p in polys])
    union_prep = prep(union_m)

    plan = load_corrections(a.corrections, rows)
    corrected = []  # 補正した行
    empty_rows = []
    filled = []   # 座標を補った行
    unparsable = []
    outside = []
    near_boundary = []  # 境界外だが30m以内で区内扱いにした点
    kept = []

    for line, r in rows:
        if not any((v or "").strip() for v in r.values()):
            empty_rows.append(line)
            continue
        # 補正は、区内かどうかの判定より前に当てる
        for field in (LAT_COL, LON_COL):
            if (line, field) in plan:
                original, new, reason = plan[(line, field)]
                assert (r[field] or "").strip() == original
                r[field] = new
                corrected.append((line, r[NAME_COL].strip(), r[ADDR_COL].strip(), field, original, new, reason))
        raw_lat, raw_lon = r[LAT_COL], r[LON_COL]
        lat, lat_fixed = parse_coord(raw_lat, LAT_RANGE)
        lon, lon_fixed = parse_coord(raw_lon, LON_RANGE)
        name, addr = r[NAME_COL].strip(), r[ADDR_COL].strip()
        if lat is None or lon is None:
            unparsable.append((line, name, addr, raw_lat, raw_lon))
            continue
        if lat_fixed or lon_fixed:
            filled.append((line, name, addr, raw_lat.strip(), raw_lon.strip(), lat, lon))
        pm = proj(Point(lon, lat))
        if union_prep.covers(pm):
            inside = True
        else:
            d = union_m.distance(pm)
            if d <= BUFFER_M:
                inside = True
                near_boundary.append((line, name, addr, raw_lat.strip(), raw_lon.strip(), d))
            else:
                inside = False
                outside.append((line, name, addr, raw_lat.strip(), raw_lon.strip(), d))
        if not inside and any(c[0] == line for c in corrected):
            sys.exit(f"補正した行（CSV {line}行目 {name}）が、補正後も区外になりました。補正の値を確認してください")
        if not inside:
            continue
        kept.append((line, {
            "name": name,
            "cat": r[CAT_COL].strip(),
            "sub": r[SUB_COL].strip(),
            "lon": round(lon, 6),
            "lat": round(lat, 6),
            "addr": addr,
        }))

    if unparsable:
        for u in unparsable:
            print("座標を解釈できない行:", u, file=sys.stderr)
        sys.exit("座標を解釈できない行があるため中断します")

    out = []
    for i, (line, d) in enumerate(kept, 1):
        out.append({"id": i, "name": d["name"], "cat": d["cat"], "sub": d["sub"],
                    "lon": d["lon"], "lat": d["lat"], "addr": d["addr"]})
    with open(a.out, "w", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, separators=(",", ":"))

    # 件数の整合
    n_empty, n_filled, n_outside, n_out = len(empty_rows), len(filled), len(outside), len(out)
    n_corrected = len({c[0] for c in corrected})
    assert n_input == n_empty + n_outside + n_out, "入力 = 空行 + 区外 + 出力 が合わない"

    print(f"入力 {n_input} / 空行 {n_empty} / 補正 {n_corrected} / 補った {n_filled} / 区外 {n_outside} / 出力 {n_out}")

    if not a.report:
        return

    # 同一座標の組
    groups = defaultdict(list)
    for (line, d), o in zip(kept, out):
        groups[(d["lat"], d["lon"])].append((o["id"], line, d))
    dup = [(k, v) for k, v in groups.items() if len(v) > 1]
    dup.sort(key=lambda kv: kv[1][0][0])
    n_dup_fac = sum(len(v) for _, v in dup)

    cat_cnt = Counter(o["cat"] for o in out)
    sub_cnt = Counter((o["cat"], o["sub"]) for o in out)

    L = []
    w = L.append
    w("# 公共施設データの処理記録（facilities.json）")
    w("")
    w("- 入力：`data-src/facilities/131083_001_public_facility.csv`（江東区「公共施設一覧」）")
    w("- 境界：`data-src/estat_boundary/r2ka13108.shp`（町丁目ポリゴン %d 件。水面調査区を含む全ポリゴンの和集合で判定）" % len(polys))
    w("- 出力：`site/data/facilities.json`")
    w("- 補正の一覧：`data-src/facilities/corrections.json`（`--corrections`）")
    w("- スクリプト：`scripts/build_facilities.py`（`--csv --boundary --corrections --out --report` を引数に取る）")
    w("- 行番号はCSVファイルの行番号（1行目が見出し）")
    w("")
    w("## 件数")
    w("")
    w("| 項目 | 件数 |")
    w("|---|---:|")
    w(f"| 入力行数（見出しを除く） | {n_input} |")
    w(f"| 空行として除いた | {n_empty} |")
    w(f"| 区外として除いた | {n_outside} |")
    w(f"| **出力件数** | **{n_out}** |")
    w("")
    w(f"検算：{n_input} - {n_empty} - {n_outside} = {n_input - n_empty - n_outside}（出力件数 {n_out} と一致）。")
    w(f"座標を補正した行は {n_corrected} 件、小数点を補った行は {n_filled} 件で、どちらも区内と判定されたため出力件数 {n_out} の内数です（空行・区外の件数とは重なりません）。")
    w("")
    w("## 空行として除いた行")
    w("")
    w(f"全項目が空の行 {n_empty} 件：CSVの {empty_rows[0]}〜{empty_rows[-1]} 行目" if empty_rows == list(range(empty_rows[0], empty_rows[-1] + 1)) else "行番号：" + ", ".join(map(str, empty_rows)))
    w("")
    w("## 座標を補正した施設")
    w("")
    w("元データの座標の誤りを、補正の一覧（`corrections.json`）で直した行。名称と元の値の両方が一致する行にだけ当て、")
    w("区内かどうかの判定より前に当てています。一致する行が見つからない補正が1件でもあれば、スクリプトはエラーで止まります。")
    w("")
    if corrected:
        w("| CSV行 | 名称 | 住所 | 項目 | 元の値 | 直した値 | 直した座標が入る町丁目 | 理由 |")
        w("|---:|---|---|---|---:|---:|---|---|")
        kept_by_line = {line: d for line, d in kept}
        for line, name, addr, field, original, new, reason in corrected:
            d = kept_by_line[line]
            pt = Point(d["lon"], d["lat"])
            towns = [poly_names[i] for i, pg in enumerate(polys) if poly_names[i].strip() and pg.covers(pt)]
            w(f"| {line} | {name} | {addr} | {field} | {original} | {new} | {'、'.join(towns) if towns else '（なし）'} | {reason} |")
    else:
        w("該当なし")
    w("")
    w("## 座標を補った施設")
    w("")
    w("経度に小数点がなく、桁をずらすと江東区の範囲（経度139.76〜139.86、緯度35.58〜35.72）に入る値。")
    w("")
    if filled:
        w("| CSV行 | 名称 | 住所 | 元の緯度 | 元の経度 | 採用した緯度 | 採用した経度 |")
        w("|---:|---|---|---|---|---:|---:|")
        for line, name, addr, rl, ro, lat, lon in filled:
            w(f"| {line} | {name} | {addr} | {rl} | {ro} | {lat:.6f} | {lon:.6f} |")
    else:
        w("該当なし")
    w("")
    w("## 区外として除いた施設")
    w("")
    w(f"町丁目境界のどのポリゴンにも含まれず、境界線からも{BUFFER_M:.0f}mを超えて離れている点。")
    w("")
    if outside:
        w("| CSV行 | 名称 | 住所 | 元の緯度 | 元の経度 | 境界までの距離（概算m） |")
        w("|---:|---|---|---|---|---:|")
        for line, name, addr, rl, ro, d in outside:
            w(f"| {line} | {name} | {addr} | {rl} | {ro} | {d:,.0f} |")
    else:
        w("該当なし")
    w("")
    w("注意：")
    for line, name, addr, rl, ro, d in outside:
        if "江東区" in addr:
            w(f"- {name}（{line}行目）は住所が江東区内なのに、座標が区の南端より約{d/1000:.1f}km外にあります。緯度の小数第1位（35.5xxxx と 35.6xxxx）の誤記の可能性があります。補正の一覧に入っていないため除外しています。元データの座標を確認して補正の一覧に加えると地図に載せられます。")
        else:
            w(f"- {name}（{line}行目）は住所が江東区外（{addr}）の施設で、区外として妥当です。")
    w("")
    w("## 境界線から30m以内で区内扱いにした点")
    w("")
    if near_boundary:
        w("| CSV行 | 名称 | 住所 | 緯度 | 経度 | 境界までの距離（概算m） |")
        w("|---:|---|---|---|---|---:|")
        for line, name, addr, rl, ro, d in near_boundary:
            w(f"| {line} | {name} | {addr} | {rl} | {ro} | {d:.1f} |")
    else:
        w("該当なし（ポリゴンの外にあって30m以内、という点はありませんでした）")
    w("")
    w("## 同じ座標に複数の施設がある組")
    w("")
    w(f"{len(dup)} 組・{n_dup_fac} 施設。すべてそのまま出力しています（`id` は facilities.json の id）。")
    w("")
    for (lat, lon), v in dup:
        w(f"- ({lon:.6f}, {lat:.6f})")
        for fid, line, d in v:
            w(f"  - id {fid}（CSV {line}行）{d['name']}［{d['cat']} / {d['sub']}］ {d['addr']}")
    w("")
    w("## 大区分・小区分ごとの件数（出力した施設）")
    w("")
    w("値は元データのままです。")
    w("")
    w("| 大区分 | 小区分 | 件数 |")
    w("|---|---|---:|")
    for cat, n in sorted(cat_cnt.items(), key=lambda kv: (-kv[1], kv[0])):
        w(f"| **{cat}** | （計） | **{n}** |")
        for (c, s), m in sorted(((k, v) for k, v in sub_cnt.items() if k[0] == cat), key=lambda kv: (-kv[1], kv[0][1])):
            w(f"| {c} | {s} | {m} |")
    w(f"| 合計 | | {n_out} |")
    w("")
    with open(a.report, "w", encoding="utf-8") as fp:
        fp.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
