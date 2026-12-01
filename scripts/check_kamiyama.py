"""神山町（2つ目の自治体）の画面の確認。notes/ui-spec.md の「自治体の切り替えと、車の物差し」と、
その下の「手段の切り替え」「データの注意」「そのほか」の各文を確かめる。
site/ を http://127.0.0.1:8765/ で配信している前提。

  cd site && python3 -I -m http.server 8765
  python3 -I scripts/check_kamiyama.py

考え方（scripts/check_ui3.py と同じ）：数字の期待値は画面の実装から取らない。2つの独立の計算と照合する。
  (1) Python：scripts/kamiyama/check_reach.py（site/walk.js を使わない、heapq の Dijkstra と KD 木による最短経路）。
      このスクリプトを実行して、その出力（車：トップレベル、徒歩："walk" の下。用意した地点から届く施設数、
      メッシュの人口で重みづけした届く施設数の分布、道につながらないメッシュの人口）を期待値にする。絞り込み（「医療」だけ、大区分なし）と、
      施設ごとの費用（一覧の分数）は check_reach.py の関数（load_net('time' | 'dist')・Locator・dijkstra）をそのまま使って、
      手段ごとに、地点・メッシュの中心ごとに計算する（計算のしかたが check_reach.py の出力と同じであることは、全大区分の結果が一致することで確かめる）。
  (2) ページ内の KotoWalk：notes/data-contract.md の式どおりに呼ぶ
      （車：createGraph(net.json, {refLat, accessMPerSec = accessKmh ÷ 3.6, snapMaxM})、上限 分数 × 60 秒。
       徒歩：createGraph(net.json, {refLat, cost: 'meters', snapMaxM})、上限 分数 × mPerMin（m）。
       → locate → reachFrom → facilityMetersFromDist、gridFromMesh → gridReach（上限 15 分）→ countReach → shareBelow）。
  画面の数字（見出しの数字、円との比較の数、比較の文の割合、図の面の合計、一覧の件数と分数、前提の1行の人数）を (2) と照合し、
  (2) を (1) と照合する（件数は完全一致。割合は 1e-9 以内。分数は、所要時間がちょうど整数分の境目（±0.01 秒）にあるときだけ、
  どちらの丸めも許す）。

条件：手段（車・徒歩）× 用意した6地点 × 分数 5・10・15 × 絞り込み（全大区分／「医療」だけ／大区分なし）、画面 1600×900・1280×720・390×844。
手段ごとに、見出し・数字・円の半径と円の中の数・地図の点・一覧・町全体との比較の文と前提の行・もう一方の手段の行（「歩いて10分なら 2 施設」）。
手段の切り替え：ボタン（#mode-car・#mode-walk、aria-pressed、見出しの文字「手段」、分数の前）、手段を変えても分数・地点・タブ・視点が保たれる、
caveat は車のときだけ、俯瞰視点では切り替えが出ない。データの注意：俯瞰視点は大区分の一覧の下に常に表示、主観視点はパネルの最後の折りたたみ（既定は閉じている）、
文は city.json の notes と一致。俯瞰視点の大区分の名前が横棒に重ならない。出典の行の行数（1600×900 で3行以内）。
そのほか：上段の見出しのドロップダウン（江東区 ↔ 神山町、URL、読み込み直し後の状態、自治体が1つのときは文字のまま）、
3 キーと「町丁目の比較」のボタンが出ないこと、区域のドロップダウンと基準・年代のボタンが出ないこと、操作の帯の文言と注記（切れない・重ならない）、
地図（町の全体が収まる、大字の名前、主観視点の円・道・点の見分け）、地図のクリックの地点のラベル（大字の名前）、
車の通れる道がない地点、文字の大きさ、パネルが縦スクロールなしに収まること、コンソールにエラーが出ないこと。
時間（1600×900）：読み込みから操作できるまで、町全体との比較の計算、手段・地点・分数を変えてから描き終わるまで（仕様：300 ms 以内）、
手段を初めて切り替えたときにかかる時間（グラフと町全体との比較を作る時間）。
スクリーンショットは notes/shots10/ に保存する。
"""
import json
import math
import os
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright
from shapely.geometry import Point, shape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/"
BASE = "http://127.0.0.1:8765/"
URL = BASE + "?city=kamiyama"
SHOTS = ROOT + "notes/shots10/"
os.makedirs(SHOTS, exist_ok=True)
sys.path.insert(0, ROOT + "scripts/kamiyama")
import check_reach as CR  # noqa: E402  （site/walk.js とは独立の最短経路の計算）

issues = []
checks = []
timings = {}


def ok(name, cond, detail=""):
    checks.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(detail)[:600]) if detail != "" else ""))


def load(rel):
    with open(ROOT + rel, encoding="utf-8") as fp:
        return json.load(fp)


CITY = load("site/data/kamiyama/city.json")
CITIES = load("site/cities.json")
FAC = load("site/data/kamiyama/facilities.json")
MESH = load("site/data/kamiyama/mesh.json")["cells"]
BLOCKS = load("site/data/kamiyama/blocks.geojson")["features"]
TRAVELS = CITY["travels"]
TRV = {t["mode"]: t for t in TRAVELS}
MODES = [t["mode"] for t in TRAVELS]          # ["car", "walk"]（切り替えのボタンの順）
TR = TRV["car"]
MINUTES = TR["minutes"]
NOTES = CITY["notes"]


def per_min(mode):
    """1分あたりの費用：車は 60 秒、徒歩は mPerMin（m）"""
    return 60.0 if mode == "car" else float(TRV[mode]["mPerMin"])


def radius_m(mode, minutes):
    """直線距離の円の半径（m）"""
    t = TRV[mode]
    return minutes * (t["circleKmh"] * 1000 / 60 if mode == "car" else t["mPerMin"])


def other_mode(mode):
    return [m for m in MODES if m != mode][0]
PRESETS = CITY["presets"]
CATS = CITY["categories"]
OAZA = [f["properties"]["name"] for f in BLOCKS]
BLOCK_SHAPES = [(f["properties"]["name"], shape(f["geometry"])) for f in BLOCKS]
FILTERS = [("all", None), ("medical", ["医療"]), ("none", [])]
FILTER_LABEL = {"all": "全大区分", "medical": "「医療」だけ", "none": "大区分なし"}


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


def dist_text(m, mode="car"):
    """仕様：車は 1,000 m 以上を km で小数第1位まで（末尾の .0 は書かない。実装で決めたこと）、未満は m。徒歩はこれまでどおり m"""
    if mode != "car" or m < 1000:
        return "{:,} m".format(round(m))
    v = round(m / 100) / 10
    return ("%d" % v if v == int(v) else "%.1f" % v) + " km"


def oaza_of(lon, lat):
    pt = Point(lon, lat)
    hit = [n for n, g in BLOCK_SHAPES if g.covers(pt)]
    return hit[0] if hit else None


# ---------------------------------------------------------------- (1) Python の独立の計算

def python_expect():
    """check_reach.py の出力と、手段ごとの、用意した地点・メッシュの中心からの施設ごとの費用"""
    t0 = time.time()
    out = subprocess.run([sys.executable, "-I", ROOT + "scripts/kamiyama/check_reach.py"], capture_output=True, text=True, check=True)
    rep = json.loads(out.stdout)
    timings["check_reach.py（秒）"] = round(time.time() - t0, 1)
    reps = {"car": rep, "walk": rep["walk"]}

    lon, lat, adj_time = CR.load_net("time")
    _, _, adj_dist = CR.load_net("dist")
    res = {}
    for mode in MODES:
        tr = TRV[mode]
        snap_max = float(tr["snapMaxM"])
        access = tr["accessKmh"] / 3.6 if mode == "car" else 1.0     # 直線部分の費用 = 距離 ÷ access（徒歩は距離そのもの）
        adj = adj_time if mode == "car" else adj_dist
        max_cost = max(tr["minutes"]) * per_min(mode)
        loc = CR.Locator(lon, lat, snap_max)
        node_fac = {}
        for k, f in enumerate(FAC):
            nodes, ds, _ = loc.locate(f["lon"], f["lat"])
            for i, d in zip(nodes, ds):
                node_fac.setdefault(i, []).append((k, d / access))

        def times_from(plon, plat):
            nodes, ds, _ = loc.locate(plon, plat)
            if not nodes:
                return None
            dist = CR.dijkstra(adj, [(i, d / access) for i, d in zip(nodes, ds)], max_cost)
            best = [math.inf] * len(FAC)
            for u, c in dist.items():
                for k, off in node_fac.get(u, ()):
                    if c + off < best[k]:
                        best[k] = c + off
            return best

        presets = {p["name"]: times_from(p["lon"], p["lat"]) for p in PRESETS}
        mesh_times, weights, unlinked = [], [], 0
        for code, mlon, mlat, pop in MESH:
            b = times_from(mlon, mlat)
            if b is None:
                unlinked += pop
                continue
            mesh_times.append(b)
            weights.append(pop)
        res[mode] = {"rep": reps[mode], "presets": presets, "mesh_times": mesh_times, "weights": weights, "unlinked": unlinked}
    return rep, res


def mask_of(cats):
    return [1 if (cats is None or f["cat"] in cats) else 0 for f in FAC]


def py_case(mode, times, mesh_times, weights, minutes, cats, plon, plat):
    lim = minutes * per_min(mode)
    mask = mask_of(cats)
    radius = radius_m(mode, minutes)
    reached = [k for k in range(len(FAC)) if mask[k] and times[k] <= lim]
    in_circle = sum(1 for k in range(len(FAC)) if mask[k] and (times[k] <= lim or CR.C.dist_m(plon, plat, FAC[k]["lon"], FAC[k]["lat"]) <= radius))
    value = len(reached)
    counts = [sum(1 for k in range(len(FAC)) if mask[k] and mt[k] <= lim) for mt in mesh_times]
    tot = sum(weights)
    below = sum(w for c, w in zip(counts, weights) if c < value) / tot
    equal = sum(w for c, w in zip(counts, weights) if c == value) / tot
    by_cat = {}
    for k in range(len(FAC)):
        if times[k] <= lim:
            by_cat[FAC[k]["cat"]] = by_cat.get(FAC[k]["cat"], 0) + 1
    return {"reach": value, "inCircle": in_circle, "below": below, "equal": equal, "reached": reached,
            "times": {k: times[k] for k in reached}, "byCat": by_cat, "near": [k for k in range(len(FAC)) if mask[k] and abs(times[k] - lim) < 0.01],
            "perMin": per_min(mode)}


# ---------------------------------------------------------------- (2) ページ内の KotoWalk

REF = """async ([lon, lat, mins, cats, mode]) => {
  window.__kref = window.__kref || {};
  if (!window.__kref[mode]) {
    const get = (u) => fetch(u).then((r) => r.json());
    const [cfg, net, fac, mesh, blocks] = await Promise.all(['city.json', 'net.json', 'facilities.json', 'mesh.json', 'blocks.geojson'].map((f) => get('data/kamiyama/' + f)));
    const tr = cfg.travels.find((t) => t.mode === mode);
    const car = mode === 'car';
    const g = KotoWalk.createGraph(net, car ? { refLat: cfg.lat0, accessMPerSec: tr.accessKmh / 3.6, snapMaxM: tr.snapMaxM }
                                            : { refLat: cfg.lat0, cost: 'meters', snapMaxM: tr.snapMaxM });
    const perMin = car ? 60 : tr.mPerMin;
    const snap = KotoWalk.snapFacilities(g, fac);
    const grid = KotoWalk.gridFromMesh(mesh, blocks);
    const gr = KotoWalk.gridReach(g, snap, grid, Math.max(...tr.minutes) * perMin);
    let unlinked = 0;
    for (let i = 0; i < gr.ok.length; i++) if (!gr.ok[i]) unlinked += grid.weight[i];
    window.__kref[mode] = { cfg, tr, g, snap, fac, grid, gr, unlinked, perMin, car };
  }
  const { cfg, tr, g, snap, fac, gr, unlinked, perMin, car } = window.__kref[mode];
  const maxC = mins * perMin, radius = car ? mins * tr.circleKmh * 1000 / 60 : mins * tr.mPerMin;
  const mask = new Uint8Array(fac.length);
  fac.forEach((f, i) => { mask[i] = (!cats || cats.includes(f.cat)) ? 1 : 0; });
  const loc = g.locate(lon, lat);
  if (loc.nodes.length === 0) return { noRoad: true, unlinked };
  const fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, maxC).dist, maxC);
  const list = [];
  let inCircle = 0;
  const byCat = {};
  fac.forEach((f, i) => {
    if (isFinite(fm[i])) byCat[f.cat] = (byCat[f.cat] || 0) + 1;
    if (!mask[i]) return;
    const reached = isFinite(fm[i]);
    if (reached) list.push({ i, t: fm[i], name: f.name + '（' + f.sub + '）' });
    if (reached || KotoWalk.distM(lon, lat, f.lon, f.lat, cfg.lat0) <= radius) inCircle++;
  });
  list.sort((a, b) => a.t - b.t || a.i - b.i);
  const counts = KotoWalk.countReach(gr, mask, maxC);
  const sh = KotoWalk.shareBelow(counts, gr.weight, list.length);
  return { noRoad: false, reach: list.length, inCircle, below: sh.below, equal: sh.equal, unlinked, byCat,
           list: list.map((x) => [x.i, Math.max(1, Math.ceil(x.t / perMin)), x.name, x.t]) };
}"""

# ---------------------------------------------------------------- 画面の読み取り

READ = """() => {
  const q = (s) => document.querySelector(s), qa = (s) => [...document.querySelectorAll(s)];
  const txt = (s) => { const e = q(s); return e ? e.textContent.trim().replace(/\\s+/g, ' ') : null; };
  const vis = (s) => { const e = q(s); return !!e && !e.hidden && !e.closest('[hidden]') && e.offsetParent !== null; };
  const A = KotoApp;
  return {
    view: A.state.view, minutes: A.state.minutes, point: A.state.point, panelTab: A.state.panelTab,
    lead: vis('#headline-lead') ? txt('#headline-lead') : null,
    num: vis('#headline-figure') ? txt('#headline-num') : null,
    unit: vis('#headline-figure') ? txt('#headline-figure .unit') : null,
    msg: vis('#headline-msg') ? txt('#headline-msg') : null,
    circle: vis('#sec-circle') ? txt('#sec-circle .circle-line') : null,
    other: vis('#headline-other') ? txt('#headline-other') : null,
    otherNum: vis('#headline-other') && q('#headline-other strong') ? txt('#headline-other strong') : null,
    mode: A.state.mode,
    modeBar: vis('#subj-mode') ? qa('#subj-mode-btns button').map((b) => [b.id, b.textContent, b.getAttribute('aria-pressed')]) : null,
    caveat: vis('#subj-travel-note .nb-caveat') ? txt('#subj-travel-note .nb-caveat') : null,
    notesList: vis('#city-notes-list') ? [txt('#city-notes-list h2'), qa('#city-notes-list li').map((li) => li.textContent.trim())] : null,
    notesFold: vis('#city-notes') ? [txt('#city-notes > summary'), q('#city-notes').open, qa('#city-notes li').map((li) => li.textContent.trim())] : null,
    tabs: vis('#panel-tabs') ? qa('#panel-tabs [role=tab]').map((t) => t.textContent.trim()) : null,
    legend: vis('#subj-legend') ? qa('#subj-legend .legend-item').map((e) => e.textContent.trim()) : null,
    listHead: vis('#subj-list') ? txt('#subj-list h2') : null,
    list: vis('#subj-list') ? qa('#subj-list .reach-list li').map((li) => [li.querySelector('.rl-min').textContent, li.querySelector('.rl-name').textContent]) : null,
    listEmpty: vis('#subj-list') && q('#subj-list > .subj-message') ? txt('#subj-list > .subj-message') : null,
    chips: vis('#filter-list') ? qa('#filter-list button.cat').map((b) => [b.dataset.cat, b.querySelector('.count').textContent, b.getAttribute('aria-pressed'), b.classList.contains('is-zero')]) : null,
    filterNote: txt('#filter-note'),
    target: vis('#compare-target') ? txt('#compare-target') : null,
    sentence: vis('#compare-body') ? txt('#compare-sentence') : null,
    compareEmpty: vis('#compare-empty') ? txt('#compare-empty') : null,
    compareWait: vis('#compare-wait') ? txt('#compare-wait') : null,
    note: vis('#compare-note') && q('#compare-note .is-on') ? txt('#compare-note .is-on') : null,
    noteShown: qa('#compare-note .note-text').filter((t) => getComputedStyle(t).visibility !== 'hidden').map((t) => t.textContent),
    axisY: vis('#compare-chart svg') ? txt('#compare-chart .ax-title-y') : null,
    here: vis('#compare-chart svg') ? txt('#compare-chart .here-label') : null,
    // 図の面の合計（%）。面がないとき（「ここ」が 0 で濃い面がないなど）は 0。両方のタブを読んで合わせるとき 0 を「空」と区別するため、[値] で返す
    belowPct: !vis('#compare-chart svg') ? null : [q('#compare-chart path.area-below') ? +q('#compare-chart path.area-below').dataset.pct : 0],
    equalPct: !vis('#compare-chart svg') ? null : [q('#compare-chart path.area-equal') ? +q('#compare-chart path.area-equal').dataset.pct : 0],
    basisBtns: qa('#compare-basis, .basis button').length, ageBtns: qa('#compare-age, .ages button').length,
    dotsReached: qa('.subj-reached circle').length, dotsHollow: qa('.subj-hollow circle').length,
    circlePath: qa('#layer-subjective path.subj-circle').length, roadPath: qa('#layer-roads path.walk-roads').length,
    marker: q('#layer-marker .marker').getAttribute('display') === 'none' ? null : txt('#layer-marker .marker-label'),
    blockSelect: !!q('#subj-block'), btnBlocksVisible: vis('#btn-blocks'),
    facShown: qa('#layer-facilities circle').filter((c) => c.getAttribute('display') !== 'none').length,
    facDim: qa('#layer-facilities circle.is-dim').filter((c) => c.getAttribute('display') !== 'none').length,
    layerFacDisplay: q('#layer-facilities').getAttribute('display'),
    guide: vis('#map-guide') ? txt('#map-guide') : null
  };
}"""

TAB = """(n) => { const A = KotoApp; if (A.state.view === 'subjective' && A.state.panelTab !== n) A.setState({ panelTab: n }); }"""


def read_both(page):
    """両方のタブを読んで合わせる（読み終えたら元のタブに戻す）"""
    s0 = page.evaluate(READ)
    if s0["view"] != "subjective" or s0["tabs"] is None:
        return s0
    cur = s0["panelTab"]
    alt = "compare" if cur == "reach" else "reach"
    page.evaluate(TAB, alt)
    s1 = page.evaluate(READ)
    page.evaluate(TAB, cur)
    for k, v in s1.items():
        if s0.get(k) in (None, False, 0, [], "") and v not in (None, False, 0, [], ""):
            s0[k] = v
    return s0


HEADER = """() => {
  const h1 = document.querySelector('header.top h1'), sel = document.getElementById('city-select');
  const R = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height }; };
  const cs = (e) => getComputedStyle(e);
  const after = sel ? getComputedStyle(sel.parentElement, '::after').content : null;
  const rest = sel ? [...h1.childNodes].filter((n) => !(n.contains && n.contains(sel))).map((n) => n.textContent).join('') : h1.textContent;
  return {
    hasSelect: !!sel, inH1: !!sel && h1.contains(sel), aria: sel && sel.getAttribute('aria-label'), tag: sel && sel.tagName,
    options: sel ? [...sel.options].map((o) => [o.value, o.textContent]) : null, value: sel && sel.value,
    shown: sel ? sel.selectedOptions[0].textContent + rest : h1.textContent,
    h1Fs: parseFloat(cs(h1).fontSize), h1Fw: cs(h1).fontWeight, h1LineH: parseFloat(cs(h1).lineHeight),
    selFs: sel && parseFloat(cs(sel).fontSize), selFw: sel && cs(sel).fontWeight, selBorderB: sel && parseFloat(cs(sel).borderBottomWidth),
    selBorderColor: sel && cs(sel).borderBottomColor, after, h1: R(h1), sel: sel && R(sel),
    overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth, vw: document.documentElement.clientWidth,
    title: document.title
  };
}"""

BAR = """() => {
  const q = (s) => document.querySelector(s), qa = (s) => [...document.querySelectorAll(s)];
  const R = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height }; };
  const bar = q('#subj-bar');
  const items = qa('#subj-bar .bar-row > *, #subj-presets > *, #subj-mode > .bar-label, #subj-mode-btns > *, #subj-minute-btns > *, #subj-travel-note .nb').filter((e) => e.offsetParent !== null && !e.matches('.presets, .minutes, #subj-travel-note, #subj-mode'));
  const rects = items.map((e) => ({ text: e.textContent.trim(), cls: e.className, ...R(e) }));
  const hits = [];
  for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) {
    const a = rects[i], b = rects[j];
    if (a.l < b.r - 0.5 && b.l < a.r - 0.5 && a.t < b.b - 0.5 && b.t < a.b - 0.5) hits.push([a.text, b.text]);
  }
  const br = R(bar);
  const outside = rects.filter((r) => r.l < br.l - 0.5 || r.r > br.r + 0.5 || r.t < br.t - 0.5 || r.b > br.b + 0.5).map((r) => r.text);
  const clipped = qa('#subj-travel-note .nb').filter((s) => s.scrollWidth > s.clientWidth + 1 && getComputedStyle(s).overflow !== 'visible').map((s) => s.textContent);
  const fs = (e) => parseFloat(getComputedStyle(e).fontSize);
  const noteSpans = qa('#subj-travel-note .nb');
  return {
    label: q('#subj-travel-label').textContent, labelShown: q('#subj-travel-label').offsetParent !== null, minuteBtns: qa('#subj-minute-btns button').map((b) => b.textContent),
    modeShown: q('#subj-mode').offsetParent !== null, modeLabel: q('#subj-mode > .bar-label').textContent, modeAria: q('#subj-mode-btns').getAttribute('aria-label'),
    modeBtns: qa('#subj-mode-btns button').map((b) => [b.id, b.textContent, b.getAttribute('aria-pressed'), parseFloat(getComputedStyle(b).fontSize)]),
    modeRect: q('#subj-mode').offsetParent !== null ? R(q('#subj-mode')) : null, minutesRect: R(q('#subj-minute-btns')),
    barH: br.h, mapH: q('#map').getBoundingClientRect().height, vh: window.innerHeight,
    minuteAria: q('#subj-minute-btns').getAttribute('aria-label'),
    presets: qa('#subj-presets button').map((b) => b.textContent), hasBlockSelect: !!q('#subj-block'),
    note: q('#subj-travel-note').textContent, noteParts: noteSpans.map((s) => [s.className, s.textContent, fs(s)]),
    caveatFs: q('#subj-travel-note .nb-caveat') ? fs(q('#subj-travel-note .nb-caveat')) : null,
    hintFs: fs(q('.bar-click')), hits, outside, clipped, barOverflow: bar.scrollWidth - bar.clientWidth, bar: br,
    click: q('.bar-click').offsetParent !== null ? q('.bar-click').textContent : null
  };
}"""

MAPGEOM = """() => {
  const A = KotoApp, q = (s) => document.querySelector(s), qa = (s) => [...document.querySelectorAll(s)];
  const m = q('#map').getBoundingClientRect();
  const R = (e) => { const r = e.getBoundingClientRect(); return { l: r.left - m.left, t: r.top - m.top, r: r.right - m.left, b: r.bottom - m.top }; };
  const wardBox = q('#layer-blocks').getBoundingClientRect();
  const cs = (e) => getComputedStyle(e);
  const road = q('path.walk-roads'), circ = q('path.subj-circle');
  const dot = q('.subj-reached circle'), hol = q('.subj-hollow circle'), fac = qa('#layer-facilities circle').find((c) => c.getAttribute('display') !== 'none');
  const ps = A.placeStats();
  return {
    W: m.width, H: m.height, k: A.getK(),
    blocks: { l: wardBox.left - m.left, t: wardBox.top - m.top, r: wardBox.right - m.left, b: wardBox.bottom - m.top },
    places: ps.shown, placeMode: ps.mode, placeFs: qa('#layer-places text').filter((t) => t.getAttribute('display') !== 'none').map((t) => Math.round(t.getBoundingClientRect().height)),
    placeNames: qa('#layer-places text').map((t) => t.textContent),
    road: road ? { stroke: cs(road).stroke, w: parseFloat(cs(road).strokeWidth), o: parseFloat(cs(road).strokeOpacity), fill: cs(road).fill } : null,
    circle: circ ? { box: R(circ), dash: cs(circ).strokeDasharray, stroke: cs(circ).stroke } : null,
    dot: dot ? { fill: cs(dot).fill, stroke: cs(dot).stroke, r: dot.getBoundingClientRect().width / 2 } : null,
    hollow: hol ? { fill: cs(hol).fill, stroke: cs(hol).stroke } : null,
    fac: fac ? { fill: cs(fac).fill, r: fac.getBoundingClientRect().width / 2 } : null,
    neighborLabels: qa('#layer-labels text').filter((t) => t.getAttribute('display') !== 'none').map((t) => t.textContent)
  };
}"""

FONTS = """() => {
  const q = (s) => document.querySelector(s), qa = (s) => [...document.querySelectorAll(s)];
  const fs = (s) => { const e = q(s); return e && e.offsetParent !== null ? parseFloat(getComputedStyle(e).fontSize) : null; };
  return {
    lead: fs('#headline-lead'), num: fs('#headline-num'), circle: fs('.circle-line'), tab: fs('#ptab-reach'), legend: fs('#subj-legend .bl-text'),
    listItem: fs('.reach-list li .rl-name'), listMin: fs('.reach-list li .rl-min'), sentence: fs('#compare-sentence'), note: fs('#compare-note .is-on'),
    axis: qa('#compare-chart .ax-x text, #compare-chart .ax-y text').filter((t) => t.getBoundingClientRect().height > 0).map((t) => Math.round(t.getBoundingClientRect().height * 10) / 10),
    axisFs: qa('#compare-chart svg').length ? (() => { const s = q('#compare-chart svg'); const vb = s.viewBox.baseVal; const k = s.getBoundingClientRect().width / vb.width; return qa('#compare-chart .ax-x text, #compare-chart .ax-y text').map((t) => parseFloat(getComputedStyle(t).fontSize) * k); })() : [],
    source: fs('#source li'), barHint: fs('#subj-travel-note .nb'), other: fs('#headline-other'), otherNumW: q('#headline-other strong') && q('#headline-other').offsetParent !== null ? +getComputedStyle(q('#headline-other strong')).fontWeight : null, who: fs('#question-who'), target: fs('#compare-target'), chip: fs('#filter-list button.cat'), place: null
  };
}"""

FIT = """() => {
  const q = (s) => document.querySelector(s), p = q('#panel');
  const ul = q('.reach-list');
  let full = 0;
  if (ul && ul.offsetParent !== null) {
    const u = ul.getBoundingClientRect();
    for (const li of ul.querySelectorAll('li')) { const r = li.getBoundingClientRect(); if (r.top >= u.top - 0.5 && r.bottom <= u.bottom + 0.5) full++; }
  }
  return { sh: p.scrollHeight, ch: p.clientHeight, docSh: document.documentElement.scrollHeight, vh: window.innerHeight, fullItems: full };
}"""

TIME_CHANGE = """async ([lon, lat, name, mins, mode]) => {
  const A = KotoApp;
  await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
  const t0 = performance.now();
  A.setState(mode ? { mode } : { point: { lon, lat, preset: name }, minutes: mins });
  await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
  const s = A.computeSubjective();
  return { ms: performance.now() - t0, segs: s && s.segs ? s.segs.length / 4 : 0 };
}"""


def open_page(p, w, h, tag, url=URL, routes=None):
    b = p.chromium.launch(channel="chrome", headless=True)
    mobile = w < 800
    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, has_touch=mobile, is_mobile=mobile)
    page = ctx.new_page()
    page.on("console", lambda m: issues.append((tag, m.type, m.text)) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: issues.append((tag, "pageerror", str(e))))
    page.on("requestfailed", lambda r: issues.append((tag, "requestfailed", r.url)) if "?city=" not in r.url else None)
    page.on("response", lambda r: issues.append((tag, "http%d" % r.status, r.url)) if r.status >= 400 else None)
    reqs = []
    page.on("request", lambda r: reqs.append(r.url))
    if routes:
        for pat, body in routes.items():
            page.route(pat, lambda route, request, body=body: route.fulfill(status=200, content_type="application/json", body=body))
    page.goto(url, wait_until="networkidle")
    page.wait_for_selector("#layer-facilities circle")
    page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=60000)
    return b, page, reqs


def preset_of(name):
    return [p for p in PRESETS if p["name"] == name][0]


# ---------------------------------------------------------------- 確かめる

def check_python_consistency(mode, r):
    """自前の計算（check_reach.py の関数を使う）が、check_reach.py の出力と同じであること（手段ごと）"""
    rep, py_presets, mesh_times, weights, unlinked = r["rep"], r["presets"], r["mesh_times"], r["weights"], r["unlinked"]
    pm = per_min(mode)
    for pr in rep["presets"]:
        t = py_presets[pr["name"]]
        mine = {str(m): sum(1 for x in t if x <= m * pm) for m in MINUTES}
        ok(f"python {mode}：{pr['name']} の届く施設数（全大区分）が check_reach.py の出力と一致 {mine}", mine == {k: v for k, v in pr["reach"].items()}, pr["reach"])
    for m in MINUTES:
        dist = {}
        for mt, w in zip(mesh_times, weights):
            c = sum(1 for x in mt if x <= m * pm)
            dist[c] = dist.get(c, 0) + w
        want = {int(c): w for c, w in rep["pop_by_count_all_facilities"][str(m)]}
        ok(f"python {mode}：{m}分の人口で重みづけした分布（全大区分）が check_reach.py の出力と一致（{len(want)} 段階）", dist == want)
    ok(f"python {mode}：道につながらない人口 {unlinked} 人が check_reach.py の出力（{rep['mesh_not_within_snap']['pop']} 人）と一致",
       unlinked == rep["mesh_not_within_snap"]["pop"] and sum(weights) == rep["pop_in_comparison"])


def compare_ref_py(label, ref, py):
    """(2) ページ内の KotoWalk と (1) Python の照合"""
    ok(f"{label}：KotoWalk と Python で届く施設数 {ref['reach']}・円の中 {ref['inCircle']} が一致",
       ref["reach"] == py["reach"] and ref["inCircle"] == py["inCircle"] and sorted(x[0] for x in ref["list"]) == sorted(py["reached"]), (ref["reach"], py["reach"], ref["inCircle"], py["inCircle"]))
    pm = py["perMin"]
    mins_ok = all(x[1] == max(1, math.ceil(py["times"][x[0]] / pm)) or abs(py["times"][x[0]] - pm * round(py["times"][x[0]] / pm)) < 0.01
                  for x in ref["list"] if x[0] in py["times"])
    ok(f"{label}：施設ごとの分数（切り上げ、1分未満は1分）が KotoWalk と Python で一致", mins_ok)
    ok(f"{label}：「少ない」{ref['below']:.4f}・「同じ数」{ref['equal']:.4f} が Python（{py['below']:.4f}・{py['equal']:.4f}）と一致",
       abs(ref["below"] - py["below"]) < 1e-9 and abs(ref["equal"] - py["equal"]) < 1e-9)
    ok(f"{label}：大区分ごとの届く施設数（絞り込みにかかわらず）が KotoWalk と Python で一致 {py['byCat']}", ref["byCat"] == py["byCat"], ref["byCat"])


def expected_circle(mode, minutes, in_circle, hollow):
    r = dist_text(radius_m(mode, minutes), mode)
    s = f"直線距離 {r} の円の中には {in_circle} 施設"
    if hollow:
        s += f"。うち {hollow} 施設は、道沿いでは{minutes}分で届かない"
    elif in_circle > 0:
        s += f"。すべて、道沿いでも{minutes}分で届く"
    return s


def expected_target(cats):
    n = len(CATS)
    if cats is None:
        return f"対象：{n} 大区分すべて"
    chosen = [c for c in CATS if c in cats]
    t = f"対象：{n} 大区分のうち {len(chosen)}"
    if chosen:
        t += "（" + "、".join(chosen[:3]) + ("ほか" if len(chosen) > 3 else "") + "）"
    return t


def expected_note(unlinked):
    note = CITY["population"]["note"]
    return note + ("。道につながらない %d 人を除く" % unlinked if unlinked > 0 else "")


def set_cats(page, cats):
    page.evaluate("(c) => KotoApp.setState({ cats: new Set(c === null ? KotoApp.data.catList.map((d) => d.name) : c) })", cats)


def check_case(page, tag, mode, name, minutes, fkey, cats, ref, py, py_other, unlinked, wide):
    t = TRV[mode]
    verb = t["verb"]
    label = f"{tag} {t['label']} {name}・{minutes}分・{FILTER_LABEL[fkey]}"
    s = read_both(page)
    value = ref["reach"]
    hollow = ref["inCircle"] - ref["reach"]
    ok(f"{label}：手段は {mode}（state.mode）", s["mode"] == mode, s["mode"])
    ok(f"{label}：見出し「{verb}{minutes}分で届く施設」{value} 施設", s["lead"] == f"{verb}{minutes}分で届く施設" and s["num"] == str(value) and s["unit"] == "施設", (s["lead"], s["num"]))
    # もう一方の手段の行：同じ地点・同じ分数・同じ絞り込み（その手段にその分数がないときは出さない）
    om = other_mode(mode)
    if minutes in TRV[om]["minutes"]:
        want_other = f"{TRV[om]['verb']}{minutes}分なら {py_other['reach']} 施設"
        ok(f"{label}：もう一方の手段の行「{want_other}」（数字は太字）", s["other"] == want_other and s["otherNum"] == str(py_other["reach"]), (s["other"], s["otherNum"]))
    else:
        ok(f"{label}：もう一方の手段にこの分数がないので、もう一方の手段の行は出さない", s["other"] is None, s["other"])
    want_circle = expected_circle(mode, minutes, ref["inCircle"], hollow)
    ok(f"{label}：円との比較「{want_circle}」（半径 {dist_text(radius_m(mode, minutes), mode)}）", s["circle"] == want_circle, s["circle"])
    ok(f"{label}：地図の点（{verb}届く {value}・円の中だが届かない {hollow}）、円 1、道", s["dotsReached"] == value and s["dotsHollow"] == hollow and s["circlePath"] == 1 and s["roadPath"] == 1,
       (s["dotsReached"], s["dotsHollow"], s["circlePath"], s["roadPath"]))
    ok(f"{label}：タブ「届く施設」「町全体との比較」", s["tabs"] == ["届く施設", "町全体との比較"], s["tabs"])
    ok(f"{label}：地図の記号の凡例「{verb}届く」「円の中だが届かない」「{verb}届く道」「直線距離の円」",
       s["legend"] == [f"{verb}届く", "円の中だが届かない", f"{verb}届く道", "直線距離の円"], s["legend"])
    # 一覧
    lo = t["listOrder"]
    if value:
        want = [[f"{x[1]}分", x[2]] for x in ref["list"]]
        ok(f"{label}：一覧の見出し「（{lo}・{value} 件）」と {value} 件、分数と名前（費用の短い順）", s["listHead"] == f"届く施設の一覧（{lo}・{value} 件）" and s["list"] == want,
           (s["listHead"], (s["list"] or [])[:3], want[:3]))
    else:
        ok(f"{label}：一覧は「{verb}{minutes}分で届く施設はありません。」（見出しは 0 件）", s["listEmpty"] == f"{verb}{minutes}分で届く施設はありません。" and s["listHead"] == f"届く施設の一覧（{lo}・0 件）",
           (s["listHead"], s["listEmpty"]))
    # 絞り込みのボタン：届く施設の内訳（絞り込みにかかわらず）
    want_chips = [[c, str(py["byCat"].get(c, 0)), "true" if (cats is None or c in cats) else "false", py["byCat"].get(c, 0) == 0] for c in CATS]
    ok(f"{label}：大区分のボタン（{len(CATS)} つ、city.json の順）の件数は届く施設の内訳で、0 件は破線（is-zero）、見出しに「（届く施設の内訳）」",
       s["chips"] == want_chips and s["filterNote"] == "（届く施設の内訳）", (s["chips"], want_chips))
    # 町全体との比較
    ok(f"{label}：比較のタブの先頭「{expected_target(cats)}」", s["target"] == expected_target(cats), s["target"])
    ok(f"{label}：基準の切り替えと年代のボタンがない", s["basisBtns"] == 0 and s["ageBtns"] == 0, (s["basisBtns"], s["ageBtns"]))
    if cats == []:
        ok(f"{label}：大区分なし：図と文の代わりに「大区分を1つ以上選ぶと、比較を表示します」", s["compareEmpty"] == "大区分を1つ以上選ぶと、比較を表示します" and s["sentence"] is None, (s["compareEmpty"], s["sentence"]))
        return
    if value == 0:
        want_sent = f"ここから届く施設は 0。町民の {pct_text(ref['equal'])} が同じ状況です"
    else:
        want_sent = f"町民の {pct_text(ref['below'])} は、ここより届く施設が少ない（同じ数は {pct_text(ref['equal'])}）"
    ok(f"{label}：文「{want_sent}」", s["sentence"] == want_sent, s["sentence"])
    ok(f"{label}：図の濃い面の合計 {s['belowPct']}% = 「少ない」{ref['below'] * 100:.3f}%、中間の面 = 「同じ数」", s["belowPct"] is not None and abs(s["belowPct"][0] - ref["below"] * 100) < 1e-6
       and s["equalPct"] is not None and abs(s["equalPct"][0] - ref["equal"] * 100) < 1e-6, (s["belowPct"], s["equalPct"], ref["below"], ref["equal"]))
    ok(f"{label}：縦軸の名前「町民の割合（%）」、「ここ：{value}施設」", s["axisY"] == "町民の割合（%）" and s["here"] == f"ここ：{value}施設", (s["axisY"], s["here"]))
    ok(f"{label}：前提の1行「{expected_note(unlinked)}」（ほかの注記は出さない）", s["note"] == expected_note(unlinked) and s["noteShown"] == [expected_note(unlinked)], (s["note"], s["noteShown"]))


def check_header(page, tag, w):
    e = page.evaluate(HEADER)
    want_opts = [[c["id"], c["name"]] for c in CITIES["cities"]]
    ok(f"{tag} 見出し：自治体名がドロップダウン（<select id=\"city-select\" aria-label=\"自治体\">、h1 の中）で、選択肢は cities.json の順 {want_opts}",
       e["hasSelect"] and e["inH1"] and e["aria"] == "自治体" and e["tag"] == "SELECT" and e["options"] == want_opts, e)
    ok(f"{tag} 見出し：「{e['shown']}」と読める（選んでいるのは神山町）", e["shown"] == "神山町の公共施設　俯瞰と主観" and e["value"] == "kamiyama", e["shown"])
    ok(f"{tag} 見出し：ドロップダウンの文字は見出しのまま（{e['selFs']}px・{e['selFw']} = 見出し {e['h1Fs']}px・{e['h1Fw']}）", e["selFs"] == e["h1Fs"] and e["selFw"] == e["h1Fw"], e)
    ok(f"{tag} 見出し：下線（{e['selBorderB']}px）と「▾」（{e['after']}）で選べることがわかる", e["selBorderB"] >= 1.5 and e["after"] and "▾" in e["after"], e)
    ok(f"{tag} 見出し：1行（高さ {e['h1']['h']:.1f}px ≦ 行の高さ {e['h1LineH']:.1f}px + 1）で、ドロップダウンが見出しの行の中（{e['sel']['t']:.1f}〜{e['sel']['b']:.1f}）、横にはみ出さない",
       e["h1"]["h"] <= e["h1LineH"] + 1 and e["sel"]["t"] >= e["h1"]["t"] - 0.5 and e["sel"]["b"] <= e["h1"]["b"] + 0.5 and e["overflowX"] <= 0 and e["sel"]["r"] <= e["vw"], e)
    ok(f"{tag} <title> は「公共施設　俯瞰と主観」のまま", e["title"] == "公共施設　俯瞰と主観", e["title"])


CATGEOM = """() => [...document.querySelectorAll('#filter-list button.cat')].map((b) => {
  const r = (e) => e.getBoundingClientRect();
  const n = b.querySelector('.name'), tr = b.querySelector('.track'), bar = b.querySelector('.bar'), c = b.querySelector('.count');
  return { name: n.textContent, nameR: r(n).right, nameSW: n.scrollWidth, nameCW: n.clientWidth, trackL: r(tr).left, barL: r(bar).left, barR: r(bar).right, countL: r(c).left, btnR: r(b).right };
})"""

SOURCE = """() => {
  const ul = document.getElementById('source-list');
  const lh = parseFloat(getComputedStyle(ul.querySelector('li')).lineHeight) || 1.5 * parseFloat(getComputedStyle(ul.querySelector('li')).fontSize);
  // 行の数：li の行ごとの矩形（getClientRects）の上端の種類
  const tops = new Set();
  for (const li of ul.querySelectorAll('li')) for (const rc of li.getClientRects()) if (rc.width > 0) tops.add(Math.round(rc.top));
  return { lines: tops.size, h: ul.getBoundingClientRect().height, lh, overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth };
}"""


def check_overview(page, tag, w):
    s = page.evaluate(READ)
    ok(f"{tag} 俯瞰視点：見出し「表示している施設」{len(FAC)} 施設、全施設の点", s["lead"] == "表示している施設" and s["num"] == str(len(FAC)) and s["facShown"] == len(FAC) and s["facDim"] == 0, (s["lead"], s["num"], s["facShown"]))
    cats = page.evaluate("() => [...document.querySelectorAll('#filter-list button.cat')].map((b) => [b.dataset.cat, b.querySelector('.count').textContent])")
    want = [[c, str(sum(1 for f in FAC if f["cat"] == c))] for c in CATS]
    ok(f"{tag} 俯瞰視点：大区分は city.json の categories の順（{len(CATS)} つ）で、件数は町全体 {want}", cats == want and len(FAC) == 58 and len(CATS) == 5, cats)
    # そのほか：名前の欄は、いちばん長い名前が横棒に重ならない幅
    g = page.evaluate(CATGEOM)
    bad = [x for x in g if x["nameR"] > x["trackL"] + 0.5 or x["nameR"] > x["barL"] + 0.5 or x["nameSW"] > x["nameCW"] + 1 or x["barR"] > x["countL"] + 0.5]
    longest = max(g, key=lambda x: len(x["name"]))
    ok(f"{tag} 俯瞰視点：大区分の名前が横棒に重ならない（いちばん長い「{longest['name']}」の右端 {longest['nameR']:.1f} ≦ 横棒の左端 {longest['trackL']:.1f}）、名前が切れない",
       not bad and longest["name"] == "役場・公民館・集会所", bad or longest)
    # 手段の切り替えは俯瞰視点では出さない（操作の帯は主観視点のもの）
    ok(f"{tag} 俯瞰視点：手段の切り替え・操作の帯・もう一方の手段の行を出さない", s["modeBar"] is None and s["other"] is None
       and page.evaluate("document.getElementById('subj-bar').hidden && document.getElementById('subj-mode').offsetParent === null"), (s["modeBar"], s["other"]))
    # データの注意：大区分の一覧の下に、見出しと箇条書きで常に出す（14px 以上）
    nl = s["notesList"]
    ok(f"{tag} 俯瞰視点：データの注意「このデータの注意」と {len(NOTES)} 文（city.json の notes と同じ）を常に出す、折りたたみは出さない",
       nl is not None and nl[0] == "このデータの注意" and nl[1] == NOTES and s["notesFold"] is None, (nl, s["notesFold"]))
    pos = page.evaluate("""() => { const r = (id) => document.getElementById(id).getBoundingClientRect(); const p = document.getElementById('panel');
      const li = [...document.querySelectorAll('#city-notes-list li')];
      return { filterB: r('sec-filter').bottom, notesT: r('city-notes-list').top, notesB: r('city-notes-list').bottom, panelB: p.getBoundingClientRect().bottom, sh: p.scrollHeight, ch: p.clientHeight,
               fs: li.map((e) => parseFloat(getComputedStyle(e).fontSize)), docSh: document.documentElement.scrollHeight }; }""")
    ok(f"{tag} 俯瞰視点：データの注意は大区分の一覧のすぐ下（一覧の下端 {pos['filterB']:.0f} ≦ 注意の上端 {pos['notesT']:.0f}）で、文字は 14px 以上（{sorted(set(pos['fs']))}）",
       pos["notesT"] >= pos["filterB"] - 0.5 and pos["notesT"] - pos["filterB"] < 40 and min(pos["fs"]) >= 14, pos)
    if w >= 800:
        ok(f"{tag} 俯瞰視点：データの注意がスクロールせずに見える（注意の下端 {pos['notesB']:.0f} ≦ パネルの下端 {pos['panelB']:.0f}）",
           pos["notesB"] <= pos["panelB"] + 0.5 and pos["sh"] <= pos["ch"] + 1, pos)
    ok(f"{tag} 「町丁目の比較」のボタンを出さない（views.blocks が false）", not s["btnBlocksVisible"], s["btnBlocksVisible"])
    page.keyboard.press("3")
    page.wait_for_timeout(300)
    ok(f"{tag} 俯瞰視点で 3 キーは効かない", page.evaluate("[KotoApp.state.view, document.body.dataset.view]") == ["overview", "overview"])
    g = page.evaluate(MAPGEOM)
    bx = g["blocks"]
    ok(f"{tag} 俯瞰視点：町の全体（5 大字の外接矩形 {bx['l']:.0f},{bx['t']:.0f}〜{bx['r']:.0f},{bx['b']:.0f}）が地図（{g['W']:.0f}×{g['H']:.0f}）に収まる（倍率 {g['k']}）",
       g["k"] == 1 and bx["l"] >= -0.5 and bx["t"] >= -0.5 and bx["r"] <= g["W"] + 0.5 and bx["b"] <= g["H"] + 0.5 and ((bx["r"] - bx["l"]) >= 0.6 * g["W"] or (bx["b"] - bx["t"]) >= 0.6 * g["H"]), g)
    ok(f"{tag} 俯瞰視点：地名は大字の名前だけ（{g['places']}）で、5 つすべてが読める（14px）",
       sorted(g["places"]) == sorted(OAZA) and set(g["placeNames"]) == set(OAZA) and all(13 <= h <= 22 for h in g["placeFs"]), (g["places"], g["placeFs"]))
    ok(f"{tag} 俯瞰視点：施設の点は緑で、画面上の半径 {g['fac']['r']:.1f}px（3px 以上）", g["fac"]["fill"] in ("rgb(47, 158, 91)",) and g["fac"]["r"] >= 3, g["fac"])
    ok(f"{tag} 周辺の市町村の名前（{g['neighborLabels']}）は city.json の neighborLabels の中から", set(g["neighborLabels"]) <= set(CITY["neighborLabels"]) and len(g["neighborLabels"]) >= 1, g["neighborLabels"])
    # 出典の行
    src = page.evaluate(SOURCE)
    timings[f"{tag} 出典の行数"] = src["lines"]
    if w == 1600:
        ok(f"{tag} 出典の行は 1600×900 で3行以内（{src['lines']} 行、高さ {src['h']:.0f}px）", 1 <= src["lines"] <= 3 and src["h"] <= 3 * src["lh"] + 2, src)
    else:
        ok(f"{tag} 出典の行：折り返して全文が出て、横にはみ出さない（{src['lines']} 行）", src["lines"] >= 1 and src["overflowX"] <= 0, src)


def check_bar(page, tag, w):
    e = page.evaluate(BAR)
    mode = page.evaluate("KotoApp.state.mode")
    t = TRV[mode]
    want_btns = [[f"mode-{m}", TRV[m]["label"], "true" if m == mode else "false"] for m in MODES]
    ok(f"{tag} 操作の帯（{t['label']}）：手段の切り替え（見出しの文字「手段」、ボタン {[b[1] for b in want_btns]}、id と aria-pressed、16px 以上）",
       e["modeShown"] and e["modeLabel"] == "手段" and e["modeAria"] == "手段" and [b[:3] for b in e["modeBtns"]] == want_btns and all(b[3] >= 16 for b in e["modeBtns"]), e["modeBtns"])
    mr, nr = e["modeRect"], e["minutesRect"]
    ok(f"{tag} 操作の帯（{t['label']}）：手段の切り替えは分数の前（同じ行なら左、折り返したら上の行）",
       mr is not None and ((abs(mr["t"] - nr["t"]) < 8 and mr["r"] <= nr["l"] + 0.5) or mr["b"] <= nr["t"] + 0.5), (mr, nr))
    ok(f"{tag} 操作の帯（{t['label']}）：分数のボタン {e['minuteBtns']}（aria-label「{t['label']}の分数」）。手段の名前のラベルは切り替えと重複するので出さない",
       e["minuteBtns"] == [f"{m}分" for m in t["minutes"]] and e["minuteAria"] == t["label"] + "の分数" and not e["labelShown"], e)
    ok(f"{tag} 操作の帯：用意した地点のボタン 6 つ（name の文字）、区域のドロップダウンなし", e["presets"] == [p["name"] for p in PRESETS] and not e["hasBlockSelect"], e["presets"])
    if t.get("caveat"):
        ok(f"{tag} 操作の帯（{t['label']}）：注記は travel.note、そのあとに caveat（「{t['caveat']}」）", e["note"] == t["note"] + t["caveat"] and e["noteParts"][-1][1] == t["caveat"] and "nb-caveat" in e["noteParts"][-1][0], e["noteParts"])
        ok(f"{tag} 操作の帯（{t['label']}）：caveat は注記と同じ大きさ（{e['caveatFs']}px。注記 {[x[2] for x in e['noteParts']]}、16px 以上）",
           e["caveatFs"] is not None and all(x[2] == e["caveatFs"] for x in e["noteParts"]) and e["caveatFs"] >= 16 and e["hintFs"] == e["caveatFs"], e["noteParts"])
    else:
        ok(f"{tag} 操作の帯（{t['label']}）：注記は「{t['note']}」で、caveat（「車を運転できる人にとっての数です」）は出さない（車のときだけ）",
           e["note"] == t["note"] and e["caveatFs"] is None and "車を運転できる人" not in e["note"] and all(x[2] >= 16 for x in e["noteParts"]), e["noteParts"])
    ok(f"{tag} 操作の帯（{t['label']}）：文字やボタンが重ならず（{e['hits']}）、帯からはみ出さず（{e['outside']}）、切れない（横のはみ出し {e['barOverflow']}）",
       not e["hits"] and not e["outside"] and not e["clipped"] and e["barOverflow"] <= 0, e)
    timings[f"{tag} 操作の帯の高さ（{t['label']}。px）"] = round(e["barH"], 1)
    timings[f"{tag} 地図の高さ（{t['label']}。px）"] = round(e["mapH"], 1)
    if w >= 800:
        # 地図を大きく削らない：帯は画面の高さの 20% 以下で、地図は 55% 以上
        ok(f"{tag} 操作の帯（{t['label']}）の高さ {e['barH']:.0f}px は画面の 20% 以下、地図の高さ {e['mapH']:.0f}px は画面の 55% 以上",
           e["barH"] <= 0.2 * e["vh"] and e["mapH"] >= 0.55 * e["vh"], (e["barH"], e["mapH"], e["vh"]))
    return e


def check_map_subjective(page, tag, name, mode):
    g = page.evaluate(MAPGEOM)
    verb = TRV[mode]["verb"]
    c = g["circle"]
    ok(f"{tag} {name}（{mode}）：円（破線 {c['dash']}）が地図に収まる（{c['box']['l']:.0f},{c['box']['t']:.0f}〜{c['box']['r']:.0f},{c['box']['b']:.0f} / {g['W']:.0f}×{g['H']:.0f}）",
       c["dash"] not in ("none", "") and c["box"]["l"] >= -1 and c["box"]["t"] >= -1 and c["box"]["r"] <= g["W"] + 1 and c["box"]["b"] <= g["H"] + 1, c)
    # 円が見える倍率まで寄る（徒歩の 800 m の円も、地図の短い辺の半分以上の大きさ）
    diam = min(c["box"]["r"] - c["box"]["l"], c["box"]["b"] - c["box"]["t"])
    ok(f"{tag} {name}（{mode}）：円の直径 {diam:.0f}px が地図の短い辺 {min(g['W'], g['H']):.0f}px の半分以上（倍率 {g['k']:.1f}）", diam >= 0.5 * min(g["W"], g["H"]), (diam, g["k"]))
    r = g["road"]
    ok(f"{tag} {name}（{mode}）：{verb}届く道は青（{r['stroke']}）、幅 {r['w']}px（1.6 以上）・不透明度 {r['o']}（0.8 以上）、塗りなし", r["stroke"] == "rgb(47, 109, 181)" and r["w"] >= 1.6 and r["o"] >= 0.8 and r["fill"] == "none", r)
    rb = page.evaluate("() => { const e = document.querySelector('path.walk-roads'); const r = e.getBoundingClientRect(); return [r.width, r.height]; }")
    ok(f"{tag} {name}（{mode}）：届く道が見える大きさ（外接矩形 {rb[0]:.0f}×{rb[1]:.0f}px）", max(rb) >= 40, rb)
    if g["dot"]:
        ok(f"{tag} {name}（{mode}）：{verb}届く施設は緑の点（{g['dot']['fill']}、半径 {g['dot']['r']:.1f}px）で、道の青と色相が違う", g["dot"]["fill"] == "rgb(47, 158, 91)" and g["dot"]["r"] >= 3, g["dot"])
    if g["hollow"]:
        ok(f"{tag} {name}（{mode}）：円の中だが届かない施設は白抜き（{g['hollow']['fill']}、縁 {g['hollow']['stroke']}）", g["hollow"]["fill"] in ("rgb(255, 255, 255)",) and g["hollow"]["stroke"] != "none", g["hollow"])
    ok(f"{tag} {name}（{mode}）：地名は大字の名前だけ（{g['places']}）", set(g["places"]) <= set(OAZA), g["places"])


def check_fonts(page, tag, chart=False):
    f = page.evaluate(FONTS)
    small = {k: v for k, v in f.items() if isinstance(v, (int, float)) and v is not None and k in ("lead", "circle", "tab", "listItem", "listMin", "sentence", "barHint", "who", "chip", "other") and v < 16}
    small14 = {k: v for k, v in f.items() if isinstance(v, (int, float)) and v is not None and k in ("legend", "note", "source", "target") and v < 14}
    ok(f"{tag} 文字：本文・凡例・札は 16px 以上、凡例・前提の1行・出典は 14px 以上、見出しの数字は大きい（{f['num']}px）、図の目盛りは 15px 以上",
       not small and not small14 and f["num"] and f["num"] >= 48 and (not chart or (f["axisFs"] and min(f["axisFs"]) >= 15 - 0.05)), (small, small14, f))
    if f["other"] is not None:
        ok(f"{tag} もう一方の手段の行は 16px（{f['other']}px）、数字は太字（{f['otherNumW']}）", f["other"] == 16 and f["otherNumW"] >= 700, f)


OTHERPOS = """() => {
  const r = (s) => { const e = document.querySelector(s); return e && e.offsetParent !== null ? e.getBoundingClientRect() : null; };
  const fig = r('#headline-figure'), o = r('#headline-other'), c = r('#sec-circle'), lh = parseFloat(getComputedStyle(document.getElementById('headline-other')).lineHeight);
  return fig && o && c ? { figB: fig.bottom, oT: o.top, oB: o.bottom, cT: c.top, oH: o.height, lh, gapAbove: o.top - fig.bottom, gapBelow: c.top - o.bottom } : null;
}"""


def check_other_line(page, tag, name, mode):
    g = page.evaluate(OTHERPOS)
    ok(f"{tag} {name}（{mode}）：もう一方の手段の行は、見出しの数字の下・円との比較の文の前で、1行（高さ {g and round(g['oH'], 1)}px）、上下に間がある",
       g is not None and g["oT"] >= g["figB"] - 0.5 and g["oB"] <= g["cT"] + 0.5 and g["oH"] <= g["lh"] + 1 and g["gapBelow"] >= 2, g)


def check_notes_subjective(page, tag, wide):
    s = page.evaluate(READ)
    nf = s["notesFold"]
    ok(f"{tag} 主観視点：データの注意はパネルの最後の折りたたみ（<details id=\"city-notes\">、見出し行「このデータの注意（{len(NOTES)}）」、既定は閉じている）。俯瞰の一覧は出さない",
       nf is not None and nf[0] == f"このデータの注意（{len(NOTES)}）" and nf[1] is False and s["notesList"] is None, (nf, s["notesList"]))
    last = page.evaluate("() => { const p = document.getElementById('panel'); const kids = [...p.children].filter((e) => e.offsetParent !== null); return kids.length ? kids[kids.length - 1].id : null; }")
    ok(f"{tag} 主観視点：データの注意はパネルの最後（最後の要素 #{last}）", last == "city-notes", last)
    page.click("#city-notes > summary")
    page.wait_for_timeout(200)
    s2 = page.evaluate(READ)
    fs = page.evaluate("() => [...document.querySelectorAll('#city-notes li')].map((e) => parseFloat(getComputedStyle(e).fontSize))")
    ok(f"{tag} 主観視点：折りたたみを開くと、city.json の notes と同じ {len(NOTES)} 文（14px 以上 {sorted(set(fs))}）",
       s2["notesFold"] is not None and s2["notesFold"][1] is True and s2["notesFold"][2] == NOTES and min(fs) >= 14, s2["notesFold"])
    vis = page.evaluate("() => { const pe = document.getElementById('panel'); const p = pe.getBoundingClientRect(); const li = [...document.querySelectorAll('#city-notes li')]; const b = li[li.length - 1].getBoundingClientRect(); const h = document.querySelector('#city-notes > summary').getBoundingClientRect(); return { lastB: b.bottom, sumT: h.top, panelT: p.top, panelB: wide ? p.bottom : window.innerHeight, scrolled: wide ? pe.scrollTop : window.scrollY, sh: pe.scrollHeight, ch: pe.clientHeight }; }".replace("wide", "true" if wide else "false"))
    ok(f"{tag} 主観視点：開くと、見出し行から最後の文まで見える位置にスクロールする（最後の文の下端 {vis['lastB']:.0f} ≦ {vis['panelB']:.0f}、スクロール {vis['scrolled']:.0f}px）",
       vis["lastB"] <= vis["panelB"] + 1 and vis["sumT"] >= (vis["panelT"] if wide else 0) - 1, vis)
    timings[f"{tag} 主観視点でデータの注意を開いたときのスクロール（px）"] = round(vis["scrolled"])
    return s2


def check_mode_keep(page, tag, name):
    """手段を変えても、分数・地点・タブ・視点は保つ（同じ分数がその手段にあるとき）。手段は視点を変えても保つ"""
    st0 = page.evaluate("() => ({ mode: KotoApp.state.mode, minutes: KotoApp.state.minutes, point: KotoApp.state.point, tab: KotoApp.state.panelTab, view: KotoApp.state.view, cats: [...KotoApp.state.cats].sort() })")
    for target in (other_mode(st0["mode"]), st0["mode"]):
        page.click(f"#mode-{target}")
        page.wait_for_timeout(500)
        st = page.evaluate("() => ({ mode: KotoApp.state.mode, minutes: KotoApp.state.minutes, point: KotoApp.state.point, tab: KotoApp.state.panelTab, view: KotoApp.state.view, cats: [...KotoApp.state.cats].sort(), pressed: [...document.querySelectorAll('#subj-mode-btns button')].map((b) => b.getAttribute('aria-pressed')) })")
        ok(f"{tag} {name}：手段を「{TRV[target]['label']}」に変えても、分数（{st0['minutes']}分）・地点・タブ（{st0['tab']}）・視点・絞り込みはそのまま",
           st["mode"] == target and st["minutes"] == st0["minutes"] and st["point"] == st0["point"] and st["tab"] == st0["tab"] and st["view"] == st0["view"] and st["cats"] == st0["cats"]
           and st["pressed"] == ["true" if m == target else "false" for m in MODES], st)
    # 視点を出入りしても手段は保つ
    page.click(f"#mode-{other_mode(st0['mode'])}")
    page.wait_for_timeout(300)
    page.keyboard.press("1")
    page.wait_for_timeout(300)
    page.keyboard.press("2")
    page.wait_for_timeout(500)
    st = page.evaluate("() => [KotoApp.state.mode, KotoApp.state.view, KotoApp.state.minutes]")
    ok(f"{tag} {name}：俯瞰視点に出て戻っても、手段（{TRV[other_mode(st0['mode'])]['label']}）と分数は保つ", st == [other_mode(st0["mode"]), "subjective", st0["minutes"]], st)
    page.click(f"#mode-{st0['mode']}")
    page.wait_for_timeout(400)


def run(p, w, h, tag, rep, res):
    wide = w >= 800
    b, page, reqs = open_page(p, w, h, tag)
    check_header(page, tag, w)
    check_overview(page, tag, w)
    page.screenshot(path=SHOTS + f"{tag}-1-overview.png", full_page=not wide)
    # 主観視点・地点が未選択
    page.keyboard.press("2")
    page.wait_for_timeout(400)
    s = page.evaluate(READ)
    ok(f"{tag} 主観視点・地点が未選択：見出しの位置に案内だけ、タブなし、もう一方の手段の行なし、全施設を薄く、地図の中央に案内",
       s["msg"] == "地図をクリックするか、上の地点を選んでください" and s["tabs"] is None and s["other"] is None and s["facDim"] == len(FAC) and s["guide"] == "地図をクリックして地点を選ぶ" and s["legend"] is None, s)
    check_bar(page, tag, w)
    page.keyboard.press("3")
    page.wait_for_timeout(300)
    ok(f"{tag} 主観視点で 3 キーは効かない", page.evaluate("KotoApp.state.view") == "subjective")
    page.screenshot(path=SHOTS + f"{tag}-2-no-point.png", full_page=not wide)

    bar_h = {}
    # 手段 × 6地点 × 5・10・15 × 絞り込み
    for mode in MODES:
        page.click(f"#mode-{mode}")
        page.wait_for_timeout(300)
        page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=60000)
        e = check_bar(page, tag, w)
        bar_h[mode] = e["barH"]
        r = res[mode]
        ro = res[other_mode(mode)]
        for pr in PRESETS:
            name = pr["name"]
            page.click(f"#subj-presets button:has-text('{name}')")
            page.wait_for_timeout(700 if wide else 900)
            s = page.evaluate(READ)
            ok(f"{tag} {TRV[mode]['label']} {name}：地点のラベルは「{name}」、印がある、ボタンが押された状態", s["marker"] == name and s["point"]["preset"] == name
               and page.evaluate("(n) => [...document.querySelectorAll('#subj-presets button')].filter((b) => b.getAttribute('aria-pressed') === 'true').map((b) => b.textContent)", name) == [name], s["marker"])
            for m in TRV[mode]["minutes"]:
                page.click(f"#subj-minute-btns button:has-text('{m}分')")
                page.wait_for_timeout(250)
                for fkey, cats in FILTERS:
                    set_cats(page, cats)
                    ref = page.evaluate(REF, [pr["lon"], pr["lat"], m, cats, mode])
                    py = py_case(mode, r["presets"][name], r["mesh_times"], r["weights"], m, cats, pr["lon"], pr["lat"])
                    py_o = py_case(other_mode(mode), ro["presets"][name], ro["mesh_times"], ro["weights"], m, cats, pr["lon"], pr["lat"])
                    if tag == "pc":
                        compare_ref_py(f"{TRV[mode]['label']} {name}・{m}分・{FILTER_LABEL[fkey]}", ref, py)
                        if py["near"]:
                            print("  （境目に近い施設）", mode, name, m, py["near"])
                    check_case(page, tag, mode, name, m, fkey, cats, ref, py, py_o, r["unlinked"], wide)
                set_cats(page, None)
                if wide and m == 10:
                    n_all = py_case(mode, r["presets"][name], r["mesh_times"], r["weights"], m, None, pr["lon"], pr["lat"])["reach"]
                    for tab in ("reach", "compare"):
                        page.evaluate(TAB, tab)
                        page.wait_for_timeout(100)
                        f = page.evaluate(FIT)
                        ok(f"{tag} {TRV[mode]['label']} {name}・10分・「{'届く施設' if tab == 'reach' else '町全体との比較'}」：パネルが縦スクロールなしに収まる（{f['sh']} ≦ {f['ch']}。データの注意は閉じている）"
                           + ("、一覧が %d 件以上見える（%d。届く施設 %d 件）" % (min(2, n_all), f["fullItems"], n_all) if tab == "reach" else ""),
                           f["sh"] <= f["ch"] + 1 and f["docSh"] <= f["vh"] + 1 and (tab != "reach" or f["fullItems"] >= min(2, n_all)), f)
                    page.evaluate(TAB, "reach")
            if name in ("神領（役場）", "上分"):
                page.click("#subj-minute-btns button:has-text('10分')")
                page.wait_for_timeout(700)
                check_map_subjective(page, tag, name, mode)
                check_other_line(page, tag, name, mode)
                if name == "上分":
                    check_fonts(page, f"{tag} {mode}")
                short = {"神領（役場）": "jinryo", "上分": "kamibun"}[name]
                page.evaluate(TAB, "reach")
                page.wait_for_timeout(150)
                page.mouse.move(1, 1)
                page.screenshot(path=SHOTS + f"{tag}-3-{short}-10-{mode}-reach.png", full_page=not wide)
                page.evaluate(TAB, "compare")
                page.wait_for_timeout(150)
                check_fonts(page, f"{tag} {mode} {name} 比較のタブ", chart=True)
                page.screenshot(path=SHOTS + f"{tag}-4-{short}-10-{mode}-compare.png", full_page=not wide)
                page.evaluate(TAB, "reach")
        # 車の通れる道がない地点（道に結びつかないメッシュの中心。300 m 以内にノードがない）。徒歩も同じ上限
        far = [c for c in MESH if c[0] == rep["mesh_not_within_snap"]["list"][0]["code"]][0]
        page.evaluate("([lon, lat]) => KotoApp.setPoint({ lon, lat, preset: null })", [far[1], far[2]])
        page.wait_for_timeout(800)
        s = page.evaluate(READ)
        want = f"この近くに{TRV[mode]['roads']}のデータがありません"
        ok(f"{tag} {TRV[mode]['label']}：道がない地点（メッシュ {far[0]}）：「{want}」、タブと凡例ともう一方の手段の行なし",
           s["msg"] == want and s["tabs"] is None and s["legend"] is None and s["other"] is None, s["msg"])
        if wide:
            page.screenshot(path=SHOTS + f"{tag}-5-no-road-{mode}.png")
    if wide:
        ok(f"{tag} 操作の帯の高さは手段によらず同じ（{bar_h}）", len(set(round(v) for v in bar_h.values())) == 1, bar_h)

    # 手段を変えても、分数・地点・タブが保たれる（上分・15分・比較のタブ）
    page.click(f"#mode-{MODES[0]}")
    page.click("#subj-presets button:has-text('上分')")
    page.click("#subj-minute-btns button:has-text('15分')")
    page.evaluate(TAB, "compare")
    page.wait_for_timeout(600)
    check_mode_keep(page, tag, "上分・15分・比較のタブ")
    page.evaluate(TAB, "reach")
    page.click("#subj-minute-btns button:has-text('10分')")
    page.wait_for_timeout(600)
    check_mode_keep(page, tag, "上分・10分・届く施設のタブ")

    # データの注意（主観視点）。閉じた状態・開いた状態のスクリーンショット
    page.click("#subj-presets button:has-text('上分')")
    page.wait_for_timeout(700)
    check_notes_subjective(page, tag, wide)
    page.mouse.move(1, 1)
    page.screenshot(path=SHOTS + f"{tag}-6-notes-open.png", full_page=not wide)
    page.click("#city-notes > summary")
    page.wait_for_timeout(150)
    ok(f"{tag} 主観視点：データの注意をもう一度押すと閉じる", page.evaluate("document.getElementById('city-notes').open") is False)
    # 視点を変えても、俯瞰では一覧、主観では折りたたみ
    page.keyboard.press("1")
    page.wait_for_timeout(400)
    s = page.evaluate(READ)
    ok(f"{tag} 俯瞰視点に戻ると、データの注意は一覧で、折りたたみは出さない。手段の切り替えも出さない", s["notesList"] is not None and s["notesFold"] is None and s["modeBar"] is None, (s["notesList"], s["notesFold"]))
    page.keyboard.press("2")
    page.wait_for_timeout(400)

    # 地図のクリック：地点のラベルは、その地点を含む大字の名前（手段ごと）
    for mode in MODES:
        page.click(f"#mode-{mode}")
        page.click("#subj-minute-btns button:has-text('10分')")
        for fx, fy in ((0.45, 0.5), (0.62, 0.4)):
            page.keyboard.press("1")            # 俯瞰視点（町全体の表示）で地図をクリックすると、その地点の主観視点に移る
            page.wait_for_timeout(800)
            page.evaluate("window.scrollTo(0, 0)")
            box = page.locator("#map").bounding_box()
            page.mouse.click(box["x"] + box["width"] * fx, box["y"] + box["height"] * fy)
            page.wait_for_timeout(900)
            s = page.evaluate(READ)
            pt = s["point"]
            want = oaza_of(pt["lon"], pt["lat"]) or "選んだ地点"
            ok(f"{tag} {mode} 地図のクリック（{pt['lon']:.4f}, {pt['lat']:.4f}）：地点のラベルは、その地点を含む大字「{want}」、手段はそのまま", s["marker"] == want and pt["preset"] is None and s["mode"] == mode, s["marker"])
            if not s["msg"]:
                ref = page.evaluate(REF, [pt["lon"], pt["lat"], 10, None, mode])
                ref_o = page.evaluate(REF, [pt["lon"], pt["lat"], 10, None, other_mode(mode)])
                ok(f"{tag} {mode} 地図のクリック：見出しの数字 {s['num']}・もう一方の手段の数 {s['otherNum']} が KotoWalk の値（{ref.get('reach')}・{ref_o.get('reach')}）と一致",
                   s["num"] == str(ref.get("reach")) and s["otherNum"] == str(ref_o.get("reach")), (s["num"], s["otherNum"], ref.get("reach"), ref_o.get("reach")))
    page.click(f"#mode-{MODES[0]}")
    ok(f"{tag} 外部サーバーへの通信なし", all(u.startswith(BASE) for u in reqs), [u for u in reqs if not u.startswith(BASE)])
    ok(f"{tag} コンソールにエラーが出ない", not [i for i in issues if i[0] == tag], [i for i in issues if i[0] == tag])
    b.close()


def check_switch(p):
    """自治体の切り替え：江東区 ↔ 神山町、URL、読み込み直し後の状態、自治体が1つのときは文字のまま、狭い画面でも見出しの中で選べる"""
    for w, h, tag in ((1600, 900, "sw-pc"), (390, 844, "sw-sp")):
        b, page, reqs = open_page(p, w, h, tag, url=BASE)
        e = page.evaluate(HEADER)
        ok(f"{tag} ?city なし：既定の江東区（見出し「{e['shown']}」、選んでいるのは koto）", e["shown"] == "江東区の公共施設　俯瞰と主観" and e["value"] == "koto", e["shown"])
        # 江東区で状態を変えてから、神山町を選ぶ
        page.keyboard.press("2")
        page.click("#subj-presets button:has-text('東雲一丁目')")
        page.wait_for_timeout(600)
        sel = page.locator("#city-select")
        ok(f"{tag} 江東区：ドロップダウンは見出しの中で、押せる（見えている）", sel.is_visible() and sel.is_enabled())
        with page.expect_navigation(wait_until="networkidle"):
            page.select_option("#city-select", "kamiyama")
        page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=60000)
        st = page.evaluate("() => ({ search: location.search, path: location.pathname, view: KotoApp.state.view, point: KotoApp.state.point, minutes: KotoApp.state.minutes, cats: [...KotoApp.state.cats], tab: KotoApp.state.panelTab, city: KotoApp.city.id, mode: KotoApp.state.mode })")
        ok(f"{tag} 神山町を選ぶと URL が ?city=kamiyama になって読み込み直し、状態は初期値（俯瞰、地点なし、{TR['defaultMinutes']}分、全大区分）",
           st["search"] == "?city=kamiyama" and st["path"] == "/" and st["city"] == "kamiyama" and st["view"] == "overview" and st["point"] is None and st["minutes"] == TR["defaultMinutes"]
           and sorted(st["cats"]) == sorted(CATS) and st["tab"] == "reach" and st["mode"] == MODES[0], st)
        e = page.evaluate(HEADER)
        ok(f"{tag} 神山町：見出し「{e['shown']}」、ドロップダウンは kamiyama", e["shown"] == "神山町の公共施設　俯瞰と主観" and e["value"] == "kamiyama", e)
        # 状態を変えて読み込み直す → 初期値
        page.keyboard.press("2")
        page.click("#subj-presets button:has-text('上分')")
        page.click("#subj-minute-btns button:has-text('15分')")
        page.click("#mode-walk")
        set_cats(page, ["医療"])
        page.evaluate("KotoApp.setState({ panelTab: 'compare' })")
        page.reload(wait_until="networkidle")
        page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=60000)
        st = page.evaluate("() => ({ search: location.search, view: KotoApp.state.view, point: KotoApp.state.point, minutes: KotoApp.state.minutes, cats: [...KotoApp.state.cats], tab: KotoApp.state.panelTab, sel: document.getElementById('city-select').value, mode: KotoApp.state.mode })")
        ok(f"{tag} 神山町で状態（徒歩・上分・15分・医療・比較のタブ）を変えて読み込み直すと、神山町のまま初期値（車）に戻る", st["search"] == "?city=kamiyama" and st["sel"] == "kamiyama" and st["view"] == "overview" and st["point"] is None
           and st["minutes"] == TR["defaultMinutes"] and sorted(st["cats"]) == sorted(CATS) and st["tab"] == "reach" and st["mode"] == MODES[0], st)
        # 江東区に戻す
        with page.expect_navigation(wait_until="networkidle"):
            page.select_option("#city-select", "koto")
        page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=60000)
        st = page.evaluate("() => ({ search: location.search, city: KotoApp.city.id, view: KotoApp.state.view, point: KotoApp.state.point, sel: document.getElementById('city-select').value, blocksBtn: !document.getElementById('btn-blocks').hidden, blockSel: !!document.getElementById('subj-block'), minutes: KotoApp.state.minutes })")
        ok(f"{tag} 江東区を選ぶと URL が ?city=koto になり、江東区の初期状態（町丁目の比較のボタンと町丁目のドロップダウンがある）",
           st["search"] == "?city=koto" and st["city"] == "koto" and st["sel"] == "koto" and st["view"] == "overview" and st["point"] is None and st["blocksBtn"] and st["blockSel"] and st["minutes"] == 10, st)
        # 戻る
        page.go_back(wait_until="networkidle")
        page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", timeout=60000)
        st = page.evaluate("() => [location.search, KotoApp.city.id, document.getElementById('city-select').value]")
        ok(f"{tag} ブラウザの「戻る」で神山町に戻り、ドロップダウンも神山町を示す", st == ["?city=kamiyama", "kamiyama", "kamiyama"], st)
        page.screenshot(path=SHOTS + f"{tag}-header.png", clip={"x": 0, "y": 0, "width": w, "height": 140 if w < 800 else 70})
        ok(f"{tag} コンソールにエラーが出ない（切り替え）", not [i for i in issues if i[0] == tag], [i for i in issues if i[0] == tag])
        b.close()
    # キーボード：Tab でドロップダウンに移り、矢印キーで選べる
    b, page, reqs = open_page(p, 1280, 720, "sw-kb")
    page.keyboard.press("Tab")
    ok("sw-kb Tab の最初はドロップダウン", page.evaluate("document.activeElement.id") == "city-select", page.evaluate("document.activeElement.id"))
    page.keyboard.press("2")
    ok("sw-kb ドロップダウンにフォーカスしているときの 2 キーは視点を変えない", page.evaluate("KotoApp.state.view") == "overview")
    b.close()
    # 自治体が1つだけ：文字のまま
    single = json.dumps({"default": "kamiyama", "cities": [{"id": "kamiyama", "name": "神山町"}]}, ensure_ascii=False)
    b, page, reqs = open_page(p, 1280, 720, "sw-single", url=BASE, routes={"**/cities.json": single})
    e = page.evaluate(HEADER)
    ok("sw-single 自治体が1つだけのときは、ドロップダウンにせず文字のまま（「神山町の公共施設　俯瞰と主観」）", not e["hasSelect"] and e["shown"] == "神山町の公共施設　俯瞰と主観", e)
    b.close()
    # 一覧にない id：既定（江東区）
    b, page, reqs = open_page(p, 1280, 720, "sw-unknown", url=BASE + "?city=nowhere")
    e = page.evaluate(HEADER)
    ok("sw-unknown ?city=nowhere は既定の江東区", e["value"] == "koto" and e["shown"].startswith("江東区"), e["shown"])
    b.close()


def measure(p):
    """1600×900：読み込みから操作できるまで、町全体との比較の計算、手段・地点・分数を変えてから描き終わるまで、手段を初めて切り替えたとき"""
    b = p.chromium.launch(channel="chrome", headless=True)
    # (a) 手段を初めて切り替えたとき：地点を選ぶ前（もう一方の手段の数をまだ数えていない）に、主観視点で「徒歩」を押す
    page = b.new_page(viewport={"width": 1600, "height": 900})
    page.on("pageerror", lambda e: issues.append(("measure", "pageerror", str(e))))
    page.goto(URL, wait_until="load")
    page.wait_for_function("window.KotoApp && document.querySelectorAll('#layer-facilities circle').length > 0 && document.getElementById('map-status').textContent === ''", polling=10)
    t_ready = page.evaluate("performance.now()")
    page.wait_for_function("KotoApp.walk.graph !== null", polling=10)
    t_graph = page.evaluate("performance.now()")
    page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", polling=10, timeout=60000)
    t_grid = page.evaluate("performance.now()")
    st0 = page.evaluate("KotoApp.travelStats()")
    timings["読み込み開始から地図と俯瞰の操作ができるまで（ms）"] = round(t_ready)
    timings["読み込み開始から主観視点の計算ができるまで（道を読み込んだあと。ms）"] = round(t_graph)
    timings["読み込み開始から町全体との比較が出るまで（ms）"] = round(t_grid)
    timings["車：グラフと施設の結びつけ（ms）"] = round(st0["car"]["graphMs"], 1)
    timings["車：町全体との比較の計算（gridReach、452 メッシュ。ms）"] = round(st0["car"]["gridMs"], 1)
    ok("起動時は車のグラフだけを作る（徒歩のグラフは最初に使ったときに作る）", st0["car"]["graph"] and not st0["walk"]["graph"] and st0["walk"]["gridStatus"] == "idle", st0)
    page.keyboard.press("2")
    page.wait_for_timeout(300)
    first = page.evaluate("""async () => {
      const A = KotoApp;
      await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
      const t0 = performance.now();
      document.getElementById('mode-walk').click();
      await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
      const tDrawn = performance.now() - t0;
      const wait = document.getElementById('compare-wait');
      while (A.walk.gridStatus !== 'ready') await new Promise((r) => setTimeout(r, 5));
      await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)));
      return { drawn: tDrawn, ready: performance.now() - t0, stats: A.travelStats() };
    }""")
    timings["手段を初めて切り替えたとき：押してから描き終わるまで（徒歩のグラフを作る時間を含む。ms）"] = round(first["drawn"], 1)
    timings["手段を初めて切り替えたとき：押してから町全体との比較が出るまで（ms）"] = round(first["ready"], 1)
    timings["徒歩：グラフと施設の結びつけ（ms）"] = round(first["stats"]["walk"]["graphMs"], 1)
    timings["徒歩：町全体との比較の計算（gridReach。ms）"] = round(first["stats"]["walk"]["gridMs"], 1)
    ok(f"時間：手段を初めて切り替えてから描き終わるまで 300 ms 以内（{first['drawn']:.1f} ms。町全体との比較が出るまで {first['ready']:.1f} ms）", first["drawn"] <= 300, first)
    page.close()

    # (b) 車のまま、最初に地点を選んだとき（もう一方の手段の数のために、徒歩のグラフを作る）
    page = b.new_page(viewport={"width": 1600, "height": 900})
    page.on("pageerror", lambda e: issues.append(("measure", "pageerror", str(e))))
    page.goto(URL, wait_until="load")
    page.wait_for_function("window.KotoApp && KotoApp.walk.gridStatus === 'ready'", polling=10, timeout=60000)
    page.keyboard.press("2")
    page.wait_for_timeout(300)
    pr = PRESETS[0]
    r0 = page.evaluate(TIME_CHANGE, [pr["lon"], pr["lat"], pr["name"], 10, None])
    st = page.evaluate("KotoApp.travelStats()")
    timings["車で最初に地点を選んでから描き終わるまで（もう一方の手段の数のため、徒歩のグラフを作る時間を含む。ms）"] = round(r0["ms"], 1)
    ok(f"時間：最初に地点を選んでから描き終わるまで 300 ms 以内（{r0['ms']:.1f} ms。徒歩のグラフ {st['walk']['graphMs']:.1f} ms）。徒歩の比較の計算はまだしない",
       r0["ms"] <= 300 and st["walk"]["graph"] and st["walk"]["gridStatus"] == "idle", (r0, st))
    # 初めて徒歩に切り替える（グラフは作ってあるので、比較の計算だけ）
    r1 = page.evaluate(TIME_CHANGE, [0, 0, None, None, "walk"])
    page.wait_for_function("KotoApp.walk.gridStatus === 'ready'", polling=10, timeout=60000)
    timings["地点を選んだあとで初めて徒歩に切り替えてから描き終わるまで（ms）"] = round(r1["ms"], 1)
    page.evaluate(TIME_CHANGE, [0, 0, None, None, "car"])
    res = []
    for rnd in range(2):
        for mode in MODES:
            page.evaluate(TIME_CHANGE, [0, 0, None, None, mode])
            for pr in PRESETS:
                for m in TRV[mode]["minutes"]:
                    r = page.evaluate(TIME_CHANGE, [pr["lon"], pr["lat"], pr["name"], m, None])
                    res.append(("地点・分数", mode, pr["name"], m, round(r["ms"], 1), int(r["segs"])))
                    # 同じ地点・分数で手段を変える（往復）
                    for mm in (other_mode(mode), mode):
                        r = page.evaluate(TIME_CHANGE, [0, 0, None, None, mm])
                        res.append(("手段", mm, pr["name"], m, round(r["ms"], 1), int(r["segs"])))
    worst = max(res, key=lambda x: x[4])
    timings["手段・地点・分数を変えてから描き終わるまで（%d 回の最大。ms）" % len(res)] = worst
    timings["同 中央値（ms）"] = sorted(x[4] for x in res)[len(res) // 2]
    timings["同 手段の切り替えだけの最大（ms）"] = max(x[4] for x in res if x[0] == "手段")
    timings["車で届く道の線分の数（最大）"] = max(x[5] for x in res if x[1] == "car")
    timings["歩いて届く道の線分の数（最大）"] = max(x[5] for x in res if x[1] == "walk")
    ok(f"時間：手段・地点・分数を変えてから描き終わるまで 300 ms 以内（最大 {worst[4]} ms：{worst[0]} {worst[1]}・{worst[2]}・{worst[3]}分、線分 {worst[5]}）", worst[4] <= 300, res)
    b.close()


with sync_playwright() as p:
    rep, res = python_expect()
    for mode in MODES:
        check_python_consistency(mode, res[mode])
    ok("python：道につながらない人口は車と徒歩で同じ", res["car"]["unlinked"] == res["walk"]["unlinked"], (res["car"]["unlinked"], res["walk"]["unlinked"]))
    measure(p)
    check_switch(p)
    run(p, 1600, 900, "pc", rep, res)
    run(p, 1280, 720, "md", rep, res)
    run(p, 390, 844, "sp", rep, res)

print("TIMINGS:", json.dumps(timings, ensure_ascii=False))
print("CONSOLE/NETWORK ISSUES:", json.dumps(issues, ensure_ascii=False))
ok("コンソールのエラー・警告、通信の失敗がない", not issues, issues)
fails = [c for c in checks if not c[1]]
print("checks:", len(checks), "fail:", len(fails))
for f in fails:
    print("  FAIL:", f[0], str(f[2])[:400])
sys.exit(1 if fails else 0)
