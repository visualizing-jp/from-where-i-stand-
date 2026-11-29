"""画面仕様 v0.2 のうち「町丁目の比較」（notes/ui-spec.md の同名の節。切り替えは俯瞰・主観の2択で、町丁目の比較への入口は上段の右端の小さなボタン）の確認。site/ を http://127.0.0.1:8765/ で配信している前提。

  cd site && python3 -I -m http.server 8765
  python3 -I scripts/check_blocks.py

考え方：期待値は画面の実装からは取らない。同じページの中で
  KotoWalk.countReach(KotoApp.walk.gridReach, KotoApp.getFacilityMask(), 分数 × 80)
の結果と KotoApp.walk.grid.block、KotoApp.walk.gridReach.ok を取り出し（notes/data-contract.md の blockStats の項の入力そのもの）、
Python 側で、町丁目ごとの n・最小・中央値・最大、順位（同じ中央値は同じ順位。自分より中央値が大きい町丁目の数 + 1）、
5段階の区切り（1段目は中央値が 1 未満、残りの4段は 1 から中央値の最大値までを4等分。最大値が 5 未満のときは 1 件刻み）、見出しの数字と文を計算し、画面と照合する。
  - 一覧の 155 行：順位・町丁目名・値（「12（3〜20）」「計算できません」）、並び（多い順・少ない順。同じ値は blocks.geojson の順。n = 0 は末尾）、横棒の長さ
  - 見出し：リード、「最小の中央値〜最大の中央値」、単位、「人が住む N 町丁目のうち、中央値が 1 未満は M」（数えるのは中央値が 1 未満の町丁目。0.5 も入る）
  - 凡例（#blocks-legend）の表記（1段目は「1 未満」、最後の段の上端は見出しの数字の上端と同じ値）と色、地図の町丁目の塗りの段階（凡例の色と一致、段階が上がるほど濃い緑、n = 0 は灰色）
  - 色の濃さ：1段目は濃い緑の縁取り（画面上で 1.5px 以上、白に対して 7 以上のコントラスト比）で、隣の面の白い縁に隠れない描画順。
    2〜5段目は、白に対して 1.5 以上、隣り合う段どうしで 1.3 以上のコントラスト比（WCAG の相対輝度から計算）。スクリーンショットの画素でも、
    中央値が 1 未満の町丁目（有明三丁目・四丁目、青海二丁目）の縁取りの画素が、白い背景の上に見えていること
  - 凡例の置き場所：幅 800px 以上は地図の左下に重ねる。幅 800px 未満（799px で確認）は、地図に重ねず、地図の下（出典の上）に横に並べる。画面の幅を変えたときも入れ替わる
  - 地図の町丁目にカーソルを重ねても、一覧はスクロールしない（行の強調だけ）
  - 大区分が1つもないとき：見出しは案内の文、地図の町丁目はすべて灰色、凡例は出さない
  - 入口と切り替え（check_entry）：切り替え（.switch）は「俯瞰視点」「主観視点」の2択で、「町丁目の比較」（#btn-blocks）はその外、上段の右端。
    切り替えより一段小さく（16px、高さが低い）、枠線だけ（1px、地は透明）で、切り替えとは別のものに見える。表示中は aria-pressed="true"（切り替えの2つは false）。
    押すと入り、もう一度押す（3 キーも同じ）と入る前の視点（俯瞰・主観）に戻る。切り替えのどちらかを押すと、その視点へ移る。
    幅 800px 以上は切り替えと同じ行の右端、幅 800px 未満（799px で確認）は切り替えの次の行（問いの行の前）。上段は1行（390px は崩れのない折り返し）。
  - 行を Enter で選んで主観視点へ移ったとき、フォーカスは「主観視点」ボタン。行の aria-label
  - 一覧の上の注記：1280×720（1600×900 でも）で3行以内、一覧が6行以上見える
  - 絞り込みの件数（区全体）、読み方の添え書き、並びのボタン
  - KotoApp.blockStats() の返す配列が、Python 側の計算と一致すること（実装の返す値を、独立の計算と突き合わせる）
条件：分数 5・10・15 × 絞り込み（全大区分／「子育て」だけ／大区分なし）× 並び（多い順・少ない順）、画面 1600×900・1280×720・390×844。
そのほか：キーボード（1 2 3、3 は町丁目の比較の中でもう一度押すと戻る。行の Enter）、行・地図の町丁目のクリックで主観視点へ移ること、ホバーの強調とツールチップ、
主観視点で東雲一丁目を選んでから入ると「いまの地点」の行が見える位置にあること、文字の大きさ、コンソールにエラーが出ないこと、
俯瞰視点・主観視点へ戻ったときに操作の帯と凡例が残らないこと、計算中の表示。
スクリーンショットは notes/shots7/check-*.png に保存する。
"""
import io
import json
import math
import os
import re
import sys
from playwright.sync_api import sync_playwright
from PIL import Image
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/"
BASE = "http://127.0.0.1:8765/"
SHOTS = ROOT + "notes/shots7/"
os.makedirs(SHOTS, exist_ok=True)
issues = []
checks = []


def ok(name, cond, detail=""):
    checks.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(detail)[:600]) if detail != "" else ""))


# ---------------------------------------------------------------- 仕様の文言（notes/ui-spec.md「町丁目の比較」の節）

Q_WHO = "行政の問い"
Q_TEXT = "どの町が届きにくいか"
BTN_LABEL = "町丁目の比較"
NO_CAT_MSG = "大区分を1つ以上選ぶと、比較を表示します"
WAIT_MSG = "区内全体を計算中"
NO_CALC = "計算できません"
CURRENT_BADGE = "いまの地点"
LIST_HEAD = "町丁目の一覧"
SORT_LABELS = {"desc": "多い順", "asc": "少ない順"}
READING_NOTE = ("棒は町内の地点の中央値、線は最小〜最大。区外の施設は数えず、区境の町は少なめです。"
                "行を選ぶと町の代表点の主観視点へ（数は中央値と異なります）")
LOW_LABEL = "1 未満"
ROW_ARIA_TAIL = "。選ぶと主観視点に移ります"
NAMED_LOW = ["有明三丁目", "有明四丁目", "青海二丁目"]       # 中央値が 1 未満の町丁目（地図の南側。10分・全大区分）
NOPOP_LEGEND = "人口 0（順位なし）"
FILTER_NOTE = "区全体の件数"
SPEED = 80
CATS_SPEC = {"all": None, "kosodate": ["子育て"], "none": []}
CAT_LABEL = {"all": "全大区分", "kosodate": "子育てだけ", "none": "大区分なし"}


# ---------------------------------------------------------------- 独立の計算（アプリとは別の書き方）

with open(ROOT + "site/data/blocks.geojson", encoding="utf-8") as _fp:
    GEO = json.load(_fp)["features"]
BLOCKS = [f["properties"] for f in GEO]
NB = len(BLOCKS)
KEY_INDEX = {b["key"]: i for i, b in enumerate(BLOCKS)}
NAME_INDEX = {b["name"]: i for i, b in enumerate(BLOCKS)}
with open(ROOT + "site/data/facilities.json", encoding="utf-8") as _fp:
    FAC = json.load(_fp)
CAT_TOTAL = {}
for _f in FAC:
    CAT_TOTAL[_f["cat"]] = CAT_TOTAL.get(_f["cat"], 0) + 1


def fnum(v):
    """中央値の書き方：整数は整数、.5 は小数第1位まで（「12.5」）"""
    return str(int(v)) if float(v).is_integer() else "%.1f" % v


def compute_stats(counts, block, okv, nb=NB):
    per = [[] for _ in range(nb)]
    for c, b, o in zip(counts, block, okv):
        if o:
            per[b].append(c)
    out = []
    for v in per:
        n = len(v)
        if n == 0:
            out.append({"n": 0, "min": None, "median": None, "max": None})
            continue
        s = sorted(v)
        med = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
        out.append({"n": n, "min": s[0], "median": med, "max": s[-1]})
    return out


def derive(stats):
    """人が住む町丁目（人口 1 以上で n > 0）の順位・並び・見出しの数字。人口 0 の町丁目と、人口 1 以上で n = 0 の町丁目は順位の対象外"""
    popd = [i for i, s in enumerate(stats) if BLOCKS[i]["pop"] >= 1 and s["n"] > 0]
    nopop = [i for i in range(NB) if BLOCKS[i]["pop"] < 1]
    na = [i for i, s in enumerate(stats) if BLOCKS[i]["pop"] >= 1 and s["n"] == 0]
    med = {i: stats[i]["median"] for i in popd}
    rank = {i: 1 + sum(1 for j in popd if med[j] > med[i]) for i in popd}     # 同じ中央値は同じ順位で、次の順位は飛ばす（1, 2, 2, 4）
    desc = sorted(popd, key=lambda i: (-med[i], i)) + nopop + na
    asc = sorted(popd, key=lambda i: (med[i], i)) + nopop + na
    mx = max(med.values()) if popd else 0
    mn = min(med.values()) if popd else 0
    under1 = sum(1 for i in popd if med[i] < 1)       # 中央値が 1 未満（0 と 0.5）
    zero = sum(1 for i in popd if med[i] == 0)
    allmax = max([s["max"] for s in stats if s["n"] > 0] or [0])      # 横棒の横軸の長さ：全町丁目（人口 0 も含む）の「最大」の最大値
    return {"valid": popd, "nopop": nopop, "na": na, "inval": na, "rank": rank, "desc": desc, "asc": asc,
            "maxMed": mx, "minMed": mn, "under1": under1, "zero": zero, "npop": len(popd), "axisMax": allmax}


def level_real(v, mx):
    """段階（0〜4）。1段目は中央値が 1 未満（0 と 0.5）。残りの4段は、1 から人が住む町丁目の中央値の最大値 mx までを4等分（mx が 5 未満のときは 1 件刻み）"""
    if v < 1:
        return 0
    if mx < 5:
        return min(4, int(math.floor(v + 1e-9)))
    w = (mx - 1) / 4.0
    return min(4, 1 + int(math.floor((v - 1) / w + 1e-9)))


def level_spec(v, mx):
    """仕様：「凡例の範囲は整数で書くので、中央値が小数（.5）の町丁目は、整数部（切り捨て）でどの段に入るかを決めます（13.5 は「1〜13」の段です）」"""
    return level_real(math.floor(v + 1e-9), mx)


def legend_ranges(mx):
    """凡例の範囲（整数の中央値 0..floor(mx) を段階に割り当てる）。段階 0 から、ある分の段だけ"""
    cls = {}
    for v in range(0, int(math.floor(mx + 1e-9)) + 1):
        c = level_real(v, mx)
        lo, hi = cls.get(c, (v, v))
        cls[c] = (min(lo, v), max(hi, v))
    return [cls[k] for k in sorted(cls)]


def point_in_polygon(lon, lat, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def block_containing(lon, lat):
    for i, f in enumerate(GEO):
        g = f["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in polys:
            if point_in_polygon(lon, lat, poly[0]) and not any(point_in_polygon(lon, lat, h) for h in poly[1:]):
                return i
    return None


def legend_labels(mx):
    """凡例の表記：1段目は「1 未満」、残りは「下端〜上端」（下端と上端が同じなら1つ）。最後の段の上端は、見出しの数字の上端（mx）と同じ値"""
    rng = legend_ranges(mx)
    out = []
    for k, (lo, hi) in enumerate(rng):
        if k == 0:
            out.append(LOW_LABEL)
            continue
        hi_t = fnum(mx) if k == len(rng) - 1 else str(hi)
        out.append(str(lo) if str(lo) == hi_t else "%d〜%s" % (lo, hi_t))
    return out


def rel_lum(c):
    def f(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def contrast(a, b):
    la, lb = rel_lum(a), rel_lum(b)
    if la < lb:
        la, lb = lb, la
    return (la + 0.05) / (lb + 0.05)


WHITE = [255, 255, 255]


def rgb(s):
    m = re.findall(r"[\d.]+", s or "")
    return [float(x) for x in m[:3]]


def lum(c):
    return (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255


def squash(t):
    return re.sub(r"\s+", "", t or "")


def collapse(t):
    return re.sub(r"\s+", " ", t or "").strip()


# ---------------------------------------------------------------- ページ内で実行する JS

# 期待値の入力：countReach の結果、grid.block、gridReach.ok（notes/data-contract.md の blockStats の項の入力そのもの）
REFB = """() => {
  const w = KotoApp.walk, m = KotoApp.state.minutes;
  const mask = KotoApp.getFacilityMask();
  const counts = KotoWalk.countReach(w.gridReach, mask, m * 80);
  let ms = 0; mask.forEach((v) => { ms += v; });
  const conv = (a) => a ? Array.from(a, (v) => Number.isNaN(v) ? null : v) : null;
  let api;
  if (typeof KotoApp.blockStats !== 'function') api = undefined;
  else { const r = KotoApp.blockStats(); api = r ? { n: conv(r.n), min: conv(r.min), median: conv(r.median), max: conv(r.max) } : null; }
  return { minutes: m, maskSum: ms, counts: Array.from(counts), block: Array.from(w.grid.block), ok: Array.from(w.gridReach.ok),
           nb: KotoApp.data.blocks.features.length, api, cats: [...KotoApp.state.cats], sort: KotoApp.state.blockSort };
}"""

READB = """() => {
  const q = (s) => document.querySelector(s);
  const qa = (s) => [...document.querySelectorAll(s)];
  const norm = (t) => (t || '').replace(/\\s+/g, ' ').trim();
  const vis = (e) => {
    if (!e) return false;
    for (let x = e; x && x !== document.documentElement; x = x.parentElement) {
      if (x.hidden) return false;
      const cs = getComputedStyle(x);
      if (cs.display === 'none' || cs.visibility === 'hidden') return false;
    }
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const R = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, t: b.top, r: b.right, b: b.bottom, w: b.width, h: b.height }; };
  const minFs = (e) => {
    let m = Infinity;
    const walk = (n) => {
      if (n.nodeType === 3) { if (n.textContent.trim()) m = Math.min(m, parseFloat(getComputedStyle(n.parentElement).fontSize)); }
      else if (n.nodeType === 1) { if (n.namespaceURI !== 'http://www.w3.org/2000/svg' && !vis(n)) return; n.childNodes.forEach(walk); }
    };
    walk(e);
    return m === Infinity ? null : m;
  };
  const sw = {};
  qa('.switch button').forEach((b) => { sw[b.dataset.view] = { pressed: b.getAttribute('aria-pressed'), text: norm(b.textContent), kbd: b.querySelector('kbd') ? norm(b.querySelector('kbd').textContent) : null, id: b.id }; });
  const auxB = q('#btn-blocks');
  const aux = auxB ? { id: auxB.id, dataView: auxB.dataset.view, pressed: auxB.getAttribute('aria-pressed'), text: norm(auxB.textContent), kbd: auxB.querySelector('kbd') ? norm(auxB.querySelector('kbd').textContent) : null, inSwitch: !!auxB.closest('.switch') } : null;
  const list = q('#blocks-list');
  const rows = qa('#blocks-list button.block-row').filter(vis).map((b) => ({
    key: b.dataset.key, text: norm(b.textContent), fs: minFs(b), aria: b.getAttribute('aria-label'),
    cur: b.classList.contains('is-current') || (b.closest('li') && b.closest('li').classList.contains('is-current')),
    liCount: b.closest('li') ? 1 : 0
  }));
  const order = qa('#blocks-ul > li').filter(vis).map((li) => li.classList.contains('block-group') ? { group: norm(li.textContent) } : { key: li.querySelector('button.block-row') ? li.querySelector('button.block-row').dataset.key : null });
  const bar = q('#subj-bar');
  const lg = q('#blocks-legend');
  const lgItems = lg ? [...lg.querySelectorAll('li')].map((li) => {
    // 色見本：自分か子孫のうち、背景色が透明でない要素、または svg の塗り
    let color = null;
    for (const e of [li, ...li.querySelectorAll('*')]) {
      if (e.namespaceURI === 'http://www.w3.org/2000/svg') { const f = getComputedStyle(e).fill; if (f && f !== 'none' && f !== 'rgba(0, 0, 0, 0)') { color = f; break; } }
      const bg = getComputedStyle(e).backgroundColor;
      if (bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent' && e !== li) { color = bg; break; }
    }
    if (!color) { const bg = getComputedStyle(li).backgroundColor; if (bg !== 'rgba(0, 0, 0, 0)') color = bg; }
    const swEl = li.querySelector('.bl-sw');
    const swcs = swEl ? getComputedStyle(swEl) : null;
    return { text: norm(li.textContent), color, fs: minFs(li), rect: R(li), bw: swcs ? parseFloat(swcs.borderTopWidth) : null, bc: swcs ? swcs.borderTopColor : null, cls: [li, ...li.querySelectorAll('*')].map((e) => (e.getAttribute('class') || '')).join(' ') };
  }) : [];
  const fills = qa('#layer-blocks path').map((p, dom) => { const cs = getComputedStyle(p); return { key: p.__data__.properties.key, fill: cs.fill, cls: p.getAttribute('class'), dom, stroke: cs.stroke, sw: parseFloat(cs.strokeWidth), ve: cs.vectorEffect }; });
  const mapEl = q('#map');
  const drawn = (sel) => qa(sel).filter((e) => { for (let x = e; x && x.id !== 'map-svg'; x = x.parentElement) { const cs = getComputedStyle(x); if (cs.display === 'none' || cs.visibility === 'hidden' || x.getAttribute('display') === 'none' || cs.opacity === '0') return false; } return true; }).length;
  const marker = q('#layer-marker');
  const markerVisible = marker ? (() => { for (let x = marker; x && x.id !== 'map-svg'; x = x.parentElement) { const cs = getComputedStyle(x); if (cs.display === 'none' || cs.visibility === 'hidden' || x.getAttribute('display') === 'none') return false; } return !!marker.querySelector('.marker-ring') && getComputedStyle(marker.querySelector('.marker-ring')).display !== 'none' && marker.getBoundingClientRect().width > 0; })() : false;
  const ml = q('.marker-label');
  const t = KotoApp.getTransform();
  const sortBtn = (id) => { const b = q('#' + id); return b ? { pressed: b.getAttribute('aria-pressed'), text: norm(b.textContent), fs: parseFloat(getComputedStyle(b).fontSize) } : null; };
  const note = list ? [...list.querySelectorAll('*')].filter((e) => !e.querySelector('*') && norm(e.textContent).replace(/\\s/g, '').startsWith('棒は町内'))[0] : null;
  const head = list ? [...list.querySelectorAll('h1,h2,h3,h4')].filter((h) => norm(h.textContent) === '町丁目の一覧')[0] : null;
  const firstRow = q('#blocks-list button.block-row');
  const msgEl = q('#blocks-msg');
  const listMsg = vis(msgEl) ? norm(msgEl.textContent) : null;
  return {
    view: KotoApp.state.view, blockSort: KotoApp.state.blockSort, minutes: KotoApp.state.minutes, point: KotoApp.state.point,
    bodyView: document.body.dataset.view, sw, aux,
    whoText: norm(q('#question-who').textContent), qText: norm(q('#question-text').textContent), whoFs: parseFloat(getComputedStyle(q('#question-who')).fontSize), qFs: parseFloat(getComputedStyle(q('#question-text')).fontSize),
    lead: vis(q('#headline-lead')) ? norm(q('#headline-lead').textContent) : null, leadFs: parseFloat(getComputedStyle(q('#headline-lead')).fontSize),
    num: vis(q('#headline-num')) ? norm(q('#headline-num').textContent) : null,
    unit: q('#headline-figure .unit') ? norm(q('#headline-figure .unit').textContent) : null,
    sub: vis(q('#headline-sub')) ? norm(q('#headline-sub').textContent) : null,
    figure: vis(q('#headline-figure')) ? norm(q('#headline-figure').textContent) : null,
    barVisible: vis(bar), barText: bar ? norm(bar.innerText) : null,
    presetsVisible: vis(q('#subj-presets')) && qa('#subj-presets button').some(vis),
    ddVisible: vis(q('#subj-block')), ddValue: q('#subj-block') ? q('#subj-block').value : null,
    hintVisible: qa('#subj-bar .bar-hint').some((e) => vis(e) && norm(e.textContent).includes('地図をクリックしても選べます')),
    minuteBtns: qa('#subj-minute-btns button').map((b) => ({ t: norm(b.textContent), pressed: b.getAttribute('aria-pressed'), vis: vis(b), fs: parseFloat(getComputedStyle(b).fontSize) })),
    barRect: bar && vis(bar) ? R(bar) : null, mapRect: R(mapEl),
    listVisible: vis(list), listHead: head ? norm(head.textContent) : null, listText: listMsg,
    sortDesc: sortBtn('blocks-sort-desc'), sortAsc: sortBtn('blocks-sort-asc'),
    noteText: note ? norm(note.textContent) : null, noteFs: note ? parseFloat(getComputedStyle(note).fontSize) : null, noteRect: note && vis(note) ? R(note) : null,
    headRect: head && vis(head) ? R(head) : null, firstRowRect: firstRow && vis(firstRow) ? R(firstRow) : null,
    waitVisible: vis(msgEl) && norm(msgEl.textContent).includes('区内全体を計算中'),
    rows, order,
    legendInMap: lg ? !!lg.closest('#map') : null, sourceRect: R(q('#source')),
    headMsg: vis(q('#headline-msg')) ? norm(q('#headline-msg').textContent) : null,
    noteLH: note ? parseFloat(getComputedStyle(note).lineHeight) : null,
    activeId: document.activeElement ? document.activeElement.id : null,
    ulScroll: q('#blocks-ul') ? q('#blocks-ul').scrollTop : null, scrollY: window.scrollY,
    hoverRowKey: (q('#blocks-ul .block-row.is-hover') || {dataset: {}}).dataset.key || null,
    legendVisible: vis(lg), legendText: lg ? norm(lg.textContent) : null, legendItems: lgItems, legendRect: lg && vis(lg) ? R(lg) : null, legendFs: lg && vis(lg) ? minFs(lg) : null,
    fills,
    facDrawn: drawn('#layer-facilities circle'), circleDrawn: drawn('#layer-subjective *'), roadDrawn: drawn('#layer-roads path'),
    markerVisible, markerLabel: ml ? norm(ml.textContent) : null,
    transform: { k: t.k, x: t.x, y: t.y },
    filterNote: norm(q('#filter-note').textContent), filterVisible: vis(q('#sec-filter')),
    cats: qa('#filter-list button.cat').map((b) => ({ cat: b.dataset.cat, count: +(b.querySelector('.count') ? b.querySelector('.count').textContent.replace(/,/g, '') : NaN), pressed: b.getAttribute('aria-pressed'), cls: b.className, fs: parseFloat(getComputedStyle(b).fontSize) })),
    tracks: qa('#filter-list .track').filter(vis).length,
    allBtnMin: Math.min(...qa('button').filter(vis).map((b) => parseFloat(getComputedStyle(b).fontSize))),
    tooltipVisible: vis(q('#tooltip')), tooltipText: vis(q('#tooltip')) ? norm(q('#tooltip').textContent) : null,
    tooltipFs: parseFloat(getComputedStyle(q('#tooltip')).fontSize),
    docOverflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth
  };
}"""

# 一覧の枠（スクロールの入れ物）と、行の見え方
LISTBOX = """() => {
  const first = document.querySelector('#blocks-list button.block-row');
  const panel = document.getElementById('panel');
  const out = { panel: { sh: panel.scrollHeight, ch: panel.clientHeight, oy: getComputedStyle(panel).overflowY, st: panel.scrollTop },
                doc: { sh: document.documentElement.scrollHeight, ih: window.innerHeight, sy: window.scrollY } };
  if (!first) return out;
  let box = null;
  for (let x = first.parentElement; x && x !== document.body; x = x.parentElement) {
    const oy = getComputedStyle(x).overflowY;
    if ((oy === 'auto' || oy === 'scroll') && x !== panel) { box = x; break; }
  }
  out.box = box ? { id: box.id || box.className, sh: box.scrollHeight, ch: box.clientHeight, oy: getComputedStyle(box).overflowY, st: box.scrollTop } : null;
  const rows = [...document.querySelectorAll('#blocks-list button.block-row')];
  const rb = box ? box.getBoundingClientRect() : panel.getBoundingClientRect();
  out.fullyVisible = rows.filter((r) => { const b = r.getBoundingClientRect(); return b.top >= rb.top - 0.5 && b.bottom <= rb.bottom + 0.5; }).length;
  out.rowH = first.getBoundingClientRect().height;
  return out;
}"""

# 現在の行が、スクロールの入れ物すべて（と画面）の中で見えているか
CURVIS = """() => {
  const cur = document.querySelector('#blocks-list .is-current');
  if (!cur) return null;
  const btn = cur.matches('button.block-row') ? cur : (cur.querySelector('button.block-row') || cur);
  const r = btn.getBoundingClientRect();
  const boxes = [];
  for (let x = btn.parentElement; x && x !== document.documentElement; x = x.parentElement) {
    const cs = getComputedStyle(x);
    if (['auto', 'scroll', 'hidden'].includes(cs.overflowY) && x.scrollHeight > x.clientHeight + 1) boxes.push(x);
  }
  const inBoxes = boxes.every((x) => { const b = x.getBoundingClientRect(); return r.top >= b.top - 0.5 && r.bottom <= b.bottom + 0.5; });
  return { key: btn.dataset.key, text: btn.textContent.trim().replace(/\\s+/g, ' '), inBoxes, nBoxes: boxes.length, inViewport: r.top >= -0.5 && r.bottom <= window.innerHeight + 0.5,
           top: r.top, bottom: r.bottom, boxes: boxes.map((x) => x.id || x.className),
           count: document.querySelectorAll('#blocks-list .is-current').length };
}"""

# 町丁目の画面上の点（その町丁目の格子点のうち、実際にその町丁目の面が当たる点）
SCREENPT = """(key) => {
  const feats = KotoApp.data.blocks.features;
  const bi = feats.findIndex((f) => f.properties.key === key);
  const g = KotoApp.walk.grid, P = KotoApp.getProjection(), t = KotoApp.getTransform();
  const sb = document.getElementById('map-svg').getBoundingClientRect();
  const pts = [];
  for (let i = 0; i < g.block.length; i++) if (g.block[i] === bi) pts.push([g.lon[i], g.lat[i]]);
  pts.push([feats[bi].properties.cx, feats[bi].properties.cy]);
  const scr = pts.map((p) => { const q = P(p); return [sb.left + t.applyX(q[0]), sb.top + t.applyY(q[1])]; });
  const mx = scr.reduce((a, p) => a + p[0], 0) / scr.length, my = scr.reduce((a, p) => a + p[1], 0) / scr.length;
  scr.sort((a, b) => Math.hypot(a[0] - mx, a[1] - my) - Math.hypot(b[0] - mx, b[1] - my));
  for (const [x, y] of scr) {
    if (x < sb.left + 4 || x > sb.right - 4 || y < sb.top + 4 || y > sb.bottom - 4) continue;
    const el = document.elementFromPoint(x, y);
    if (el && el.closest('#layer-blocks') && el.__data__ && el.__data__.properties.key === key) return { x, y };
  }
  return null;
}"""

# どの町丁目にも当たらない、地図の上の点（周辺の区の面や海）
WATERPT = """() => {
  const sb = document.getElementById('map-svg').getBoundingClientRect();
  for (let y = sb.bottom - 20; y > sb.top + 20; y -= 14) for (let x = sb.right - 20; x > sb.left + 20; x -= 14) {
    const el = document.elementFromPoint(x, y);
    if (!el || !el.closest('#map-svg') || el.closest('#layer-blocks') || el.closest('.zoom-ctl') || el.closest('#blocks-legend') || el.closest('button')) continue;
    const ll = KotoApp.getProjection().invert([(x - sb.left - KotoApp.getTransform().x) / KotoApp.getTransform().k, (y - sb.top - KotoApp.getTransform().y) / KotoApp.getTransform().k]);
    return { x, y, ll };
  }
  return null;
}"""

# 地図の強調：縁取りの path（.block-highlight）が出ていれば、その形が一致する町丁目の添字。町丁目の面の is-hover の添字
MAPHL = """() => {
  const h = document.querySelector('#map-svg path.block-highlight');
  const paths = [...document.querySelectorAll('#layer-blocks path')];
  // 添字は blocks.geojson の順（1段目の面は前に出すので、DOM の順とは違う）
  const idx = (p) => KotoApp.data.blocks.features.findIndex((f) => f.properties.key === p.__data__.properties.key);
  let hl = null;
  if (h && h.getAttribute('display') !== 'none' && getComputedStyle(h).display !== 'none' && h.getAttribute('d')) {
    const q = paths.find((p) => p.getAttribute('d') === h.getAttribute('d'));
    hl = q ? idx(q) : -1;
  }
  return { hl, hov: paths.filter((p) => p.classList.contains('is-hover')).map(idx) };
}"""
SIG_ROWS = """() => [...document.querySelectorAll('#blocks-list button.block-row')].map((b) => { const c = getComputedStyle(b); const li = b.closest('li'); const cl = li ? getComputedStyle(li) : c;
  return [b.getAttribute('class') || '', li ? li.getAttribute('class') || '' : '', c.backgroundColor, c.outlineStyle, c.outlineColor, c.outlineWidth, c.boxShadow, c.borderColor, c.fontWeight, cl.backgroundColor, cl.boxShadow].join('|'); })"""

# 横棒：行の中の入れ物（.br-track）、中央値の棒（.br-bar）、最小〜最大の線（.br-range）の寸法
BARS = """() => [...document.querySelectorAll('#blocks-list button.block-row')].map((b) => {
  const R = (e) => { if (!e) return null; const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, w: r.width, h: r.height }; };
  return { key: b.dataset.key, track: R(b.querySelector('.br-track')), bar: R(b.querySelector('.br-bar')), range: R(b.querySelector('.br-range')) };
})"""


# ---------------------------------------------------------------- 共通の準備

def open_page(p, w, h, tag, init_script=None):
    try:
        b = p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox"])
    except Exception:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox"])
    mobile = w < 800
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, has_touch=mobile, is_mobile=mobile)
    if init_script:
        ctx.add_init_script(init_script)
    page = ctx.new_page()
    page.on("console", lambda m: issues.append((tag, m.type, m.text)) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: issues.append((tag, "pageerror", str(e))))
    page.on("requestfailed", lambda r: issues.append((tag, "requestfailed", r.url)))
    page.on("response", lambda r: issues.append((tag, "http%d" % r.status, r.url)) if r.status >= 400 else None)
    reqs = []
    page.on("request", lambda r: reqs.append(r.url))
    page.goto(BASE, wait_until="networkidle")
    page.wait_for_selector("#layer-facilities circle")
    if not init_script:
        page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=30000)
    return b, page, reqs


def parse_row(text, i):
    """行のテキスト（空白を除く）から {rank, name_ok, value, badge} を取り出す。順は 順位・町丁目名・値。「いまの地点」の札は名前と値のあいだ（または前後）に入ってよい"""
    t = squash(text)
    name = BLOCKS[i]["name"]
    badge = CURRENT_BADGE in t
    t = t.replace(CURRENT_BADGE, "")
    m = re.match(r"^(\d+)位?(.*)$", t)
    rank = None
    if m and not t.startswith(name):
        rank, t = int(m.group(1)), m.group(2)
    else:
        t = re.sub(r"^[—―－\-–]+", "", t)
    name_ok = t.startswith(name)
    rest = t[len(name):] if name_ok else t
    return {"rank": rank, "name_ok": name_ok, "value": rest, "badge": badge}


def expected_value(s):
    if s["n"] == 0:
        return NO_CALC
    return "%s（%d〜%d）" % (fnum(s["median"]), s["min"], s["max"])


class Ctx:
    """1つの画面の大きさでの操作と読み取り"""

    def __init__(self, page, tag):
        self.page, self.tag = page, tag
        self.refcache = {}

    def settle(self, ms=500):
        self.page.wait_for_timeout(ms)

    def read(self):
        return self.page.evaluate(READB)

    def shot(self, name):
        self.page.screenshot(path=SHOTS + f"check-{self.tag}-{name}.png")

    def set_minutes(self, m):
        self.page.click("#subj-minute-btns button:text-is('%d分')" % m)
        self.settle(350)

    def set_cats(self, key):
        if key == "all":
            self.page.click("#cat-all")
        elif key == "none":
            self.page.click("#cat-none")
        else:
            self.page.click("#cat-none")
            for c in CATS_SPEC[key]:
                self.page.click("#filter-list button.cat[data-cat='%s']" % c)
        self.settle(350)

    def set_sort(self, s):
        self.page.click("#blocks-sort-%s" % s)
        self.settle(250)

    def ref(self):
        r = self.page.evaluate(REFB)
        stats = compute_stats(r["counts"], r["block"], r["ok"], r["nb"])
        return r, stats, derive(stats)


# ---------------------------------------------------------------- 状態ごとの確認

def check_state(c, label, minutes, cat_key, sort):
    """分数・絞り込み・並びを決めた状態で、一覧・見出し・凡例・地図の塗り・絞り込みの件数を、独立の計算と突き合わせる"""
    tag = c.tag
    s = c.read()
    r, stats, d = c.ref()
    want_cats = CATS_SPEC[cat_key]
    fac_n = sum(1 for f in FAC if (want_cats is None or f["cat"] in want_cats))
    ok(f"{tag} {label}：状態が条件どおり（分数 {minutes}、並び {sort}、大区分 {CAT_LABEL[cat_key]}）、getFacilityMask の施設数 {r['maskSum']} = facilities.json から数えた {fac_n}",
       s["view"] == "blocks" and s["minutes"] == minutes and (sort is None or s["blockSort"] == sort) and r["maskSum"] == fac_n, (s["view"], s["minutes"], s["blockSort"], r["maskSum"], fac_n))

    # KotoApp.blockStats() が、独立の計算と一致する
    api = r["api"]
    if api is None or api is False:
        ok(f"{tag} {label}：KotoApp.blockStats() が結果を返す（計算後は null でない）", False, api)
    elif api is not None:
        same = (len(api["n"]) == NB and all(
            api["n"][i] == stats[i]["n"] and (
                (stats[i]["n"] == 0 and api["median"][i] is None and api["min"][i] is None and api["max"][i] is None)
                or (stats[i]["n"] > 0 and api["median"][i] == stats[i]["median"] and api["min"][i] == stats[i]["min"] and api["max"][i] == stats[i]["max"]))
            for i in range(NB)))
        ok(f"{tag} {label}：KotoApp.blockStats() の n・最小・中央値・最大が、countReach と grid.block と gridReach.ok から Python で求めた値と一致（155 町丁目）", same,
           [i for i in range(NB) if api["n"][i] != stats[i]["n"] or api["median"][i] != stats[i]["median"]][:5])

    if cat_key == "none":
        check_empty(c, label, s)
        return s, r, stats, d

    # ---- 一覧の行：並び、順位、名前、値
    order = d["desc"] if sort == "desc" else d["asc"]
    keys = [row["key"] for row in s["rows"]]
    want_keys = [BLOCKS[i]["key"] for i in order]
    ok(f"{tag} {label}：一覧は 155 行（町丁目の数）で、すべて <li> の中の button.block-row", len(s["rows"]) == NB and all(row["liCount"] == 1 for row in s["rows"]), len(s["rows"]))
    first_bad = next((i for i, (a, b) in enumerate(zip(keys, want_keys)) if a != b), None)
    ok(f"{tag} {label}：並びは、人が住む町丁目（{d['npop']}）が中央値の{SORT_LABELS[sort]}（同じ値は blocks.geojson の順）、そのあとに人口 0 の町丁目（{len(d['nopop'])}。blocks.geojson の順で、並びの切り替えの影響を受けない）、最後に「計算できません」（{len(d['na'])}）",
       keys == want_keys, (first_bad, keys[first_bad] if first_bad is not None else None, want_keys[first_bad] if first_bad is not None else None))
    # 小見出し（<li class="block-group">）：人が住む町丁目のあとに「人口 0 の町丁目（N）」、その下に人口 0 の町丁目。
    # 計算できる地点が1つもない町丁目は、その末尾（人口 0 の町丁目のあと）に、小見出し「計算できない町丁目（N）」を付けて置く。
    # 人口 0 で計算もできない町丁目は、人口 0 の側に入れる（d["nopop"] は人口 0 の町丁目すべて。d["na"] は人口 1 以上で計算できない町丁目だけ）
    od = s["order"]
    want_od = [{"key": BLOCKS[i]["key"]} for i in order[:d["npop"]]]
    if d["nopop"]:
        want_od += [{"group": "人口 0 の町丁目（%d）" % len(d["nopop"])}] + [{"key": BLOCKS[i]["key"]} for i in d["nopop"]]
    if d["na"]:
        want_od += [{"group": "計算できない町丁目（%d）" % len(d["na"])}] + [{"key": BLOCKS[i]["key"]} for i in d["na"]]
    first_bad_od = next((k for k, (a_, b_) in enumerate(zip(od, want_od)) if a_ != b_), None if len(od) == len(want_od) else min(len(od), len(want_od)))
    groups = [o["group"] for o in od if "group" in o]
    ok(f"{tag} {label}：一覧の並びと小見出し：人が住む町丁目（{d['npop']}）、{'小見出し「人口 0 の町丁目（%d）」と人口 0 の町丁目、' % len(d['nopop']) if d['nopop'] else ''}{'小見出し「計算できない町丁目（%d）」と、その町丁目（人口 0 のあと）' % len(d['na']) if d['na'] else '「計算できない町丁目」の小見出しはなし（該当なし）'}",
       first_bad_od is None, (first_bad_od, od[first_bad_od] if first_bad_od is not None and first_bad_od < len(od) else None, want_od[first_bad_od] if first_bad_od is not None and first_bad_od < len(want_od) else None, groups))
    bad = []
    bad_rank = []
    bad_val = []
    for row in s["rows"]:
        i = KEY_INDEX.get(row["key"])
        if i is None:
            bad.append(row["key"])
            continue
        pr = parse_row(row["text"], i)
        if not pr["name_ok"]:
            bad.append((row["key"], row["text"]))
        want_rank = d["rank"].get(i)
        if pr["rank"] != want_rank:
            bad_rank.append((BLOCKS[i]["name"], pr["rank"], want_rank))
        if pr["value"] != squash(expected_value(stats[i])):
            bad_val.append((BLOCKS[i]["name"], pr["value"], squash(expected_value(stats[i]))))
    ok(f"{tag} {label}：行の町丁目名が data-key の町丁目名と一致", not bad, bad[:3])
    ok(f"{tag} {label}：順位は人が住む町丁目の中での届く施設が多い順の順位（同じ中央値は同じ順位、次は飛ばす。{'多い順' if sort == 'desc' else '少ない順'}のときも同じ）。人口 0・「計算できません」の町丁目は順位なし", not bad_rank, bad_rank[:4])
    ok(f"{tag} {label}：値は「中央値（最小〜最大）」の形（人口 0 の町丁目も同じに出す。整数でない中央値は小数第1位まで）、n = 0 は「計算できません」", not bad_val, bad_val[:4])
    bad_aria = []
    for row in s["rows"]:
        i = KEY_INDEX[row["key"]]
        st = stats[i]
        rk = "%d位" % d["rank"][i] if i in d["rank"] else "順位なし"
        want_a = "%s %s %s%s" % (rk, BLOCKS[i]["name"], ("中央値 %s（最小 %d〜最大 %d）" % (fnum(st["median"]), st["min"], st["max"])) if st["n"] else NO_CALC, ROW_ARIA_TAIL)
        if collapse(row["aria"]) != want_a:
            bad_aria.append((BLOCKS[i]["name"], row["aria"], want_a))
    ok(f"{tag} {label}：全 {len(s['rows'])} 行に aria-label（「3位 海辺 中央値 44（最小 40〜最大 51）。選ぶと主観視点に移ります」の形。順位のない行は「順位なし」）が付き、順位・名前・値が独立の計算と一致", not bad_aria and len(s["rows"]) == NB, bad_aria[:2])
    halves = [i for i in d["valid"] if not float(stats[i]["median"]).is_integer()]
    ok(f"{tag} {label}：中央値が整数でない町丁目（{len(halves)} 件）は小数第1位まで書く（例 {'、'.join(fnum(stats[i]['median']) for i in halves[:2]) or '該当なし'}）",
       all(squash(s["rows"][keys.index(BLOCKS[i]['key'])]["text"]).find(fnum(stats[i]["median"]) + "（") >= 0 for i in halves if BLOCKS[i]["key"] in keys), halves[:3])
    ok(f"{tag} {label}：並びのボタン（{SORT_LABELS['desc']}／{SORT_LABELS['asc']}）の文字と aria-pressed",
       s["sortDesc"] and s["sortAsc"] and s["sortDesc"]["text"] == SORT_LABELS["desc"] and s["sortAsc"]["text"] == SORT_LABELS["asc"]
       and s["sortDesc"]["pressed"] == ("true" if sort == "desc" else "false") and s["sortAsc"]["pressed"] == ("true" if sort == "asc" else "false"), (s["sortDesc"], s["sortAsc"]))

    # ---- 見出し（人が住む町丁目だけで数える）
    lead = "歩いて%d分で届く施設（町丁目ごとの中央値）" % minutes
    num = "%s〜%s" % (fnum(d["minMed"]), fnum(d["maxMed"]))
    sub = "人が住む %d 町丁目のうち、中央値が 1 未満は %d" % (d["npop"], d["under1"])
    UNDER1_SEEN.append((d["under1"], d["zero"]))
    ok(f"{tag} {label}：見出しのリード「{lead}」", s["lead"] is not None and squash(s["lead"]) == squash(lead), s["lead"])
    ok(f"{tag} {label}：見出しの数字は、人が住む町丁目の中央値の最小と最大「{num}」、単位「施設」", s["num"] is not None and squash(s["num"]) == squash(num) and s["unit"] == "施設", (s["num"], s["unit"]))
    ok(f"{tag} {label}：見出しの下の文「{sub}」（人が住む町丁目の数と、そのうち中央値が 1 未満の町丁目の数。凡例の1段目と同じ範囲）", s["sub"] is not None and collapse(s["sub"]) == sub, s["sub"])

    # ---- 凡例と地図の塗り
    check_legend_and_fills(c, label, s, stats, d)

    # ---- 絞り込み（区全体の件数）、読み方の添え書き
    cats = s["cats"]
    want_pressed = {cat for cat in CAT_TOTAL if want_cats is None or cat in want_cats}
    cnt_ok = len(cats) == 13 and all(x["count"] == CAT_TOTAL[x["cat"]] for x in cats)
    ok(f"{tag} {label}：絞り込みの件数は区全体の件数（13 大区分、合計 {sum(x['count'] for x in cats)}）で、「（{FILTER_NOTE}）」と添える", cnt_ok and FILTER_NOTE in s["filterNote"] and s["tracks"] == 0, (s["filterNote"], s["tracks"], [(x["cat"], x["count"]) for x in cats if x["count"] != CAT_TOTAL.get(x["cat"])][:3]))
    pressed = {x["cat"] for x in cats if x["pressed"] == "true"}
    ok(f"{tag} {label}：絞り込みのボタンの選択が条件どおり（{CAT_LABEL[cat_key]}）", pressed == want_pressed, sorted(pressed))
    check_reading_note(c, label, s)
    return s, r, stats, d


def check_empty(c, label, s):
    tag = c.tag
    ok(f"{tag} {label}：大区分が1つもないときは、一覧の代わりに「{NO_CAT_MSG}」", s["listVisible"] and NO_CAT_MSG in (s["listText"] or "") and len(s["rows"]) == 0, (s["listText"], len(s["rows"])))
    # 見出しは数字の代わりに案内の文（主観視点で地点が未選択のときと同じ出し方：リード・数字・単位は出ない）
    ok(f"{tag} {label}：大区分が1つもないときの見出しは、数字の代わりに案内の文「{NO_CAT_MSG}」（リードと数字は出ない。NaN・undefined も出ない）",
       s["headMsg"] == NO_CAT_MSG and s["lead"] is None and s["figure"] is None and not re.search(r"NaN|undefined|null", (s["headMsg"] or "") + (s["sub"] or "")), (s["headMsg"], s["lead"], s["figure"], s["sub"]))
    # 地図の町丁目はすべて灰色の面（段階の色でも斜線でもない）。凡例は出さない
    fills = {f["fill"] for f in s["fills"]}
    clss = {f["cls"] for f in s["fills"]}
    g = rgb(next(iter(fills))) if fills else []
    ok(f"{tag} {label}：大区分が1つもないとき、地図の町丁目（{len(s['fills'])} 件）はすべて同じ灰色の面（class=\"chome choro-na\"。段階の色・斜線はなし）", len(s["fills"]) == NB and len(fills) == 1 and len(g) == 3 and max(g) - min(g) <= 12 and clss == {"chome choro-na"}, (fills, clss))
    ok(f"{tag} {label}：大区分が1つもないとき、凡例は出さない", not s["legendVisible"], (s["legendVisible"], s["legendText"]))
    check_reading_note(c, label, s)


def check_reading_note(c, label, s):
    tag = c.tag
    mobile = c.page.viewport_size["width"] < 800
    if not mobile and s["noteRect"] is not None and s["noteLH"]:
        lines = s["noteRect"]["h"] / s["noteLH"]
        ok(f"{tag} {label}：一覧の上の注記は 3 行以内（{lines:.2f} 行）", lines <= 3.05, (s["noteRect"]["h"], s["noteLH"]))
    ok(f"{tag} {label}：一覧の見出しは「{LIST_HEAD}」、その下（一覧の上）に読み方と前提の文を常に添える（14px 以上）",
       s["listHead"] == LIST_HEAD and s["noteText"] is not None and squash(s["noteText"]) == squash(READING_NOTE) and s["noteFs"] is not None and s["noteFs"] >= 14
       and s["headRect"] is not None and s["noteRect"] is not None and s["noteRect"]["t"] >= s["headRect"]["b"] - 1
       and (s["firstRowRect"] is None or s["noteRect"]["b"] <= s["firstRowRect"]["t"] + 1), (s["listHead"], s["noteText"], s["noteFs"]))


UNDER1_SEEN = []    # (中央値が 1 未満の町丁目の数, 中央値が 0 の町丁目の数)。両者が違う条件が 1 つ以上あれば、「0.5 も数える」確認が効いている
HALF_SPLIT = []     # 中央値が .5 で、実数のまま区切ると別の段に入る町丁目（整数部で決める規則の確認が、実際に効いた件数。最後に 1 件以上あることを確かめる）


def check_legend_and_fills(c, label, s, stats, d):
    tag = c.tag
    mx = d["maxMed"]
    items = s["legendItems"]
    na_item = next((x for x in items if NO_CALC in x["text"]), None)
    nopop_item = next((x for x in items if "人口 0" in x["text"]), None)
    levels = [x for x in items if x is not na_item and x is not nopop_item]
    mobile = c.page.viewport_size["width"] < 800
    lr, mr, sr = s["legendRect"], s["mapRect"], s["sourceRect"]
    if not mobile:
        ok(f"{tag} {label}：凡例（#blocks-legend）が地図（#map）の中の左下に重なり、文字は 14px 以上", s["legendVisible"] and s["legendInMap"] and s["legendFs"] is not None and s["legendFs"] >= 14 and lr is not None
           and lr["l"] >= mr["l"] - 0.5 and lr["r"] <= mr["r"] + 0.5 and lr["b"] <= mr["b"] + 0.5 and lr["t"] >= mr["t"] - 0.5
           and (lr["l"] + lr["r"]) / 2 < (mr["l"] + mr["r"]) / 2 and (lr["t"] + lr["b"]) / 2 > (mr["t"] + mr["b"]) / 2, (lr, mr, s["legendFs"]))
    else:
        # 幅 800px 未満：地図に重ねず、地図の下（出典の上）に横に並べる
        tops = sorted({round(it["rect"]["t"]) // 3 for it in items})
        ok(f"{tag} {label}：幅 800px 未満では、凡例は地図（#map）に重ならず、地図の下・出典の上にあり（凡例 {lr['t'] if lr else None}〜{lr['b'] if lr else None}、地図の下端 {mr['b']}、出典の上端 {sr['t']}）、文字は 14px 以上",
           s["legendVisible"] and s["legendInMap"] is False and lr is not None and lr["t"] >= mr["b"] - 0.5 and lr["b"] <= sr["t"] + 0.5 and s["legendFs"] is not None and s["legendFs"] >= 14, (lr, mr, sr, s["legendInMap"]))
        ok(f"{tag} {label}：幅 800px 未満の凡例は横に並ぶ（{len(items)} 項目が {len(tops)} 行。縦1列ではない）、画面の幅からはみ出さない",
           len(tops) < len(items) and len(tops) <= 3 and lr is not None and lr["l"] >= -0.5 and lr["r"] <= c.page.viewport_size["width"] + 0.5, (tops, [it["rect"]["t"] for it in items]))
    # 表記：1段目は「1 未満」、残りは 1 から最大値までを4等分（5 未満は 1 件刻みで、ある分の段だけ）。最後の段の上端は、見出しの数字の上端と同じ値
    exp = legend_ranges(mx)
    want_labels = legend_labels(mx)
    got_labels = [squash(it["text"]) for it in levels]
    ok(f"{tag} {label}：凡例の表記が「{'」「'.join(want_labels)}」（1段目は「{LOW_LABEL}」、最後の段の上端 {fnum(mx)} は見出しの数字の上端と同じ。範囲は人が住む町丁目の中央値の最大 {fnum(mx)} から決めた区切り）",
       got_labels == [squash(x) for x in want_labels], ([it["text"] for it in levels], want_labels))
    num_hi = (s["num"] or "").split("〜")[-1]
    ok(f"{tag} {label}：凡例の最後の段の上端（{got_labels[-1].split('〜')[-1] if got_labels else None}）が、見出しの数字の上端（{num_hi}）と同じ値",
       bool(got_labels) and got_labels[-1].split("〜")[-1] == squash(num_hi), (got_labels, s["num"]))
    got = [(float(lo), float(hi)) for lo, hi in exp]       # 範囲の整数の端（塗りの段階の確認に使う）
    ok(f"{tag} {label}：凡例に斜線＝「{NOPOP_LEGEND}」{'と、灰色＝「' + NO_CALC + '」' if d['na'] else '（「' + NO_CALC + '」は該当する町丁目がないので出さない）'}",
       nopop_item is not None and NOPOP_LEGEND in nopop_item["text"] and "is-nopop" in nopop_item["cls"] and ((na_item is not None) == bool(d["na"])), [x["text"] for x in items])
    cols = [rgb(it["color"]) for it in levels]
    mono = len(cols) >= 1 and all(len(x) == 3 for x in cols) and all(lum(cols[i]) > lum(cols[i + 1]) for i in range(len(cols) - 1))
    green = all(x[1] >= x[0] and x[1] >= x[2] for x in cols if len(x) == 3)
    ok(f"{tag} {label}：凡例の色は緑の濃淡で、段階が上がるほど濃く、1段目は白に近い色（明るさ {lum(cols[0]) if cols else 0:.2f}）", mono and green and bool(cols) and lum(cols[0]) >= 0.85, [it["color"] for it in levels])
    # 色の濃さ：2〜5段目は白に対して 1.5 以上、隣り合う段どうしで 1.3 以上（1段目は縁取りで見分ける）
    dark = cols[1:]
    cw = [contrast(x, WHITE) for x in dark]
    ca = [contrast(dark[i], dark[i + 1]) for i in range(len(dark) - 1)]
    if dark:
        ok(f"{tag} {label}：2段目以降の色は、白に対して 1.5 以上（{'、'.join('%.2f' % v for v in cw)}）、隣り合う段どうしで 1.3 以上（{'、'.join('%.2f' % v for v in ca) or '段は1つ'}）のコントラスト比",
           all(v >= 1.5 for v in cw) and all(v >= 1.3 for v in ca), (cw, ca))
    # 1段目：濃い緑の縁取り（画面上で 1.5px 以上）。凡例の見本にも縁取り。隣の面の白い縁に隠れないよう、ほかの面より後に描く
    low = [f for f in s["fills"] if "choro-0" in (f["cls"] or "").split()]
    if low:
        sc = rgb(low[0]["stroke"])
        bad_stroke = [f["key"] for f in low if rgb(f["stroke"]) != sc or f["sw"] < 1.5 or f["ve"] != "non-scaling-stroke"]
        ok(f"{tag} {label}：中央値が 1 未満の町丁目（{len(low)} 件）に、濃い緑の縁取り（{low[0]['stroke']}、画面上で {low[0]['sw']}px。白に対するコントラスト比 {contrast(sc, WHITE):.1f}、1.5px 以上、拡大しても変わらない non-scaling-stroke）",
           len(sc) == 3 and sc[1] >= sc[0] and sc[1] >= sc[2] and contrast(sc, WHITE) >= 7 and not bad_stroke, (low[0]["stroke"], low[0]["sw"], bad_stroke[:3]))
        first_low = min(f["dom"] for f in low)
        last_other = max([f["dom"] for f in s["fills"] if "choro-0" not in (f["cls"] or "").split()] or [-1])
        ok(f"{tag} {label}：1段目の面は、ほかの面より後（前面）に描かれる（隣の面の白い縁に縁取りが隠れない。最初の1段目 {first_low} > 最後のほかの面 {last_other}）", first_low > last_other, (first_low, last_other))
        sw0 = next((it for it in levels if it["text"].strip() == LOW_LABEL), None)
        ok(f"{tag} {label}：凡例の1段目の見本にも濃い緑の縁取り（{sw0['bw'] if sw0 else None}px、{sw0['bc'] if sw0 else None}）", sw0 is not None and sw0["bw"] is not None and sw0["bw"] >= 1.5 and rgb(sw0["bc"]) == sc, sw0)
    # 地図の塗り：人が住む町丁目は、中央値の段階の凡例の色。人口 0 は斜線（class is-nopop）。n = 0 は灰色
    fills = {f["key"]: f["fill"] for f in s["fills"]}
    clss = {f["key"]: f["cls"] or "" for f in s["fills"]}
    wrong = []
    half_n = 0
    for i in d["valid"]:
        key = BLOCKS[i]["key"]
        med = stats[i]["median"]
        lv = level_spec(med, mx)
        want = levels[lv]["color"] if lv < len(levels) else None
        # 凡例（画面に出ている範囲）の側からも確かめる：整数部（切り捨て）を含む範囲の段の色
        fl = math.floor(med + 1e-9)
        by_legend = [it["color"] for it, r_ in zip(levels, got) if r_ is not None and r_[0] <= fl <= r_[1]]
        if want is None or fills.get(key) != want or by_legend != [want]:
            wrong.append((BLOCKS[i]["name"], fnum(med), fills.get(key), want, by_legend))
        if not float(med).is_integer():
            half_n += 1
            if level_real(med, mx) != lv:
                HALF_SPLIT.append((tag, label, BLOCKS[i]["name"], med, lv, level_real(med, mx)))
    ok(f"{tag} {label}：人が住む町丁目の塗りが、中央値の段階の凡例の色と一致（{d['npop']} 町丁目。最大 {fnum(mx)}。うち中央値が .5 の {half_n} 件は整数部（切り捨て）で段を決める）", not wrong, wrong[:4])
    used = {}
    for i in d["valid"]:
        used.setdefault(level_spec(stats[i]["median"], mx), set()).add(fills.get(BLOCKS[i]["key"]))
    all_cols = [next(iter(v)) for v in used.values() if len(v) == 1]
    ok(f"{tag} {label}：同じ段階の町丁目は同じ色、段階が違う町丁目は違う色（使われている {len(used)} 段階）", all(len(v) == 1 for v in used.values()) and len(set(all_cols)) == len(all_cols), {k: sorted(v) for k, v in used.items()})
    bad_np = [BLOCKS[i]["name"] for i in d["nopop"] if "is-nopop" not in clss.get(BLOCKS[i]["key"], "").split() or not (fills.get(BLOCKS[i]["key"]) or "").startswith("url(")]
    ok(f"{tag} {label}：人口 0 の町丁目（{len(d['nopop'])} 件）は、灰色の面に斜線（class=\"is-nopop\"、塗りはパターン）で、段階の色ではない", not bad_np, bad_np[:4])
    if d["na"]:
        gray_fills = {fills.get(BLOCKS[i]["key"]) for i in d["na"]}
        g = rgb(next(iter(gray_fills)))
        ok(f"{tag} {label}：「{NO_CALC}」の町丁目（{len(d['na'])} 件）は灰色の面（凡例の灰色と同じ）で、段階の色ではない", len(gray_fills) == 1 and max(g) - min(g) <= 12 and na_item is not None and na_item["color"] in gray_fills and next(iter(gray_fills)) not in {it["color"] for it in levels}, (gray_fills, na_item))
    ok(f"{tag} {label}：施設の点・道・円は描かない（点 {s['facDrawn']}、道 {s['roadDrawn']}、円・届く点 {s['circleDrawn']}）", s["facDrawn"] == 0 and s["roadDrawn"] == 0 and s["circleDrawn"] == 0, (s["facDrawn"], s["roadDrawn"], s["circleDrawn"]))


def check_bars(c, label, s, stats, d):
    """横棒：中央値の長さ（横軸は 0 から全町丁目の最大値まで）と、その上に重ねる最小〜最大の線。行の中の .br-track・.br-bar・.br-range（仕様に class 名はないので、実装の名前）の寸法で確かめる"""
    tag = c.tag
    bars = c.page.evaluate(BARS)
    axis = d["axisMax"]
    probs = []
    n_ok = 0
    for b in bars:
        i = KEY_INDEX[b["key"]]
        st = stats[i]
        if st["n"] == 0:
            if b["track"] is not None:
                probs.append((BLOCKS[i]["name"], "計算できない町丁目に棒がある"))
            continue
        if b["track"] is None or b["bar"] is None or b["range"] is None:
            probs.append((BLOCKS[i]["name"], "棒・線の要素がない", b["track"] is None, b["bar"] is None, b["range"] is None))
            continue
        tw = b["track"]["w"]
        if axis > 0:
            want_bar = st["median"] / axis * tw
            want_l = st["min"] / axis * tw
            want_r = st["max"] / axis * tw
        else:
            want_bar = want_l = want_r = 0
        tol = 1.2
        got_l = b["range"]["l"] - b["track"]["l"]
        got_r = b["range"]["r"] - b["track"]["l"]
        if abs(b["bar"]["l"] - b["track"]["l"]) > 0.6 or abs(b["bar"]["w"] - want_bar) > tol:
            probs.append((BLOCKS[i]["name"], "棒", round(b["bar"]["w"], 1), round(want_bar, 1)))
        elif abs(got_l - want_l) > tol or not (want_r - tol <= got_r <= want_r + 4.5 + tol):   # 線の両端の縦線は幅 2px の枠（線の右端は最大値の位置から枠の分だけ右に出る）
            probs.append((BLOCKS[i]["name"], "線", round(got_l, 1), round(got_r, 1), round(want_l, 1), round(want_r, 1)))
        else:
            n_ok += 1
    tracks = {round(b["track"]["w"], 1) for b in bars if b["track"]}
    ok(f"{tag} {label}：横棒は中央値の長さ、その上に最小〜最大の線（横軸は 0 から全町丁目（人口 0 も含む）の「最大」の最大値 {axis} まで。{n_ok} 行を寸法で確認、棒の入れ物の幅は全行で同じ {sorted(tracks)}）", not probs and len(tracks) <= 1, probs[:4])


# ---------------------------------------------------------------- スクリーンショットの画素での確認

def check_pixels(c):
    """中央値が 1 未満の町丁目（有明三丁目・四丁目、青海二丁目。地図の南側で、白い海と背景に囲まれる）が、投影の画面でも見分けられること。
    町丁目の外接矩形（周囲 4px）の画素を数え、縁取りの濃い緑（#14452a に近い色）の画素が、外周の長さに見合うだけあること、
    その縁取りと、白（背景・海）や面の薄い緑とが、画素の色でも十分に違うこと"""
    page, tag = c.page, c.tag
    c.set_cats("all")
    c.set_minutes(10)
    c.set_sort("desc")
    page.evaluate("window.scrollTo(0, 0); document.activeElement && document.activeElement.blur()")
    page.mouse.move(2, 2)
    c.settle(400)
    r, stats, d = c.ref()
    edge = np.array([0x14, 0x45, 0x2a], dtype=float)
    for name in NAMED_LOW:
        i = NAME_INDEX[name]
        key = BLOCKS[i]["key"]
        is_low = stats[i]["n"] > 0 and stats[i]["median"] < 1
        box = page.evaluate("""(key) => { const p = [...document.querySelectorAll('#layer-blocks path')].find((q) => q.__data__.properties.key === key);
          const r = p.getBoundingClientRect(); const sb = document.getElementById('map-svg').getBoundingClientRect();
          return { l: Math.max(r.left, sb.left), t: Math.max(r.top, sb.top), r: Math.min(r.right, sb.right), b: Math.min(r.bottom, sb.bottom), cls: p.getAttribute('class'), len: p.getTotalLength() * KotoApp.getTransform().k }; }""", key)
        x0, y0 = max(0, int(box["l"]) - 4), max(0, int(box["t"]) - 4)
        x1, y1 = int(box["r"]) + 4, int(box["b"]) + 4
        png = page.screenshot(clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})
        im = np.array(Image.open(io.BytesIO(png)).convert("RGB"), dtype=float)
        dist = np.sqrt(((im - edge) ** 2).sum(axis=2))
        n_edge = int((dist < 40).sum())
        w_, h_ = x1 - x0, y1 - y0
        white_n = int(((im > 250).all(axis=2)).sum())
        ok(f"{tag} 画素：{name}（中央値 {fnum(stats[i]['median'])}、class={box['cls']}）は濃い緑の縁取りの画素が {n_edge} 個（面の外周の長さ {box['len']:.0f}px の 0.8 倍以上。縁取りは 2px の太さ）で、白い画素もあり（{white_n}）、縁取りと白の画素のコントラスト比は {contrast(list(edge), WHITE):.1f}",
           is_low and "choro-0" in box["cls"] and n_edge >= 0.8 * box["len"] and white_n > 0, (n_edge, box["len"], w_, h_, white_n))
        if name == NAMED_LOW[0]:
            Image.open(io.BytesIO(png)).save(SHOTS + f"check-{tag}-pixels-{name}.png")


# ---------------------------------------------------------------- 画面の構成

def check_structure(c, label):
    tag = c.tag
    s = c.read()
    sw = s["sw"]
    aux = s["aux"]
    ok(f"{tag} {label}：切り替え（.switch）は「俯瞰視点」「主観視点」の2択で、どちらも押されていない（aria-pressed=false）。「{BTN_LABEL}」（id=btn-blocks、data-view=blocks、キーは 3）はその外にあり、押された状態（aria-pressed=true）、body の data-view も blocks",
       list(sw.keys()) == ["overview", "subjective"] and all(v["pressed"] == "false" for v in sw.values()) and "blocks" not in sw
       and aux is not None and aux["id"] == "btn-blocks" and aux["dataView"] == "blocks" and aux["text"].startswith(BTN_LABEL) and aux["kbd"] == "3" and aux["pressed"] == "true" and not aux["inSwitch"]
       and s["view"] == "blocks" and s["bodyView"] == "blocks", (sw, aux, s["view"], s["bodyView"]))
    ok(f"{tag} {label}：問いの行は、札「{Q_WHO}」と文「{Q_TEXT}」（札 16px 以上、文 16px 以上）", s["whoText"] == Q_WHO and s["qText"] == Q_TEXT and s["whoFs"] >= 16 and s["qFs"] >= 16, (s["whoText"], s["qText"], s["whoFs"], s["qFs"]))
    mins = s["minuteBtns"]
    ok(f"{tag} {label}：操作の帯（#subj-bar）は徒歩の分数（5分・10分・15分）だけ。地点のボタン・町丁目のドロップダウン・「地図をクリックしても選べます」は出さない",
       s["barVisible"] and [m["t"] for m in mins] == ["5分", "10分", "15分"] and all(m["vis"] for m in mins) and not s["presetsVisible"] and not s["ddVisible"] and not s["hintVisible"], (s["barText"], s["presetsVisible"], s["ddVisible"], s["hintVisible"]))
    ok(f"{tag} {label}：帯は地図の上に重ならない（帯の下端 {s['barRect']['b'] if s['barRect'] else None} <= 地図の上端 {s['mapRect']['t']}）", s["barRect"] is not None and s["barRect"]["b"] <= s["mapRect"]["t"] + 0.5, (s["barRect"], s["mapRect"]))
    ok(f"{tag} {label}：絞り込みは主観視点と同じ小さなボタン（横棒なし）、一覧は <section id=\"blocks-list\">", s["filterVisible"] and s["tracks"] == 0 and c.page.evaluate("document.querySelector('#blocks-list') && document.querySelector('#blocks-list').tagName") == "SECTION", s["tracks"])


# ---------------------------------------------------------------- 画面の大きさごとの実行

def run(p, w, h, tag):
    b, page, reqs = open_page(p, w, h, tag)
    c = Ctx(page, tag)
    mobile = w < 800
    c.settle(300)

    # ---- 計算前の準備：俯瞰視点の状態（見出しの位置・カメラ）を控える
    ok(f"{tag} KotoApp.blockStats は関数（計算後は結果を返す）", page.evaluate("typeof KotoApp.blockStats === 'function' && KotoApp.blockStats() !== null"), "")
    head_js = """() => { const n = document.getElementById('headline-num').getBoundingClientRect(), pn = document.getElementById('panel').getBoundingClientRect();
      return { top: n.top - pn.top, left: n.left - pn.left, fs: parseFloat(getComputedStyle(document.getElementById('headline-num')).fontSize), lfs: parseFloat(getComputedStyle(document.getElementById('headline-lead')).fontSize),
               scrollY: window.scrollY, panelScroll: document.getElementById('panel').scrollTop }; }"""
    page.evaluate("window.scrollTo(0, 0)")
    s0 = c.read()
    head_over = page.evaluate(head_js)
    cam_over = s0["transform"]
    ok(f"{tag} 最初は俯瞰視点（町丁目の比較の帯・凡例・一覧は出ない）", s0["view"] == "overview" and not s0["barVisible"] and not s0["legendVisible"] and not s0["listVisible"], (s0["view"], s0["barVisible"], s0["legendVisible"], s0["listVisible"]))

    # ---- キーボード 3 で入る
    page.keyboard.press("3")
    c.settle(900)
    c.shot("00-enter-by-key3")
    s = c.read()
    ok(f"{tag} キーボード 3：町丁目の比較に入る（state.view = 'blocks'、body の data-view = blocks）", s["view"] == "blocks" and s["bodyView"] == "blocks", (s["view"], s["bodyView"]))
    ok(f"{tag} 既定の並びは多い順（state.blockSort = 'desc'、「多い順」が押された状態）、既定の分数は 10 分", s["blockSort"] == "desc" and s["sortDesc"]["pressed"] == "true" and s["sortAsc"]["pressed"] == "false" and s["minutes"] == 10, (s["blockSort"], s["minutes"]))
    check_structure(c, "入ったとき")
    check_tab(c)
    ok(f"{tag} カメラは区全体（俯瞰視点と同じ：k {s['transform']['k']:.3f}）", abs(s["transform"]["k"] - cam_over["k"]) < 1e-3 and abs(s["transform"]["x"] - cam_over["x"]) < 0.5 and abs(s["transform"]["y"] - cam_over["y"]) < 0.5, (s["transform"], cam_over))
    head_blocks = page.evaluate(head_js)
    ok(f"{tag} 見出しの数字は俯瞰視点と同じ位置・同じ大きさ（上端 {head_blocks['top']:.1f}、{head_blocks['fs']}px）",
       abs(head_blocks["top"] - head_over["top"]) < 0.5 and abs(head_blocks["left"] - head_over["left"]) < 0.5 and head_blocks["fs"] == head_over["fs"], (head_over, head_blocks))
    ok(f"{tag} 地点が未選択なので、地図に地点の印はなく、一覧に「{CURRENT_BADGE}」の行もない", not s["markerVisible"] and not any(r["cur"] for r in s["rows"]) and not any(CURRENT_BADGE in r["text"] for r in s["rows"]), (s["markerVisible"], [r["key"] for r in s["rows"] if r["cur"]]))

    # ---- 分数 × 絞り込み × 並び
    for cat_key in ("all", "kosodate", "none"):
        for minutes in (5, 10, 15):
            c.set_cats(cat_key)
            c.set_minutes(minutes)
            if cat_key == "none":
                label = f"{minutes}分・{CAT_LABEL[cat_key]}"
                check_state(c, label, minutes, cat_key, None)
                c.shot(f"{minutes}min-{cat_key}")
                continue
            for sort in ("desc", "asc"):
                c.set_sort(sort)
                label = f"{minutes}分・{CAT_LABEL[cat_key]}・{'多い順' if sort == 'desc' else '少ない順'}"
                s, r, stats, d = check_state(c, label, minutes, cat_key, sort)
                check_bars(c, label, s, stats, d)
                if minutes == 10 or sort == "desc":
                    c.shot(f"{minutes}min-{cat_key}-{sort}")
    c.set_cats("all")
    c.set_minutes(10)
    c.set_sort("desc")
    c.settle(300)
    check_pixels(c)

    # ---- 一覧の枠：幅 800px 以上ではパネルの残りの高さの中でスクロール、未満ではページ全体のスクロール
    lb = page.evaluate(LISTBOX)
    if not mobile:
        ok(f"{tag} 一覧はパネルの残りの高さの中でスクロール（枠 {lb.get('box')}）、パネルとページはスクロールしない、全体が見える行 {lb.get('fullyVisible')}",
           lb.get("box") is not None and lb["box"]["sh"] > lb["box"]["ch"] + 1 and lb["panel"]["sh"] <= lb["panel"]["ch"] + 1 and lb["doc"]["sh"] <= lb["doc"]["ih"] + 1 and lb["fullyVisible"] >= 1, lb)
        ok(f"{tag} 一覧が 6 行以上、全体が見える（{lb.get('fullyVisible')} 行。一覧の上の注記が 3 行以内のときの、枠の高さ {lb['box']['ch'] if lb.get('box') else None}px）", lb.get("fullyVisible", 0) >= 6, lb)
    else:
        ok(f"{tag} 幅 800px 未満では、一覧は入れ子にスクロールせず、ページ全体のスクロールで読める（枠 {lb.get('box')}、ページの高さ {lb['doc']['sh']}、画面 {lb['doc']['ih']}）",
           lb.get("box") is None and lb["doc"]["sh"] > lb["doc"]["ih"] and lb["panel"]["oy"] != "auto" or (lb.get("box") is None and lb["doc"]["sh"] > lb["doc"]["ih"]), lb)

    # ---- 文字の大きさ、はみ出し、見出しの数字の大きさ（俯瞰・主観との比較は後の「戻る」で行う）
    s = c.read()
    row_fs = min(r["fs"] for r in s["rows"] if r["fs"])
    ok(f"{tag} 文字の大きさ：一覧の行は 16px 以上（{row_fs}）、凡例 14px 以上（{s['legendFs']}）、読み方の添え書き 14px 以上（{s['noteFs']}）、リード 16px 以上（{s['leadFs']}）、すべてのボタン 16px 以上（{s['allBtnMin']}）",
       row_fs >= 16 and s["legendFs"] >= 14 and (s["noteFs"] or 0) >= 14 and s["leadFs"] >= 16 and s["allBtnMin"] >= 16, (row_fs, s["legendFs"], s["noteFs"], s["leadFs"], s["allBtnMin"]))
    ok(f"{tag} 横にはみ出さない（ページ幅との差 {s['docOverflowX']}）", s["docOverflowX"] <= 0, s["docOverflowX"])

    # ---- 行にカーソルを重ねる（フォーカスする）と地図の同じ町丁目を強調。地図の町丁目にカーソルを重ねると、行の強調とツールチップ
    check_hover(c, mobile)

    # ---- クリックで主観視点へ
    check_click_to_subjective(c, mobile)

    # ---- 「いまの地点」の行
    check_current_row(c, mobile, cam_over)

    # ---- 俯瞰・主観へ戻ったとき、帯と凡例が残らない
    check_return(c, head_over, cam_over)

    ext = [u for u in reqs if not u.startswith(BASE)]
    ok(f"{tag} 外部サーバーへの通信なし（{len(reqs)} 件）", not ext, ext)
    b.close()


def check_tab(c):
    """キーボード：切り替えのボタン、右端の「町丁目の比較」、並びのボタン、一覧の行が Tab で移動でき、フォーカスが見える"""
    page, tag = c.page, c.tag
    page.evaluate("document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0)")
    seen = {}
    for _ in range(40):
        page.keyboard.press("Tab")
        info = page.evaluate("""() => { const e = document.activeElement; if (!e) return null; const cs = getComputedStyle(e);
          return { id: e.id || (e.className && String(e.className).split(' ')[0]) || e.tagName, outline: cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0, shadow: cs.boxShadow !== 'none', fv: e.matches(':focus-visible') }; }""")
        if info and info["id"] not in seen:
            seen[info["id"]] = info
        if info and info["id"] in ("blocks-sort-asc",):
            break
    need = ["btn-overview", "btn-subjective", "btn-blocks", "blocks-sort-desc", "blocks-sort-asc"]
    order = [n for n in seen if n in need]
    ok(f"{tag} Tab で、切り替えの2つ、右端の「町丁目の比較」、並びのボタンの順に移動でき、フォーカスが見える（outline か影。順は {order}）", order == need and all(n in seen and seen[n]["fv"] and (seen[n]["outline"] or seen[n]["shadow"]) for n in need), {n: seen.get(n) for n in need})
    page.keyboard.press("Tab")
    row = page.evaluate("""() => { const e = document.activeElement; if (!e || !e.classList.contains('block-row')) return null; const cs = getComputedStyle(e);
      return { key: e.dataset.key, outline: cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0, shadow: cs.boxShadow !== 'none', fv: e.matches(':focus-visible') }; }""")
    ok(f"{tag} Tab で並びのボタンの次は一覧の行に移り、フォーカスが見える", row is not None and row["fv"] and (row["outline"] or row["shadow"]), row)
    page.evaluate("document.activeElement && document.activeElement.blur()")
    c.settle(150)


def to_blocks(c):
    """町丁目の比較に入る。すでに町丁目の比較にいるときは何もしない（3 キーはもう一度押すと戻るので、押し直さない）"""
    if c.page.evaluate("KotoApp.state.view") != "blocks":
        c.page.keyboard.press("3")
        c.settle(900)


def hover_point_row(c, key):
    """行を画面に出して中央にマウスを置く"""
    loc = c.page.locator("#blocks-list button.block-row[data-key='%s']" % key)
    loc.scroll_into_view_if_needed()
    c.settle(120)
    return loc


def check_hover(c, mobile):
    page, tag = c.page, c.tag
    c.set_cats("all")
    r, stats, d = c.ref()
    i = d["desc"][3]
    j = d["desc"][len(d["valid"]) // 2]
    page.evaluate("window.scrollTo(0, 0)")
    page.mouse.move(2, 2)
    c.settle(150)
    base = page.evaluate(MAPHL)
    ok(f"{tag} 何も重ねていないとき、地図に町丁目の強調はない", base["hl"] is None and base["hov"] == [], base)
    # 行にフォーカス → 地図の同じ町丁目を強調
    loc = hover_point_row(c, BLOCKS[i]["key"])
    loc.focus()
    c.settle(150)
    m = page.evaluate(MAPHL)
    ok(f"{tag} 行にフォーカスすると、地図の同じ町丁目（{BLOCKS[i]['name']}）が強調される", m["hl"] == i, m)
    page.evaluate("document.activeElement && document.activeElement.blur()")
    c.settle(150)
    ok(f"{tag} フォーカスを外すと、地図の強調が消える", page.evaluate(MAPHL)["hl"] is None, page.evaluate(MAPHL))
    # 行にカーソルを重ねる
    loc = hover_point_row(c, BLOCKS[j]["key"])
    bx = loc.bounding_box()
    page.mouse.move(bx["x"] + bx["width"] / 2, bx["y"] + bx["height"] / 2)
    c.settle(150)
    m = page.evaluate(MAPHL)
    ok(f"{tag} 行にカーソルを重ねると、地図の同じ町丁目（{BLOCKS[j]['name']}）が強調される", m["hl"] == j, m)
    page.mouse.move(2, 2)
    c.settle(150)
    ok(f"{tag} カーソルを外すと、地図の強調が消える", page.evaluate(MAPHL)["hl"] is None, page.evaluate(MAPHL))
    # 地図の町丁目にカーソルを重ねる → ツールチップ（町丁目名・中央値（最小〜最大）・人口）と、一覧の同じ行の強調
    keys = [x["key"] for x in c.read()["rows"]]
    base_rows = page.evaluate(SIG_ROWS)
    page.evaluate("window.scrollTo(0, 0)")
    c.settle(100)
    for idx in (i, j):
        pt = page.evaluate(SCREENPT, BLOCKS[idx]["key"])
        if not pt:
            ok(f"{tag} 地図の {BLOCKS[idx]['name']} にカーソルを重ねられる点がある", False, pt)
            continue
        page.mouse.move(pt["x"], pt["y"])
        c.settle(200)
        s = c.read()
        st = stats[idx]
        tt = squash(s["tooltipText"])
        want_pop = BLOCKS[idx]["pop"]
        in_order = re.search(re.escape(BLOCKS[idx]["name"]) + r".*?" + re.escape(fnum(st["median"])) + r".*?" + str(st["min"]) + r".*?" + str(st["max"]) + r".*?(" + str(want_pop) + "|" + f"{want_pop:,}" + ")", tt) is not None
        ok(f"{tag} 地図の {BLOCKS[idx]['name']} にカーソルを重ねると、ツールチップに町丁目名・中央値 {fnum(st['median'])}（{st['min']}〜{st['max']}）・人口 {want_pop} の順で出る（14px 以上）",
           s["tooltipVisible"] and in_order and s["tooltipFs"] >= 14, (s["tooltipText"], s["tooltipFs"]))
        sig_r = page.evaluate(SIG_ROWS)
        diff = [k for k, (a, b2) in enumerate(zip(base_rows, sig_r)) if a != b2]
        ok(f"{tag} 地図の {BLOCKS[idx]['name']} にカーソルを重ねると、一覧の同じ町丁目の行だけが強調される", diff == [keys.index(BLOCKS[idx]["key"])], diff[:5])
        m = page.evaluate(MAPHL)
        ok(f"{tag} 地図の {BLOCKS[idx]['name']} にカーソルを重ねると、その町丁目の縁が強調される", m["hl"] == idx, m)
    c.shot("hover-map-block")
    page.mouse.move(2, 2)
    c.settle(150)
    # 地図の町丁目にカーソルを重ねても、一覧はスクロールしない（行の強調だけ）。一覧の先頭を見せておき、一覧の外（下のほう）の町丁目の上でカーソルを動かす
    page.evaluate("window.scrollTo(0, 0); document.getElementById('blocks-ul').scrollTop = 0")
    c.settle(150)
    rows_now = c.read()["rows"]
    far = rows_now[d["npop"] - 3]["key"]            # 人が住む町丁目の並びの終わり近く（一覧の枠の外）
    far_i = KEY_INDEX[far]
    pt = page.evaluate(SCREENPT, far)
    ok(f"{tag} 一覧の外にある行の町丁目（{BLOCKS[far_i]['name']}）の上にカーソルを置ける点がある", pt is not None, pt)
    if pt:
        page.mouse.move(pt["x"] - 30, pt["y"] - 20)
        page.mouse.move(pt["x"], pt["y"], steps=12)       # 実際にカーソルを動かす（movementX/Y が 0 でない）
        page.mouse.move(pt["x"] + 2, pt["y"] + 1, steps=4)
        c.settle(250)
        s2 = c.read()
        m2 = page.evaluate(MAPHL)
        ok(f"{tag} 地図の {BLOCKS[far_i]['name']}（一覧の外の行）にカーソルを動かしても、一覧はスクロールしない（一覧の scrollTop {s2['ulScroll']}、ページの scrollY {s2['scrollY']}）が、その行は強調される（{s2['hoverRowKey']}）",
           s2["ulScroll"] == 0 and s2["scrollY"] == 0 and s2["hoverRowKey"] == far and m2["hl"] == far_i, (s2["ulScroll"], s2["scrollY"], s2["hoverRowKey"], m2))
        # 一覧が少しスクロールされた状態でも、カーソルを動かすだけでは位置が変わらない
        page.evaluate("document.getElementById('blocks-ul').scrollTop = 120")
        c.settle(100)
        pt2 = page.evaluate(SCREENPT, rows_now[1]["key"])
        if pt2:
            page.mouse.move(pt2["x"] - 25, pt2["y"] - 15)
            page.mouse.move(pt2["x"], pt2["y"], steps=10)
            c.settle(200)
            s3 = c.read()
            expect_ul = page.evaluate("document.getElementById('blocks-ul').scrollTop")
            ok(f"{tag} 一覧を 120px スクロールした状態で、地図の別の町丁目にカーソルを動かしても、一覧の位置は変わらない（scrollTop {expect_ul}）",
               (expect_ul == 120) if not mobile else (s3["scrollY"] == 0), (expect_ul, s3["scrollY"]))
        page.evaluate("document.getElementById('blocks-ul').scrollTop = 0")
    page.mouse.move(2, 2)
    c.settle(200)
    s = c.read()
    ok(f"{tag} カーソルを外すと、ツールチップと行・地図の強調が消える", not s["tooltipVisible"] and page.evaluate(SIG_ROWS) == base_rows and page.evaluate(MAPHL)["hl"] is None, s["tooltipText"])
    # 「計算できません」の町丁目
    page.evaluate("window.scrollTo(0, 0)")
    for idx in d["inval"][:1]:
        pt = page.evaluate(SCREENPT, BLOCKS[idx]["key"])
        if pt:
            page.mouse.move(pt["x"], pt["y"])
            c.settle(200)
            s = c.read()
            ok(f"{tag} 「計算できません」の町丁目 {BLOCKS[idx]['name']} にカーソルを重ねると、ツールチップに町丁目名と「{NO_CALC}」", s["tooltipVisible"] and BLOCKS[idx]["name"] in squash(s["tooltipText"]) and NO_CALC in squash(s["tooltipText"]), s["tooltipText"])
            page.mouse.move(2, 2)
            c.settle(150)


def check_click_to_subjective(c, mobile):
    page, tag = c.page, c.tag
    c.set_cats("all")
    c.set_minutes(10)
    r, stats, d = c.ref()
    # 行のクリック
    for idx in (d["desc"][0], d["asc"][5]):
        blk = BLOCKS[idx]
        loc = hover_point_row(c, blk["key"])
        loc.click()
        c.settle(1000)
        s = c.read()
        pt = s["point"] or {}
        ok(f"{tag} 行のクリック（{blk['name']}）：主観視点へ移り、地点がその町丁目の代表点（cx, cy）", s["view"] == "subjective" and abs(pt.get("lon", 0) - blk["cx"]) < 1e-9 and abs(pt.get("lat", 0) - blk["cy"]) < 1e-9, (s["view"], pt, blk["cx"], blk["cy"]))
        ok(f"{tag} 行のクリック（{blk['name']}）：主観視点の地点のラベルとドロップダウンがその町丁目", s["markerLabel"] == blk["name"] and s["ddValue"] == blk["name"], (s["markerLabel"], s["ddValue"]))
        page.keyboard.press("3")
        c.settle(900)
        ok(f"{tag} 主観視点からキーボード 3：町丁目の比較に戻る", c.read()["view"] == "blocks", c.read()["view"])
    # 行の Enter
    idx = d["desc"][10]
    blk = BLOCKS[idx]
    loc = hover_point_row(c, blk["key"])
    loc.focus()
    page.keyboard.press("Enter")
    c.settle(1000)
    s = c.read()
    pt = s["point"] or {}
    ok(f"{tag} 行にフォーカスして Enter（{blk['name']}）：主観視点へ移り、地点がその町丁目の代表点", s["view"] == "subjective" and abs(pt.get("lon", 0) - blk["cx"]) < 1e-9 and abs(pt.get("lat", 0) - blk["cy"]) < 1e-9, (s["view"], pt))
    ok(f"{tag} 行を Enter で選んで主観視点へ移ったとき、フォーカスは切り替えの「主観視点」ボタン（id=btn-subjective。実際は {s['activeId']}）にある", s["activeId"] == "btn-subjective", s["activeId"])
    page.keyboard.press("Tab")
    nxt = page.evaluate("document.activeElement && document.activeElement.id")
    ok(f"{tag} そこから Tab を押すと、次は右端の「町丁目の比較」ボタン（切り替えの次）に進む（実際は {nxt}）", nxt == "btn-blocks", nxt)
    page.evaluate("document.activeElement && document.activeElement.blur()")
    page.keyboard.press("3")
    c.settle(900)
    # 地図の町丁目のクリック
    for idx in (d["desc"][20], d["asc"][2]):
        blk = BLOCKS[idx]
        page.evaluate("window.scrollTo(0, 0)")
        c.settle(100)
        pt = page.evaluate(SCREENPT, blk["key"])
        if not pt:
            ok(f"{tag} 地図の {blk['name']} をクリックできる点がある", False, pt)
            continue
        page.mouse.click(pt["x"], pt["y"])
        c.settle(1000)
        s = c.read()
        p2 = s["point"] or {}
        ok(f"{tag} 地図の町丁目のクリック（{blk['name']}）：主観視点へ移り、地点がその町丁目の代表点（クリックした位置ではない）", s["view"] == "subjective" and abs(p2.get("lon", 0) - blk["cx"]) < 1e-9 and abs(p2.get("lat", 0) - blk["cy"]) < 1e-9, (s["view"], p2, blk["cx"], blk["cy"]))
        page.keyboard.press("3")
        c.settle(900)
    # どの町丁目にも入らない場所のクリックでは何もしない（地点は、ここまでの最後の地点のまま）
    before = c.read()
    page.evaluate("window.scrollTo(0, 0)")
    c.settle(100)
    wp = page.evaluate(WATERPT)
    if wp:
        page.mouse.click(wp["x"], wp["y"])
        c.settle(700)
        s = c.read()
        ok(f"{tag} どの町丁目にも入らない場所のクリックでは何もしない（視点は blocks のまま、地点も変わらない）", s["view"] == "blocks" and s["point"] == before["point"], (s["view"], s["point"], before["point"]))
    else:
        ok(f"{tag} どの町丁目にも入らない場所のクリック（地図に町丁目以外の点が見つからない）", False, wp)
    # 地点をいったん消す方法はないので、以降の確認は点が選ばれた状態から始める（check_current_row）


def check_current_row(c, mobile, cam_over):
    page, tag = c.page, c.tag
    # 主観視点で東雲一丁目を選んでから 3
    page.keyboard.press("2")
    c.settle(800)
    page.click("#subj-presets button:has-text('東雲一丁目')")
    c.settle(1100)
    s = c.read()
    pr = page.evaluate("KotoApp.data.presets.find((p) => p.name === '東雲一丁目')")
    want_i = block_containing(pr["lon"], pr["lat"])
    ok(f"{tag} 東雲一丁目を選んだ（地点 {s['point']}）。その地点を含む町丁目は、Python の内外判定で「{BLOCKS[want_i]['name'] if want_i is not None else None}」", s["view"] == "subjective" and want_i is not None and BLOCKS[want_i]["name"] == "東雲一丁目", (s["point"], want_i))
    for sort in ("desc", "asc"):
        # 入り直すたびに、いまの地点の行が見える位置へスクロールする
        if sort == "asc":
            to_blocks(c)
            c.set_sort("asc")
            page.keyboard.press("2")
            c.settle(800)
        page.evaluate("window.scrollTo(0, 0)")
        page.keyboard.press("3")
        c.settle(1000)
        cv = page.evaluate(CURVIS)
        scr = page.evaluate("({ y: window.scrollY, panel: document.getElementById('panel').scrollTop, ul: document.getElementById('blocks-ul').scrollTop, ulOy: getComputedStyle(document.getElementById('blocks-ul')).overflowY })")
        label = "東雲一丁目・10分・" + ("多い順" if sort == "desc" else "少ない順")
        ok(f"{tag} {label}：「{CURRENT_BADGE}」の行が1つあり、class=\"is-current\" で、その地点を含む町丁目（東雲一丁目）の行", cv is not None and cv["count"] == 1 and cv["key"] == BLOCKS[want_i]["key"], cv)
        if cv:
            ok(f"{tag} {label}：その行に札「{CURRENT_BADGE}」がある", CURRENT_BADGE in cv["text"], cv["text"])
            if not mobile:
                # 幅 800px 以上：一覧の枠の大きさが決まったあとの位置で、いまの地点の行が枠の中に見える位置までスクロールする
                ok(f"{tag} {label}：この視点に入ったとき、「{CURRENT_BADGE}」の行が一覧のスクロールの枠の中に見えている（枠 {cv['boxes']}、行の上端 {cv['top']:.0f}）", cv["inBoxes"] and cv["nBoxes"] == 1 and "blocks-ul" in cv["boxes"], cv)
            else:
                # 幅 800px 未満：一覧はページ全体のスクロールで読むので、自動ではスクロールしない（一覧の枠でも、ページでも）
                ok(f"{tag} {label}：幅 800px 未満では自動でスクロールしない（一覧は入れ子のスクロールの枠ではなく overflow が {scr['ulOy']}、一覧の scrollTop {scr['ul']:.0f}、ページの scrollY {scr['y']:.0f}、パネルの scrollTop {scr['panel']:.0f}）",
                   cv["nBoxes"] == 0 and scr["ulOy"] == "visible" and scr["ul"] == 0 and scr["y"] == 0 and scr["panel"] == 0, (cv, scr))
        # 並びが変わっても、いまの地点の行は同じ行に付く
        r, stats, d = c.ref()
        s = c.read()
        cur_rows = [row["key"] for row in s["rows"] if row["cur"]]
        ok(f"{tag} {label}：「{CURRENT_BADGE}」は東雲一丁目の行だけ（ほかの行にはない）", cur_rows == [BLOCKS[want_i]["key"]] and sum(CURRENT_BADGE in row["text"] for row in s["rows"]) == 1, cur_rows)
        row_i = [row for row in s["rows"] if row["key"] == BLOCKS[want_i]["key"]][0]
        pr_ = parse_row(row_i["text"], want_i)
        ok(f"{tag} {label}：東雲一丁目の行の順位・値が独立の計算と一致（順位 {d['rank'].get(want_i)}、{expected_value(stats[want_i])}）", pr_["rank"] == d["rank"].get(want_i) and pr_["value"] == squash(expected_value(stats[want_i])), (pr_, expected_value(stats[want_i])))
        ok(f"{tag} {label}：地図に地点の印とラベル「東雲一丁目」が描かれ、施設の点・道・円は描かれない", s["markerVisible"] and s["markerLabel"] == "東雲一丁目" and s["facDrawn"] == 0 and s["roadDrawn"] == 0 and s["circleDrawn"] == 0, (s["markerVisible"], s["markerLabel"], s["facDrawn"], s["roadDrawn"], s["circleDrawn"]))
        ok(f"{tag} {label}：カメラは区全体（地点を選んでいても拡大したままにしない。俯瞰視点と同じ k {cam_over['k']:.3f}）", abs(s["transform"]["k"] - cam_over["k"]) < 1e-3 and abs(s["transform"]["x"] - cam_over["x"]) < 0.5 and abs(s["transform"]["y"] - cam_over["y"]) < 0.5, (s["transform"], cam_over))
        c.shot(f"shinonome-10min-{sort}")
        if sort == "desc" and not mobile:
            # 並びを切り替えたときも、いまの地点の行が見える位置までスクロールする（幅 800px 以上）
            for to in ("asc", "desc"):
                c.set_sort(to)
                c.settle(500)
                cv2 = page.evaluate(CURVIS)
                ok(f"{tag} 東雲一丁目・10分：並びを{SORT_LABELS[to]}に切り替えたとき、「{CURRENT_BADGE}」の行が一覧のスクロールの枠の中に見えている（行の上端 {cv2['top'] if cv2 else None}）", cv2 is not None and cv2["inBoxes"] and cv2["nBoxes"] == 1, cv2)
    # 別の分数でも
    for m in (5, 15):
        c.set_minutes(m)
        c.settle(300)
        cv = page.evaluate(CURVIS)
        ok(f"{tag} 東雲一丁目・{m}分：分数を変えても「{CURRENT_BADGE}」の行が1つ残る", cv is not None and cv["count"] == 1 and cv["key"] == BLOCKS[want_i]["key"], cv)
    c.set_minutes(10)
    c.set_sort("desc")


def check_return(c, head_over, cam_over):
    page, tag = c.page, c.tag
    mobile = c.page.viewport_size["width"] < 800
    # 町丁目の比較 → 俯瞰（1）→ 町丁目の比較 → 主観（2）→ 俯瞰（1）
    to_blocks(c)
    page.keyboard.press("1")
    c.settle(900)
    s = c.read()
    ok(f"{tag} 町丁目の比較 → 俯瞰（1）：操作の帯・凡例・町丁目の一覧が残らない", s["view"] == "overview" and s["bodyView"] == "overview" and not s["barVisible"] and not s["legendVisible"] and not s["listVisible"] and not s["waitVisible"], (s["view"], s["barVisible"], s["legendVisible"], s["listVisible"]))
    ok(f"{tag} 俯瞰に戻る：施設の点が描かれ、絞り込みは横棒つき（{s['facDrawn']} 点、横棒 {s['tracks']}）、地図の塗りは町丁目の比較の色ではない", s["facDrawn"] > 0 and s["tracks"] > 0 and len({f["fill"] for f in s["fills"]}) == 1, (s["facDrawn"], s["tracks"], len({f["fill"] for f in s["fills"]})))
    ok(f"{tag} 俯瞰に戻る：問いは俯瞰の問い、見出しの数字の位置・大きさは最初と同じ", s["sw"]["overview"]["pressed"] == "true" and s["aux"]["pressed"] == "false" and s["sw"]["subjective"]["pressed"] == "false" and abs(page.evaluate("document.getElementById('headline-num').getBoundingClientRect().top - document.getElementById('panel').getBoundingClientRect().top") - head_over["top"]) < 0.5, s["whoText"])
    c.shot("return-overview")
    page.keyboard.press("2")
    c.settle(1000)
    s = c.read()
    ok(f"{tag} 俯瞰 → 主観視点（2）：操作の帯に地点のボタンとドロップダウンがあり、凡例（#blocks-legend）・町丁目の一覧は出ない",
       s["view"] == "subjective" and s["barVisible"] and s["presetsVisible"] and s["ddVisible"] and s["hintVisible"] and not s["legendVisible"] and not s["listVisible"], (s["view"], s["barVisible"], s["presetsVisible"], s["ddVisible"], s["hintVisible"], s["legendVisible"], s["listVisible"]))
    ok(f"{tag} 主観視点：「80 m を1分として計算（年代によらず同じ）」が帯に残り、見出しの数字は施設数（NaN などが出ない）", "80 m を1分として計算" in (s["barText"] or "") and re.fullmatch(r"\d+", s["num"] or "") is not None, (s["barText"], s["num"]))
    c.shot("return-subjective")
    page.keyboard.press("3")
    c.settle(900)
    page.keyboard.press("2")
    c.settle(900)
    page.keyboard.press("1")
    c.settle(900)
    s = c.read()
    ok(f"{tag} 町丁目の比較 → 主観 → 俯瞰：帯・凡例が残らない、俯瞰に戻る", s["view"] == "overview" and not s["barVisible"] and not s["legendVisible"] and not s["listVisible"], (s["view"], s["barVisible"], s["legendVisible"]))
    # 右端の「町丁目の比較」ボタンのクリックでも入れる
    page.click("#btn-blocks")
    c.settle(900)
    s = c.read()
    ok(f"{tag} 右端の「{BTN_LABEL}」ボタンのクリックでも入れる（凡例と帯が出る）", s["view"] == "blocks" and s["legendVisible"] and s["barVisible"] and s["listVisible"], (s["view"], s["legendVisible"], s["barVisible"]))
    page.click("#btn-overview")
    c.settle(700)
    s = c.read()
    ok(f"{tag} 「俯瞰視点」ボタンで戻ると帯・凡例が消える", s["view"] == "overview" and not s["barVisible"] and not s["legendVisible"], (s["view"], s["barVisible"], s["legendVisible"]))


# ---------------------------------------------------------------- 凡例の置き場所（幅 800px の境）

def check_legend_breakpoint(p):
    """幅 799px では凡例は地図の下（出典の上）に横に並び、幅 800px では地図の左下に重なる。画面の幅を変えると入れ替わる"""
    tag = "bp"
    for w, h, narrow in ((799, 900, True), (800, 900, False)):
        b, page, reqs = open_page(p, w, h, f"{tag}{w}")
        c = Ctx(page, f"{tag}{w}")
        entry_layout(page, f"{tag}{w}", f"幅 {w}px・俯瞰視点の上段", w, "overview")
        page.keyboard.press("3")
        c.settle(900)
        entry_layout(page, f"{tag}{w}", f"幅 {w}px・町丁目の比較の上段", w, "blocks")
        page.evaluate("window.scrollTo(0, 0)")
        c.settle(150)
        s = c.read()
        lr, mr, sr = s["legendRect"], s["mapRect"], s["sourceRect"]
        if narrow:
            tops = sorted({round(it["rect"]["t"]) // 3 for it in s["legendItems"]})
            ok(f"{tag} 幅 {w}px：凡例は地図に重ならず（地図の外）、地図の下（{lr['t'] if lr else None} >= 地図の下端 {mr['b']:.0f}）・出典の上（{lr['b'] if lr else None} <= {sr['t']:.0f}）に、横に並ぶ（{len(s['legendItems'])} 項目が {len(tops)} 行）",
               s["legendVisible"] and s["legendInMap"] is False and lr["t"] >= mr["b"] - 0.5 and lr["b"] <= sr["t"] + 0.5 and len(tops) < len(s["legendItems"]), (lr, mr, sr, tops))
            page.screenshot(path=SHOTS + f"check-{tag}{w}-legend.png")
        else:
            ok(f"{tag} 幅 {w}px：凡例は地図の中の左下に重なる", s["legendVisible"] and s["legendInMap"] is True and lr["l"] >= mr["l"] - 0.5 and lr["b"] <= mr["b"] + 0.5 and (lr["t"] + lr["b"]) / 2 > (mr["t"] + mr["b"]) / 2, (lr, mr))
        b.close()
    # 画面の幅を変えたとき（町丁目の比較の視点のまま）
    b, page, reqs = open_page(p, 1280, 720, f"{tag}resize")
    c = Ctx(page, f"{tag}resize")
    page.keyboard.press("3")
    c.settle(900)
    seq = []
    for w, h in ((1280, 720), (700, 900), (1280, 720)):
        page.set_viewport_size({"width": w, "height": h})
        c.settle(700)
        page.evaluate("window.scrollTo(0, 0)")
        s = c.read()
        seq.append((w, s["legendInMap"], s["legendVisible"]))
    ok(f"{tag} 画面の幅を 1280 → 700 → 1280 に変えると、凡例は 地図の中 → 地図の外 → 地図の中 と入れ替わり、いつも表示される", seq == [(1280, True, True), (700, False, True), (1280, True, True)], seq)
    # 町丁目の比較から出ると、どちらの置き場所でも凡例は消える
    page.set_viewport_size({"width": 700, "height": 900})
    c.settle(500)
    page.keyboard.press("1")
    c.settle(700)
    ok(f"{tag} 幅 700px で俯瞰視点へ戻ると、地図の外に置かれた凡例も消える", not c.read()["legendVisible"], c.read()["legendVisible"])
    b.close()


# ---------------------------------------------------------------- 「計算できません」の町丁目

def check_na(p):
    """実データには ok = 1 の格子点が1つもない町丁目がない。町丁目の中の格子点をページ内で ok = 0 にして（川や海の上と同じ扱い）、
    n = 0 の町丁目を作り、順位なし・末尾・灰色の面・凡例の灰色・見出しの数え方・ツールチップを確かめる"""
    tag = "na"
    b, page, reqs = open_page(p, 1600, 900, tag)
    c = Ctx(page, tag)
    popd_idx = [i for i in range(NB) if BLOCKS[i]["pop"] >= 1]
    targets = [BLOCKS[i]["key"] for i in popd_idx[3::45][:3]]      # 人口 1 以上の町丁目 3 件
    nopop_idx = [i for i in range(NB) if BLOCKS[i]["pop"] < 1]
    nopop_target = BLOCKS[nopop_idx[0]]["key"]      # 人口 0 の町丁目 1 件も計算できなくする（人口 0 の側に入り、「計算できない町丁目」の小見出しの数には入らない）
    all_targets = targets + [nopop_target]
    page.evaluate("""(keys) => { const f = KotoApp.data.blocks.features; const g = KotoApp.walk.grid, ok = KotoApp.walk.gridReach.ok;
      const set = new Set(keys.map((k) => f.findIndex((x) => x.properties.key === k)));
      for (let i = 0; i < g.block.length; i++) if (set.has(g.block[i])) ok[i] = 0; }""", all_targets)
    page.keyboard.press("3")
    c.settle(900)
    for cat_key, minutes, sort in (("all", 10, "desc"), ("all", 10, "asc"), ("kosodate", 5, "desc"), ("all", 15, "asc")):
        c.set_cats(cat_key)
        c.set_minutes(minutes)
        c.set_sort(sort)
        label = f"n=0 の町丁目 {len(targets)} 件を作る・{minutes}分・{CAT_LABEL[cat_key]}・{'多い順' if sort == 'desc' else '少ない順'}"
        s, r, stats, d = check_state(c, label, minutes, cat_key, sort)
        ok(f"{tag} {label}：n = 0 の町丁目が {len(d['inval'])} 件（作った {len(targets)} 件）、順位なし・値は「{NO_CALC}」・一覧の末尾", len(d["inval"]) == len(targets), len(d["inval"]))
        # 人口 0 で計算もできない町丁目は、人口 0 の側（小見出し「人口 0 の町丁目」の下）に入る
        np_row = next((r_ for r_ in s["rows"] if r_["key"] == nopop_target), None)
        od_keys = [o.get("key", o.get("group")) for o in s["order"]]
        g0 = next((k for k, o in enumerate(s["order"]) if o.get("group", "").startswith("人口 0 の町丁目")), None)
        g1 = next((k for k, o in enumerate(s["order"]) if o.get("group", "").startswith("計算できない町丁目")), None)
        k_np = od_keys.index(nopop_target) if nopop_target in od_keys else None
        ok(f"{tag} {label}：人口 0 で計算もできない町丁目（{BLOCKS[nopop_idx[0]]['name']}）は、人口 0 の側に入り（「{NO_CALC}」、順位は「–」）、「計算できない町丁目（{len(d['na'])}）」の数と置き場所には入らない",
           stats[nopop_idx[0]]["n"] == 0 and nopop_idx[0] in d["nopop"] and nopop_idx[0] not in d["na"] and np_row is not None and NO_CALC in np_row["text"]
           and g0 is not None and g1 is not None and k_np is not None and g0 < k_np < g1, (np_row, g0, g1, k_np))
        check_bars(c, label, s, stats, d)
        c.shot(f"na-{minutes}min-{cat_key}-{sort}")
    # ツールチップ
    page.evaluate("window.scrollTo(0, 0)")
    r, stats, d = c.ref()
    idx = d["inval"][0]
    pt = page.evaluate(SCREENPT, BLOCKS[idx]["key"])
    ok(f"{tag} 地図の n = 0 の町丁目 {BLOCKS[idx]['name']} にカーソルを重ねられる点がある", pt is not None, pt)
    if pt:
        page.mouse.move(pt["x"], pt["y"])
        c.settle(250)
        s = c.read()
        ok(f"{tag} n = 0 の町丁目 {BLOCKS[idx]['name']} のツールチップに、町丁目名と「{NO_CALC}」と人口 {BLOCKS[idx]['pop']}", s["tooltipVisible"] and BLOCKS[idx]["name"] in squash(s["tooltipText"]) and NO_CALC in squash(s["tooltipText"]) and (str(BLOCKS[idx]["pop"]) in squash(s["tooltipText"]) or f"{BLOCKS[idx]['pop']:,}" in squash(s["tooltipText"])), s["tooltipText"])
        c.shot("na-hover")
        page.mouse.move(2, 2)
    # 「計算できません」の行をクリックしても、その町丁目の代表点で主観視点へ移る
    blk = BLOCKS[idx]
    loc = hover_point_row(c, blk["key"])
    loc.click()
    c.settle(900)
    s = c.read()
    pt2 = s["point"] or {}
    ok(f"{tag} 「{NO_CALC}」の行のクリック（{blk['name']}）：主観視点へ移り、地点がその町丁目の代表点", s["view"] == "subjective" and abs(pt2.get("lon", 0) - blk["cx"]) < 1e-9 and abs(pt2.get("lat", 0) - blk["cy"]) < 1e-9, (s["view"], pt2))
    b.close()


# ---------------------------------------------------------------- 計算中の表示

HOLD = """
(() => {
  const st = window.setTimeout.bind(window);
  window.__held = [];
  window.__release = false;
  window.setTimeout = (f, ms, ...a) => {
    if (ms === 30 && !window.__release) { window.__held.push([f, a]); return 0; }
    return st(f, ms, ...a);
  };
  window.__go = () => { window.__release = true; const h = window.__held; window.__held = []; h.forEach(([f, a]) => st(f, 0, ...a)); };
})();
"""


def check_computing(p):
    """格子点ごとの計算が終わるまでは、一覧の場所に「区内全体を計算中」と表示する。計算前は KotoApp.blockStats() が null"""
    tag = "wait"
    b, page, reqs = open_page(p, 1600, 900, tag, init_script=HOLD)
    c = Ctx(page, tag)
    page.wait_for_function("KotoApp.walk.gridStatus === 'computing'", timeout=15000)
    page.keyboard.press("3")
    c.settle(700)
    s = c.read()
    st = page.evaluate("KotoApp.walk.gridStatus")
    ok(f"{tag} 計算中（gridStatus = {st}）に町丁目の比較に入ると、一覧の場所に「{WAIT_MSG}」が出て、行はない", st == "computing" and s["view"] == "blocks" and s["waitVisible"] and len(s["rows"]) == 0, (st, (s["listText"] or "")[:60]))
    ok(f"{tag} 計算中は KotoApp.blockStats() が null", page.evaluate("typeof KotoApp.blockStats === 'function' && KotoApp.blockStats() === null"), "")
    ok(f"{tag} 計算中の見出しに NaN・undefined が出ない", not re.search(r"NaN|undefined|null", (s["num"] or "") + (s["sub"] or "")), (s["num"], s["sub"]))
    ok(f"{tag} 計算中も、読み方の添え書きが出る（見出し「{LIST_HEAD}」の下）", s["listHead"] == LIST_HEAD, s["listHead"])
    c.shot("00-computing")
    page.evaluate("window.__go()")
    page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=30000)
    c.settle(600)
    s = c.read()
    ok(f"{tag} 計算が終わると、「{WAIT_MSG}」が消えて155行が出る", not s["waitVisible"] and len(s["rows"]) == NB, (s["waitVisible"], len(s["rows"])))
    r, stats, d = c.ref()
    ok(f"{tag} 計算が終わった直後の一覧が、独立の計算と一致（先頭 {BLOCKS[d['desc'][0]]['name']}）", [row["key"] for row in s["rows"][:len(d["valid"])]] == [BLOCKS[i]["key"] for i in d["desc"][:len(d["valid"])]], "")
    b.close()



# ---------------------------------------------------------------- 入口と切り替え（上段）
# notes/ui-spec.md「町丁目の比較」の「切り替えと状態」：切り替えは「俯瞰視点」「主観視点」の2択。「町丁目の比較」への入口は、切り替えとは離して、
# 上段の右端に小さく置く（<button id="btn-blocks" data-view="blocks" class="aux-view">、キーボードは 3、aria-pressed）。切り替えのボタンより一段小さく控えめ
# （枠線だけ、文字 16px）。押すと入り、もう一度押すと入る前の視点（俯瞰・主観）に戻る。町丁目の比較を表示しているあいだ、切り替えの2つは aria-pressed="false"、
# 右端のボタンが選ばれた状態。切り替えのどちらかを押すと、その視点に移る。幅 800px 未満では、右端のボタンを切り替えの次の行（問いの行の前）に置く。

ENTRY_JS = """() => {
  const q = (s) => document.querySelector(s), qa = (s) => [...document.querySelectorAll(s)];
  const R = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height }; };
  const top = q('.top'), sw = q('.switch'), aux = q('#btn-blocks'), qs = q('#question'), h1 = q('.top h1');
  const swb = qa('.switch button');
  const ac = getComputedStyle(aux), sc = getComputedStyle(sw), sbc = getComputedStyle(swb[0]);
  const first = (b) => (b.childNodes[0] ? b.childNodes[0].textContent.trim() : '');
  const cs = (e) => getComputedStyle(e);
  return {
    view: KotoApp.state.view, bodyView: document.body.dataset.view,
    swIds: swb.map((b) => b.id), swTexts: swb.map(first), swViews: swb.map((b) => b.dataset.view),
    topBtnIds: qa('.top button').map((b) => b.id), auxInSwitch: !!aux.closest('.switch'), auxParentTop: aux.parentElement === top,
    auxClass: aux.className, auxDataView: aux.dataset.view, auxText: first(aux), auxKbd: aux.querySelector('kbd') ? aux.querySelector('kbd').textContent.trim() : null,
    pressed: { overview: q('#btn-overview').getAttribute('aria-pressed'), subjective: q('#btn-subjective').getAttribute('aria-pressed'), blocks: aux.getAttribute('aria-pressed') },
    top: R(top), sw: R(sw), aux: R(aux), q: R(qs), h1: R(h1), swBtn: R(swb[0]), padR: parseFloat(cs(top).paddingRight), vw: document.documentElement.clientWidth,
    auxFs: parseFloat(ac.fontSize), swFs: parseFloat(sbc.fontSize), auxBorderW: parseFloat(ac.borderTopWidth), swBorderW: parseFloat(sc.borderTopWidth),
    auxBg: ac.backgroundColor, auxRadius: ac.borderTopLeftRadius, swRadius: sc.borderTopLeftRadius, auxWeight: ac.fontWeight, auxColor: ac.color, auxBorderColor: ac.borderTopColor,
    qLineH: parseFloat(cs(q('#question-text')).lineHeight), overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    inView: [R(h1), R(sw), R(aux), R(qs)].every((r) => r.l >= -0.5 && r.r <= document.documentElement.clientWidth + 0.5)
  };
}"""

INK_BG = "rgb(31, 41, 51)"          # 切り替えの「選ばれた」濃い地（--ink）


def entry_layout(page, tag, label, w, view):
    """上段の確認（view = 表示中の視点）：2択、右端のボタンの位置・見た目、aria-pressed、1行"""
    e = page.evaluate(ENTRY_JS)
    wide = w >= 800
    t, sw, aux, qr, h1 = e["top"], e["sw"], e["aux"], e["q"], e["h1"]
    ok(f"{tag} {label}：切り替えは2択（{e['swTexts']}。id {e['swIds']}、data-view {e['swViews']}）で、「{BTN_LABEL}」はその外（上段の直下の子。上段のボタンは {e['topBtnIds']}）",
       e["swIds"] == ["btn-overview", "btn-subjective"] and e["swTexts"] == ["俯瞰視点", "主観視点"] and e["swViews"] == ["overview", "subjective"]
       and not e["auxInSwitch"] and e["auxParentTop"] and e["topBtnIds"] == ["btn-overview", "btn-subjective", "btn-blocks"], e)
    ok(f"{tag} {label}：右端のボタンは <button id=\"btn-blocks\" data-view=\"blocks\" class=\"aux-view\">、文言「{BTN_LABEL}」、キーは 3（kbd）",
       "aux-view" in e["auxClass"].split() and e["auxDataView"] == "blocks" and e["auxText"] == BTN_LABEL and e["auxKbd"] == "3", (e["auxClass"], e["auxDataView"], e["auxText"], e["auxKbd"]))
    want = {"overview": "false", "subjective": "false", "blocks": "false"}
    want[view] = "true"
    ok(f"{tag} {label}：aria-pressed は表示中の視点（{view}）だけ true（俯瞰 {e['pressed']['overview']}、主観 {e['pressed']['subjective']}、町丁目の比較 {e['pressed']['blocks']}）。state.view = {e['view']}、body の data-view = {e['bodyView']}",
       e["pressed"] == want and e["view"] == view and e["bodyView"] == view, (e["pressed"], e["view"], e["bodyView"]))
    # 位置
    right_edge = t["r"] - e["padR"]
    if wide:
        cy = lambda r: (r["t"] + r["b"]) / 2
        # 幅 1280px 以上：タイトル・切り替え・問い・右端のボタンが1行に並ぶ。800〜1279px は問いが次の行に折り返す（問いの行の右端に置く）
        if w >= 1280:
            ok(f"{tag} {label}：右端のボタンは上段の右端（右 {aux['r']:.0f}、上段の内側の右端 {right_edge:.0f}）で、切り替えと同じ行（中心の高さの差 {abs(cy(aux) - cy(sw)):.1f}）、問いの右（問いの右端 {qr['r']:.0f} <= 左 {aux['l']:.0f}）、切り替えとは離れている（間 {aux['l'] - sw['r']:.0f}px）",
               abs(aux["r"] - right_edge) <= 1 and abs(cy(aux) - cy(sw)) <= 2 and aux["l"] >= qr["r"] - 0.5 and aux["l"] - sw["r"] >= 40, e)
        else:
            ok(f"{tag} {label}：幅 {w}px：問いが次の行に折り返す幅。右端のボタンは上段の右端（右 {aux['r']:.0f}、内側の右端 {right_edge:.0f}）で、問いの右（{qr['r']:.0f} <= {aux['l']:.0f}）、切り替えと重ならず離れている",
               abs(aux["r"] - right_edge) <= 1 and aux["l"] >= qr["r"] - 0.5 and (aux["t"] >= sw["b"] - 0.5 or aux["l"] - sw["r"] >= 40), e)
        ok(f"{tag} {label}：タイトルと切り替えは同じ行（タイトルの中心の高さの差 {abs(cy(h1) - cy(sw)):.1f}）",
           abs(cy(h1) - cy(sw)) <= 2 and h1["h"] < 40, e)
        # 1行：問いが1行（主観視点は言いかえの添え書きが入るので、1280px では問いの行の中で2行になる。そのほかは1行）
        one = w >= 1280 and (view != "subjective" or w >= 1600)
        if w >= 1280:
            ok(f"{tag} {label}：上段は1行（問いの高さ {qr['h']:.0f}px、上段の高さ {t['h']:.0f}px）" if one else f"{tag} {label}：上段は1行に並ぶ（タイトル・切り替え・右端のボタン。主観視点は言いかえの添え書きが入るので、問いだけ問いの行の中で2行：高さ {qr['h']:.0f}px、上段 {t['h']:.0f}px）",
               (qr["h"] <= 1.6 * e["qLineH"] and t["h"] <= 76) if one else (qr["h"] <= 2.2 * e["qLineH"] and t["h"] <= 90), e)
    else:
        ok(f"{tag} {label}：幅 {w}px：右端のボタンは切り替えの次の行（切り替えの下端 {sw['b']:.0f} <= ボタンの上端 {aux['t']:.0f}）、問いの行の前（ボタンの下端 {aux['b']:.0f} <= 問いの上端 {qr['t']:.0f}）で、右端（右 {aux['r']:.0f}、内側の右端 {right_edge:.0f}）",
           aux["t"] >= sw["b"] - 0.5 and aux["b"] <= qr["t"] + 0.5 and abs(aux["r"] - right_edge) <= 1, e)
        ok(f"{tag} {label}：幅 {w}px：上段は崩れずに折り返す（タイトル 1 行、切り替え・右端のボタン・問いが上から順、横にはみ出さない）",
           h1["h"] < 40 and h1["b"] <= sw["t"] + 0.5 and e["overflowX"] <= 0 and e["inView"], e)
    # 見た目：切り替えより一段小さく控えめ（枠線だけ、文字 16px）で、切り替えとは別のものに見える
    ok(f"{tag} {label}：右端のボタンは切り替えより一段小さい（文字 {e['auxFs']:.0f}px"
       + (f" < 切り替え {e['swFs']:.0f}px" if wide else "") + f"、高さ {aux['h']:.0f}px < 切り替えのボタン {e['swBtn']['h']:.0f}px）",
       e["auxFs"] == 16 and (e["auxFs"] < e["swFs"] if wide else e["auxFs"] <= e["swFs"]) and aux["h"] < e["swBtn"]["h"], e)
    if view != "blocks":
        ok(f"{tag} {label}：右端のボタンは枠線だけ（地は透明 {e['auxBg']}、枠 {e['auxBorderW']:.0f}px。切り替えの枠は {e['swBorderW']:.0f}px の丸い形、ボタンの角の丸みは {e['auxRadius']}）で、切り替えとは別のものに見える",
           e["auxBg"] in ("rgba(0, 0, 0, 0)", "transparent") and e["auxBorderW"] == 1 and e["auxBorderW"] < e["swBorderW"] and e["auxRadius"] != e["swRadius"], e)
    else:
        ok(f"{tag} {label}：選ばれた状態の右端のボタンは、切り替えの濃い塗り（{INK_BG}）ではなく、文字が太く、縁が太い（{e['auxBorderW']:.0f}px）。大きさは変わらない（高さ {aux['h']:.0f}px < {e['swBtn']['h']:.0f}px）",
           e["auxBg"] != INK_BG and (int(e["auxWeight"]) >= 700) and e["auxBorderW"] >= 2 and aux["h"] < e["swBtn"]["h"], e)


def pressed_state(page):
    return page.evaluate("""() => ({ view: KotoApp.state.view, body: document.body.dataset.view,
      ov: document.getElementById('btn-overview').getAttribute('aria-pressed'), sj: document.getElementById('btn-subjective').getAttribute('aria-pressed'),
      bk: document.getElementById('btn-blocks').getAttribute('aria-pressed'), point: KotoApp.state.point })""")


def expect_view(c, label, view):
    """表示中の視点と、3 つのボタンの aria-pressed（表示中のものだけ true）"""
    st = pressed_state(c.page)
    want = {"overview": ("true", "false", "false"), "subjective": ("false", "true", "false"), "blocks": ("false", "false", "true")}[view]
    ok(f"{c.tag} {label}：{ {'overview': '俯瞰視点', 'subjective': '主観視点', 'blocks': '町丁目の比較'}[view] }になる（state.view = {st['view']}、body = {st['body']}。aria-pressed は俯瞰・主観・町丁目の比較の順に {st['ov']}・{st['sj']}・{st['bk']}）",
       st["view"] == view and st["body"] == view and (st["ov"], st["sj"], st["bk"]) == want, st)
    return st


def check_entry(p, w, h, tag):
    """入口（右端のボタンと 3 キー）の押し方と、もう一度押したときに入る前の視点へ戻ること"""
    b, page, reqs = open_page(p, w, h, tag)
    c = Ctx(page, tag)
    c.settle(300)

    def click_aux():
        page.click("#btn-blocks")
        c.settle(900)

    def key3():
        page.keyboard.press("3")
        c.settle(900)

    def top_shot(name):
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=SHOTS + f"check-{tag}-entry-{name}.png", clip={"x": 0, "y": 0, "width": w, "height": page.evaluate("Math.ceil(document.querySelector('.top').getBoundingClientRect().bottom) + 8")})

    # ---- 俯瞰視点から：ボタンで入る → もう一度押すと俯瞰に戻る
    expect_view(c, "最初", "overview")
    entry_layout(page, tag, "俯瞰視点の上段", w, "overview")
    top_shot("overview")
    click_aux()
    expect_view(c, "俯瞰から右端のボタンを押す", "blocks")
    entry_layout(page, tag, "町丁目の比較の上段", w, "blocks")
    top_shot("blocks")
    ok(f"{tag} 押したあとも、フォーカスは右端のボタンにある", page.evaluate("document.activeElement.id") == "btn-blocks", page.evaluate("document.activeElement.id"))
    click_aux()
    expect_view(c, "町丁目の比較で右端のボタンをもう一度押す（俯瞰から入った）", "overview")
    ok(f"{tag} 俯瞰に戻ると、操作の帯・凡例・町丁目の一覧は出ない", page.evaluate("""() => !document.getElementById('subj-bar').offsetParent && !document.getElementById('blocks-legend').offsetParent && !document.getElementById('blocks-list').offsetParent""") is True, "")

    # ---- 主観視点（東雲一丁目）から：ボタンで入る → もう一度押すと主観視点に戻り、地点はそのまま
    page.click("#btn-subjective")
    c.settle(700)
    page.click("#subj-presets button:has-text('東雲一丁目')")
    c.settle(1100)
    st0 = expect_view(c, "主観視点で東雲一丁目を選ぶ", "subjective")
    entry_layout(page, tag, "主観視点（東雲一丁目）の上段", w, "subjective")
    top_shot("subjective")
    click_aux()
    expect_view(c, "主観から右端のボタンを押す", "blocks")
    click_aux()
    st1 = expect_view(c, "町丁目の比較で右端のボタンをもう一度押す（主観から入った）", "subjective")
    ok(f"{tag} 主観視点に戻っても、地点は東雲一丁目のまま（{st1['point']}）", st1["point"] == st0["point"] and st1["point"]["preset"] == "東雲一丁目", (st0["point"], st1["point"]))

    # ---- 3 キー：入る・もう一度押すと戻る（俯瞰から・主観から）
    page.keyboard.press("1")
    c.settle(700)
    expect_view(c, "キー 1", "overview")
    key3()
    expect_view(c, "俯瞰でキー 3", "blocks")
    key3()
    expect_view(c, "町丁目の比較でキー 3 をもう一度（俯瞰から入った）", "overview")
    page.keyboard.press("2")
    c.settle(900)
    expect_view(c, "キー 2", "subjective")
    key3()
    expect_view(c, "主観でキー 3", "blocks")
    key3()
    st2 = expect_view(c, "町丁目の比較でキー 3 をもう一度（主観から入った）", "subjective")
    ok(f"{tag} キー 3 で戻っても、地点はそのまま（{st2['point']}）", st2["point"] == st0["point"], st2["point"])
    key3()
    page.keyboard.press("1")
    c.settle(700)
    expect_view(c, "町丁目の比較でキー 1", "overview")
    key3()
    page.keyboard.press("2")
    c.settle(900)
    expect_view(c, "町丁目の比較でキー 2", "subjective")

    # ---- 切り替えのどちらかを押すと、その視点に移る。そのあと入り直して戻ると、入り直した前の視点
    click_aux()
    expect_view(c, "（主観から）右端のボタン", "blocks")
    page.click("#btn-overview")
    c.settle(800)
    expect_view(c, "町丁目の比較で切り替えの「俯瞰視点」を押す", "overview")
    click_aux()
    key3()
    expect_view(c, "俯瞰から入り直して、キー 3 で戻る（前に主観から入っていても、入り直した前の視点＝俯瞰）", "overview")
    click_aux()
    page.click("#btn-subjective")
    c.settle(900)
    expect_view(c, "町丁目の比較で切り替えの「主観視点」を押す", "subjective")
    click_aux()
    click_aux()
    expect_view(c, "主観から入り直して、右端のボタンで戻る（前に俯瞰から入っていても、入り直した前の視点＝主観）", "subjective")

    # ---- 一覧の行を選んで主観視点へ移ったあとに入り直すと、主観視点に戻る
    click_aux()
    row = page.locator("#blocks-list button.block-row").first
    row.click()
    c.settle(1000)
    expect_view(c, "一覧の行を選ぶ", "subjective")
    click_aux()
    expect_view(c, "行を選んだあとで右端のボタン", "blocks")
    click_aux()
    expect_view(c, "もう一度押す（行を選んだ主観視点から入った）", "subjective")
    ext = [u for u in reqs if not u.startswith(BASE)]
    ok(f"{tag} 入口の確認：外部サーバーへの通信なし", not ext, ext)
    b.close()


# ---------------------------------------------------------------- 実行

def static_checks():
    with open(ROOT + "site/index.html", encoding="utf-8") as fp:
        html = fp.read()
    ok("index.html に id=\"btn-blocks\"（data-view=\"blocks\"）、id=\"blocks-list\"、id=\"blocks-legend\"、id=\"blocks-sort-desc\"、id=\"blocks-sort-asc\"（実装は app.js が作ってもよい。ここでは btn-blocks だけ必須）",
       'id="btn-blocks"' in html and 'data-view="blocks"' in html, "")
    m = re.search(r'<div class="switch"[^>]*>(.*?)</div>', html, re.S)
    sw_html = m.group(1) if m else ""
    ok("index.html：切り替え（.switch）のボタンは「俯瞰視点」「主観視点」の2つだけで、btn-blocks は切り替えの外（class=\"aux-view\"、header.top の直下）",
       len(re.findall(r"<button", sw_html)) == 2 and "btn-blocks" not in sw_html and re.search(r'<header class="top">.*<button[^>]*id="btn-blocks"[^>]*class="aux-view"[^>]*>.*</header>', html, re.S) is not None, sw_html[:200])


with sync_playwright() as p:
    static_checks()
    run(p, 1600, 900, "pc")
    run(p, 1280, 720, "md")
    run(p, 390, 844, "sp")
    check_na(p)
    check_computing(p)
    check_legend_breakpoint(p)
    for ew, eh, et in ((1600, 900, "pc"), (1280, 720, "md"), (390, 844, "sp")):
        check_entry(p, ew, eh, et + "-entry")

ok("見出しの下の文は、中央値が 0 の町丁目ではなく、中央値が 1 未満の町丁目（0.5 も入る）を数えている：両者が違う条件が 1 つ以上ある（%d 件）" % sum(1 for a_, b_ in UNDER1_SEEN if a_ != b_), any(a_ != b_ for a_, b_ in UNDER1_SEEN), sorted(set(UNDER1_SEEN))[:6])
amb = sorted({(a_[2], a_[3]) for a_ in HALF_SPLIT})
print("INFO 中央値が .5 で、実数のまま区切ると別の段になるが、整数部で決める規則どおりに塗られていた町丁目（延べ %d 件、%d 通り）：%s" % (len(HALF_SPLIT), len(amb), amb[:8]))
ok("中央値が .5 で、実数のまま区切ると別の段に入る町丁目が条件の中に 1 件以上あり、すべて整数部（切り捨て）の段に塗られている（13.5 は「1〜13」の段）", len(HALF_SPLIT) > 0, len(HALF_SPLIT))
print("CONSOLE/NETWORK ISSUES:", json.dumps(issues, ensure_ascii=False))
ok("コンソールのエラー・警告、通信の失敗がない", not issues, issues)
fails = [c for c in checks if not c[1]]
print("checks:", len(checks), "fail:", len(fails))
for f in fails:
    print("  FAIL:", f)
sys.exit(1 if fails else 0)
