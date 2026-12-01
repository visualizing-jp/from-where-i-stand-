#!/usr/bin/env python3
"""OpenStreetMap の highway データから、神山町の車の道のネットワーク site/data/kamiyama/net.json を作る。

使い方（リポジトリのルートで実行。先に build_boundaries.py を実行しておく）:
    python3 -I scripts/kamiyama/build_net.py

入力: data-src/kamiyama/osm_highways.json（scripts/kamiyama/osm_query.overpassql の結果。git の管理の外）
出力: site/data/kamiyama/net.json（notes/data-contract.md の「車の物差し」の net.json）

処理（江東区の scripts/build_walk.py に合わせ、車のために変えた点に ★）:
    1. ★車が通れる道の選別：highway が SPEEDS_KMH の種類（*_link は元の種類と同じ）で、次のどれにも当たらない way
         access=no・private、motor_vehicle=no・private、motorcar=no・private、vehicle=no・private、area=yes
       （データ契約の access=no・private、motor_vehicle=no に、同じ意味の motorcar・vehicle と private を足した）
    2. ★範囲：町の外接矩形から 2 km 広げた矩形の中のノードだけを残す（way は範囲内の連続部分だけ残る）
    3. 最大の連結成分だけを残す
    4. 次数2のノードの連なりを Douglas-Peucker（許容 2 m）で間引く。辺の長さは間引く前の道に沿った長さ。
       ★道の種類（速さ）が変わるノードでは連なりを切る（1本の辺の中で速さが変わらないようにする）
    5. 40 m を超える辺に等間隔でノードを足し、どの辺も 40 m 以下にする
    6. 距離はデータ契約の平面近似式（lat0 = 33.98）
    7. 無向辺。重複は所要時間の短いほう、自己ループは除く
    8. ★所要時間 t（0.1 秒単位の整数、1以上）= 長さ d（デシメートル単位の整数に丸めたもの）÷ その道の速さ。
       丸めた d から計算するので、t は d と速さから再現できる（検査で確かめる）
    9. lon0, lat0 は出力ノードの最小値より小さい 0.01 度刻みの値にし、xy を 0 以上の整数にする
出力後に読み直して検証し、道の種類ごとの長さ（町の中）、国道・県道の種別、統計を JSON で標準出力に出す。
"""
import gzip
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kmy_common as C  # noqa: E402

import networkx as nx  # noqa: E402
import numpy as np  # noqa: E402
import shapely  # noqa: E402

# notes/multi-city-design.md「車の速さ」の表（km/h）
SPEEDS_KMH = {'trunk': 40, 'primary': 35, 'secondary': 30, 'tertiary': 30,
              'unclassified': 20, 'residential': 20, 'service': 15, 'track': 10}
Q = 0.000001
MICRO = 1_000_000
MAX_EDGE_M = 40.0
BUFFER_M = 2000.0
SIMPLIFY_TOL_M = 2.0
BLOCK_KEYS = ('access', 'motor_vehicle', 'motorcar', 'vehicle')
BLOCK_VALUES = ('no', 'private')
QUERY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'osm_query.overpassql')


def road_class(tags):
    """速さの種類（SPEEDS_KMH のキー）。車が通れない・対象外なら (None, 理由)"""
    hw = tags.get('highway', '')
    base = hw[:-5] if hw.endswith('_link') else hw
    if base not in SPEEDS_KMH:
        return None, f'highway={hw}'
    if tags.get('area') == 'yes':
        return None, 'area=yes'
    for k in BLOCK_KEYS:
        if tags.get(k) in BLOCK_VALUES:
            return None, f'{k}={tags[k]}'
    return base, None


def dp_keep(pts, tol):
    """Douglas-Peucker。pts: [(x, y)] (m)。保持するインデックスの昇順リスト"""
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
            if L2 == 0.0:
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


def simplify(adj, cls, xy_m, seglen):
    """adj: {node: set(neighbors)}、cls: {(u,v): 種類}（u<v）。
    次数2で、前後の辺の種類が同じノードだけを連なりの途中とみなす。
    返り値: ({(u,v): (長さ, 種類)}（u<v、重複は所要時間の短いほう）, 統計)"""
    def ek(a, b):
        return (a, b) if a < b else (b, a)

    mid = set()
    for n, nb in adj.items():
        if len(nb) == 2:
            a, b = tuple(nb)
            if cls[ek(n, a)] == cls[ek(n, b)]:
                mid.add(n)
    visited = set()
    out = {}
    stats = Counter()

    def emit(u, v, length, c):
        if u == v:
            stats['self_loop_removed'] += 1
            return
        key = ek(u, v)
        if key in out:
            stats['duplicate_removed'] += 1
            old = out[key]
            if length / SPEEDS_KMH[c] < old[0] / SPEEDS_KMH[old[1]]:
                out[key] = (length, c)
        else:
            out[key] = (length, c)

    def walk(s, first):
        chain = [s, first]
        visited.add(ek(s, first))
        prev, cur = s, first
        while cur in mid and cur != s:
            a, b = tuple(adj[cur])
            nxt = b if a == prev else a
            visited.add(ek(cur, nxt))
            chain.append(nxt)
            prev, cur = cur, nxt
        return chain

    def process(chain):
        stats['chains'] += 1
        c = cls[ek(chain[0], chain[1])]
        assert all(cls[ek(a, b)] == c for a, b in zip(chain, chain[1:]))
        keep = set(dp_keep([xy_m[n] for n in chain], SIMPLIFY_TOL_M))
        acc, last = 0.0, 0
        for idx in range(1, len(chain)):
            acc += seglen(chain[idx - 1], chain[idx])
            if idx in keep:
                emit(chain[last], chain[idx], acc, c)
                acc, last = 0.0, idx

    for s, nb in adj.items():
        if s in mid:
            continue
        for first in nb:
            if ek(s, first) not in visited:
                process(walk(s, first))
    for s in list(mid):   # すべてが途中のノードの輪
        for first in adj[s]:
            if ek(s, first) not in visited:
                stats['pure_cycles'] += 1
                process(walk(s, first))
    return out, stats


def t_from(dm, c):
    """所要時間（0.1 秒単位の整数、1以上）= 長さ（dm 単位の整数）÷ 速さ"""
    v = SPEEDS_KMH[c] / 3.6       # m/s
    return max(1, round(dm / 10 / v * 10))


def read_query_bbox():
    q = open(QUERY_FILE, encoding='utf-8').read()
    m = re.search(r'\[bbox:([\d.]+),([\d.]+),([\d.]+),([\d.]+)\]', q)
    s, w, n, e = map(float, m.groups())
    return w, s, e, n


def main():
    rec = C.check_sha256(C.F_OSM)
    ward = C.load_ward()
    with open(C.src(C.F_OSM), encoding='utf-8') as f:
        d = json.load(f)
    osm_base = d['osm3s']['timestamp_osm_base']
    pos, ways = {}, []
    for e in d['elements']:
        if e['type'] == 'node':
            pos[e['id']] = (e['lon'], e['lat'])
        elif e['type'] == 'way':
            ways.append(e)
    del d
    log = {'osm_base': osm_base, 'fetched': rec['fetched_at_utc'], 'ways_all': len(ways)}

    # ---- 範囲（町の外接矩形 + 2 km）と、クエリの範囲がそれを含むこと ----
    x0, y0, x1, y1 = ward.bounds
    bx0, bx1 = x0 - BUFFER_M / C.M_PER_DEG_LON, x1 + BUFFER_M / C.M_PER_DEG_LON
    by0, by1 = y0 - BUFFER_M / C.M_PER_DEG_LAT, y1 + BUFFER_M / C.M_PER_DEG_LAT
    qw, qs, qe, qn = read_query_bbox()
    if not (qw <= bx0 and qs <= by0 and qe >= bx1 and qn >= by1):
        sys.exit(f'クエリの範囲 {(qw, qs, qe, qn)} が、町の外接矩形 + 2 km {(bx0, by0, bx1, by1)} を含まない')
    log['range_bbox'] = [round(v, 6) for v in (bx0, by0, bx1, by1)]

    # ---- 1. 選別 ----
    reason = Counter()
    cls = {}
    way_of = {}   # (u,v) -> way（報告用）
    n_kept = 0
    for w in ways:
        c, why = road_class(w.get('tags', {}))
        if c is None:
            reason[why] += 1
            continue
        n_kept += 1
        ns = w['nodes']
        for a, b in zip(ns, ns[1:]):
            if a == b:
                continue
            k = (a, b) if a < b else (b, a)
            if k in cls and cls[k] != c:   # 2本の way が同じ区間を通る：速いほう
                if SPEEDS_KMH[c] > SPEEDS_KMH[cls[k]]:
                    cls[k], way_of[k] = c, w
                reason['shared_segment_conflict'] += 1
                continue
            cls[k] = c
            way_of[k] = w
    log['ways_kept'] = n_kept
    log['ways_removed_by'] = dict(reason.most_common())

    # ---- 2. 範囲 ----
    def inside(n):
        lon, lat = pos[n]
        return bx0 <= lon <= bx1 and by0 <= lat <= by1
    rng = {k: c for k, c in cls.items() if inside(k[0]) and inside(k[1])}
    log['segments_filtered'] = len(cls)
    log['segments_in_range'] = len(rng)

    # ---- 3. 最大連結成分 ----
    G = nx.Graph()
    G.add_edges_from(rng)
    comps = sorted(nx.connected_components(G), key=len, reverse=True)
    giant = comps[0]
    cedges = {k: c for k, c in rng.items() if k[0] in giant}
    log['components'] = len(comps)
    log['giant_node_share'] = round(len(giant) / G.number_of_nodes(), 5)
    dropped = []
    for comp in comps[1:]:
        pts = np.array([pos[n] for n in comp])
        in_town = bool(shapely.intersects_xy(ward, pts[:, 0], pts[:, 1]).any())
        if not in_town:
            continue
        L = sum(C.dist_m(*pos[a], *pos[b]) for (a, b) in rng if a in comp)
        hw = Counter(rng[k] for k in rng if k[0] in comp)
        dropped.append({'nodes': len(comp), 'length_m': round(L), 'center': [round(float(pts[:, 0].mean()), 5),
                        round(float(pts[:, 1].mean()), 5)], 'classes': dict(hw)})
    dropped.sort(key=lambda x: -x['length_m'])
    log['dropped_components_touching_town'] = len(dropped)
    log['dropped_length_touching_town_m'] = sum(x['length_m'] for x in dropped)
    log['dropped_largest'] = dropped[:8]

    # ---- 4. 簡略化 ----
    adj = defaultdict(set)
    for u, v in cedges:
        adj[u].add(v)
        adj[v].add(u)
    xy_m = {n: (pos[n][0] * C.M_PER_DEG_LON, pos[n][1] * C.M_PER_DEG_LAT) for n in adj}

    def seglen(a, b):
        return C.dist_m(*pos[a], *pos[b])

    sedges, sstats = simplify(adj, cedges, xy_m, seglen)
    log['simplify'] = dict(sstats)
    len_before = sum(seglen(u, v) for u, v in cedges)
    len_after = sum(L for L, _ in sedges.values())
    log['length_km_before_simplify'] = round(len_before / 1000, 3)
    log['length_km_after_simplify'] = round(len_after / 1000, 3)

    # ---- 5. 細分化 ----
    coord = {}
    for u, v in sedges:
        for n in (u, v):
            if n not in coord:
                coord[n] = (round(pos[n][0] * MICRO), round(pos[n][1] * MICRO))
    fedges = []   # (key_u, key_v, dm, t, class)
    for (u, v), (L, c) in sedges.items():
        k = max(1, math.ceil(L / MAX_EDGE_M))
        dm = max(1, round(L / k * 10))
        t = t_from(dm, c)
        (lo1, la1), (lo2, la2) = pos[u], pos[v]
        prev = u
        for i in range(1, k):
            key = ('s', u, v, i)
            f = i / k
            coord[key] = (round((lo1 + (lo2 - lo1) * f) * MICRO), round((la1 + (la2 - la1) * f) * MICRO))
            fedges.append((prev, key, dm, t, c))
            prev = key
        fedges.append((prev, v, dm, t, c))

    order = sorted(coord, key=lambda k: (coord[k][1], coord[k][0], str(k)))
    index = {k: i for i, k in enumerate(order)}
    lon0_u = (min(c[0] for c in coord.values()) // 10000 - 1) * 10000
    lat0_u = (min(c[1] for c in coord.values()) // 10000 - 1) * 10000
    xy = []
    for k in order:
        xy.append(coord[k][0] - lon0_u)
        xy.append(coord[k][1] - lat0_u)
    es = {}
    for a, b, dm, t, c in fedges:
        i, j = index[a], index[b]
        if i == j:
            continue
        key = (i, j) if i < j else (j, i)
        if key not in es or t < es[key][1]:
            es[key] = (dm, t, c)
    e, tt, ecls = [], [], []
    for key in sorted(es):
        dm, t, c = es[key]
        e.extend((key[0], key[1], dm))
        tt.append(t)
        ecls.append(c)
    out = {
        'meta': {
            'source': '© OpenStreetMap contributors',
            'license': 'ODbL 1.0',
            'license_url': 'https://opendatacommons.org/licenses/odbl/1-0/',
            'osm_base': osm_base,
            'max_edge_m': 40,
            'cost': 'seconds',
            'speeds_kmh': SPEEDS_KMH,
            'nodes': len(order),
            'edges': len(es),
        },
        'lon0': lon0_u / MICRO,
        'lat0': lat0_u / MICRO,
        'q': Q,
        'xy': xy,
        'e': e,
        't': tt,
    }
    path = C.out('net.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        text = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
        f.write(text.replace('"q":1e-06', '"q":0.000001', 1))
    log['final_dedupe_removed'] = len(fedges) - len(es)

    result = {'log': log, 'verify': verify(path, ward, ecls),
              'in_town': in_town_report(path, ward, ecls, cedges, way_of, pos)}
    print(json.dumps(result, ensure_ascii=False, indent=1))


def decode(w):
    xy = np.array(w['xy'], dtype=np.int64).reshape(-1, 2)
    lon0u, lat0u = round(w['lon0'] * MICRO), round(w['lat0'] * MICRO)
    return (lon0u + xy[:, 0]) / MICRO, (lat0u + xy[:, 1]) / MICRO, xy


def verify(path, ward, ecls):
    raw = open(path, 'rb').read()
    v = {'bytes': len(raw), 'gzip_bytes_level6': len(gzip.compress(raw, 6)), 'has_newline': b'\n' in raw}
    w = json.loads(raw.decode('utf-8'))
    lon, lat, xy = decode(w)
    e = np.array(w['e'], dtype=np.int64).reshape(-1, 3)
    t = np.array(w['t'], dtype=np.int64)
    n = len(xy)
    v['nodes'], v['edges'] = n, len(e)
    assert w['meta']['nodes'] == n and w['meta']['edges'] == len(e)
    assert len(t) == len(e), 't と e の長さが違う'
    assert list(w.keys()) == ['meta', 'lon0', 'lat0', 'q', 'xy', 'e', 't']
    assert (xy >= 0).all() and all(type(a) is int for a in w['xy'] + w['e'] + w['t'])
    assert (e[:, 0] != e[:, 1]).all(), '自己ループ'
    assert e[:, :2].min() >= 0 and e[:, :2].max() < n
    pair = np.minimum(e[:, 0], e[:, 1]) * n + np.maximum(e[:, 0], e[:, 1])
    assert len(np.unique(pair)) == len(pair), '重複した辺'
    assert e[:, 2].min() >= 1 and t.min() >= 1
    v['max_edge_m'] = int(e[:, 2].max()) / 10
    assert v['max_edge_m'] <= MAX_EDGE_M
    v['total_length_km'] = round(float(e[:, 2].sum()) / 10 / 1000, 3)
    v['total_time_h'] = round(float(t.sum()) / 10 / 3600, 2)
    # 所要時間 = 長さ ÷ 速さ（辺ごとの種類から、丸めまで含めて一致すること）
    exp = np.array([t_from(int(dm), c) for dm, c in zip(e[:, 2], ecls)])
    v['t_mismatch_edges'] = int((exp != t).sum())
    assert v['t_mismatch_edges'] == 0
    # ファイルだけから：各辺の速さ（d ÷ t）が表の速さのどれかに丸めの範囲で一致すること
    speeds = np.array(sorted(set(SPEEDS_KMH.values())), dtype=float) / 3.6
    implied = (e[:, 2] / 10) / (t / 10)
    lo = (e[:, 2] / 10) / ((t + 0.5) / 10)
    hi = (e[:, 2] / 10) / (np.maximum(t - 0.5, 0.01) / 10)
    ok = np.zeros(len(e), bool)
    for s in speeds:
        ok |= (lo <= s + 1e-9) & (s - 1e-9 <= hi)
    v['edges_speed_not_in_table'] = int((~ok).sum())
    assert v['edges_speed_not_in_table'] == 0
    v['implied_kmh_range'] = [round(float(implied.min() * 3.6), 2), round(float(implied.max() * 3.6), 2)]
    # 直線距離と d（d は道に沿った長さ。座標の丸め分だけ短くてよい）
    dx = (lon[e[:, 0]] - lon[e[:, 1]]) * C.M_PER_DEG_LON
    dy = (lat[e[:, 0]] - lat[e[:, 1]]) * C.M_PER_DEG_LAT
    straight = np.sqrt(dx * dx + dy * dy)
    v['edge_straight_minus_d_max_m'] = round(float((straight - e[:, 2] / 10).max()), 3)
    assert v['edge_straight_minus_d_max_m'] < 0.2
    # 連結成分
    G = nx.Graph()
    G.add_nodes_from(range(n))
    G.add_edges_from(zip(e[:, 0].tolist(), e[:, 1].tolist()))
    v['connected_components'] = nx.number_connected_components(G)
    assert v['connected_components'] == 1, '最大の連結成分だけになっていない'
    deg = np.bincount(e[:, :2].ravel(), minlength=n)
    v['isolated_nodes'] = int((deg == 0).sum())
    assert v['isolated_nodes'] == 0
    v['lon0_lt_min'] = bool(w['lon0'] < lon.min()) and bool(w['lat0'] < lat.min())
    v['lon_range'] = [float(lon.min()), float(lon.max())]
    v['lat_range'] = [float(lat.min()), float(lat.max())]
    return v


def in_town_report(path, ward, ecls, cedges, way_of, pos):
    """町の中の道：種類ごとの長さ（出力の辺の中点が町の中）と、国道・県道の OSM の種別"""
    w = json.load(open(path, encoding='utf-8'))
    lon, lat, _ = decode(w)
    e = np.array(w['e'], dtype=np.int64).reshape(-1, 3)
    mx = (lon[e[:, 0]] + lon[e[:, 1]]) / 2
    my = (lat[e[:, 0]] + lat[e[:, 1]]) / 2
    inside = shapely.intersects_xy(ward, mx, my)
    by = defaultdict(float)
    for c, dm, ins in zip(ecls, e[:, 2], inside):
        if ins:
            by[c] += dm / 10
    total = sum(by.values())
    res = {'length_km_by_class': {c: round(by[c] / 1000, 1) for c in SPEEDS_KMH},
           'length_km_total': round(total / 1000, 1),
           'share_by_class': {c: round(by[c] / total, 3) for c in SPEEDS_KMH}}
    # 元の way の区間で、ref・name ごとの町の中の長さ（trunk・primary・secondary・tertiary）
    seg = defaultdict(float)
    oneway = defaultdict(float)
    keys = list(cedges)
    a = np.array([pos[k[0]] for k in keys])
    b = np.array([pos[k[1]] for k in keys])
    mid_in = shapely.intersects_xy(ward, (a[:, 0] + b[:, 0]) / 2, (a[:, 1] + b[:, 1]) / 2)
    for k, ins in zip(keys, mid_in):
        if not ins:
            continue
        tg = way_of[k].get('tags', {})
        L = C.dist_m(*pos[k[0]], *pos[k[1]])
        if cedges[k] in ('trunk', 'primary', 'secondary', 'tertiary'):
            seg[(tg.get('highway'), tg.get('ref') or '', tg.get('name') or '')] += L
        if tg.get('oneway') in ('yes', '-1'):
            oneway[tg.get('highway')] += L
    res['named_roads_in_town_km'] = sorted(
        [[hw, ref, name, round(L / 1000, 2)] for (hw, ref, name), L in seg.items() if L >= 50],
        key=lambda r: (list(SPEEDS_KMH).index(r[0].replace('_link', '')), r[1], -r[3]))
    res['oneway_km_in_town'] = {k: round(v / 1000, 2) for k, v in oneway.items()}
    return res


if __name__ == '__main__':
    main()
