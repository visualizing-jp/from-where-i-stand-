#!/usr/bin/env python3
"""verify_py.py と dump_js.js の出力を突き合わせる。

使い方:
  （リポジトリのルートで実行）
  python3 -I scripts/verify/compare.py [py.json js.json 出力json]
  python3 -I scripts/verify/compare.py --selftest     # 片方を書き換えた写しで、不一致を検出できるか確かめる

判定:
  1〜5, 7 は完全一致。歩く距離・直線距離は差 0.01 m 以内を一致とする。
  距離が上限とほぼ等しい（0.5 m 以内）ために集合がずれたものは「境界差」として別に数え、施設と双方の距離を記録する。
  6 は差 0.1 ポイント以内を一致とする。
  8, 11 の重みは格子点ごとの差 1e-9 以内を一致とし、8 の年代別の合計は全町丁目の合計（AGE_TOTALS）との差 1e-6 以内を一致とする。
  9, 10 の割合は差 0.1 ポイント以内、届く施設数は完全一致。
  12 は 155町丁目 × 4条件（全大区分の5・10・15分、大区分「子育て」だけの10分）で n・min・median・max が完全に一致すること
  （NaN は JSON では null。null どうしは一致とみなす。中央値は 0.5 刻みの値なので、差の許容はない）。
  13 は車の物差し（江東区の walk.json に規則で所要時間を付けた合成のネットワーク。直線部分 時速 20 km、snapMaxM 300 m、上限 3・5 分）。
    13設定：規則で作った t（本数・合計・余りごとの合計・1 の本数）と、直線部分の速さ・snapMaxM が完全一致。施設の候補ノードの集合が一致し、
            直線部分の費用（秒）の差が 0.01 秒以内。
    13：10 地点ごとに、候補ノードの集合と直線部分の費用（0.01 秒以内）、3・5 分で届く施設の集合（届く施設数）が一致し、
        届く施設ごとの所要時間の差が 0.01 秒以内。上限 + 2 秒までの全施設の所要時間も施設ごとに突き合わせる。
        所要時間が上限とほぼ等しい（0.05 秒以内）ために集合がずれたものは「境界差」。
    13格子：格子点ごとの ok（300 m で結びつくか）と、3・5 分の届く施設数が完全一致（境界差の扱いは同じ）。5 分以内の施設ごとの所要時間の差が 0.01 秒以内。
"""
import copy
import json
import math
import os
import sys

MINUTES = ['5', '10', '15']
SPEED = 80
DIST_TOL = 0.01      # m
NEAR = 0.5           # 上限とほぼ等しい（浮動小数点の差とみなす）範囲 m
SHARE_TOL = 0.1      # ポイント
WEIGHT_TOL = 1e-6
KEY_ORIGIN = ['東雲一丁目', '経度139.81088・緯度35.66534']
AGE_KEYS = ['u15', 'a15_64', 'a65', 'a75']
AGE_LABEL = {'u15': '15歳未満', 'a15_64': '15〜64歳', 'a65': '65歳以上', 'a75': '75歳以上', 'all': '全年齢'}
AGE_TOTALS = {'u15': 66472, 'a15_64': 341695, 'a65': 109993, 'a75': 54654}   # データ契約の「町丁目の合計」
AGE_WEIGHT_TOL = 1e-9     # 格子点ごとの重みの差
AGE_SUM_TOL = 1e-6        # 重みの合計と全町丁目の合計との差（浮動小数点の加算の誤差を見込む）

ITEMS = {
    '1': '1 地点の候補ノードの集合と d0',
    '2': '2 歩いて届く施設の集合と歩く距離',
    '3': '3 直線距離の円の中の施設の集合',
    '4': '4 格子（点数・町丁目番号・ok・重み）',
    '5': '5 格子点ごとの届く施設数',
    '6': '6 より少ない・同じ格子点の割合',
    '7': '7 施設の候補ノードの集合',
    '8': '8 年代ごとの格子点の重み（weightsFor）',
    '8補足': '8補足 ok=1 の点がない町丁目の分岐（ok を書き換えた合成テスト）',
    '9': '9 年代別の少ない・同じ格子点の割合（全施設）',
    '10': '10 大区分「子育て」だけの届く施設数と割合',
    '10補足': '10補足 子育てだけの格子点ごとの届く施設数',
    '11': '11 weightsFor(pop) と gridReach.weight',
    '12': '12 町丁目ごとの届く施設数の n・最小・中央値・最大（blockStats）',
    '13設定': '13設定 車：規則の t・速さ・snapMaxM と施設の候補（秒）',
    '13': '13 車：地点ごとの届く施設（3・5分）と施設ごとの所要時間',
    '13格子': '13格子 車：格子点ごとの ok と届く施設数（3・5分）',
}
TIME_TOL = 0.01      # 秒
NEAR_S = 0.05        # 上限とほぼ等しい（浮動小数点の差とみなす）範囲 秒


def new(res, name):
    res[name] = dict(match=0, mismatch=0, near_boundary=0, details=[])
    return res[name]


def close(a, b, tol):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol


def compare(py, js):
    res = {}

    # ---- 0: 定数 ----
    r = new(res, '0 定数')
    for k in py['constants']:
        if abs(py['constants'][k] - js['constants'][k]) < 1e-9:
            r['match'] += 1
        else:
            r['mismatch'] += 1
            r['details'].append(dict(const=k, py=py['constants'][k], js=js['constants'][k]))

    # ---- 1: 地点の候補ノードと d0 ----
    r = new(res, ITEMS['1'])
    assert [o['name'] for o in py['origins']] == [o['name'] for o in js['origins']]
    for po, jo in zip(py['origins'], js['origins']):
        sp, sj = set(po['nodes']), set(jo['nodes'])
        mp, mj = dict(zip(po['nodes'], po['offsetM'])), dict(zip(jo['nodes'], jo['offsetM']))
        off_bad = [dict(node=n, py=mp[n], js=mj[n]) for n in sorted(sp & sj) if abs(mp[n] - mj[n]) > DIST_TOL]
        d0_ok = close(po['d0'], jo['d0'], DIST_TOL)
        if sp == sj and not off_bad and d0_ok:
            r['match'] += 1
            continue
        diff_nodes = sorted(sp ^ sj)
        near = False
        if diff_nodes and po.get('edge') and not off_bad and d0_ok:
            near = set(diff_nodes) <= {po['edge'][0]} and abs(po['edge'][1]) <= NEAR
        d = dict(origin=po['name'], py_nodes=sorted(sp), js_nodes=sorted(sj), only_py=sorted(sp - sj), only_js=sorted(sj - sp),
                 offset_mismatch=off_bad, d0_py=po['d0'], d0_js=jo['d0'], py_edge_node_gap=po.get('edge'))
        r['near_boundary' if near else 'mismatch'] += 1
        r['details'].append(d)

    # ---- 2, 3: 集合 ----
    def sets(label, key, ext_key, dist_key=None):
        r = new(res, label)
        pairs_ok = pairs_bad = pairs_near = 0
        maxdiff = 0.0
        for po, jo in zip(py['origins'], js['origins']):
            name = po['name']
            for m in MINUTES:
                lim = int(m) * SPEED
                a, b = set(po[key][m]), set(jo[key][m])
                diffs, bad_dist, near_only = [], [], True
                for fid in sorted(a ^ b):
                    dp = py[ext_key][name].get(str(fid))
                    dj = js[ext_key][name].get(str(fid))
                    near = dp is not None and dj is not None and abs(dp - dj) <= DIST_TOL and (abs(dp - lim) <= NEAR or abs(dj - lim) <= NEAR)
                    near_only &= near
                    diffs.append(dict(facility=fid, in_py=fid in a, in_js=fid in b, dist_py=dp, dist_js=dj, limit=lim, near_limit=near))
                if dist_key:   # 分数ごとの探索で得た歩く距離（JS）と Python の距離
                    for fid in sorted(a & b):
                        dp = py[ext_key][name].get(str(fid))
                        dj = jo[dist_key][m].get(str(fid))
                        if dp is None or dj is None or abs(dp - dj) > DIST_TOL:
                            bad_dist.append(dict(facility=fid, dist_py=dp, dist_js=dj))
                        else:
                            maxdiff = max(maxdiff, abs(dp - dj))
                if not diffs and not bad_dist:
                    r['match'] += 1
                    continue
                d = dict(origin=name, minutes=int(m), py_count=len(a), js_count=len(b), diffs=diffs, distance_mismatch=bad_dist)
                if diffs and near_only and not bad_dist:
                    r['near_boundary'] += 1
                else:
                    r['mismatch'] += 1
                r['details'].append(d)
        if dist_key:
            # 補足: 上限 + 2 m までの全施設について、双方の歩く距離を施設ごとに突き合わせる
            for po in py['origins']:
                name = po['name']
                ep, ej = py[ext_key][name], js[ext_key][name]
                for fid in set(ep) | set(ej):
                    dp, dj = ep.get(fid), ej.get(fid)
                    if dp is not None and dj is not None:
                        if abs(dp - dj) <= DIST_TOL:
                            pairs_ok += 1
                            maxdiff = max(maxdiff, abs(dp - dj))
                        else:
                            pairs_bad += 1
                            r['details'].append(dict(origin=name, facility=int(fid), dist_py=dp, dist_js=dj, kind='distance'))
                    else:
                        v = dp if dp is not None else dj
                        if abs(v - (GRID_EXT)) <= NEAR:
                            pairs_near += 1
                        else:
                            pairs_bad += 1
                            r['details'].append(dict(origin=name, facility=int(fid), dist_py=dp, dist_js=dj, kind='one-sided'))
            r['pairs_within_ext'] = dict(match=pairs_ok, mismatch=pairs_bad, near_ext_limit=pairs_near)
            r['max_dist_diff_m'] = maxdiff
        return r

    sets(ITEMS['2'], 'walk', 'walk_ext', 'walkM')
    sets(ITEMS['3'], 'circle', 'circle_ext')

    # ---- 4: 格子 ----
    gp, gj = py['grid'], js['grid']
    lon0, lat0 = gp['meta']['lon0'], gp['meta']['lat0']
    sl, sa = gp['meta']['step_lon'], gp['meta']['step_lat']

    def keys(g):
        out = []
        for lo, la, b in zip(g['lon'], g['lat'], g['block']):
            fx, fy = (lo - lon0) / sl, (la - lat0) / sa
            ix, iy = round(fx), round(fy)
            out.append(('g', ix, iy) if abs(fx - ix) < 1e-6 and abs(fy - iy) < 1e-6 else ('rep', b))
        return out

    kp, kj = keys(gp), keys(gj)
    r = new(res, ITEMS['4'])
    ip, ij = {k: i for i, k in enumerate(kp)}, {k: i for i, k in enumerate(kj)}
    only_p, only_j = sorted(set(ip) - set(ij)), sorted(set(ij) - set(ip))
    common = sorted(set(ip) & set(ij))
    r['py_points'], r['js_points'], r['common_points'] = gp['n'], gj['n'], len(common)
    r['same_order'] = kp == kj
    r['only_py'], r['only_js'] = [list(map(str, k)) for k in only_p], [list(map(str, k)) for k in only_j]
    bad = dict(block=0, ok=0, weight=0, grid_weight=0)
    for k in common:
        a, b = ip[k], ij[k]
        flags = []
        if gp['block'][a] != gj['block'][b]:
            bad['block'] += 1
            flags.append(('block', gp['block'][a], gj['block'][b]))
        if gp['ok'][a] != gj['ok'][b]:
            bad['ok'] += 1
            flags.append(('ok', gp['ok'][a], gj['ok'][b]))
        if abs(gp['weight'][a] - gj['weight'][b]) > WEIGHT_TOL:
            bad['weight'] += 1
            flags.append(('weight', gp['weight'][a], gj['weight'][b]))
        if abs(gp['gweight'][a] - gj['gweight'][b]) > WEIGHT_TOL:
            bad['grid_weight'] += 1
            flags.append(('grid.weight', gp['gweight'][a], gj['gweight'][b]))
        if flags:
            r['mismatch'] += 1
            r['details'].append(dict(point=str(k), lon=gp['lon'][a], lat=gp['lat'][a], flags=flags))
        else:
            r['match'] += 1
    r['mismatch'] += len(only_p) + len(only_j)
    r['mismatch_fields'] = bad
    r['ok_count_py'], r['ok_count_js'] = sum(gp['ok']), sum(gj['ok'])
    r['weight_sum_py'], r['weight_sum_js'], r['pop_sum'] = gp['weight_sum'], gj['weight_sum'], gp['meta']['pop_sum']
    r['weight_sum_equal'] = abs(gp['weight_sum'] - gj['weight_sum']) < 1e-6 and abs(gj['weight_sum'] - gp['meta']['pop_sum']) < 1e-6
    if not r['weight_sum_equal']:
        r['mismatch'] += 1

    # ---- 5: 格子点ごとの届く施設数 ----
    r = new(res, ITEMS['5'])
    perm = [ij.get(k) for k in kp]
    per_min = {m: dict(match=0, mismatch=0, near_boundary=0) for m in MINUTES}
    extra_sets = extra_dist = 0
    maxd = 0.0
    for m in MINUTES:
        lim = int(m) * SPEED
        for i, j in enumerate(perm):
            if j is None:
                r['mismatch'] += 1
                per_min[m]['mismatch'] += 1
                continue
            cp, cj = py['grid_counts'][m][i], js['grid_counts'][m][j]
            if cp == cj:
                r['match'] += 1
                per_min[m]['match'] += 1
                continue
            fp = {f: d for f, d in py['grid_fac'][i]}
            fj = {f: d for f, d in js['grid_fac'][j]}
            sp_ = {f for f, d in fp.items() if d <= lim}
            sj_ = {f for f, d in fj.items() if d <= lim}
            diffs, near = [], True
            for f in sorted(sp_ ^ sj_):
                dp, dj = fp.get(f), fj.get(f)
                nr = dp is not None and dj is not None and abs(dp - dj) <= DIST_TOL and (abs(dp - lim) <= NEAR or abs(dj - lim) <= NEAR)
                near &= nr
                diffs.append(dict(facility=f, in_py=f in sp_, in_js=f in sj_, dist_py=dp, dist_js=dj, near_limit=nr))
            key = 'near_boundary' if (near and diffs) else 'mismatch'
            r[key] += 1
            per_min[m][key] += 1
            r['details'].append(dict(point=str(kp[i]), minutes=int(m), py=cp, js=cj, diffs=diffs))
    # 補足: 15分（上限 1200 m）の距離付きの集合を、全点で突き合わせる
    for i, j in enumerate(perm):
        if j is None:
            continue
        fp = {f: d for f, d in py['grid_fac'][i] if d <= 1200}
        fj = {f: d for f, d in js['grid_fac'][j] if d <= 1200}
        if set(fp) != set(fj):
            extra_sets += 1
        for f in set(fp) & set(fj):
            dd = abs(fp[f] - fj[f])
            maxd = max(maxd, dd)
            if dd > DIST_TOL:
                extra_dist += 1
    r['by_minute'] = per_min
    r['points_with_different_15min_set'] = extra_sets
    r['pairs_with_distance_diff_over_tol'] = extra_dist
    r['max_dist_diff_m'] = maxd

    # ---- 6: 割合 ----
    r = new(res, ITEMS['6'])
    maxpt = 0.0
    table = {}
    for name in py['share']:
        table[name] = {}
        for m in MINUTES:
            sp_, sj_ = py['share'][name][m], js['share'][name][m]
            row, ok = {}, True
            for k in ['p_below', 'p_equal', 'a_below', 'a_equal']:
                dpt = abs(sp_[k] - sj_[k]) * 100
                maxpt = max(maxpt, dpt)
                row[k] = dict(py=sp_[k] * 100, js=sj_[k] * 100, diff_pt=dpt)
                ok &= dpt <= SHARE_TOL
            table[name][m] = dict(value_py=sp_['value'], value_js=sj_['value'], **{k: v for k, v in row.items()})
            if ok:
                r['match'] += 1
            else:
                r['mismatch'] += 1
                r['details'].append(dict(origin=name, minutes=int(m), value_py=sp_['value'], value_js=sj_['value'], rows=row))
    r['max_diff_pt'] = maxpt
    r['table'] = table

    # ---- 7: 施設の候補ノード ----
    r = new(res, ITEMS['7'])
    assert py['fac']['ids'] == js['fac']['ids']
    sizes = {}
    for i, fid in enumerate(py['fac']['ids']):
        np_, nj_ = py['fac']['nodes'][i], js['fac']['nodes'][i]
        sizes[len(nj_)] = sizes.get(len(nj_), 0) + 1
        mp, mj = dict(zip(np_, py['fac']['offsetM'][i])), dict(zip(nj_, js['fac']['offsetM'][i]))
        off_bad = [dict(node=n, py=mp[n], js=mj[n]) for n in sorted(set(mp) & set(mj)) if abs(mp[n] - mj[n]) > DIST_TOL]
        if set(np_) == set(nj_) and not off_bad:
            r['match'] += 1
            continue
        edge = py['fac']['edge'][i]
        diff_nodes = set(np_) ^ set(nj_)
        near = bool(edge) and not off_bad and diff_nodes <= {edge[0]} and abs(edge[1]) <= NEAR
        r['near_boundary' if near else 'mismatch'] += 1
        r['details'].append(dict(facility=fid, py_nodes=sorted(np_), js_nodes=sorted(nj_), offset_mismatch=off_bad, py_edge_node_gap=edge))
    r['candidate_count_distribution_js'] = {str(k): v for k, v in sorted(sizes.items())}

    # ---- 完了条件の値 ----
    key = {}
    for name in KEY_ORIGIN:
        po = [x for x in py['origins'] if x['name'] == name][0]
        jo = [x for x in js['origins'] if x['name'] == name][0]
        sp_, sj_ = py['share'][name]['10'], js['share'][name]['10']
        key[name] = dict(
            py=dict(walk=len(po['walk']['10']), circle=len(po['circle']['10']), pop_below_pct=sp_['p_below'] * 100,
                    pop_equal_pct=sp_['p_equal'] * 100, area_below_pct=sp_['a_below'] * 100, all_walk=[len(po['walk'][m]) for m in MINUTES],
                    all_circle=[len(po['circle'][m]) for m in MINUTES]),
            js=dict(walk=len(jo['walk']['10']), circle=len(jo['circle']['10']), pop_below_pct=sj_['p_below'] * 100,
                    pop_equal_pct=sj_['p_equal'] * 100, area_below_pct=sj_['a_below'] * 100, all_walk=[len(jo['walk'][m]) for m in MINUTES],
                    all_circle=[len(jo['circle'][m]) for m in MINUTES]))
    res['key_values_10min'] = key

    # ---- 8〜11: 年代別 ----
    if 'age' in py and 'age' in js:
        compare_age(py, js, res, kp, kj, perm)
    # ---- 12: 町丁目ごとの集計 ----
    if 'block_stats' in py and 'block_stats' in js:
        compare_block_stats(py, js, res)
    # ---- 13: 車の物差し ----
    if 'car' in py and 'car' in js:
        compare_car(py, js, res, kp, kj, perm)
    return res


def compare_car(py, js, res, kp, kj, perm):
    cp, cj = py['car'], js['car']
    # ---- 13設定 ----
    r = new(res, ITEMS['13設定'])
    for k in ['t_count', 't_sum', 't_sum_by_mod3', 't_ones']:
        if cp[k] == cj[k]:
            r['match'] += 1
        else:
            r['mismatch'] += 1
            r['details'].append(dict(field=k, py=cp[k], js=cj[k]))
    for k in ['access_m_per_sec', 'snap_max_m', 'minutes', 'max_s']:
        a, b = cp['rule'][k], cj['rule'][k]
        same = (abs(a - b) < 1e-12) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else a == b
        if same:
            r['match'] += 1
        else:
            r['mismatch'] += 1
            r['details'].append(dict(field='rule.' + k, py=a, js=b))
    r['t'] = {k: cp[k] for k in ['t_count', 't_sum', 't_sum_by_mod3', 't_ones']}
    assert cp['fac']['ids'] == cj['fac']['ids']
    fmax = 0.0
    for i, fid in enumerate(cp['fac']['ids']):
        mp = dict(zip(cp['fac']['nodes'][i], cp['fac']['offsetCost'][i]))
        mj = dict(zip(cj['fac']['nodes'][i], cj['fac']['offsetCost'][i]))
        bad = [dict(node=n_, py=mp[n_], js=mj[n_]) for n_ in sorted(set(mp) & set(mj)) if abs(mp[n_] - mj[n_]) > TIME_TOL]
        for n_ in set(mp) & set(mj):
            fmax = max(fmax, abs(mp[n_] - mj[n_]))
        if set(mp) == set(mj) and not bad:
            r['match'] += 1
        else:
            r['mismatch'] += 1
            r['details'].append(dict(facility=fid, only_py=sorted(set(mp) - set(mj)), only_js=sorted(set(mj) - set(mp)), offset_mismatch=bad))
    r['facility_offset_max_diff_s'] = fmax

    # ---- 13: 地点 ----
    r = new(res, ITEMS['13'])
    assert [o['name'] for o in cp['origins']] == [o['name'] for o in cj['origins']]
    pairs_ok = pairs_bad = pairs_near = 0
    maxdiff = 0.0
    table = {}
    ext = cp['rule']['ext_s']
    for po, jo in zip(cp['origins'], cj['origins']):
        name = po['name']
        mp, mj = dict(zip(po['nodes'], po['offsetCost'])), dict(zip(jo['nodes'], jo['offsetCost']))
        off_bad = [dict(node=n_, py=mp[n_], js=mj[n_]) for n_ in sorted(set(mp) & set(mj)) if abs(mp[n_] - mj[n_]) > TIME_TOL]
        cand_ok = set(mp) == set(mj) and not off_bad and close(po['d0'], jo['d0'], DIST_TOL)
        table[name] = dict(candidates=len(po['nodes']))
        for m in [str(x) for x in cp['rule']['minutes']]:
            lim = int(m) * 60
            a, b = set(po['reach'][m]), set(jo['reach'][m])
            table[name][m] = dict(py=len(a), js=len(b))
            diffs, near_only = [], True
            for fid in sorted(a ^ b):
                dp, dj = po['time_ext'].get(str(fid)), jo['time_ext'].get(str(fid))
                nr = dp is not None and dj is not None and abs(dp - dj) <= TIME_TOL and (abs(dp - lim) <= NEAR_S or abs(dj - lim) <= NEAR_S)
                near_only &= nr
                diffs.append(dict(facility=fid, in_py=fid in a, in_js=fid in b, time_py=dp, time_js=dj, limit=lim, near_limit=nr))
            bad_t = []
            for fid in sorted(a & b):                                # 分数ごとの探索で得た JS の所要時間と Python の所要時間
                dp, dj = po['time_ext'].get(str(fid)), jo['time'][m].get(str(fid))
                if dp is None or dj is None or abs(dp - dj) > TIME_TOL:
                    bad_t.append(dict(facility=fid, time_py=dp, time_js=dj))
                else:
                    maxdiff = max(maxdiff, abs(dp - dj))
            if cand_ok and not diffs and not bad_t:
                r['match'] += 1
                continue
            d = dict(origin=name, minutes=int(m), py_count=len(a), js_count=len(b), diffs=diffs, time_mismatch=bad_t,
                     candidates_ok=cand_ok, offset_mismatch=off_bad, only_py=sorted(set(mp) - set(mj)), only_js=sorted(set(mj) - set(mp)))
            if cand_ok and diffs and near_only and not bad_t:
                r['near_boundary'] += 1
            else:
                r['mismatch'] += 1
            r['details'].append(d)
        # 上限 + 2 秒までの全施設の所要時間
        ep, ej = po['time_ext'], jo['time_ext']
        for fid in set(ep) | set(ej):
            dp, dj = ep.get(fid), ej.get(fid)
            if dp is not None and dj is not None:
                if abs(dp - dj) <= TIME_TOL:
                    pairs_ok += 1
                    maxdiff = max(maxdiff, abs(dp - dj))
                else:
                    pairs_bad += 1
                    r['mismatch'] += 1
                    r['details'].append(dict(origin=name, facility=int(fid), time_py=dp, time_js=dj, kind='time'))
            else:
                v = dp if dp is not None else dj
                if abs(v - ext) <= NEAR_S:
                    pairs_near += 1
                else:
                    pairs_bad += 1
                    r['mismatch'] += 1
                    r['details'].append(dict(origin=name, facility=int(fid), time_py=dp, time_js=dj, kind='one-sided'))
    r['pairs_within_ext'] = dict(match=pairs_ok, mismatch=pairs_bad, near_ext_limit=pairs_near)
    r['max_time_diff_s'] = maxdiff
    r['table'] = table

    # ---- 13格子 ----
    r = new(res, ITEMS['13格子'])
    gp, gj = cp['grid'], cj['grid']
    r['unmatched_points'] = sum(1 for j in perm if j is None)
    r['mismatch'] += r['unmatched_points']
    ok_bad = 0
    per_min = {}
    maxd = 0.0
    dist_bad = 0
    for i, j in enumerate(perm):
        if j is None:
            continue
        if gp['ok'][i] != gj['ok'][j]:
            ok_bad += 1
            r['mismatch'] += 1
            if len(r['details']) < 200:
                r['details'].append(dict(point=str(kp[i]), kind='ok', py=gp['ok'][i], js=gj['ok'][j]))
        fp = {f: d for f, d in gp['fac'][i] if d <= cp['rule']['max_s']}
        fj = {f: d for f, d in gj['fac'][j] if d <= cp['rule']['max_s']}
        for f in set(fp) & set(fj):
            dd = abs(fp[f] - fj[f])
            maxd = max(maxd, dd)
            if dd > TIME_TOL:
                dist_bad += 1
    for m in [str(x) for x in cp['rule']['minutes']]:
        lim = int(m) * 60
        pm = dict(match=0, mismatch=0, near_boundary=0)
        for i, j in enumerate(perm):
            if j is None:
                continue
            a, b = gp['counts'][m][i], gj['counts'][m][j]
            if a == b:
                r['match'] += 1
                pm['match'] += 1
                continue
            fp = {f: d for f, d in gp['fac'][i]}
            fj = {f: d for f, d in gj['fac'][j]}
            sp_ = {f for f, d in fp.items() if d <= lim}
            sj_ = {f for f, d in fj.items() if d <= lim}
            diffs, near = [], True
            for f in sorted(sp_ ^ sj_):
                dp, dj = fp.get(f), fj.get(f)
                nr = dp is not None and dj is not None and abs(dp - dj) <= TIME_TOL and (abs(dp - lim) <= NEAR_S or abs(dj - lim) <= NEAR_S)
                near &= nr
                diffs.append(dict(facility=f, in_py=f in sp_, in_js=f in sj_, time_py=dp, time_js=dj, near_limit=nr))
            key = 'near_boundary' if (near and diffs) else 'mismatch'
            r[key] += 1
            pm[key] += 1
            if len(r['details']) < 200:
                r['details'].append(dict(point=str(kp[i]), minutes=int(m), py=a, js=b, diffs=diffs))
        per_min[m] = pm
    r['mismatch'] += dist_bad
    r['ok_mismatch'] = ok_bad
    r['ok_count'] = dict(py=sum(gp['ok']), js=sum(gj['ok']), points=gp['n'])
    r['by_minute'] = per_min
    r['pairs_with_time_diff_over_tol'] = dist_bad
    r['max_time_diff_s'] = maxd
    cnt = {m: gp['counts'][m] for m in per_min}
    r['summary'] = {m: dict(zero=sum(1 for x in c if x == 0), max=max(c), median=sorted(c)[len(c) // 2]) for m, c in cnt.items()}


BS_FIELDS = ['n', 'min', 'median', 'max']


def same_value(a, b):
    """完全一致。None（NaN）どうしは一致。"""
    if a is None or b is None:
        return a is None and b is None
    return a == b


def compare_block_stats(py, js, res):
    bp, bj = py['block_stats'], js['block_stats']
    r = new(res, ITEMS['12'])
    r['names_same'] = bp['names'] == bj['names']
    if not r['names_same']:
        r['mismatch'] += 1
        r['details'].append(dict(kind='names'))
    names = bp['names']
    r['conditions_same'] = sorted(bp['conditions']) == sorted(bj['conditions'])
    if not r['conditions_same']:
        r['mismatch'] += 1
        r['details'].append(dict(kind='conditions', py=sorted(bp['conditions']), js=sorted(bj['conditions'])))
    r['blocks'] = len(names)
    r['by_condition'] = {}
    for key in bp['conditions']:
        if key not in bj['conditions']:
            continue
        cp_, cj_ = bp['conditions'][key], bj['conditions'][key]
        bad = 0
        for f in BS_FIELDS:
            if len(cp_[f]) != len(cj_[f]) or len(cp_[f]) != len(names):
                r['mismatch'] += 1
                bad += 1
                r['details'].append(dict(kind='length', condition=key, field=f, py=len(cp_[f]), js=len(cj_[f])))
        for b in range(len(names)):
            row_ok = all(b < len(cp_[f]) and b < len(cj_[f]) and same_value(cp_[f][b], cj_[f][b]) for f in BS_FIELDS)
            if row_ok:
                r['match'] += 1
            else:
                r['mismatch'] += 1
                bad += 1
                if len(r['details']) < 200:
                    r['details'].append(dict(condition=key, block=b, name=names[b] if b < len(names) else None,
                                             py={f: cp_[f][b] if b < len(cp_[f]) else None for f in BS_FIELDS},
                                             js={f: cj_[f][b] if b < len(cj_[f]) else None for f in BS_FIELDS}))
        md = [x for x in cp_['median'] if x is not None]
        r['by_condition'][key] = dict(
            mismatch_blocks=bad, n_blocks=len(names),
            median_min=min(md) if md else None, median_max=max(md) if md else None,
            n_zero=[names[b] for b in range(len(names)) if cp_['n'][b] == 0],
            n_total=sum(cp_['n']),
            median_half=[names[b] for b in range(len(names)) if cp_['median'][b] is not None and cp_['median'][b] != int(cp_['median'][b])],
            n_zero_js=[names[b] for b in range(len(names)) if cj_['n'][b] == 0],
            median_half_js=sum(1 for x in cj_['median'] if x is not None and x != int(x)))


def compare_age(py, js, res, kp, kj, perm):
    ap, aj = py['age'], js['age']
    pts = [(i, j) for i, j in enumerate(perm) if j is not None]
    # ---- 8: 年代ごとの格子点の重み ----
    r = new(res, ITEMS['8'])
    r['unmatched_points'] = sum(1 for j in perm if j is None)
    r['mismatch'] += r['unmatched_points']
    r['by_age'] = {}
    for k in AGE_KEYS:
        wp_, wj_ = ap['weights'][k], aj['weights'][k]
        bad = 0
        maxd = 0.0
        for i, j in pts:
            d = abs(wp_[i] - wj_[j])
            maxd = max(maxd, d)
            if d <= AGE_WEIGHT_TOL:
                r['match'] += 1
            else:
                r['mismatch'] += 1
                bad += 1
                if len(r['details']) < 200:
                    r['details'].append(dict(age=k, point=str(kp[i]), py=wp_[i], js=wj_[j], diff=d))
        sp_, sj_ = math.fsum(wp_), math.fsum(wj_)
        tot = AGE_TOTALS[k]
        sum_ok = abs(sp_ - tot) <= AGE_SUM_TOL and abs(sj_ - tot) <= AGE_SUM_TOL and ap['block_sum'][k] == tot and aj['block_sum'][k] == tot
        if sum_ok:
            r['match'] += 1
        else:
            r['mismatch'] += 1
            r['details'].append(dict(age=k, kind='sum', target=tot, py=sp_, js=sj_, block_sum_py=ap['block_sum'][k], block_sum_js=aj['block_sum'][k]))
        r['by_age'][k] = dict(points_mismatch=bad, max_diff=maxd, sum_py=sp_, sum_js=sj_, target=tot, sum_ok=sum_ok,
                              zero_weight_points_py=sum(1 for x in wp_ if x == 0), zero_weight_points_js=sum(1 for x in wj_ if x == 0))

    # ---- 8補足: ok=1 の点がない町丁目の分岐（合成テスト） ----
    r = new(res, ITEMS['8補足'])
    sp_, sj_ = ap['synthetic'], aj['synthetic']
    setup_same = sp_['blocks'] == sj_['blocks'] and sp_['ok'] == sj_['ok']
    r['setup_same'] = setup_same
    r['blocks'] = sp_['blocks']
    if not setup_same:
        r['mismatch'] += 1
        r['details'].append(dict(kind='setup', py_blocks=sp_['blocks'], js_blocks=sj_['blocks']))
    series = [('u15', sp_['weights']['u15'], sj_['weights']['u15']), ('a75', sp_['weights']['a75'], sj_['weights']['a75']), ('pop', sp_['pop'], sj_['pop'])]
    r['max_diff'] = 0.0
    for name, a, b in series:
        for i, j in pts:
            d = abs(a[i] - b[j])
            r['max_diff'] = max(r['max_diff'], d)
            if d <= AGE_WEIGHT_TOL:
                r['match'] += 1
            else:
                r['mismatch'] += 1
                if len(r['details']) < 200:
                    r['details'].append(dict(series=name, point=str(kp[i]), py=a[i], js=b[j]))
    # 分岐の性質: 1つ目の町丁目（全点 ok=0）は全格子点に均等、2つ目（1点だけ ok=1）はその1点に全部
    ba, bb = sp_['blocks']
    blk = py['grid']['block']
    props = {}
    for tag, wv in [('py', sp_['weights']['u15']), ('js_in_py_order', [sj_['weights']['u15'][perm[i]] if perm[i] is not None else None for i in range(len(blk))])]:
        pa = [wv[i] for i in range(len(blk)) if blk[i] == ba]
        pb = [wv[i] for i in range(len(blk)) if blk[i] == bb]
        props[tag] = dict(block_a_points=len(pa), block_a_sum=math.fsum(pa), block_a_min=min(pa), block_a_max=max(pa),
                          block_b_points=len(pb), block_b_sum=math.fsum(pb), block_b_nonzero=sum(1 for x in pb if x != 0))
    r['properties'] = props

    # ---- 9: 年代別の割合（全施設） ----
    r = new(res, ITEMS['9'])
    maxpt = 0.0
    table = {}
    for name in ap['share']:
        table[name] = {}
        for m in MINUTES:
            a, b = ap['share'][name][m], aj['share'][name][m]
            table[name][m] = dict(value_py=a['value'], value_js=b['value'])
            for k in AGE_KEYS:
                row, ok = {}, a['value'] == b['value']
                for q in ['below', 'equal']:
                    dpt = abs(a[k][q] - b[k][q]) * 100
                    maxpt = max(maxpt, dpt)
                    row[q] = dict(py=a[k][q] * 100, js=b[k][q] * 100, diff_pt=dpt)
                    ok &= dpt <= SHARE_TOL
                table[name][m][k] = row
                if ok:
                    r['match'] += 1
                else:
                    r['mismatch'] += 1
                    r['details'].append(dict(origin=name, minutes=int(m), age=k, value_py=a['value'], value_js=b['value'], rows=row))
    r['max_diff_pt'] = maxpt
    r['table'] = table

    # ---- 10: 大区分「子育て」だけ ----
    r = new(res, ITEMS['10'])
    cp, cj = ap['childcare'], aj['childcare']
    r['n_facilities'] = dict(py=cp['n_facilities'], js=cj['n_facilities'])
    if cp['n_facilities'] != cj['n_facilities']:
        r['mismatch'] += 1
        r['details'].append(dict(kind='n_facilities', py=cp['n_facilities'], js=cj['n_facilities']))
    maxpt = 0.0
    table = {}
    for name in cp['share']:
        table[name] = {}
        for m in MINUTES:
            a, b = cp['share'][name][m], cj['share'][name][m]
            table[name][m] = dict(value_py=a['value'], value_js=b['value'])
            for k in ['all'] + AGE_KEYS:
                row, ok = {}, a['value'] == b['value']
                for q in ['below', 'equal']:
                    dpt = abs(a[k][q] - b[k][q]) * 100
                    maxpt = max(maxpt, dpt)
                    row[q] = dict(py=a[k][q] * 100, js=b[k][q] * 100, diff_pt=dpt)
                    ok &= dpt <= SHARE_TOL
                table[name][m][k] = row
                if ok:
                    r['match'] += 1
                else:
                    r['mismatch'] += 1
                    r['details'].append(dict(origin=name, minutes=int(m), age=k, value_py=a['value'], value_js=b['value'], rows=row))
    r['max_diff_pt'] = maxpt
    r['table'] = table

    r = new(res, ITEMS['10補足'])
    per_min = {}
    for m in MINUTES:
        bad = 0
        for i, j in pts:
            x, y = cp['counts'][m][i], cj['counts'][m][j]
            if x == y:
                r['match'] += 1
            else:
                r['mismatch'] += 1
                bad += 1
                if len(r['details']) < 200:
                    r['details'].append(dict(point=str(kp[i]), minutes=int(m), py=x, js=y))
        per_min[m] = bad
    r['mismatch_by_minute'] = per_min
    r['max_count'] = {m: max(cp['counts'][m]) for m in MINUTES}

    # ---- 11: weightsFor(pop) と gridReach.weight ----
    r = new(res, ITEMS['11'])
    gp, gj = py['grid'], js['grid']
    maxd = dict(py_vs_own=0.0, js_vs_own=0.0, py_vs_js=0.0)
    for i, j in pts:
        d1 = abs(ap['pop_weights'][i] - gp['weight'][i])
        d2 = abs(aj['pop_weights'][j] - gj['weight'][j])
        d3 = abs(ap['pop_weights'][i] - aj['pop_weights'][j])
        maxd['py_vs_own'], maxd['js_vs_own'], maxd['py_vs_js'] = max(maxd['py_vs_own'], d1), max(maxd['js_vs_own'], d2), max(maxd['py_vs_js'], d3)
        if max(d1, d2, d3) <= AGE_WEIGHT_TOL:
            r['match'] += 1
        else:
            r['mismatch'] += 1
            if len(r['details']) < 200:
                r['details'].append(dict(point=str(kp[i]), py_weightsFor=ap['pop_weights'][i], py_gridweight=gp['weight'][i],
                                         js_weightsFor=aj['pop_weights'][j], js_gridweight=gj['weight'][j]))
    r['max_diff'] = maxd
    r['unmatched_points'] = sum(1 for j in perm if j is None)
    r['mismatch'] += r['unmatched_points']
    r['sums'] = dict(py_weightsFor=math.fsum(ap['pop_weights']), js_weightsFor=math.fsum(aj['pop_weights']), pop_sum=gp['meta']['pop_sum'])
    if not all(abs(v - gp['meta']['pop_sum']) <= AGE_SUM_TOL for v in r['sums'].values()):
        r['mismatch'] += 1
        r['details'].append(dict(kind='sum', sums=r['sums']))

    # ---- 完了条件の値（東雲一丁目・10分ほか） ----
    kv = {}
    for name in KEY_ORIGIN:
        a, b = ap['share'][name]['10'], aj['share'][name]['10']
        c, d = cp['share'][name]['10'], cj['share'][name]['10']
        kv[name] = dict(
            all_facilities=dict(value_py=a['value'], value_js=b['value'],
                                **{k: dict(below_py=a[k]['below'] * 100, below_js=b[k]['below'] * 100, equal_py=a[k]['equal'] * 100, equal_js=b[k]['equal'] * 100) for k in AGE_KEYS}),
            childcare=dict(value_py=c['value'], value_js=d['value'],
                           **{k: dict(below_py=c[k]['below'] * 100, below_js=d[k]['below'] * 100, equal_py=c[k]['equal'] * 100, equal_js=d[k]['equal'] * 100) for k in ['all'] + AGE_KEYS}))
    res['key_values_10min_age'] = kv


GRID_EXT = 1202.0   # 診断用に記録した距離の上限（verify_py.py / dump_js.js の GRID_MAX_M + EXT_MARGIN_M）


def show(res):
    print('%-40s %7s %7s %7s' % ('項目', '一致', '不一致', '境界差'))
    for k, v in res.items():
        if isinstance(v, dict) and 'match' in v:
            print('%-38s %7d %7d %7d' % (k, v['match'], v['mismatch'], v['near_boundary']))
    r = res[ITEMS['2']]
    print('2 距離の最大差 m', r['max_dist_diff_m'], '／ 上限+2m までの全施設の組', r['pairs_within_ext'])
    r = res[ITEMS['4']]
    print('4', {x: r[x] for x in ['py_points', 'js_points', 'common_points', 'same_order', 'mismatch_fields', 'ok_count_py', 'ok_count_js',
                                 'weight_sum_py', 'weight_sum_js', 'pop_sum', 'weight_sum_equal']}, 'only_py', len(r['only_py']), 'only_js', len(r['only_js']))
    r = res[ITEMS['5']]
    print('5 分数別', r['by_minute'], '／ 15分の集合が違う点', r['points_with_different_15min_set'],
          '／ 距離差が許容を超えた組', r['pairs_with_distance_diff_over_tol'], '／ 距離の最大差 m', r['max_dist_diff_m'])
    print('6 最大差 pt', res[ITEMS['6']]['max_diff_pt'])
    print('7 候補数の分布', res[ITEMS['7']]['candidate_count_distribution_js'])
    for name, v in res['key_values_10min'].items():
        print('10分', name, json.dumps(v, ensure_ascii=False))
    if ITEMS['8'] in res:
        r = res[ITEMS['8']]
        print('8 年代別', json.dumps(r['by_age'], ensure_ascii=False), '／ 対応しない点', r['unmatched_points'])
        r = res[ITEMS['8補足']]
        print('8補足 設定一致', r['setup_same'], '最大差', r['max_diff'], json.dumps(r['properties'], ensure_ascii=False))
        print('9 最大差 pt', res[ITEMS['9']]['max_diff_pt'])
        r = res[ITEMS['10']]
        print('10 最大差 pt', r['max_diff_pt'], '子育て施設数', r['n_facilities'])
        print('10補足 分数別の不一致', res[ITEMS['10補足']]['mismatch_by_minute'], '／ 格子点の最大施設数', res[ITEMS['10補足']]['max_count'])
        r = res[ITEMS['11']]
        print('11 最大差', r['max_diff'], '合計', r['sums'])
        for name, v in res['key_values_10min_age'].items():
            print('10分・年代別', name, json.dumps(v, ensure_ascii=False))
    if ITEMS['12'] in res:
        r = res[ITEMS['12']]
        print('12 町丁目', r['blocks'], '／ 名前の並び一致', r['names_same'], '／ 条件の一致', r['conditions_same'])
        for key, v in r['by_condition'].items():
            print('12 %-8s 不一致の町丁目 %d／中央値 最小 %s 最大 %s／n=0 の町丁目 %d %s／中央値が .5 の町丁目 %d（JS %d）／n の合計 %d'
                  % (key, v['mismatch_blocks'], v['median_min'], v['median_max'], len(v['n_zero']), v['n_zero'], len(v['median_half']),
                     v['median_half_js'], v['n_total']))
    if ITEMS['13'] in res:
        r = res[ITEMS['13設定']]
        print('13設定 t', r['t'], '／ 施設の直線部分の費用の最大差 s', r['facility_offset_max_diff_s'])
        r = res[ITEMS['13']]
        print('13 所要時間の最大差 s', r['max_time_diff_s'], '／ 上限+2秒までの全施設の組', r['pairs_within_ext'])
        for name, v in r['table'].items():
            print('13 %s 候補 %d／3分 py %d js %d／5分 py %d js %d' % (name, v['candidates'], v['3']['py'], v['3']['js'], v['5']['py'], v['5']['js']))
        r = res[ITEMS['13格子']]
        print('13格子 ok', r['ok_count'], '不一致', r['ok_mismatch'], '／ 分数別', r['by_minute'], '／ 所要時間の最大差 s', r['max_time_diff_s'],
              '／ 差が許容を超えた組', r['pairs_with_time_diff_over_tol'], '／ 届く施設数', r['summary'])


def selftest(py_path, js_path, workdir):
    """py.json を数か所わざと書き換えた写し（作業用ファイル）を作り、compare が不一致を検出できるか確かめる。確認後に写しを消す。"""
    py = json.load(open(py_path, encoding='utf-8'))
    js = json.load(open(js_path, encoding='utf-8'))
    base = compare(py, js)
    t = copy.deepcopy(py)
    names = [o['name'] for o in t['origins']]
    sl = t['grid']['meta']['step_lon']
    # 1: 東雲一丁目の候補ノードを1つ減らす／亀戸二丁目の d0 を 0.5 m ずらす
    o = t['origins'][names.index('東雲一丁目')]
    o['nodes'].pop()
    o['offsetM'].pop()
    t['origins'][0]['d0'] += 0.5
    # 2: 大島六丁目・10分の集合に施設を1件足す／亀戸二丁目・5分の施設の距離を 0.5 m ずらす
    o = t['origins'][names.index('大島六丁目')]
    extra = next(i for i in t['fac']['ids'] if i not in o['walk']['10'])
    o['walk']['10'].append(extra)
    o2 = t['origins'][0]
    fid = o2['walk']['5'][0]
    t['walk_ext'][o2['name']][str(fid)] += 0.5
    # 3: 北砂五丁目・5分の円の集合に施設を1件足す
    o = t['origins'][names.index('北砂五丁目')]
    o['circle']['5'].append(next(i for i in t['fac']['ids'] if i not in o['circle']['5']))
    # 4: 格子点の町丁目番号・ok・重みを書き換える／1点を1マスずらす
    t['grid']['block'][100] += 1
    t['grid']['ok'][200] = 1 - t['grid']['ok'][200]
    t['grid']['weight'][300] += 1.0
    t['grid']['lon'][400] += sl
    # 5: 格子点1つの10分の施設数を +1
    t['grid_counts']['10'][500] += 1
    # 6: 東雲一丁目・10分の人口基準の割合を +0.2 ポイント
    t['share']['東雲一丁目']['10']['p_below'] += 0.002
    # 7: 施設の候補ノードを足す／別の施設の直線距離を 0.5 m ずらす
    t['fac']['nodes'][50].append(999999)
    t['fac']['offsetM'][50].append(1.0)
    t['fac']['offsetM'][60][0] += 0.5
    # 8: 15歳未満の重みを1点 +1.0（点の差と合計の差の両方に出る）／65歳以上の重みを1点 +1e-6（許容 1e-9 を超える）
    t['age']['weights']['u15'][700] += 1.0
    t['age']['weights']['a65'][600] += 1e-6
    # 8補足: 合成テストの15歳未満の重みを1点 +1e-6
    t['age']['synthetic']['weights']['u15'][1000] += 1e-6
    # 9: 東雲一丁目・10分の75歳以上の「少ない」を +0.2 ポイント／大島六丁目・5分の届く施設数を +1
    t['age']['share']['東雲一丁目']['10']['a75']['below'] += 0.002
    t['age']['share']['大島六丁目']['5']['value'] += 1
    # 10: 東雲一丁目・10分の子育てだけの15歳未満の「同じ」を +0.2 ポイント／亀戸二丁目・15分の子育ての届く施設数を +1
    t['age']['childcare']['share']['東雲一丁目']['10']['u15']['equal'] += 0.002
    t['age']['childcare']['share']['亀戸二丁目']['15']['value'] += 1
    # 10補足: 子育てだけの格子点1つの10分の施設数を +1
    t['age']['childcare']['counts']['10'][800] += 1
    # 11: weightsFor(pop) の1点を +1e-6
    t['age']['pop_weights'][900] += 1e-6
    # 12: 町丁目の n を +1／中央値を +0.5／最小を別の値に／n=0 の町丁目（あれば）の NaN を数値に（条件ごとに別の町丁目）
    if 'block_stats' in t:
        cs = t['block_stats']['conditions']
        k0, k1, k2, k3 = 'all_5', 'all_10', 'all_15', next(k for k in cs if k.endswith('_10') and not k.startswith('all'))
        cs[k0]['n'][10] += 1
        cs[k1]['median'][20] += 0.5
        cs[k2]['min'][30] = (cs[k2]['min'][30] or 0) + 1
        cs[k3]['max'][40] = (cs[k3]['max'][40] or 0) + 1
        cs[k3]['median'][50] = None if cs[k3]['median'][50] is not None else 0.0
    # 13設定: t の合計を +1／施設1件の直線部分の費用を +0.02 秒
    # 13: 東雲一丁目・3分の集合に施設を1件足す／亀戸二丁目の施設1件の所要時間を +0.02 秒／豊洲五丁目の候補ノードを1つ減らす
    # 13格子: 格子点1つの ok を反転／別の格子点の5分の施設数を +1
    if 'car' in t:
        c = t['car']
        c['t_sum'] += 1
        fi = next(i for i, x in enumerate(c['fac']['offsetCost']) if x)
        c['fac']['offsetCost'][fi][0] += 0.02
        cn = [o['name'] for o in c['origins']]
        o = c['origins'][cn.index('東雲一丁目')]
        o['reach']['3'].append(next(i for i in c['fac']['ids'] if i not in o['reach']['3']))
        o = c['origins'][cn.index('亀戸二丁目')]
        k = next(iter(o['time_ext']))
        o['time_ext'][k] += 0.02
        o = c['origins'][cn.index('豊洲五丁目')]
        o['nodes'].pop()
        o['offsetCost'].pop()
        c['grid']['ok'][1500] = 1 - c['grid']['ok'][1500]
        c['grid']['counts']['5'][1600] += 1
    path = os.path.join(workdir, 'py_tampered_tmp.json')
    json.dump(t, open(path, 'w', encoding='utf-8'), ensure_ascii=False)
    try:
        tp = json.load(open(path, encoding='utf-8'))
        res = compare(tp, js)
    finally:
        os.remove(path)
    print('--- 自己テスト（py.json の写しを書き換えた結果。写しは削除済み）---')
    allok = True
    for k, name in ITEMS.items():
        b, a = base[name], res[name]
        det = a['mismatch'] > b['mismatch']
        allok &= det
        print('項目%s 書き換え前の不一致 %d -> 書き換え後 %d（境界差 %d）%s' % (k, b['mismatch'], a['mismatch'], a['near_boundary'], '検出' if det else '★検出できず'))
    # 許容内の差は不一致にしない確認: 重み +5e-10（許容 1e-9 以内）、割合 +0.0005 → +0.05 ポイント（許容 0.1 以内）
    t2 = copy.deepcopy(py)
    t2['age']['weights']['a15_64'][650] += 5e-10
    t2['age']['pop_weights'][950] += 5e-10
    t2['age']['share']['北砂五丁目']['5']['a65']['below'] += 0.0005
    t2['age']['childcare']['share']['北砂五丁目']['5']['a65']['below'] += 0.0005
    res2 = compare(t2, js)
    tol_ok = all(res2[name]['mismatch'] == base[name]['mismatch'] for name in ITEMS.values())
    print('許容内の差（重み +5e-10、割合 +0.05 ポイント）は不一致にしない:', '確認' if tol_ok else '★不一致に数えた')
    allok &= tol_ok
    # 境界差の分類が働くかの確認（双方とも書き換え）: 同じ距離 800.0003 m を、Python は届く・JS は届かないとした場合
    py2, js2 = copy.deepcopy(py), copy.deepcopy(js)
    n0 = py2['origins'][0]['name']
    fid = next(i for i in py2['fac']['ids'] if i not in py2['origins'][0]['walk']['10'] and i not in js2['origins'][0]['walk']['10'])
    py2['walk_ext'][n0][str(fid)] = 800.0003
    js2['walk_ext'][n0][str(fid)] = 800.0003
    py2['origins'][0]['walk']['10'] = sorted(py2['origins'][0]['walk']['10'] + [fid])
    r2 = compare(py2, js2)[ITEMS['2']]
    b2 = base[ITEMS['2']]
    cls = r2['near_boundary'] == b2['near_boundary'] + 1 and r2['mismatch'] == b2['mismatch']
    print('境界差の分類（上限 800 m に対し双方 800.0003 m で集合だけずれた場合）: 境界差 %d -> %d、不一致 %d -> %d %s'
          % (b2['near_boundary'], r2['near_boundary'], b2['mismatch'], r2['mismatch'], '正しく境界差に分類' if cls else '★分類できず'))
    allok &= cls
    # 12: NaN（null）どうしは一致、NaN と数値は不一致、0 と NaN も不一致
    nan_ok = same_value(None, None) and not same_value(None, 0) and not same_value(0, None) and same_value(2.5, 2.5) and not same_value(2.5, 2.0)
    # 13: 許容内の差（所要時間 +0.005 秒）は不一致にしない／上限 180 秒に対し双方 180.003 秒で集合だけずれたら境界差
    if 'car' in py:
        py3, js3 = copy.deepcopy(py), copy.deepcopy(js)
        o3 = py3['car']['origins'][0]
        for k in list(o3['time_ext'])[:5]:
            o3['time_ext'][k] += 0.005
        r3 = compare(py3, js)[ITEMS['13']]
        tol13 = r3['mismatch'] == base[ITEMS['13']]['mismatch']
        print('項目13 許容内の差（所要時間 +0.005 秒）は不一致にしない:', '確認' if tol13 else '★不一致に数えた')
        allok &= tol13
        po, jo = py3['car']['origins'][1], js3['car']['origins'][1]
        po['time_ext'] = dict(py['car']['origins'][1]['time_ext'])
        fid = next(i for i in py3['car']['fac']['ids'] if i not in po['reach']['3'] and i not in jo['reach']['3'])
        po['time_ext'][str(fid)] = 180.003
        jo['time_ext'][str(fid)] = 180.003
        po['reach']['3'] = sorted(po['reach']['3'] + [fid])
        py3['car']['origins'][0]['time_ext'] = dict(py['car']['origins'][0]['time_ext'])
        r4 = compare(py3, js3)[ITEMS['13']]
        b4 = base[ITEMS['13']]
        cls13 = r4['near_boundary'] == b4['near_boundary'] + 1 and r4['mismatch'] == b4['mismatch']
        print('項目13 境界差の分類（上限 180 秒に対し双方 180.003 秒で集合だけずれた場合）: 境界差 %d -> %d、不一致 %d -> %d %s'
              % (b4['near_boundary'], r4['near_boundary'], b4['mismatch'], r4['mismatch'], '正しく境界差に分類' if cls13 else '★分類できず'))
        allok &= cls13
    print('項目12 null どうしは一致・null と 0 は不一致:', '確認' if nan_ok else '★判定が違う')
    allok &= nan_ok
    print('自己テスト', '合格' if allok else '不合格')
    return 0 if allok else 1


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    PY = args[0] if len(args) > 0 else 'scripts/verify/out/py.json'
    JS = args[1] if len(args) > 1 else 'scripts/verify/out/js.json'
    OUT = args[2] if len(args) > 2 else 'scripts/verify/out/compare.json'
    if '--selftest' in sys.argv:
        sys.exit(selftest(PY, JS, os.path.dirname(OUT)))
    res = compare(json.load(open(PY, encoding='utf-8')), json.load(open(JS, encoding='utf-8')))
    json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    show(res)
