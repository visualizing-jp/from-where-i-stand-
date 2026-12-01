#!/usr/bin/env python3
"""神山町の物差し（車で 5・10・15 分、歩いて 5・10・15 分）の確かめ。site/walk.js とは独立に、Python で最短経路を計算する。

使い方（リポジトリのルートで実行。build_*.py と build_city.py のあとに）:
    python3 -I scripts/kamiyama/check_reach.py

計算（notes/data-contract.md の「地点とネットワークの結びつけ」と「車の物差し」に従う）:
    - 道は net.json（車の道のネットワーク）。車と徒歩で同じ道を使い、辺の費用だけが違う
        車：費用は所要時間（秒 = t × 0.1）。直線部分は city.json の travel.accessKmh（時速 20 km）。上限は 分数 × 60 秒
        徒歩：費用は距離（m = d × 0.1）。直線部分も距離。歩く速さは travels の徒歩の mPerMin（80 m/分）。上限は 分数 × 80 m
        （徒歩は、車の通れる道を歩くものとして数える。細い路地や山道などの歩道・小道は入っていない）
    - 地点 P の候補ノード：最も近いノードまでの直線距離 d0 が SNAP_MAX_M（city.json の snapMaxM、車も徒歩も 300 m）を
      超えるときはなし。それ以外は、P からの直線距離が min(d0 + 20, SNAP_MAX_M) m 以下のすべてのノード
    - 出発点 O から施設 F までの費用 = min over (a, b) [直線(O, a) + 道(a, b) + 直線(b, F)]。比較は「以下」
    - 出発点はメッシュの中心（mesh.json）。重みはメッシュの人口。道に結びつかないメッシュは比較から外し、人数を数える
出力: 標準出力に JSON。トップレベルは車の結果（scripts/check_kamiyama.py が読む。場所と形は変えない）、
    徒歩の結果は同じ形で "walk" に入れる。どちらも、分数ごとの、届く施設数の人口で重みづけした分布と、大字ごとの結果（by_oaza）
"""
import heapq
import json
import math
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kmy_common as C  # noqa: E402

import numpy as np  # noqa: E402
from scipy.spatial import cKDTree  # noqa: E402
from shapely.geometry import Point  # noqa: E402

SNAP_MARGIN_M = 20.0


def load_net(cost='time'):
    """道のネットワーク。cost が 'time' なら辺の費用は所要時間（秒）、'dist' なら距離（m）"""
    assert cost in ('time', 'dist')
    w = json.load(open(C.out('net.json'), encoding='utf-8'))
    xy = np.array(w['xy'], dtype=np.int64).reshape(-1, 2)
    lon = (round(w['lon0'] * 1e6) + xy[:, 0]) / 1e6
    lat = (round(w['lat0'] * 1e6) + xy[:, 1]) / 1e6
    e = np.array(w['e'], dtype=np.int64).reshape(-1, 3)
    t = np.array(w['t'] if cost == 'time' else e[:, 2], dtype=np.int64) * 0.1
    n = len(lon)
    adj = [[] for _ in range(n)]
    for (u, v, _), c in zip(e.tolist(), t.tolist()):
        adj[u].append((v, c))
        adj[v].append((u, c))
    return lon, lat, adj


class Locator:
    def __init__(self, lon, lat, snap_max_m):
        self.x = lon * C.M_PER_DEG_LON
        self.y = lat * C.M_PER_DEG_LAT
        self.tree = cKDTree(np.c_[self.x, self.y])
        self.snap = snap_max_m

    def locate(self, plon, plat):
        """候補ノードと直線距離（m）。候補がなければ空"""
        px, py = plon * C.M_PER_DEG_LON, plat * C.M_PER_DEG_LAT
        d0, _ = self.tree.query([px, py])
        if d0 > self.snap:
            return [], [], d0
        r = min(d0 + SNAP_MARGIN_M, self.snap)
        idx = self.tree.query_ball_point([px, py], r + 1e-6)
        res = []
        for i in idx:
            d = math.hypot(self.x[i] - px, self.y[i] - py)
            if d <= r:
                res.append((i, d))
        res.sort()
        return [i for i, _ in res], [d for _, d in res], d0


def dijkstra(adj, starts, max_cost):
    dist = {}
    pq = [(c, s) for s, c in starts]
    heapq.heapify(pq)
    best = {}
    for c, s in pq:
        if c < best.get(s, math.inf):
            best[s] = c
    while pq:
        c, u = heapq.heappop(pq)
        if u in dist:
            continue
        if c > max_cost:
            break
        dist[u] = c
        for v, w in adj[u]:
            nc = c + w
            if nc <= max_cost and nc < best.get(v, math.inf) and v not in dist:
                best[v] = nc
                heapq.heappush(pq, (nc, v))
    return dist


def wstats(values, weights):
    v = np.asarray(values, float)
    w = np.asarray(weights, float)
    o = np.argsort(v, kind='stable')
    v, w = v[o], w[o]
    cw = np.cumsum(w)
    tot = cw[-1]
    med = float(v[np.searchsorted(cw, tot / 2)])
    return {'share_zero': round(float(w[v == 0].sum() / tot), 4), 'median': med, 'max': float(v.max()),
            'p25': float(v[np.searchsorted(cw, tot * 0.25)]), 'p75': float(v[np.searchsorted(cw, tot * 0.75)])}


def dict_sum(keys, weights):
    res = Counter()
    for k, w in zip(keys, weights):
        res[k] += w
    return res


def analyze(tr, cost, city, loc, adj, fac, mesh, mesh_oaza):
    """1つの物差し tr（city.json の travels の1項目）での結果。cost は 'time'（車）か 'dist'（徒歩）"""
    snap_max = float(tr['snapMaxM'])
    minutes = tr['minutes']
    if cost == 'time':
        access = tr['accessKmh'] / 3.6     # m/s。直線部分の費用（秒）= 距離 ÷ access
        per_min = 60.0                     # 費用の単位（秒）で1分
        params = {'snapMaxM': snap_max, 'accessKmh': tr['accessKmh'], 'minutes': minutes, 'snap_margin_m': SNAP_MARGIN_M}
    else:
        access = 1.0                       # 直線部分の費用（m）= 距離
        per_min = float(tr['mPerMin'])     # 費用の単位（m）で1分
        params = {'snapMaxM': snap_max, 'mPerMin': tr['mPerMin'], 'minutes': minutes, 'snap_margin_m': SNAP_MARGIN_M}
    max_cost = max(minutes) * per_min

    # 施設の結びつけ
    fsnap, f_unsnapped = [], []
    node_fac = {}   # ノード -> [(施設番号, 直線部分の費用)]
    for k, f in enumerate(fac):
        nodes, ds, d0 = loc.locate(f['lon'], f['lat'])
        fsnap.append(d0)
        if not nodes:
            f_unsnapped.append({'id': f['id'], 'name': f['name'], 'nearest_m': round(d0, 1)})
        for i, d in zip(nodes, ds):
            node_fac.setdefault(i, []).append((k, d / access))

    def reach_from(plon, plat):
        nodes, ds, d0 = loc.locate(plon, plat)
        if not nodes:
            return None, d0
        dist = dijkstra(adj, [(i, d / access) for i, d in zip(nodes, ds)], max_cost)
        best = [math.inf] * len(fac)
        for u, c in dist.items():
            for k, off in node_fac.get(u, ()):
                if c + off < best[k]:
                    best[k] = c + off
        return best, d0

    # 用意した地点（presets）から届く施設数（画面の数字の照合用）
    presets = []
    for p in city['presets']:
        best, d0 = reach_from(p['lon'], p['lat'])
        presets.append({'name': p['name'], 'nearest_node_m': round(d0, 1),
                        'reach': {m: (None if best is None else sum(1 for b in best if b <= m * per_min)) for m in minutes}})
    # メッシュの中心
    counts = {m: [] for m in minutes}
    counts_nop14 = {m: [] for m in minutes}
    cat_counts = {c: [] for c in city['categories']}
    weights, m_unsnapped, snap_d = [], [], []
    nearest_fac_min = []
    oaza_of_kept = []
    for code, mlon, mlat, pop in mesh:
        best, d0 = reach_from(mlon, mlat)
        snap_d.append((d0, pop))
        if best is None:
            m_unsnapped.append({'code': code, 'pop': pop, 'nearest_m': round(d0, 1)})
            continue
        weights.append(pop)
        oaza_of_kept.append(mesh_oaza[code])
        for m in minutes:
            lim = m * per_min
            counts[m].append(sum(1 for b in best if b <= lim))
            counts_nop14[m].append(sum(1 for b, f in zip(best, fac) if b <= lim and f['src'] != 'P14'))
        lim = tr['defaultMinutes'] * per_min
        for c in cat_counts:
            cat_counts[c].append(sum(1 for b, f in zip(best, fac) if b <= lim and f['cat'] == c))
        nearest_fac_min.append(min(best) / per_min)

    total_pop = sum(c[3] for c in mesh)
    sd = np.array([d for d, _ in snap_d])
    sp = np.array([p for _, p in snap_d])
    # 大字ごと（メッシュの中心が入る大字）：人口、届く施設数の 0 の割合・中央値・最大
    by_oaza = {}
    for name in sorted(set(oaza_of_kept)):
        idx = [i for i, o in enumerate(oaza_of_kept) if o == name]
        w = [weights[i] for i in idx]
        by_oaza[name] = {'pop': sum(w), 'cells': len(idx),
                         'reach_all_facilities': {m: wstats([counts[m][i] for i in idx], w) for m in minutes}}
    return {
        'params': params,
        'net_nodes': len(loc.x),
        'facilities': len(fac),
        'facilities_not_within_snap': f_unsnapped,
        'facility_nearest_node_m': {'median': round(float(np.median(fsnap)), 1), 'max': round(float(max(fsnap)), 1),
                                    'over_150m': int(sum(d > 150 for d in fsnap))},
        'mesh_cells': len(mesh), 'mesh_pop': total_pop,
        'mesh_not_within_snap': {'cells': len(m_unsnapped), 'pop': sum(m['pop'] for m in m_unsnapped),
                                 'list': m_unsnapped},
        'mesh_nearest_node_m': {'median': round(float(np.median(sd)), 1), 'max': round(float(sd.max()), 1),
                                'cells_over_150m': int((sd > 150).sum()), 'pop_over_150m': int(sp[sd > 150].sum()),
                                'cells_over_300m': int((sd > 300).sum()), 'pop_over_300m': int(sp[sd > 300].sum())},
        'pop_in_comparison': sum(weights),
        'reach_all_facilities': {m: wstats(counts[m], weights) for m in minutes},
        'reach_without_P14': {m: wstats(counts_nop14[m], weights) for m in minutes},
        f'reach_by_category_{tr["defaultMinutes"]}min': {c: wstats(v, weights) for c, v in cat_counts.items()},
        'by_oaza': by_oaza,
        # いちばん近い施設までの分数。分数の最大（上限）以内に1つも届かない人は、null（上限の外）。その人口の割合も添える
        'nearest_facility_minutes': {
            **{k: (None if math.isinf(v) else v) for k, v in wstats(nearest_fac_min, weights).items()},
            'share_beyond_limit': round(float(sum(w for w, v in zip(weights, nearest_fac_min) if math.isinf(v)) / sum(weights)), 4),
            'limit_minutes': max(minutes)},
        'presets': presets,
        'pop_by_count_all_facilities': {m: sorted(Counter(dict_sum(counts[m], weights)).items()) for m in minutes},
    }


def main():
    city = json.load(open(C.out('city.json'), encoding='utf-8'))
    travels = city['travels']
    assert [t['mode'] for t in travels] == ['car', 'walk'] and travels[0] == city['travel']
    car, walk = travels
    assert car['snapMaxM'] == walk['snapMaxM'] == 300   # 候補ノードの条件が同じなので、同じ Locator を使う
    fac = json.load(open(C.out('facilities.json'), encoding='utf-8'))
    mesh = json.load(open(C.out('mesh.json'), encoding='utf-8'))['cells']
    blocks = C.load_blocks()
    mesh_oaza = {}
    for code, mlon, mlat, pop in mesh:
        b = [p['name'] for p, g in blocks if g.covers(Point(mlon, mlat))]
        assert len(b) == 1, (code, b)
        mesh_oaza[code] = b[0]

    lon, lat, adj_time = load_net('time')
    _, _, adj_dist = load_net('dist')
    loc = Locator(lon, lat, float(car['snapMaxM']))
    report = analyze(car, 'time', city, loc, adj_time, fac, mesh, mesh_oaza)
    report['walk'] = analyze(walk, 'dist', city, loc, adj_dist, fac, mesh, mesh_oaza)
    # 道に結びつかないメッシュは、車と徒歩で同じ（同じ上限・同じ候補ノードの条件）
    assert report['walk']['mesh_not_within_snap'] == report['mesh_not_within_snap']
    assert report['walk']['pop_in_comparison'] == report['pop_in_comparison']
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
