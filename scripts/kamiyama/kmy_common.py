"""神山町のデータを作るスクリプトに共通の値と関数。

各スクリプトは `python3 -I scripts/kamiyama/xxx.py` で実行する。-I ではスクリプトのディレクトリが
import の探索先に入らないので、各スクリプトの先頭で、このファイルのディレクトリを明示して読み込む。
"""
import json
import math
import os
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SRC = os.path.join(ROOT, 'data-src', 'kamiyama')
OUT = os.path.join(ROOT, 'site', 'data', 'kamiyama')

CITY_CODE = '36342'
CITY_NAME = '神山町'
PREF_NAME = '徳島県'
EXPECTED_POP = 4647      # 令和2年国勢調査 小地域の人口の合計
EXPECTED_HH = 2021
EXPECTED_BLOCKS = 5

# 施設の大区分（city.json の categories の順。build_facilities.py が付け、build_city.py が並べる）
CAT_OFFICE = '役場・公民館・集会所'
CAT_SCHOOL = '学校'
CAT_MEDICAL = '医療'
CAT_KIDS = '子ども'
CAT_CARE = '介護・障害'
CATEGORIES = [CAT_OFFICE, CAT_SCHOOL, CAT_MEDICAL, CAT_KIDS, CAT_CARE]

# データ契約の距離の式。lat0 は city.json の lat0（神山町 33.98）
LAT0 = 33.98
M_PER_DEG_LON = 111320 * math.cos(LAT0 * math.pi / 180)
M_PER_DEG_LAT = 110940
NDIGITS = 6

# 元データのファイル（data-src/kamiyama/ からの相対パス）
F_BOUNDARY = 'estat_boundary_r2ka36342_jgd2011.zip'
F_MESH = ['estat_T001142_5034.zip', 'estat_T001142_5134.zip']
F_N03 = 'ksj_N03-20250101_36_GML.zip'
F_OSM = 'osm_highways.json'


def log(msg):
    print(msg, file=sys.stderr)


def dist_m(lon1, lat1, lon2, lat2):
    dx = (lon2 - lon1) * M_PER_DEG_LON
    dy = (lat2 - lat1) * M_PER_DEG_LAT
    return math.sqrt(dx * dx + dy * dy)


def src(name):
    return os.path.join(SRC, name)


def out(name):
    return os.path.join(OUT, name)


def read_sources_tsv():
    """data-src/kamiyama/SOURCES.tsv を {ファイル名: {url, fetched_at_utc, bytes, sha256}} にする"""
    rows = {}
    with open(src('SOURCES.tsv'), encoding='utf-8') as fp:
        head = fp.readline().rstrip('\n').split('\t')
        for line in fp:
            v = dict(zip(head, line.rstrip('\n').split('\t')))
            rows[v['file']] = v
    return rows


def check_sha256(name):
    """元データが SOURCES.tsv に記録した SHA-256 と一致することを確かめる"""
    import hashlib
    rec = read_sources_tsv().get(name)
    if rec is None:
        sys.exit(f'{name} が SOURCES.tsv にありません（scripts/kamiyama/fetch_sources.sh で取得する）')
    h = hashlib.sha256(open(src(name), 'rb').read()).hexdigest()
    if h != rec['sha256']:
        sys.exit(f'{name} の SHA-256 が SOURCES.tsv の記録と違います')
    return rec


def read_zip_member(zip_name, suffix):
    """zip の中で名前が suffix で終わるファイル（1つだけ）の中身"""
    z = zipfile.ZipFile(src(zip_name))
    names = [n for n in z.namelist() if n.endswith(suffix)]
    if len(names) != 1:
        sys.exit(f'{zip_name} に {suffix} が {len(names)} 個あります')
    return z.read(names[0])


def write_json(path, obj, pretty=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        if pretty:
            f.write(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
        else:
            f.write(json.dumps(obj, ensure_ascii=False, separators=(',', ':')))


def load_ward():
    from shapely.geometry import shape
    d = json.load(open(out('ward.geojson'), encoding='utf-8'))
    assert len(d['features']) == 1
    return shape(d['features'][0]['geometry'])


def load_blocks():
    from shapely.geometry import shape
    d = json.load(open(out('blocks.geojson'), encoding='utf-8'))
    return [(f['properties'], shape(f['geometry'])) for f in d['features']]


def mesh_box(code):
    """国勢調査の地域メッシュコード（1次4桁＋2次2桁＋3次2桁＋分割メッシュ）の範囲。
    返り値は (南西の経度, 南西の緯度, 経度の幅, 緯度の幅)（度）。分数で厳密に計算してから float にする。
    分割の番号：1 南西、2 南東、3 北西、4 北東（2分の1・4分の1地域メッシュ）。"""
    from fractions import Fraction as Fr
    c = str(code)
    assert c.isdigit() and len(c) in (4, 6, 8, 9, 10, 11), c
    lat = Fr(int(c[0:2]), 1) * Fr(2, 3)
    lon = Fr(int(c[2:4]) + 100)
    dlat, dlon = Fr(2, 3), Fr(1)
    if len(c) >= 6:
        dlat, dlon = dlat / 8, dlon / 8
        lat += int(c[4]) * dlat
        lon += int(c[5]) * dlon
    if len(c) >= 8:
        dlat, dlon = dlat / 10, dlon / 10
        lat += int(c[6]) * dlat
        lon += int(c[7]) * dlon
    for ch in c[8:]:
        d = int(ch)
        assert d in (1, 2, 3, 4), c
        dlat, dlon = dlat / 2, dlon / 2
        if d in (3, 4):
            lat += dlat
        if d in (2, 4):
            lon += dlon
    return float(lon), float(lat), float(dlon), float(dlat), (lon, lat, dlon, dlat)


def mesh_center(code):
    _, _, _, _, (lon, lat, dlon, dlat) = mesh_box(code)
    return float(lon + dlon / 2), float(lat + dlat / 2)
