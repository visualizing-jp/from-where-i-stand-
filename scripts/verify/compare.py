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

ITEMS = {
    '1': '1 地点の候補ノードの集合と d0',
    '2': '2 歩いて届く施設の集合と歩く距離',
    '3': '3 直線距離の円の中の施設の集合',
    '4': '4 格子（点数・町丁目番号・ok・重み）',
    '5': '5 格子点ごとの届く施設数',
    '6': '6 より少ない・同じ格子点の割合',
    '7': '7 施設の候補ノードの集合',
}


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
    return res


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
