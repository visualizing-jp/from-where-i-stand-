"""画面仕様 v0.2 のうち「町丁目の比較（3つ目の視点）」（notes/ui-spec.md の同名の節）の確認。site/ を http://127.0.0.1:8765/ で配信している前提。

  cd site && python3 -I -m http.server 8765
  python3 -I scripts/check_blocks.py

考え方：期待値は画面の実装からは取らない。同じページの中で
  KotoWalk.countReach(KotoApp.walk.gridReach, KotoApp.getFacilityMask(), 分数 × 80)
の結果と KotoApp.walk.grid.block、KotoApp.walk.gridReach.ok を取り出し（notes/data-contract.md の blockStats の項の入力そのもの）、
Python 側で、町丁目ごとの n・最小・中央値・最大、順位（同じ中央値は同じ順位。自分より中央値が大きい町丁目の数 + 1）、
5段階の区切り（中央値の最大値を5等分。最大値が 5 未満のときは 1 件刻み）、見出しの数字と文を計算し、画面と照合する。
  - 一覧の 155 行：順位・町丁目名・値（「12（3〜20）」「計算できません」）、並び（多い順・少ない順。同じ値は blocks.geojson の順。n = 0 は末尾）、横棒の長さ
  - 見出し：リード、「最小の中央値〜最大の中央値」、単位、「155 町丁目のうち、届く施設が 0 の町は N」
  - 凡例（#blocks-legend）の範囲の数と色、地図の町丁目の塗りの段階（凡例の色と一致、段階が上がるほど濃い緑、n = 0 は灰色）
  - 絞り込みの件数（区全体）、読み方の添え書き、並びのボタン
  - KotoApp.blockStats() の返す配列が、Python 側の計算と一致すること（実装の返す値を、独立の計算と突き合わせる）
条件：分数 5・10・15 × 絞り込み（全大区分／「子育て」だけ／大区分なし）× 並び（多い順・少ない順）、画面 1600×900・1280×720・390×844。
そのほか：キーボード（1 2 3、行の Enter）、行・地図の町丁目のクリックで主観視点へ移ること、ホバーの強調とツールチップ、
主観視点で東雲一丁目を選んでから入ると「いまの地点」の行が見える位置にあること、文字の大きさ、コンソールにエラーが出ないこと、
俯瞰視点・主観視点へ戻ったときに操作の帯と凡例が残らないこと、計算中の表示。
スクリーンショットは notes/shots7/check-*.png に保存する。
"""
import json
import math
import os
import re
import sys
from playwright.sync_api import sync_playwright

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
READING_NOTE = ("棒は町内に均等に置いた地点の中央値、線は最小〜最大です（住まいの位置ではありません）。区外の施設は数えていないので、区境の町は実際より少なく出ます。"
                "行を選ぶと、その町の代表点の主観視点に移ります（代表点の数は中央値と同じとは限りません）")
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
    zero = sum(1 for i in popd if med[i] == 0)
    allmax = max([s["max"] for s in stats if s["n"] > 0] or [0])      # 横棒の横軸の長さ：全町丁目（人口 0 も含む）の「最大」の最大値
    return {"valid": popd, "nopop": nopop, "na": na, "inval": na, "rank": rank, "desc": desc, "asc": asc,
            "maxMed": mx, "minMed": mn, "zero": zero, "npop": len(popd), "axisMax": allmax}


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
  const list = q('#blocks-list');
  const rows = qa('#blocks-list button.block-row').filter(vis).map((b) => ({
    key: b.dataset.key, text: norm(b.textContent), fs: minFs(b),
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
    return { text: norm(li.textContent), color, fs: minFs(li), cls: [li, ...li.querySelectorAll('*')].map((e) => (e.getAttribute('class') || '')).join(' ') };
  }) : [];
  const fills = qa('#layer-blocks path').map((p) => ({ key: p.__data__.properties.key, fill: getComputedStyle(p).fill, cls: p.getAttribute('class') }));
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
    bodyView: document.body.dataset.view, sw,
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
  let hl = null;
  if (h && h.getAttribute('display') !== 'none' && getComputedStyle(h).display !== 'none' && h.getAttribute('d')) {
    hl = paths.findIndex((p) => p.getAttribute('d') === h.getAttribute('d'));
  }
  return { hl, hov: paths.map((p, i) => p.classList.contains('is-hover') ? i : -1).filter((i) => i >= 0) };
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
    halves = [i for i in d["valid"] if not float(stats[i]["median"]).is_integer()]
    ok(f"{tag} {label}：中央値が整数でない町丁目（{len(halves)} 件）は小数第1位まで書く（例 {'、'.join(fnum(stats[i]['median']) for i in halves[:2]) or '該当なし'}）",
       all(squash(s["rows"][keys.index(BLOCKS[i]['key'])]["text"]).find(fnum(stats[i]["median"]) + "（") >= 0 for i in halves if BLOCKS[i]["key"] in keys), halves[:3])
    ok(f"{tag} {label}：並びのボタン（{SORT_LABELS['desc']}／{SORT_LABELS['asc']}）の文字と aria-pressed",
       s["sortDesc"] and s["sortAsc"] and s["sortDesc"]["text"] == SORT_LABELS["desc"] and s["sortAsc"]["text"] == SORT_LABELS["asc"]
       and s["sortDesc"]["pressed"] == ("true" if sort == "desc" else "false") and s["sortAsc"]["pressed"] == ("true" if sort == "asc" else "false"), (s["sortDesc"], s["sortAsc"]))

    # ---- 見出し（人が住む町丁目だけで数える）
    lead = "歩いて%d分で届く施設（町丁目ごとの中央値）" % minutes
    num = "%s〜%s" % (fnum(d["minMed"]), fnum(d["maxMed"]))
    sub = "人が住む %d 町丁目のうち、中央値が 0 の町は %d" % (d["npop"], d["zero"])
    ok(f"{tag} {label}：見出しのリード「{lead}」", s["lead"] is not None and squash(s["lead"]) == squash(lead), s["lead"])
    ok(f"{tag} {label}：見出しの数字は、人が住む町丁目の中央値の最小と最大「{num}」、単位「施設」", s["num"] is not None and squash(s["num"]) == squash(num) and s["unit"] == "施設", (s["num"], s["unit"]))
    ok(f"{tag} {label}：見出しの下の文「{sub}」（人が住む町丁目の数と、そのうち中央値が 0 の町丁目の数）", s["sub"] is not None and collapse(s["sub"]) == sub, s["sub"])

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
    ok(f"{tag} {label}：大区分が1つもないときの見出しに NaN・undefined が出ない", s["num"] is not None and not re.search(r"NaN|undefined|null", (s["num"] or "") + (s["sub"] or "")), (s["num"], s["sub"]))
    check_reading_note(c, label, s)


def check_reading_note(c, label, s):
    tag = c.tag
    ok(f"{tag} {label}：一覧の見出しは「{LIST_HEAD}」、その下（一覧の上）に読み方と前提の文を常に添える（14px 以上）",
       s["listHead"] == LIST_HEAD and s["noteText"] is not None and squash(s["noteText"]) == squash(READING_NOTE) and s["noteFs"] is not None and s["noteFs"] >= 14
       and s["headRect"] is not None and s["noteRect"] is not None and s["noteRect"]["t"] >= s["headRect"]["b"] - 1
       and (s["firstRowRect"] is None or s["noteRect"]["b"] <= s["firstRowRect"]["t"] + 1), (s["listHead"], s["noteText"], s["noteFs"]))


HALF_SPLIT = []     # 中央値が .5 で、実数のまま区切ると別の段に入る町丁目（整数部で決める規則の確認が、実際に効いた件数。最後に 1 件以上あることを確かめる）


def check_legend_and_fills(c, label, s, stats, d):
    tag = c.tag
    mx = d["maxMed"]
    items = s["legendItems"]
    na_item = next((x for x in items if NO_CALC in x["text"]), None)
    nopop_item = next((x for x in items if "人口 0" in x["text"]), None)
    levels = [x for x in items if x is not na_item and x is not nopop_item]
    ok(f"{tag} {label}：凡例（#blocks-legend）が地図の左下にあり、文字は 14px 以上", s["legendVisible"] and s["legendFs"] is not None and s["legendFs"] >= 14 and s["legendRect"] is not None
       and s["legendRect"]["l"] >= s["mapRect"]["l"] - 0.5 and s["legendRect"]["r"] <= s["mapRect"]["r"] + 0.5 and s["legendRect"]["b"] <= s["mapRect"]["b"] + 0.5 and s["legendRect"]["t"] >= s["mapRect"]["t"] - 0.5
       and (s["legendRect"]["l"] + s["legendRect"]["r"]) / 2 < (s["mapRect"]["l"] + s["mapRect"]["r"]) / 2 and (s["legendRect"]["t"] + s["legendRect"]["b"]) / 2 > (s["mapRect"]["t"] + s["mapRect"]["b"]) / 2,
       (s["legendRect"], s["mapRect"], s["legendFs"]))
    # 範囲の数：1段目「0」（中央値が 1 未満）、残りは 1 から最大値までを4等分（5 未満は 1 件刻みで、ある分の段だけ）
    exp = legend_ranges(mx)
    got = []
    for it in levels:
        m = re.match(r"^\s*(\d+)\s*(?:〜\s*(\d+))?\s*$", it["text"])   # 凡例の範囲は整数で書く
        got.append((float(m.group(1)), float(m.group(2)) if m.group(2) else float(m.group(1))) if m else None)
    fmt_r = lambda r: str(r[0]) if r[0] == r[1] else "%d〜%d" % r
    ok(f"{tag} {label}：凡例の範囲の数が、人が住む町丁目の中央値の最大 {fnum(mx)} から決めた区切りと一致（期待 {'、'.join(fmt_r(e) for e in exp)}）",
       got == [(float(a_), float(b_)) for a_, b_ in exp], ([x["text"] for x in levels], exp))
    ok(f"{tag} {label}：凡例に斜線＝「{NOPOP_LEGEND}」{'と、灰色＝「' + NO_CALC + '」' if d['na'] else '（「' + NO_CALC + '」は該当する町丁目がないので出さない）'}",
       nopop_item is not None and NOPOP_LEGEND in nopop_item["text"] and "is-nopop" in nopop_item["cls"] and ((na_item is not None) == bool(d["na"])), [x["text"] for x in items])
    cols = [rgb(it["color"]) for it in levels]
    mono = len(cols) >= 1 and all(len(x) == 3 for x in cols) and all(lum(cols[i]) > lum(cols[i + 1]) for i in range(len(cols) - 1))
    green = all(x[1] >= x[0] and x[1] >= x[2] for x in cols if len(x) == 3)
    ok(f"{tag} {label}：凡例の色は緑の濃淡で、段階が上がるほど濃く、1段目は白に近い色（明るさ {lum(cols[0]) if cols else 0:.2f}）", mono and green and bool(cols) and lum(cols[0]) >= 0.85, [it["color"] for it in levels])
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


# ---------------------------------------------------------------- 画面の構成

def check_structure(c, label):
    tag = c.tag
    s = c.read()
    sw = s["sw"]
    ok(f"{tag} {label}：切り替えの3つ目のボタン「{BTN_LABEL}」（id=btn-blocks、data-view=blocks、キーは 3）が押された状態、body の data-view も blocks",
       "blocks" in sw and sw["blocks"]["id"] == "btn-blocks" and sw["blocks"]["text"].startswith(BTN_LABEL) and sw["blocks"]["kbd"] == "3" and sw["blocks"]["pressed"] == "true"
       and sw["overview"]["pressed"] == "false" and sw["subjective"]["pressed"] == "false" and s["view"] == "blocks" and s["bodyView"] == "blocks" and list(sw.keys()) == ["overview", "subjective", "blocks"], (sw, s["view"], s["bodyView"]))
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

    # ---- 一覧の枠：幅 800px 以上ではパネルの残りの高さの中でスクロール、未満ではページ全体のスクロール
    lb = page.evaluate(LISTBOX)
    if not mobile:
        ok(f"{tag} 一覧はパネルの残りの高さの中でスクロール（枠 {lb.get('box')}）、パネルとページはスクロールしない、全体が見える行 {lb.get('fullyVisible')}",
           lb.get("box") is not None and lb["box"]["sh"] > lb["box"]["ch"] + 1 and lb["panel"]["sh"] <= lb["panel"]["ch"] + 1 and lb["doc"]["sh"] <= lb["doc"]["ih"] + 1 and lb["fullyVisible"] >= 1, lb)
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
    """キーボード：切り替えボタン（町丁目の比較を含む）、並びのボタン、一覧の行が Tab で移動でき、フォーカスが見える"""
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
    ok(f"{tag} Tab で、切り替えボタン（町丁目の比較を含む）と並びのボタンに移動でき、フォーカスが見える（outline か影）", all(n in seen and seen[n]["fv"] and (seen[n]["outline"] or seen[n]["shadow"]) for n in need), {n: seen.get(n) for n in need})
    page.keyboard.press("Tab")
    row = page.evaluate("""() => { const e = document.activeElement; if (!e || !e.classList.contains('block-row')) return null; const cs = getComputedStyle(e);
      return { key: e.dataset.key, outline: cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0, shadow: cs.boxShadow !== 'none', fv: e.matches(':focus-visible') }; }""")
    ok(f"{tag} Tab で並びのボタンの次は一覧の行に移り、フォーカスが見える", row is not None and row["fv"] and (row["outline"] or row["shadow"]), row)
    page.evaluate("document.activeElement && document.activeElement.blur()")
    c.settle(150)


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
            page.keyboard.press("3")
            c.settle(900)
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
    page.keyboard.press("3")
    c.settle(900)
    page.keyboard.press("1")
    c.settle(900)
    s = c.read()
    ok(f"{tag} 町丁目の比較 → 俯瞰（1）：操作の帯・凡例・町丁目の一覧が残らない", s["view"] == "overview" and s["bodyView"] == "overview" and not s["barVisible"] and not s["legendVisible"] and not s["listVisible"] and not s["waitVisible"], (s["view"], s["barVisible"], s["legendVisible"], s["listVisible"]))
    ok(f"{tag} 俯瞰に戻る：施設の点が描かれ、絞り込みは横棒つき（{s['facDrawn']} 点、横棒 {s['tracks']}）、地図の塗りは町丁目の比較の色ではない", s["facDrawn"] > 0 and s["tracks"] > 0 and len({f["fill"] for f in s["fills"]}) == 1, (s["facDrawn"], s["tracks"], len({f["fill"] for f in s["fills"]})))
    ok(f"{tag} 俯瞰に戻る：問いは俯瞰の問い、見出しの数字の位置・大きさは最初と同じ", s["sw"]["overview"]["pressed"] == "true" and s["sw"]["blocks"]["pressed"] == "false" and abs(page.evaluate("document.getElementById('headline-num').getBoundingClientRect().top - document.getElementById('panel').getBoundingClientRect().top") - head_over["top"]) < 0.5, s["whoText"])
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
    # 町丁目の比較ボタンのクリックでも入れる
    page.click("#btn-blocks")
    c.settle(900)
    s = c.read()
    ok(f"{tag} 「{BTN_LABEL}」ボタンのクリックでも入れる（凡例と帯が出る）", s["view"] == "blocks" and s["legendVisible"] and s["barVisible"] and s["listVisible"], (s["view"], s["legendVisible"], s["barVisible"]))
    page.click("#btn-overview")
    c.settle(700)
    s = c.read()
    ok(f"{tag} 「俯瞰視点」ボタンで戻ると帯・凡例が消える", s["view"] == "overview" and not s["barVisible"] and not s["legendVisible"], (s["view"], s["barVisible"], s["legendVisible"]))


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


# ---------------------------------------------------------------- 実行

def static_checks():
    with open(ROOT + "site/index.html", encoding="utf-8") as fp:
        html = fp.read()
    ok("index.html に id=\"btn-blocks\"（data-view=\"blocks\"）、id=\"blocks-list\"、id=\"blocks-legend\"、id=\"blocks-sort-desc\"、id=\"blocks-sort-asc\"（実装は app.js が作ってもよい。ここでは btn-blocks だけ必須）",
       'id="btn-blocks"' in html and 'data-view="blocks"' in html, "")


with sync_playwright() as p:
    static_checks()
    run(p, 1600, 900, "pc")
    run(p, 1280, 720, "md")
    run(p, 390, 844, "sp")
    check_na(p)
    check_computing(p)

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
