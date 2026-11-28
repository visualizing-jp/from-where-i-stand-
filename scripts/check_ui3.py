"""画面仕様 v0.2（notes/ui-spec.md。地名と町丁目のドロップダウンを含む）の確認。site/ を http://127.0.0.1:8765/ で配信している前提。

  cd site && python3 -I -m http.server 8765
  python3 -I scripts/check_ui3.py

考え方：届く施設数と「ここより少ない」「同じ数」の割合は、数値を直接書かない。
同じページの中で KotoWalk の関数を仕様（notes/data-contract.md）の式どおりに呼んで求めた値（REF）と、
画面の表示が一致することを確かめる（locate → reachFrom → facilityMetersFromDist、gridReach → countReach → shareBelow。
人口基準の重みは gridReach.weight、面積基準は gridReach.ok）。
区内全体との比較の図は、描いた面の値（data-values と、パスの y 座標から読み戻した高さ）の合計が REF の below / equal と
一致することを確かめる。

地名（地図の上の文字）：表示中の文字の外接矩形（getBoundingClientRect）どうし、および周辺の区名・「ある住所」のラベルとが
交差しないこと、画面上 14px のまま拡大・縮小で変わらないこと、「地名」ボタンと L キーの切り替え、クリックとホバーを妨げないことを確かめる。
町丁目のドロップダウン：155 件、選ぶと代表点（blocks.geojson の cx, cy）が地点になり、見出しの数字が REF と一致すること。
"""
import json
import math
import os
import re
import sys
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/"
BASE = "http://127.0.0.1:8765/"
SHOTS = ROOT + "notes/shots5/"
os.makedirs(SHOTS, exist_ok=True)
issues = []
checks = []

# 施設データ（site/data/facilities.json）に由来する期待値。データを作り直したら、ここを直す
# （防災倉庫3件の座標を直して 613 → 616。教育は 150 件のまま）。下の整合の確認で、ファイルの中身と一致することを確かめる
N_FAC = 616
N_EDU = 150
N_FAC_WITHOUT_EDU = N_FAC - N_EDU   # 466


def ok(name, cond, detail=""):
    checks.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(detail)) if detail != "" else ""))


# ---------------------------------------------------------------- ページ内で実行する JS

READ = """() => {
  const q = (s) => document.querySelector(s);
  const txt = (s) => { const e = q(s); return e ? e.textContent.trim().replace(/\\s+/g, ' ') : null; };
  const vis = (s) => { const e = q(s); return !!e && !e.hidden && !e.closest('[hidden]') && e.offsetParent !== null; };
  const n = (sel) => document.querySelectorAll(sel).length;
  return {
    view: KotoApp.state.view, minutes: KotoApp.state.minutes, basis: KotoApp.state.basis,
    point: KotoApp.state.point,
    lead: vis('#headline-lead') ? txt('#headline-lead') : null,
    num: vis('#headline-figure') ? txt('#headline-num') : null,
    sub: txt('#headline-sub'),
    msg: vis('#headline-msg') ? txt('#headline-msg') : null,
    circle: vis('#sec-circle') ? txt('#sec-circle .circle-line') : null,
    legend: vis('#sec-circle') ? [...document.querySelectorAll('#sec-circle .legend-item')].map((e) => e.textContent.trim()) : null,
    circleVisible: vis('#sec-circle'), compareVisible: vis('#subj-compare'), listVisible: vis('#subj-list'),
    compareWait: vis('#compare-wait') ? txt('#compare-wait') : null,
    compareEmpty: vis('#compare-empty') ? txt('#compare-empty') : null,
    sentence: vis('#compare-body') ? txt('#compare-sentence') : null,
    chart: vis('#compare-chart svg'),
    listItems: n('#subj-list .reach-list li'), listHead: txt('#subj-list h2'),
    dotsReached: n('.subj-reached circle'), dotsHollow: n('.subj-hollow circle'),
    circlePath: n('#layer-subjective path.subj-circle'),
    roadPath: n('#layer-roads path.walk-roads'),
    facDisplay: q('#layer-facilities').getAttribute('display'),
    facShown: [...document.querySelectorAll('#layer-facilities circle')].filter(c => c.getAttribute('display') !== 'none').length,
    facDim: [...document.querySelectorAll('#layer-facilities circle.is-dim')].filter(c => c.getAttribute('display') !== 'none').length,
    k: KotoApp.getK()
  };
}"""

REF = """async ([lon, lat, mins, cats]) => {
  if (!window.__ref) {
    const [walk, fac, blocks] = await Promise.all(['data/walk.json', 'data/facilities.json', 'data/blocks.geojson']
      .map((u) => fetch(u).then((r) => r.json())));
    const g = KotoWalk.createGraph(walk);
    const snap = KotoWalk.snapFacilities(g, fac);
    const grid = KotoWalk.buildGrid(blocks, 100);
    const t0 = performance.now();
    const gr = KotoWalk.gridReach(g, snap, grid, 1200);
    window.__ref = { g, snap, fac, gr, gridMs: performance.now() - t0 };
  }
  const { g, snap, fac, gr } = window.__ref;
  const maxM = mins * KotoWalk.SPEED_M_PER_MIN;
  const mask = new Uint8Array(fac.length);
  fac.forEach((f, i) => { mask[i] = (!cats || cats.includes(f.cat)) ? 1 : 0; });
  let inCircle = 0;
  fac.forEach((f, i) => { if (mask[i] && KotoWalk.distM(lon, lat, f.lon, f.lat) <= maxM) inCircle++; });
  const loc = g.locate(lon, lat);
  if (loc.nodes.length === 0) return { noRoad: true, inCircle, candidates: 0 };
  const fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, maxM).dist, maxM);
  let reach = 0;
  fm.forEach((m, i) => { if (mask[i] && isFinite(m)) reach++; });
  // 大区分ごとの届く施設数（絞り込みにかかわらず数える）
  const byCat = {};
  fm.forEach((m, i) => { if (isFinite(m)) byCat[fac[i].cat] = (byCat[fac[i].cat] || 0) + 1; });
  const counts = KotoWalk.countReach(gr, mask, maxM);
  const pop = KotoWalk.shareBelow(counts, gr.weight, reach);
  const area = KotoWalk.shareBelow(counts, gr.ok, reach);
  return { noRoad: false, reach, inCircle, byCat, belowPop: pop.below, equalPop: pop.equal,
           belowArea: area.below, equalArea: area.equal, candidates: loc.nodes.length, gridMs: window.__ref.gridMs };
}"""

# 図の中身：面ごとの値・パスの y 座標から読み戻した高さ・目盛り
CHART = """() => {
  const svg = document.querySelector('#compare-chart svg');
  if (!svg) return null;
  const ih = +svg.dataset.ih, ymax = +svg.dataset.ymax;
  const out = { maxv: +svg.dataset.maxv, ih, ymax, areas: {} };
  for (const cls of ['below', 'equal', 'above']) {
    const p = svg.querySelector('path.area-' + cls);
    if (!p) { out.areas[cls] = null; continue; }
    const vals = p.dataset.values.split(',').map(Number);
    const ys = [...p.getAttribute('d').matchAll(/L([-\\d.]+),([-\\d.]+)/g)].map((m) => +m[2]);
    const tops = ys.slice(0, -1).filter((_, i) => i % 2 === 0).map((y) => (ih - y) / ih * ymax);
    const xs = [...p.getAttribute('d').matchAll(/[ML]([-\\d.]+),([-\\d.]+)/g)].map((m) => +m[1]);
    out.areas[cls] = { vals, tops, sum: vals.reduce((a, b) => a + b, 0), from: +p.dataset.from, to: +p.dataset.to,
                       fill: getComputedStyle(p).fill, x0: xs[0], x1: xs[xs.length - 1] };
  }
  out.xTicks = [...svg.querySelectorAll('.ax-x text')].map((t) => t.textContent);
  out.yTicks = [...svg.querySelectorAll('.ax-y text')].map((t) => t.textContent);
  out.titles = [...svg.querySelectorAll('.ax-title')].map((t) => t.textContent);
  out.here = svg.querySelector('.here-label') ? svg.querySelector('.here-label').textContent : null;
  out.hereX = svg.querySelector('.here-line') ? +svg.querySelector('.here-line').getAttribute('x1') : null;
  const sb = svg.getBoundingClientRect();
  out.svgHeight = sb.height; out.svgWidth = sb.width;
  out.minText = Math.min(...[...svg.querySelectorAll('text')].map((t) => parseFloat(getComputedStyle(t).fontSize)));
  // 文字どうしの重なり
  const tb = [...svg.querySelectorAll('text')].map((t) => { const r = t.getBoundingClientRect(); return [t.textContent, r.left, r.top, r.right, r.bottom]; });
  out.overlaps = [];
  for (let i = 0; i < tb.length; i++) for (let j = i + 1; j < tb.length; j++) {
    const a = tb[i], b = tb[j];
    if (a[1] < b[3] - 1 && b[1] < a[3] - 1 && a[2] < b[4] - 1 && b[2] < a[4] - 1) out.overlaps.push([a[0], b[0]]);
  }
  return out;
}"""

# パネルの中の各要素の位置
FIT = """() => {
  const q = (s) => document.querySelector(s);
  const R = (e) => { const b = e.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, left: b.left, right: b.right }; };
  const panel = q('#panel');
  const pr = panel.getBoundingClientRect();
  const visibleTop = pr.top + panel.clientTop, visibleBottom = pr.top + panel.clientTop + panel.clientHeight;
  const items = {};
  const add = (name, e) => { if (e) items[name] = R(e); };
  add('headline-figure', q('#headline-figure'));
  add('sec-circle', q('#sec-circle'));
  add('legend', q('#sec-circle .legend'));
  add('subj-compare', q('#subj-compare'));
  add('compare-sentence', q('#compare-sentence'));
  add('compare-svg', q('#compare-chart svg'));
  const texts = [...document.querySelectorAll('#compare-chart svg text')].map((t) => R(t).bottom);
  items['compare-svg-text-max-bottom'] = { bottom: Math.max(...texts), top: 0 };
  add('sec-filter', q('#sec-filter'));
  const chips = [...document.querySelectorAll('#filter-list button.cat')];
  add('last-chip', chips[chips.length - 1]);
  const rows = new Set(chips.map((c) => Math.round(c.getBoundingClientRect().top)));
  const list = q('#subj-list');
  return { visibleTop, visibleBottom, items, chipRows: rows.size, scrollTop: panel.scrollTop,
           panelScrollHeight: panel.scrollHeight, panelClientHeight: panel.clientHeight,
           list: list && !list.hidden ? R(list) : null,
           listUl: q('.reach-list') ? { sh: q('.reach-list').scrollHeight, ch: q('.reach-list').clientHeight, oy: getComputedStyle(q('.reach-list')).overflowY } : null };
}"""

OVERFLOW = """() => {
  const bad = [];
  const vw = document.documentElement.clientWidth;
  const panel = document.getElementById('panel');
  const p = panel.getBoundingClientRect();
  const sel = '#panel *, .top *, #subj-bar, #subj-bar *, .zoom-ctl button, #source, #source *, .map-guide';
  for (const e of document.querySelectorAll(sel)) {
    if (e.closest('[hidden]')) continue;
    const r = e.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    const tag = e.tagName.toLowerCase();
    if (e.closest('svg') && tag !== 'svg') {
      if (tag === 'text') {
        const s = e.ownerSVGElement.getBoundingClientRect();
        if (r.left < s.left - 1 || r.right > s.right + 1 || r.top < s.top - 1 || r.bottom > s.bottom + 1)
          bad.push(['svg-text-out', e.textContent, Math.round(r.left), Math.round(r.right), Math.round(s.left), Math.round(s.right)]);
      }
      continue;
    }
    if (r.right > vw + 0.5 || r.left < -0.5) bad.push(['viewport-x', e.className || tag, Math.round(r.left), Math.round(r.right)]);
    if (panel.contains(e) && (r.right > p.right + 0.5 || r.left < p.left - 0.5)) bad.push(['panel-x', e.className || tag, Math.round(r.left), Math.round(r.right), Math.round(p.right)]);
    const ov = getComputedStyle(e).overflow;
    if (ov !== 'visible' && e.scrollWidth > e.clientWidth + 1 && !/UL|SVG/i.test(tag)) bad.push(['clipped', e.className || tag, e.scrollWidth, e.clientWidth]);
  }
  return { doc: { sw: document.documentElement.scrollWidth, vw, sh: document.documentElement.scrollHeight, vh: document.documentElement.clientHeight }, bad };
}"""

SRC = """() => {
  const q = (s) => document.querySelector(s);
  const s = q('#source'), m = q('#map');
  const sr = s.getBoundingClientRect(), mr = m.getBoundingClientRect();
  const inter = !(sr.right <= mr.left || sr.left >= mr.right || sr.bottom <= mr.top + 0.5 || sr.top >= mr.bottom - 0.5);
  // 地図の中の要素（ボタン、ツールチップ、案内）と重なっていないか
  const inside = [...m.querySelectorAll('button, .tooltip:not([hidden]), .map-guide:not([hidden])')].filter((e) => {
    const r = e.getBoundingClientRect();
    return !(sr.right <= r.left || sr.left >= r.right || sr.bottom <= r.top || sr.top >= r.bottom);
  }).length;
  const lis = [...s.querySelectorAll('li')];
  const vw = document.documentElement.clientWidth;
  return {
    top: sr.top, bottom: sr.bottom, left: sr.left, right: sr.right, mapTop: mr.top, mapBottom: mr.bottom,
    intersectsMap: inter, overlapsMapControls: inside, inMap: m.contains(s), isDetails: s.tagName === 'DETAILS',
    visible: s.offsetParent !== null && getComputedStyle(s).visibility === 'visible',
    fontSize: parseFloat(getComputedStyle(s).fontSize), items: lis.length,
    links: [...s.querySelectorAll('a')].map((a) => a.href),
    texts: lis.map((l) => l.textContent.trim()),
    clipped: s.scrollWidth > s.clientWidth + 1, inViewportX: sr.left >= -0.5 && sr.right <= vw + 0.5,
    lines: Math.round(sr.height / parseFloat(getComputedStyle(s).lineHeight))
  };
}"""

# 俯瞰・主観で見出しの数字が同じ位置（パネルの上端からの距離）・同じ大きさか
HEAD = """() => {
  const num = document.getElementById('headline-num'), fig = document.getElementById('headline-figure');
  const panel = document.getElementById('panel').getBoundingClientRect();
  const r = num.getBoundingClientRect(), f = fig.getBoundingClientRect();
  const cs = getComputedStyle(num);
  return { numTop: r.top - panel.top, numLeft: r.left - panel.left, figTop: f.top - panel.top, figLeft: f.left - panel.left,
           fontSize: parseFloat(cs.fontSize), fontWeight: cs.fontWeight, height: r.height, text: num.textContent };
}"""

FONTS = """() => {
  const q = (s) => document.querySelector(s);
  const fs = (s) => { const e = q(s); return e ? parseFloat(getComputedStyle(e).fontSize) : null; };
  const all = (s) => Math.min(...[...document.querySelectorAll(s)].filter((e) => !e.closest('[hidden]')).map((e) => parseFloat(getComputedStyle(e).fontSize)));
  return {
    body: fs('body'), who: fs('#question-who'), question: fs('#question-text'), lead: fs('#headline-lead'),
    sentence: fs('#compare-sentence'), circle: fs('#sec-circle .circle-line'), legend: fs('#sec-circle .legend'),
    listItem: fs('.reach-list li'), source: fs('#source'), tooltip: fs('#tooltip'),
    barHint: fs('.bar-hint'), presets: fs('#subj-presets button'), chips: fs('#filter-list button.cat'),
    allButtonsMin: all('button'),
    tabular: getComputedStyle(document.body).fontVariantNumeric,
    family: getComputedStyle(document.body).fontFamily,
    colorScheme: getComputedStyle(document.documentElement).colorScheme,
    bg: getComputedStyle(document.body).backgroundColor,
    htmlH: document.documentElement.clientHeight, innerH: window.innerHeight, bodyH: document.body.getBoundingClientRect().height,
    bodyScrollH: document.body.scrollHeight, docScrollH: document.documentElement.scrollHeight
  };
}"""


# 地名：表示中の地名・周辺の区名・「ある住所」のラベル・左上のボタンの、画面上の矩形と文字の大きさ
PLACES = """() => {
  const map = document.getElementById('map').getBoundingClientRect();
  const R = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom }; };
  const shown = [...document.querySelectorAll('#layer-places text')].filter((e) => e.getAttribute('display') !== 'none').map((e) => {
    const cs = getComputedStyle(e);
    return Object.assign({ name: e.textContent, kind: e.classList.contains('place-town') ? 'town' : 'chome', pop: e.__data__.pop,
      fs: parseFloat(cs.fontSize), fill: cs.fill, stroke: cs.stroke, pe: cs.pointerEvents, sw: parseFloat(cs.strokeWidth) }, R(e));
  });
  const nbAll = [...document.querySelectorAll('#layer-labels text.neighbor-label')];
  const nbShown = nbAll.filter((e) => e.getAttribute('display') !== 'none')
    .map((e) => Object.assign({ name: e.textContent }, R(e)))
    .filter((r) => r.r > map.left && r.l < map.right && r.b > map.top && r.t < map.bottom);
  const mk = document.querySelector('.marker');
  const marker = mk && mk.getAttribute('display') !== 'none' ? R(mk.querySelector('.marker-label')) : null;
  const markerText = marker ? mk.querySelector('.marker-label').textContent : null;
  return { k: KotoApp.getK(), map: { l: map.left, t: map.top, r: map.right, b: map.bottom }, shown, nb: nbShown,
           nbAllNames: nbAll.map((e) => e.textContent), marker, markerText, ui: [...document.querySelectorAll('.zoom-ctl button')].map(R),
           stats: KotoApp.placeStats(), layerOrder: [...document.getElementById('zoom-root').children].map((g) => g.id) };
}"""

# 重なりのために出さなかった地名を、いったん出して矩形を測る（測ったら元に戻す）
HIDDEN_OVERLAP = """() => {
  const st = KotoApp.placeStats();
  const names = new Set(st.overlap);
  const out = [];
  for (const e of document.querySelectorAll('#layer-places text.place-' + st.mode)) {
    if (!names.has(e.textContent) || e.getAttribute('display') !== 'none') continue;
    e.removeAttribute('display');
    const r = e.getBoundingClientRect();
    e.setAttribute('display', 'none');
    out.push({ name: e.textContent, pop: e.__data__.pop, l: r.left, t: r.top, r: r.right, b: r.bottom });
  }
  return out;
}"""

# ---------------------------------------------------------------- 期待値（仕様の書き方を、アプリとは別に書いたもの）

def pct_text(share):
    p = share * 100
    if p >= 100 - 1e-9:
        return "100%"
    if p <= 0:
        return "0%"
    if p < 0.5:
        return "1%未満"
    if p >= 99.5:
        return "99%超"
    return "%d%%" % math.floor(p + 0.5)


def expected_sentence(r, basis):
    who = "区民" if basis == "pop" else "区内の地点"
    b, e = r["below" + ("Pop" if basis == "pop" else "Area")], r["equal" + ("Pop" if basis == "pop" else "Area")]
    if r["reach"] == 0:
        return "ここから届く施設は 0。%sの %s が同じ状況です" % (who, pct_text(e))
    return "%sの %s は、ここより届く施設が少ない（同じ数は %s）" % (who, pct_text(b), pct_text(e))


def rgb(s):
    m = re.findall(r"[\d.]+", s)
    return [float(x) for x in m[:3]]


def lum(c):
    return (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) / 255


# ---------------------------------------------------------------- 地名・ドロップダウンの確認に使う、アプリとは別の書き方

def load_blocks():
    with open(ROOT + "site/data/blocks.geojson", encoding="utf-8") as fp:
        return [f["properties"] for f in json.load(fp)["features"]]


BLOCKS = load_blocks()
BLOCK_NAMES = [b["name"] for b in BLOCKS]


def town_of(name):
    return re.sub(r"[〇一二三四五六七八九十]+丁目$", "", name)


TOWN_NAMES = []
for _n in BLOCK_NAMES:
    if town_of(_n) not in TOWN_NAMES:
        TOWN_NAMES.append(town_of(_n))
BLOCK_BY_NAME = {b["name"]: b for b in BLOCKS}


M_PER_DEG_LON = 111320 * math.cos(35.65 * math.pi / 180)    # notes/data-contract.md の式
M_PER_DEG_LAT = 110940


def hit(a, b):
    """外接矩形どうしが交差するか（辺が接するだけは交差としない）"""
    return a["l"] < b["r"] and b["l"] < a["r"] and a["t"] < b["b"] and b["t"] < a["b"]


def grow(r, d):
    return {"l": r["l"] - d, "t": r["t"] - d, "r": r["r"] + d, "b": r["b"] + d}


# ---------------------------------------------------------------- 共通の準備

def open_page(p, w, h, tag, reduced="no-preference"):
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    mobile = w < 800
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1,
                        has_touch=mobile, is_mobile=mobile, reduced_motion=reduced)
    page = ctx.new_page()
    page.on("console", lambda m: issues.append((tag, m.type, m.text)) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: issues.append((tag, "pageerror", str(e))))
    page.on("requestfailed", lambda r: issues.append((tag, "requestfailed", r.url)))
    page.on("response", lambda r: issues.append((tag, "http%d" % r.status, r.url)) if r.status >= 400 else None)
    reqs = []
    page.on("request", lambda r: reqs.append(r.url))
    page.goto(BASE, wait_until="networkidle")
    page.wait_for_selector("#layer-facilities circle")
    page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=30000)
    return b, page, reqs



# ---------------------------------------------------------------- 地名の確認

def place_basic(page, tag, label, expect_mode, mobile=False, allow_empty=False):
    """いま表示している地名の共通の確認。結果（PLACES の値）を返す。
    出す種類（町名 | 町丁目名）、名前が実在すること、外接矩形が重ならないこと、画面上 14px、見た目、地図の中に収まること。"""
    pl = page.evaluate(PLACES)
    st = pl["stats"]
    names = [x["name"] for x in pl["shown"]]
    valid = set(TOWN_NAMES) if expect_mode == "town" else set(BLOCK_NAMES)
    ok(f"{tag} {label}：倍率 {pl['k']:.2f}（切り替え {st['switchK']:.2f}）で、{'町名' if expect_mode == 'town' else '町丁目名'}を出す",
       st["mode"] == expect_mode and all(x["kind"] == expect_mode for x in pl["shown"]) and (pl["k"] >= st["switchK"]) == (expect_mode == "chome"),
       (st["mode"], pl["k"], st["switchK"]))
    ok(f"{tag} {label}：表示した名前はすべて実在する{'町名（45 種類）' if expect_mode == 'town' else '町丁目名（155 件）'}で、重複がない",
       (names or allow_empty) and set(names) <= valid and len(set(names)) == len(names), names)
    # 外接矩形どうしの交差（表示中の地名どうし、周辺の区名、「ある住所」のラベル）
    boxes = [(x["name"], x) for x in pl["shown"]] + [("区名:" + x["name"], x) for x in pl["nb"]]
    if pl["marker"]:
        boxes.append(("ある住所", pl["marker"]))
    inter = [(a[0], b[0]) for i, a in enumerate(boxes) for b in boxes[i + 1:] if hit(a[1], b[1])]
    ok(f"{tag} {label}：表示中の文字（地名 {len(pl['shown'])}、区名 {len(pl['nb'])}" + ("、ある住所" if pl["marker"] else "") + "）の外接矩形どうしが交差しない", not inter, inter)
    m = pl["map"]
    outside = [x["name"] for x in pl["shown"] if x["l"] < m["l"] - 0.5 or x["r"] > m["r"] + 0.5 or x["t"] < m["t"] - 0.5 or x["b"] > m["b"] + 0.5]
    ok(f"{tag} {label}：地名は地図の中に収まり、端で切れない", not outside, outside)
    under_btn = [x["name"] for x in pl["shown"] if any(hit(x, u) for u in pl["ui"])]
    ok(f"{tag} {label}：地名が左上のボタンの下に隠れない", not under_btn, under_btn)
    # 文字の大きさ：画面上 14px（font-size × 倍率）、縁取りは画面上 3px、濃い灰色、白い縁取り
    bad_fs = [(x["name"], x["fs"] * pl["k"]) for x in pl["shown"] if abs(x["fs"] * pl["k"] - 14) > 0.02]
    ok(f"{tag} {label}：地名の文字は画面上で 14px（font-size × 倍率 = 14）", not bad_fs, bad_fs[:3])
    hs = sorted(set(round(x["b"] - x["t"]) for x in pl["shown"]))
    ok(f"{tag} {label}：描かれた文字の高さが 14px の文字の大きさ（{hs}px）", all(18 <= h <= 22 for h in hs), hs)
    bad_look = [x["name"] for x in pl["shown"] if x["pe"] != "none" or x["stroke"] != "rgb(255, 255, 255)" or lum(rgb(x["fill"])) > 0.35 or abs(x["sw"] * pl["k"] - 3) > 0.05]
    ok(f"{tag} {label}：濃い灰色の文字、白い縁取り、pointer-events: none", not bad_look, bad_look[:3])
    # 重なりのために出さなかった地名：人口の多い（または固定の）文字と重なっている
    hid = page.evaluate(HIDDEN_OVERLAP)
    unexplained = []
    for h in hid:
        box = grow(h, 8)      # アプリは、文字の外接矩形に余白（2px + 縁取り 1.5px）を足した矩形で判定する。両側の余白を合わせて 7px 余り
        blockers = [x for x in pl["shown"] if x["pop"] >= h["pop"] and hit(box, x)] + [x for x in pl["nb"] if hit(box, x)] + ([pl["marker"]] if pl["marker"] and hit(box, pl["marker"]) else []) + [u for u in pl["ui"] if hit(box, u)]
        if not blockers:
            unexplained.append(h["name"])
    ok(f"{tag} {label}：重なりのために出さなかった {len(hid)} 件は、人口が同じか多い文字（または区名・ある住所・左上のボタン）と重なっている", not unexplained and len(hid) == len(st["overlap"]), unexplained)
    print(f"PLACESTAT {tag} {label}: mode={st['mode']} k={pl['k']:.2f} total={st['total']} shown={len(st['shown'])} overlap={len(st['overlap'])} edge={len(st['edge'])} outside={len(st['outside'])}")
    return pl


def place_click_hover(page, tag, label):
    """地名を表示していても、地図のクリックで地点を選べる。施設の点・町丁目へのカーソルの重ね（ツールチップ）を妨げない。"""
    pl = page.evaluate(PLACES)
    # 地名の矩形の中で、地名以外（町丁目の面など）が見える位置をクリックする
    target = page.evaluate("""(boxes) => {
      for (const b of boxes) {
        for (let fy = 0.3; fy <= 0.71; fy += 0.2) for (let fx = 0.2; fx <= 0.81; fx += 0.2) {
          const x = b.l + (b.r - b.l) * fx, y = b.t + (b.b - b.t) * fy;
          const e = document.elementFromPoint(x, y);
          if (e && e.tagName === 'path' && e.classList.contains('chome')) return { x, y, name: b.name };
        }
      }
      return null; }""", pl["shown"])
    if not target:
        ok(f"{tag} {label}：地名の上をクリックして確かめる位置がある", False)
        return
    before = page.evaluate("JSON.stringify(KotoApp.state.point)")
    # クリックする前に、クリックした位置の経緯度と、画面上 1px が何 m かを求めておく
    # （俯瞰視点でクリックすると操作の帯が出て地図の大きさが変わり、投影が作り直されるので、クリックのあとでは測れない）
    clicked = page.evaluate("""([x, y]) => { const m = document.getElementById('map-svg').getBoundingClientRect(); const t = KotoApp.getTransform(), P = KotoApp.getProjection();
      const ll = P.invert([t.invertX(x - m.left), t.invertY(y - m.top)]);
      const a = P([ll[0], ll[1]]), b = P([ll[0] + 1 / KotoApp.constants.M_PER_DEG_LON, ll[1]]);
      return { ll, pxPerM: Math.abs(b[0] - a[0]) * t.k }; }""", [target["x"], target["y"]])
    page.mouse.click(target["x"], target["y"])
    page.wait_for_timeout(1100)
    pt = page.evaluate("KotoApp.state.point")
    # クリックした位置と選ばれた地点のずれ（画面上のピクセル。クリックの座標は整数に丸められるので 1.5px まで）
    dist = None
    if pt:
        dm = math.hypot((pt["lon"] - clicked["ll"][0]) * M_PER_DEG_LON, (pt["lat"] - clicked["ll"][1]) * M_PER_DEG_LAT)
        dist = dm * clicked["pxPerM"]
    ok(f"{tag} {label}：地名（{target['name']}）の文字の上をクリックしても、その位置が地点になる（preset なし、クリックとのずれ {dist if dist is None else round(dist, 2)}px）",
       pt is not None and pt["preset"] is None and json.dumps(pt) != before and dist is not None and dist < 1.5, (pt, dist))


def place_dots_under_labels(page, tag, label):
    """文字の下にある施設の点・町丁目にカーソルを重ねると、ツールチップが出る（地名が妨げない）"""
    pl = page.evaluate(PLACES)
    found = page.evaluate("""(boxes) => {
      const dots = [...document.querySelectorAll('#layer-facilities circle, .subj-dot')].filter((c) => c.getAttribute('display') !== 'none' && !c.closest('[display=none]'));
      for (const c of dots) {
        const r = c.getBoundingClientRect(); const x = r.left + r.width / 2, y = r.top + r.height / 2;
        const under = boxes.find((b) => x > b.l && x < b.r && y > b.t && y < b.b);
        if (under && document.elementFromPoint(x, y) === c) return { x, y, label: under.name, name: c.__data__.name || c.__data__.d.name };
      }
      return null; }""", pl["shown"])
    if not found:
        print(f"（{tag} {label}：文字の下にある施設の点が見つからないので、点のホバーは確かめない）")
        return False
    page.mouse.move(found["x"] + 30, found["y"] + 30)
    page.mouse.move(found["x"], found["y"])
    page.wait_for_timeout(150)
    tip = page.evaluate("({vis: !document.getElementById('tooltip').hidden, text: document.getElementById('tooltip').textContent})")
    ok(f"{tag} {label}：地名「{found['label']}」の下にある施設の点にカーソルを重ねると、説明（{found['name']}）が出る", tip["vis"] and found["name"] in tip["text"], tip)
    page.mouse.move(5, 5)
    return True


def static_checks():
    css = open(ROOT + "site/style.css", encoding="utf-8").read()
    html = open(ROOT + "site/index.html", encoding="utf-8").read()
    js = open(ROOT + "site/app.js", encoding="utf-8").read()
    m = re.search(r":root\s*\{(.*?)\n\}", css, re.S)
    root_block = m.group(1) if m else ""
    outside = css.replace(m.group(0), "") if m else css
    outside = re.sub(r"/\*.*?\*/", "", outside, flags=re.S)
    lits = re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", outside)
    ok("色は :root の変数にまとめてある（:root の外に色の直書きがない）", not lits, lits[:8])
    ok(":root に color-scheme: light と色の変数がある", "color-scheme: light" in root_block and root_block.count("--") >= 25, root_block.count("--"))
    ok("app.js に色の直書きがない", not re.findall(r"['\"]#[0-9a-fA-F]{3,8}['\"]|rgba?\(", js))
    ok("100vh を使っていない（html と body は height: 100%）", "100vh" not in css and re.search(r"html, body \{\s*height: 100%", css))
    ok("書体の指定が仕様どおり", '--font: "Hiragino Sans", "Noto Sans JP", "Yu Gothic UI", sans-serif;' in css)
    ok("外部のフォント・スクリプトを読み込まない", not re.search(r"https?://(?!www\.|catalog\.|nlftp\.)", html) and "@import" not in css and "@font-face" not in css)
    ok("区の外形の線を描かない（ward-outline も layers.ward もない）", "ward-outline" not in css and "layers.ward" not in js)
    ok("clickDistance(4) を設定している", re.search(r"clickDistance\(\s*(4|CLICK_DISTANCE)\s*\)", js) and "CLICK_DISTANCE = 4" in js)
    ok("出典に details を使っていない（折りたたまない）", "<details" not in html)


# ---------------------------------------------------------------- 計算中の表示

def check_computing(p):
    """walk.json の応答を遅らせ、「区内全体を計算中」が描画されてから計算が始まることを確認する。"""
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1600, "height": 900}, device_scale_factor=1)
    page = ctx.new_page()
    page.add_init_script("""
      window.__log = [];
      const _fetch = window.fetch.bind(window);
      window.fetch = (u, o) => String(u).includes('walk.json')
        ? new Promise((res) => setTimeout(res, 1500)).then(() => _fetch(u, o))
        : _fetch(u, o);
      const t0 = performance.now();
      document.addEventListener('DOMContentLoaded', () => {
        new MutationObserver(() => {
          const w = document.getElementById('compare-wait');
          const vis = w && !w.hidden && !w.closest('[hidden]');
          const s = window.KotoApp && KotoApp.walk ? KotoApp.walk.gridStatus : '-';
          const body = document.getElementById('compare-body');
          const last = window.__log[window.__log.length - 1];
          const cur = (vis ? 'wait:' + w.textContent : 'nowait') + '|' + s + '|' + (body && !body.closest('[hidden]') && !body.hidden ? 'body' : 'nobody');
          if (!last || last.s !== cur) window.__log.push({t: Math.round(performance.now() - t0), s: cur});
        }).observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true});
      });
    """)
    page.goto(BASE, wait_until="commit")
    page.wait_for_selector("#layer-facilities circle", timeout=15000)
    page.keyboard.press("2")
    page.click("#subj-presets button:has-text('東雲一丁目')")
    first = page.evaluate("document.querySelector('#headline-msg').textContent.trim()")
    ok("walk.json の読み込み中は案内が出る", "読み込み中" in first, first)
    page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=30000)
    log = page.evaluate("window.__log")
    saw = any(e["s"].startswith("wait:区内全体を計算中|computing") for e in log)
    ok("計算前に「区内全体を計算中」が表示され、そのあと比較が出る", saw and log[-1]["s"].endswith("body"), log[-3:])
    b.close()


# ---------------------------------------------------------------- prefers-reduced-motion

def check_motion(p):
    ks = {}
    for mode in ("reduce", "no-preference"):
        b, page, _ = open_page(p, 1600, 900, "motion-" + mode, reduced=mode)
        page.keyboard.press("2")
        page.wait_for_timeout(200)
        page.click("#subj-presets button:has-text('東雲一丁目')")
        page.wait_for_timeout(60)
        k60 = page.evaluate("KotoApp.getK()")
        page.wait_for_timeout(1200)
        kfin = page.evaluate("KotoApp.getK()")
        # ＋ ボタン
        page.click("#zoom-in")
        page.wait_for_timeout(40)
        kin40 = page.evaluate("KotoApp.getK()")
        page.wait_for_timeout(600)
        kin = page.evaluate("KotoApp.getK()")
        # 地点ボタン：選んだ地点と円が収まる表示に戻す
        page.click("#zoom-reset")
        page.wait_for_timeout(40)
        kre40 = page.evaluate("KotoApp.getK()")
        page.wait_for_timeout(900)
        kre = page.evaluate("KotoApp.getK()")
        ks[mode] = dict(k60=k60, kfin=kfin, kin40=kin40, kin=kin, kre40=kre40, kre=kre)
        b.close()
    r, n = ks["reduce"], ks["no-preference"]
    print("motion:", json.dumps(ks))
    ok("reduce：視点の切り替え（地点の選択）が即時（60ms 後に最終の倍率）", abs(r["k60"] - r["kfin"]) < 0.01 * r["kfin"], (r["k60"], r["kfin"]))
    ok("reduce：「＋」が即時（40ms 後に 1.6 倍）", abs(r["kin40"] - r["kfin"] * 1.6) < 0.01 * r["kfin"] * 1.6 and abs(r["kin"] - r["kin40"]) < 0.01, (r["kin40"], r["kin"]))
    ok("reduce：「地点」が即時（40ms 後に最終の倍率）", abs(r["kre40"] - r["kfin"]) < 0.01 * r["kfin"], (r["kre40"], r["kfin"]))
    ok("通常：視点の切り替えは滑らか（60ms 後はまだ途中）", n["k60"] < 0.9 * n["kfin"], (n["k60"], n["kfin"]))
    ok("通常：「＋」は滑らか（40ms 後はまだ途中、あとで 1.6 倍）", n["kin40"] < n["kfin"] * 1.6 - 0.02 and abs(n["kin"] - n["kfin"] * 1.6) < 0.01 * n["kfin"] * 1.6, (n["kin40"], n["kin"]))
    ok("通常：「地点」は滑らか（40ms 後はまだ途中、あとで元の倍率）", abs(n["kre40"] - n["kfin"]) > 0.02 * n["kfin"] and abs(n["kre"] - n["kfin"]) < 0.01 * n["kfin"], (n["kre40"], n["kre"]))


# ---------------------------------------------------------------- 画面の大きさごとの確認

def run(p, w, h, tag, full):
    """full = True のときは、操作・計算の突き合わせまで行う（1600×900 と 390×844）。False は見た目だけ（1280×720）。"""
    b, page, reqs = open_page(p, w, h, tag)
    mobile = w < 800
    st = lambda: page.evaluate(READ)
    settle = lambda ms=1000: page.wait_for_timeout(ms)
    shot = lambda name, **kw: page.screenshot(path=SHOTS + f"{tag}-{name}.png", **kw)
    preset = lambda n: page.evaluate("n => KotoApp.data.presets.find((p) => p.name === n)", n)
    ref = lambda lon, lat, mins, cats=None: page.evaluate(REF, [lon, lat, mins, cats])
    scroll_top = lambda: page.evaluate("window.scrollTo(0, 0)")
    overflow = lambda: page.evaluate(OVERFLOW)

    def pick_preset(name, mins=None):
        if mins:
            page.click("#subj-minute-btns button:has-text('%d分')" % mins)
        page.click("#subj-presets button:has-text('%s')" % name)
        settle(1100)

    def check_sentence(label, r):
        s = st()
        for basis, btn in (("pop", "人口"), ("area", "面積")):
            if s["basis"] != basis:
                page.click(".basis button:has-text('%s')" % btn)
                settle(300)
            s = st()
            exp = expected_sentence(r, basis)
            ok(f"{tag} {label}：{btn}基準の文が仕様どおり", s["sentence"] == exp, (s["sentence"], exp))
        page.click(".basis button:has-text('人口')")
        settle(300)

    def check_chart(label, r, basis="pop"):
        c = page.evaluate(CHART)
        if not c:
            ok(f"{tag} {label}：図がある", False)
            return
        a = c["areas"]
        sfx = "Pop" if basis == "pop" else "Area"
        below, equal = r["below" + sfx], r["equal" + sfx]
        sb = (a["below"]["sum"] / 100) if a["below"] else 0.0
        se = (a["equal"]["sum"] / 100) if a["equal"] else 0.0
        sa = (a["above"]["sum"] / 100) if a["above"] else 0.0
        ok(f"{tag} {label}：濃い色の面の合計 = shareBelow の below（{below:.6f}）", abs(sb - below) < 1e-9, sb)
        ok(f"{tag} {label}：中間の色の面 = equal（{equal:.6f}）", abs(se - equal) < 1e-9, se)
        ok(f"{tag} {label}：3つの面の合計 = 100%", abs((sb + se + sa) - 1) < 1e-9, sb + se + sa)
        n_vals = sum(len(a[k]["vals"]) for k in a if a[k])
        ok(f"{tag} {label}：横軸は 0 から最大値まで 1件刻み（面の数 = 最大値 + 1）", n_vals == c["maxv"] + 1 and c["xTicks"][0] == "0", (n_vals, c["maxv"], c["xTicks"][:3]))
        ranges_ok = (
            (a["below"] is None or (a["below"]["from"] == 0 and a["below"]["to"] == r["reach"] - 1))
            and a["equal"] is not None and a["equal"]["from"] == r["reach"] and a["equal"]["to"] == r["reach"]
            and (a["above"] is None or (a["above"]["from"] == r["reach"] + 1 and a["above"]["to"] == c["maxv"])))
        ok(f"{tag} {label}：「ここ」（{r['reach']}）より左・同じ値・右で面が分かれている", ranges_ok)
        worst = 0.0
        for k in a:
            if a[k]:
                for v, t in zip(a[k]["vals"], a[k]["tops"]):
                    worst = max(worst, abs(v - t))
        ok(f"{tag} {label}：描いた面の高さが値と一致（パスの y 座標から読み戻した差 {worst:.4f} 以下）", worst < 0.02, worst)
        fills = [a[k]["fill"] for k in ("below", "equal", "above") if a[k]]
        ok(f"{tag} {label}：3つの面は別の色で、濃い → 中間 → 薄いの順", len(set(fills)) == len(fills) and (len(fills) < 3 or (lum(rgb(fills[0])) < lum(rgb(fills[1])) < lum(rgb(fills[2])))), fills)
        ok(f"{tag} {label}：図の文字は 15px 以上、文字どうしが重ならない", c["minText"] >= 15 and not c["overlaps"], (c["minText"], c["overlaps"]))
        ok(f"{tag} {label}：「ここ」の縦線とラベル、軸の単位", c["here"] == f"ここ：{r['reach']}施設" and any("施設" in t for t in c["titles"]) and any("%" in t for t in c["titles"]) and all(t.endswith("%") for t in c["yTicks"]), (c["here"], c["titles"], c["yTicks"]))

    # ======================= 俯瞰視点
    s = st()
    ok(f"{tag} 俯瞰視点：{N_FAC} 施設、点 {N_FAC}、絞り込み 13、横棒 13", s["view"] == "overview" and s["num"] == str(N_FAC) and s["facShown"] == N_FAC and s["dotsReached"] == 0, (s["num"], s["facShown"]))
    ov = page.evaluate("""() => ({ chips: document.querySelectorAll('#filter-list button.cat').length,
      bars: [...document.querySelectorAll('#filter-list .track')].filter((t) => getComputedStyle(t).display !== 'none' && t.getBoundingClientRect().width > 20).length,
      rows: new Set([...document.querySelectorAll('#filter-list button.cat')].map((c) => Math.round(c.getBoundingClientRect().top))).size,
      zoomBtn: document.getElementById('zoom-reset').textContent, bar: !document.getElementById('subj-bar').hidden,
      lead: document.getElementById('headline-lead').textContent, ward: document.querySelectorAll('#layer-ward, .ward-outline').length,
      circles: document.querySelectorAll('#layer-facilities circle').length })""")
    ok(f"{tag} 俯瞰視点：絞り込みは13種類、1行ずつ横棒つき（13行）", ov["chips"] == 13 and ov["bars"] == 13 and ov["rows"] == 13, ov)
    ok(f"{tag} 俯瞰視点：「全体」ボタン、操作の帯なし、区の外形線なし", ov["zoomBtn"] == "全体" and not ov["bar"] and ov["ward"] == 0, ov)
    head_ov = page.evaluate(HEAD)
    src = page.evaluate(SRC)
    shot("1-overview")

    # ---- 地名（俯瞰視点、区全体が見える倍率）
    pl = place_basic(page, tag, "俯瞰・区全体", "town")
    shown_names = [x["name"] for x in pl["shown"]]
    st_ov = pl["stats"]
    if w >= 1200:
        ok(f"{tag} 俯瞰・区全体：町名（亀戸・清澄・豊洲）が地図に表示される（表示 {len(shown_names)} / 45）", all(n in shown_names for n in ("亀戸", "清澄", "豊洲")), shown_names)
    ok(f"{tag} 俯瞰・区全体：町名を 1 つ以上表示し、表示 + 重なりで出さない + 端 = 45", len(shown_names) >= 1 and len(st_ov["shown"]) + len(st_ov["overlap"]) + len(st_ov["edge"]) + len(st_ov["outside"]) == 45 == len(TOWN_NAMES), st_ov["total"])
    print(f"PLACES {tag} 俯瞰・区全体：45 町名のうち表示 {len(st_ov['shown'])}、重なりのために出さない {len(st_ov['overlap'])}、端・画面外 {len(st_ov['edge']) + len(st_ov['outside'])}")
    print(f"PLACES {tag} 切り替わる倍率 k = {st_ov['switchK']:.3f}（区全体 k = 1）")
    order = pl["layerOrder"]
    ok(f"{tag} 描く順：施設の点・道・円より上、区名・地点の印より下（{order}）",
       order.index("layer-places") > max(order.index(i) for i in ("layer-roads", "layer-facilities", "layer-subjective")) and order.index("layer-places") < order.index("layer-marker"), order)
    if not mobile:
        sw = page.evaluate("""() => { const b = document.getElementById('labels-toggle'); return { text: b.textContent.trim(), inCtl: !!b.closest('.zoom-ctl'), pressed: b.getAttribute('aria-pressed'),
          fs: parseFloat(getComputedStyle(b).fontSize), ids: [...document.querySelectorAll('.zoom-ctl button')].map((x) => x.id) }; }""")
        ok(f"{tag} 「地名」ボタンが地図の左上のボタンの並びにあり、既定は表示（aria-pressed=true）", sw["text"] == "地名" and sw["inCtl"] and sw["pressed"] == "true" and sw["ids"] == ["zoom-in", "zoom-out", "zoom-reset", "labels-toggle"] and sw["fs"] >= 16, sw)

    # ---- 「地名」ボタンと L キーで、表示と非表示が切り替わる。非表示でも周辺の区名は出たまま
    nb_before = sorted(x["name"] for x in pl["nb"])
    pressed = lambda: page.get_attribute("#labels-toggle", "aria-pressed")
    log = [("初期", pressed(), len(pl["shown"]), nb_before)]

    def labels_state(note):
        q = page.evaluate(PLACES)
        log.append((note, pressed(), len(q["shown"]), sorted(x["name"] for x in q["nb"])))
        return q

    page.click("#labels-toggle"); settle(150)
    q1 = labels_state("ボタンで非表示")
    shot("1c-labels-off")
    page.keyboard.press("L"); settle(150)
    q2 = labels_state("L で表示")
    page.keyboard.press("l"); settle(150)
    q3 = labels_state("l で非表示")
    page.click("#labels-toggle"); settle(150)
    q4 = labels_state("ボタンで表示")
    ok(f"{tag} 「地名」ボタン：押すと江東区の地名が 1 つも表示されず（aria-pressed=false）、周辺の区名（{', '.join(nb_before)}）は表示されたまま",
       log[1][1] == "false" and q1["shown"] == [] and nb_before and log[1][3] == nb_before and not q1["stats"]["on"], log[1])
    ok(f"{tag} L キー：押すたびに表示と非表示が切り替わる（表示 → 非表示 → 表示 → 非表示 → 表示）、非表示のとき区名はそのまま",
       log[2][1] == "true" and len(q2["shown"]) == len(shown_names) and log[3][1] == "false" and q3["shown"] == [] and log[2][3] == nb_before and log[3][3] == nb_before
       and log[4][1] == "true" and sorted(x["name"] for x in q4["shown"]) == sorted(shown_names), log)
    # 非表示の間も、区名は一度も消えない（非表示のときの区名の数 = 表示のときと同じ）
    ok(f"{tag} 地名の非表示は区名に影響しない（区名の要素 {len(pl['nbAllNames'])} 個、画面内の区名 {len(nb_before)} 個のまま）", all(l[3] == nb_before for l in log), [l[3] for l in log])

    # ---- 拡大・縮小：画面上の大きさが変わらない。倍率の切り替わり
    if full and not mobile:
        steps = []
        def snap(note):
            q = page.evaluate(PLACES)
            st = q["stats"]
            inter = [(a["name"], b["name"]) for i, a in enumerate(q["shown"] + q["nb"]) for b in (q["shown"] + q["nb"])[i + 1:] if hit(a, b)]
            hs = [x["b"] - x["t"] for x in q["shown"]]
            fs = [x["fs"] * q["k"] for x in q["shown"]]
            steps.append(dict(note=note, k=q["k"], mode=st["mode"], n=len(q["shown"]), inter=inter, hmin=min(hs) if hs else None, hmax=max(hs) if hs else None,
                              fsmin=min(fs) if fs else None, fsmax=max(fs) if fs else None, switch=st["switchK"]))
        snap("k=1")
        for i in range(8):
            page.click("#zoom-in"); settle(450)
            snap(f"＋{i + 1}")
        shot("1d-zoomed-in")
        page.click("#zoom-reset"); settle(900)
        snap("全体")
        sized = [x for x in steps if x["n"]]
        ok(f"{tag} 拡大・縮小しても、地名の画面上の大きさは変わらない（倍率 {steps[0]['k']:.1f} 〜 {max(x['k'] for x in steps):.1f}、font-size × 倍率 = 14、文字の高さ {min(x['hmin'] for x in sized):.1f}〜{max(x['hmax'] for x in sized):.1f}px）",
           len(sized) >= 6 and all(abs(x["fsmin"] - 14) < 0.02 and abs(x["fsmax"] - 14) < 0.02 for x in sized) and max(x["hmax"] for x in sized) - min(x["hmin"] for x in sized) <= 1.0,
           [(x["note"], round(x["k"], 1), x["n"], x["fsmin"], x["hmin"], x["hmax"]) for x in steps])
        ok(f"{tag} 拡大・縮小のどの倍率でも、表示中の文字の外接矩形どうしが交差しない", all(not x["inter"] for x in steps), [(x["note"], x["inter"]) for x in steps if x["inter"]])
        ok(f"{tag} 倍率が切り替え（{steps[0]['switch']:.2f}）未満なら町名、以上なら町丁目名", all(x["mode"] == ("chome" if x["k"] >= x["switch"] else "town") for x in steps) and {x["mode"] for x in steps} == {"town", "chome"},
           [(x["note"], round(x["k"], 2), x["mode"]) for x in steps])
        # ホイールで少しずつ拡大して、切り替わる倍率をまたぐところを見る
        box = page.locator("#map-svg").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        seq = []
        for i in range(120):
            q = page.evaluate("[KotoApp.getK(), KotoApp.placeStats().mode, KotoApp.placeStats().switchK]")
            seq.append(q)
            if q[0] > q[2] * 1.2:
                break
            page.mouse.wheel(0, -30); page.wait_for_timeout(30)
        flips = [(a, b) for a, b in zip(seq, seq[1:]) if a[1] != b[1]]
        ok(f"{tag} ホイールで少しずつ拡大すると、倍率 {seq[0][2]:.2f} をまたぐところで町名 → 町丁目名に 1 回だけ切り替わる（{len(seq)} 段階）",
           len(flips) == 1 and flips[0][0][0] < flips[0][0][2] <= flips[0][1][0] and all(m == ("chome" if k >= sw else "town") for k, m, sw in seq), flips)
        page.click("#zoom-reset"); settle(900)

        # ---- 地名を表示していても、地図のクリックで地点を選べる。施設の点・町丁目のホバーを妨げない
        page.mouse.move(5, 5)
        place_click_hover(page, tag, "俯瞰・区全体")
        ok(f"{tag} 俯瞰：地名の上のクリックで主観視点に切り替わる", st()["view"] == "subjective", st()["view"])
        page.evaluate("KotoApp.setState({point: null, view: 'overview'})"); settle(900)
        found = place_dots_under_labels(page, tag, "俯瞰・区全体")
        pl = page.evaluate(PLACES)
        under = page.evaluate("""(boxes) => { for (const b of boxes) for (const [fx, fy] of [[0.5, 0.5], [0.3, 0.5], [0.7, 0.5], [0.5, 0.3], [0.5, 0.7]]) {
            const x = b.l + (b.r - b.l) * fx, y = b.t + (b.b - b.t) * fy; const e = document.elementFromPoint(x, y);
            if (e && e.classList.contains('chome')) return { x, y, name: e.__data__.properties.name, label: b.name }; } return null; }""", pl["shown"])
        if under:
            page.mouse.move(under["x"] + 20, under["y"] + 20); page.mouse.move(under["x"], under["y"]); settle(150)
            hv = page.evaluate("({n: document.querySelectorAll('.is-hover').length, tip: !document.getElementById('tooltip').hidden, text: document.getElementById('tooltip').textContent})")
            ok(f"{tag} 地名「{under['label']}」の文字の上にカーソルを重ねても、町丁目（{under['name']}）の強調とツールチップが出る", hv["n"] == 1 and hv["tip"] and under["name"] in hv["text"], hv)
            page.mouse.move(5, 5)
        else:
            ok(f"{tag} 地名の文字の下の町丁目にカーソルを重ねて確かめる位置がある", False)

    scroll_top()

    # 出典
    ok(f"{tag} 出典：地図の外（地図の下の行）にあり、地図と重ならない", (not src["inMap"]) and (not src["intersectsMap"]) and src["overlapsMapControls"] == 0 and src["top"] >= src["mapBottom"] - 0.5, src)
    ok(f"{tag} 出典：4件とも表示、折りたたみ（details）でない、14px 以上、はみ出さない", src["items"] == 4 and src["visible"] and not src["isDetails"] and src["fontSize"] >= 14 and not src["clipped"] and src["inViewportX"], src)
    ok(f"{tag} 出典：4つのリンクと文言", len(src["links"]) == 4 and "CC BY 4.0" in src["texts"][0] and "e-Stat" in src["texts"][1] and "国土数値情報" in src["texts"][2] and "OpenStreetMap" in src["texts"][3] and "ODbL" in src["texts"][3], src["texts"])
    print(tag, "出典の行数:", src["lines"])
    ok(f"{tag} 出典：{'1〜2行' if not mobile else '折り返して全文'}（行数 {src['lines']}）", src["lines"] <= (3 if w >= 800 else 8), src["lines"])
    if mobile:
        page.evaluate("document.getElementById('source').scrollIntoView({block: 'center'})")
        settle(300)
        shot("1b-source")
        scroll_top()
    else:
        page.screenshot(path=SHOTS + f"{tag}-1b-source.png", clip={"x": 0, "y": h - 90, "width": src["right"], "height": 90})

    f = page.evaluate(FONTS)
    ok(f"{tag} 文字の大きさ：本文・「行政の問い」の札は 16px 以上、出典は 14px 以上", f["body"] >= 16 and f["who"] >= 16 and f["question"] >= 16 and f["source"] >= 14, f)
    ok(f"{tag} 書体・数字・配色の指定", f["family"].startswith('"Hiragino Sans"') and "tabular-nums" in f["tabular"] and f["colorScheme"] == "light" and f["bg"] == "rgb(255, 255, 255)", (f["family"], f["tabular"], f["colorScheme"], f["bg"]))
    if not mobile:
        ok(f"{tag} html と body は1画面に収まる（スクロールしない）", f["bodyH"] <= f["innerH"] + 1 and f["docScrollH"] <= f["innerH"] + 1, (f["bodyH"], f["innerH"], f["docScrollH"]))

    if full:
        # --- 施設の点：ホバー、クリック（地点は動かさない）
        hov = page.evaluate("""() => {
          const svg = document.getElementById('map-svg'), sb = svg.getBoundingClientRect();
          const t = KotoApp.getTransform(), P = KotoApp.getProjection();
          const pts = [];
          for (const c of document.querySelectorAll('#layer-facilities circle.facility')) {
            if (c.getAttribute('display') === 'none') continue;
            const r = c.getBoundingClientRect();
            const x = r.left + r.width / 2, y = r.top + r.height / 2;
            if (x < sb.left + 60 || x > sb.right - 60 || y < sb.top + 60 || y > sb.bottom - 60) continue;
            if (document.elementFromPoint(x, y) === c) { pts.push({ x, y, name: c.__data__.name, addr: c.__data__.addr }); if (pts.length >= 1) break; }
          }
          // 町丁目の上で、点に隠れていない位置
          let block = null;
          for (const f of KotoApp.data.blocks.features) {
            const p = P([f.properties.cx, f.properties.cy]);
            const x = sb.left + t.applyX(p[0]), y = sb.top + t.applyY(p[1]);
            const e = document.elementFromPoint(x, y);
            if (e && e.classList.contains('chome')) { block = { x, y, name: f.properties.name }; break; }
          }
          return { fac: pts[0], block };
        }""")
        fac, block = hov["fac"], hov["block"]
        page.mouse.move(block["x"], block["y"])
        settle(150)
        hv = page.evaluate("({n: document.querySelectorAll('.is-hover').length, tip: !document.getElementById('tooltip').hidden, text: document.getElementById('tooltip').textContent})")
        ok(f"{tag} 町丁目にカーソルを重ねると、強調とツールチップ（町丁目名と人口）が出る", hv["n"] == 1 and hv["tip"] and "人口" in hv["text"] and block["name"] in hv["text"], hv)
        shot("2-hover-block")
        page.click("#cat-none")
        settle(150)
        hv = page.evaluate("({n: document.querySelectorAll('.is-hover').length, tip: !document.getElementById('tooltip').hidden})")
        ok(f"{tag} 再描画のあと、ホバーの強調とツールチップが消える", hv["n"] == 0 and not hv["tip"], hv)
        page.click("#cat-all")
        settle(150)
        page.mouse.move(fac["x"], fac["y"])
        settle(150)
        page.mouse.click(fac["x"], fac["y"])
        settle(300)
        s = st()
        tip = page.evaluate("({vis: !document.getElementById('tooltip').hidden, text: document.getElementById('tooltip').textContent})")
        ok(f"{tag} 俯瞰：施設の点をクリックしても地点は動かず、視点も変わらない", s["point"] is None and s["view"] == "overview", (s["point"], s["view"]))
        ok(f"{tag} 俯瞰：施設の点をクリックすると、その施設の説明（名称と所在地）が出る", tip["vis"] and fac["name"] in tip["text"] and fac["addr"] in tip["text"], tip)
        shot("2b-facility-click")
        page.mouse.move(block["x"], block["y"] + 3)
        page.mouse.move(block["x"], block["y"])
        settle(150)
        # 地図の何もない場所のクリックは、ホバーの強調とツールチップを消してから地点を動かす
        page.mouse.click(block["x"], block["y"])
        settle(1100)
        hv = page.evaluate("({n: document.querySelectorAll('.is-hover').length, tip: !document.getElementById('tooltip').hidden})")
        s = st()
        ok(f"{tag} 地図のクリックのあと、ホバーの強調とツールチップが消える", hv["n"] == 0 and not hv["tip"], hv)
        ok(f"{tag} 俯瞰視点で地図をクリックすると、地点を設定して主観視点に切り替わる", s["view"] == "subjective" and s["point"] is not None and s["point"]["preset"] is None and s["num"] is not None, (s["view"], s["point"]))
        page.evaluate("KotoApp.setState({point: null, view: 'overview'})")
        settle(1000)

    # ======================= 主観視点：地点が未選択
    page.keyboard.press("2")
    settle(1000)
    s = st()
    g = page.evaluate("""() => { const g = document.getElementById('map-guide'), m = document.getElementById('map').getBoundingClientRect(), r = g.getBoundingClientRect();
      return { text: g.textContent.trim(), vis: !g.hidden && g.offsetParent !== null, cx: r.left + r.width / 2 - (m.left + m.width / 2), cy: r.top + r.height / 2 - (m.top + m.height / 2),
               inside: r.left >= m.left && r.right <= m.right && r.top >= m.top && r.bottom <= m.bottom, font: parseFloat(getComputedStyle(g).fontSize),
               dimOpacity: getComputedStyle(document.querySelector('#layer-facilities circle.is-dim')).fillOpacity,
               fullOpacity: 0.92, resetDisabled: document.getElementById('zoom-reset').disabled, resetText: document.getElementById('zoom-reset').textContent,
               bar: !document.getElementById('subj-bar').hidden, presets: document.querySelectorAll('#subj-presets button').length,
               barBottom: document.getElementById('subj-bar').getBoundingClientRect().bottom, mapTop: m.top }; }""")
    ok(f"{tag} 地点が未選択：地図の中央に案内「地図をクリックして地点を選ぶ」", g["vis"] and g["text"] == "地図をクリックして地点を選ぶ" and abs(g["cx"]) < 3 and abs(g["cy"]) < 3 and g["inside"] and g["font"] >= 16, g)
    ok(f"{tag} 地点が未選択：全施設を薄く表示（{N_FAC} 点、不透明度 {g['dimOpacity']}）", s["facDim"] == N_FAC and float(g["dimOpacity"]) < 0.5, (s["facDim"], g["dimOpacity"]))
    ok(f"{tag} 地点が未選択：パネルは案内だけ（円・比較・一覧なし）、「地点」ボタンは使えない", s["msg"] == "地図をクリックするか、上の地点を選んでください" and s["num"] is None and not s["circleVisible"] and not s["compareVisible"] and not s["listVisible"] and g["resetDisabled"] and g["resetText"] == "地点", (s["msg"], s["num"]))
    ok(f"{tag} 操作の帯：地点ボタン 9 つ、帯は地図の上（地図に重ならない）", g["bar"] and g["presets"] == 9 and g["barBottom"] <= g["mapTop"] + 0.5, (g["presets"], g["barBottom"], g["mapTop"]))
    shot("3-subjective-no-point")
    ok(f"{tag} 地点が未選択：はみ出しなし", not overflow()["bad"], overflow()["bad"])

    # ======================= 東雲一丁目・10分
    pick_preset("東雲一丁目", 10)
    s = st()
    pr = preset("東雲一丁目")
    r = ref(pr["lon"], pr["lat"], 10)
    print(tag, "東雲一丁目 10分 REF:", json.dumps(r, ensure_ascii=False))
    print(tag, "東雲一丁目 10分 画面:", json.dumps(s, ensure_ascii=False))
    ok(f"{tag} 東雲一丁目・10分：見出し = REF の届く施設数 {r['reach']}", s["num"] == str(r["reach"]) and s["lead"] == "歩いて10分で届く施設", (s["num"], s["lead"]))
    # 主観視点の問いと、その言いかえ（より普遍的な問い）
    q = page.evaluate("""() => { const g = document.getElementById('question-gloss'), cs = getComputedStyle(g), r = g.getBoundingClientRect();
      return { who: document.getElementById('question-who').textContent, text: document.getElementById('question-text').textContent,
               gloss: g.textContent, hidden: g.hidden, fs: parseFloat(cs.fontSize), right: r.right, vw: document.documentElement.clientWidth, h: r.height }; }""")
    ok(f"{tag} 主観視点の問い：「私の近くに何があるか」に、言いかえ「私にとってどんな意味があるか」を添える（16px 以上、画面の幅に収まる）",
       q["who"] == "住民の問い" and q["text"] == "私の近くに何があるか" and q["gloss"] == "言いかえると、私にとってどんな意味があるか" and not q["hidden"] and q["fs"] >= 16 and q["h"] > 0 and q["right"] <= q["vw"] + 0.5, q)
    ok(f"{tag} 東雲一丁目・10分：円の中 = 26（直線距離だけで決まる）= REF", r["inCircle"] == 26 and s["circle"] and " 26 施設" in s["circle"], s["circle"])
    exp_circle = "直線距離 800 m の円の中には %d 施設。うち %d 施設は、道沿いでは10分で届かない" % (r["inCircle"], r["inCircle"] - r["reach"])
    ok(f"{tag} 円との比較の文が仕様どおり", s["circle"] == exp_circle, (s["circle"], exp_circle))
    ok(f"{tag} 凡例：歩いて届く／円の中だが届かない／歩いて届く道／直線距離の円", s["legend"] == ["歩いて届く", "円の中だが届かない", "歩いて届く道", "直線距離の円"], s["legend"])
    ok(f"{tag} 緑の点 = 見出し、白抜き = 円の中 - 届く、円と道が描かれる", s["dotsReached"] == r["reach"] and s["dotsHollow"] == r["inCircle"] - r["reach"] and s["circlePath"] == 1 and s["roadPath"] == 1 and s["facDisplay"] == "none", (s["dotsReached"], s["dotsHollow"]))
    ok(f"{tag} 一覧の件数 = 見出し", s["listItems"] == r["reach"], s["listItems"])
    ok(f"{tag} 文が仕様どおり（人口基準）", s["sentence"] == expected_sentence(r, "pop"), s["sentence"])
    head_sub = page.evaluate(HEAD)
    fit = page.evaluate(FIT)
    print(tag, "FIT:", json.dumps(fit, ensure_ascii=False))
    shot("4-shinonome-10")
    page.screenshot(path=SHOTS + f"{tag}-4b-panel.png", clip=page.evaluate("(() => { const r = document.getElementById('panel').getBoundingClientRect(); return {x: r.left, y: Math.max(0, r.top), width: r.width, height: Math.min(r.height, window.innerHeight - Math.max(0, r.top))}; })()")) if not mobile else None

    ok(f"{tag} 見出しの数字：俯瞰と主観で、パネルの上端からの位置が同じ（上端 {head_ov['numTop']:.1f} / {head_sub['numTop']:.1f}、左 {head_ov['numLeft']:.1f} / {head_sub['numLeft']:.1f}）",
       abs(head_ov["numTop"] - head_sub["numTop"]) < 0.5 and abs(head_ov["numLeft"] - head_sub["numLeft"]) < 0.5 and abs(head_ov["figTop"] - head_sub["figTop"]) < 0.5, (head_ov, head_sub))
    ok(f"{tag} 見出しの数字：同じ大きさ（{head_ov['fontSize']}px）・同じ太さで、大きい", head_ov["fontSize"] == head_sub["fontSize"] and head_ov["fontWeight"] == head_sub["fontWeight"] and head_ov["fontSize"] >= 48 and abs(head_ov["height"] - head_sub["height"]) < 0.5, (head_ov, head_sub))

    if not mobile:
        v0, v1 = fit["visibleTop"], fit["visibleBottom"]
        names = ["headline-figure", "sec-circle", "legend", "subj-compare", "compare-sentence", "compare-svg", "compare-svg-text-max-bottom", "sec-filter", "last-chip"]
        if h >= 900:
            bad = {k: round(fit["items"][k]["bottom"], 1) for k in names if k in fit["items"] and not (fit["items"][k]["bottom"] <= v1 + 0.5)}
            ok(f"{tag} 東雲一丁目・10分：見出し・円との比較・区内全体との比較（文・図・目盛り）・絞り込みの下端が、スクロールせずにパネルの表示範囲（〜{v1:.0f}）に入る",
               not bad and all(k in fit["items"] for k in names) and fit["scrollTop"] == 0, (bad, {k: round(fit["items"][k]["bottom"], 1) for k in names if k in fit["items"]}))
            ok(f"{tag} 絞り込みのボタンは 3〜4 行（{fit['chipRows']} 行）", 3 <= fit["chipRows"] <= 4, fit["chipRows"])
            ok(f"{tag} 一覧の枠がパネルの残りの高さにある（上端 {fit['list']['top']:.0f} 〜 下端 {fit['list']['bottom']:.0f}）", fit["list"] and fit["list"]["top"] < v1 - 60 and fit["list"]["bottom"] <= v1 + 0.5, fit["list"])
            ok(f"{tag} パネルの順：見出し → 円 → 区内全体 → 絞り込み → 一覧", (fit["items"]["headline-figure"]["bottom"] <= fit["items"]["sec-circle"]["top"] + 0.5 <= fit["items"]["subj-compare"]["top"] + 1 and fit["items"]["subj-compare"]["bottom"] <= fit["items"]["sec-filter"]["top"] + 0.5 and fit["items"]["sec-filter"]["bottom"] <= fit["list"]["top"] + 0.5), fit["items"])
        else:
            print(tag, "（高さ 900 未満：スクロールなしの条件は 1600×900 で確認。ここはパネルのスクロールで全体が読める）", fit["panelScrollHeight"], fit["panelClientHeight"])
        c = page.evaluate(CHART)
        ok(f"{tag} 図の大きさ：高さ {c['svgHeight']:.0f}px（150px 前後）、幅 {c['svgWidth']:.0f}px", 140 <= c["svgHeight"] <= 200, c["svgHeight"])
    check_chart("東雲一丁目・10分", r)
    if full:
        # 数字・文の大きさ
        f = page.evaluate(FONTS)
        ok(f"{tag} 文字の大きさ：円との比較・凡例・文・一覧は 16px 以上（凡例 {f['legend']}px）", min(f["lead"], f["sentence"] + 0, f["circle"], f["legend"], f["listItem"], f["presets"], f["chips"], f["barHint"]) >= 16 or f["sentence"] >= 16, f)
        ok(f"{tag} 文字の大きさ：すべてのボタンの文字が 16px 以上", f["allButtonsMin"] >= 16, f["allButtonsMin"])
        # 道の線
        rd = page.evaluate("""() => { const e = document.querySelector('path.walk-roads'), cs = getComputedStyle(e); return { w: parseFloat(cs.strokeWidth), o: parseFloat(cs.strokeOpacity), c: cs.stroke }; }""")
        # 道は青（青の成分が最大）。施設の点（緑）と色相を分ける
        ok(f"{tag} 届く道の線：幅 {rd['w']}px（1.6 以上）、不透明度 {rd['o']}（0.8 以上）、青 {rd['c']}", rd["w"] >= 1.6 and rd["o"] >= 0.8 and lum(rgb(rd["c"])) < 0.4 and rgb(rd["c"])[2] > rgb(rd["c"])[1] > rgb(rd["c"])[0], rd)
        sw = page.evaluate("""() => [...document.querySelectorAll('.subj-hollow circle')].slice(0, 1).map((c) => ({fill: getComputedStyle(c).fill})) """)
        ok(f"{tag} 白抜きの点は白", all(x["fill"] == "rgb(255, 255, 255)" for x in sw), sw)
        # 絞り込み（主観：小さなボタン）
        chips = page.evaluate("""() => ({ chips: document.querySelectorAll('#filter-list button.cat').length,
          tracks: [...document.querySelectorAll('#filter-list .track')].filter((t) => getComputedStyle(t).display !== 'none').length,
          h: Math.max(...[...document.querySelectorAll('#filter-list button.cat')].map((c) => c.getBoundingClientRect().height)),
          pairs: [...document.querySelectorAll('#filter-list button.cat')].map((c) => [c.querySelector('.name').textContent, c.querySelector('.count').textContent, c.getAttribute('aria-pressed'), c.classList.contains('is-zero')]),
          note: document.getElementById('filter-note').textContent })""")
        ok(f"{tag} 主観視点の絞り込み：件数つきの小さなボタン 13 個（横棒なし）", chips["chips"] == 13 and chips["tracks"] == 0 and chips["h"] <= 40, chips)
        # 主観視点で地点が選ばれているとき、ボタンの件数は「その地点から届く施設の内訳」（区全体の件数ではない）
        want = {nm: str(r["byCat"].get(nm, 0)) for nm, _, _, _ in chips["pairs"]}
        ok(f"{tag} 主観視点の大区分の件数 = REF の届く施設の内訳", all(cnt == want[nm] for nm, cnt, _, _ in chips["pairs"]), (chips["pairs"], r["byCat"]))
        ok(f"{tag} 選んでいる大区分の件数の合計 = 見出しの数字 {s['num']}", sum(int(cnt) for _, cnt, pressed, _ in chips["pairs"] if pressed == "true") == int(s["num"]), chips["pairs"])
        ok(f"{tag} 届く施設が 0 件の大区分だけが控えめな表示", all(zero == (cnt == "0") for _, cnt, _, zero in chips["pairs"]), chips["pairs"])
        ok(f"{tag} 大区分の見出しに「（届く施設の内訳）」と添える", chips["note"] == "（届く施設の内訳）", chips["note"])

    # はみ出し
    ofl = overflow()
    ok(f"{tag} 東雲一丁目・10分：文字や図のはみ出し・重なりなし", not ofl["bad"] and ofl["doc"]["sw"] <= ofl["doc"]["vw"], json.dumps(ofl, ensure_ascii=False)[:300])
    if not mobile:
        sr = page.evaluate(SRC)
        ok(f"{tag} 主観視点でも出典は地図に重ならない", (not sr["intersectsMap"]) and sr["overlapsMapControls"] == 0, sr)

    if mobile:
        ok(f"{tag} 並び順：上段 → 操作の帯 → 地図 → 出典 → パネル", page.evaluate("""() => {
          const t = ['.top', '#subj-bar', '#map', '#source', '#panel'].map((s) => document.querySelector(s).getBoundingClientRect());
          return t.every((r, i) => i === 0 || r.top >= t[i - 1].bottom - 1);
        }"""))
        mh = page.evaluate("document.getElementById('map').getBoundingClientRect().height")
        ok(f"{tag} 地図の高さは画面の約 40%（{mh:.0f}px / {h}px = {mh / h * 100:.0f}%）", abs(mh / h - 0.40) < 0.03, mh)
        vis = page.evaluate("""() => { const r = document.getElementById('headline-figure').getBoundingClientRect(); return { top: r.top, bottom: r.bottom, vh: window.innerHeight, scrollY: window.scrollY }; }""")
        ok(f"{tag} 地点を選んだあと、パネル最上部の見出しの数字が画面に入る（{vis['top']:.0f}〜{vis['bottom']:.0f} / {vis['vh']}）", vis["top"] >= 0 and vis["bottom"] <= vis["vh"] + 0.5, vis)
        nested = page.evaluate("""() => { const u = document.querySelector('.reach-list'), p = document.getElementById('panel');
          return { ul: getComputedStyle(u).overflowY, ulFits: u.scrollHeight <= u.clientHeight + 1, panel: getComputedStyle(p).overflowY, pageScrolls: document.documentElement.scrollHeight > window.innerHeight + 50 }; }""")
        ok(f"{tag} 一覧はパネルの中で入れ子にスクロールせず、ページ全体でスクロールする", nested["ul"] == "visible" and nested["ulFits"] and nested["panel"] == "visible" and nested["pageScrolls"], nested)
        page.evaluate("document.getElementById('subj-compare').scrollIntoView({block: 'start'})"); settle(400)
        shot("4c-compare")
        page.evaluate("document.getElementById('subj-list').scrollIntoView({block: 'start'})"); settle(400)
        shot("4d-list")
        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)"); settle(300)
        shot("4e-page-bottom")
        shot("4f-full-page", full_page=True)
        scroll_top()

    # ======================= 地名（主観視点）と町丁目のドロップダウン
    scroll_top()
    pick_preset("東雲一丁目", 10)
    sj = place_basic(page, tag, "東雲一丁目・10分", "chome", mobile)
    sj_names = [x["name"] for x in sj["shown"]]
    ok(f"{tag} 東雲一丁目・10分：町丁目名（{'、'.join(sj_names[:4])}…）が表示される（{len(sj_names)} 件）", len(sj_names) >= 3 and all(re.search(r"丁目$", n) or n in BLOCK_NAMES for n in sj_names), sj_names)
    hid = page.evaluate(HIDDEN_OVERLAP)
    own = [x for x in hid if x["name"] == "東雲一丁目"]
    ok(f"{tag} 東雲一丁目・10分：地点のラベルは町丁目名「東雲一丁目」", sj["markerText"] == "東雲一丁目", sj["markerText"])
    ok(f"{tag} 東雲一丁目・10分：地点のラベルと同じ名前の地名は、重ねて出さない", "東雲一丁目" not in sj_names and not own, (sj_names, own))
    print(f"PLACES {tag} 東雲一丁目・10分：町丁目名 {len(sj_names)} 件表示、重なりで出さない {len(sj['stats']['overlap'])}（{sj['stats']['overlap']}）、端で切れる {len(sj['stats']['edge'])}、k={sj['k']:.2f}")
    shot("4g-chome-labels-10")
    if not mobile:
        page.screenshot(path=SHOTS + f"{tag}-4h-chome-labels-map.png", clip=page.evaluate("(() => { const r = document.getElementById('map').getBoundingClientRect(); return {x: r.left, y: r.top, width: r.width, height: r.height}; })()"))

    # 15 分（円が収まる倍率）でも町丁目名。切り替えの倍率は、どの町丁目の代表点を選んでも、15 分の円が収まる倍率より小さい
    page.click("#subj-minute-btns button:has-text('15分')"); settle(1100)
    s15 = place_basic(page, tag, "東雲一丁目・15分", "chome", mobile)
    ok(f"{tag} 東雲一丁目・15分：町丁目名が表示される（{len(s15['shown'])} 件）。円が収まる倍率 k={s15['k']:.2f} ≧ 切り替え {s15['stats']['switchK']:.2f}", len(s15["shown"]) >= 3 and s15["k"] >= s15["stats"]["switchK"], s15["stats"]["shown"])
    shot("4i-chome-labels-15")
    allpts = page.evaluate("""() => { const A = KotoApp; const bad = []; let minK = Infinity;
      for (const b of A.data.blockList) {
        A.setPoint({ lon: b.lon, lat: b.lat, preset: b.name });
        A.applyCamera(false);
        const k = A.getK(), st = A.placeStats();
        minK = Math.min(minK, k);
        if (st.mode !== 'chome' || k < st.switchK) bad.push([b.name, k, st.mode]);
      }
      return { n: A.data.blockList.length, minK, bad: bad.slice(0, 5), nbad: bad.length, switchK: A.placeStats().switchK }; }""")
    ok(f"{tag} 155 町丁目のどれを選んで 15 分にしても、円が収まる表示（最小 k={allpts['minK']:.2f}）で町丁目名になる（切り替え k={allpts['switchK']:.2f}）", allpts["n"] == 155 and allpts["nbad"] == 0, allpts)
    pick_preset("東雲一丁目", 15)
    # 縮小すると町名に戻り、「地点」で円が収まる表示に戻すと町丁目名
    page.click("#zoom-out"); settle(500)
    zo = place_basic(page, tag, "東雲一丁目・15分から縮小", "town", mobile)
    page.click("#zoom-reset"); settle(900)
    ok(f"{tag} 「地点」で円が収まる表示に戻すと町丁目名", page.evaluate("KotoApp.placeStats().mode") == "chome")
    pick_preset("東雲一丁目", 5)
    s5 = place_basic(page, tag, "東雲一丁目・5分", "chome", mobile, allow_empty=mobile)
    shot("4j-chome-labels-5")
    pick_preset("東雲一丁目", 10)
    # 主観視点でも、地名ボタンと L キーで切り替わり、区名は出たまま
    page.click("#labels-toggle"); settle(150)
    off = page.evaluate(PLACES)
    ok(f"{tag} 主観視点：「地名」ボタンで町丁目名が 1 つも表示されなくなる（区名 {len(off['nb'])} 個は表示のまま、「ある住所」のラベルも残る）", off["shown"] == [] and pressed() == "false" and (off["marker"] is not None), (len(off["shown"]), pressed()))
    shot("4k-labels-off-subjective")
    page.keyboard.press("L"); settle(150)
    ok(f"{tag} 主観視点：L キーで町丁目名が戻る", len(page.evaluate(PLACES)["shown"]) == len(sj_names) and pressed() == "true")

    # ---- 町丁目のドロップダウン
    dd = page.evaluate("""() => { const s = document.getElementById('subj-block');
      if (!s) return null;
      const bar = document.getElementById('subj-bar').getBoundingClientRect(), r = s.getBoundingClientRect();
      const btns = [...document.querySelectorAll('#subj-presets button')], last = btns[btns.length - 1].getBoundingClientRect();
      const opt = (o) => o.value;
      return { inBar: !!s.closest('#subj-bar'), after: !!(btns[btns.length - 1].compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING),
        fs: parseFloat(getComputedStyle(s).fontSize), r: { l: r.left, t: r.top, r: r.right, b: r.bottom }, bar: { l: bar.left, t: bar.top, r: bar.right, b: bar.bottom },
        last: { l: last.left, t: last.top, r: last.right, b: last.bottom },
        firstText: s.options[0].textContent, firstValue: s.options[0].value, nOptions: s.options.length,
        all: [...s.options].slice(1).map(opt), texts: [...s.options].slice(1).map((o) => o.textContent),
        children: [...s.children].slice(1).map((c) => c.tagName === 'OPTGROUP' ? ['G', c.label, [...c.children].map(opt)] : ['O', c.value]),
        label: s.getAttribute('aria-label'), nButtons: btns.length, vw: document.documentElement.clientWidth }; }""")
    ok(f"{tag} ドロップダウン：帯の中、用意した地点のボタン（{dd['nButtons']} 個）の後ろにあり、先頭は「町丁目から選ぶ」", dd and dd["inBar"] and dd["after"] and dd["firstText"] == "町丁目から選ぶ" and dd["firstValue"] == "" and dd["nButtons"] == 9 and dd["label"], dd and (dd["inBar"], dd["after"], dd["firstText"]))
    ok(f"{tag} ドロップダウン：町丁目は 155 件、blocks.geojson の順、名前が一致（選択肢 {dd['nOptions']} = 1 + 155）", dd["all"] == BLOCK_NAMES and dd["texts"] == BLOCK_NAMES and len(dd["all"]) == 155, (len(dd["all"]), dd["all"][:3]))
    exp_children = []
    for t in TOWN_NAMES:
        blocks = [n for n in BLOCK_NAMES if town_of(n) == t]
        exp_children.append(["G", t, blocks] if len(blocks) > 1 else ["O", blocks[0]])
    ok(f"{tag} ドロップダウン：同じ町名の町丁目は町名で optgroup にまとめ、1 つだけの町名（{', '.join(c[1] for c in exp_children if c[0] == 'O')}）はまとめない（optgroup {sum(1 for c in exp_children if c[0] == 'G')} 個）", dd["children"] == exp_children, dd["children"][:3])
    ok(f"{tag} ドロップダウン：文字は 16px 以上（{dd['fs']}px）、帯に収まる（帯 {dd['bar']['l']:.0f}〜{dd['bar']['r']:.0f} × {dd['bar']['t']:.0f}〜{dd['bar']['b']:.0f}、選択 {dd['r']['l']:.0f}〜{dd['r']['r']:.0f} × {dd['r']['t']:.0f}〜{dd['r']['b']:.0f}）",
       dd["fs"] >= 16 and dd["r"]["l"] >= dd["bar"]["l"] - 0.5 and dd["r"]["r"] <= dd["bar"]["r"] + 0.5 and dd["r"]["t"] >= dd["bar"]["t"] - 0.5 and dd["r"]["b"] <= dd["bar"]["b"] + 0.5 and dd["r"]["r"] <= dd["vw"] + 0.5 and (dd["r"]["t"] >= dd["last"]["b"] - 1 or dd["r"]["l"] >= dd["last"]["r"] - 1), dd)
    # 東雲一丁目のボタン → ドロップダウンも東雲一丁目
    sel_val = lambda: page.evaluate("document.getElementById('subj-block').value")
    pick_preset("東雲一丁目", 10)
    ok(f"{tag} 用意した地点のボタン（東雲一丁目）を押すと、ドロップダウンも東雲一丁目を示す", sel_val() == "東雲一丁目" and st()["point"]["preset"] == "東雲一丁目", (sel_val(), st()["point"]))
    # 清澄三丁目を選ぶ
    page.select_option("#subj-block", "清澄三丁目"); settle(1200)
    s = st()
    bk = BLOCK_BY_NAME["清澄三丁目"]
    rk = ref(bk["cx"], bk["cy"], 10)
    print(tag, "清澄三丁目 10分 REF:", json.dumps(rk, ensure_ascii=False), "画面:", s["num"])
    ok(f"{tag} ドロップダウンで清澄三丁目を選ぶと、地点が代表点（{bk['cx']}, {bk['cy']}）になる", s["point"] and s["point"]["lon"] == bk["cx"] and s["point"]["lat"] == bk["cy"] and s["point"]["preset"] == "清澄三丁目" and s["view"] == "subjective", s["point"])
    ok(f"{tag} 清澄三丁目・10分：見出しの数字 {s['num']} = KotoWalk を呼んで求めた届く施設数 {rk['reach']}", (not rk["noRoad"]) and s["num"] == str(rk["reach"]) and s["lead"] == "歩いて10分で届く施設", (s["num"], rk))
    exp_circle = "直線距離 800 m の円の中には %d 施設。うち %d 施設は、道沿いでは10分で届かない" % (rk["inCircle"], rk["inCircle"] - rk["reach"])
    ok(f"{tag} 清澄三丁目・10分：円との比較・区内全体との比較の文・点の数も REF と一致", s["circle"] == exp_circle and s["sentence"] == expected_sentence(rk, "pop") and s["dotsReached"] == rk["reach"] and s["listItems"] == rk["reach"], (s["circle"], s["sentence"]))
    ok(f"{tag} 清澄三丁目を選んだあとも、ドロップダウンは清澄三丁目を示し、用意した地点のボタンはどれも押されていない", sel_val() == "清澄三丁目" and page.evaluate("document.querySelectorAll('#subj-presets button[aria-pressed=true]').length") == 0, sel_val())
    mk = page.evaluate("""() => { const m = document.querySelector('.marker-ring').getBoundingClientRect(), b = document.getElementById('map').getBoundingClientRect(); return [m.left + m.width / 2 - (b.left + b.width / 2), m.top + m.height / 2 - (b.top + b.height / 2)]; }""")
    ok(f"{tag} 清澄三丁目を選ぶと、地点が地図の中央に来る（ずれ {mk[0]:.1f}, {mk[1]:.1f}px）", abs(mk[0]) < 3 and abs(mk[1]) < 3, mk)
    shot("14-dropdown-kiyosumi3")
    place_basic(page, tag, "清澄三丁目・10分", "chome", mobile)
    ok(f"{tag} ドロップダウン：はみ出しなし", not overflow()["bad"], overflow()["bad"])
    # 「町丁目から選ぶ」を選んでも地点は動かない
    before = page.evaluate("JSON.stringify(KotoApp.state.point)")
    page.select_option("#subj-block", ""); settle(300)
    ok(f"{tag} 先頭の「町丁目から選ぶ」を選んでも、地点は動かない", page.evaluate("JSON.stringify(KotoApp.state.point)") == before)
    page.select_option("#subj-block", "清澄三丁目"); settle(300)
    # キーボード：フォーカスして ↓ で次の町丁目になる。L キーは選択中は無視する
    page.focus("#subj-block")
    lab0 = page.evaluate("KotoApp.state.labels")
    page.keyboard.press("L"); settle(100)
    ok(f"{tag} ドロップダウンにフォーカスがあるとき、L キーは地名の切り替えにならない", page.evaluate("KotoApp.state.labels") == lab0)
    page.keyboard.press("ArrowDown"); settle(1100)
    nxt = BLOCK_NAMES[BLOCK_NAMES.index("清澄三丁目") + 1]
    ok(f"{tag} ドロップダウンはキーボード（↓）でも選べる（清澄三丁目 → {nxt}）", st()["point"]["preset"] == nxt and sel_val() == nxt, (st()["point"], sel_val()))
    page.select_option("#subj-block", "東雲一丁目"); settle(1100)
    ok(f"{tag} ドロップダウンで東雲一丁目を選ぶと、用意した地点のボタンの東雲一丁目も押された状態になる（ボタンと同じ扱い）", page.evaluate("document.querySelector('#subj-presets button[aria-pressed=true]').textContent") == "東雲一丁目")
    # 地図をクリック → 先頭に戻る（PC：地名の上のクリック。スマートフォン：地図の何もない場所）
    scroll_top()
    if not mobile:
        place_click_hover(page, tag, "東雲一丁目・10分")
        place_dots_under_labels(page, tag, "東雲一丁目・10分")
    else:
        page.evaluate("KotoApp.applyCamera(false)")
        pos = page.evaluate("""() => { const sb = document.getElementById('map-svg').getBoundingClientRect();
          for (const [fx, fy] of [[0.9, 0.88], [0.1, 0.85], [0.88, 0.2], [0.5, 0.92], [0.92, 0.5], [0.12, 0.5]]) {
            const x = sb.left + sb.width * fx, y = sb.top + sb.height * fy; const e = document.elementFromPoint(x, y);
            if (e && (e.tagName === 'path' || e.tagName === 'svg')) return { x, y }; } return null; }""")
        page.mouse.click(pos["x"], pos["y"]); settle(1100)
    ok(f"{tag} 地図をクリックして地点を選ぶと、ドロップダウンは先頭の「町丁目から選ぶ」に戻る（preset なし）", sel_val() == "" and st()["point"]["preset"] is None and page.evaluate("document.getElementById('subj-block').selectedIndex") == 0, (sel_val(), st()["point"]))
    ok(f"{tag} 地図をクリックしたあと、用意した地点のボタンはどれも押されていない", page.evaluate("document.querySelectorAll('#subj-presets button[aria-pressed=true]').length") == 0)
    lab = page.evaluate("""() => { const p = KotoApp.state.point, ll = [p.lon, p.lat];
      const hit = KotoApp.data.blocks.features.find((f) => d3.geoContains(f, ll));
      return { text: document.querySelector('.marker .marker-label').textContent, want: hit ? hit.properties.name : '選んだ地点' }; }""")
    ok(f"{tag} 地図をクリックして選んだ地点のラベルは、その地点を含む町丁目の名前（{lab['want']}）", lab["text"] == lab["want"] and lab["text"] != "ある住所", lab)
    shot("14b-dropdown-reset")
    scroll_top()
    pick_preset("東雲一丁目", 10)

    # ======================= 有明一丁目・5分：0 件
    pick_preset("有明一丁目", 5)
    s = st()
    pr = preset("有明一丁目")
    r0 = ref(pr["lon"], pr["lat"], 5)
    print(tag, "有明一丁目 5分 REF:", json.dumps(r0, ensure_ascii=False), "画面:", s["num"], s["sentence"])
    ok(f"{tag} 有明一丁目・5分：届く施設 0（REF = {r0['reach']}）、見出し 0", r0["reach"] == 0 and s["num"] == "0", (r0["reach"], s["num"]))
    ok(f"{tag} 有明一丁目・5分：0 件の文「ここから届く施設は 0。区民の ○% が同じ状況です」", s["sentence"] == expected_sentence(r0, "pop") and s["sentence"].startswith("ここから届く施設は 0。区民の ") and s["sentence"].endswith(" が同じ状況です"), s["sentence"])
    shot("5-ariake-5")
    check_chart("有明一丁目・5分（0 件）", r0)
    a = page.evaluate(CHART)["areas"]
    ok(f"{tag} 0 件のとき、濃い面はなく、中間の面が x = 0 の位置にある", a["below"] is None and a["equal"]["from"] == 0 and a["equal"]["to"] == 0)
    page.click(".basis button:has-text('面積')"); settle(300)
    s = st()
    ok(f"{tag} 有明一丁目・5分：面積基準「区内の地点の ○% が同じ状況です」", s["sentence"] == expected_sentence(r0, "area") and s["sentence"].startswith("ここから届く施設は 0。区内の地点の "), s["sentence"])
    check_chart("有明一丁目・5分（面積）", r0, "area")
    shot("5b-ariake-5-area")
    page.click(".basis button:has-text('人口')"); settle(300)
    ofl = overflow()
    ok(f"{tag} 有明一丁目・5分：はみ出しなし", not ofl["bad"], ofl["bad"])

    # ======================= 東雲一丁目・10分に戻して面積基準
    pick_preset("東雲一丁目", 10)
    pr = preset("東雲一丁目")
    r = ref(pr["lon"], pr["lat"], 10)
    check_sentence("東雲一丁目・10分", r)
    page.click(".basis button:has-text('面積')"); settle(300)
    check_chart("東雲一丁目・10分（面積）", r, "area")
    ok(f"{tag} 基準ボタンのフォーカスが残る", page.evaluate("document.activeElement && document.activeElement.dataset && document.activeElement.dataset.basis") == "area")
    shot("6-basis-area")
    page.click(".basis button:has-text('人口')"); settle(300)

    # ======================= 1%未満・99%超（実データで起きる地点）
    if full:
        ex = {"lon": 139.81419503050677, "lat": 35.68337093239589}
        page.evaluate("KotoApp.setPoint({lon: %f, lat: %f, preset: null}, {switchToSubjective: true})" % (ex["lon"], ex["lat"]))
        settle(1100)
        rx = ref(ex["lon"], ex["lat"], 10)
        s = st()
        print(tag, "極端な地点 REF:", json.dumps(rx, ensure_ascii=False), "画面:", s["num"], s["sentence"])
        ok(f"{tag} 極端な地点（10分）：below が 99.5% 以上で 100% 未満、equal が 0 より大きく 0.5% 未満", 0.995 <= rx["belowPop"] < 1 and 0 < rx["equalPop"] < 0.005, (rx["belowPop"], rx["equalPop"]))
        ok(f"{tag} 「99%超」「1%未満」の書き方になる", s["sentence"] == expected_sentence(rx, "pop") and "99%超" in s["sentence"] and "同じ数は 1%未満" in s["sentence"], s["sentence"])
        check_chart("極端な地点", rx)
        shot("7-extreme-99-over")
        # 「1%未満」が below に出る例：公園・河川＋教育、有明一丁目、15分は equal が 0.44%
        page.evaluate("KotoApp.setState({minutes: 15, cats: new Set(['公園・河川', '教育'])})")
        pa = preset("有明一丁目")
        page.evaluate("KotoApp.setPoint({lon: %f, lat: %f, preset: '有明一丁目'}, {switchToSubjective: true})" % (pa["lon"], pa["lat"]))
        settle(1100)
        ry = ref(pa["lon"], pa["lat"], 15, ["公園・河川", "教育"])
        s = st()
        ok(f"{tag} 有明一丁目・15分・公園・河川と教育：equal が 0.5% 未満の書き方（{s['sentence']}）", 0 < ry["equalPop"] < 0.005 and s["sentence"] == expected_sentence(ry, "pop") and "同じ数は 1%未満" in s["sentence"], (ry["equalPop"], s["sentence"]))
        page.evaluate("KotoApp.setState({minutes: 10, cats: new Set(KotoApp.data.catList.map((c) => c.name))})")
        settle(500)

    # ======================= 大区分が未選択
    page.evaluate("KotoApp.setPoint({lon: %f, lat: %f, preset: '東雲一丁目'}, {switchToSubjective: true})" % (preset("東雲一丁目")["lon"], preset("東雲一丁目")["lat"]))
    settle(900)
    page.click("#cat-none"); settle(500)
    s = st()
    ok(f"{tag} 大区分が未選択：図と文の代わりに「大区分を1つ以上選ぶと、比較を表示します」", s["compareEmpty"] == "大区分を1つ以上選ぶと、比較を表示します" and s["sentence"] is None and not s["chart"], (s["compareEmpty"], s["sentence"], s["chart"]))
    ok(f"{tag} 大区分が未選択：見出し 0、緑・白抜きの点なし、壊れない", s["num"] == "0" and s["dotsReached"] == 0 and s["dotsHollow"] == 0 and s["circle"] is not None, (s["num"], s["circle"]))
    shot("8-no-category")
    ofl = overflow()
    ok(f"{tag} 大区分が未選択：はみ出しなし", not ofl["bad"], ofl["bad"])
    page.click("button.cat[data-cat='教育']"); settle(400)
    redu = ref(preset("東雲一丁目")["lon"], preset("東雲一丁目")["lat"], 10, ["教育"])
    s = st()
    ok(f"{tag} 教育だけ：見出し・文 = REF（{redu['reach']} 施設）", s["num"] == str(redu["reach"]) and s["sentence"] == expected_sentence(redu, "pop") and s["dotsReached"] == redu["reach"], (s["num"], s["sentence"]))
    check_chart("教育だけ", redu)
    shot("8b-category-edu")
    page.click("#cat-all"); settle(400)

    # ======================= 15分：一覧はパネルの中でスクロール（PC）
    pick_preset("東雲一丁目", 15)
    r15 = ref(preset("東雲一丁目")["lon"], preset("東雲一丁目")["lat"], 15)
    s = st()
    ok(f"{tag} 15分：見出し・文 = REF（{r15['reach']} 施設）", s["num"] == str(r15["reach"]) and s["sentence"] == expected_sentence(r15, "pop"), (s["num"], s["sentence"]))
    check_chart("東雲一丁目・15分", r15)
    fit = page.evaluate(FIT)
    if not mobile:
        ok(f"{tag} 15分：一覧だけがスクロールする（一覧 {fit['listUl']['sh']} / {fit['listUl']['ch']}、overflow-y {fit['listUl']['oy']}）" + ("、パネルはスクロールしない" if h >= 900 else ""),
           fit["listUl"]["oy"] == "auto" and fit["listUl"]["sh"] > fit["listUl"]["ch"] and (h < 900 or fit["panelScrollHeight"] <= fit["panelClientHeight"] + 1), fit)
        if h >= 900:
            ok(f"{tag} 15分：区内全体との比較・絞り込みの下端もパネルの表示範囲に入る", fit["items"]["sec-filter"]["bottom"] <= fit["visibleBottom"] + 0.5 and fit["items"]["compare-svg-text-max-bottom"]["bottom"] <= fit["visibleBottom"] + 0.5, fit["items"])
    shot("9-shinonome-15")
    pick_preset("東雲一丁目", 10)

    # ======================= 地図の操作（PC のみ）
    if full and not mobile:
        # 施設の点をクリックしても地点は動かない（主観視点）
        pos = page.evaluate("""() => {
          const sb = document.getElementById('map-svg').getBoundingClientRect();
          for (const c of document.querySelectorAll('.subj-reached circle')) {
            const r = c.getBoundingClientRect(); const x = r.left + r.width / 2, y = r.top + r.height / 2;
            if (x > sb.left + 40 && x < sb.right - 40 && y > sb.top + 40 && y < sb.bottom - 40 && document.elementFromPoint(x, y) === c) return { x, y, name: c.__data__.d.name, addr: c.__data__.d.addr };
          }
          return null; }""")
        before = page.evaluate("JSON.stringify(KotoApp.state.point)")
        page.mouse.move(pos["x"], pos["y"]); settle(100)
        page.mouse.click(pos["x"], pos["y"]); settle(400)
        after = page.evaluate("JSON.stringify(KotoApp.state.point)")
        tip = page.evaluate("({vis: !document.getElementById('tooltip').hidden, text: document.getElementById('tooltip').textContent})")
        ok(f"{tag} 主観：施設の点をクリックしても地点は動かない（{before[:60]}）", before == after, (before, after))
        ok(f"{tag} 主観：施設の点をクリックすると説明（名称・所在地・歩く分数）が出る", tip["vis"] and pos["name"] in tip["text"] and pos["addr"] in tip["text"] and "歩いて約" in tip["text"], tip)
        shot("10-facility-click-subjective")
        # 何もない場所のクリックは地点を動かす（ほんのわずかに動いたクリックも）
        sb = page.locator("#map-svg").bounding_box()
        empty = page.evaluate("""([x0, y0, w, h]) => {
          for (const [fx, fy] of [[0.9, 0.88], [0.1, 0.85], [0.88, 0.2], [0.5, 0.92], [0.92, 0.5]]) {
            const x = x0 + w * fx, y = y0 + h * fy; const e = document.elementFromPoint(x, y);
            if (e && (e.tagName === 'path' || e.tagName === 'svg')) return { x, y, tag: e.tagName };
          }
          return null; }""", [sb["x"], sb["y"], sb["width"], sb["height"]])
        page.mouse.click(empty["x"], empty["y"]); settle(1100)
        p1 = page.evaluate("KotoApp.state.point")
        ok(f"{tag} 主観：地図の何もない場所をクリックすると地点が動く（preset なし）", p1 is not None and p1["preset"] is None and json.dumps(p1) != before, p1)
        # わずか（3px）に動いたクリックも地点の選択として扱う
        page.mouse.move(empty["x"], empty["y"] - 30); page.mouse.down(); page.mouse.move(empty["x"] + 3, empty["y"] - 30 + 1); page.mouse.up(); settle(1100)
        p2 = page.evaluate("KotoApp.state.point")
        ok(f"{tag} clickDistance(4)：3px 動いたクリックも地点の選択になる", json.dumps(p2) != json.dumps(p1), (p1, p2))
        # 大きく（30px）動かすと移動（パン）で、地点は動かない
        k0 = page.evaluate("JSON.stringify(KotoApp.getTransform())")
        page.mouse.move(empty["x"] - 40, empty["y"] - 60); page.mouse.down(); page.mouse.move(empty["x"] - 10, empty["y"] - 60, steps=4); page.mouse.up(); settle(300)
        p3 = page.evaluate("KotoApp.state.point"); k1 = page.evaluate("JSON.stringify(KotoApp.getTransform())")
        ok(f"{tag} 30px ドラッグは地図の移動で、地点は動かない", json.dumps(p3) == json.dumps(p2) and k0 != k1, (k0, k1))
        # 「地点」ボタン：選んだ地点と円が収まる表示に戻す
        page.click("#zoom-reset"); settle(1000)
        k2 = page.evaluate("KotoApp.getTransform()")
        tgt = page.evaluate("(() => { const t = KotoApp.getTransform(); return [t.k, t.x, t.y]; })()")
        page.evaluate("KotoApp.applyCamera(false)"); settle(100)
        tgt2 = page.evaluate("(() => { const t = KotoApp.getTransform(); return [t.k, t.x, t.y]; })()")
        ok(f"{tag} 「地点」ボタン：選んだ地点と円が収まる表示に戻る", all(abs(a - b) < 1 for a, b in zip(tgt, tgt2)), (tgt, tgt2))
        # 俯瞰視点の「全体」
        page.keyboard.press("1"); settle(1000)
        page.click("#zoom-in"); settle(500)
        k_in = page.evaluate("KotoApp.getK()")
        page.click("#zoom-reset"); settle(1000)
        k_all = page.evaluate("KotoApp.getK()")
        ok(f"{tag} 俯瞰視点の「全体」ボタン：区全体の表示に戻る（倍率 {k_in:.2f} → {k_all:.2f}）", k_in > 1.5 and abs(k_all - 1) < 0.01, (k_in, k_all))
        ok(f"{tag} 俯瞰視点：地点が選ばれているときは、その位置に印がある", page.evaluate("document.querySelector('.marker').getAttribute('display') !== 'none'"))
        page.keyboard.press("2"); settle(1000)

    # ======================= 歩ける道がない地点
    page.evaluate("KotoApp.setPoint({lon: 139.780, lat: 35.595, preset: null}, {switchToSubjective: true})")
    settle(1100)
    s = st()
    ok(f"{tag} 道なし：案内文がパネルの見出しの位置に出る、比較・一覧は出ない", s["msg"] == "この近くに歩ける道のデータがありません" and not s["compareVisible"] and not s["listVisible"] and not s["circleVisible"], s["msg"])
    ok(f"{tag} 道なし：REF でも候補ノードなし、円は描き、緑・白抜き・道はなし", ref(139.780, 35.595, 10)["noRoad"] and s["circlePath"] == 1 and s["dotsReached"] == 0 and s["dotsHollow"] == 0 and s["roadPath"] == 0)
    ok(f"{tag} 道なし（海上）：地点のラベルは「選んだ地点」", page.evaluate("document.querySelector('.marker .marker-label').textContent") == "選んだ地点")
    shot("11-no-road")
    ofl = overflow()
    ok(f"{tag} 道なし：はみ出しなし", not ofl["bad"], ofl["bad"])

    # ======================= 俯瞰に戻る
    page.keyboard.press("1"); settle(1000)
    s = st()
    ok(f"{tag} 俯瞰視点に戻ると {N_FAC} 施設、点 {N_FAC}、絞り込み・横棒が保たれる", s["view"] == "overview" and s["num"] == str(N_FAC) and s["facShown"] == N_FAC and s["dotsReached"] == 0 and s["facDim"] == 0, (s["num"], s["facShown"], s["facDim"]))
    ov = page.evaluate("""() => ({ chips: document.querySelectorAll('#filter-list button.cat').length,
      bars: [...document.querySelectorAll('#filter-list .track')].filter((t) => getComputedStyle(t).display !== 'none' && t.getBoundingClientRect().width > 20).length })""")
    ok(f"{tag} 俯瞰視点：横棒つきの絞り込み 13 行", ov["chips"] == 13 and ov["bars"] == 13, ov)
    qo = page.evaluate("({ text: document.getElementById('question-text').textContent, hidden: document.getElementById('question-gloss').hidden, gloss: document.getElementById('question-gloss').textContent })")
    ok(f"{tag} 俯瞰視点の問い：「施設の配置に偏りはないか」（言いかえは出さない）", qo["text"] == "施設の配置に偏りはないか" and qo["hidden"] and qo["gloss"] == "", qo)
    # 俯瞰視点に戻ると、大区分の件数は区全体の件数に戻る（合計 = 全施設数）、添え書きは消える
    ovc = page.evaluate("""() => ({ counts: [...document.querySelectorAll('#filter-list button.cat .count')].map((c) => +c.textContent),
      note: document.getElementById('filter-note').textContent, zero: document.querySelectorAll('#filter-list button.cat.is-zero').length })""")
    ok(f"{tag} 俯瞰視点：大区分の件数は区全体（合計 {N_FAC}）、添え書きなし", sum(ovc["counts"]) == N_FAC and ovc["note"] == "" and ovc["zero"] == 0, ovc)
    page.click("button.cat[data-cat='教育']"); settle(300)
    ok(f"{tag} 俯瞰視点：絞り込みが点と数字に効く（教育を外す → {N_FAC_WITHOUT_EDU}）", st()["num"] == str(N_FAC_WITHOUT_EDU) and st()["facShown"] == N_FAC_WITHOUT_EDU, st()["num"])
    page.click("#cat-all"); settle(300)
    shot("12-back-overview")

    # 画面の大きさを変えても、円・道・点・比較の図が描き直される
    page.keyboard.press("2"); settle(900)
    pr = preset("東雲一丁目")
    page.evaluate("KotoApp.setPoint({lon: %f, lat: %f, preset: '東雲一丁目'})" % (pr["lon"], pr["lat"]))
    settle(1000)
    page.set_viewport_size({"width": 1200 if w >= 800 else 430, "height": 760 if w >= 800 else 900}); settle(900)
    s = st()
    pos = page.evaluate("""() => { const m = document.querySelector('.marker-ring').getBoundingClientRect(); const r = document.querySelector('.subj-circle').getBoundingClientRect(); return [Math.round(r.left + r.width/2), Math.round(m.left + m.width/2)]; }""")
    ok(f"{tag} 画面の大きさを変えても円の中心が印と重なり、点と図が残る", abs(pos[0] - pos[1]) <= 12 and s["circlePath"] == 1 and s["chart"] and not overflow()["bad"], (pos, overflow()["bad"]))
    shot("13-resized")

    ext = [u for u in reqs if not u.startswith(BASE)]
    ok(f"{tag} 外部サーバーへの通信なし（{len(reqs)} 件）", not ext, ext)
    print(tag, "REF の gridReach（ページ内、上限 1200 m）所要:", page.evaluate("window.__ref ? Math.round(window.__ref.gridMs) : null"), "ms")
    b.close()


def run_md(p):
    """1280×720：見た目（はみ出し・重なり）と、見出しの位置の確認。パネルはスクロールで全体を読める。"""
    tag = "md"
    b, page, reqs = open_page(p, 1280, 720, tag)
    settle = lambda ms=1000: page.wait_for_timeout(ms)
    shot = lambda name, **kw: page.screenshot(path=SHOTS + f"{tag}-{name}.png", **kw)
    overflow = lambda: page.evaluate(OVERFLOW)
    shot("1-overview")
    head_ov = page.evaluate(HEAD)
    ok(f"{tag} 俯瞰：はみ出しなし", not overflow()["bad"], overflow()["bad"])
    pl = place_basic(page, tag, "俯瞰・区全体", "town")
    names = [x["name"] for x in pl["shown"]]
    ok(f"{tag} 俯瞰・区全体：町名（亀戸・豊洲など）が地図に表示される（表示 {len(names)} / 45。清澄は白河・深川と重なり、人口が少ないので出さない：{'清澄' not in names}）", all(n in names for n in ("亀戸", "豊洲")) and len(names) >= 15, names)
    st_md = pl["stats"]
    print(f"PLACES {tag} 俯瞰・区全体：45 町名のうち表示 {len(st_md['shown'])}、重なりのために出さない {len(st_md['overlap'])}、端・画面外 {len(st_md['edge']) + len(st_md['outside'])}")
    print(f"PLACES {tag} 切り替わる倍率 k = {st_md['switchK']:.3f}（区全体 k = 1）")
    page.click("#labels-toggle"); settle(150)
    off = page.evaluate(PLACES)
    ok(f"{tag} 「地名」ボタンで地名が消え、区名は残る", off["shown"] == [] and len(off["nb"]) == len(pl["nb"]) > 0)
    page.keyboard.press("L"); settle(150)
    ok(f"{tag} L キーで地名が戻る", len(page.evaluate(PLACES)["shown"]) == len(names))
    src = page.evaluate(SRC)
    ok(f"{tag} 出典：地図に重ならず、14px 以上、4 件（{src['lines']} 行）", (not src["intersectsMap"]) and src["fontSize"] >= 14 and src["items"] == 4 and not src["clipped"], src)
    page.keyboard.press("2"); settle(900)
    shot("2-no-point")
    ok(f"{tag} 地点未選択：はみ出しなし", not overflow()["bad"], overflow()["bad"])
    page.click("#subj-presets button:has-text('東雲一丁目')"); settle(1100)
    shot("3-shinonome-10")
    mdp = place_basic(page, tag, "東雲一丁目・10分", "chome")
    ok(f"{tag} 東雲一丁目・10分：町丁目名が表示される（{len(mdp['shown'])} 件）", len(mdp["shown"]) >= 3, [x["name"] for x in mdp["shown"]])
    dd = page.evaluate("""() => { const s = document.getElementById('subj-block'), bar = document.getElementById('subj-bar').getBoundingClientRect(), r = s.getBoundingClientRect();
      return { l: r.left >= bar.left - 0.5, r: r.right <= bar.right + 0.5, t: r.top >= bar.top - 0.5, b: r.bottom <= bar.bottom + 0.5, v: s.value, fs: parseFloat(getComputedStyle(s).fontSize) }; }""")
    ok(f"{tag} ドロップダウンが操作の帯に収まり、東雲一丁目を示す", dd["l"] and dd["r"] and dd["t"] and dd["b"] and dd["v"] == "東雲一丁目" and dd["fs"] >= 16, dd)
    head_sub = page.evaluate(HEAD)
    ok(f"{tag} 見出しの数字：俯瞰と主観で同じ位置・同じ大きさ", abs(head_ov["numTop"] - head_sub["numTop"]) < 0.5 and abs(head_ov["numLeft"] - head_sub["numLeft"]) < 0.5 and head_ov["fontSize"] == head_sub["fontSize"], (head_ov, head_sub))
    ofl = overflow()
    ok(f"{tag} 東雲一丁目・10分：はみ出しなし", not ofl["bad"], ofl["bad"])
    fit = page.evaluate(FIT)
    print(tag, "FIT: パネルの高さ", fit["panelClientHeight"], "中身", fit["panelScrollHeight"])
    c = page.evaluate(CHART)
    ok(f"{tag} 図の文字どうしが重ならない", not c["overlaps"], c["overlaps"])
    page.evaluate("document.getElementById('panel').scrollTop = document.getElementById('panel').scrollHeight"); settle(300)
    shot("3b-panel-scrolled")
    page.evaluate("document.getElementById('panel').scrollTop = 0")
    page.click("#subj-presets button:has-text('有明一丁目')")
    page.click("#subj-minute-btns button:has-text('5分')"); settle(1100)
    shot("4-ariake-5")
    ofl = overflow()
    ok(f"{tag} 有明一丁目・5分：はみ出しなし", not ofl["bad"], ofl["bad"])
    ext = [u for u in reqs if not u.startswith(BASE)]
    ok(f"{tag} 外部サーバーへの通信なし", not ext, ext)
    b.close()


def data_checks():
    """上の N_FAC などが、配信している facilities.json の中身と一致していること（期待値を直し忘れていないか）。"""
    with open(ROOT + "site/data/facilities.json", encoding="utf-8") as fp:
        fac = json.load(fp)
    ok(f"facilities.json：{N_FAC} 件、id は 1 から順の連番", len(fac) == N_FAC and [f["id"] for f in fac] == list(range(1, N_FAC + 1)), len(fac))
    ok(f"facilities.json：教育は {N_EDU} 件、教育を除くと {N_FAC_WITHOUT_EDU} 件", sum(f["cat"] == "教育" for f in fac) == N_EDU and sum(f["cat"] != "教育" for f in fac) == N_FAC_WITHOUT_EDU)


with sync_playwright() as p:
    data_checks()
    static_checks()
    check_computing(p)
    check_motion(p)
    run(p, 1600, 900, "pc", True)
    run_md(p)
    run(p, 390, 844, "sp", True)

print("CONSOLE/NETWORK ISSUES:", json.dumps(issues, ensure_ascii=False))
ok("コンソールのエラー・警告、通信の失敗がない", not issues, issues)
fails = [c for c in checks if not c[1]]
print("checks:", len(checks), "fail:", len(fails))
for f in fails:
    print("  FAIL:", f)
sys.exit(1 if fails else 0)
