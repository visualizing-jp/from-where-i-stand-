#!/usr/bin/env node
/*
 * walk.js の出力を verify_py.py と同じ形の JSON に書き出す。
 * 使う関数: graph.locate / graph.reachFrom / KotoWalk.facilityMetersFromDist / snapFacilities /
 *           buildGrid / gridReach / countReach / shareBelow / weightsFor（と distM、円の判定用）
 * 年代別（8〜11）: weightsFor(grid, gridReach.ok, 町丁目ごとの age の値)、weightsFor に pop を渡した結果、
 *           大区分「子育て」だけの施設マスクで countReach、shareBelow に年代別の重みを渡す
 * 町丁目ごと（12）: KotoWalk.blockStats(grid, gridReach.ok, countReach(…), 町丁目の数) を、全大区分・5/10/15分と
 *           大区分「子育て」だけ・10分の4通りで書き出す（NaN は JSON では null になる）
 * 車の物差し（13）: 江東区の walk.json に、辺の番号を 3 で割った余り 0・1・2 で時速 40・30・20 km の所要時間 t を付けた
 *           合成のネットワーク（t = max(1, 四捨五入(d × 3.6 ÷ 時速))、整数で計算）を createGraph(net, {refLat, accessMPerSec: 20 km/h, snapMaxM: 300})
 *           に渡し、locate（offsetCost）/ reachFrom / facilityCostFromDist / snapFacilities / gridReach / countReach を秒の単位で呼ぶ（上限 3・5 分）
 * 使い方: node scripts/verify/dump_js.js [出力パス]
 */
'use strict';
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..', '..');
const KW = require(path.join(root, 'site', 'walk.js'));
const outPath = process.argv[2] || path.join(root, 'scripts', 'verify', 'out', 'js.json');

const read = (f) => JSON.parse(fs.readFileSync(path.join(root, 'site', 'data', 'koto', f), 'utf8'));
const city = read('city.json');
const REF_LAT = city.lat0;      // 距離の換算に使う緯度。walk.js の createGraph・buildGrid・distM に渡す
const walk = read('walk.json');
const facs = read('facilities.json');
const blocks = read('blocks.geojson');

const ORIGIN_BLOCKS = ['亀戸二丁目', '大島六丁目', '北砂五丁目', '東陽四丁目', '門前仲町一丁目',
  '南砂二丁目', '豊洲五丁目', '東雲一丁目', '有明一丁目'];
const POINT = { name: '経度139.81088・緯度35.66534', lon: 139.81088, lat: 35.66534 };
const MINUTES = [5, 10, 15];
const SPEED = city.travel.mPerMin;
const GRID_MAX_M = 1200;
const EXT_MARGIN_M = 2.0;
const EXT_M = GRID_MAX_M + EXT_MARGIN_M;

const finiteOrNull = (x) => (Number.isFinite(x) ? x : null);

const graph = KW.createGraph(walk, { refLat: REF_LAT });
const snap = KW.snapFacilities(graph, facs);

// ---- 7: 施設の候補ノード（CSR を施設ごとの配列にほどく） ----
const facCand = { ids: facs.map((f) => f.id), nodes: [], offsetM: [] };
for (let i = 0; i < facs.length; i++) {
  const nodes = [], offs = [];
  for (let k = snap.start[i]; k < snap.start[i + 1]; k++) { nodes.push(snap.node[k]); offs.push(snap.offsetM[k]); }
  facCand.nodes.push(nodes);
  facCand.offsetM.push(offs);
}

// ---- 地点 ----
const pts = ORIGIN_BLOCKS.map((name) => {
  const hits = [];
  blocks.features.forEach((f, i) => { if (f.properties.name === name) hits.push(i); });
  if (hits.length !== 1) throw new Error('町丁目名が一意でない: ' + name + ' ' + hits);
  const p = blocks.features[hits[0]].properties;
  return { name, block: hits[0], lon: Number(p.cx), lat: Number(p.cy) };
});
pts.push({ name: POINT.name, block: null, lon: POINT.lon, lat: POINT.lat });

const origins = [];
const walkExt = {};
const circleExt = {};
for (const pt of pts) {
  const loc = graph.locate(pt.lon, pt.lat);                 // 候補ノードと直線距離（この呼び出しの結果は後で使い回さない）
  const nodes = Array.from(loc.nodes);
  const offs = Array.from(loc.offsetM);
  const o = { name: pt.name, block: pt.block, lon: pt.lon, lat: pt.lat, nodes, offsetM: offs,
    d0: finiteOrNull(loc.nearestM), walk: {}, circle: {}, walkM: {} };

  // 診断用: 上限 + 2 m まで歩く距離を記録
  const ext = {};
  if (nodes.length > 0) {
    const r = graph.reachFrom(loc, EXT_M);
    const m = KW.facilityMetersFromDist(snap, r.dist, EXT_M);
    for (let i = 0; i < facs.length; i++) if (Number.isFinite(m[i])) ext[facs[i].id] = m[i];
  }
  walkExt[pt.name] = ext;

  const cext = {};
  for (let i = 0; i < facs.length; i++) {
    const d = KW.distM(pt.lon, pt.lat, facs[i].lon, facs[i].lat, REF_LAT);
    if (d <= EXT_M) cext[facs[i].id] = d;
  }
  circleExt[pt.name] = cext;

  for (const min of MINUTES) {
    const lim = min * SPEED;
    // 分数ごとに、その上限で探索し直して集合と距離を取る（診断用の拡張距離とは別の呼び出し）
    const ids = [];
    const wm = {};
    if (nodes.length > 0) {
      const r = graph.reachFrom(loc, lim);
      const m = KW.facilityMetersFromDist(snap, r.dist, lim);
      for (let i = 0; i < facs.length; i++) if (Number.isFinite(m[i])) { ids.push(facs[i].id); wm[facs[i].id] = m[i]; }
    }
    o.walk[String(min)] = ids.sort((a, b) => a - b);
    o.walkM[String(min)] = wm;
    const cids = [];
    for (let i = 0; i < facs.length; i++) {
      if (KW.distM(pt.lon, pt.lat, facs[i].lon, facs[i].lat, REF_LAT) <= lim) cids.push(facs[i].id);
    }
    o.circle[String(min)] = cids.sort((a, b) => a - b);
  }
  origins.push(o);
}

// ---- 4: 格子 ----
const grid = KW.buildGrid(blocks, city.gridStepM, { refLat: REF_LAT });
const n = grid.lon.length;

// ---- 5: 格子点ごとの届く施設 ----
const gr = KW.gridReach(graph, snap, grid, GRID_MAX_M);        // 公式（上限 1200 m）
const grExt = KW.gridReach(graph, snap, grid, EXT_M);          // 診断用（上限 1202 m）
let wsum = 0;
for (let i = 0; i < n; i++) wsum += gr.weight[i];
const mask = new Uint8Array(facs.length).fill(1);
const counts = {};
for (const min of MINUTES) counts[String(min)] = Array.from(KW.countReach(gr, mask, min * SPEED));
const gridFac = [];
for (let i = 0; i < n; i++) {
  const lst = [];
  for (let k = grExt.start[i]; k < grExt.start[i + 1]; k++) lst.push([facs[grExt.fac[k]].id, Math.round(grExt.m[k] * 1e4) / 1e4]);
  gridFac.push(lst);
}

// ---- 6: 割合（人口基準は gridReach.weight、面積基準は gridReach.ok） ----
const areaW = Float64Array.from(gr.ok, (x) => (x ? 1 : 0));
const share = {};
for (const o of origins) {
  share[o.name] = {};
  for (const min of MINUTES) {
    const v = o.walk[String(min)].length;
    const c = Int32Array.from(counts[String(min)]);
    const p = KW.shareBelow(c, gr.weight, v);
    const a = KW.shareBelow(c, areaW, v);
    share[o.name][String(min)] = { value: v, p_below: p.below, p_equal: p.equal, a_below: a.below, a_equal: a.equal };
  }
}

// ---- 8: 年代ごとの格子点の重み（weightsFor） ----
const AGE_KEYS = ['u15', 'a15_64', 'a65', 'a75'];
const CHILDCARE_CAT = '子育て';
const blockAge = {};
for (const k of AGE_KEYS) blockAge[k] = blocks.features.map((f) => f.properties.age[k]);
const blockPop = blocks.features.map((f) => f.properties.pop);
const sumOf = (a) => { let s = 0; for (let i = 0; i < a.length; i++) s += a[i]; return s; };
const ageW = {}, ageWSum = {}, ageBlockSum = {};
for (const k of AGE_KEYS) {
  ageW[k] = KW.weightsFor(grid, gr.ok, blockAge[k]);
  ageWSum[k] = sumOf(ageW[k]);
  ageBlockSum[k] = blockAge[k].reduce((a, b) => a + b, 0);
}
// ---- 11: pop を渡した結果（gridReach.weight に一致するはず） ----
const popW = KW.weightsFor(grid, gr.ok, blockPop);

// ---- 8 補足: ok=1 の点が1つもない町丁目の分岐（実データでは0件のため、ok を書き換えて通す） ----
// 格子点が3つ以上ある町丁目のうち番号の小さい2つを選び、1つ目は全点 ok=0、2つ目は最初の1点だけ ok=1
const blockPts = new Map();
for (let i = 0; i < n; i++) blockPts.set(grid.block[i], (blockPts.get(grid.block[i]) || 0) + 1);
const big = Array.from(blockPts.entries()).filter(([, c]) => c >= 3).map(([b]) => b).sort((a, b) => a - b);
const synBa = big[0], synBb = big[1];
const synOk = new Uint8Array(gr.ok);
let seenB = false;
for (let i = 0; i < n; i++) {
  if (grid.block[i] === synBa) synOk[i] = 0;
  else if (grid.block[i] === synBb) { synOk[i] = seenB ? 0 : 1; seenB = true; }
}
const synthetic = { blocks: [synBa, synBb], ok: Array.from(synOk),
  weights: { u15: Array.from(KW.weightsFor(grid, synOk, blockAge.u15)), a75: Array.from(KW.weightsFor(grid, synOk, blockAge.a75)) },
  pop: Array.from(KW.weightsFor(grid, synOk, blockPop)) };

// ---- 9, 10: 年代別の割合（全施設）と、大区分「子育て」だけの数え直し ----
const ccMask = Uint8Array.from(facs, (f) => (f.cat === CHILDCARE_CAT ? 1 : 0));
const ccIds = new Set(facs.filter((f) => f.cat === CHILDCARE_CAT).map((f) => f.id));
const ccCounts = {};
for (const min of MINUTES) ccCounts[String(min)] = Array.from(KW.countReach(gr, ccMask, min * SPEED));
const wBy = { all: gr.weight };
for (const k of AGE_KEYS) wBy[k] = ageW[k];
const shareAge = {}, shareCc = {};
for (const o of origins) {
  shareAge[o.name] = {}; shareCc[o.name] = {};
  for (const min of MINUTES) {
    const v = o.walk[String(min)].length;
    const c = Int32Array.from(counts[String(min)]);
    const ra = { value: v };
    for (const k of AGE_KEYS) ra[k] = KW.shareBelow(c, wBy[k], v);
    shareAge[o.name][String(min)] = ra;
    const vc = o.walk[String(min)].filter((id) => ccIds.has(id)).length;
    const cm = Int32Array.from(ccCounts[String(min)]);
    const rc = { value: vc };
    for (const k of ['all', ...AGE_KEYS]) rc[k] = KW.shareBelow(cm, wBy[k], vc);
    shareCc[o.name][String(min)] = rc;
  }
}

// ---- 12: 町丁目ごとの集計（blockStats） ----
const nBlocks = blocks.features.length;
const bsConds = MINUTES.map((m) => ({ key: 'all_' + m, cat: 'all', minutes: m, c: Int32Array.from(counts[String(m)]) }))
  .concat([{ key: CHILDCARE_CAT + '_10', cat: CHILDCARE_CAT, minutes: 10, c: Int32Array.from(ccCounts['10']) }]);
const blockStatsOut = { names: blocks.features.map((f) => f.properties.name), conditions: {} };
for (const cd of bsConds) {
  // 公開関数どおり、countReach の結果をそのまま渡す（counts を配列に写した値ではなく、毎回 countReach を呼び直す）
  const fm = cd.cat === 'all' ? mask : ccMask;
  const cr = KW.countReach(gr, fm, cd.minutes * SPEED);
  const bs = KW.blockStats(grid, gr.ok, cr, nBlocks);
  blockStatsOut.conditions[cd.key] = { cat: cd.cat, minutes: cd.minutes,
    n: Array.from(bs.n), min: Array.from(bs.min, finiteOrNull), median: Array.from(bs.median, finiteOrNull), max: Array.from(bs.max, finiteOrNull) };
}

// ---- 13: 車の物差し（合成のネットワーク） ----
const CAR_KMH_BY_MOD3 = [40, 30, 20];
const CAR_ACCESS_KMH = 20;
const CAR_ACCESS_M_PER_SEC = CAR_ACCESS_KMH * 1000 / 3600;
const CAR_SNAP_MAX_M = 300;
const CAR_MINUTES = [3, 5];
const CAR_MAX_S = 300;
const CAR_EXT_S = CAR_MAX_S + 2.0;
const carT = [];
for (let i = 0; i < walk.e.length / 3; i++) {
  const d = walk.e[3 * i + 2];
  const v = CAR_KMH_BY_MOD3[i % 3];
  const num = d * 36, den = v * 10;                   // d × 3.6 ÷ v を、整数で四捨五入
  const x = 2 * num + den;
  carT.push(Math.max(1, (x - (x % (2 * den))) / (2 * den)));
}
const net = Object.assign({}, walk, { t: carT });
const gCar = KW.createGraph(net, { refLat: REF_LAT, accessMPerSec: CAR_ACCESS_M_PER_SEC, snapMaxM: CAR_SNAP_MAX_M });
if (gCar.costUnit !== 'seconds') throw new Error('costUnit が seconds ではない: ' + gCar.costUnit);
const snapCar = KW.snapFacilities(gCar, facs);
const carFac = { ids: facs.map((f) => f.id), nodes: [], offsetCost: [] };
for (let i = 0; i < facs.length; i++) {
  const nodes = [], offs = [];
  for (let k = snapCar.start[i]; k < snapCar.start[i + 1]; k++) { nodes.push(snapCar.node[k]); offs.push(snapCar.offsetCost[k]); }
  carFac.nodes.push(nodes);
  carFac.offsetCost.push(offs);
}
const carOrigins = [];
for (const pt of pts) {
  const loc = gCar.locate(pt.lon, pt.lat);
  const o = { name: pt.name, nodes: Array.from(loc.nodes), offsetM: Array.from(loc.offsetM), offsetCost: Array.from(loc.offsetCost),
    d0: finiteOrNull(loc.nearestM), time_ext: {}, reach: {}, time: {} };
  if (loc.nodes.length > 0) {
    const r = gCar.reachFrom(loc, CAR_EXT_S);
    const tm = KW.facilityCostFromDist(snapCar, r.dist, CAR_EXT_S);
    for (let i = 0; i < facs.length; i++) if (Number.isFinite(tm[i])) o.time_ext[facs[i].id] = tm[i];
  }
  for (const min of CAR_MINUTES) {
    const lim = min * 60;
    const ids = [], tt = {};
    if (loc.nodes.length > 0) {
      const r = gCar.reachFrom(loc, lim);
      const tm = KW.facilityCostFromDist(snapCar, r.dist, lim);
      for (let i = 0; i < facs.length; i++) if (Number.isFinite(tm[i])) { ids.push(facs[i].id); tt[facs[i].id] = tm[i]; }
    }
    o.reach[String(min)] = ids.sort((a, b) => a - b);
    o.time[String(min)] = tt;
  }
  carOrigins.push(o);
}
const grCar = KW.gridReach(gCar, snapCar, grid, CAR_MAX_S);
const grCarExt = KW.gridReach(gCar, snapCar, grid, CAR_EXT_S);
if (grCar.maxCost !== CAR_MAX_S || grCar.maxM !== CAR_MAX_S) throw new Error('gridReach の maxCost・maxM が上限と違う');
const carCounts = {};
for (const min of CAR_MINUTES) carCounts[String(min)] = Array.from(KW.countReach(grCar, mask, min * 60));
const carGridFac = [];
for (let i = 0; i < n; i++) {
  const lst = [];
  for (let k = grCarExt.start[i]; k < grCarExt.start[i + 1]; k++) lst.push([facs[grCarExt.fac[k]].id, Math.round(grCarExt.m[k] * 1e4) / 1e4]);
  carGridFac.push(lst);
}
const carTBy = [0, 1, 2].map((k) => { let s = 0; for (let i = k; i < carT.length; i += 3) s += carT[i]; return s; });
const car = {
  rule: { kmh_by_mod3: CAR_KMH_BY_MOD3, access_kmh: CAR_ACCESS_KMH, access_m_per_sec: gCar.accessMPerSec, snap_max_m: gCar.snapMaxM,
    minutes: CAR_MINUTES, max_s: CAR_MAX_S, ext_s: CAR_EXT_S },
  t_count: carT.length, t_sum: carT.reduce((a, b) => a + b, 0), t_sum_by_mod3: carTBy, t_ones: carT.filter((x) => x === 1).length,
  fac: carFac, origins: carOrigins,
  grid: { n, ok: Array.from(grCar.ok), counts: carCounts, fac: carGridFac },
};

const out = {
  impl: 'js',
  constants: { M_PER_DEG_LON: KW.mPerDegLon(REF_LAT), M_PER_DEG_LAT: KW.M_PER_DEG_LAT, SPEED },
  fac: facCand,
  origins,
  walk_ext: walkExt,
  circle_ext: circleExt,
  grid: { n, lon: Array.from(grid.lon), lat: Array.from(grid.lat), block: Array.from(grid.block),
    ok: Array.from(gr.ok), weight: Array.from(gr.weight), gweight: Array.from(grid.weight), weight_sum: wsum },
  grid_counts: counts,
  grid_fac: gridFac,
  share,
  age: { weights: Object.fromEntries(AGE_KEYS.map((k) => [k, Array.from(ageW[k])])), weight_sum: ageWSum, block_sum: ageBlockSum,
    pop_weights: Array.from(popW), pop_weight_sum: sumOf(popW), synthetic, share: shareAge,
    childcare: { n_facilities: ccIds.size, counts: ccCounts, share: shareCc } },
  block_stats: blockStatsOut,
  car,
};
fs.mkdirSync(path.dirname(outPath), { recursive: true });
fs.writeFileSync(outPath, JSON.stringify(out));
console.log('nodes', graph.nodeCount, 'facilities', facs.length, 'grid points', n, 'ok=1', Array.from(gr.ok).reduce((a, b) => a + b, 0), 'weight sum', wsum);
console.log('age weight sums', JSON.stringify(ageWSum), 'block sums', JSON.stringify(ageBlockSum), 'pop-weights sum', sumOf(popW), 'childcare facilities', ccIds.size);
console.log('13 car: t edges', car.t_count, 't sum', car.t_sum, 't=1 edges', car.t_ones, 'grid ok=1', car.grid.ok.reduce((a, b) => a + b, 0));
for (const o of carOrigins) console.log('  ', o.name, 'cands', o.nodes.length, 'reach', CAR_MINUTES.map((m) => o.reach[String(m)].length));
for (const o of origins) {
  console.log(o.name, 'cands', o.nodes.length, 'd0', o.d0 === null ? null : o.d0.toFixed(2),
    'walk', MINUTES.map((m) => o.walk[String(m)].length), 'circle', MINUTES.map((m) => o.circle[String(m)].length));
}
