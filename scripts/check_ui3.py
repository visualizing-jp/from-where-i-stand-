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

年代別の比較（人口基準のとき、全年齢・15歳未満・15〜64歳・65歳以上・75歳以上）：年代の重みは、ページ内で
KotoWalk.weightsFor(grid, gridReach.ok, 各町丁目の age の値) → countReach → shareBelow を仕様どおりに呼んで求めた値（REF の ageShares）と、
画面の文・図の面の合計（濃い色 = 少ない、中間の色 = 同じ数）が一致することを確かめる（東雲一丁目・10分の全大区分と「子育て」だけ、有明一丁目・5分の 0 件）。
面積基準では年代のボタンが見えないこと（行の高さは保つ）、人口基準に戻すと年代が保たれることも確かめる。

画面仕様の改め（レビューの指摘への対応）の確認：
  - 大区分のボタンにカーソルを重ねる・キーボードでフォーカスすると、小区分と件数が出る（件数はボタンと同じ範囲。facilities.json と REF の bySub から別に数えた値と一致）。
  - 年代のボタンの文字は「全年齢」「15歳未満」「15〜64歳」「65歳以上」「うち75歳以上」。
  - 図の下の注記は、人口・全年齢／人口・年代選択／面積ごとに仕様の文言で、常に1行（1600×900）。切り替えても行数と位置が変わらない。
  - 縦軸の名前は、基準や年代にかかわらず、図の左上に横書きの1行（縦書きの軸名なし。図の描画域や目盛りと重ならない）。
  - 1600×900 で、基準と年代を切り替えても、絞り込みの見出しの上端・図の大きさ・注記の位置が変わらない。
  - 1600×900 で、9地点 × 5・10・15分 × 年代（全年齢・15歳未満・うち75歳以上）= 81 通りで、パネルがスクロールせず、届く施設が 2 件以上なら一覧の枠の中に 2 件以上が全体で見える。
  - 届く施設の一覧は幅 800px 以上で1件1行（「…」で省略、カーソルを重ねると全体）。390px 幅では折り返して全体が読める。
  - 操作の帯の「80 m を1分として計算（年代によらず同じ）」が、帯からはみ出さない。
  - 上段（check_top。「画面の構成」の1と「町丁目の比較」の「切り替えと状態」）：視点の切り替えは「俯瞰視点」「主観視点」の2択で、「町丁目の比較」（#btn-blocks）はその外、
    上段の右端に小さく置く（切り替えより一段小さく、枠線だけ、文字 16px）。幅 800px 以上は切り替えと同じ行の右端、幅 800px 未満（799px で確認）は切り替えの次の行（問いの行の前）。
    上段は1行（390px は崩れのない折り返し）。表示中の視点のボタンだけ aria-pressed="true"。キー 1・2・3。右端のボタンと 3 キーはもう一度押すと入る前の視点（俯瞰・主観）に戻る。
自治体が2つ（江東区・神山町。site/cities.json）になったので、上段の見出しの自治体名はドロップダウン（#city-select）。check_top で、江東区を選んだ状態で
「江東区の公共施設　俯瞰と主観」と読めること、文字が見出しのままで見出しの行の中にあることを確かめる（上段が1行のままであることは、もとからの確かめのとおり）。
神山町の画面は scripts/check_kamiyama.py で確かめる。
パネルの整理（notes/ui-spec.md「パネルの整理（主観視点と町丁目の比較）」）：主観視点のパネルは、見出しの数字と円との比較の文、タブ（「届く施設」「区内全体との比較」）、選んでいるタブの中身の3つだけ。
このスクリプトの既存の確認は、タブの中身ごとに次の前提で書き直してある。
  - 区内全体との比較（基準・年代・文・図・注記）の確認は「区内全体との比較」のタブ、絞り込みのボタンと届く施設の一覧の確認は「届く施設」のタブを選んでから行う。
    open_page() が page.click／hover／focus／select_option／evaluate を包み、押す・読む要素に応じてタブを切り替える（state.panelTab を JS で変える。画面の操作そのものは check_panel の確認で実際にクリックする）。
    READ（画面の状態の読み取り）は、両方のタブを読んで合わせる（読み終えたら元のタブに戻し、フォーカスも戻す）。
  - 地図の記号の凡例は、パネルではなく地図の左下（#subj-legend）。
  - 1600×900 と 1280×720 で、パネルが縦スクロールなしに収まることは、タブごとに確かめる（FIT をタブごとに読む）。
check_panel() が「パネルの整理」の各文の確認（タブの role・aria-selected・矢印キー、状態の保持、「対象：…」の行、凡例の位置、余白 20px 以上、スクロールなしに収まること、一覧が見える行数）を行い、
notes/shots8/ にスクリーンショット（主観視点の2つのタブ、地点が未選択、町丁目の比較、俯瞰視点）を保存する。
スクリーンショットは notes/shots6/（既存の確認）と notes/shots8/（パネルの整理）に保存する。
check_no_mode()：「手段の切り替え」「データの注意」（notes/ui-spec.md の末尾）は、江東区（city.json に travels・notes がない）では出さないこと
（手段の切り替え・もう一方の手段の行・データの注意の一覧と折りたたみ・大区分の名前の欄の幅。俯瞰視点・主観視点・町丁目の比較で）。
"""
import json
import math
import os
import re
import sys
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/"
BASE = "http://127.0.0.1:8765/"
SHOTS = ROOT + "notes/shots6/"
SHOTS8 = ROOT + "notes/shots8/"
os.makedirs(SHOTS, exist_ok=True)
os.makedirs(SHOTS8, exist_ok=True)
issues = []
checks = []

# 施設データ（site/data/koto/facilities.json）に由来する期待値。データを作り直したら、ここを直す
# （防災倉庫3件の座標を直して 613 → 616。教育は 150 件のまま）。下の整合の確認で、ファイルの中身と一致することを確かめる
N_FAC = 616
N_EDU = 150
N_FAC_WITHOUT_EDU = N_FAC - N_EDU   # 466
# 自治体の一覧（site/cities.json）。見出しのドロップダウンの選択肢
with open(ROOT + "site/cities.json", encoding="utf-8") as _fp:
    CITY_OPTS = [[c["id"], c["name"]] for c in json.load(_fp)["cities"]]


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
    view: KotoApp.state.view, minutes: KotoApp.state.minutes, basis: KotoApp.state.basis, age: KotoApp.state.age,
    point: KotoApp.state.point,
    ageVisible: vis('#compare-age') && getComputedStyle(q('#compare-age')).visibility !== 'hidden',
    ageFocusable: [...document.querySelectorAll('#compare-age button')].filter((b) => getComputedStyle(b).visibility !== 'hidden').length,
    ageLabels: [...document.querySelectorAll('#compare-age button')].map((b) => b.textContent.trim()),
    agePressed: [...document.querySelectorAll('#compare-age button[aria-pressed="true"]')].map((b) => b.dataset.age),
    ageRows: new Set([...document.querySelectorAll('#compare-age button')].map((b) => Math.round(b.getBoundingClientRect().top))).size,
    note: vis('#compare-note') && q('#compare-note .is-on') ? txt('#compare-note .is-on') : null,
    noteOn: [...document.querySelectorAll('#compare-note .note-text.is-on')].length,
    noteShown: [...document.querySelectorAll('#compare-note .note-text')].filter((t) => getComputedStyle(t).visibility !== 'hidden').map((t) => t.textContent),
    noteAriaHidden: [...document.querySelectorAll('#compare-note .note-text')].filter((t) => t.getAttribute('aria-hidden') === 'true').length,
    lead: vis('#headline-lead') ? txt('#headline-lead') : null,
    num: vis('#headline-figure') ? txt('#headline-num') : null,
    sub: txt('#headline-sub'),
    msg: vis('#headline-msg') ? txt('#headline-msg') : null,
    circle: vis('#sec-circle') ? txt('#sec-circle .circle-line') : null,
    legend: vis('#subj-legend') ? [...document.querySelectorAll('#subj-legend .legend-item')].map((e) => e.textContent.trim()) : null,
    tabsVisible: vis('#panel-tabs'), panelTab: KotoApp.state.panelTab,
    circleVisible: vis('#sec-circle'), compareVisible: vis('#subj-compare'), listVisible: vis('#subj-list'),
    compareWait: vis('#compare-wait') ? txt('#compare-wait') : null,
    compareEmpty: vis('#compare-empty') ? txt('#compare-empty') : null,
    sentence: vis('#compare-body') ? txt('#compare-sentence') : null,
    chart: vis('#compare-chart svg'),
    listItems: vis('#subj-list') ? n('#subj-list .reach-list li') : 0, listHead: vis('#subj-list') ? txt('#subj-list h2') : null,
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
    const [walk, fac, blocks] = await Promise.all(['data/koto/walk.json', 'data/koto/facilities.json', 'data/koto/blocks.geojson']
      .map((u) => fetch(u).then((r) => r.json())));
    const g = KotoWalk.createGraph(walk);
    const snap = KotoWalk.snapFacilities(g, fac);
    const grid = KotoWalk.buildGrid(blocks, 100);
    const t0 = performance.now();
    const gr = KotoWalk.gridReach(g, snap, grid, 1200);
    window.__ref = { g, snap, fac, gr, grid, blocks, gridMs: performance.now() - t0 };
  }
  const { g, snap, fac, gr, grid, blocks } = window.__ref;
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
  const byCat = {}, bySub = {};
  fm.forEach((m, i) => { if (isFinite(m)) {
    byCat[fac[i].cat] = (byCat[fac[i].cat] || 0) + 1;
    const o = bySub[fac[i].cat] || (bySub[fac[i].cat] = {});
    o[fac[i].sub] = (o[fac[i].sub] || 0) + 1;
  } });
  const counts = KotoWalk.countReach(gr, mask, maxM);
  const pop = KotoWalk.shareBelow(counts, gr.weight, reach);
  const area = KotoWalk.shareBelow(counts, gr.ok, reach);
  // 年代別（人口基準）：weightsFor(grid, gridReach.ok, 各町丁目の age の値。features と同じ順) → shareBelow
  const ageShares = { all: { below: pop.below, equal: pop.equal } };
  for (const k of ['u15', 'a15_64', 'a65', 'a75']) {
    const w = KotoWalk.weightsFor(grid, gr.ok, blocks.features.map((f) => f.properties.age[k]));
    const sh = KotoWalk.shareBelow(counts, w, reach);
    ageShares[k] = { below: sh.below, equal: sh.equal };
  }
  return { noRoad: false, reach, inCircle, byCat, bySub, belowPop: pop.below, equalPop: pop.equal,
           belowArea: area.below, equalArea: area.equal, ageShares, candidates: loc.nodes.length, gridMs: window.__ref.gridMs };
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
  const add = (name, e) => { if (e && !e.closest('[hidden]')) items[name] = R(e); };
  add('headline-figure', q('#headline-figure'));
  add('sec-circle', q('#sec-circle'));
  add('sec-headline', q('#sec-headline'));
  add('panel-tabs', q('#panel-tabs'));
  add('compare-target', q('#compare-target'));
  add('subj-compare', q('#subj-compare'));
  add('compare-basis', q('#compare-basis'));
  add('compare-age', q('#compare-age'));
  add('compare-sentence', q('#compare-sentence'));
  add('compare-svg', q('#compare-chart svg'));
  add('compare-note', q('#compare-note'));
  const texts = [...document.querySelectorAll('#compare-chart svg text')].map((t) => R(t).bottom);
  items['compare-svg-text-max-bottom'] = { bottom: Math.max(...texts), top: 0 };
  add('sec-filter', q('#sec-filter'));
  add('filter-h', q('#filter-h'));
  const chips = [...document.querySelectorAll('#filter-list button.cat')];
  add('last-chip', chips[chips.length - 1]);
  const rows = new Set(chips.map((c) => Math.round(c.getBoundingClientRect().top)));
  const list = q('#subj-list');
  // 届く施設の一覧：枠の中に、全体が見えている行の数
  const ul = q('.reach-list');
  let liVisible = 0;
  if (ul) { const u = ul.getBoundingClientRect(); for (const li of ul.querySelectorAll('li')) { const r = li.getBoundingClientRect(); if (r.top >= u.top - 0.5 && r.bottom <= u.bottom + 0.5 && r.bottom <= visibleBottom + 0.5) liVisible++; } }
  return { visibleTop, visibleBottom, items, chipRows: rows.size, scrollTop: panel.scrollTop, liVisible,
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
    // 届く施設の一覧の名前は、幅 800px 以上では収まらないと「…」で省略する（仕様どおり）ので、text-overflow: ellipsis のものは数えない
    if (ov !== 'visible' && e.scrollWidth > e.clientWidth + 1 && !/UL|SVG/i.test(tag) && getComputedStyle(e).textOverflow !== 'ellipsis') bad.push(['clipped', e.className || tag, e.scrollWidth, e.clientWidth]);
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
    sentence: fs('#compare-sentence'), circle: fs('#sec-circle .circle-line'), legend: fs('#subj-legend .bl-text'),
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


# 縦軸の名前（図の左上の横書き1行）：位置、向き、描画域・目盛り・「ここ」のラベルとの重なり
AXIS = """() => {
  const svg = document.querySelector('#compare-chart svg');
  if (!svg) return null;
  const R = (e) => e.getBoundingClientRect();
  const sr = R(svg);
  const all = [...svg.querySelectorAll('.ax-title')];
  const rot = all.filter((e) => /rotate/.test(e.getAttribute('transform') || ''));
  const t = svg.querySelector('.ax-title-y');
  if (!t) return { none: true, nTitles: all.length, rotated: rot.length };
  const tr = R(t);
  const others = [...svg.querySelectorAll('.ax-grid line, .ax-y text, path[class^="area-"], .ax-base, .ax-tick line, .ax-x text, .here-line, .here-label, .ax-title:not(.ax-title-y)')];
  const hits = others.filter((e) => { const r = R(e); return tr.left < r.right - 0.5 && r.left < tr.right - 0.5 && tr.top < r.bottom - 0.5 && r.top < tr.bottom - 0.5; })
    .map((e) => (e.getAttribute('class') || e.tagName) + ':' + (e.textContent || '').slice(0, 8));
  const gridTop = Math.min(...[...svg.querySelectorAll('.ax-grid line')].map((e) => R(e).top));
  const areaTop = Math.min(...[...svg.querySelectorAll('path[class^="area-"]')].map((e) => R(e).top));
  return { text: t.textContent, transform: t.getAttribute('transform'), wm: getComputedStyle(t).writingMode, fs: parseFloat(getComputedStyle(t).fontSize),
    w: tr.width, h: tr.height, inSvg: tr.left >= sr.left - 0.5 && tr.top >= sr.top - 0.5 && tr.right <= sr.right + 0.5 && tr.bottom <= sr.bottom + 0.5,
    aboveGrid: tr.bottom <= gridTop + 0.5, aboveArea: tr.bottom <= areaTop + 0.5, left: tr.left - sr.left, top: tr.top - sr.top,
    hits, nTitles: all.length, rotated: rot.length, svgH: sr.height };
}"""

# 図の下の注記：いま出している1つの文の行数・位置
NOTELAY = """() => {
  const n = document.getElementById('compare-note');
  const on = n.querySelector('.note-text.is-on');
  if (!on) return null;
  const c = document.querySelector('#compare-chart svg').getBoundingClientRect(), pr = document.getElementById('panel').getBoundingClientRect();
  const rng = document.createRange(); rng.selectNodeContents(on);
  const rects = [...rng.getClientRects()];
  const r = n.getBoundingClientRect();
  return { text: on.textContent, lines: new Set(rects.map((x) => Math.round(x.top))).size, fs: parseFloat(getComputedStyle(on).fontSize),
           top: r.top, h: r.height, below: r.top >= c.bottom - 0.5, gap: r.top - c.bottom,
           inside: rects.every((x) => x.left >= pr.left - 0.5 && x.right <= pr.right + 0.5), lh: parseFloat(getComputedStyle(on).lineHeight) };
}"""

# 基準や年代を切り替えても動かないはずの要素の位置と大きさ
STABLE = """() => {
  const q = (s) => document.querySelector(s), R = (s) => q(s).getBoundingClientRect();
  const sv = R('#compare-chart svg');
  return { filterTop: R('#compare-target').top, chartTop: sv.top, chartW: sv.width, chartH: sv.height,
           noteTop: R('#compare-note').top, noteH: R('#compare-note').height, sentTop: R('#compare-sentence').top, sentH: R('#compare-sentence').height,
           ageTop: R('#compare-age').top, ageH: R('#compare-age').height, compareH: R('#subj-compare').height,
           listTop: null };
}"""

# 届く施設の一覧：1件1行（幅 800px 以上）／折り返し（幅 800px 未満）
LISTCHK = """() => {
  const ul = document.querySelector('.reach-list');
  if (!ul) return null;
  const lis = [...ul.querySelectorAll('li')];
  const names = lis.map((li) => li.querySelector('.rl-name'));
  const cs = getComputedStyle(names[0]);
  const hs = lis.map((li) => li.getBoundingClientRect().height);
  const trunc = names.map((n, i) => (n.scrollWidth > n.clientWidth + 1 ? i : -1)).filter((i) => i >= 0);
  return { n: lis.length, ws: cs.whiteSpace, to: cs.textOverflow, ov: cs.overflowX, maxLiH: Math.max(...hs), minLiH: Math.min(...hs),
           lh: parseFloat(getComputedStyle(lis[0]).lineHeight), truncated: trunc, firstText: names[0].textContent, firstTrunc: trunc.includes(0),
           texts: names.map((n) => n.textContent) };
}"""

# ヒント（#pop）：種類、中身、位置
POP = """() => {
  const p = document.getElementById('pop');
  if (p.hidden || getComputedStyle(p).display === 'none') return { vis: false };
  const r = p.getBoundingClientRect();
  const head = p.querySelector('.pop-head');
  const owner = document.querySelector('[aria-describedby="pop"]');
  const or = owner ? owner.getBoundingClientRect() : null;
  return { vis: true, role: p.getAttribute('role'), kind: p.className, text: p.textContent,
    cat: head ? head.querySelector('strong').textContent : null, total: head ? head.querySelector('.pop-total').textContent : null,
    rows: [...p.querySelectorAll('.pop-rows li')].map((li) => [li.querySelector('.pop-sub').textContent, li.querySelector('.pop-n').textContent, li.textContent]),
    none: p.querySelector('.pop-none') ? p.querySelector('.pop-none').textContent : null,
    scope: p.querySelector('.pop-scope') ? p.querySelector('.pop-scope').textContent : null,
    rect: { l: r.left, t: r.top, r: r.right, b: r.bottom },
    fs: Math.min(parseFloat(getComputedStyle(p).fontSize), ...[...p.querySelectorAll('*')].map((e) => parseFloat(getComputedStyle(e).fontSize))),
    vw: document.documentElement.clientWidth, vh: document.documentElement.clientHeight,
    panelLeft: document.getElementById('panel').getBoundingClientRect().left,
    owner: owner ? (owner.dataset.cat || owner.className) : null, ownerRect: or ? { l: or.left, t: or.top, r: or.right, b: or.bottom } : null,
    stacked: getComputedStyle(p).position === 'fixed' };
}"""

# 操作の帯：「80 m を1分として計算（年代によらず同じ）」と、帯からのはみ出し
BARCHK = """() => {
  const bar = document.getElementById('subj-bar'), b = bar.getBoundingClientRect(), vw = document.documentElement.clientWidth;
  const hints = [...bar.querySelectorAll('.bar-hint')];
  const hint = hints[hints.length - 1];
  const out = [...bar.querySelectorAll('*')].filter((e) => { const r = e.getBoundingClientRect(); return r.width > 0 && (r.left < b.left - 0.5 || r.right > b.right + 0.5 || r.top < b.top - 0.5 || r.bottom > b.bottom + 0.5); })
    .map((e) => e.className || e.tagName);
  const hr = hint.getBoundingClientRect();
  return { text: hint.textContent, out, sw: bar.scrollWidth, cw: bar.clientWidth, right: b.right, vw, hintRight: hr.right, hintLeft: hr.left, h: b.height,
           fs: parseFloat(getComputedStyle(hint).fontSize), hidden: bar.hidden };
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


# 年代（キー、ボタンの文字、文の主語・図の縦軸の名前）。仕様（notes/ui-spec.md）の言い回しをここに書き直したもの
AGES = [("all", "全年齢", "区民"), ("u15", "15歳未満", "15歳未満の区民"), ("a15_64", "15〜64歳", "15〜64歳の区民"),
        ("a65", "65歳以上", "65歳以上の区民"), ("a75", "うち75歳以上", "75歳以上の区民")]    # 75歳以上のボタンは「うち」つき（文の主語・縦軸の名前は「75歳以上の区民」）
AGE_WHO = {k: who for k, _, who in AGES}
# 図の下の注記（常に1行）。仕様（notes/ui-spec.md）の文言
NOTE_POP_ALL = "令和2年国勢調査の人口。町丁目内は均等とみなした推計"
NOTE_POP_AGE = "令和2年国勢調査（年齢不詳を除く）。町丁目内は均等とみなした推計"
NOTE_AREA = "区内に 100 m 間隔で置いた地点。川や海の上を除く"
BAR_HINT = "80 m を1分として計算（年代によらず同じ）"


def expected_note(basis, age):
    if basis == "area":
        return NOTE_AREA
    return NOTE_POP_ALL if age == "all" else NOTE_POP_AGE


def expected_axis_title(basis, age):
    return ("地点" if basis == "area" else AGE_WHO[age]) + "の割合（%）"


def shares_of(r, basis, age="all"):
    """REF の結果から、基準（と年代）に応じた {below, equal} を取り出す"""
    if basis == "area":
        return {"below": r["belowArea"], "equal": r["equalArea"]}
    return r["ageShares"][age]


def expected_sentence(r, basis, age="all"):
    who = AGE_WHO[age] if basis == "pop" else "区内の地点"
    sh = shares_of(r, basis, age)
    b, e = sh["below"], sh["equal"]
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
    with open(ROOT + "site/data/koto/blocks.geojson", encoding="utf-8") as fp:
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

# 施設データ（大区分ごとの小区分と件数を、アプリとは別に数える）
with open(ROOT + "site/data/koto/facilities.json", encoding="utf-8") as _fp:
    FAC = json.load(_fp)
CAT_TOTAL = {}
for _f in FAC:
    CAT_TOTAL[_f["cat"]] = CAT_TOTAL.get(_f["cat"], 0) + 1
CATS_BY_COUNT = [c for c, _ in sorted(CAT_TOTAL.items(), key=lambda kv: -kv[1])]     # 13 の大区分（件数の多い順）


def subs_in_ward(cat):
    """俯瞰視点（区全体）の、大区分に含まれる小区分と件数（件数の多い順）"""
    by = {}
    for f in FAC:
        if f["cat"] == cat:
            by[f["sub"]] = by.get(f["sub"], 0) + 1
    return sorted(by.items(), key=lambda kv: -kv[1])


def subs_from_ref(r, cat):
    """主観視点（地点から届く施設）の、大区分に含まれる小区分と件数。REF の bySub（ページ内で KotoWalk を呼んで数えた値）から"""
    return sorted(r["bySub"].get(cat, {}).items(), key=lambda kv: -kv[1])


M_PER_DEG_LON = 111320 * math.cos(35.65 * math.pi / 180)    # notes/data-contract.md の式
M_PER_DEG_LAT = 110940


def hit(a, b):
    """外接矩形どうしが交差するか（辺が接するだけは交差としない）"""
    return a["l"] < b["r"] and b["l"] < a["r"] and a["t"] < b["b"] and b["t"] < a["b"]


def grow(r, d):
    return {"l": r["l"] - d, "t": r["t"] - d, "r": r["r"] + d, "b": r["b"] + d}


# ---------------------------------------------------------------- 共通の準備

# ---- パネルの整理：タブとの付き合い方（docstring を参照）
# 押す・読む要素が「区内全体との比較」のタブにあるか、「届く施設」のタブにあるか。セレクタや JS の文字列に含まれる印で決める
COMPARE_MARKS = ("#compare-", ".basis", "subj-compare", "compare-svg", ".compare-", "ax-title", "area-below")
REACH_MARKS = ("#cat-", "button.cat", "#filter-list", ".reach-list", "subj-list", "#filter-h", "#filter-note", "#sec-filter", "#subj-list")


def tab_for(text):
    """文字列が指すタブ（'compare' | 'reach'）。どちらでもない・両方のときは None"""
    c = any(m in text for m in COMPARE_MARKS)
    r = any(m in text for m in REACH_MARKS)
    return "compare" if c and not r else ("reach" if r and not c else None)


SET_TAB = """(n) => { const A = KotoApp; const t = document.getElementById('panel-tabs');
  if (A.state.view === 'subjective' && !t.hidden && A.state.panelTab !== n) { A.setState({panelTab: n}); return true; } return false; }"""

# 読み取りの印：どちらのタブにも属さない（両方のタブを読んで合わせる）
def install_tab_helpers(page):
    raw_eval = page.evaluate
    raw = {n: getattr(page, n) for n in ("click", "hover", "focus", "select_option")}

    def ensure(text):
        t = tab_for(text) if isinstance(text, str) else None
        if t:
            raw_eval(SET_TAB, t)

    def wrap(name):
        def f(sel, *a, **k):
            ensure(sel)
            return raw[name](sel, *a, **k)
        return f
    for n in raw:
        setattr(page, n, wrap(n))

    def read_both():
        s0 = raw_eval(READ)
        if s0["view"] != "subjective" or not s0["tabsVisible"]:
            return s0
        cur = s0["panelTab"]
        alt = "compare" if cur == "reach" else "reach"
        # 切り替えるとフォーカスしていた要素が一度隠れるので、戻したあとでフォーカスを戻す
        raw_eval("() => { window.__focusEl = document.activeElement; }")
        raw_eval("(n) => KotoApp.setState({panelTab: n})", alt)
        s1 = raw_eval(READ)
        raw_eval("(n) => KotoApp.setState({panelTab: n})", cur)
        raw_eval("() => { const e = window.__focusEl; window.__focusEl = null; if (e && e !== document.body && document.activeElement !== e && e.isConnected) e.focus({preventScroll: true}); }")
        for k, v in s1.items():
            if s0.get(k) in (None, False, 0, [], "") and v not in (None, False, 0, [], ""):
                s0[k] = v
        s0["panelTab"] = cur
        return s0

    def evaluate(js, arg=None):
        if js is READ:
            return read_both()
        if isinstance(js, str):
            ensure(js)
        return raw_eval(js) if arg is None else raw_eval(js, arg)
    page.evaluate = evaluate
    page.raw_evaluate = raw_eval


def use_tab(page, name):
    """タブを選ぶ（JS。実際のクリックは check_panel で確かめる）"""
    page.raw_evaluate(SET_TAB, name)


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
    install_tab_helpers(page)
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


# 手段の切り替えとデータの注意（notes/ui-spec.md「手段の切り替え」「データの注意」）：江東区（city.json に travels・notes がない）では出さない
NO_MODE = """() => {
  const q = (s) => document.querySelector(s), shown = (s) => { const e = q(s); return !!e && !e.hidden && e.offsetParent !== null; };
  return {
    mode: KotoApp.state.mode, modeShown: shown('#subj-mode'), modeBtns: document.querySelectorAll('#subj-mode-btns button, #mode-car, #mode-walk').length,
    other: shown('#headline-other'), otherText: q('#headline-other') ? q('#headline-other').textContent : null,
    notesList: shown('#city-notes-list'), notesFold: shown('#city-notes'), notesItems: document.querySelectorAll('#city-notes-list li, #city-notes li').length,
    caveat: document.querySelectorAll('#subj-travel-note .nb-caveat').length,
    label: q('#subj-travel-label').textContent, labelShown: q('#subj-travel-label').offsetParent !== null && !q('#subj-travel-label').hidden,
    catNameW: getComputedStyle(q('#filter-list')).getPropertyValue('--cat-name-w')
  };
}"""


def check_no_mode(page, tag, label, view):
    """江東区：手段の切り替え・もう一方の手段の行・データの注意（一覧と折りたたみ）を出さない。手段は徒歩だけ"""
    e = page.evaluate(NO_MODE)
    ok(f"{tag} {label}：手段の切り替え（#subj-mode）ともう一方の手段の行を出さない（手段は徒歩だけ、ボタンも作らない）",
       e["mode"] == "walk" and not e["modeShown"] and e["modeBtns"] == 0 and not e["other"] and e["otherText"] == "" and e["caveat"] == 0, e)
    ok(f"{tag} {label}：データの注意（俯瞰の一覧・主観の折りたたみ）を出さない（中身も作らない）", not e["notesList"] and not e["notesFold"] and e["notesItems"] == 0, e)
    ok(f"{tag} {label}：大区分の名前の欄の幅は変えない（--cat-name-w を設定しない）", e["catNameW"].strip() == "", e["catNameW"])
    if view in ("subjective", "blocks"):
        ok(f"{tag} {label}：操作の帯のラベル「徒歩」はそのまま出す", e["label"] == "徒歩" and e["labelShown"], e)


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
    src_html = re.search(r'<footer[^>]*id="source".*?</footer>', html, re.S)
    ok("出典に details を使っていない（折りたたまない）", bool(src_html) and "<details" not in src_html.group(0))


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
    page.evaluate("KotoApp.setState({panelTab: 'compare'})")      # 「区内全体を計算中」は「区内全体との比較」のタブの中に出る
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

    def fit_of(tab):
        """タブ（'reach' | 'compare'）を選んで、パネルの中の各要素の位置を読む"""
        use_tab(page, tab)
        return page.raw_evaluate(FIT)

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

    def check_chart(label, r, basis="pop", age="all"):
        c = page.evaluate(CHART)
        if not c:
            ok(f"{tag} {label}：図がある", False)
            return
        a = c["areas"]
        sh = shares_of(r, basis, age)
        below, equal = sh["below"], sh["equal"]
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

    def check_axis(label, basis, age):
        """縦軸の名前は、基準や年代にかかわらず、図の左上に横書きの1行（縦書きの軸名はない）。図の描画域・目盛り・「ここ」のラベルと重ならない"""
        a = page.evaluate(AXIS)
        want = expected_axis_title(basis, age)
        ok(f"{tag} {label}：縦軸の名前「{want}」が、図の左上に横書きの1行（縦書きの軸名はない）",
           bool(a) and not a.get("none") and a["text"] == want and a["transform"] is None and a["rotated"] == 0 and "vertical" not in a["wm"]
           and a["w"] > a["h"] and a["h"] < 30 and a["left"] <= 20 and a["top"] <= 30 and a["fs"] >= 15, a)
        ok(f"{tag} {label}：縦軸の名前は図の枠の中で、描画域の上端より上にあり、面・目盛り・「ここ」のラベル・横軸の名前と重ならない",
           bool(a) and not a.get("none") and a["inSvg"] and a["aboveGrid"] and a["aboveArea"] and not a["hits"], a)

    def check_note(label, basis, age):
        """図の下の注記：基準と年代ごとに決まった1行を常に出す（1600×900 では1行）。ほかの2つは見えない"""
        s = st()
        want = expected_note(basis, age)
        n = page.evaluate(NOTELAY)
        ok(f"{tag} {label}：図の下の注記は仕様どおり（{want}）、見えているのはこの1つだけ",
           s["note"] == want and s["noteOn"] == 1 and s["noteShown"] == [want] and s["noteAriaHidden"] == 2, (s["note"], s["noteShown"], s["noteAriaHidden"]))
        ok(f"{tag} {label}：注記は図のすぐ下、14px 以上、パネルの幅に収まる" + ("、1行" if w >= 1600 else ""),
           bool(n) and n["below"] and n["fs"] >= 14 and n["inside"] and n["gap"] < 12 and (w < 1600 or (n["lines"] == 1 and n["h"] < n["lh"] * 1.5)), n)

    def check_bar(label):
        """操作の帯：「80 m を1分として計算（年代によらず同じ）」。帯からも画面からもはみ出さない"""
        bb = page.evaluate(BARCHK)
        ok(f"{tag} {label}：操作の帯の文言は「{BAR_HINT}」（16px 以上）", bb["text"] == BAR_HINT and bb["fs"] >= 16, (bb["text"], bb["fs"]))
        ok(f"{tag} {label}：操作の帯から（横にも縦にも）はみ出さず、画面の幅に収まる（帯の右端 {bb['right']:.0f} / 画面 {bb['vw']}）",
           not bb["out"] and bb["sw"] <= bb["cw"] + 1 and bb["right"] <= bb["vw"] + 0.5 and bb["hintRight"] <= bb["vw"] + 0.5 and bb["hintLeft"] >= -0.5, bb)

    def chip_counts():
        return page.evaluate("""() => Object.fromEntries([...document.querySelectorAll('#filter-list button.cat')].map((c) => [c.dataset.cat, +c.querySelector('.count').textContent.replace(/,/g, '')]))""")

    def check_cat_tips(label, expect, scope, breakdown=False):
        """13 の大区分それぞれのボタンにカーソルを重ねると、小区分と件数が出る。件数の合計はボタンの件数と一致する。
        expect = {大区分: [(小区分, 件数), ...]}（アプリとは別に数えた値）、scope = 添え書き（区全体の件数 | 届く施設の内訳）"""
        chips = chip_counts()
        bad = []
        lines = []
        for cat in CATS_BY_COUNT:
            if mobile:      # ページ全体がスクロールする画面：先に見える位置へ動かして、スクロールのイベントが落ち着いてからカーソルを重ねる
                page.evaluate("(c) => document.querySelector(\"button.cat[data-cat='\" + c + \"']\").scrollIntoView({block: 'center'})", cat)
                settle(120)
            page.hover("button.cat[data-cat='%s']" % cat)
            settle(60)
            pp = page.evaluate(POP)
            want = expect.get(cat, [])
            if not pp["vis"]:
                bad.append((cat, "表示されない"))
                continue
            rows = [(r[0], int(r[1].replace(",", ""))) for r in pp["rows"]]
            total = sum(n for _, n in rows)
            counts_desc = all(rows[i][1] >= rows[i + 1][1] for i in range(len(rows) - 1))
            r = pp["rect"]
            inside = r["l"] >= -0.5 and r["t"] >= -0.5 and r["r"] <= pp["vw"] + 0.5 and r["b"] <= pp["vh"] + 0.5
            o = pp["ownerRect"]
            if mobile:
                no_cover = o is not None and (r["t"] >= o["b"] - 0.5 or r["b"] <= o["t"] + 0.5)
            else:
                no_cover = r["r"] <= pp["panelLeft"] + 0.5 and o is not None
            good = (pp["role"] == "tooltip" and pp["cat"] == cat and sorted(rows) == sorted(want) and counts_desc
                    and total == chips[cat] and pp["total"] == "%s 施設" % format(chips[cat], ",")
                    and all(r2[2] == "%s %s" % (r2[0], r2[1]) for r2 in pp["rows"]) and pp["scope"] == scope and pp["owner"] == cat
                    and (pp["none"] == "届く施設はありません" if (not want) else pp["none"] is None)
                    and inside and no_cover and pp["fs"] >= 14 and pp["stacked"])
            if not good:
                bad.append((cat, pp, want, chips[cat]))
            lines.append("%s %d：%s" % (cat, chips[cat], "、".join("%s %d" % (a, b) for a, b in rows) if rows else "（届く施設なし）"))
        ok(f"{tag} {label}：13 の大区分すべてで、カーソルを重ねると小区分と件数が出る（合計 = ボタンの件数、{scope}、画面内、ボタンに重ならない、14px 以上）", not bad and len(lines) == 13, bad[:2])
        if breakdown:
            for ln in lines:
                print(f"BREAKDOWN {tag} {label} {ln}")
        page.mouse.move(2, 2)
        settle(60)
        ok(f"{tag} {label}：ボタンから離れるとヒントが消える", not page.evaluate(POP)["vis"])

    def check_cat_keyboard(label, expect, scope):
        """キーボード（Tab）でフォーカスしたときも、小区分と件数が出る。Esc で消える。フォーカスが外れると消える"""
        page.focus("#cat-none")
        page.keyboard.press("Tab")
        settle(80)
        first = page.evaluate("document.activeElement.dataset.cat")
        pp = page.evaluate(POP)
        want = expect.get(first, [])
        rows = [(r[0], int(r[1].replace(",", ""))) for r in pp.get("rows", [])]
        ok(f"{tag} {label}：Tab で先頭の大区分（{first}）にフォーカスすると、小区分と件数が出る（aria-describedby でボタンに結びつく）",
           pp["vis"] and pp["cat"] == first and sorted(rows) == sorted(want) and pp["owner"] == first and pp["scope"] == scope, (pp, want))
        page.keyboard.press("Tab")
        settle(80)
        second = page.evaluate("document.activeElement.dataset.cat")
        pp2 = page.evaluate(POP)
        rows2 = [(r[0], int(r[1].replace(",", ""))) for r in pp2.get("rows", [])]
        ok(f"{tag} {label}：次の大区分（{second}）に Tab で移ると、ヒントもその大区分に変わる（前のものは消える）",
           second != first and pp2["vis"] and pp2["cat"] == second and sorted(rows2) == sorted(expect.get(second, [])) and pp2["owner"] == second and
           page.evaluate("document.querySelectorAll('[aria-describedby=pop]').length") == 1, (second, pp2))
        page.keyboard.press("Escape")
        settle(60)
        ok(f"{tag} {label}：Esc でヒントが消える（フォーカスは大区分のボタンのまま）", not page.evaluate(POP)["vis"] and page.evaluate("document.activeElement.dataset.cat") == second)
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("Tab")
        settle(80)
        ok(f"{tag} {label}：フォーカスし直すとまた出る", page.evaluate(POP)["vis"])
        page.evaluate("document.activeElement.blur()")
        settle(60)
        ok(f"{tag} {label}：フォーカスが外れるとヒントが消える", not page.evaluate(POP)["vis"])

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
    check_no_mode(page, tag, "俯瞰視点", "overview")
    head_ov = page.evaluate(HEAD)
    src = page.evaluate(SRC)
    shot("1-overview")

    # ---- 大区分のボタンにカーソルを重ねる・キーボードでフォーカスすると、小区分と件数が出る（俯瞰視点：区全体の件数）
    exp_ward = {c: subs_in_ward(c) for c in CATS_BY_COUNT}
    ok(f"{tag} 施設データ：「子育て」は「こども家庭支援センター 8」「こどもプラザ 1」の 9 施設だけ（facilities.json の sub）", exp_ward["子育て"] == [("こども家庭支援センター", 8), ("こどもプラザ", 1)], exp_ward["子育て"])
    if mobile:
        page.evaluate("document.querySelector(\"button.cat[data-cat='子育て']\").scrollIntoView({block: 'center'})")
        settle(150)
    page.hover("button.cat[data-cat='子育て']")
    settle(100)
    pp = page.evaluate(POP)
    ok(f"{tag} 俯瞰視点：「子育て」にカーソルを重ねると「こども家庭支援センター 8」「こどもプラザ 1」と、合計 9 施設、「区全体の件数」が出る",
       pp["vis"] and pp["cat"] == "子育て" and pp["total"] == "9 施設" and [r_[2] for r_ in pp["rows"]] == ["こども家庭支援センター 8", "こどもプラザ 1"] and pp["scope"] == "区全体の件数", pp)
    shot("20-cat-tip-kosodate-overview")
    page.mouse.move(2, 2)
    settle(60)
    check_cat_tips("俯瞰視点", exp_ward, "区全体の件数", breakdown=True)
    check_cat_keyboard("俯瞰視点", exp_ward, "区全体の件数")
    page.focus("#cat-none")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    settle(100)
    ok(f"{tag} 俯瞰視点：キーボードでフォーカスした大区分（{page.evaluate('document.activeElement.dataset.cat')}）のヒントが出ている", page.evaluate(POP)["vis"])
    shot("21-cat-tip-keyboard-overview")
    page.evaluate("document.activeElement.blur()")
    settle(60)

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
    ok(f"{tag} 地点が未選択：パネルは案内だけ（円・比較・一覧なし）、「地点」ボタンは使えない", s["msg"] == "地図をクリックするか、上の地点を選んでください" and s["num"] is None and not s["circleVisible"] and not s["compareVisible"] and not s["listVisible"] and not s["tabsVisible"] and s["legend"] is None and g["resetDisabled"] and g["resetText"] == "地点", (s["msg"], s["num"], s["tabsVisible"], s["legend"]))
    ok(f"{tag} 操作の帯：地点ボタン 9 つ、帯は地図の上（地図に重ならない）", g["bar"] and g["presets"] == 9 and g["barBottom"] <= g["mapTop"] + 0.5, (g["presets"], g["barBottom"], g["mapTop"]))
    shot("3-subjective-no-point")
    ok(f"{tag} 地点が未選択：はみ出しなし", not overflow()["bad"], overflow()["bad"])
    # 主観視点で地点が未選択のときは、ボタンの件数が区全体の件数なので、ヒントの小区分と件数も区全体（「区全体の件数」）
    ok(f"{tag} 地点が未選択：大区分の見出しの添え書きは「（区全体の件数）」", page.evaluate("document.getElementById('filter-note').textContent") == "（区全体の件数）")
    check_cat_tips("主観視点・地点が未選択", exp_ward, "区全体の件数")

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
    fit_r, fit_c = fit_of("reach"), fit_of("compare")
    use_tab(page, "reach")
    print(tag, "FIT（届く施設）:", json.dumps(fit_r, ensure_ascii=False))
    print(tag, "FIT（区内全体との比較）:", json.dumps(fit_c, ensure_ascii=False))
    shot("4-shinonome-10")
    page.screenshot(path=SHOTS + f"{tag}-4b-panel.png", clip=page.evaluate("(() => { const r = document.getElementById('panel').getBoundingClientRect(); return {x: r.left, y: Math.max(0, r.top), width: r.width, height: Math.min(r.height, window.innerHeight - Math.max(0, r.top))}; })()")) if not mobile else None

    ok(f"{tag} 見出しの数字：俯瞰と主観で、パネルの上端からの位置が同じ（上端 {head_ov['numTop']:.1f} / {head_sub['numTop']:.1f}、左 {head_ov['numLeft']:.1f} / {head_sub['numLeft']:.1f}）",
       abs(head_ov["numTop"] - head_sub["numTop"]) < 0.5 and abs(head_ov["numLeft"] - head_sub["numLeft"]) < 0.5 and abs(head_ov["figTop"] - head_sub["figTop"]) < 0.5, (head_ov, head_sub))
    ok(f"{tag} 見出しの数字：同じ大きさ（{head_ov['fontSize']}px）・同じ太さで、大きい", head_ov["fontSize"] == head_sub["fontSize"] and head_ov["fontWeight"] == head_sub["fontWeight"] and head_ov["fontSize"] >= 48 and abs(head_ov["height"] - head_sub["height"]) < 0.5, (head_ov, head_sub))

    if not mobile:
        # パネルの整理：タブごとに、中身の下端が、スクロールせずにパネルの表示範囲に入る（1600×900 と 1280×720）
        v1 = fit_r["visibleBottom"]
        names_r = ["headline-figure", "sec-circle", "panel-tabs", "sec-filter", "last-chip"]
        names_c = ["headline-figure", "sec-circle", "panel-tabs", "compare-target", "compare-basis", "compare-age", "subj-compare", "compare-sentence", "compare-svg", "compare-svg-text-max-bottom", "compare-note"]
        bad_r = {k: round(fit_r["items"][k]["bottom"], 1) for k in names_r if k in fit_r["items"] and not (fit_r["items"][k]["bottom"] <= v1 + 0.5)}
        bad_c = {k: round(fit_c["items"][k]["bottom"], 1) for k in names_c if k in fit_c["items"] and not (fit_c["items"][k]["bottom"] <= v1 + 0.5)}
        ok(f"{tag} 東雲一丁目・10分・「届く施設」：見出し・円との比較・タブ・絞り込み・一覧の枠の下端が、スクロールせずにパネルの表示範囲（〜{v1:.0f}）に入る",
           not bad_r and all(k in fit_r["items"] for k in names_r) and fit_r["scrollTop"] == 0 and fit_r["panelScrollHeight"] <= fit_r["panelClientHeight"] + 1 and fit_r["list"] and fit_r["list"]["bottom"] <= v1 + 0.5,
           (bad_r, fit_r["panelScrollHeight"], fit_r["panelClientHeight"], fit_r["list"]))
        ok(f"{tag} 東雲一丁目・10分・「区内全体との比較」：見出し・円との比較・タブ・対象の行・基準と年代・文・図（目盛りと単位）・前提の1行の下端が、スクロールせずにパネルの表示範囲（〜{v1:.0f}）に入る",
           not bad_c and all(k in fit_c["items"] for k in names_c) and fit_c["scrollTop"] == 0 and fit_c["panelScrollHeight"] <= fit_c["panelClientHeight"] + 1,
           (bad_c, [k for k in names_c if k not in fit_c["items"]], fit_c["panelScrollHeight"], fit_c["panelClientHeight"]))
        ok(f"{tag} 届く施設の一覧が 2 件以上、枠の中に全体が見える（{fit_r['liVisible']} 件）", fit_r["liVisible"] >= 2, fit_r["liVisible"])
        ok(f"{tag} 年代のボタン（基準の下）も、スクロールせずにパネルの表示範囲に入る", "compare-age" in fit_c["items"] and fit_c["items"]["compare-age"]["bottom"] <= v1 + 0.5 and fit_c["items"]["compare-age"]["top"] >= fit_c["items"]["compare-basis"]["bottom"] - 0.5, (fit_c["items"].get("compare-age"), fit_c["items"].get("compare-basis")))
        if h >= 900:
            ok(f"{tag} 絞り込みのボタンは 3〜4 行（{fit_r['chipRows']} 行）", 3 <= fit_r["chipRows"] <= 4, fit_r["chipRows"])
            ok(f"{tag} 一覧の枠がパネルの残りの高さにある（上端 {fit_r['list']['top']:.0f} 〜 下端 {fit_r['list']['bottom']:.0f}）", fit_r["list"] and fit_r["list"]["top"] < v1 - 60 and fit_r["list"]["bottom"] <= v1 + 0.5, fit_r["list"])
        ir, ic = fit_r["items"], fit_c["items"]
        ok(f"{tag} パネルの順：見出しの数字と円との比較 → タブ → 「届く施設」は 絞り込み → 一覧、「区内全体との比較」は 対象の行 → 比較",
           ir["headline-figure"]["bottom"] <= ir["sec-circle"]["top"] + 0.5 and ir["sec-circle"]["bottom"] <= ir["panel-tabs"]["top"] + 0.5 and ir["panel-tabs"]["bottom"] <= ir["sec-filter"]["top"] + 0.5
           and ir["sec-filter"]["bottom"] <= fit_r["list"]["top"] + 0.5
           and ic["panel-tabs"]["bottom"] <= ic["compare-target"]["top"] + 0.5 and ic["compare-target"]["bottom"] <= ic["subj-compare"]["top"] + 0.5, (ir, ic))
        c = page.evaluate(CHART)
        ok(f"{tag} 図の大きさ：高さ {c['svgHeight']:.0f}px（150px 前後）、幅 {c['svgWidth']:.0f}px", 140 <= c["svgHeight"] <= 200, c["svgHeight"])
    check_chart("東雲一丁目・10分", r)
    if full:
        # 数字・文の大きさ
        f = page.evaluate(FONTS)
        ok(f"{tag} 文字の大きさ：円との比較・文・一覧は 16px 以上、地図の左下の凡例は 14px 以上（凡例 {f['legend']}px）", min(f["lead"], f["sentence"] + 0, f["circle"], f["listItem"], f["presets"], f["chips"], f["barHint"]) >= 16 and f["legend"] >= 14, f)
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
        # 大区分のボタンにカーソルを重ねる・フォーカスすると、その大区分の小区分と件数（ボタンと同じ範囲＝届く施設の内訳）が出る
        exp_reach = {c: subs_from_ref(r, c) for c in CATS_BY_COUNT}
        check_cat_tips("東雲一丁目・10分", exp_reach, "届く施設の内訳")
        check_cat_keyboard("東雲一丁目・10分", exp_reach, "届く施設の内訳")
        # 絞り込みで大区分を外しても、ヒントの件数は「届く施設の内訳」のまま（ボタンの件数と同じ）
        page.click("#cat-none")
        settle(200)
        check_cat_tips("東雲一丁目・10分・絞り込みをすべて外した状態", exp_reach, "届く施設の内訳")
        page.click("#cat-all")
        settle(200)

    check_bar("東雲一丁目・10分")
    check_no_mode(page, tag, "東雲一丁目・10分", "subjective")
    check_note("東雲一丁目・10分・全年齢", "pop", "all")
    check_axis("東雲一丁目・10分・全年齢", "pop", "all")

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


    # ======================= 年代別の比較（人口基準）
    def age_btn(key):
        page.click("#compare-age button[data-age='%s']" % key)
        settle(300)

    def check_stable(label):
        """基準（人口／面積）と年代（5つ）を切り替えても、絞り込みの見出しの上端・図の大きさ・注記と文の位置と高さが変わらない"""
        page.click(".basis button:has-text('人口')")
        settle(200)
        rows = []
        for key, btn, who in AGES:
            age_btn(key)
            rows.append(("人口・" + btn, page.evaluate(STABLE)))
        page.click(".basis button:has-text('面積')")
        settle(250)
        rows.append(("面積", page.evaluate(STABLE)))
        page.click(".basis button:has-text('人口')")
        settle(250)
        rows.append(("人口に戻す", page.evaluate(STABLE)))
        base = rows[0][1]
        diffs = {}
        for name, v in rows[1:]:
            d = {k: round(v[k] - base[k], 2) for k in base if base[k] is not None and v[k] is not None and abs(v[k] - base[k]) > 0.5}
            if d:
                diffs[name] = d
        ok(f"{tag} {label}：基準（人口・面積）と年代（5つ）を切り替えても、絞り込みの見出しの上端（{base['filterTop']:.0f}）・図の大きさ（{base['chartW']:.0f}×{base['chartH']:.0f}）・文と注記の位置と高さが変わらない（{len(rows)} 状態）",
           not diffs and all(v["listTop"] is None or abs(v["listTop"] - base["listTop"]) <= 0.5 for _, v in rows), diffs or [(n, v["listTop"]) for n, v in rows])
        age_btn("all")

    def check_list_lines(label):
        """届く施設の一覧：幅 800px 以上は1件1行（収まらない名前は「…」で省略、カーソルを重ねると全体）、幅 800px 未満は折り返して全体が読める"""
        page.evaluate("document.querySelector('.reach-list').scrollTop = 0")
        settle(60)
        L = page.evaluate(LISTCHK)
        if L is None:
            ok(f"{tag} {label}：届く施設の一覧がある", False)
            return None
        if not mobile:
            one_line = L["maxLiH"] <= L["lh"] + 8 + 1.5
            ok(f"{tag} {label}：一覧は1件1行（全 {L['n']} 件の高さ {L['minLiH']:.1f}〜{L['maxLiH']:.1f}px、1行 = {L['lh'] + 9:.1f}px）で、収まらない名前は「…」で省略（white-space: {L['ws']}、text-overflow: {L['to']}、省略 {len(L['truncated'])} 件）",
               one_line and L["ws"] == "nowrap" and L["to"] == "ellipsis" and L["ov"] == "hidden", L)
            if L["truncated"]:
                i = L["truncated"][0]
                sel = ".reach-list li:nth-child(%d) .rl-name" % (i + 1)
                page.hover(sel)
                settle(100)
                pp = page.evaluate(POP)
                nm = page.evaluate("(s) => { const e = document.querySelector(s); const r = e.getBoundingClientRect(); return { text: e.textContent, l: r.left, t: r.top, b: r.bottom, w: r.width }; }", sel)
                ok(f"{tag} {label}：省略された名前（{L['texts'][i][:14]}…）にカーソルを重ねると、全体「{L['texts'][i]}」が出る（画面内、名前の位置に重なる）",
                   pp["vis"] and pp["kind"] == "pop pop-name" and pp["text"] == L["texts"][i] == nm["text"] and pp["rect"]["l"] >= -0.5 and pp["rect"]["r"] <= pp["vw"] + 0.5
                   and pp["rect"]["t"] >= -0.5 and pp["rect"]["b"] <= pp["vh"] + 0.5 and pp["rect"]["l"] <= nm["l"] + 0.5 and pp["rect"]["r"] - pp["rect"]["l"] > nm["w"] and pp["fs"] >= 16, (pp, nm))
                shot("22-list-name-pop")
                page.mouse.move(2, 2)
                settle(60)
                ok(f"{tag} {label}：カーソルを離すと全体の表示が消える", not page.evaluate(POP)["vis"])
            full = [k for k in range(L["n"]) if k not in L["truncated"]]
            if full:
                sel = ".reach-list li:nth-child(%d) .rl-name" % (full[0] + 1)
                if page.evaluate("(s) => { const e = document.querySelector(s), u = document.querySelector('.reach-list').getBoundingClientRect(), r = e.getBoundingClientRect(); return r.top >= u.top && r.bottom <= u.bottom; }", sel):
                    page.hover(sel)
                    settle(100)
                    ok(f"{tag} {label}：省略されていない名前にカーソルを重ねても、全体の表示は出ない", not page.evaluate(POP)["vis"])
                    page.mouse.move(2, 2)
        else:
            wrapped = L["maxLiH"] > L["lh"] + 8 + 1.5
            ok(f"{tag} {label}：幅 {w}px では、これまでどおり折り返して全体が読める（white-space: {L['ws']}、省略なし、折り返した行あり）",
               L["ws"] == "normal" and L["to"] == "clip" and L["truncated"] == [] and wrapped, L)
        return L

    def check_matrix():
        """1600×900：用意した 9 地点 × 5・10・15分 × 年代（全年齢・15歳未満・うち75歳以上）= 81 通り。
        パネルがスクロールせず、届く施設が 2 件以上なら一覧の枠の中に 2 件以上の全体が見える。注記は1行。一覧は1件1行"""
        names = [pr_["name"] for pr_ in page.evaluate("KotoApp.data.presets")]
        assert len(names) == 9
        bad = []
        n = 0
        tops = {}
        two_plus = 0
        for nm in names:
            for mins in (5, 10, 15):
                for key in ("all", "u15", "a75"):
                    page.evaluate("([nm, m, a]) => { const pr = KotoApp.data.presets.find((p) => p.name === nm); KotoApp.setState({ minutes: m, age: a, basis: 'pop' }); KotoApp.setPoint({ lon: pr.lon, lat: pr.lat, preset: nm }); }", [nm, mins, key])
                    settle(70)
                    n += 1
                    s_ = st()
                    fit_r_, fit_c_ = fit_of("reach"), fit_of("compare")
                    v1_ = fit_c_["visibleBottom"]
                    reach_ = int(s_["num"])
                    names_c_ = ["headline-figure", "sec-circle", "panel-tabs", "compare-target", "subj-compare", "compare-basis", "compare-age", "compare-sentence", "compare-svg", "compare-svg-text-max-bottom", "compare-note"]
                    names_r_ = ["headline-figure", "sec-circle", "panel-tabs", "sec-filter", "last-chip"]
                    over = {k: round(f_["items"][k]["bottom"], 1) for f_, ns_ in ((fit_c_, names_c_), (fit_r_, names_r_)) for k in ns_ if k in f_["items"] and f_["items"][k]["bottom"] > v1_ + 0.5}
                    miss = [k for f_, ns_ in ((fit_c_, names_c_), (fit_r_, names_r_)) for k in ns_ if k not in f_["items"]]
                    use_tab(page, "reach")
                    L_ = page.raw_evaluate(LISTCHK)
                    use_tab(page, "compare")
                    nl = page.raw_evaluate(NOTELAY)
                    problems = []
                    if over or miss:
                        problems.append(("下端", over, miss))
                    for nm_t, f_ in (("届く施設", fit_r_), ("区内全体との比較", fit_c_)):
                        if f_["scrollTop"] != 0 or f_["panelScrollHeight"] > f_["panelClientHeight"] + 1:
                            problems.append(("パネルがスクロールする（" + nm_t + "）", f_["panelScrollHeight"], f_["panelClientHeight"]))
                    if s_["listItems"] != reach_:
                        problems.append(("一覧の件数", s_["listItems"], reach_))
                    if reach_ >= 2:
                        two_plus += 1
                        if fit_r_["liVisible"] < 2 or fit_r_["list"]["bottom"] > v1_ + 0.5:
                            problems.append(("一覧が2件見えない", fit_r_["liVisible"], fit_r_["list"]))
                    if reach_ >= 1 and L_ and L_["maxLiH"] > L_["lh"] + 8 + 1.5:
                        problems.append(("一覧が1件1行でない", L_["maxLiH"]))
                    if not nl or nl["lines"] != 1 or nl["h"] >= nl["lh"] * 1.5:
                        problems.append(("注記が1行でない", nl))
                    tops.setdefault((nm, mins), []).append(round(fit_c_["items"]["compare-target"]["top"], 1))
                    if problems:
                        bad.append((nm, mins, key, problems))
        flat = {k: v for k, v in tops.items() if len(set(v)) != 1}
        ok(f"{tag} 1600×900：9 地点 × 5・10・15分 × 年代（全年齢・15歳未満・うち75歳以上）= {n} 通りすべてで、どちらのタブでもパネルがスクロールせず、見出し〜タブの中身の下端が表示範囲に入り、"
           f"届く施設が 2 件以上（{two_plus} 通り）なら一覧の枠の中に 2 件以上が全体で見え、一覧は1件1行、注記は1行", n == 81 and not bad, bad[:3])
        ok(f"{tag} 1600×900：同じ地点・分数なら、年代を切り替えても「区内全体との比較」の先頭の行（対象）の上端が変わらない（{len(tops)} 組）", not flat, flat)
        print(f"MATRIX {tag} {n} 通り、問題 {len(bad)} 件、届く施設 2 件以上 {two_plus} 通り")

    def check_age(label, r, shot_name=None, fit_check=False, ages=AGES, shot_keys=("u15", "a15_64", "a65", "a75")):
        """各年代のボタンを押し、文・図・縦軸の名前・注記が仕様どおりで、REF（ageShares）と一致することを確かめる。
        fit_check = True（1600×900）：年代を選んで注記が出た状態でも、パネルをスクロールせずに全部見え、一覧が 2 件以上見える。"""
        for key, btn, who in ages:
            age_btn(key)
            s = st()
            lab = f"{label}・{btn}"
            exp = expected_sentence(r, "pop", key)
            ok(f"{tag} {lab}：文が仕様どおり（{exp}）", s["sentence"] == exp, (s["sentence"], exp))
            if r["reach"] == 0:
                ok(f"{tag} {lab}：届く施設 0 の文は「ここから届く施設は 0。{who}の ○% が同じ状況です」",
                   s["sentence"].startswith("ここから届く施設は 0。%sの " % who) and s["sentence"].endswith(" が同じ状況です"), s["sentence"])
            ok(f"{tag} {lab}：ボタンの選択（aria-pressed）が 1 つだけで、いまの年代・フォーカスが残る",
               s["agePressed"] == [key] and s["age"] == key and page.evaluate("document.activeElement && document.activeElement.dataset && document.activeElement.dataset.age") == key,
               (s["agePressed"], s["age"]))
            check_chart(lab, r, "pop", key)
            c = page.evaluate(CHART)
            ok(f"{tag} {lab}：縦軸の名前が「{who}の割合（%）」", who + "の割合（%）" in c["titles"] and not any(t.endswith("の割合（%）") and t != who + "の割合（%）" for t in c["titles"]), c["titles"])
            check_axis(lab, "pop", key)
            check_note(lab, "pop", key)
            ofl = overflow()
            ok(f"{tag} {lab}：はみ出し・重なりなし", not ofl["bad"] and ofl["doc"]["sw"] <= ofl["doc"]["vw"], json.dumps(ofl["bad"], ensure_ascii=False)[:300])
            if fit_check:
                fit = fit_of("compare")
                v1 = fit["visibleBottom"]
                names = ["headline-figure", "sec-circle", "panel-tabs", "compare-target", "subj-compare", "compare-basis", "compare-age", "compare-sentence", "compare-svg", "compare-svg-text-max-bottom", "compare-note"]
                bad = {k: round(fit["items"][k]["bottom"], 1) for k in names if k in fit["items"] and not (fit["items"][k]["bottom"] <= v1 + 0.5)}
                missing = [k for k in names if k not in fit["items"]]
                ok(f"{tag} {lab}：見出し・円との比較・タブ・「区内全体との比較」（対象の行、基準と年代、文、図の横軸の目盛り、注記）が、スクロールせずにパネルの表示範囲（〜" + f"{v1:.0f}" + "）に入る",
                   not bad and not missing and fit["scrollTop"] == 0 and fit["panelScrollHeight"] <= fit["panelClientHeight"] + 1, (bad, missing, fit["scrollTop"], fit["panelScrollHeight"], fit["panelClientHeight"]))
                if r["reach"] >= 2:
                    fit_l = fit_of("reach")
                    ok(f"{tag} {lab}：「届く施設」のタブで、一覧が 2 件以上、枠の中に全体が見える（{fit_l['liVisible']} 件、一覧の枠 {fit_l['list']['top']:.0f}〜{fit_l['list']['bottom']:.0f}）、パネルはスクロールしない",
                       fit_l["liVisible"] >= 2 and fit_l["list"]["bottom"] <= v1 + 0.5 and fit_l["panelScrollHeight"] <= fit_l["panelClientHeight"] + 1, (fit_l["liVisible"], fit_l["list"]))
                    use_tab(page, "compare")
            if shot_name and key in shot_keys:
                if mobile:
                    page.evaluate("document.getElementById('subj-compare').scrollIntoView({block: 'start'})"); settle(300)
                shot(f"{shot_name}-{key}")
                if mobile:
                    scroll_top()

    ages_ui = st()
    ok(f"{tag} 年代：ボタンの文字が「全年齢」「15歳未満」「15〜64歳」「65歳以上」「うち75歳以上」。人口基準の既定は「全年齢」、注記は人口・全年齢の文言",
       ages_ui["ageVisible"] and ages_ui["ageLabels"] == ["全年齢", "15歳未満", "15〜64歳", "65歳以上", "うち75歳以上"] == [b for _, b, _ in AGES] and ages_ui["agePressed"] == ["all"] and ages_ui["age"] == "all" and ages_ui["note"] == NOTE_POP_ALL, ages_ui)
    ok(f"{tag} 年代：" + ("基準の下の 1 行に並ぶ" if not mobile else "1 行に収まらない幅では折り返す（390px 幅）"),
       (ages_ui["ageRows"] == 1) if not mobile else (ages_ui["ageRows"] >= 2), ages_ui["ageRows"])
    af = page.evaluate("""() => ({ min: Math.min(...[...document.querySelectorAll('#compare-age button')].map((b) => parseFloat(getComputedStyle(b).fontSize))),
      h: Math.min(...[...document.querySelectorAll('#compare-age button')].map((b) => b.getBoundingClientRect().height)),
      below: document.querySelector('#compare-age').getBoundingClientRect().top >= document.querySelector('#compare-basis').getBoundingClientRect().bottom - 0.5,
      label: document.querySelector('#compare-age').getAttribute('aria-label') })""")
    ok(f"{tag} 年代：ボタンの文字は 16px 以上、基準のボタンの下にある", af["min"] >= 16 and af["below"] and af["h"] >= 30, af)

    # --- 東雲一丁目・10分（全大区分）：各年代
    pr = preset("東雲一丁目")
    r = ref(pr["lon"], pr["lat"], 10)
    ages_all = {k: (round(100 * r["ageShares"][k]["below"], 2), round(100 * r["ageShares"][k]["equal"], 2)) for k, _, _ in AGES}
    print(tag, "年代別 東雲一丁目・10分（全大区分）REF 少ない%・同じ数%:", json.dumps(ages_all, ensure_ascii=False))
    ok(f"{tag} 年代：重みの付け直しが効いている（東雲一丁目・10分の「少ない」は年代で変わる）", len({round(v[0], 6) for v in ages_all.values()}) == 5, ages_all)
    check_age("東雲一丁目・10分", r, shot_name="15-age", fit_check=(not mobile and h >= 900))
    age_btn("all")
    check_stable("東雲一丁目・10分")

    # --- 面積基準では年代のボタンと注記を出さない。人口基準に戻すと、選んでいた年代が保たれる
    age_btn("a65")
    page.click(".basis button:has-text('面積')"); settle(300)
    s = st()
    ok(f"{tag} 面積基準：年代のボタンは見えず（フォーカスもできない）、注記は面積の文言（選んでいた年代 {s['age']} は state に残る）",
       not s["ageVisible"] and s["ageFocusable"] == 0 and s["note"] == NOTE_AREA and s["age"] == "a65" and s["basis"] == "area", (s["ageVisible"], s["ageFocusable"], s["note"], s["age"]))
    check_note("面積基準", "area", "a65")
    check_axis("面積基準", "area", "a65")
    ok(f"{tag} 面積基準：文は「区内の地点の ○%…」で、年代は使わない", s["sentence"] == expected_sentence(r, "area", "a65") and s["sentence"].startswith("区内の地点の "), s["sentence"])
    c = page.evaluate(CHART)
    ok(f"{tag} 面積基準：縦軸は「地点の割合（%）」", "地点の割合（%）" in c["titles"] and not any("65歳" in t for t in c["titles"]), c["titles"])
    check_chart("東雲一丁目・10分（面積・年代は65歳以上を保持）", r, "area")
    shot("16-age-area-hides-buttons")
    page.click(".basis button:has-text('人口')"); settle(300)
    s = st()
    ok(f"{tag} 人口基準に戻すと、選んでいた年代（65歳以上）が保たれる（ボタン・文・注記・図）",
       s["ageVisible"] and s["agePressed"] == ["a65"] and s["sentence"] == expected_sentence(r, "pop", "a65") and s["note"] == NOTE_POP_AGE, (s["agePressed"], s["sentence"], s["note"]))
    check_chart("東雲一丁目・10分（面積から人口に戻した65歳以上）", r, "pop", "a65")
    # 地点・分数を変えても年代は保たれ、その地点の値を年代の重みで求め直す
    pick_preset("豊洲五丁目", 10)
    pt = preset("豊洲五丁目")
    rt = ref(pt["lon"], pt["lat"], 10)
    s = st()
    ok(f"{tag} 地点を変えても年代（65歳以上）が保たれ、文が REF と一致（豊洲五丁目・10分）", s["age"] == "a65" and s["sentence"] == expected_sentence(rt, "pop", "a65") and s["note"] == NOTE_POP_AGE, (s["sentence"], expected_sentence(rt, "pop", "a65")))
    check_chart("豊洲五丁目・10分・65歳以上", rt, "pop", "a65")
    pick_preset("東雲一丁目", 10)
    age_btn("all")

    # --- 大区分を「子育て」だけにする：子どもの人口で見た分布
    page.click("#cat-none"); settle(300)
    page.click("button.cat[data-cat='子育て']"); settle(500)
    rk = ref(pr["lon"], pr["lat"], 10, ["子育て"])
    ages_k = {k: (round(100 * rk["ageShares"][k]["below"], 2), round(100 * rk["ageShares"][k]["equal"], 2)) for k, _, _ in AGES}
    print(tag, "年代別 東雲一丁目・10分（子育てだけ）REF 届く施設数:", rk["reach"], "少ない%・同じ数%:", json.dumps(ages_k, ensure_ascii=False))
    s = st()
    ok(f"{tag} 子育てだけ：東雲一丁目・10分の見出し = REF（{rk['reach']} 施設）", s["num"] == str(rk["reach"]), s["num"])
    check_age("東雲一丁目・10分・子育てだけ", rk, shot_name="17-age-kosodate-shinonome", fit_check=(not mobile and h >= 900), shot_keys=("u15", "a75"))
    # 子育てだけで 1 施設に届く地点（豊洲五丁目・10分）：「少ない」が 0% でない例
    age_btn("all")
    pick_preset("豊洲五丁目", 10)
    rk2 = ref(pt["lon"], pt["lat"], 10, ["子育て"])
    ages_k2 = {k: (round(100 * rk2["ageShares"][k]["below"], 2), round(100 * rk2["ageShares"][k]["equal"], 2)) for k, _, _ in AGES}
    print(tag, "年代別 豊洲五丁目・10分（子育てだけ）REF 届く施設数:", rk2["reach"], "少ない%・同じ数%:", json.dumps(ages_k2, ensure_ascii=False))
    check_age("豊洲五丁目・10分・子育てだけ", rk2, shot_name="18-age-kosodate-toyosu", fit_check=(not mobile and h >= 900), shot_keys=("u15", "a75"))
    check_stable("豊洲五丁目・10分・子育てだけ")
    age_btn("all")
    page.click("#cat-all"); settle(300)
    pick_preset("東雲一丁目", 10)

    # --- 届く施設が 0 の地点（有明一丁目・5分）：各年代の文
    pick_preset("有明一丁目", 5)
    pa = preset("有明一丁目")
    ra = ref(pa["lon"], pa["lat"], 5)
    ages_a = {k: round(100 * ra["ageShares"][k]["equal"], 2) for k, _, _ in AGES}
    print(tag, "年代別 有明一丁目・5分 REF 届く施設数:", ra["reach"], "同じ状況%:", json.dumps(ages_a, ensure_ascii=False))
    ok(f"{tag} 有明一丁目・5分：届く施設 0（REF = {ra['reach']}）", ra["reach"] == 0 and st()["num"] == "0", ra["reach"])
    check_age("有明一丁目・5分（0 件）", ra, shot_name="19-age-ariake-5", fit_check=False, shot_keys=("u15", "a75"))
    check_stable("有明一丁目・5分（0 件）")
    age_btn("all")
    pick_preset("東雲一丁目", 10)
    scroll_top()

    # ======================= 画面仕様の改め：南砂二丁目・10分・15歳未満（先頭の施設名が長く、一覧が1件しか見えなかった組み合わせ）
    pick_preset("南砂二丁目", 10)
    pm = preset("南砂二丁目")
    rm = ref(pm["lon"], pm["lat"], 10)
    age_btn("u15")
    s = st()
    ok(f"{tag} 南砂二丁目・10分・15歳未満：見出し = REF（{rm['reach']} 施設）、文が仕様どおり", s["num"] == str(rm["reach"]) and s["sentence"] == expected_sentence(rm, "pop", "u15"), (s["num"], s["sentence"]))
    Lm = check_list_lines("南砂二丁目・10分・15歳未満")
    if not mobile:
        ok(f"{tag} 南砂二丁目・10分・15歳未満：先頭の施設名「{Lm['firstText']}」は長く、一覧で省略される（1行のまま）", Lm["firstTrunc"], Lm["firstText"])
        fm_ = fit_of("reach")
        ok(f"{tag} 南砂二丁目・10分・15歳未満：「届く施設」のタブで、一覧の枠の中に 2 件以上が全体で見える（{fm_['liVisible']} 件）。パネルはスクロールしない",
           fm_["liVisible"] >= 2 and fm_["panelScrollHeight"] <= fm_["panelClientHeight"] + 1 and fm_["scrollTop"] == 0 and fm_["list"]["bottom"] <= fm_["visibleBottom"] + 0.5, fm_)
    shot("23-minamisuna-10-u15")
    # 地点から届く施設の内訳（南砂二丁目）：大区分ごとの小区分と件数
    exp_m = {c: subs_from_ref(rm, c) for c in CATS_BY_COUNT}
    check_cat_tips("南砂二丁目・10分", exp_m, "届く施設の内訳")
    if mobile:
        page.evaluate("document.querySelector(\"button.cat[data-cat='公園・河川']\").scrollIntoView({block: 'center'})")
        settle(150)
    page.hover("button.cat[data-cat='公園・河川']")
    settle(100)
    shot("24-cat-tip-subjective")
    page.mouse.move(2, 2)
    check_stable("南砂二丁目・10分")
    check_bar("南砂二丁目・10分")
    if not mobile and h >= 900:
        check_matrix()
    age_btn("all")
    pick_preset("東雲一丁目", 10)
    scroll_top()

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
    fit = fit_of("reach")
    if not mobile:
        ok(f"{tag} 15分：一覧だけがスクロールする（一覧 {fit['listUl']['sh']} / {fit['listUl']['ch']}、overflow-y {fit['listUl']['oy']}）、パネルはスクロールしない",
           fit["listUl"]["oy"] == "auto" and fit["listUl"]["sh"] > fit["listUl"]["ch"] and fit["panelScrollHeight"] <= fit["panelClientHeight"] + 1, fit)
        fit_c15 = fit_of("compare")
        ok(f"{tag} 15分：「届く施設」の絞り込みと、「区内全体との比較」の図の下端もパネルの表示範囲に入る（パネルはスクロールしない）",
           fit["items"]["sec-filter"]["bottom"] <= fit["visibleBottom"] + 0.5 and fit_c15["items"]["compare-svg-text-max-bottom"]["bottom"] <= fit_c15["visibleBottom"] + 0.5
           and fit_c15["panelScrollHeight"] <= fit_c15["panelClientHeight"] + 1, (fit["items"], fit_c15["items"]))
        use_tab(page, "reach")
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
    ok(f"{tag} 道なし：案内文がパネルの見出しの位置に出る、タブ・比較・一覧・凡例は出ない", s["msg"] == "この近くに歩ける道のデータがありません" and not s["compareVisible"] and not s["listVisible"] and not s["circleVisible"] and not s["tabsVisible"] and s["legend"] is None, (s["msg"], s["tabsVisible"], s["legend"]))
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
    """1280×720：見た目（はみ出し・重なり）と、見出しの位置の確認。パネルは、タブごとに、縦スクロールなしに収まる。"""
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
    for tb, label in (("reach", "届く施設"), ("compare", "区内全体との比較")):
        use_tab(page, tb)
        fit = page.raw_evaluate(FIT)
        print(tag, "FIT（%s）: パネルの高さ" % label, fit["panelClientHeight"], "中身", fit["panelScrollHeight"])
        v1 = fit["visibleBottom"]
        last = {"reach": ["sec-filter", "last-chip"], "compare": ["subj-compare", "compare-svg-text-max-bottom", "compare-note"]}[tb]
        ok(f"{tag} 東雲一丁目・10分・「{label}」：パネルが縦スクロールなしに収まる（中身 {fit['panelScrollHeight']} / 枠 {fit['panelClientHeight']}）、{'・'.join(last)} の下端が表示範囲（〜{v1:.0f}）に入る",
           fit["panelScrollHeight"] <= fit["panelClientHeight"] + 1 and all(k in fit["items"] and fit["items"][k]["bottom"] <= v1 + 0.5 for k in last), (fit["items"], fit["panelScrollHeight"], fit["panelClientHeight"]))
        if tb == "reach":
            ok(f"{tag} 東雲一丁目・10分・「届く施設」：一覧が 2 件以上、枠の中に全体が見える（{fit['liVisible']} 件）", fit["liVisible"] >= 2, fit["liVisible"])
            print(f"LIST {tag} 東雲一丁目・10分：一覧が見える行数 {fit['liVisible']}")
    c = page.evaluate(CHART)
    ok(f"{tag} 図の文字どうしが重ならない", not c["overlaps"], c["overlaps"])
    shot("3b-panel-compare")      # パネルはスクロールしない（上で確認）。最後に選んだタブ（区内全体との比較）の状態
    # 年代：ボタン 5 つが基準の下に並び、選ぶと文・図・縦軸の名前・注記が変わる（はみ出し・重なりなし）
    ui = page.evaluate(READ)
    ok(f"{tag} 年代：ボタンの文字が「全年齢」「15歳未満」「15〜64歳」「65歳以上」「うち75歳以上」、既定は全年齢（注記は人口・全年齢の文言）", ui["ageVisible"] and ui["ageLabels"] == ["全年齢", "15歳未満", "15〜64歳", "65歳以上", "うち75歳以上"] and ui["agePressed"] == ["all"] and ui["note"] == NOTE_POP_ALL, ui["ageLabels"])
    for key, btn, who in AGES[1:]:
        page.click("#compare-age button[data-age='%s']" % key); settle(300)
        ui = page.evaluate(READ)
        c = page.evaluate(CHART)
        ofl = overflow()
        ok(f"{tag} 年代「{btn}」：文の主語・縦軸の名前・注記が仕様どおり、はみ出し・重なりなし",
           ui["sentence"].startswith(who + "の ") and who + "の割合（%）" in c["titles"] and ui["note"] == NOTE_POP_AGE and not c["overlaps"] and not ofl["bad"], (ui["sentence"], c["titles"], ui["note"], c["overlaps"], ofl["bad"]))
        if key in ("u15", "a75"):
            shot(f"3c-age-{key}")
    page.click("#compare-age button[data-age='all']"); settle(300)
    # 操作の帯、図の下の注記、縦軸の名前、一覧の1件1行、基準と年代を切り替えても動かないこと
    bb = page.evaluate(BARCHK)
    ok(f"{tag} 操作の帯の文言は「{BAR_HINT}」、帯からも画面からもはみ出さない", bb["text"] == BAR_HINT and not bb["out"] and bb["sw"] <= bb["cw"] + 1 and bb["right"] <= bb["vw"] + 0.5, bb)
    L = page.evaluate(LISTCHK)
    ok(f"{tag} 届く施設の一覧は1件1行（{L['minLiH']:.1f}〜{L['maxLiH']:.1f}px）、収まらない名前は「…」で省略（{len(L['truncated'])} 件）", L["maxLiH"] <= L["lh"] + 9.5 and L["ws"] == "nowrap" and L["to"] == "ellipsis" and L["truncated"], L)
    rows = []
    page.evaluate("document.getElementById('panel').scrollTop = 0")
    for basis_btn, age_key in (("人口", "all"), ("人口", "u15"), ("人口", "a15_64"), ("人口", "a65"), ("人口", "a75"), ("面積", "a75"), ("人口", "a75")):
        page.click(".basis button:has-text('%s')" % basis_btn); settle(150)
        if basis_btn == "人口":
            page.click("#compare-age button[data-age='%s']" % age_key); settle(250)
        page.evaluate("document.getElementById('panel').scrollTop = 0"); settle(50)
        ui = page.evaluate(READ)
        a_ = page.evaluate(AXIS)
        n_ = page.evaluate(NOTELAY)
        want_basis = "area" if basis_btn == "面積" else "pop"
        ok(f"{tag} {basis_btn}・{age_key}：図の下の注記が仕様どおり、縦軸の名前は図の左上に横書き（重ならない）、図の文字どうしが重ならない",
           ui["note"] == expected_note(want_basis, age_key) and a_["text"] == expected_axis_title(want_basis, age_key) and a_["transform"] is None and a_["inSvg"] and a_["aboveArea"] and not a_["hits"] and n_["fs"] >= 14 and not page.evaluate(CHART)["overlaps"],
           (ui["note"], a_, n_))
        rows.append(page.evaluate(STABLE))
    base = rows[0]
    diffs = [{k: round(v[k] - base[k], 2) for k in base if base[k] is not None and v[k] is not None and abs(v[k] - base[k]) > 0.5} for v in rows[1:]]
    ok(f"{tag} 基準と年代を切り替えても、絞り込みの見出しの上端（{base['filterTop']:.0f}）・図の大きさ・注記と文の位置が変わらない（{len(rows)} 状態）", not any(diffs), diffs)
    page.click("#compare-age button[data-age='all']"); settle(300)
    page.click("#subj-presets button:has-text('有明一丁目')")
    page.click("#subj-minute-btns button:has-text('5分')"); settle(1100)
    shot("4-ariake-5")
    ofl = overflow()
    ok(f"{tag} 有明一丁目・5分：はみ出しなし", not ofl["bad"], ofl["bad"])
    ext = [u for u in reqs if not u.startswith(BASE)]
    ok(f"{tag} 外部サーバーへの通信なし", not ext, ext)
    b.close()



# ---------------------------------------------------------------- パネルの整理（主観視点と町丁目の比較。notes/ui-spec.md「パネルの整理」）

# 表示しているパネルの直下のまとまり、区切りの線、見出しの文字
PANEL_ORG = """() => {
  const q = (s) => document.querySelector(s);
  const vis = (e) => !!e && !e.hidden && !e.closest('[hidden]') && getComputedStyle(e).display !== 'none';
  const R = (e) => { const b = e.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, left: b.left, right: b.right, h: b.height }; };
  const panel = q('#panel');
  const kids = [...panel.children].filter(vis);
  // 区切りの線：横の線だけの枠（上か下だけに線がある）を持つ、ボタン・折りたたみの見出し行・一覧の行・図でない要素
  const lines = [];
  for (const e of panel.querySelectorAll('*')) {
    if (!vis(e) || e.closest('svg') || e.closest('.reach-list, .blocks-ul') || e.closest('button, summary')) continue;
    const cs = getComputedStyle(e);
    const w = (side) => (cs['border' + side + 'Style'] !== 'none' && cs['border' + side + 'Style'] !== 'hidden' ? parseFloat(cs['border' + side + 'Width']) : 0);
    if ((w('Top') > 0 || w('Bottom') > 0) && w('Left') === 0 && w('Right') === 0) lines.push((e.id || e.className || e.tagName) + ':' + (w('Top') ? 'top' : 'bottom'));
  }
  const fs = (s) => { const e = q(s); return e ? { fs: parseFloat(getComputedStyle(e).fontSize), fw: parseInt(getComputedStyle(e).fontWeight, 10), color: getComputedStyle(e).color } : null; };
  const noteFs = (s) => { const e = q(s); return e ? { fs: parseFloat(getComputedStyle(e).fontSize), color: getComputedStyle(e).color, text: e.textContent } : null; };
  return { kids: kids.map((e) => e.id || e.tagName), rects: Object.fromEntries(kids.map((e) => [e.id || e.tagName, R(e)])), lines,
    scroll: { sh: panel.scrollHeight, ch: panel.clientHeight },
    inkGray: getComputedStyle(document.documentElement).getPropertyValue('--ink-3').trim(),
    h2: { filter: fs('#filter-h'), list: fs('#subj-list h2'), blocks: fs('#blocks-list-h') },
    note: { filter: noteFs('#filter-note'), list: noteFs('#subj-list .h-note') } };
}"""

# 地図の左下の凡例：位置、文字、地図の上のものとの重なり
LEGEND_CHK = """() => {
  const q = (s) => document.querySelector(s);
  const box = q('#subj-legend'), map = q('#map');
  if (!box) return null;
  const visible = !box.hidden && !box.closest('[hidden]') && getComputedStyle(box).display !== 'none';
  const b = box.getBoundingClientRect(), m = map.getBoundingClientRect();
  const lis = [...box.querySelectorAll('li')];
  const hit = (a, r) => !(a.right <= r.left || a.left >= r.right || a.bottom <= r.top || a.top >= r.bottom);
  const out = { visible, inMap: map.contains(box), inPanel: !!q('#panel').querySelector('#subj-legend'), texts: lis.map((e) => e.textContent.trim()),
    fsMin: Math.min(...[...box.querySelectorAll('*')].filter((e) => e.children.length === 0 && e.textContent.trim()).map((e) => parseFloat(getComputedStyle(e).fontSize))),
    bg: getComputedStyle(box).backgroundColor, border: getComputedStyle(box).borderTopWidth + ' ' + getComputedStyle(box).borderTopStyle, pos: getComputedStyle(box).position,
    left: b.left - m.left, bottom: m.bottom - b.bottom, below: b.top - m.bottom, top: b.top, mapBottom: m.bottom, w: b.width, h: b.height,
    rowTops: [...new Set(lis.map((e) => Math.round(e.getBoundingClientRect().top)))].length, nItems: lis.length,
    sourceTop: q('#source').getBoundingClientRect().top, nextIsSource: box.nextElementSibling === q('#source') };
  if (visible && out.inMap) {
    // 地点の印と円（破線を 400 点で見る）と、届く施設・円の中の施設の点を、凡例が隠していないか
    const hits = [];
    const ring = q('.marker-ring'); if (ring && hit(b, ring.getBoundingClientRect())) hits.push('地点の印');
    const circ = q('.subj-circle');
    if (circ) { const svg = q('#map-svg'), ctm = circ.getScreenCTM(), pt = svg.createSVGPoint(); const L = circ.getTotalLength();
      for (let i = 0; i < 400; i++) { const p = circ.getPointAtLength(L * i / 400); pt.x = p.x; pt.y = p.y; const sp = pt.matrixTransform(ctm);
        if (sp.x >= b.left - 2 && sp.x <= b.right + 2 && sp.y >= b.top - 2 && sp.y <= b.bottom + 2) { hits.push('円'); break; } } }
    const dots = [...document.querySelectorAll('#layer-subjective circle.subj-dot')].filter((c) => hit(b, c.getBoundingClientRect())).length;
    if (dots) hits.push('施設の点 ' + dots);
    out.hits = hits;
    out.zoomHit = [...document.querySelectorAll('.zoom-ctl button')].some((e) => hit(b, e.getBoundingClientRect()));
  }
  return out;
}"""

BLOCK_ROWS = """() => { const ul = document.getElementById('blocks-ul'); const u = ul.getBoundingClientRect(); let n = 0;
  for (const li of ul.querySelectorAll('li')) { if (!li.querySelector('.block-row')) continue; const r = li.getBoundingClientRect(); if (r.top >= u.top - 0.5 && r.bottom <= u.bottom + 0.5) n++; }
  return n; }"""


def expected_target(selected):
    """「対象：…」の行（仕様の書き方を、アプリとは別に書いたもの）。selected = 選んでいる大区分の名前"""
    total = len(CATS_BY_COUNT)
    chosen = [c for c in CATS_BY_COUNT if c in selected]
    if len(chosen) == total:
        return "対象：%d 大区分すべて" % total
    t = "対象：%d 大区分のうち %d" % (total, len(chosen))
    if chosen:
        t += "（" + "、".join(chosen[:3]) + ("ほか" if len(chosen) > 3 else "") + "）"
    return t


def check_panel(p, w, h, tag):
    """パネルの整理（notes/ui-spec.md「パネルの整理」）の各文の確認と、notes/shots8/ のスクリーンショット。
    w, h = 1600×900・1280×720・390×844。画面の操作（タブのクリック・矢印キー・折りたたみ）は、ここでは実際に行う。"""
    b, page, reqs = open_page(p, w, h, tag)
    mobile = w < 800
    ev = page.raw_evaluate                       # タブを自動で切り替えない読み取り
    settle = lambda ms=800: page.wait_for_timeout(ms)
    shot = lambda name, **kw: page.screenshot(path=SHOTS8 + f"{tag}-{name}.png", **kw)
    full = {"full_page": True} if mobile else {}
    state = lambda: ev("({view: KotoApp.state.view, tab: KotoApp.state.panelTab, point: KotoApp.state.point, minutes: KotoApp.state.minutes})")
    tab_ui = lambda: ev("""() => ({ sel: [...document.querySelectorAll('#panel-tabs [role=tab]')].map((t) => t.getAttribute('aria-selected')),
      tabindex: [...document.querySelectorAll('#panel-tabs [role=tab]')].map((t) => t.tabIndex),
      reach: !document.getElementById('ppanel-reach').hidden, compare: !document.getElementById('ppanel-compare').hidden,
      focus: document.activeElement && document.activeElement.id })""")
    set_cats = lambda names: ev("(n) => KotoApp.setState({cats: new Set(n)})", names)
    all_cats = lambda: ev("KotoApp.setState({cats: new Set(KotoApp.data.catList.map((c) => c.name))})")
    org = lambda: ev(PANEL_ORG)
    gap = lambda o, a, b_: o["rects"][b_]["top"] - o["rects"][a]["bottom"]

    # ================= 俯瞰視点（変えていない）
    page.keyboard.press("1"); settle(500)
    o = org()
    ok(f"{tag} パネルの整理：俯瞰視点のパネルは 見出しの数字 → 絞り込み → 案内 のまま（タブ・折りたたみなし）、凡例は出ない",
       o["kids"] == ["sec-headline", "sec-filter", "sec-note"] and ev("document.getElementById('panel-tabs').hidden") and ev("document.getElementById('subj-legend').hidden"), o["kids"])
    shot("6-overview", **full)

    # ================= 主観視点：地点が未選択
    page.keyboard.press("2"); settle(800)
    o = org()
    ok(f"{tag} 主観視点・地点が未選択：見出しの位置の案内だけを出し（円との比較・タブ・タブの中身・凡例は出さない）、絞り込み（区全体の件数。地図に全施設を薄く出すときにも使う）はパネル直下に残る",
       o["kids"] == ["sec-headline", "sec-filter"] and ev("document.getElementById('headline-msg').textContent.trim()") == "地図をクリックするか、上の地点を選んでください"
       and ev("document.getElementById('panel-tabs').hidden && document.getElementById('sec-circle').hidden") and ev("document.getElementById('subj-legend').hidden") and ev("document.getElementById('filter-note').textContent") == "（区全体の件数）", o["kids"])
    shot("3-subj-no-point", **full)

    # ================= 主観視点：東雲一丁目・10分
    page.click("#subj-minute-btns button:has-text('10分')")
    page.click("#subj-presets button:has-text('東雲一丁目')"); settle(1300)
    st = state()
    t = ev("""() => { const tl = document.getElementById('panel-tabs'), tabs = [...tl.querySelectorAll('[role=tab]')];
      return { role: tl.getAttribute('role'), tag: tl.tagName, n: tabs.length, ids: tabs.map((x) => x.id), texts: tabs.map((x) => x.textContent.trim()), controls: tabs.map((x) => x.getAttribute('aria-controls')),
        panels: tabs.map((x) => { const pn = document.getElementById(x.getAttribute('aria-controls')); return pn ? [pn.getAttribute('role'), pn.getAttribute('aria-labelledby')] : null; }),
        vis: !tl.hidden, fs: Math.min(...tabs.map((x) => parseFloat(getComputedStyle(x).fontSize))) }; }""")
    ok(f"{tag} タブ：<div role=tablist id=panel-tabs> に、role=tab が 2 つ（「届く施設」ptab-reach、「区内全体との比較」ptab-compare）、aria-controls が ppanel-reach・ppanel-compare（role=tabpanel、aria-labelledby で戻る）、文字 16px 以上",
       t["role"] == "tablist" and t["tag"] == "DIV" and t["n"] == 2 and t["ids"] == ["ptab-reach", "ptab-compare"] and t["texts"] == ["届く施設", "区内全体との比較"]
       and t["controls"] == ["ppanel-reach", "ppanel-compare"] and t["panels"] == [["tabpanel", "ptab-reach"], ["tabpanel", "ptab-compare"]] and t["vis"] and t["fs"] >= 16, t)
    u = tab_ui()
    ok(f"{tag} タブ：既定は「届く施設」（aria-selected が true のものだけが選ばれ、中身も「届く施設」だけ。選んでいるタブだけ tabindex 0）",
       st["tab"] == "reach" and u["sel"] == ["true", "false"] and u["reach"] and not u["compare"] and u["tabindex"] == [0, -1], (st, u))
    o = org()
    ok(f"{tag} 主観視点のパネルは、見出しの数字と円との比較、タブ、選んでいるタブの中身の 3 つだけ（{o['kids']}）", o["kids"] == ["sec-headline", "panel-tabs", "ppanel-reach"] and ev("document.getElementById('sec-headline').contains(document.getElementById('sec-circle'))"), o["kids"])
    inside = ev("""() => ({ reach: ['sec-filter', 'subj-list'].map((i) => document.getElementById('ppanel-reach').contains(document.getElementById(i))),
      cmp: ['compare-target', 'subj-compare'].map((i) => document.getElementById('ppanel-compare').contains(document.getElementById(i))),
      filterUnique: document.querySelectorAll('#sec-filter').length, circleLegend: document.querySelectorAll('#panel .legend, #panel #subj-legend, #sec-circle .legend-item').length })""")
    ok(f"{tag} 「届く施設」の中身は 絞り込みと一覧、「区内全体との比較」の中身は 対象の行と比較。地図の記号の凡例はパネルにない", inside["reach"] == [True, True] and inside["cmp"] == [True, True] and inside["filterUnique"] == 1 and inside["circleLegend"] == 0, inside)
    circ_txt = ev("document.getElementById('sec-circle').textContent.trim().replace(/\\s+/g, ' ')")
    ok(f"{tag} 見出しの数字の下に、円との比較の文だけを置く（「直線距離 800 m の円の中には 26 施設。うち 17 施設は、道沿いでは10分で届かない」）", circ_txt == "直線距離 800 m の円の中には 26 施設。うち 17 施設は、道沿いでは10分で届かない", circ_txt)

    # --- 変更前と同じ値（東雲一丁目・10分・全大区分）
    num = ev("document.getElementById('headline-num').textContent")
    use_tab(page, "compare")
    sent = ev("document.getElementById('compare-sentence').textContent.trim().replace(/\\s+/g, ' ')")
    use_tab(page, "reach")
    ok(f"{tag} 変更前と同じ値：見出し 9、「区民の 9% は、ここより届く施設が少ない（同じ数は 2%）」", num == "9" and sent == "区民の 9% は、ここより届く施設が少ない（同じ数は 2%）", (num, sent))

    # --- 余白と線（「届く施設」）
    o = org()
    g1, g2, g3 = gap(o, "sec-headline", "panel-tabs"), gap(o, "panel-tabs", "ppanel-reach"), (ev("document.getElementById('subj-list').getBoundingClientRect().top - document.getElementById('sec-filter').getBoundingClientRect().bottom"))
    ok(f"{tag} 「届く施設」：まとまりの間（見出しの数字とタブ {g1:.0f}、タブと絞り込み {g2:.0f}、絞り込みと一覧 {g3:.0f}）が 20px 以上", min(g1, g2, g3) >= 20, (g1, g2, g3))
    ok(f"{tag} 区切りの線は、見出しの数字の下の 1 本だけ（{o['lines']}）", o["lines"] == ["sec-headline:bottom"], o["lines"])
    gray = o["inkGray"]
    gr = tuple(int(gray[i:i + 2], 16) for i in (1, 3, 5))
    def col(c):
        return tuple(int(float(x)) for x in re.findall(r"[\d.]+", c)[:3])
    okh = o["h2"]["filter"] and o["h2"]["list"] and o["h2"]["filter"]["fs"] == 16 and o["h2"]["list"]["fs"] == 16 and o["h2"]["filter"]["fw"] >= 600 and o["h2"]["list"]["fw"] >= 600
    okn = o["note"]["filter"] and o["note"]["list"] and o["note"]["filter"]["fs"] == 14 and o["note"]["list"]["fs"] == 14 and col(o["note"]["filter"]["color"]) == gr and col(o["note"]["list"]["color"]) == gr
    ok(f"{tag} まとまりの見出し（「施設の大区分」「届く施設の一覧」）は 16px の太字、補足（「（届く施設の内訳）」「（歩く分数の短い順・N 件）」）は 14px の灰色", okh and okn, o["h2"] | o["note"])
    ok(f"{tag} 絞り込みの補足は「（届く施設の内訳）」", o["note"]["filter"]["text"] == "（届く施設の内訳）", o["note"]["filter"])
    n_names = ev("[...document.querySelectorAll('#filter-list button.cat .name')].map((e) => e.textContent)")
    ok(f"{tag} 大区分のボタンの並び（件数の多い順）は {len(CATS_BY_COUNT)} 種類で、「対象：…」の行の並びの前提と同じ", n_names == CATS_BY_COUNT, n_names)
    if not mobile:
        ok(f"{tag} 「届く施設」：パネルが縦スクロールなしに収まる（中身 {o['scroll']['sh']} / 枠 {o['scroll']['ch']}）", o["scroll"]["sh"] <= o["scroll"]["ch"] + 1, o["scroll"])
        rows = ev(FIT)["liVisible"]
        print(f"LIST {tag} 東雲一丁目・10分・「届く施設」：一覧が見える行数 {rows}")
        ok(f"{tag} 「届く施設」：一覧が 2 件以上、全体が見える（{rows} 件）", rows >= 2, rows)
    shot("1-subj-reach", **full)

    # --- 地図の左下の凡例
    lg = ev(LEGEND_CHK)
    want_texts = ["歩いて届く", "円の中だが届かない", "歩いて届く道", "直線距離の円"]
    ok(f"{tag} 凡例（#subj-legend）：歩いて届く／円の中だが届かない／歩いて届く道／直線距離の円の 4 つ、白い地に枠、文字 14px 以上（{lg['fsMin']}px）、パネルの中にはない",
       lg["visible"] and lg["texts"] == want_texts and lg["fsMin"] >= 14 and not lg["inPanel"] and lg["bg"] in ("rgb(255, 255, 255)", "rgba(255, 255, 255, 0.94)") and lg["border"].startswith("1px solid"), lg)
    if not mobile:
        ok(f"{tag} 凡例：幅 800px 以上は、地図の左下に重ねる（地図の左端から {lg['left']:.0f}px、下端から {lg['bottom']:.0f}px）", lg["inMap"] and lg["pos"] == "absolute" and 0 <= lg["left"] <= 24 and 0 <= lg["bottom"] <= 24, lg)
        ok(f"{tag} 凡例：地点の印・直線距離の円・届く施設と円の中の施設の点を隠さず、地図の左上のボタンにも重ならない（{lg.get('hits')}）", lg.get("hits") == [] and lg.get("zoomHit") is False, lg)
        pl = ev(PLACES)
        under = [x["name"] for x in pl["shown"] if not (x["r"] <= lg["left"] + pl["map"]["l"] - 0.5 or x["l"] >= pl["map"]["l"] + lg["left"] + lg["w"] + 0.5 or x["b"] <= pl["map"]["b"] - lg["bottom"] - lg["h"] - 0.5 or x["t"] >= pl["map"]["b"] - lg["bottom"] + 0.5)]
        ok(f"{tag} 凡例の下に地名が隠れていない（凡例に重なる地名 {under}）", not under, under)
    else:
        ok(f"{tag} 凡例：幅 800px 未満は、地図に重ねず、地図の下（出典の上）に横に並べる（4 つが {lg['rowTops']} 行）", (not lg["inMap"]) and lg["below"] >= -0.5 and lg["nextIsSource"] and lg["top"] >= lg["mapBottom"] - 0.5 and lg["rowTops"] < lg["nItems"] and lg["pos"] == "static", lg)

    # --- タブのクリックと、状態の保持
    page.click("#ptab-compare"); settle(500)
    st, u = state(), tab_ui()
    ok(f"{tag} タブ：「区内全体との比較」をクリックすると選ばれ（aria-selected）、中身が切り替わる（state.panelTab = compare）", st["tab"] == "compare" and u["sel"] == ["false", "true"] and u["compare"] and not u["reach"] and u["tabindex"] == [-1, 0], (st, u))
    o = org()
    ok(f"{tag} 「区内全体との比較」のとき、パネルは 見出しの数字と円との比較、タブ、中身の 3 つだけ（{o['kids']}）", o["kids"] == ["sec-headline", "panel-tabs", "ppanel-compare"], o["kids"])
    g1, g2 = gap(o, "sec-headline", "panel-tabs"), gap(o, "panel-tabs", "ppanel-compare")
    ok(f"{tag} 「区内全体との比較」：まとまりの間（見出しの数字とタブ {g1:.0f}、タブと中身 {g2:.0f}）が 20px 以上、区切りの線は 1 本だけ", min(g1, g2) >= 20 and o["lines"] == ["sec-headline:bottom"], (g1, g2, o["lines"]))
    if not mobile:
        ok(f"{tag} 「区内全体との比較」：パネルが縦スクロールなしに収まる（中身 {o['scroll']['sh']} / 枠 {o['scroll']['ch']}）", o["scroll"]["sh"] <= o["scroll"]["ch"] + 1, o["scroll"])
    shot("2-subj-compare", **full)
    # 地点・分数・視点を変えても、選んだタブを保つ
    page.click("#subj-presets button:has-text('有明一丁目')"); settle(900)
    page.click("#subj-minute-btns button:has-text('5分')"); settle(900)
    st = state(); u = tab_ui()
    ok(f"{tag} 状態：地点（有明一丁目）と分数（5分）を変えても、タブは「区内全体との比較」のまま", st["tab"] == "compare" and st["minutes"] == 5 and st["point"]["preset"] == "有明一丁目" and u["sel"] == ["false", "true"] and u["compare"], (st, u))
    page.keyboard.press("1"); settle(600)
    page.keyboard.press("2"); settle(900)
    st = state(); u = tab_ui()
    ok(f"{tag} 状態：俯瞰視点に出入りしても、タブは「区内全体との比較」のまま", st["view"] == "subjective" and st["tab"] == "compare" and u["sel"] == ["false", "true"] and u["compare"], (st, u))
    page.keyboard.press("3"); settle(900)
    page.keyboard.press("3"); settle(900)
    st = state(); u = tab_ui()
    ok(f"{tag} 状態：町丁目の比較に出入りしても、タブは「区内全体との比較」のまま", st["view"] == "subjective" and st["tab"] == "compare" and u["sel"] == ["false", "true"] and u["compare"], (st, u))
    page.click("#ptab-reach"); settle(500)
    page.click("#subj-presets button:has-text('東雲一丁目')"); page.click("#subj-minute-btns button:has-text('10分')"); settle(1000)
    st = state(); u = tab_ui()
    ok(f"{tag} 状態：「届く施設」を選んだ状態も、地点・分数を変えて保たれる", st["tab"] == "reach" and u["sel"] == ["true", "false"] and u["reach"], (st, u))

    # --- 矢印キー
    if not mobile:
        page.focus("#ptab-reach")
        page.keyboard.press("ArrowRight"); settle(400)
        st, u = state(), tab_ui()
        ok(f"{tag} 矢印キー：「届く施設」で → を押すと「区内全体との比較」が選ばれ、フォーカスも移る", st["tab"] == "compare" and u["sel"] == ["false", "true"] and u["compare"] and u["focus"] == "ptab-compare", (st, u))
        page.keyboard.press("ArrowLeft"); settle(400)
        st, u = state(), tab_ui()
        ok(f"{tag} 矢印キー：「区内全体との比較」で ← を押すと「届く施設」が選ばれ、フォーカスも移る", st["tab"] == "reach" and u["sel"] == ["true", "false"] and u["reach"] and u["focus"] == "ptab-reach", (st, u))
        page.focus("#ptab-reach")
        page.keyboard.press("Tab"); settle(150)
        ok(f"{tag} Tab キー：選んでいるタブにフォーカスがあるとき、次の Tab は選んでいないタブではなく、タブの中身へ進む（roving tabindex）", ev("document.activeElement.id") != "ptab-compare", ev("document.activeElement.id"))
    else:
        page.focus("#ptab-reach")
        page.keyboard.press("ArrowRight"); settle(400)
        ok(f"{tag} 矢印キー：→ で「区内全体との比較」が選ばれる", state()["tab"] == "compare", state())
        page.keyboard.press("ArrowLeft"); settle(400)
        ok(f"{tag} 矢印キー：← で「届く施設」が選ばれる", state()["tab"] == "reach", state())

    # --- 「対象：…」の行
    page.click("#ptab-compare"); settle(500)
    tg = lambda: ev("document.getElementById('compare-target').textContent.trim()")
    vis_tg = ev("(() => { const e = document.getElementById('compare-target'); const r = e.getBoundingClientRect(); const c = document.getElementById('subj-compare').getBoundingClientRect(); const t = document.getElementById('panel-tabs').getBoundingClientRect(); return r.height > 0 && r.top >= t.bottom && r.bottom <= c.top + 0.5 && parseFloat(getComputedStyle(e).fontSize) >= 14; })()")
    ok(f"{tag} 「対象：…」の行：全選択のとき「{expected_target(set(CATS_BY_COUNT))}」、「区内全体との比較」の先頭（タブと比較の間）に出る", tg() == expected_target(set(CATS_BY_COUNT)) == "対象：13 大区分すべて" and vis_tg, (tg(), vis_tg))
    three = ["公園・河川", "教育", "福祉"]
    set_cats(three); settle(500)
    ok(f"{tag} 「対象：…」の行：3つ選ぶと「対象：13 大区分のうち 3（公園・河川、教育、福祉）」", tg() == expected_target(set(three)) == "対象：13 大区分のうち 3（公園・河川、教育、福祉）", tg())
    four = three + ["防災"]
    set_cats(four); settle(500)
    ok(f"{tag} 「対象：…」の行：4つ以上は、名前を3つまで書いて「ほか」（「対象：13 大区分のうち 4（公園・河川、教育、福祉ほか）」）", tg() == expected_target(set(four)) == "対象：13 大区分のうち 4（公園・河川、教育、福祉ほか）", tg())
    set_cats(CATS_BY_COUNT[3:] + [CATS_BY_COUNT[0]]); settle(500)
    ok(f"{tag} 「対象：…」の行：11 のとき（{tg()}）も 3つまで＋「ほか」", tg() == expected_target(set(CATS_BY_COUNT[3:] + [CATS_BY_COUNT[0]])) and tg().endswith("ほか）") and tg().startswith("対象：13 大区分のうち 11（"), tg())
    set_cats([]); settle(500)
    ok(f"{tag} 「対象：…」の行：0 のとき「対象：13 大区分のうち 0」。図と文の代わりに「大区分を1つ以上選ぶと、比較を表示します」", tg() == "対象：13 大区分のうち 0" and ev("(() => { const e = document.getElementById('compare-empty'); return !e.hidden && !e.closest('[hidden]') ? e.textContent.trim() : null; })()") == "大区分を1つ以上選ぶと、比較を表示します", tg())
    # 絞り込みを「届く施設」のタブで操作して、「区内全体との比較」のタブへ移る（実際のクリック）
    page.click("#ptab-reach"); settle(400)
    page.click("#cat-none"); settle(300)
    for c in ("教育", "福祉", "公園・河川"):
        page.click("#filter-list button.cat[data-cat='%s']" % c)
    settle(300)
    page.click("#ptab-compare"); settle(500)
    ok(f"{tag} 「届く施設」のタブで絞り込んでから「区内全体との比較」のタブへ移ると、「対象：…」の行が絞り込みと同じ（{tg()}）", tg() == expected_target({"公園・河川", "教育", "福祉"}), tg())
    all_cats(); settle(400)
    ok(f"{tag} 「対象：…」の行：すべて選び直すと「対象：13 大区分すべて」", tg() == "対象：13 大区分すべて", tg())
    page.click("#ptab-reach"); settle(400)

    # ================= 町丁目の比較
    page.keyboard.press("3"); settle(1200)
    o = org()
    ok(f"{tag} 町丁目の比較のパネルは、見出しの数字、絞り込み（折りたたみ）、町丁目の一覧の 3 つだけ（{o['kids']}）", o["kids"] == ["sec-headline", "blocks-filter", "blocks-list"], o["kids"])
    d = ev("""() => { const f = document.getElementById('blocks-filter'), n = document.getElementById('blocks-notes'), sm = f.querySelector('summary'), sn = n.querySelector('summary');
      const bl = document.querySelector('.blist-note');
      return { tag: f.tagName, open: f.open, summary: sm.textContent.trim().replace(/\\s+/g, ' '), notesTag: n.tagName, notesOpen: n.open, notesSummary: sn.textContent.trim(), noteItems: [...n.querySelectorAll('li')].map((l) => l.textContent.trim()),
        read: bl.textContent.trim(), readFs: parseFloat(getComputedStyle(bl).fontSize), chipsVisible: document.querySelector('#filter-list button.cat').checkVisibility(), allVisible: document.getElementById('cat-all').checkVisibility(),
        notesInList: document.getElementById('blocks-list').contains(n), filterInDetails: f.contains(document.getElementById('sec-filter')),
        textClosed: document.getElementById('blocks-list').innerText };
    }""")
    ok(f"{tag} 町丁目の比較・絞り込み：<details id=blocks-filter>（既定は閉じている）の見出し行は「施設の大区分：すべて（13）」、閉じているときはボタンが見えない",
       d["tag"] == "DETAILS" and not d["open"] and d["summary"] == "施設の大区分：すべて（13）" and d["filterInDetails"] and not d["chipsVisible"] and not d["allVisible"], d)
    ok(f"{tag} 町丁目の一覧：読み方の 1 行「棒＝町内の地点の中央値、線＝最小〜最大」（14px 以上）と、折りたたみ <details id=blocks-notes>（見出し行「この数字の注意」、既定は閉じている）が一覧の中、注意の 2 文は閉じているあいだは出ない",
       d["read"] == "棒＝町内の地点の中央値、線＝最小〜最大" and d["readFs"] >= 14 and d["notesTag"] == "DETAILS" and not d["notesOpen"] and d["notesSummary"] == "この数字の注意" and d["notesInList"]
       and d["noteItems"] == ["区外の施設は数えていないので、区境の町は実際より少なく出ます", "行を選ぶと、町の代表点の主観視点に移ります。代表点の数は、中央値と同じとは限りません"]
       and "区外の施設" not in d["textClosed"] and "代表点" not in d["textClosed"], d)
    hv = ev("document.getElementById('headline-num').textContent.trim()")
    ok(f"{tag} 変更前と同じ値：町丁目の比較の見出しの数字は 0〜50（東雲一丁目・10分と同じ全大区分）", hv == "0〜50", hv)
    o = org()
    g1, g2 = gap(o, "sec-headline", "blocks-filter"), gap(o, "blocks-filter", "blocks-list")
    ok(f"{tag} 町丁目の比較：まとまりの間（見出しの数字と絞り込み {g1:.0f}、絞り込みと一覧 {g2:.0f}）が 20px 以上、区切りの線は 1 本だけ（{o['lines']}）", min(g1, g2) >= 20 and o["lines"] == ["sec-headline:bottom"], (g1, g2, o["lines"]))
    rows = ev(BLOCK_ROWS)
    print(f"LIST {tag} 町丁目の比較（折りたたみを閉じた状態）：一覧が見える行数 {rows}")
    if not mobile:
        need = 14 if h >= 900 else 8
        ok(f"{tag} 町丁目の比較：折りたたみが閉じているとき、一覧が {need} 行以上、全体が見える（{rows} 行）、パネルは縦スクロールしない（中身 {o['scroll']['sh']} / 枠 {o['scroll']['ch']}）", rows >= need and o["scroll"]["sh"] <= o["scroll"]["ch"] + 1, (rows, o["scroll"]))
    shot("4-blocks-closed", **full)
    # 開く：絞り込みの見出し行の文言と、開閉の保持
    set_cats(three); settle(500)
    sm_txt = ev("document.querySelector('#blocks-filter summary').textContent.trim()")
    ok(f"{tag} 町丁目の比較・絞り込みの見出し行：3つ選ぶと「施設の大区分：13 のうち 3 を選択」（{sm_txt}）", sm_txt == "施設の大区分：13 のうち 3 を選択", sm_txt)
    all_cats(); settle(400)
    page.click("#blocks-filter > summary"); settle(400)
    page.click("#blocks-notes > summary"); settle(400)
    o2 = ev("""() => ({ f: document.getElementById('blocks-filter').open, n: document.getElementById('blocks-notes').open,
      chips: [...document.querySelectorAll('#filter-list button.cat')].filter((e) => e.checkVisibility()).length, all: document.getElementById('cat-all').checkVisibility(), none: document.getElementById('cat-none').checkVisibility(),
      text: document.getElementById('blocks-list').innerText, sh: document.getElementById('panel').scrollHeight, ch: document.getElementById('panel').clientHeight })""")
    ok(f"{tag} 絞り込みの見出し行を開くと、大区分の小さなボタン 13 個と「すべて選ぶ」「すべて外す」が出る。注意の見出し行を開くと 2 文が出る",
       o2["f"] and o2["n"] and o2["chips"] == 13 and o2["all"] and o2["none"] and "区外の施設は数えていない" in o2["text"] and "代表点の数は、中央値と同じとは限りません" in o2["text"], o2)
    print(f"PANEL {tag} 町丁目の比較・両方を開いた状態：パネルの中身 {o2['sh']} / 枠 {o2['ch']}")
    shot("5-blocks-open", **full)
    # 選んだ大区分は、開いた中のボタンでも切り替えられる（見出し行に反映）
    page.click("#cat-none"); settle(400)
    sm0 = ev("document.querySelector('#blocks-filter summary').textContent.trim()")
    page.click("#filter-list button.cat[data-cat='教育']"); settle(400)
    sm1 = ev("document.querySelector('#blocks-filter summary').textContent.trim()")
    ok(f"{tag} 開いた絞り込みの中のボタンで切り替えると、見出し行が変わる（{sm0} → {sm1}）", sm0 == "施設の大区分：13 のうち 0 を選択" and sm1 == "施設の大区分：13 のうち 1 を選択", (sm0, sm1))
    page.click("#cat-all"); settle(300)
    # 視点を出入りしても、開閉の状態を保つ
    page.keyboard.press("3"); settle(700)
    page.keyboard.press("3"); settle(900)
    o3 = ev("({ f: document.getElementById('blocks-filter').open, n: document.getElementById('blocks-notes').open })")
    ok(f"{tag} 開閉の保持：町丁目の比較を出て（もとの視点へ）戻っても、絞り込みと注意の「開いた」状態が保たれる", o3["f"] and o3["n"] and state()["view"] == "blocks", o3)
    page.keyboard.press("2"); settle(900)
    page.keyboard.press("1"); settle(700)
    page.keyboard.press("3"); settle(900)
    o3 = ev("({ f: document.getElementById('blocks-filter').open, n: document.getElementById('blocks-notes').open })")
    ok(f"{tag} 開閉の保持：主観・俯瞰を経由して戻っても、「開いた」状態が保たれる", o3["f"] and o3["n"], o3)
    page.click("#blocks-filter > summary"); page.click("#blocks-notes > summary"); settle(400)
    page.keyboard.press("2"); settle(900)
    page.keyboard.press("3"); settle(900)
    o3 = ev("({ f: document.getElementById('blocks-filter').open, n: document.getElementById('blocks-notes').open })")
    ok(f"{tag} 開閉の保持：閉じた状態も保たれる", (not o3["f"]) and (not o3["n"]), o3)
    page.keyboard.press("3"); settle(700)
    ok(f"{tag} 町丁目の比較で 3 をもう一度押すと入る前の視点（主観視点）に戻り、凡例は 地点が選ばれていれば出る", state()["view"] == "subjective", state())

    shot("7-subj-after-blocks", **full)
    ok(f"{tag} コンソールにエラーが出ない（パネルの整理の確認中）", not [i for i in issues if i[0] == tag], [i for i in issues if i[0] == tag])
    b.close()


# ---------------------------------------------------------------- 上段：切り替えは2択、「町丁目の比較」への入口は右端の小さなボタン

TOP_JS = """() => {
  const q = (s) => document.querySelector(s), qa = (s) => [...document.querySelectorAll(s)];
  const R = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height }; };
  const top = q('.top'), sw = q('.switch'), aux = q('#btn-blocks'), qs = q('#question'), h1 = q('.top h1');
  const swb = qa('.switch button'), cs = (e) => getComputedStyle(e);
  const first = (b) => (b.childNodes[0] ? b.childNodes[0].textContent.trim() : '');
  return {
    view: KotoApp.state.view, bodyView: document.body.dataset.view,
    swIds: swb.map((b) => b.id), swTexts: swb.map(first), topBtnIds: qa('.top button').map((b) => b.id),
    auxInSwitch: !!aux.closest('.switch'), auxParentTop: aux.parentElement === top, auxClass: aux.className, auxDataView: aux.dataset.view, auxText: first(aux),
    auxKbd: aux.querySelector('kbd') ? aux.querySelector('kbd').textContent.trim() : null,
    pressed: [q('#btn-overview').getAttribute('aria-pressed'), q('#btn-subjective').getAttribute('aria-pressed'), aux.getAttribute('aria-pressed')],
    top: R(top), sw: R(sw), aux: R(aux), q: R(qs), h1: R(h1), swBtn: R(swb[0]), padR: parseFloat(cs(top).paddingRight),
    auxFs: parseFloat(cs(aux).fontSize), swFs: parseFloat(cs(swb[0]).fontSize), auxBorderW: parseFloat(cs(aux).borderTopWidth), swBorderW: parseFloat(cs(sw).borderTopWidth),
    auxBg: cs(aux).backgroundColor, auxRadius: cs(aux).borderTopLeftRadius, swRadius: cs(sw).borderTopLeftRadius,
    qLineH: parseFloat(cs(q('#question-text')).lineHeight), overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    inView: [R(h1), R(sw), R(aux), R(qs)].every((r) => r.l >= -0.5 && r.r <= document.documentElement.clientWidth + 0.5),
    point: KotoApp.state.point,
    city: (() => { const s = q('#city-select'); if (!s) return null;
      return { inH1: h1.contains(s), value: s.value, opts: [...s.options].map((o) => [o.value, o.textContent]), aria: s.getAttribute('aria-label'),
               text: s.selectedOptions[0].textContent + [...h1.childNodes].filter((n) => !(n.contains && n.contains(s))).map((n) => n.textContent).join(''),
               fs: parseFloat(cs(s).fontSize), fw: cs(s).fontWeight, h1fs: parseFloat(cs(h1).fontSize), h1fw: cs(h1).fontWeight, sel: R(s) }; })()
  };
}"""


def top_layout(page, tag, label, w, view):
    e = page.evaluate(TOP_JS)
    wide = w >= 800
    t, sw, aux, qr, h1 = e["top"], e["sw"], e["aux"], e["q"], e["h1"]
    cy = lambda r: (r["t"] + r["b"]) / 2
    # 自治体が2つ（江東区・神山町）になったので、見出しの自治体名はドロップダウン（notes/ui-spec.md「自治体の切り替え」）。高さは見出しの1行の中
    c = e["city"]
    ok(f"{tag} {label}：見出しの自治体名はドロップダウン（#city-select、aria-label「自治体」、選択肢は cities.json の順 {CITY_OPTS}、選んでいるのは江東区）で、「江東区の公共施設　俯瞰と主観」と読める。文字は見出しのまま、見出しの行の中",
       c is not None and c["inH1"] and c["aria"] == "自治体" and c["opts"] == CITY_OPTS and c["value"] == "koto" and c["text"] == "江東区の公共施設　俯瞰と主観"
       and c["fs"] == c["h1fs"] and c["fw"] == c["h1fw"] and c["sel"]["t"] >= h1["t"] - 0.5 and c["sel"]["b"] <= h1["b"] + 0.5, c)
    ok(f"{tag} {label}：切り替えは2択（{e['swTexts']}）で、「町丁目の比較」はその外（上段のボタンは {e['topBtnIds']}）、文言「町丁目の比較」、キー 3、class=aux-view",
       e["swIds"] == ["btn-overview", "btn-subjective"] and e["swTexts"] == ["俯瞰視点", "主観視点"] and not e["auxInSwitch"] and e["auxParentTop"]
       and e["topBtnIds"] == ["btn-overview", "btn-subjective", "btn-blocks"] and e["auxText"] == "町丁目の比較" and e["auxKbd"] == "3" and e["auxDataView"] == "blocks" and "aux-view" in e["auxClass"].split(), e)
    want = ["true" if v == view else "false" for v in ("overview", "subjective", "blocks")]
    ok(f"{tag} {label}：aria-pressed は表示中の視点だけ true（俯瞰・主観・町丁目の比較の順に {e['pressed']}）", e["pressed"] == want and e["view"] == view and e["bodyView"] == view, e)
    right_edge = t["r"] - e["padR"]
    if wide:
        # 幅 1280px 以上：タイトル・切り替え・問い・右端のボタンが1行。800〜1279px は問いが次の行に折り返す（右端のボタンは問いの行の右端）
        if w >= 1280:
            ok(f"{tag} {label}：右端のボタンは上段の右端（右 {aux['r']:.0f} / {right_edge:.0f}）で、切り替えと同じ行、問いの右、切り替えと離れている（間 {aux['l'] - sw['r']:.0f}px）",
               abs(aux["r"] - right_edge) <= 1 and abs(cy(aux) - cy(sw)) <= 2 and aux["l"] >= qr["r"] - 0.5 and aux["l"] - sw["r"] >= 40, e)
            one = view != "subjective" or w >= 1600
            ok(f"{tag} {label}：上段は1行（タイトル・切り替え・右端のボタンが同じ行。問いの高さ {qr['h']:.0f}px" + ("）" if one else "。主観視点は言いかえの添え書きが入るので、1280px では問いだけ問いの行の中で2行）"),
               abs(cy(h1) - cy(sw)) <= 2 and h1["h"] < 40 and ((qr["h"] <= 1.6 * e["qLineH"] and t["h"] <= 76) if one else (qr["h"] <= 2.2 * e["qLineH"] and t["h"] <= 90)), e)
        else:
            ok(f"{tag} {label}：幅 {w}px：問いが次の行に折り返す幅。右端のボタンは上段の右端（{aux['r']:.0f} / {right_edge:.0f}）で、問いの右、切り替えと重ならない。タイトルと切り替えは同じ行",
               abs(aux["r"] - right_edge) <= 1 and aux["l"] >= qr["r"] - 0.5 and (aux["t"] >= sw["b"] - 0.5 or aux["l"] - sw["r"] >= 40) and abs(cy(h1) - cy(sw)) <= 2, e)
    else:
        ok(f"{tag} {label}：幅 {w}px：右端のボタンは切り替えの次の行（{sw['b']:.0f} <= {aux['t']:.0f}）、問いの行の前（{aux['b']:.0f} <= {qr['t']:.0f}）、右寄せ",
           aux["t"] >= sw["b"] - 0.5 and aux["b"] <= qr["t"] + 0.5 and abs(aux["r"] - right_edge) <= 1, e)
        ok(f"{tag} {label}：幅 {w}px：上段は崩れずに折り返す（タイトルは1行、横にはみ出さない）", h1["h"] < 40 and h1["b"] <= sw["t"] + 0.5 and e["overflowX"] <= 0 and e["inView"], e)
    ok(f"{tag} {label}：右端のボタンは切り替えより一段小さい（文字 {e['auxFs']:.0f}px、高さ {aux['h']:.0f}px < {e['swBtn']['h']:.0f}px）"
       + (f"で、切り替えの文字 {e['swFs']:.0f}px より小さい" if wide else ""),
       e["auxFs"] == 16 and (e["auxFs"] < e["swFs"] if wide else e["auxFs"] <= e["swFs"]) and aux["h"] < e["swBtn"]["h"], e)
    if view != "blocks":
        ok(f"{tag} {label}：右端のボタンは枠線だけ（地は透明 {e['auxBg']}、枠 {e['auxBorderW']:.0f}px < 切り替えの枠 {e['swBorderW']:.0f}px、角の丸みが切り替えと違う）",
           e["auxBg"] in ("rgba(0, 0, 0, 0)", "transparent") and e["auxBorderW"] == 1 and e["auxBorderW"] < e["swBorderW"] and e["auxRadius"] != e["swRadius"], e)


def check_top(p):
    """上段：2択、右端のボタンの位置と見た目、aria-pressed、1・2・3 キー、もう一度押すと入る前の視点に戻る。画面 1600×900・1280×720・390×844、幅 799px・800px の境"""
    for w, h, tag in ((1600, 900, "top-pc"), (1280, 720, "top-md"), (390, 844, "top-sp"), (799, 900, "top-799"), (800, 900, "top-800")):
        b, page, reqs = open_page(p, w, h, tag)

        def st():
            return page.evaluate("[KotoApp.state.view, document.body.dataset.view, ['btn-overview', 'btn-subjective', 'btn-blocks'].map((i) => document.getElementById(i).getAttribute('aria-pressed')).join(',')]")

        def settle(ms=700):
            page.wait_for_timeout(ms)

        def is_view(label, view):
            got = st()
            want = {"overview": "true,false,false", "subjective": "false,true,false", "blocks": "false,false,true"}[view]
            ok(f"{tag} {label}：{view}（aria-pressed は俯瞰・主観・町丁目の比較の順に {got[2]}）", got[0] == view and got[1] == view and got[2] == want, got)

        top_layout(page, tag, "俯瞰視点の上段", w, "overview")
        page.screenshot(path=SHOTS + f"{tag}-overview.png", clip={"x": 0, "y": 0, "width": w, "height": page.evaluate("Math.ceil(document.querySelector('.top').getBoundingClientRect().bottom) + 8")})
        # 右端のボタンを押す → もう一度押す（俯瞰から入った）
        page.click("#btn-blocks"); settle(900)
        is_view("俯瞰から右端のボタン", "blocks")
        check_no_mode(page, tag, "町丁目の比較", "blocks")
        top_layout(page, tag, "町丁目の比較の上段", w, "blocks")
        page.click("#btn-blocks"); settle(900)
        is_view("もう一度押す（俯瞰から入った）", "overview")
        # 主観視点（東雲一丁目）から
        page.keyboard.press("2"); settle()
        page.click("#subj-presets button:has-text('東雲一丁目')"); settle(1100)
        is_view("主観視点（東雲一丁目）", "subjective")
        pt0 = page.evaluate("KotoApp.state.point")
        top_layout(page, tag, "主観視点の上段", w, "subjective")
        page.evaluate("window.scrollTo(0, 0)")      # 幅 800px 未満では、地点を選んだあと見出しの数字（と円との比較の文）が画面に入るまでスクロールしているので、上段が見える位置に戻す
        page.screenshot(path=SHOTS + f"{tag}-subjective.png", clip={"x": 0, "y": 0, "width": w, "height": page.evaluate("Math.ceil(document.querySelector('.top').getBoundingClientRect().bottom) + 8")})
        page.click("#btn-blocks"); settle(900)
        is_view("主観から右端のボタン", "blocks")
        page.click("#btn-blocks"); settle(900)
        is_view("もう一度押す（主観から入った）", "subjective")
        ok(f"{tag} 主観視点に戻っても地点は東雲一丁目のまま", page.evaluate("KotoApp.state.point") == pt0 and pt0["preset"] == "東雲一丁目", pt0)
        # キー
        page.keyboard.press("1"); settle()
        is_view("キー 1", "overview")
        page.keyboard.press("3"); settle(900)
        is_view("キー 3（俯瞰から）", "blocks")
        page.keyboard.press("3"); settle(900)
        is_view("キー 3 をもう一度（俯瞰から入った）", "overview")
        page.keyboard.press("2"); settle()
        is_view("キー 2", "subjective")
        page.keyboard.press("3"); settle(900)
        is_view("キー 3（主観から）", "blocks")
        page.keyboard.press("3"); settle(900)
        is_view("キー 3 をもう一度（主観から入った）", "subjective")
        # 町丁目の比較から切り替えのどちらかを押すと、その視点へ
        page.keyboard.press("3"); settle(900)
        page.click("#btn-overview"); settle()
        is_view("町丁目の比較で切り替えの「俯瞰視点」", "overview")
        page.keyboard.press("3"); settle(900)
        page.click("#btn-subjective"); settle()
        is_view("町丁目の比較で切り替えの「主観視点」", "subjective")
        ok(f"{tag} 外部サーバーへの通信なし", all(u.startswith(BASE) for u in reqs), [u for u in reqs if not u.startswith(BASE)])
        b.close()


def data_checks():
    """上の N_FAC などが、配信している facilities.json の中身と一致していること（期待値を直し忘れていないか）。"""
    with open(ROOT + "site/data/koto/facilities.json", encoding="utf-8") as fp:
        fac = json.load(fp)
    ok(f"facilities.json：{N_FAC} 件、id は 1 から順の連番", len(fac) == N_FAC and [f["id"] for f in fac] == list(range(1, N_FAC + 1)), len(fac))
    ok(f"facilities.json：教育は {N_EDU} 件、教育を除くと {N_FAC_WITHOUT_EDU} 件", sum(f["cat"] == "教育" for f in fac) == N_EDU and sum(f["cat"] != "教育" for f in fac) == N_FAC_WITHOUT_EDU)


with sync_playwright() as p:
    data_checks()
    static_checks()
    check_computing(p)
    check_motion(p)
    check_top(p)
    run(p, 1600, 900, "pc", True)
    run_md(p)
    run(p, 390, 844, "sp", True)
    check_panel(p, 1600, 900, "pc8")
    check_panel(p, 1280, 720, "md8")
    check_panel(p, 390, 844, "sp8")

print("CONSOLE/NETWORK ISSUES:", json.dumps(issues, ensure_ascii=False))
ok("コンソールのエラー・警告、通信の失敗がない", not issues, issues)
fails = [c for c in checks if not c[1]]
print("checks:", len(checks), "fail:", len(fails))
for f in fails:
    print("  FAIL:", f)
sys.exit(1 if fails else 0)
