#!/usr/bin/env python3
"""国土数値情報の4つのデータから、神山町の施設 site/data/kamiyama/facilities.json を作る。

使い方（リポジトリのルートで実行。先に build_boundaries.py を実行しておく）:
    python3 -I scripts/kamiyama/build_facilities.py

入力（data-src/kamiyama/）:
    ksj_P05-22_36_GML.zip  市町村役場等及び公的集会施設（2022）  → 大区分「役場・集会施設」、小区分は施設分類（P05_002）
    ksj_P29-23_36_GML.zip  学校（2023）                          → 大区分「学校」、小区分は学校分類（P29_003）
    ksj_P04-20_36_GML.zip  医療機関（2020）                      → 大区分「医療」、小区分は医療機関分類（P04_001）
    ksj_P14-23_36_GML.zip  福祉施設（2023）                      → 大区分「福祉」、小区分は福祉施設の小分類（P14_007）。
                                                                   小分類が「－」（細分しない）のときは中分類（P14_006）の名前
    ksj_codelist/*.html    各データのコードリスト（コードを日本語の名前に直すのに使う）

出力の項目: id・name・cat・sub・lon・lat・addr（江東区と同じ）と src（P05・P29・P04・P14）。

処理の決まり:
  1. 行政区域コードが 36342 の施設を取り出す（P04 には行政区域コードがないので、所在地が「名西郡神山町」で
     始まるもの）。取り出した施設がすべて町の外形（ward.geojson）の中にあることを確かめる
  2. 名称の正規化：空白（全角・半角）の連続を全角空白1つにまとめる。P29 の名称の先頭の「名西郡神山町」は除く
     （国土数値情報の学校名の付け方。「名西郡神山町広野小学校」→「広野小学校」）
  3. 所在地：「神山町」から始まる形にそろえる（江東区の「江東区…」と同じ）。全角の数字は半角にする
  4. 同じ施設の重複をまとめる：比較用の名前（空白と、先頭の「神山町」「社会福祉法人」を除いたもの）が同じで、
     位置が MERGE_M 以内の組は同じ施設とみなし、1件にする。残す記録は、データの優先順
     P05 > P29 > P04 > P14 の先のもの（P14 は利用条件に未確認の点があるので最後）。
     - 小区分は、まとめた記録の分類を重複なく「／」でつなぐ（同じデータの中の重複＝同じ施設が複数の分類で
       載っているとき）。別のデータとの重複では、残す記録の分類を使う。ただし、P05 の「集会施設」（5）は
       「公民館以外の公的集会施設」という残りの区分なので、ほかのデータと重なるときは、そちらの大区分・小区分を使う
     - 名前が違う施設は、同じ建物（同じ住所・同じ位置）にあっても別の件として残す
  5. id は、src の順（P05, P29, P04, P14）→ 元データの並び順 の連番（1始まり）
出力後に読み直して検査し、まとめた組と、同じ位置にある別の施設の一覧を JSON で標準出力に出す。
"""
import html
import json
import os
import re
import sys
import unicodedata
import zipfile
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kmy_common as C  # noqa: E402

import shapely  # noqa: E402
from shapely.geometry import Point  # noqa: E402

MERGE_M = 100.0          # 同じ名前の施設を同じとみなす距離
SAME_SPOT_M = 30.0       # 報告用：この距離以内にある、名前の違う施設の組
ADDR_BLOCK_TOL_M = 50.0  # 住所の大字と位置の小地域が違っても、住所の大字の境界からこの距離以内なら許す（境界の精度）
SRC_ORDER = ['P05', 'P29', 'P04', 'P14']
CATS = {'P05': '役場・集会施設', 'P29': '学校', 'P04': '医療', 'P14': '福祉'}

ZIPS = {
    'P05': ('ksj_P05-22_36_GML.zip', 'P05-22_36.geojson'),
    'P29': ('ksj_P29-23_36_GML.zip', 'P29-23_36.geojson'),
    'P04': ('ksj_P04-20_36_GML.zip', 'P04-20_36.geojson'),
    'P14': ('ksj_P14-23_36_GML.zip', 'P14-23_36.geojson'),
}
CODELISTS = {
    'P05': 'PubOfficeCd.html',
    'P29': 'SchoolClassCd-v2_0.html',
    'P04': 'MedClassCd.html',
    'P14_major': 'welfareInstitution_welfareFacilityMajorClassificationCode.html',
    'P14_middle': 'welfareInstitution_welfareFacilityMiddleClassificationCode.html',
    'P14_minor': 'welfareInstitution_welfareFacilityMinorClassificationCode.html',
}
# P05 の施設分類は、コードリストの名前が長いので、画面用に短くする。
# 左がコードリストの名前（一致することを確かめる）、右が小区分に使う名前
P05_SHORT = {
    '1': ('本庁（市役所、区役所、町役場、村役場）', '役場'),
    '2': ('支所、出張所、連絡所', '支所・出張所'),
    '3': ('上記以外の行政サービス施設', 'その他の行政サービス施設'),
    '4': ('公立公民館', '公民館'),
    '5': ('集会施設', '集会施設'),
}
P05_GENERIC = '5'   # 「公立公民館以外の公的集会施設」（残りの区分）


def read_codelist(fname):
    """コードリストの HTML の表を {コード: 名前} にする（コードの列は数字だけの列）"""
    t = open(C.src('ksj_codelist/' + fname), encoding='utf-8').read()
    res = {}
    for row in re.findall(r'<tr.*?</tr>', t, flags=re.S):
        cells = [re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', c))).strip()
                 for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, flags=re.S)]
        codes = [i for i, c in enumerate(cells) if re.fullmatch(r'\d+', c)]
        if len(codes) != 1:
            continue
        i = codes[0]
        names = [c for j, c in enumerate(cells) if j != i and c]
        if not names:
            continue
        # 名前の列：コードの前にあればそれ（P05・P04 は「対象施設, コード, 備考」）、なければ後ろ
        name = cells[i - 1] if i > 0 and cells[i - 1] else cells[i + 1]
        if cells[i] in res:
            sys.exit(f'{fname}: コード {cells[i]} が重複')
        res[cells[i]] = name
    if not res:
        sys.exit(f'{fname}: コードを読み取れません')
    return res


def norm_space(s):
    s = s.strip().replace('　', ' ')
    s = re.sub(r' +', ' ', s)
    return s.replace(' ', '　')


def zen_digits(s):
    return ''.join(unicodedata.normalize('NFKC', ch) if ch in '０１２３４５６７８９－' else ch for ch in s)


def norm_addr(s):
    s = zen_digits(norm_space(s))
    for p in ('徳島県', '名西郡'):
        if s.startswith(p):
            s = s[len(p):]
    if not s.startswith('神山町'):
        s = '神山町' + s
    return s


def match_key(name):
    k = name.replace('　', '').replace(' ', '')
    for p in ('社会福祉法人', '神山町'):
        if k.startswith(p):
            k = k[len(p):]
    return k


def load(srcid):
    zname, member = ZIPS[srcid]
    C.check_sha256(zname)
    z = zipfile.ZipFile(C.src(zname))
    names = [n for n in z.namelist() if n.endswith('/' + member) or n == member]
    assert len(names) == 1, names
    d = json.loads(z.read(names[0]))
    crs = d['crs']['properties']['name']
    if not crs.endswith('6668'):
        sys.exit(f'{zname}: 測地系が JGD2011 でない: {crs}')
    return d['features']


def p14_sub(minor, cl):
    """P14 の小区分：小分類の名前。「－」（細分しない）は中分類、「その他」は中分類＋（その他）"""
    mi = cl['P14_minor'][minor]
    mid_code = minor[:4]
    mid = cl['P14_middle'][mid_code]
    major = cl['P14_major'][minor[:2]]
    if mi not in ('－', 'その他'):
        return mi
    base = mid if mid not in ('－', 'その他') else major + ('（その他）' if mid == 'その他' else '')
    return base if mi == '－' else base + '（その他）'


def main():
    cl = {k: read_codelist(v) for k, v in CODELISTS.items()}
    for code, (full, _) in P05_SHORT.items():
        if cl['P05'].get(code) != full:
            sys.exit(f'P05 のコードリストの {code} が想定と違う: {cl["P05"].get(code)}')
    ward = C.load_ward()
    blocks = C.load_blocks()

    recs = []      # 取り出した記録（元データの並び順）
    raw_p29 = []   # P29 の元の名称（報告用）
    for srcid in SRC_ORDER:
        n_all = 0
        for i, f in enumerate(load(srcid)):
            p = f['properties']
            n_all += 1
            lon, lat = f['geometry']['coordinates']
            if srcid == 'P05':
                if p['P05_001'] != C.CITY_CODE:
                    continue
                name, addr, code = p['P05_003'], p['P05_004'], p['P05_002']
                sub = P05_SHORT[code][1]
            elif srcid == 'P29':
                if p['P29_001'] != C.CITY_CODE:
                    continue
                name, addr, code = p['P29_004'], p['P29_005'], p['P29_003']
                raw_p29.append(name)
                if name.startswith('名西郡神山町'):
                    name = name[len('名西郡神山町'):]
                sub = cl['P29'][code]
            elif srcid == 'P04':
                if not p['P04_003'].startswith('名西郡神山町'):
                    continue
                name, addr, code = p['P04_002'], p['P04_003'], str(p['P04_001'])
                sub = cl['P04'][code]
            else:
                if p['P14_003'] != C.CITY_CODE:
                    continue
                assert p['P14_002'] == '名西郡神山町', p['P14_002']
                name, addr, code = p['P14_008'], p['P14_002'] + p['P14_004'], p['P14_007']
                assert code[:4] == p['P14_006'] and code[:2] == p['P14_005'], (code, p)
                sub = p14_sub(code, cl)
            recs.append({'src': srcid, 'idx': i, 'name': norm_space(name), 'cat': CATS[srcid], 'sub': sub,
                         'code': code, 'lon': lon, 'lat': lat, 'addr': norm_addr(addr)})
    n_in = Counter(r['src'] for r in recs)

    # 町の中にあるか（P04 は所在地で選んだので、念のため位置でも確かめる。ほかのデータでも位置で確かめる）
    errors = []
    addr_block_near = []
    for r in recs:
        if not ward.covers(Point(r['lon'], r['lat'])):
            errors.append(f'町の外: {r["src"]} {r["name"]}')
        blk = [b['name'] for b, g in blocks if g.covers(Point(r['lon'], r['lat']))]
        r['block'] = blk[0] if blk else None
        # 住所の大字と、位置の小地域の一致
        m = re.match(r'神山町(神領|上分|下分|阿野|鬼籠野)', r['addr'])
        r['addr_block'] = m.group(1) if m else None
        if r['addr_block'] and r['addr_block'] != r['block']:
            g = dict((b['name'], g) for b, g in blocks)[r['addr_block']]
            d = g.distance(Point(r['lon'], r['lat'])) * C.M_PER_DEG_LAT
            if d > ADDR_BLOCK_TOL_M:
                errors.append(f'住所の大字と位置の小地域が違う: {r["src"]} {r["name"]} 住所 {r["addr_block"]} 位置 {r["block"]}')
            addr_block_near.append((r['src'], r['name'], r['addr_block'], r['block'], round(d, 1)))
    # 町内の施設を取りこぼしていないか：町の外形の中にある、ほかの市町村コードの施設
    stray = []
    for srcid in SRC_ORDER:
        for f in load(srcid):
            p = f['properties']
            lon, lat = f['geometry']['coordinates']
            if ward.buffer(-0.0005).contains(Point(lon, lat)):   # 町境から約 50 m 内側
                key = {'P05': 'P05_001', 'P29': 'P29_001', 'P14': 'P14_003'}.get(srcid)
                code = p[key] if key else ('36342' if p['P04_003'].startswith('名西郡神山町') else p['P04_003'])
                if code != C.CITY_CODE:
                    stray.append((srcid, code, list(p.values())[:4]))
    if stray:
        errors.append(f'町の中にある、ほかの市町村の施設: {stray}')
    if errors:
        sys.exit('検査に失敗:\n' + '\n'.join(errors))

    # ---- 同じ施設の重複をまとめる（連結した組をまとめて1件に） ----
    n = len(recs)
    parent = list(range(n))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for i in range(n):
        for j in range(i + 1, n):
            a, b = recs[i], recs[j]
            if match_key(a['name']) == match_key(b['name']) and \
                    C.dist_m(a['lon'], a['lat'], b['lon'], b['lat']) <= MERGE_M:
                parent[find(i)] = find(j)
    groups = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)

    out_recs, merges = [], []
    for members in groups.values():
        members.sort(key=lambda i: (SRC_ORDER.index(recs[i]['src']), recs[i]['idx']))
        keep = dict(recs[members[0]])
        others = [recs[i] for i in members[1:]]
        note = None
        if others:
            same_src = [o for o in others if o['src'] == keep['src']]
            if same_src:
                # 並び：名称に含まれる分類 → 「その他」を含まない分類 → 元データの順
                subs = []
                for r in [keep] + same_src:
                    if r['sub'] not in subs:
                        subs.append(r['sub'])
                subs.sort(key=lambda t: (t not in keep['name'], 'その他' in t))
                keep['sub'] = '／'.join(subs)
            if keep['src'] == 'P05' and keep['code'] == P05_GENERIC:
                alt = [o for o in others if o['src'] != 'P05']
                if alt:
                    keep['cat'], keep['sub'] = alt[0]['cat'], alt[0]['sub']
                    note = f'P05 の分類「集会施設」は残りの区分なので、{alt[0]["src"]} の分類（{alt[0]["cat"]}・{alt[0]["sub"]}）を使った'
            merges.append({
                'kept': {k: keep[k] for k in ('src', 'name', 'cat', 'sub', 'addr')},
                'dropped': [{'src': o['src'], 'name': o['name'], 'sub': o['sub'], 'addr': o['addr'],
                             'dist_m': round(C.dist_m(keep['lon'], keep['lat'], o['lon'], o['lat']), 1)} for o in others],
                'note': note,
            })
        out_recs.append(keep)
    out_recs.sort(key=lambda r: (SRC_ORDER.index(r['src']), r['idx']))

    facilities = []
    for k, r in enumerate(out_recs, 1):
        facilities.append({'id': k, 'name': r['name'], 'cat': r['cat'], 'sub': r['sub'],
                           'lon': round(r['lon'], C.NDIGITS), 'lat': round(r['lat'], C.NDIGITS),
                           'addr': r['addr'], 'src': r['src']})
    path = C.out('facilities.json')
    C.write_json(path, facilities)

    # ---- 読み直して検査 ----
    fac = json.load(open(path, encoding='utf-8'))
    ids = [f['id'] for f in fac]
    assert ids == list(range(1, len(fac) + 1)), 'id が 1 からの連番でない'
    assert len(set(ids)) == len(ids), 'id が重複'
    keys = ['id', 'name', 'cat', 'sub', 'lon', 'lat', 'addr', 'src']
    for f in fac:
        assert list(f.keys()) == keys, f
        assert f['cat'] in CATS.values() and f['src'] in SRC_ORDER and f['sub'] and f['name'], f
        assert ward.covers(Point(f['lon'], f['lat'])), f'町の外: {f}'
    n_outside = sum(not ward.covers(Point(f['lon'], f['lat'])) for f in fac)
    pairs = Counter((match_key(f['name']), round(f['lon'], 4), round(f['lat'], 4)) for f in fac)
    assert max(pairs.values()) == 1, '同じ名前・同じ位置の施設が残っている'
    assert len(fac) + sum(len(m['dropped']) for m in merges) == len(recs)

    # 報告用：同じ位置（SAME_SPOT_M 以内）にある、名前の違う施設の組
    same_spot = []
    for i in range(len(fac)):
        for j in range(i + 1, len(fac)):
            a, b = fac[i], fac[j]
            d = C.dist_m(a['lon'], a['lat'], b['lon'], b['lat'])
            if d <= SAME_SPOT_M:
                same_spot.append([a['id'], a['name'], a['src'], b['id'], b['name'], b['src'], round(d, 1)])
    distinct_points = len({(f['lon'], f['lat']) for f in fac})
    loc_groups = shapely.points([(f['lon'] * C.M_PER_DEG_LON, f['lat'] * C.M_PER_DEG_LAT) for f in fac])
    clusters = shapely.get_num_geometries(shapely.unary_union(shapely.buffer(loc_groups, 10)))

    report = {
        'input_in_town': dict(n_in), 'input_total': len(recs),
        'output_total': len(fac), 'output_by_src': dict(Counter(f['src'] for f in fac)),
        'output_by_cat': dict(Counter(f['cat'] for f in fac)),
        'output_by_cat_sub': sorted(Counter((f['cat'], f['sub']) for f in fac).items()),
        'output_by_block': dict(Counter(r['block'] for r in out_recs)),
        'distinct_coordinates': distinct_points, 'clusters_within_20m': int(clusters),
        'outside_town': n_outside, 'duplicate_ids': len(ids) - len(set(ids)),
        'merges': merges, 'same_spot_different_name': same_spot,
        'addr_block_mismatch_near_border': addr_block_near,
        'renamed_P29': list(zip(raw_p29, [r['name'] for r in recs if r['src'] == 'P29'])),
        'bytes': os.path.getsize(path),
    }
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
