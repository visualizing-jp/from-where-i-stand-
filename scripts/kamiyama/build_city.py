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

物差し：
    - travels：選べる物差しの配列。車、徒歩の順。徒歩は、車の道のネットワーク（net.json）を 80 m/分で歩くものとして数える
    - travel：これまでどおり車の設定（travels の先頭と同じ中身）
注記（notes）：画面に添える注意の文の配列。出典の行（sources）は、国土数値情報の4つと e-Stat の2つを1項目にまとめ、
    1600 px 幅の画面で2行ほどに収める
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

# 出典の行：画面は「<label>：<a>name</a>after」を「／」でつないで地図の下に出す（1600 px 幅で2行ほど）。
# 施設の4つ（国土数値情報）と e-Stat の2つ（小地域の境界、メッシュ人口）は、それぞれ1項目にまとめた。
# データごとのページ・ライセンス・利用条件は site/data/kamiyama/README.md にある
SOURCES = [
    {'label': '施設', 'name': '国土数値情報（市町村役場等及び公的集会施設 2022・学校 2023・医療機関 2020・福祉施設 2023）',
     'url': 'https://nlftp.mlit.go.jp/ksj/', 'after': 'を加工'},
    {'label': '大字の境界と人口', 'name': '政府統計の総合窓口（e-Stat）', 'url': 'https://www.e-stat.go.jp/',
     'after': '令和2年国勢調査を加工'},
    {'label': '周辺の市町村の境界', 'name': '国土数値情報（行政区域）',
     'url': 'https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2025.html', 'after': '2025年を加工'},
    {'label': '道', 'name': '© OpenStreetMap contributors', 'url': 'https://www.openstreetmap.org/copyright',
     'after': '（ODbL）'},
]

# 画面に添える注意の文。町の外の施設の注は、近隣の市町村名が実際に隣り合っていることを main() で確かめる
NOTES = [
    '郵便局・駐在所・消防署・道の駅・温泉・商店などは入っていません（位置を載せてよい公開データがないため）',
    '町の外（石井町・徳島市など）の施設は数えていません。町境に近い場所ほど、実際より少なく出ます',
    '人口は国勢調査の 250 m メッシュで、老人ホームなどの入所者を含みます',
    '医療機関は 2020 年時点のデータです。その後に開いた診療所は入っていません',
]
NOTE_TOWNS = ['石井町', '徳島市']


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

    cats = list(C.CATEGORIES)
    assert set(cats) == {f['cat'] for f in fac}
    assert all(t in labels for t in NOTE_TOWNS), (NOTE_TOWNS, labels)

    car = {
        'mode': 'car', 'label': '車', 'verb': '車で', 'minutes': [5, 10, 15], 'defaultMinutes': 10,
        'accessKmh': 20, 'circleKmh': 40, 'snapMaxM': 300,
        'note': '国道は時速 40 km、県道 30〜35 km、細い町道 20 km と仮定',
        'caveat': '車を運転できる人にとっての数です',
        'roads': '車の通れる道', 'listOrder': 'かかる分数の短い順', 'network': '車の道のネットワーク',
    }
    walk = {
        'mode': 'walk', 'label': '徒歩', 'verb': '歩いて', 'minutes': [5, 10, 15], 'defaultMinutes': 10,
        'mPerMin': 80, 'snapMaxM': 300, 'roads': '歩ける道', 'listOrder': '歩く分数の短い順',
        'network': '車の道のネットワーク', 'note': '80 m を1分として計算。車の通れる道を歩くものとして数えています',
    }

    city = {
        'id': 'kamiyama',
        'name': '神山町',
        'title': '神山町の公共施設　俯瞰と主観',
        'words': {'resident': '町民', 'inside': '町内', 'whole': '町全体', 'outside': '町外', 'border': '町境',
                  'compare': '町全体'},
        'lat0': C.LAT0,
        # travel は、これまでどおり車の設定（travels の先頭と同じ中身）。travels は、選べる物差しの一覧（車、徒歩の順）
        'travel': car,
        'travels': [car, walk],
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
        'notes': NOTES,
        'sources': SOURCES,
        'gridStepM': 250,
    }
    assert city['travels'][0] == city['travel'] and [t['mode'] for t in city['travels']] == ['car', 'walk']
    C.write_json(C.out('city.json'), city, pretty=True)
    print(json.dumps({'presets': presets, 'neighborLabels': labels}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
