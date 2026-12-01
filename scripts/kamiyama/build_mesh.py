#!/usr/bin/env python3
"""令和2年国勢調査の 250 m メッシュ人口から、神山町の site/data/kamiyama/mesh.json を作る。

使い方（リポジトリのルートで実行。先に build_boundaries.py を実行しておく）:
    python3 -I scripts/kamiyama/build_mesh.py

入力（data-src/kamiyama/）:
    estat_T001142_5034.zip, estat_T001142_5134.zip
        地域メッシュ統計 4次メッシュ（250 m、分割地域メッシュ）「人口及び世帯」（統計表 T001142）。
        CP932 の CSV、先頭2行が見出し（1行目が項目コード、2行目が項目名）
出力: {"meta": {...}, "size_m": 250, "cells": [[メッシュコード, 中心の経度, 中心の緯度, 人口], ...]}
    - 人口は T001142001「人口（総数）」。秘匿の処理（HTKSYORI）は年齢などの内訳だけにかかり、総数は公表されている
      （下で、総数が数値であることを確かめる）
    - 中心が町の外形（ward.geojson）の中にあり、人口が 1 以上のメッシュ。メッシュコードの順
    - 中心の座標はメッシュコードから計算する（地域メッシュは世界測地系 JGD2011 の緯度経度で区切られている。
      小地域境界も JGD2011 なので、変換はしない）
検査:
    - 2つのファイルの見出しが想定どおり（T001142001 が「人口（総数）」）
    - 人口の合計と、小地域の人口の合計（4,647）の差。町の外形にかかるメッシュ全体の人口と、中心が町の外にある
      メッシュの人口も出す
    - 位置の整合：メッシュの中心が入る小地域ごとに人口を足し、小地域の人口と比べる
"""
import csv
import io
import json
import os
import sys
import zipfile
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kmy_common as C  # noqa: E402

from shapely.geometry import Point, box  # noqa: E402

POP_COL = 'T001142001'
POP_LABEL = '人口（総数）'
SIZE_M = 250
MAX_DIFF = 40   # 小地域の合計との差の許容（人）。超えたら止める


def read_tables():
    rows = []
    for zname in C.F_MESH:
        C.check_sha256(zname)
        z = zipfile.ZipFile(C.src(zname))
        names = [n for n in z.namelist() if n.endswith('.txt')]
        assert len(names) == 1, names
        text = z.read(names[0]).decode('cp932')
        rd = csv.reader(io.StringIO(text))
        head = next(rd)
        labels = next(rd)
        i = head.index(POP_COL)
        if labels[i].strip().replace('　', '') != POP_LABEL:
            sys.exit(f'{zname}: {POP_COL} の項目名が想定と違う: {labels[i]!r}')
        ih, ik = head.index('HTKSYORI'), head.index('KEY_CODE')
        for r in rd:
            if not r or not r[ik]:
                continue
            rows.append({'code': r[ik], 'pop_raw': r[i], 'htk': r[ih], 'file': zname})
    return rows


def main():
    ward = C.load_ward()
    blocks = C.load_blocks()
    rows = read_tables()
    codes = [r['code'] for r in rows]
    assert len(set(codes)) == len(codes), 'メッシュコードの重複'
    assert all(len(c) == 10 for c in codes), '250 m メッシュ（10桁）でないコード'
    # 1次メッシュとファイルの対応
    for r in rows:
        assert r['file'].endswith(f'_{r["code"][:4]}.zip'), r

    cells, stats = [], defaultdict(int)
    by_block = defaultdict(int)
    nonnum = []
    for r in rows:
        x0, y0, dx, dy, _ = C.mesh_box(r['code'])
        cell = box(x0, y0, x0 + dx, y0 + dy)
        if not cell.intersects(ward):
            continue
        try:
            pop = int(r['pop_raw'])
        except ValueError:
            nonnum.append((r['code'], r['pop_raw']))
            continue
        lon, lat = C.mesh_center(r['code'])
        inside = ward.covers(Point(lon, lat))
        stats['touch_cells'] += 1
        stats['touch_pop'] += pop
        if not inside:
            stats['center_out_cells_pop'] += (pop > 0)
            stats['center_out_pop'] += pop
            continue
        if pop < 1:
            stats['center_in_zero'] += 1
            continue
        blk = [b['name'] for b, g in blocks if g.covers(Point(lon, lat))]
        assert len(blk) == 1, (r['code'], blk)
        by_block[blk[0]] += pop
        stats[f'htk_{r["htk"] or "none"}'] += 1
        cells.append([int(r['code']), round(lon, C.NDIGITS), round(lat, C.NDIGITS), pop])
    if nonnum:
        sys.exit(f'人口が数値でないメッシュ: {nonnum[:10]}')
    cells.sort()
    total = sum(c[3] for c in cells)
    diff = total - C.EXPECTED_POP
    if abs(diff) > MAX_DIFF:
        sys.exit(f'メッシュの人口の合計 {total} と小地域の合計 {C.EXPECTED_POP} の差が大きい: {diff}')

    srcs = C.read_sources_tsv()
    out = {
        'meta': {
            'source': '政府統計の総合窓口（e-Stat）令和2年国勢調査 地域メッシュ統計（4次メッシュ・250 m）人口及び世帯（T001142）',
            'url': [srcs[z]['url'] for z in C.F_MESH],
            'license': '政府統計の総合窓口（e-Stat）利用規約（CC BY 4.0 互換）',
            'license_url': 'https://www.e-stat.go.jp/terms-of-use',
            'pop': '人口（総数） T001142001',
            'datum': 'JGD2011',
            'select': '中心が町の中にあり、人口が1以上のメッシュ',
            'cells': len(cells),
            'pop_total': total,
            'pop_blocks_total': C.EXPECTED_POP,
        },
        'size_m': SIZE_M,
        'cells': cells,
    }
    path = C.out('mesh.json')
    C.write_json(path, out)

    # ---- 読み直して検査 ----
    m = json.load(open(path, encoding='utf-8'))
    assert len(m['cells']) == m['meta']['cells']
    assert sum(c[3] for c in m['cells']) == total
    for code, lon, lat, pop in m['cells']:
        assert isinstance(code, int) and pop >= 1
        assert ward.covers(Point(lon, lat))
        clon, clat = C.mesh_center(code)
        assert abs(clon - lon) < 1e-6 and abs(clat - lat) < 1e-6
        x0, y0, dx, dy, _ = C.mesh_box(code)
        assert x0 < lon < x0 + dx and y0 < lat < y0 + dy
    # メッシュの大きさ（m）：東西 dx × M_PER_DEG_LON、南北 dy × M_PER_DEG_LAT
    _, _, dx, dy, _ = C.mesh_box(m['cells'][0][0])

    report = {
        'cells': len(cells), 'pop_total': total, 'pop_blocks_total': C.EXPECTED_POP, 'diff': diff,
        'cells_touching_town': stats['touch_cells'], 'pop_touching_town': stats['touch_pop'],
        'center_outside_town_cells_with_pop': stats['center_out_cells_pop'],
        'center_outside_town_pop': stats['center_out_pop'],
        'center_inside_zero_pop_cells': stats['center_in_zero'],
        'htksyori_of_output_cells': {k[4:]: v for k, v in stats.items() if k.startswith('htk_')},
        'mesh_size_m': [round(dx * C.M_PER_DEG_LON, 1), round(dy * C.M_PER_DEG_LAT, 1)],
        'pop_by_block_mesh_vs_census': {b['name']: [by_block.get(b['name'], 0), b['pop']] for b, _ in blocks},
        'pop_hist': {
            '1-4': sum(1 for c in cells if c[3] < 5), '5-9': sum(1 for c in cells if 5 <= c[3] < 10),
            '10-29': sum(1 for c in cells if 10 <= c[3] < 30), '30-99': sum(1 for c in cells if 30 <= c[3] < 100),
            '100+': sum(1 for c in cells if c[3] >= 100)},
        'pop_max_cells': sorted(cells, key=lambda c: -c[3])[:10],
        'bytes': os.path.getsize(path),
    }
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
