#!/usr/bin/env python3
"""OpenStreetMap の highway データから、徒歩圏の計算用ネットワーク walk.json を作る。

使い方（リポジトリのルートで実行）:
    python3 -I scripts/build_walk.py <koto_highways.json> <ward.geojson> <walk.json>

処理（notes/data-contract.md の「距離の計算」「site/data/koto/walk.json」に従う）:
    1. 歩ける道の選別（osmnx 2.2.0 の歩行者用フィルタと同じ条件。Overpass の正規表現と同じく部分一致）
    2. 江東区の外形から 600 m 以内のノードだけを残す（way は範囲内の連続部分だけ残る）
    3. 最大の連結成分だけを残す
    4. 次数2のノードの連なりを Douglas-Peucker（許容 2 m）で間引く。辺の長さは間引く前の道に沿った長さ
    5. 40 m を超える辺に等間隔でノードを足し、どの辺も 40 m 以下にする
    6. 距離はデータ契約の平面近似式
    7. 無向辺。重複は短いほう、自己ループは除く
    8. lon0, lat0 は出力ノードの最小値より小さい値にし、xy を 0 以上の整数にする
出力後に、出力ファイルを読み直して検証し、統計を JSON で標準出力に出す。
"""
import gzip
import heapq
import json
import math
import re
import sys
from collections import Counter, defaultdict

import networkx as nx
import numpy as np
import shapely
from shapely.geometry import shape
from shapely.ops import unary_union

# ---- データ契約の距離計算 ----
M_PER_DEG_LON = 111320 * math.cos(35.65 * math.pi / 180)
M_PER_DEG_LAT = 110940
Q = 0.000001            # 座標の刻み（度）
MICRO = 1_000_000       # 1度 = 10^6 マイクロ度（Q の逆数）
MAX_EDGE_M = 40.0
BUFFER_M = 600.0
SIMPLIFY_TOL_M = 2.0

# 橋の確認用（小名木川をはさむ2地点）
BRIDGE_CHECK = ((139.8170, 35.6860), (139.8170, 35.6835))


def dist_m(lon1, lat1, lon2, lat2):
    dx = (lon2 - lon1) * M_PER_DEG_LON
    dy = (lat2 - lat1) * M_PER_DEG_LAT
    return math.sqrt(dx * dx + dy * dy)


# ---- 1. 歩ける道の選別（osmnx 2.2.0 の walk フィルタから cycleway の除外だけを外したもの） ----
# 日本では歩行者も通れる自転車道が多く、除外すると若洲の一部が切り離されるため、
# cycleway は残す（foot=no の付いたものは下の規則で除かれる）。
HIGHWAY_BAD = re.compile(
    r'abandoned|bus_guideway|construction|motor|no|planned|platform|'
    r'proposed|raceway|razed|rest_area|services')
RULES = [  # (名前, タグ, 正規表現)  タグがあって一致したら除外
    ('area=yes', 'area', re.compile('yes')),
    ('access=private', 'access', re.compile('private')),
    ('highway=(除外値)', 'highway', HIGHWAY_BAD),
    ('foot=no', 'foot', re.compile('no')),
    ('service=private', 'service', re.compile('private')),
    ('sidewalk=separate', 'sidewalk', re.compile('separate')),
    ('sidewalk:both=separate', 'sidewalk:both', re.compile('separate')),
    ('sidewalk:left=separate', 'sidewalk:left', re.compile('separate')),
    ('sidewalk:right=separate', 'sidewalk:right', re.compile('separate')),
]


def rejected_by(tags):
    """除外に当たったルール名のリスト（空なら歩ける）"""
    hit = []
    for name, key, rx in RULES:
        v = tags.get(key)
        if v is not None and rx.search(v):
            hit.append(name)
    return hit


def way_edges(nodes):
    """wayのノード列から、隣り合うノードの組（u<v、同一ノードの連続は除く）を返す"""
    for a, b in zip(nodes, nodes[1:]):
        if a != b:
            yield (a, b) if a < b else (b, a)


def count(edges):
    ns = set()
    for u, v in edges:
        ns.add(u)
        ns.add(v)
    return {'nodes': len(ns), 'edges': len(edges)}


# ---- 4. 簡略化（Douglas-Peucker、辺の長さは元の道に沿った長さ） ----
def dp_keep(pts, tol):
    """pts: [(x, y)] (m)。保持するインデックスの昇順リスト。tol 以上ずれる点を残す"""
    n = len(pts)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        ax, ay = pts[i]
        bx, by = pts[j]
        abx, aby = bx - ax, by - ay
        L2 = abx * abx + aby * aby
        best, besti = -1.0, -1
        for k in range(i + 1, j):
            px, py = pts[k]
            if L2 == 0.0:  # 始点と終点が同じ（輪）
                d = math.hypot(px - ax, py - ay)
            else:
                t = ((px - ax) * abx + (py - ay) * aby) / L2
                t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
                d = math.hypot(px - (ax + t * abx), py - (ay + t * aby))
            if d > best:
                best, besti = d, k
        if best >= tol:
            keep[besti] = True
            stack.append((i, besti))
            stack.append((besti, j))
    return [i for i, f in enumerate(keep) if f]


def simplify(adj, xy_m, seglen):
    """adj: {node: set(neighbors)}（単純無向グラフ）。
    返り値: ({(u,v): 長さ}（u<v、重複は短いほう）, 統計)"""
    deg2 = {n for n, nb in adj.items() if len(nb) == 2}
    visited = set()  # 通った辺
    out = {}
    stats = Counter()

    def emit(u, v, length):
        if u == v:
            stats['self_loop_removed'] += 1
            return
        key = (u, v) if u < v else (v, u)
        if key in out:
            stats['duplicate_removed'] += 1
            if length < out[key]:
                out[key] = length
        else:
            out[key] = length

    def walk(s, first):
        chain = [s, first]
        visited.add((s, first) if s < first else (first, s))
        prev, cur = s, first
        while cur in deg2 and cur != s:
            a, b = tuple(adj[cur])
            nxt = b if a == prev else a
            visited.add((cur, nxt) if cur < nxt else (nxt, cur))
            chain.append(nxt)
            prev, cur = cur, nxt
        return chain

    def process(chain):
        stats['chains'] += 1
        stats['chain_nodes_in'] += len(chain) - 2
        pts = [xy_m[n] for n in chain]
        keep = dp_keep(pts, SIMPLIFY_TOL_M)
        stats['chain_nodes_kept'] += len(keep) - 2
        # 保持点どうしの間は、元の道に沿った長さの合計
        keep_set = set(keep)
        acc = 0.0
        last = 0
        for idx in range(1, len(chain)):
            acc += seglen(chain[idx - 1], chain[idx])
            if idx in keep_set:
                emit(chain[last], chain[idx], acc)
                acc = 0.0
                last = idx

    for s, nb in adj.items():
        if s in deg2:
            continue
        for first in nb:
            e = (s, first) if s < first else (first, s)
            if e in visited:
                continue
            process(walk(s, first))
    # 分岐も端点もない輪（全ノードが次数2の成分）が残っていれば、適当な1点で切って処理
    for s in list(deg2):
        for first in adj[s]:
            e = (s, first) if s < first else (first, s)
            if e in visited:
                continue
            stats['pure_cycles'] += 1
            process(walk(s, first))
    return out, stats


def main(osm_path, ward_path, out_path):
    with open(osm_path, encoding='utf-8') as f:
        d = json.load(f)
    osm_base = d['osm3s']['timestamp_osm_base']
    pos = {}
    ways = []
    for e in d['elements']:
        if e['type'] == 'node':
            pos[e['id']] = (e['lon'], e['lat'])
        elif e['type'] == 'way':
            ways.append(e)
    del d
    stages = {}
    log = {}

    # ---- 0. 全 highway way ----
    raw = set()
    for w in ways:
        raw.update(way_edges(w['nodes']))
    stages['0_raw'] = count(raw)
    stages['0_raw']['ways'] = len(ways)

    # ---- 1. 選別 ----
    rule_counts = Counter()
    kept_ways = []
    for w in ways:
        hit = rejected_by(w.get('tags', {}))
        for h in hit:
            rule_counts[h] += 1
        if not hit:
            kept_ways.append(w)
    filt = set()
    for w in kept_ways:
        filt.update(way_edges(w['nodes']))
    stages['1_filter'] = count(filt)
    stages['1_filter']['ways'] = len(kept_ways)
    log['filter_rule_hits_way_counts'] = dict(rule_counts)
    log['filter_ways_removed'] = len(ways) - len(kept_ways)
    del raw

    # ---- 2. 範囲 ----
    ward = shape(json.load(open(ward_path, encoding='utf-8'))['features'][0]['geometry'])
    # 契約の距離式と同じ平面（m）で 600 m バッファ
    ward_m = shapely.transform(
        ward, lambda a: a * np.array([M_PER_DEG_LON, M_PER_DEG_LAT]))
    area = ward_m.buffer(BUFFER_M, quad_segs=32)
    cand = sorted({n for e in filt for n in e})
    arr = np.array([pos[n] for n in cand])
    inside = shapely.intersects_xy(area, arr[:, 0] * M_PER_DEG_LON, arr[:, 1] * M_PER_DEG_LAT)
    in_range = {n for n, ok in zip(cand, inside) if ok}
    rng = {e for e in filt if e[0] in in_range and e[1] in in_range}
    stages['2_range'] = count(rng)
    log['range_nodes_in_filtered_ways_inside'] = len(in_range)
    log['range_nodes_in_filtered_ways_total'] = len(cand)
    log['range_edges_cut'] = len(filt) - len(rng)
    del filt

    # ---- 3. 最大連結成分 ----
    G = nx.Graph()
    G.add_edges_from(rng)
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    giant = comps[0]
    cedges = {e for e in rng if e[0] in giant}
    stages['3_component'] = count(cedges)
    log['component_count'] = len(comps)
    log['component_top_sizes'] = [len(c) for c in comps[:10]]
    log['giant_node_share'] = len(giant) / G.number_of_nodes()
    # 落ちた成分のうち大きいもの（区内にあるか）
    dropped = []
    way_hw = {}
    for w in kept_ways:
        for n in w['nodes']:
            way_hw.setdefault(n, w['tags'].get('highway'))
    for c in comps[1:]:
        if len(c) < 20:
            break
        cl = np.array([pos[n] for n in c])
        inw = bool(shapely.intersects_xy(ward, cl[:, 0], cl[:, 1]).any())
        dropped.append({
            'nodes': len(c),
            'centroid': [round(float(cl[:, 0].mean()), 5), round(float(cl[:, 1].mean()), 5)],
            'touches_ward': inw,
            'highways': dict(Counter(way_hw.get(n) for n in c).most_common(4)),
        })
    log['dropped_components_ge20_nodes'] = dropped
    log['dropped_nodes_total'] = G.number_of_nodes() - len(giant)

    # ---- 4. 簡略化 ----
    adj = defaultdict(set)
    for u, v in cedges:
        adj[u].add(v)
        adj[v].add(u)
    xy_m = {n: (pos[n][0] * M_PER_DEG_LON, pos[n][1] * M_PER_DEG_LAT) for n in adj}

    def seglen(a, b):
        return dist_m(pos[a][0], pos[a][1], pos[b][0], pos[b][1])

    sedges, sstats = simplify(adj, xy_m, seglen)
    stages['4_simplify'] = count(sedges)
    log['simplify'] = dict(sstats)
    log['simplify']['degree_hist_before'] = dict(sorted(Counter(len(v) for v in adj.values()).items()))
    path_len_before = sum(seglen(u, v) for u, v in cedges)
    log['path_length_km_before_simplify'] = path_len_before / 1000
    log['path_length_km_after_simplify'] = sum(sedges.values()) / 1000

    # ---- 5. 細分化と、出力用の座標・番号 ----
    # ノード: 元のノード(osm id)と、辺の途中に足すノード
    coord = {}  # key -> (lon_micro, lat_micro)
    for u, v in sedges:
        for n in (u, v):
            if n not in coord:
                coord[n] = (round(pos[n][0] * MICRO), round(pos[n][1] * MICRO))
    fedges = []  # (key_u, key_v, d_dm)
    added = 0
    for (u, v), L in sedges.items():
        k = max(1, math.ceil(L / MAX_EDGE_M))
        prev = u
        dm = max(1, round(L / k * 10))
        (lo1, la1), (lo2, la2) = pos[u], pos[v]
        for i in range(1, k):
            key = ('s', u, v, i)
            t = i / k
            coord[key] = (round((lo1 + (lo2 - lo1) * t) * MICRO), round((la1 + (la2 - la1) * t) * MICRO))
            fedges.append((prev, key, dm))
            prev = key
            added += 1
        fedges.append((prev, v, dm))
    log['subdivide_nodes_added'] = added
    stages['5_subdivide'] = {'nodes': len(coord), 'edges': len(fedges)}

    # 出力の並び: 緯度・経度の順（決定的）
    order = sorted(coord, key=lambda k: (coord[k][1], coord[k][0], str(k)))
    index = {k: i for i, k in enumerate(order)}
    lon0_u = (min(c[0] for c in coord.values()) // 10000 - 1) * 10000  # 0.01度の刻みで最小値より小さく
    lat0_u = (min(c[1] for c in coord.values()) // 10000 - 1) * 10000
    xy = []
    for k in order:
        xy.append(coord[k][0] - lon0_u)
        xy.append(coord[k][1] - lat0_u)
    es = {}
    for a, b, dm in fedges:
        i, j = index[a], index[b]
        if i == j:
            continue
        key = (i, j) if i < j else (j, i)
        if key not in es or dm < es[key]:
            es[key] = dm
    e = []
    for (i, j) in sorted(es):
        e.extend((i, j, es[(i, j)]))
    out = {
        'meta': {
            'source': '© OpenStreetMap contributors',
            'license': 'ODbL 1.0',
            'license_url': 'https://opendatacommons.org/licenses/odbl/1-0/',
            'osm_base': osm_base,
            'max_edge_m': 40,
            'nodes': len(order),
            'edges': len(es),
        },
        'lon0': lon0_u / MICRO,
        'lat0': lat0_u / MICRO,
        'q': Q,
        'xy': xy,
        'e': e,
    }
    with open(out_path, 'w', encoding='utf-8') as f:
        text = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
        # 契約の表記に合わせる（Python は 1e-06 と書くため）
        f.write(text.replace('"q":1e-06', '"q":0.000001', 1))
    log['final_dedupe_removed'] = len(fedges) - len(es)

    result = {'stages': stages, 'log': log, 'verify': verify(out_path, ward)}
    print(json.dumps(result, ensure_ascii=False, indent=1))


# ---- 出力を読み直して検証 ----
def verify(path, ward):
    raw = open(path, 'rb').read()
    text = raw.decode('utf-8')
    v = {'bytes': len(raw), 'gzip_bytes_level9': len(gzip.compress(raw, 9)),
         'gzip_bytes_level6': len(gzip.compress(raw, 6)), 'has_newline': '\n' in text}
    w = json.loads(text)
    xy = np.array(w['xy'], dtype=np.int64).reshape(-1, 2)
    e = np.array(w['e'], dtype=np.int64).reshape(-1, 3)
    n = len(xy)
    v['nodes'] = n
    v['edges'] = len(e)
    assert w['meta']['nodes'] == n and w['meta']['edges'] == len(e)
    v['keys'] = list(w.keys())
    v['xy_min'] = xy.min(axis=0).tolist()
    v['xy_all_int_nonneg'] = bool((xy >= 0).all()) and all(type(a) is int for a in w['xy']) and all(type(a) is int for a in w['e'])
    assert (e[:, 0] != e[:, 1]).all(), 'self loop'
    assert e[:, :2].max() < n and e[:, :2].min() >= 0
    pair = np.minimum(e[:, 0], e[:, 1]) * n + np.maximum(e[:, 0], e[:, 1])
    v['duplicate_edges'] = int(len(pair) - len(np.unique(pair)))
    v['d_min_dm'] = int(e[:, 2].min())
    v['d_max_dm'] = int(e[:, 2].max())
    v['max_edge_m'] = v['d_max_dm'] / 10
    v['total_length_km'] = float(e[:, 2].sum() / 10 / 1000)
    # 座標の復号（契約: lon = lon0 + xy*q）。整数で厳密に出すために micro 単位で扱う
    lon0u = round(w['lon0'] * MICRO)
    lat0u = round(w['lat0'] * MICRO)
    lon = (lon0u + xy[:, 0]) / MICRO
    lat = (lat0u + xy[:, 1]) / MICRO
    v['lon_range'] = [float(lon.min()), float(lon.max())]
    v['lat_range'] = [float(lat.min()), float(lat.max())]
    v['lon0_lt_min'] = bool(w['lon0'] < lon.min())
    v['lat0_lt_min'] = bool(w['lat0'] < lat.min())
    # 辺: 直線距離と d の関係（d は道に沿った長さなので直線より短くならないはず。座標の丸め分だけ許す）
    dx = (lon[e[:, 0]] - lon[e[:, 1]]) * M_PER_DEG_LON
    dy = (lat[e[:, 0]] - lat[e[:, 1]]) * M_PER_DEG_LAT
    straight = np.sqrt(dx * dx + dy * dy)
    dm = e[:, 2] / 10
    v['edge_straight_minus_d_max_m'] = float((straight - dm).max())
    v['edge_d_over_straight_p99'] = float(np.percentile(dm[straight > 5] / straight[straight > 5], 99))
    v['edges_straight_gt_40m'] = int((straight > 40.0).sum())
    # 連結成分
    G = nx.Graph()
    G.add_nodes_from(range(n))
    G.add_edges_from(zip(e[:, 0].tolist(), e[:, 1].tolist()))
    v['connected_components'] = nx.number_connected_components(G)
    deg = np.bincount(e[:, :2].ravel(), minlength=n)
    v['degree_hist'] = {int(k): int(c) for k, c in zip(*np.unique(np.minimum(deg, 6), return_counts=True))}
    # 橋の確認
    for (a, b), d in zip(e[:, :2].tolist(), e[:, 2].tolist()):
        G[a][b]['w'] = d / 10
    pts = []
    for (plon, plat) in BRIDGE_CHECK:
        dd = np.sqrt(((lon - plon) * M_PER_DEG_LON) ** 2 + ((lat - plat) * M_PER_DEG_LAT) ** 2)
        i = int(dd.argmin())
        pts.append((i, float(dd[i])))
    (i1, off1), (i2, off2) = pts
    path = nx.dijkstra_path_length(G, i1, i2, weight='w')
    straight_pts = dist_m(lon[i1], lat[i1], lon[i2], lat[i2])
    v['bridge_check'] = {
        'points': [list(p) for p in BRIDGE_CHECK],
        'nearest_nodes': [
            {'node': i1, 'lon': float(lon[i1]), 'lat': float(lat[i1]), 'offset_m': off1},
            {'node': i2, 'lon': float(lon[i2]), 'lat': float(lat[i2]), 'offset_m': off2}],
        'straight_m': straight_pts,
        'path_m': path,
        'ratio_path_over_straight': path / straight_pts,
    }
    return v


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit('usage: build_walk.py <koto_highways.json> <ward.geojson> <walk.json>')
    main(*sys.argv[1:])
