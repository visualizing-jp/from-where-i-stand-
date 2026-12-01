#!/usr/bin/env python3
"""神山町の設定 site/data/kamiyama/city.json を作る。

使い方（リポジトリのルートで実行。build_boundaries・build_facilities・build_mesh のあとに）:
    python3 -I scripts/kamiyama/build_city.py

city.json は人が読む設定なので、整えた JSON で書く。値を変えるときは、このスクリプトを直して実行し直す
（地点はメッシュ人口と施設の位置から決めるので、データを作り直したときに検査し直せるようにしている）。

地点（presets）の決め方:
    - 「神領（役場）」：facilities.json の「神山町役場」の位置
    - ほかは、大字ごとに人口がいちばん多いメッシュの中心。ただし、いちばん多いメッシュが老人ホームなどの
      施設の入所者の多い場所（神領の 216 人・101 人のメッシュ）にならないよう、神領は役場の1点だけにする
    - 阿野（人口がいちばん多い大字で、東の広野と西の阿川に分かれる）は2点。名前の地区名は、
      そのメッシュの中心から 150 m 以内にある公民館の名前から取る（検査で確かめる）
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kmy_common as C  # noqa: E402

from shapely.geometry import Point  # noqa: E402

# (ボタンの名前, 大字, メッシュコード（None は役場）, 地区名を確かめる公民館（None は確かめない）, その大字での人口の順位)
PRESETS = [
    ('神領（役場）', '神領', None, None, None),
    ('阿野（広野）', '阿野', 5134033211, '広野公民館', 1),
    ('阿野（阿川）', '阿野', 5134020832, '阿川公民館', None),
    ('鬼籠野', '鬼籠野', 5034737141, None, 1),
    ('下分', '下分', 5034725541, None, 1),
    ('上分', '上分', 5034724243, None, 1),
]

SOURCES = [
    {'label': '施設（役場・集会施設）', 'name': '国土数値情報（市町村役場等及び公的集会施設データ）',
     'url': 'https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-P05-2022.html', 'after': '2022年（CC BY 4.0）を加工'},
    {'label': '施設（学校）', 'name': '国土数値情報（学校データ）',
     'url': 'https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-P29-2023.html', 'after': '2023年（CC BY 4.0）を加工'},
    {'label': '施設（医療）', 'name': '国土数値情報（医療機関データ）',
     'url': 'https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-P04-2020.html', 'after': '2020年（CC BY 4.0）を加工'},
    {'label': '施設（福祉）', 'name': '国土数値情報（福祉施設データ）',
     'url': 'https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-P14-2023.html',
     'after': '2023年（CC BY 4.0、一部の地域に利用条件あり）を加工'},
    {'label': '大字の境界と人口', 'name': '政府統計の総合窓口（e-Stat）', 'url': 'https://www.e-stat.go.jp/',
     'after': '令和2年国勢調査（小地域）を加工'},
    {'label': 'メッシュ人口', 'name': '政府統計の総合窓口（e-Stat）', 'url': 'https://www.e-stat.go.jp/',
     'after': '令和2年国勢調査 地域メッシュ統計（250 m）を加工'},
    {'label': '周辺の市町村の境界', 'name': '国土数値情報（行政区域データ）',
     'url': 'https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2025.html', 'after': '2025年を加工'},
    {'label': '道', 'name': '© OpenStreetMap contributors', 'url': 'https://www.openstreetmap.org/copyright',
     'after': '（ODbL）'},
]


def main():
    blocks = C.load_blocks()
    fac = json.load(open(C.out('facilities.json'), encoding='utf-8'))
    cells = json.load(open(C.out('mesh.json'), encoding='utf-8'))['cells']
    nb = json.load(open(C.out('neighbors.geojson'), encoding='utf-8'))['features']
    ward = C.load_ward()

    def block_of(lon, lat):
        b = [p['name'] for p, g in blocks if g.covers(Point(lon, lat))]
        assert len(b) == 1
        return b[0]

    by_code = {c[0]: c for c in cells}
    ranked = {}
    for c in sorted(cells, key=lambda c: (-c[3], c[0])):
        ranked.setdefault(block_of(c[1], c[2]), []).append(c[0])
    presets = []
    for name, oaza, code, hall, rank in PRESETS:
        if code is None:
            office = [f for f in fac if f['name'] == '神山町役場']
            assert len(office) == 1
            lon, lat = office[0]['lon'], office[0]['lat']
        else:
            lon, lat = by_code[code][1], by_code[code][2]
            if rank is not None:
                assert ranked[oaza][rank - 1] == code, f'{name}: 人口 {rank} 位のメッシュでない'
        assert block_of(lon, lat) == oaza, name
        if hall:
            h = [f for f in fac if f['name'] == hall]
            assert len(h) == 1 and C.dist_m(lon, lat, h[0]['lon'], h[0]['lat']) <= 150, name
        presets.append({'name': name, 'lon': lon, 'lat': lat})
    # どの大字にも地点が1つ以上ある
    assert {block_of(p['lon'], p['lat']) for p in presets} == {p['name'] for p, _ in blocks}

    # 地図に名前を添える周辺の市町村：町と接しているもの
    kmy = ward
    from shapely.geometry import shape
    labels = [f['properties']['name'] for f in nb if shape(f['geometry']).distance(kmy) < 0.003]

    cats = ['役場・集会施設', '学校', '医療', '福祉']
    assert set(cats) == {f['cat'] for f in fac}

    city = {
        'id': 'kamiyama',
        'name': '神山町',
        'title': '神山町の公共施設　俯瞰と主観',
        'words': {'resident': '町民', 'inside': '町内', 'whole': '町全体', 'outside': '町外', 'border': '町境',
                  'compare': '町全体'},
        'lat0': C.LAT0,
        'travel': {
            'mode': 'car', 'label': '車', 'verb': '車で', 'minutes': [5, 10, 15], 'defaultMinutes': 10,
            'accessKmh': 20, 'circleKmh': 40, 'snapMaxM': 300,
            'note': '国道は時速 40 km、県道 30〜35 km、細い町道 20 km と仮定',
            'caveat': '車を運転できる人にとっての数です',
            'roads': '車の通れる道', 'listOrder': 'かかる分数の短い順', 'network': '車の道のネットワーク',
        },
        'categories': cats,
        'neighborLabels': labels,
        'presets': presets,
        'population': {
            'method': 'mesh',
            'age': False,
            'note': '令和2年国勢調査の 250 m メッシュ人口',
            'noteUnlinked': '道につながらない {n} 人を除く',
        },
        'blockSelect': False,
        'views': {'blocks': False},
        'sources': SOURCES,
        'gridStepM': 250,
    }
    C.write_json(C.out('city.json'), city, pretty=True)
    print(json.dumps({'presets': presets, 'neighborLabels': labels}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
