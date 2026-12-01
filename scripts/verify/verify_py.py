#!/usr/bin/env python3
"""walk.js の独立検算（Python 実装）。

notes/data-contract.md の定義だけから書き起こしてある。walk.js のコードは参照していない。
定義（「地点とネットワークの結びつけ」）:
  d0   = 地点から最も近いノードまでの直線距離
  d0 > 150 m なら候補ノードなし
  それ以外は、直線距離が min(d0 + 20, 150) m 以下のすべてのノードが候補ノード
  出発点 O から施設 F までの歩く距離
     = min over (a ∈ Oの候補, b ∈ Fの候補) [ 直線(O,a) + 道沿い(a,b) + 直線(b,F) ]

年代別（8〜11）: weightsFor の定義（その町丁目の値 ÷ その町丁目の ok=1 の点の数、ok=1 の点がない町丁目は全点に均等、
  格子点のない町丁目の値は配られない）から weights_for を書き、age の4年代・pop・大区分「子育て」だけの数え直しを出す。

町丁目ごとの集計（12）: blockStats の定義（町丁目ごとに、ok=1 の格子点の「届く施設数」の n・最小・中央値・最大。
  中央値は、n が奇数なら小さい順の中央の値、偶数なら中央の2つの平均、n=0 なら min・median・max は NaN）から block_stats を書き、
  全大区分・5/10/15分と、大区分「子育て」だけ・10分の4通りを出す。中央値は statistics.median（JS の実装とは別の求め方）。

車の物差し（13）: データ契約の「車の物差し」の節（net.json の t、createGraph の accessMPerSec・snapMaxM、
  費用 = 秒、直線部分の費用 = 直線距離 ÷ accessMPerSec、候補ノード = min(d0 + 20, snapMaxM) m 以内）だけから書いた。
  題材は、江東区の walk.json に辺ごとの所要時間 t を次の規則で付けた合成のネットワーク（神山町の net.json はまだないため）:
    辺の番号 i（e の並び）を 3 で割った余りが 0・1・2 のとき 時速 40・30・20 km。
    t（0.1 秒単位の整数）= max(1, 四捨五入(d × 3.6 ÷ 時速))。d はデシメートル。整数だけで計算する（(2·d·36 + 10v) // (20v)）。
  施設と地点（1〜3 と同じ 10 地点、格子点）は江東区のもの。直線部分は時速 20 km、snapMaxM = 300 m、上限は 3 分・5 分（180・300 秒）。
  道沿いの最短時間は、地点では heapq の Dijkstra（候補の組ごとに定義の式どおり）、格子点では scipy の Dijkstra。

使い方: python3 -I scripts/verify/verify_py.py [--out scripts/verify/out/py.json]
"""
import argparse
import heapq
import json
import math
import os
import statistics
import sys
import time

import numpy as np
import scipy.sparse as sp
import scipy.sparse.csgraph as csg
import shapely
from shapely.geometry import shape

# ---- 契約の定数 ---------------------------------------------------------
# 距離の換算の緯度・徒歩の速さ・格子の間隔は、江東区の値（city.json の lat0・travel.mPerMin・gridStepM）。main() が city.json を読んで置き換える
M_PER_DEG_LON = 111320 * math.cos(35.65 * math.pi / 180)
M_PER_DEG_LAT = 110940
SPEED = 80
MINUTES = [5, 10, 15]
SNAP_MAX_M = 150
SNAP_MARGIN_M = 20
GRID_STEP_M = 100
GRID_MAX_M = 1200            # 15分 × 80 m
EXT_MARGIN_M = 2.0           # 診断用に、上限より少し外側まで距離を記録する
EXT_M = GRID_MAX_M + EXT_MARGIN_M
ORIGIN_BLOCKS = ['亀戸二丁目', '大島六丁目', '北砂五丁目', '東陽四丁目', '門前仲町一丁目',
                 '南砂二丁目', '豊洲五丁目', '東雲一丁目', '有明一丁目']
POINT_LON, POINT_LAT = 139.81088, 35.66534
POINT_NAME = '経度139.81088・緯度35.66534'
AGE_KEYS = ['u15', 'a15_64', 'a65', 'a75']
AGE_TOTALS = {'u15': 66472, 'a15_64': 341695, 'a65': 109993, 'a75': 54654}   # データ契約の「町丁目の合計」
CHILDCARE_CAT = '子育て'
# ---- 13: 車の物差し（合成のネットワーク） ----
CAR_KMH_BY_MOD3 = [40, 30, 20]     # 辺の番号を 3 で割った余り 0・1・2 の速さ（km/h）
CAR_ACCESS_KMH = 20                # 直線部分の速さ
CAR_ACCESS_M_PER_SEC = CAR_ACCESS_KMH * 1000 / 3600
CAR_SNAP_MAX_M = 300
CAR_MINUTES = [3, 5]
CAR_MAX_S = 300
CAR_EXT_S = CAR_MAX_S + 2.0         # 診断用に、上限より少し外側まで時間を記録する


def dist_m(lon1, lat1, lon2, lat2):
    dx = (lon2 - lon1) * M_PER_DEG_LON
    dy = (lat2 - lat1) * M_PER_DEG_LAT
    return np.sqrt(dx * dx + dy * dy)


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


# ---- ネットワーク -----------------------------------------------------------
def build_network(walk):
    xy = np.array(walk['xy'], dtype=np.int64)
    lon = walk['lon0'] + xy[0::2] * walk['q']
    lat = walk['lat0'] + xy[1::2] * walk['q']
    e = np.array(walk['e'], dtype=np.int64).reshape(-1, 3)
    u, v, d = e[:, 0], e[:, 1], e[:, 2] / 10.0       # デシメートル -> m
    n = len(lon)
    adj = [[] for _ in range(n)]
    for a, b, w in zip(u.tolist(), v.tolist(), d.tolist()):
        adj[a].append((b, w))
        adj[b].append((a, w))
    mat = sp.csr_array((d, (u, v)), shape=(n, n))      # 片方向だけ入れ、directed=False で使う
    return lon, lat, adj, mat


# ---- 候補ノード（総当たり） -----------------------------------------------------
def locate(qlon, qlat, nlon, nlat):
    """地点の候補ノード。戻り値 (nodes, offsets, d0, edge)。
    d0 は 150 m 以内に結びつくときだけ数値、それ以外は None。
    edge は「候補の境界（min(d0+20,150) m）にいちばん近いノード」と、その距離の境界との差（診断用）。"""
    d = dist_m(qlon, qlat, nlon, nlat)
    j = int(np.argmin(d))
    d0 = float(d[j])
    if d0 > SNAP_MAX_M:
        return [], [], None, None
    lim = min(d0 + SNAP_MARGIN_M, SNAP_MAX_M)
    idx = np.flatnonzero(d <= lim)
    gap = np.abs(d - lim)
    k = int(np.argmin(gap))
    return idx.tolist(), d[idx].tolist(), d0, [k, float(d[k] - lim)]


def dijkstra(adj, src, cutoff):
    """src から cutoff(m) 以内のノードの道沿いの距離 {node: m}（heapq）。"""
    dist = {src: 0.0}
    done = set()
    h = [(0.0, src)]
    while h:
        d, u = heapq.heappop(h)
        if u in done:
            continue
        done.add(u)
        for v, w in adj[u]:
            nd = d + w
            if nd <= cutoff and nd < dist.get(v, math.inf):
                dist[v] = nd
                heapq.heappush(h, (nd, v))
    return dist


# ---- 施設 -------------------------------------------------------------------
class Facilities:
    def __init__(self, facs, nlon, nlat):
        self.ids = [f['id'] for f in facs]
        self.lon = np.array([f['lon'] for f in facs])
        self.lat = np.array([f['lat'] for f in facs])
        self.cand = []       # 施設ごとの [(node, 直線距離)]
        self.edge = []
        for i in range(len(facs)):
            nodes, offs, d0, edge = locate(self.lon[i], self.lat[i], nlon, nlat)
            self.cand.append(list(zip(nodes, offs)))
            self.edge.append(edge)
        # 平坦化（施設番号 fidx、候補ノード fnode、直線距離 foff）
        self.fidx = np.array([i for i, c in enumerate(self.cand) for _ in c], dtype=np.int64)
        self.fnode = np.array([n for c in self.cand for n, _ in c], dtype=np.int64)
        self.foff = np.array([o for c in self.cand for _, o in c], dtype=np.float64)

    def walk_from_origin(self, onodes, ooffs, adj, limit):
        """定義の式のとおり: min over (a, b) [off(O,a) + 道沿い(a,b) + off(b,F)]。{施設番号: m}（limit 以下）。"""
        best = {}
        for a, oa in zip(onodes, ooffs):
            if oa > limit:
                continue
            D = dijkstra(adj, a, limit - oa)
            for fi, cands in enumerate(self.cand):
                for b, ob in cands:
                    db = D.get(b)
                    if db is None:
                        continue
                    t = oa + db + ob
                    if t <= limit and t < best.get(fi, math.inf):
                        best[fi] = t
        return best


# ---- 格子 -------------------------------------------------------------------
def build_grid(blocks, nlon, nlat):
    feats = blocks['features']
    geoms = [shape(f['geometry']) for f in feats]
    invalid = [i for i, g in enumerate(geoms) if not g.is_valid]
    minx = min(g.bounds[0] for g in geoms)
    miny = min(g.bounds[1] for g in geoms)
    maxx = max(g.bounds[2] for g in geoms)
    maxy = max(g.bounds[3] for g in geoms)
    step_lon = GRID_STEP_M / M_PER_DEG_LON
    step_lat = GRID_STEP_M / M_PER_DEG_LAT
    nx = int(math.floor((maxx - minx) / step_lon)) + 1
    ny = int(math.floor((maxy - miny) / step_lat)) + 1
    ix, iy = np.meshgrid(np.arange(nx), np.arange(ny))
    ix, iy = ix.ravel(), iy.ravel()
    glon = minx + ix * step_lon
    glat = miny + iy * step_lat
    pts = shapely.points(glon, glat)
    block = np.full(len(glon), -1, dtype=np.int64)
    multi = np.zeros(len(glon), dtype=np.int64)               # 何個のポリゴンに入る（covers）か
    for bi, g in enumerate(geoms):                             # 境界上は番号の小さい町丁目に入れる
        shapely.prepare(g)
        cov = shapely.covers(g, pts)
        multi += cov
        block[cov & (block < 0)] = bi
    sel = block >= 0
    ix, iy, glon, glat, block, multi = ix[sel], iy[sel], glon[sel], glat[sel], block[sel], multi[sel]
    glon, glat, block = glon.tolist(), glat.tolist(), block.tolist()
    shared_boundary_points = int((multi > 1).sum())
    counts = {}
    for b in block:
        counts[b] = counts.get(b, 0) + 1
    rep = 0
    for bi, f in enumerate(feats):
        p = f['properties']
        if p['pop'] >= 1 and counts.get(bi, 0) == 0:           # 代表点で補う
            glon.append(float(p['cx']))
            glat.append(float(p['cy']))
            block.append(bi)
            counts[bi] = 1
            rep += 1
    pop = [f['properties']['pop'] for f in feats]
    gweight = [pop[b] / counts[b] for b in block]              # 人口の重み（ok を見ない）
    n = len(glon)
    # 候補ノード
    cand, edge, ok = [], [], []
    for i in range(n):
        nodes, offs, d0, e = locate(glon[i], glat[i], nlon, nlat)
        cand.append(list(zip(nodes, offs)))
        edge.append(e)
        ok.append(1 if nodes else 0)
    # ok を反映した重み
    ok_counts = {}
    for b, o in zip(block, ok):
        ok_counts[b] = ok_counts.get(b, 0) + o
    weight = []
    for i in range(n):
        b = block[i]
        if ok_counts[b] == 0:
            weight.append(gweight[i])                           # ok=1 の点がない町丁目は grid.weight のまま
        else:
            weight.append(pop[b] / ok_counts[b] if ok[i] else 0.0)
    meta = dict(lon0=minx, lat0=miny, step_lon=step_lon, step_lat=step_lat, nx=nx, ny=ny,
                invalid_polygons=invalid, rep_points=rep, pop_sum=sum(pop),
                shared_boundary_points=shared_boundary_points,
                blocks_without_ok_point=[bi for bi, c in ok_counts.items() if c == 0 and pop[bi] >= 1])
    return dict(lon=glon, lat=glat, block=block, gweight=gweight, weight=weight, ok=ok), cand, edge, meta


def weights_for(block, ok, values):
    """町丁目ごとの値 values（長さ＝町丁目数）を格子点の重みに配る。データ契約の weightsFor の定義から書き起こした。
      その町丁目の値 ÷ その町丁目の ok=1 の格子点の数（ok=0 の点は 0）。
      ok=1 の点が1つもない町丁目は、その町丁目の全格子点に均等に配る。格子点が1つもない町丁目の値は配られない。"""
    nb = len(values)
    n_all = [0] * nb
    n_ok = [0] * nb
    for b, o in zip(block, ok):
        n_all[b] += 1
        n_ok[b] += 1 if o else 0
    w = []
    for b, o in zip(block, ok):
        if n_ok[b] > 0:
            w.append(values[b] / n_ok[b] if o else 0.0)
        else:
            w.append(values[b] / n_all[b])
    return w


def block_stats(block, ok, counts, block_count):
    """町丁目ごとの n・min・median・max（データ契約の blockStats の定義から書き起こした）。
    その町丁目の ok=1 の格子点の counts だけを集め、statistics.median で中央値を求める
    （奇数個なら中央の値、偶数個なら中央の2つの平均）。n=0 の町丁目は min・median・max を None（NaN の代わり）にする。"""
    vals = [[] for _ in range(block_count)]
    for b, o, c in zip(block, ok, counts):
        if o:
            vals[b].append(int(c))
    n, mn, md, mx = [], [], [], []
    for v in vals:
        n.append(len(v))
        if v:
            mn.append(min(v))
            md.append(float(statistics.median(v)))
            mx.append(max(v))
        else:
            mn.append(None)
            md.append(None)
            mx.append(None)
    return dict(n=n, min=mn, median=md, max=mx)


def share_below_equal(counts, weights, value):
    """weights の合計に対する、counts < value と counts == value の割合（0〜1）。"""
    c = np.asarray(counts)
    w = np.asarray(weights, dtype=float)
    tot = float(w.sum())
    return dict(below=float(w[c < value].sum() / tot), equal=float(w[c == value].sum() / tot))


def synthetic_ok(block, ok):
    """合成テスト用に ok を書き換える（ok=1 の点が1つもない町丁目の分岐を通すため）。
    格子点が3つ以上ある町丁目のうち、番号の小さい2つを選び、1つ目は全点を ok=0、2つ目は最初の1点だけ ok=1 にする。"""
    cnt = {}
    for b in block:
        cnt[b] = cnt.get(b, 0) + 1
    big = sorted(b for b, c in cnt.items() if c >= 3)
    ba, bb = big[0], big[1]
    seen_b = False
    new = []
    for b, o in zip(block, ok):
        if b == ba:
            new.append(0)
        elif b == bb:
            new.append(0 if seen_b else 1)
            seen_b = True
        else:
            new.append(o)
    return new, ba, bb


def grid_walk(grid_cand, F, mat):
    """各格子点から GRID_MAX_M + 2 m 以内で届く施設 [[施設番号, 歩く距離]]。
    定義の式のとおり、候補の組 (a, b) ごとに [直線 + 道沿い + 直線] を出して施設ごとに最小を取る。
    道沿いの距離は scipy の Dijkstra（始点ごとに単独で計算）。"""
    need = sorted({a for cands in grid_cand for a, _ in cands})
    row_of = {}
    cache = {}                                                  # 始点 a -> 施設の候補ノードまでの道沿い距離（平坦配列）
    CH = 250
    for s in range(0, len(need), CH):
        chunk = need[s:s + CH]
        D = csg.dijkstra(mat, directed=False, indices=chunk, limit=EXT_M)
        for r, a in enumerate(chunk):
            cache[a] = D[r][F.fnode]
        del D
    out = []
    nf = len(F.ids)
    for cands in grid_cand:
        best = np.full(nf, np.inf)
        for a, oa in cands:
            v = oa + cache[a] + F.foff
            np.minimum.at(best, F.fidx, v)
        sel = np.flatnonzero(best <= EXT_M)
        out.append([[F.ids[i], float(best[i])] for i in sel])
    return out


# ---- 13: 車の物差し ------------------------------------------------------------
def car_times(walk):
    """合成の規則で辺ごとの所要時間 t（0.1 秒単位の整数）を作る。t = max(1, round_half_up(d * 3.6 / v))。"""
    e = walk['e']
    t = []
    for i in range(len(e) // 3):
        d = e[3 * i + 2]
        v = CAR_KMH_BY_MOD3[i % 3]
        num, den = d * 36, v * 10            # d * 3.6 / v = (d * 36) / (v * 10)
        t.append(max(1, (2 * num + den) // (2 * den)))
    return t


def locate_snap(qlon, qlat, nlon, nlat, snap_max):
    """候補ノード（上限 snap_max）。戻り値 (nodes, offsets_m, d0)。d0 > snap_max なら ([], [], None)。"""
    d = dist_m(qlon, qlat, nlon, nlat)
    d0 = float(d.min())
    if d0 > snap_max:
        return [], [], None
    lim = min(d0 + SNAP_MARGIN_M, snap_max)
    idx = np.flatnonzero(d <= lim)
    return idx.tolist(), d[idx].tolist(), d0


def car_section(walk, facs, feats, pts, grid_lonlat, nlon, nlat):
    t = car_times(walk)
    e = np.array(walk['e'], dtype=np.int64).reshape(-1, 3)
    u, v = e[:, 0], e[:, 1]
    sec = np.array(t, dtype=np.float64) / 10.0                        # 0.1 秒 -> 秒
    n = len(nlon)
    adj = [[] for _ in range(n)]
    for a, b, w in zip(u.tolist(), v.tolist(), sec.tolist()):
        adj[a].append((b, w))
        adj[b].append((a, w))
    mat = sp.csr_array((sec, (u, v)), shape=(n, n))
    acc = CAR_ACCESS_M_PER_SEC
    ids = [f['id'] for f in facs]
    # 施設の候補（直線部分は秒に直す）
    fcand = []
    for f in facs:
        nodes, offs, _ = locate_snap(f['lon'], f['lat'], nlon, nlat, CAR_SNAP_MAX_M)
        fcand.append([(b, o / acc) for b, o in zip(nodes, offs)])
    fidx = np.array([i for i, c in enumerate(fcand) for _ in c], dtype=np.int64)
    fnode = np.array([b for c in fcand for b, _ in c], dtype=np.int64)
    fofs = np.array([o for c in fcand for _, o in c], dtype=np.float64)

    origins = []
    selfcheck = 0.0
    for name, cx, cy, bi in pts:
        nodes, offs, d0 = locate_snap(cx, cy, nlon, nlat, CAR_SNAP_MAX_M)
        ocost = [o / acc for o in offs]
        best = {}
        for a, oa in zip(nodes, ocost):                               # 定義の式: min over (a, b) [直線(O,a) + 道(a,b) + 直線(b,F)]
            if oa > CAR_EXT_S:
                continue
            D = dijkstra(adj, a, CAR_EXT_S - oa)
            for fi, cands in enumerate(fcand):
                for b, ob in cands:
                    db = D.get(b)
                    if db is None:
                        continue
                    tt = oa + db + ob
                    if tt <= CAR_EXT_S and tt < best.get(fi, math.inf):
                        best[fi] = tt
        if nodes:                                                     # 自己検証（scipy）
            D2 = csg.dijkstra(mat, directed=False, indices=nodes, limit=CAR_EXT_S)
            bb = np.full(len(ids), np.inf)
            for r, oa in enumerate(ocost):
                np.minimum.at(bb, fidx, oa + D2[r][fnode] + fofs)
            for fi in range(len(ids)):
                x = best.get(fi)
                y = bb[fi] if bb[fi] <= CAR_EXT_S else None
                assert (x is None) == (y is None) or abs((x if x is not None else CAR_EXT_S) - (y if y is not None else CAR_EXT_S)) < 0.01, (name, fi, x, y)
                if x is not None and y is not None:
                    selfcheck = max(selfcheck, abs(x - y))
        o = dict(name=name, nodes=nodes, offsetM=offs, offsetCost=ocost, d0=d0,
                 time_ext={str(ids[fi]): tt for fi, tt in best.items()}, reach={})
        for m in CAR_MINUTES:
            o['reach'][str(m)] = sorted(ids[fi] for fi, tt in best.items() if tt <= m * 60)
        origins.append(o)

    # 格子点（江東区の格子。候補は snapMaxM = 300 m で結び直す）
    glon, glat = grid_lonlat
    gcand = []
    for x, y in zip(glon, glat):
        nodes, offs, _ = locate_snap(x, y, nlon, nlat, CAR_SNAP_MAX_M)
        gcand.append([(a, o / acc) for a, o in zip(nodes, offs)])
    ok = [1 if c else 0 for c in gcand]
    need = sorted({a for c in gcand for a, _ in c})
    cache = {}
    CH = 200
    for s0 in range(0, len(need), CH):
        chunk = need[s0:s0 + CH]
        D = csg.dijkstra(mat, directed=False, indices=chunk, limit=CAR_EXT_S)
        for r, a in enumerate(chunk):
            cache[a] = D[r][fnode]
        del D
    gfac = []
    for c in gcand:
        bb = np.full(len(ids), np.inf)
        for a, oa in c:
            np.minimum.at(bb, fidx, oa + cache[a] + fofs)
        sel = np.flatnonzero(bb <= CAR_EXT_S)
        gfac.append([[ids[i], float(bb[i])] for i in sel])
    counts = {str(m): [sum(1 for _, tt in lst if tt <= m * 60) for lst in gfac] for m in CAR_MINUTES}
    by_class = [sum(t[i] for i in range(k, len(t), 3)) for k in range(3)]
    out = dict(rule=dict(kmh_by_mod3=CAR_KMH_BY_MOD3, access_kmh=CAR_ACCESS_KMH, access_m_per_sec=acc,
                         snap_max_m=CAR_SNAP_MAX_M, minutes=CAR_MINUTES, max_s=CAR_MAX_S, ext_s=CAR_EXT_S),
               t_count=len(t), t_sum=sum(t), t_sum_by_mod3=by_class, t_ones=sum(1 for x in t if x == 1),
               fac=dict(ids=ids, nodes=[[b for b, _ in c] for c in fcand], offsetCost=[[o for _, o in c] for c in fcand]),
               origins=origins,
               grid=dict(n=len(glon), ok=ok, counts=counts, fac=[[[f, round(tt, 4)] for f, tt in lst] for lst in gfac]))
    return out, selfcheck


def main():
    global M_PER_DEG_LON, SPEED, GRID_STEP_M
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default='site/data/koto')
    ap.add_argument('--out', default='scripts/verify/out/py.json')
    a = ap.parse_args()
    t0 = time.time()

    city = load(os.path.join(a.data, 'city.json'))
    M_PER_DEG_LON = 111320 * math.cos(city['lat0'] * math.pi / 180)
    SPEED = city['travel']['mPerMin']
    GRID_STEP_M = city['gridStepM']
    walk = load(os.path.join(a.data, 'walk.json'))
    facs = load(os.path.join(a.data, 'facilities.json'))
    blocks = load(os.path.join(a.data, 'blocks.geojson'))
    nlon, nlat, adj, mat = build_network(walk)
    F = Facilities(facs, nlon, nlat)
    feats = blocks['features']

    # ---- 7: 施設の候補ノード ---------------------------------------------------
    fac_cand = dict(ids=F.ids, nodes=[[n for n, _ in c] for c in F.cand],
                    offsetM=[[o for _, o in c] for c in F.cand], edge=F.edge)

    # ---- 1〜3, 6 の入力: 地点 --------------------------------------------------
    pts = []
    for name in ORIGIN_BLOCKS:
        hits = [i for i, f in enumerate(feats) if f['properties']['name'] == name]
        assert len(hits) == 1, (name, hits)
        p = feats[hits[0]]['properties']
        pts.append((name, float(p['cx']), float(p['cy']), hits[0]))
    pts.append((POINT_NAME, POINT_LON, POINT_LAT, None))

    origins, walk_ext, circle_ext = [], {}, {}
    selfcheck = 0.0
    for name, cx, cy, bi in pts:
        nodes, offs, d0, edge = locate(cx, cy, nlon, nlat)
        o = dict(name=name, block=bi, lon=cx, lat=cy, nodes=nodes, offsetM=offs, d0=d0, edge=edge, walk={}, circle={})
        ext = F.walk_from_origin(nodes, offs, adj, EXT_M) if nodes else {}
        # 自己検証: 同じ定義を scipy の Dijkstra でも計算して一致を確かめる
        if nodes:
            D = csg.dijkstra(mat, directed=False, indices=nodes, limit=EXT_M)
            best = np.full(len(F.ids), np.inf)
            for r, oa in enumerate(offs):
                v = oa + D[r][F.fnode] + F.foff
                np.minimum.at(best, F.fidx, v)
            for fi in range(len(F.ids)):
                x = ext.get(fi)
                y = best[fi] if best[fi] <= EXT_M else None
                assert (x is None) == (y is None) or abs((x if x is not None else EXT_M) - (y if y is not None else EXT_M)) < 0.01, (name, fi, x, y)
                if x is not None and y is not None:
                    selfcheck = max(selfcheck, abs(x - y))
        walk_ext[name] = {str(F.ids[fi]): v for fi, v in ext.items()}
        cd = dist_m(cx, cy, F.lon, F.lat)
        circle_ext[name] = {str(F.ids[i]): float(cd[i]) for i in range(len(F.ids)) if cd[i] <= EXT_M}
        for m in MINUTES:
            lim = m * SPEED
            o['walk'][str(m)] = sorted(F.ids[fi] for fi, v in ext.items() if v <= lim)
            o['circle'][str(m)] = sorted(int(k) for k, v in circle_ext[name].items() if v <= lim)
        origins.append(o)

    # ---- 4: 格子 ------------------------------------------------------------
    grid, gcand, gedge, gmeta = build_grid(blocks, nlon, nlat)
    n = len(grid['lon'])
    gw_sum = float(np.sum(grid['weight']))

    # ---- 5: 格子点ごとの届く施設 ------------------------------------------------
    gridfac_ext = grid_walk(gcand, F, mat)
    gridfac = [[[f, d] for f, d in lst if d <= GRID_MAX_M] for lst in gridfac_ext]
    counts = {str(m): [sum(1 for _, d in lst if d <= m * SPEED) for lst in gridfac] for m in MINUTES}

    # ---- 6: 割合 ------------------------------------------------------------
    wp = np.array(grid['weight'])            # 人口基準
    wa = np.array(grid['ok'], dtype=float)   # 面積基準
    share = {}
    for o in origins:
        share[o['name']] = {}
        for m in MINUTES:
            v = len(o['walk'][str(m)])
            c = np.array(counts[str(m)])
            share[o['name']][str(m)] = dict(
                value=v,
                p_below=float(wp[c < v].sum() / wp.sum()), p_equal=float(wp[c == v].sum() / wp.sum()),
                a_below=float(wa[c < v].sum() / wa.sum()), a_equal=float(wa[c == v].sum() / wa.sum()))

    # ---- 8: 年代ごとの格子点の重み（weightsFor の定義から書き起こし） -----------------------
    block_age = {k: [f['properties']['age'][k] for f in feats] for k in AGE_KEYS}
    block_pop = [f['properties']['pop'] for f in feats]
    age_w = {k: weights_for(grid['block'], grid['ok'], block_age[k]) for k in AGE_KEYS}
    age_w_sum = {k: float(np.sum(age_w[k])) for k in AGE_KEYS}
    age_block_sum = {k: sum(block_age[k]) for k in AGE_KEYS}          # 全町丁目の合計（契約の表と照らす）
    # ---- 11: pop を渡した結果（gridReach.weight に一致するはず） ---------------------------
    pop_w = weights_for(grid['block'], grid['ok'], block_pop)
    # ---- 8 補足: ok=1 の点が1つもない町丁目の分岐（実データでは0件のため、ok を書き換えて通す） ----
    syn_ok, syn_ba, syn_bb = synthetic_ok(grid['block'], grid['ok'])
    synthetic = dict(blocks=[syn_ba, syn_bb], ok=syn_ok,
                     weights={k: weights_for(grid['block'], syn_ok, block_age[k]) for k in ['u15', 'a75']},
                     pop=weights_for(grid['block'], syn_ok, block_pop))

    # ---- 9, 10: 年代別の割合（全施設）と、大区分「子育て」だけの数え直し ---------------------
    fac_cat = {f['id']: f['cat'] for f in facs}
    cc_ids = {i for i, c in fac_cat.items() if c == CHILDCARE_CAT}
    cc_counts = {str(m): [sum(1 for fid, d in lst if d <= m * SPEED and fid in cc_ids) for lst in gridfac_ext] for m in MINUTES}
    w_by = {'all': wp, **{k: np.array(age_w[k]) for k in AGE_KEYS}}
    share_age, share_cc = {}, {}
    for o in origins:
        share_age[o['name']], share_cc[o['name']] = {}, {}
        for m in MINUTES:
            v = len(o['walk'][str(m)])
            c = counts[str(m)]
            share_age[o['name']][str(m)] = dict(value=v, **{k: share_below_equal(c, w_by[k], v) for k in AGE_KEYS})
            vc = sum(1 for fid in o['walk'][str(m)] if fid in cc_ids)
            cm = cc_counts[str(m)]
            share_cc[o['name']][str(m)] = dict(value=vc, **{k: share_below_equal(cm, w_by[k], vc) for k in ['all'] + AGE_KEYS})

    # ---- 12: 町丁目ごとの集計（blockStats の定義から書き起こし） -----------------------------
    nb = len(feats)
    stats_conds = [('all', m, counts[str(m)]) for m in MINUTES] + [(CHILDCARE_CAT, 10, cc_counts['10'])]
    block_stats_out = dict(names=[f['properties']['name'] for f in feats],
                           conditions={'%s_%d' % (cat, m): dict(cat=cat, minutes=m, **block_stats(grid['block'], grid['ok'], c, nb))
                                       for cat, m, c in stats_conds})

    # ---- 13: 車の物差し（合成のネットワーク） ---------------------------------------------
    t13 = time.time()
    car, car_selfcheck = car_section(walk, facs, feats, pts, (grid['lon'], grid['lat']), nlon, nlat)

    out = dict(
        impl='py', constants=dict(M_PER_DEG_LON=M_PER_DEG_LON, M_PER_DEG_LAT=M_PER_DEG_LAT, SPEED=SPEED),
        fac=fac_cand, origins=origins, walk_ext=walk_ext, circle_ext=circle_ext,
        grid=dict(n=n, lon=grid['lon'], lat=grid['lat'], block=grid['block'], ok=grid['ok'],
                  weight=grid['weight'], gweight=grid['gweight'], weight_sum=gw_sum,
                  cand_count=[len(c) for c in gcand], edge=gedge, meta=gmeta),
        grid_counts=counts, grid_fac=[[[f, round(d, 4)] for f, d in lst] for lst in gridfac_ext], share=share,
        age=dict(weights=age_w, weight_sum=age_w_sum, block_sum=age_block_sum, pop_weights=pop_w, pop_weight_sum=float(np.sum(pop_w)),
                 synthetic=synthetic, share=share_age, childcare=dict(n_facilities=len(cc_ids), counts=cc_counts, share=share_cc)),
        block_stats=block_stats_out, car=car)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    print('nodes', len(nlon), 'facilities', len(F.ids), 'grid points', n, 'ok=1', sum(grid['ok']),
          'weight sum', gw_sum, 'pop sum', gmeta['pop_sum'], 'invalid polygons', gmeta['invalid_polygons'],
          'rep points', gmeta['rep_points'], 'shared-boundary points', gmeta['shared_boundary_points'])
    print('self-check heapq vs scipy (origin->facility) max diff m', selfcheck)
    ncand = [len(c) for c in F.cand]
    print('facility candidates: none', sum(1 for x in ncand if x == 0), 'one', sum(1 for x in ncand if x == 1),
          'multi', sum(1 for x in ncand if x > 1), 'max', max(ncand))
    for o in origins:
        print(o['name'], 'cands', len(o['nodes']), 'd0', None if o['d0'] is None else round(o['d0'], 2),
              'walk', [len(o['walk'][str(m)]) for m in MINUTES], 'circle', [len(o['circle'][str(m)]) for m in MINUTES])
    print('age weight sums', {k: round(v, 6) for k, v in age_w_sum.items()}, 'block sums', age_block_sum,
          'pop-weights sum', float(np.sum(pop_w)), 'childcare facilities', len(cc_ids))
    print('13 car: t edges', car['t_count'], 't sum', car['t_sum'], 't=1 edges', car['t_ones'], 'grid ok=1', sum(car['grid']['ok']),
          'self-check heapq vs scipy max diff s', car_selfcheck, '(%.1fs)' % (time.time() - t13))
    for o in car['origins']:
        print('  ', o['name'], 'cands', len(o['nodes']), 'reach', [len(o['reach'][str(m)]) for m in CAR_MINUTES])
    print('elapsed %.1fs' % (time.time() - t0))


if __name__ == '__main__':
    sys.exit(main())
