#!/usr/bin/env python3
"""国土数値情報の4つのデータから、神山町の施設 site/data/kamiyama/facilities.json を作る。

使い方（リポジトリのルートで実行。先に build_boundaries.py を実行しておく）:
    python3 -I scripts/kamiyama/build_facilities.py

入力（data-src/kamiyama/）:
    ksj_P05-22_36_GML.zip  市町村役場等及び公的集会施設（2022）
    ksj_P29-23_36_GML.zip  学校（2023）
    ksj_P04-20_36_GML.zip  医療機関（2020）
    ksj_P14-23_36_GML.zip  福祉施設（2023）
    ksj_codelist/*.html    各データのコードリスト（コードを日本語の名前に直すのに使う）
    exclusions.json        除外の一覧（行く場所でない施設。元データ・名前・住所・理由）

出力の項目: id・name・cat・sub・lon・lat・addr（江東区と同じ）と src（P05・P29・P04・P14）。

大区分（cat）は5つ（kmy_common.CATEGORIES の順）：
    役場・公民館・集会所＝P05。ただし地域包括支援センターは「介護・障害」
    学校＝P29、医療＝P04
    子ども＝P14 のうち、保育所・認可外保育施設・児童福祉サービス施設（児童クラブなど）
    介護・障害＝P14 のうちそれ以外
小区分（sub）は、複数の分類を「／」でつながず、最初の分類だけを、一般の人が一読でわかる名前（下の表）で出す。
「その他」「集会施設」のような残りの区分は、施設の実際の中身に合う名前に直す（名前ごとの表 GENERIC_BY_NAME）。
表にない分類・残りの区分の施設が出たら、スクリプトを止める（人が名前を決める）。

処理の決まり:
  1. 行政区域コードが 36342 の施設を取り出す（P04 には行政区域コードがないので、所在地が「名西郡神山町」で
     始まるもの）。取り出した施設がすべて町の外形（ward.geojson）の中にあることを確かめる
  2. 名称の正規化：空白（全角・半角）の連続を全角空白1つにまとめる。P29 の名称の先頭の「名西郡神山町」は除く
     （国土数値情報の学校名の付け方。「名西郡神山町広野小学校」→「広野小学校」）
  3. 所在地：「神山町」から始まる形にそろえる（江東区の「江東区…」と同じ）。全角の数字は半角にする
  4. 除外：exclusions.json の1項目ごとに、元データの記録（src・正規化した名前・正規化した住所が一致するもの）を
     ちょうど1件だけ探して外す。1件も当てはまらない・2件以上に当てはまる・同じ記録に2項目が当てはまるときは、
     止める（江東区の scripts/build_facilities.py の補正の一覧と同じ厳しさ。元データが更新されたときに気づける）。
     外すのは、重複をまとめる前の記録。まとめた施設の中の1つの分類だけが外れる場合と、1件まるごと外れる場合を、
     出力の exclusions に書く（まとめた結果のどの件に当たるか）
  5. 同じ施設の重複をまとめる：比較用の名前（空白と、先頭の「神山町」「社会福祉法人」を除いたもの）が同じで、
     位置が MERGE_M 以内の組は同じ施設とみなし、1件にする。残す記録は、データの優先順
     P05 > P29 > P04 > P14 の先のもの（P14 は利用条件に未確認の点があるので最後）。
     - 分類（大区分・小区分）は、同じデータの中の重複（同じ施設が複数の分類で載っているもの）では、
       名称に含まれる分類 → 「その他」を含まない分類 → 元データの順、で最初の分類を使う。
       別のデータとの重複では、残す記録の分類を使う。ただし、P05 の「集会施設」（5）は
       「公民館以外の公的集会施設」という残りの区分なので、ほかのデータと重なるときは、そちらの分類を使う
     - 名前が違う施設は、同じ建物（同じ住所・同じ位置）にあっても別の件として残す
  6. id は、src の順（P05, P29, P04, P14）→ 元データの並び順 の連番（1始まり）
出力後に読み直して検査し、まとめた組と、同じ位置にある別の施設の一覧を JSON で標準出力に出す。
"""
import html
import json
import math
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
SAME_PLACE_M = 100.0     # 報告用：この距離以内にまとまっている施設（つながっているものを1組にする）
ADDR_BLOCK_TOL_M = 50.0  # 住所の大字と位置の小地域が違っても、住所の大字の境界からこの距離以内なら許す（境界の精度）
SRC_ORDER = ['P05', 'P29', 'P04', 'P14']
EXCLUSIONS_FILE = 'exclusions.json'
EXCLUSION_KEYS = ['src', 'name', 'addr', 'reason']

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

# ---- 小区分の名前（一般の人が一読でわかる名前）。左がコードリストの名前（一致することを確かめる）----
# P05 の施設分類：コード → (コードリストの名前, 小区分)。None は、神山町のデータにないので名前を決めていない
P05_KINDS = {
    '1': ('本庁（市役所、区役所、町役場、村役場）', '役場'),
    '2': ('支所、出張所、連絡所', '支所・出張所'),
    '3': ('上記以外の行政サービス施設', None),
    '4': ('公立公民館', '公民館'),
    '5': ('集会施設', '集会所・センター'),
}
P05_GENERIC = '5'   # 「公立公民館以外の公的集会施設」（残りの区分）。体育館などもここに入る
# P29 の学校分類：コードリストの名前のまま（小学校・中学校・高等学校・高等専門学校など）
P29_PLAIN = {'小学校': '小学校', '中学校': '中学校', '高等学校': '高等学校', '高等専門学校': '高等専門学校'}
# P04 の医療機関分類：コードリストの名前 → 小区分（病院・診療所・歯科診療所）
P04_PLAIN = {'病院': '病院', '診療所': '診療所', '歯科診療所': '歯科診療所'}
# P14 の福祉施設：小分類コード → (p14_sub() の名前（一致することを確かめる）, 大区分, 小区分)。
# 「児童福祉サービス施設」は、神山町では児童クラブ（放課後に子どもを預かる場）にあたるので「子ども」に入れる。
P14_KINDS = {
    '050401': ('保育所', C.CAT_KIDS, '保育所'),
    '050600': ('認可外保育施設', C.CAT_KIDS, '認可外保育施設'),
    '991200': ('児童福祉サービス施設', C.CAT_KIDS, '児童クラブなど'),
    '991303': ('地域包括支援センター', C.CAT_CARE, '高齢者の相談窓口'),
    '020600': ('老人（在宅）介護支援センター', C.CAT_CARE, '高齢者の相談窓口'),
    '020500': ('老人短期入所施設', C.CAT_CARE, 'ショートステイ'),
    '020400': ('老人デイサービスセンター', C.CAT_CARE, 'デイサービス'),
    '020100': ('養護老人ホーム', C.CAT_CARE, '養護老人ホーム'),
    '991001': ('特別養護老人ホーム', C.CAT_CARE, '特別養護老人ホーム'),
    '991004': ('介護老人保健施設', C.CAT_CARE, '介護老人保健施設（老健）'),
    '030200': ('地域活動支援センター', C.CAT_CARE, '障害者の作業所'),
    # 次の2つは、いまのデータでは同じ施設の2番目以降の分類にだけ載っていて、小区分にならない（大区分の食い違いの検査に使う）
    '991100': ('障害者サービス施設', C.CAT_CARE, '障害者向けサービス'),
    '990900': ('地域福祉センター', C.CAT_CARE, '地域福祉センター'),
}
P14_GENERIC = '991007'   # 「その他の介護サービス施設」（残りの区分）。薬局・医院・グループホームなどが入っている
# 残りの区分（P05 の集会施設、P14 の「その他の介護サービス施設」）に入っている施設のうち、
# 実際の中身に合う名前をつけるもの：(src, 名前) → (大区分, 小区分)。
# P14 の残りの区分は、ここにない施設が出たらスクリプトを止める（P05 の集会施設は「集会所・センター」にする）
GENERIC_BY_NAME = {
    ('P05', '神山町民体育館'): (C.CAT_OFFICE, '体育館'),
    ('P14', 'グループホーム　あいの郷'): (C.CAT_CARE, 'グループホーム'),
}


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


def classify(r, cl):
    """記録の分類を (大区分, 小区分) にする。表にない分類・残りの区分の施設は、スクリプトを止める"""
    srcid, code = r['src'], r['code']
    if srcid == 'P05':
        if (srcid, r['name']) in GENERIC_BY_NAME:
            return GENERIC_BY_NAME[(srcid, r['name'])]
        full, plain = P05_KINDS[code]
        if plain is None:
            sys.exit(f'P05 の分類 {code}（{full}）の小区分の名前が決まっていません: {r["name"]}')
        return C.CAT_OFFICE, plain
    if srcid == 'P29':
        name = cl['P29'][code]
        if name not in P29_PLAIN:
            sys.exit(f'P29 の学校分類 {code}（{name}）の小区分の名前が決まっていません: {r["name"]}')
        return C.CAT_SCHOOL, P29_PLAIN[name]
    if srcid == 'P04':
        name = cl['P04'][code]
        if name not in P04_PLAIN:
            sys.exit(f'P04 の医療機関分類 {code}（{name}）の小区分の名前が決まっていません: {r["name"]}')
        return C.CAT_MEDICAL, P04_PLAIN[name]
    if code == P14_GENERIC:
        if (srcid, r['name']) not in GENERIC_BY_NAME:
            sys.exit(f'P14 の残りの区分（{P14_GENERIC} その他の介護サービス施設）に入っている施設の、実際の中身に合う名前が'
                     f'決まっていません: {r["name"]}（{r["addr"]}）。GENERIC_BY_NAME に足すか、exclusions.json で外してください')
        return GENERIC_BY_NAME[(srcid, r['name'])]
    if code not in P14_KINDS:
        sys.exit(f'P14 の分類 {code}（{r["raw_sub"]}）の大区分・小区分が決まっていません: {r["name"]}')
    expect, cat, plain = P14_KINDS[code]
    if r['raw_sub'] != expect:
        sys.exit(f'P14 のコードリストの {code} が想定と違う: {r["raw_sub"]}（想定 {expect}）')
    return cat, plain


def is_generic(r):
    """残りの区分（P05 の集会施設、P14 の「その他の介護サービス施設」）の記録か"""
    return (r['src'] == 'P05' and r['code'] == P05_GENERIC) or (r['src'] == 'P14' and r['code'] == P14_GENERIC)


def load_exclusions(recs):
    """除外の一覧（exclusions.json）を読み、元データの記録に当てる。
    戻り値: 外す記録の recs での番号 → 一覧の項目。
    一覧の項目が1件も当てはまらない・2件以上に当てはまる・同じ記録に2項目が当てはまるときは、止める。"""
    path = C.src(EXCLUSIONS_FILE)
    with open(path, encoding='utf-8') as fp:
        items = json.load(fp)
    if not isinstance(items, list) or not items:
        sys.exit(f'{path} は、1件以上の項目の配列でなければなりません')
    plan, errors = {}, []
    for n, e in enumerate(items, 1):
        if not isinstance(e, dict) or list(e.keys()) != EXCLUSION_KEYS or \
                not all(isinstance(e[k], str) and e[k].strip() for k in EXCLUSION_KEYS):
            errors.append(f'除外 {n} 件目：項目は {EXCLUSION_KEYS}（すべて空でない文字列）でなければなりません: {e}')
            continue
        if e['src'] not in SRC_ORDER:
            errors.append(f'除外 {n} 件目（{e["name"]}）：src {e["src"]!r} は {SRC_ORDER} のどれかでなければなりません')
            continue
        name, addr = norm_space(e['name']), norm_addr(e['addr'])
        hits = [i for i, r in enumerate(recs) if r['src'] == e['src'] and r['name'] == name and r['addr'] == addr]
        if len(hits) != 1:
            errors.append(f'除外 {n} 件目（{e["src"]} {e["name"]} {e["addr"]}）に当てはまる元データの記録が{len(hits)}件です'
                          '（元データが更新された可能性があります。当てはまる記録はちょうど1件のはずです）')
            continue
        if hits[0] in plan:
            errors.append(f'除外 {n} 件目（{e["name"]}）は、{plan[hits[0]]["name"]} と同じ記録に当てはまります')
            continue
        plan[hits[0]] = e
    if errors:
        for m in errors:
            print('除外エラー:', m, file=sys.stderr)
        sys.exit('除外の一覧を元データに当てられないため中断します')
    return plan


def group_by_name(recs):
    """名前（比較用）が同じで MERGE_M 以内の記録をつなぎ、連結した組（記録の番号の配列）の一覧にする"""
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
    return list(groups.values())


def main():
    cl = {k: read_codelist(v) for k, v in CODELISTS.items()}
    for code, (full, _) in P05_KINDS.items():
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
                sub = cl['P05'][code]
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
            recs.append({'src': srcid, 'idx': i, 'name': norm_space(name), 'raw_sub': sub,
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

    # ---- 除外：exclusions.json の項目を、元データの記録（重複をまとめる前）に当てて外す ----
    plan = load_exclusions(recs)
    # まとめた結果のどの件に当たるかを確かめるため、外す前の組を作っておく
    groups_all = group_by_name(recs)
    group_of = {i: g for g in groups_all for i in g}
    excl_report = []
    for i, e in plan.items():
        others = [j for j in group_of[i] if j != i]
        excl_report.append({
            'src': e['src'], 'name': e['name'], 'addr': e['addr'], 'reason': e['reason'],
            'raw_sub': recs[i]['raw_sub'],
            # 同じ施設としてまとまる別の記録（外す前）。なければ、1件まるごと外れる
            'merged_with': [{'src': recs[j]['src'], 'name': recs[j]['name'], 'sub': recs[j]['raw_sub']} for j in others],
            'removes_whole_facility': not others,
        })
    kept_recs = [r for i, r in enumerate(recs) if i not in plan]
    excluded_recs = [recs[i] for i in plan]

    # ---- 同じ施設の重複をまとめる（連結した組をまとめて1件に） ----
    recs_m = kept_recs
    out_recs, merges = [], []
    for members in group_by_name(recs_m):
        members.sort(key=lambda i: (SRC_ORDER.index(recs_m[i]['src']), recs_m[i]['idx']))
        keep = dict(recs_m[members[0]])
        others = [recs_m[i] for i in members[1:]]
        note = None
        class_rec = keep        # 分類（大区分・小区分）を決める記録
        if others:
            same_src = [o for o in others if o['src'] == keep['src']]
            if same_src:
                # 同じデータの中の重複：最初の分類を使う。並び：名称に含まれる分類 → 「その他」を含まない分類 → 元データの順
                cands = [keep] + same_src
                cands.sort(key=lambda r: (r['raw_sub'] not in keep['name'], 'その他' in r['raw_sub']))
                class_rec = cands[0]
                # 残りの区分（「その他」）は並びの最後で、最初の分類にならない。大区分の食い違いは、残りの区分以外で確かめる
                if len({classify(r, cl)[0] for r in cands if not is_generic(r)}) != 1:
                    sys.exit(f'同じ施設の複数の分類の大区分が食い違う: {keep["name"]}')
            if keep['src'] == 'P05' and keep['code'] == P05_GENERIC and keep['name'] not in {n for _, n in GENERIC_BY_NAME}:
                alt = [o for o in others if o['src'] != 'P05']
                if alt:
                    class_rec = alt[0]
                    note = f'P05 の分類「集会施設」は残りの区分なので、{alt[0]["src"]} の分類（{alt[0]["raw_sub"]}）を使った'
        keep['cat'], keep['sub'] = classify(class_rec, cl)
        if others:
            merges.append({
                'kept': {'src': keep['src'], 'name': keep['name'], 'cat': keep['cat'], 'sub': keep['sub'],
                         'addr': keep['addr']},
                'dropped': [{'src': o['src'], 'name': o['name'], 'sub': o['raw_sub'], 'addr': o['addr'],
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
        assert f['cat'] in C.CATEGORIES and f['src'] in SRC_ORDER and f['sub'] and f['name'], f
        assert '／' not in f['sub'], f   # 複数の分類をつながない
        assert ward.covers(Point(f['lon'], f['lat'])), f'町の外: {f}'
    n_outside = sum(not ward.covers(Point(f['lon'], f['lat'])) for f in fac)
    pairs = Counter((match_key(f['name']), round(f['lon'], 4), round(f['lat'], 4)) for f in fac)
    assert max(pairs.values()) == 1, '同じ名前・同じ位置の施設が残っている'
    assert len(fac) + sum(len(m['dropped']) for m in merges) == len(recs) - len(plan)
    assert len(recs) - len(plan) == len(kept_recs)
    # 大区分は5つで、どの施設もどれか1つに入る
    assert sorted(Counter(f['cat'] for f in fac)) == sorted(C.CATEGORIES), Counter(f['cat'] for f in fac)
    assert sum(Counter(f['cat'] for f in fac).values()) == len(fac)
    # 除外した施設が残っていない
    for e in plan.values():
        assert not [f for f in fac if f['src'] == e['src'] and f['name'] == norm_space(e['name']) and f['addr'] == norm_addr(e['addr'])], e

    # 報告用：同じ位置（SAME_SPOT_M 以内）にある、名前の違う施設の組
    same_spot = []
    for i in range(len(fac)):
        for j in range(i + 1, len(fac)):
            a, b = fac[i], fac[j]
            d = C.dist_m(a['lon'], a['lat'], b['lon'], b['lat'])
            if d <= SAME_SPOT_M:
                same_spot.append([a['id'], a['name'], a['src'], b['id'], b['name'], b['src'], round(d, 1)])
    # 報告用：SAME_PLACE_M 以内にまとまっている施設（距離でつながるものを1組にする）
    pts = [(f['lon'] * C.M_PER_DEG_LON, f['lat'] * C.M_PER_DEG_LAT) for f in fac]
    comp = list(range(len(fac)))

    def cfind(a):
        while comp[a] != a:
            comp[a] = comp[comp[a]]
            a = comp[a]
        return a

    for i in range(len(fac)):
        for j in range(i + 1, len(fac)):
            if math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]) <= SAME_PLACE_M:
                comp[cfind(i)] = cfind(j)
    by_comp = defaultdict(list)
    for i in range(len(fac)):
        by_comp[cfind(i)].append(i)
    place_groups = []
    for g in sorted(by_comp.values(), key=lambda g: g[0]):
        if len(g) < 2:
            continue
        diam = max(math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]) for i in g for j in g)
        place_groups.append({'size': len(g), 'max_dist_m': round(diam, 1), 'block': out_recs[g[0]]['block'],
                             'members': [[fac[i]['id'], fac[i]['name'], fac[i]['cat'], fac[i]['sub']] for i in g]})
    distinct_points = len({(f['lon'], f['lat']) for f in fac})
    loc_groups = shapely.points([(f['lon'] * C.M_PER_DEG_LON, f['lat'] * C.M_PER_DEG_LAT) for f in fac])
    clusters = shapely.get_num_geometries(shapely.unary_union(shapely.buffer(loc_groups, 10)))

    report = {
        'input_in_town': dict(n_in), 'input_total': len(recs),
        'output_total': len(fac), 'output_by_src': dict(Counter(f['src'] for f in fac)),
        'exclusions': excl_report,
        'output_by_cat': {c: sum(1 for f in fac if f['cat'] == c) for c in C.CATEGORIES},
        'output_by_cat_src': {c: dict(Counter(f['src'] for f in fac if f['cat'] == c)) for c in C.CATEGORIES},
        'output_by_cat_sub': {c: dict(Counter(f['sub'] for f in fac if f['cat'] == c)) for c in C.CATEGORIES},
        'places_within_100m': {'groups': len(place_groups), 'facilities_in_groups': sum(g['size'] for g in place_groups),
                               'places_total': len(by_comp), 'list': place_groups},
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
