'use strict';
// site/walk.js のテスト（node:test）。実行: node --test tests/

const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const WALK_PATH = path.join(__dirname, '..', 'site', 'walk.js');
const BLOCKS_PATH = path.join(__dirname, '..', 'site', 'data', 'koto', 'blocks.geojson');
const KotoWalk = require(WALK_PATH);
const { M_PER_DEG_LON, M_PER_DEG_LAT } = KotoWalk;

// ------------------------------------------------------------------ 補助

/** 乱数（mulberry32）。結果を毎回同じにする。 */
function rng(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const LON0 = 139.74;
const LAT0 = 35.57;
const Q = 0.000001;

/** 原点（LON0, LAT0）からの東・北へのメートルを、経度緯度にする。 */
function mToLonLat(x, y) {
  return { lon: LON0 + x / M_PER_DEG_LON, lat: LAT0 + y / M_PER_DEG_LAT };
}

/** メートル座標のノードと、[u, v, デシメートル] の辺から walk.json の形を作る。 */
function makeWalkJson(nodesM, edgesDm) {
  const xy = [];
  for (const [x, y] of nodesM) {
    xy.push(Math.round(x / M_PER_DEG_LON / Q), Math.round(y / M_PER_DEG_LAT / Q));
  }
  const e = [];
  for (const [u, v, d] of edgesDm) e.push(u, v, d);
  return { lon0: LON0, lat0: LAT0, q: Q, xy, e };
}

function deepFreeze(obj) {
  if (obj && typeof obj === 'object' && !Object.isFrozen(obj)) {
    Object.freeze(obj);
    for (const k of Object.keys(obj)) deepFreeze(obj[k]);
  }
  return obj;
}

/** 平面上の乱数点を、近い点 k 個と結んだ無向グラフ（辺の長さはデシメートル）。 */
function randomGeometric(n, sizeM, k, seed) {
  const r = rng(seed);
  const nodes = [];
  for (let i = 0; i < n; i++) nodes.push([r() * sizeM, r() * sizeM]);
  const seen = new Set();
  const edges = [];
  for (let i = 0; i < n; i++) {
    const order = [];
    for (let j = 0; j < n; j++) if (j !== i) order.push(j);
    const d2 = (j) => (nodes[j][0] - nodes[i][0]) ** 2 + (nodes[j][1] - nodes[i][1]) ** 2;
    order.sort((a, b) => d2(a) - d2(b));
    for (let t = 0; t < k; t++) {
      const j = order[t];
      const u = Math.min(i, j);
      const v = Math.max(i, j);
      const key = u * n + v;
      if (seen.has(key)) continue;
      seen.add(key);
      // 直線距離に乱数で少し足して、辺ごとに長さを変える
      const dm = Math.max(1, Math.round(Math.sqrt(d2(j)) * 10 * (1 + 0.3 * r())));
      edges.push([u, v, dm]);
    }
  }
  return { nodes, edges };
}

/** 素朴な Dijkstra（配列を毎回走査する）。上限なしで全ノードの距離を返す。 */
function naiveDijkstra(n, edges, src) {
  const adj = Array.from({ length: n }, () => []);
  for (const [u, v, dd] of edges) {
    adj[u].push([v, dd / 10]);
    adj[v].push([u, dd / 10]);
  }
  const dist = new Array(n).fill(Infinity);
  const done = new Array(n).fill(false);
  dist[src] = 0;
  for (let it = 0; it < n; it++) {
    let best = -1;
    for (let i = 0; i < n; i++) {
      if (!done[i] && dist[i] < Infinity && (best < 0 || dist[i] < dist[best])) best = i;
    }
    if (best < 0) break;
    done[best] = true;
    for (const [w, len] of adj[best]) {
      if (dist[best] + len < dist[w]) dist[w] = dist[best] + len;
    }
  }
  return dist;
}

function assertClose(actual, expected, tol, msg) {
  assert.ok(Math.abs(actual - expected) <= tol, `${msg || ''} 期待 ${expected} 実際 ${actual} (許容 ${tol})`);
}

// 距離の式どおりの総当たりで、地点の候補ノードを求める（walk.js の locate とは別の実装）。
// 返す値：{nodes: [[ノード, 直線距離], ...近い順], d0}。d0 > 150 のとき nodes は空、d0 = Infinity。
function bruteLocate(g, lon, lat) {
  const all = [];
  let d0 = Infinity;
  for (let i = 0; i < g.nodeCount; i++) {
    const d = KotoWalk.distM(lon, lat, g.lon(i), g.lat(i));
    all.push([i, d]);
    if (d < d0) d0 = d;
  }
  if (!(d0 <= 150)) return { nodes: [], d0: Infinity };
  const radius = Math.min(d0 + 20, 150);
  const nodes = all.filter(([, d]) => d <= radius).sort((a, b) => a[1] - b[1] || a[0] - b[0]);
  return { nodes, d0 };
}

/** 1つのノードだけを始点にする loc（reachFrom に渡す）。 */
function loc1(node, offsetM) {
  return { nodes: Int32Array.of(node), offsetM: Float32Array.of(offsetM || 0), nearestM: offsetM || 0 };
}

/** 全点対最短距離（Floyd–Warshall、m）。 */
function allPairs(n, edges) {
  const D = Array.from({ length: n }, () => new Float64Array(n).fill(Infinity));
  for (let i = 0; i < n; i++) D[i][i] = 0;
  for (const [u, v, dd] of edges) {
    if (dd / 10 < D[u][v]) { D[u][v] = dd / 10; D[v][u] = dd / 10; }
  }
  for (let k = 0; k < n; k++) {
    const Dk = D[k];
    for (let i = 0; i < n; i++) {
      const dik = D[i][k];
      if (dik === Infinity) continue;
      const Di = D[i];
      for (let j = 0; j < n; j++) {
        const t = dik + Dk[j];
        if (t < Di[j]) Di[j] = t;
      }
    }
  }
  return D;
}

/** 仕様の式をそのまま書いた素朴な実装：min over (a ∈ 出発点の候補, b ∈ 施設の候補) [ 直線距離(O,a) + 道沿い(a,b) + 直線距離(b,F) ]。 */
function naiveWalk(D, candO, candF) {
  let best = Infinity;
  for (const [a, da] of candO) {
    for (const [b, db] of candF) {
      const t = da + D[a][b] + db;
      if (t < best) best = t;
    }
  }
  return best;
}

// ------------------------------------------------------------------ 手計算できる合成グラフ（川と橋）
//
//   左岸 L0..L3 = ノード 0..3、座標 (0, 0), (0,100), (0,200), (0,300)、各 100 m
//   右岸 R0..R3 = ノード 4..7、座標 (60,0), (60,100), (60,200), (60,300)、各 100 m
//   橋 L0-R0 だけ（60 m）。川は x = 0 と x = 60 のあいだ。
//   X = ノード 8、座標 (500, 500)、どことも結ばれていない。
//
//   L3 と R3 は直線で 60 m だが、道沿いは 300 + 60 + 300 = 660 m。

function synthetic() {
  const nodesM = [
    [0, 0], [0, 100], [0, 200], [0, 300],
    [60, 0], [60, 100], [60, 200], [60, 300],
    [500, 500]
  ];
  const edges = [
    [0, 1, 1000], [1, 2, 1000], [2, 3, 1000],
    [4, 5, 1000], [5, 6, 1000], [6, 7, 1000],
    [0, 4, 600]
  ];
  return { nodesM, edges, json: makeWalkJson(nodesM, edges) };
}

// ------------------------------------------------------------------ 手計算できる合成グラフ（行き止まりの短い道と本通り）
//
//   本通り M0..M10 = ノード 0..10、座標 (50 i, 0)。となりどうし 50 m。
//   行き止まりの道：A = ノード 11、座標 (250, 30)、M5（250, 0）と 30 m。
//                   B = ノード 12、座標 (300, 30)、A と 50 m。B は行き止まりの先端。
//   B から本通りの M6（300, 0）へは、直線で 30 m だが、道沿いでは 50 + 30 + 50 = 130 m。
//
//   出発点 O = (300, 22)：B まで 8 m（最寄り）、M6 まで 22 m（8 + 20 = 28 以内）。A は 50.6 m、M5・M7 は 54.6 m で候補外。
//   → 候補は B（8 m）と M6（22 m）。最寄りの 1 ノード（B）だけに結びつけると、M7 までは 8 + 50 + 30 + 50 + 50 = 188 m、
//     候補ノード方式なら 22 + 50 = 72 m。

function deadEndStreet() {
  const nodesM = [];
  for (let i = 0; i <= 10; i++) nodesM.push([50 * i, 0]);
  nodesM.push([250, 30], [300, 30]);
  const edges = [];
  for (let i = 0; i < 10; i++) edges.push([i, i + 1, 500]);
  edges.push([5, 11, 300], [11, 12, 500]);
  return { nodesM, edges, json: makeWalkJson(nodesM, edges) };
}

const NODE_A = 11;
const NODE_B = 12;

test('distM と定数：データ契約の式どおり', () => {
  assert.equal(KotoWalk.SPEED_M_PER_MIN, 80);
  assert.equal(KotoWalk.SNAP_MAX_M, 150);
  assert.equal(KotoWalk.SNAP_MARGIN_M, 20);
  assert.equal(M_PER_DEG_LAT, 110940);
  assertClose(M_PER_DEG_LON, 111320 * Math.cos(35.65 * Math.PI / 180), 1e-9);
  assert.equal(KotoWalk.distM(139.7, 35.6, 139.7, 35.6), 0);
  // 東へ 0.001 度、北へ 0.002 度
  const expected = Math.hypot(0.001 * M_PER_DEG_LON, 0.002 * M_PER_DEG_LAT);
  assertClose(KotoWalk.distM(139.7, 35.6, 139.701, 35.602), expected, 1e-9);
});

test('公開関数：新しい関数がある。なくなった関数（reach、facilityMeters）はない', () => {
  const g = KotoWalk.createGraph(synthetic().json);
  for (const name of ['nearest', 'locate', 'reachFrom', 'reachedSegments']) assert.equal(typeof g[name], 'function', name);
  assert.equal(g.reach, undefined);
  assert.equal(KotoWalk.facilityMeters, undefined);
  assert.equal(typeof KotoWalk.facilityMetersFromDist, 'function');
});

test('合成グラフ（川）：ノード数・辺数・座標', () => {
  const s = synthetic();
  const g = KotoWalk.createGraph(s.json);
  assert.equal(g.nodeCount, 9);
  assert.equal(g.edgeCount, 7);
  for (let i = 0; i < 9; i++) {
    assert.equal(g.lon(i), LON0 + s.json.xy[2 * i] * Q);
    assert.equal(g.lat(i), LAT0 + s.json.xy[2 * i + 1] * Q);
  }
  // 量子化のずれは 0.1 m 未満
  assertClose(KotoWalk.distM(g.lon(3), g.lat(3), g.lon(7), g.lat(7)), 60, 0.2, 'L3-R3 の直線距離');
});

test('合成グラフ（川）：reachFrom の距離。橋をわたると遠く、上限を超えると Infinity', () => {
  const g = KotoWalk.createGraph(synthetic().json);
  const L3 = 3;

  let res = g.reachFrom(loc1(L3), 700);
  assert.ok(res.dist instanceof Float32Array);
  assert.ok(res.reached instanceof Int32Array);
  assert.deepEqual(Array.from(res.dist), [300, 200, 100, 0, 360, 460, 560, 660, Infinity]);
  assert.deepEqual(Array.from(res.reached), [3, 2, 1, 0, 4, 5, 6, 7]);
  // 直線では 60 m の R3 まで、道沿いでは 660 m
  assert.ok(res.dist[7] > 10 * KotoWalk.distM(g.lon(3), g.lat(3), g.lon(7), g.lat(7)));

  // 上限が 650 なら R3（660 m）は届かない
  res = g.reachFrom(loc1(L3), 650);
  assert.deepEqual(Array.from(res.dist), [300, 200, 100, 0, 360, 460, 560, Infinity, Infinity]);
  assert.deepEqual(Array.from(res.reached), [3, 2, 1, 0, 4, 5, 6]);

  // 上限ちょうどは含む
  res = g.reachFrom(loc1(L3), 660);
  assert.equal(res.dist[7], 660);
  assert.equal(res.reached.length, 8);

  // 上限 0 は始点だけ。99.9 でも始点だけ
  res = g.reachFrom(loc1(L3), 0);
  assert.deepEqual(Array.from(res.reached), [3]);
  assert.equal(res.dist[3], 0);
  assert.equal(res.dist.filter((x) => x === Infinity).length, 8);
  res = g.reachFrom(loc1(L3), 99.9);
  assert.deepEqual(Array.from(res.reached), [3]);

  // 右岸の R0 から：橋をわたって L0 は 60 m
  res = g.reachFrom(loc1(4), 100);
  assert.deepEqual(Array.from(res.reached), [4, 0, 5]);
  assert.deepEqual([res.dist[4], res.dist[0], res.dist[5], res.dist[1]], [0, 60, 100, Infinity]);

  // 孤立ノードから：自分だけ
  res = g.reachFrom(loc1(8), 1e9);
  assert.deepEqual(Array.from(res.reached), [8]);

  // 十分大きい上限でも孤立ノード X には届かない
  res = g.reachFrom(loc1(L3), 1e9);
  assert.equal(res.dist[8], Infinity);
  assert.equal(res.reached.length, 8);
});

test('reachFrom：始点の初期値は直線距離。上限を超える始点は使わない。前回の結果が残らない', () => {
  const g = KotoWalk.createGraph(synthetic().json);
  // 始点 L3 の初期値 40：R3 は 40 + 660 = 700
  let res = g.reachFrom(loc1(3, 40), 700);
  assert.deepEqual(Array.from(res.dist), [340, 240, 140, 40, 400, 500, 600, 700, Infinity]);
  assert.equal(g.reachFrom(loc1(3, 40), 699).dist[7], Infinity);
  // 初期値が上限を超えるなら、何も届かない
  res = g.reachFrom(loc1(3, 40), 39.9);
  assert.equal(res.reached.length, 0);
  assert.ok(Array.from(res.dist).every((x) => x === Infinity));

  // 複数の始点：L3（初期値 40）と R3（初期値 25）。R 側は 25 + 100 n、L 側は 40 + 100 n。橋まわりは R0 = 325、L0 = 340
  res = g.reachFrom({ nodes: Int32Array.of(3, 7), offsetM: Float32Array.of(40, 25), nearestM: 25 }, 400);
  assert.deepEqual(Array.from(res.dist), [340, 240, 140, 40, 325, 225, 125, 25, Infinity]);
  assert.deepEqual(Array.from(res.reached), [7, 3, 6, 2, 5, 1, 4, 0]);
  // 同じノードが2回あっても、小さいほうが使われる
  res = g.reachFrom({ nodes: Int32Array.of(3, 3), offsetM: Float32Array.of(40, 10), nearestM: 10 }, 100);
  assert.equal(res.dist[3], 10);
  assert.equal(res.dist[2], Infinity); // 10 + 100 = 110 > 100
  assert.equal(g.reachFrom({ nodes: Int32Array.of(3, 3), offsetM: Float32Array.of(40, 10), nearestM: 10 }, 120).dist[2], 110);

  // 前回の結果は残らない。dist は使い回し
  const first = g.reachFrom(loc1(3), 700);
  const dist1 = first.dist;
  const second = g.reachFrom(loc1(7), 150); // R3 から。R2(100) まで
  assert.equal(second.dist, dist1, '同じ配列を使い回す');
  assert.deepEqual(Array.from(second.dist), [Infinity, Infinity, Infinity, Infinity, Infinity, Infinity, 100, 0, Infinity]);
  assert.deepEqual(Array.from(second.reached), [7, 6]);

  // 候補なし・範囲外・不正な上限は、届いたノードなし
  const noLoc = [
    { nodes: new Int32Array(0), offsetM: new Float32Array(0), nearestM: Infinity },
    null
  ];
  for (const l of noLoc) {
    const r = g.reachFrom(l, 500);
    assert.equal(r.reached.length, 0);
    assert.ok(Array.from(r.dist).every((x) => x === Infinity));
  }
  assert.equal(g.reachFrom(loc1(3), -1).reached.length, 0);
  assert.equal(g.reachFrom(loc1(3), NaN).reached.length, 0);
  assert.throws(() => g.reachFrom(loc1(9), 500), RangeError);
  assert.throws(() => g.reachFrom(loc1(-1), 500), RangeError);
  // 例外のあとでも続けて使える（前回の結果が残らない）
  assert.deepEqual(Array.from(g.reachFrom(loc1(3), 100).reached), [3, 2]);
});

test('合成グラフ（川）：reachedSegments は両端が上限以内の辺だけ', () => {
  const g = KotoWalk.createGraph(synthetic().json);
  const { dist } = g.reachFrom(loc1(3), 650);
  const seg = g.reachedSegments(dist, 650);
  assert.ok(seg instanceof Float64Array);
  assert.equal(seg.length, 6 * 4);

  const findNode = (lon, lat) => {
    for (let i = 0; i < g.nodeCount; i++) if (g.lon(i) === lon && g.lat(i) === lat) return i;
    return -1;
  };
  const pairs = new Set();
  for (let s = 0; s < seg.length; s += 4) {
    const a = findNode(seg[s], seg[s + 1]);
    const b = findNode(seg[s + 2], seg[s + 3]);
    assert.ok(a >= 0 && b >= 0, '端点がノードの座標と一致する');
    pairs.add(Math.min(a, b) + '-' + Math.max(a, b));
  }
  assert.deepEqual([...pairs].sort(), ['0-1', '0-4', '1-2', '2-3', '4-5', '5-6']);
  // R2-R3 は R3 が上限の外なので入らない。L3-R3 の辺はそもそもない（川）。
  assert.ok(!pairs.has('6-7'));
  assert.ok(!pairs.has('3-7'));

  // 上限を大きくすると R2-R3 も入る（全部で 7 辺）
  const all = g.reachedSegments(g.reachFrom(loc1(3), 700).dist, 700);
  assert.equal(all.length, 7 * 4);
  // 何も届かないとき
  assert.equal(g.reachedSegments(g.reachFrom(loc1(8), 100).dist, 100).length, 0);
});

test('合成グラフ（行き止まり）：locate・reachFrom・facilityMetersFromDist を手計算と比べる', () => {
  const s = deadEndStreet();
  const g = KotoWalk.createGraph(s.json);
  assert.equal(g.nodeCount, 13);

  // 出発点 O = (300, 22)
  const o = mToLonLat(300, 22);
  const near = g.nearest(o.lon, o.lat);
  assert.equal(near.node, NODE_B, '最寄りは行き止まりの先端 B');
  assertClose(near.offsetM, 8, 0.3);

  const loc = g.locate(o.lon, o.lat);
  assert.ok(loc.nodes instanceof Int32Array && loc.offsetM instanceof Float32Array);
  assert.deepEqual(Array.from(loc.nodes), [NODE_B, 6], '候補は B（8 m）と M6（22 m）。A・M5・M7 は候補外');
  assertClose(loc.offsetM[0], 8, 0.3);
  assertClose(loc.offsetM[1], 22, 0.3);
  assertClose(loc.nearestM, 8, 0.3);
  assert.equal(loc.nearestM, near.offsetM);

  // 道沿いの距離（上限 800 m）。手計算：B = 8、M6 = 22、A = 8 + 50 = 58、M5 = M7 = 22 + 50 = 72、M4 = M8 = 122、M0 = 22 + 300 = 322
  const res0 = g.reachFrom(loc, 800);
  const res = { dist: Float32Array.from(res0.dist), reached: Int32Array.from(res0.reached) }; // 返された配列は次の呼び出しで書き換わるので写しておく
  const want = new Map([
    [NODE_B, 8], [6, 22], [NODE_A, 58], [5, 72], [7, 72], [4, 122], [8, 122], [3, 172], [9, 172],
    [2, 222], [10, 222], [1, 272], [0, 322]
  ]);
  for (let v = 0; v < g.nodeCount; v++) {
    assertClose(res.dist[v], want.get(v), 0.5, `ノード ${v}`);
  }
  assert.equal(res.reached.length, 13);
  assert.equal(res.reached[0], NODE_B);
  // 最寄りの 1 ノード（B）だけを始点にすると、M7 までは 8 + 50 + 30 + 50 + 50 = 188 m。候補ノード方式の 72 m と大きく違う
  const onlyB = g.reachFrom(loc1(NODE_B, near.offsetM), 800);
  assertClose(onlyB.dist[7], 188, 0.5);
  assert.ok(res.dist[7] < onlyB.dist[7] / 2);

  // 施設（座標 → 候補 → 手計算の歩く距離）
  const facXY = [
    [350, 20],   // Fa：M7（20 m）だけが候補。B は 51 m で候補外。歩く距離 = 72 + 20 = 92
    [300, 38],   // Fb：B（8 m）だけが候補。M6 は 38 m で候補外（8 + 20 = 28 を超える）。= 8 + 8 = 16
    [300, 20],   // Fc：B（10 m）と M6（20 m）。= min(8 + 10, 22 + 20) = 18
    [2000, 2000],// Fd：候補なし。Infinity
    [-30, 0],    // Fe：M0（30 m）。= 322 + 30 = 352
    [250, -8]    // Ff：M5（8 m）。= 72 + 8 = 80
  ];
  const facilities = facXY.map(([x, y]) => mToLonLat(x, y));
  const snap = KotoWalk.snapFacilities(g, facilities);
  assert.ok(snap.start instanceof Int32Array && snap.node instanceof Int32Array && snap.offsetM instanceof Float32Array);
  assert.equal(snap.start.length, 7);
  const candsOf = (i) => Array.from(snap.node.subarray(snap.start[i], snap.start[i + 1]));
  assert.deepEqual(candsOf(0), [7]);
  assert.deepEqual(candsOf(1), [NODE_B]);
  assert.deepEqual(candsOf(2), [NODE_B, 6]);
  assert.deepEqual(candsOf(3), []);
  assert.deepEqual(candsOf(4), [0]);
  assert.deepEqual(candsOf(5), [5]);
  assertClose(snap.offsetM[snap.start[0]], 20, 0.3);
  assertClose(snap.offsetM[snap.start[2]], 10, 0.3);
  assertClose(snap.offsetM[snap.start[2] + 1], 20, 0.3);

  let fm = KotoWalk.facilityMetersFromDist(snap, res.dist, 800);
  assert.ok(fm instanceof Float32Array);
  assert.equal(fm.length, 6);
  assertClose(fm[0], 92, 0.6);
  assertClose(fm[1], 16, 0.6);
  assertClose(fm[2], 18, 0.6);
  assert.equal(fm[3], Infinity, '候補ノードがない施設');
  assertClose(fm[4], 352, 0.6);
  assertClose(fm[5], 80, 0.6);
  // 足し算そのもの：dist + 施設の直線距離（候補ごとの最小）
  assertClose(fm[0], res.dist[7] + snap.offsetM[snap.start[0]], 1e-3);
  assertClose(fm[2], Math.min(res.dist[NODE_B] + snap.offsetM[snap.start[2]], res.dist[6] + snap.offsetM[snap.start[2] + 1]), 1e-3);

  // 上限：Fa（92）は 91.9 で届かず、Ff（80）は届く。上限ちょうどは含む
  fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, 800).dist, 90);
  assert.equal(fm[0], Infinity);
  assertClose(fm[5], 80, 0.6);
  assertClose(fm[1], 16, 0.6);
  const dist800 = g.reachFrom(loc, 800).dist;
  const exact = dist800[5] + snap.offsetM[snap.start[5]]; // Ff の歩く距離（Float32 に丸める前）
  assert.equal(KotoWalk.facilityMetersFromDist(snap, dist800, exact)[5], Math.fround(exact));
  assert.equal(KotoWalk.facilityMetersFromDist(snap, dist800, exact - 0.01)[5], Infinity);
  // reachFrom の上限 maxM = 60 では、A（58）までしか届かず、M5・M7（72）に結びつく Fa・Ff は Infinity
  const r60 = g.reachFrom(loc, 60);
  assert.deepEqual(Array.from(r60.reached).sort((a, b) => a - b), [6, NODE_A, NODE_B]);
  fm = KotoWalk.facilityMetersFromDist(snap, r60.dist, 60);
  assert.deepEqual(Array.from(fm).map((x) => (x === Infinity ? null : Math.round(x))), [null, 16, 18, null, null, null]);

  // 候補なしの出発点（海の上）：何も届かない
  const sea = g.locate(139.78, 35.595);
  assert.equal(sea.nodes.length, 0);
  assert.equal(sea.nearestM, Infinity);
  assert.ok(Array.from(KotoWalk.facilityMetersFromDist(snap, g.reachFrom(sea, 5000).dist, 5000)).every((x) => x === Infinity));
});

test('合成グラフ（川）：施設の候補ノードと、出発点から施設までの歩く距離', () => {
  const s = synthetic();
  const g = KotoWalk.createGraph(s.json);
  const pts = [
    [90, 300],     // F1：R3 の東 30 m（L3 は 90 m で候補外）
    [-20, 100],    // F2：L1 の西 20 m
    [500, 530],    // F3：孤立ノード X の北 30 m
    [3000, 3000],  // F4：どのノードからも 150 m より遠い
    [35, 300]      // F5：川の上。R3（25 m）と L3（35 m ≤ 25 + 20）の両方が候補
  ];
  const facilities = pts.map(([x, y]) => mToLonLat(x, y));
  const snap = KotoWalk.snapFacilities(g, facilities);
  const candsOf = (i) => Array.from(snap.node.subarray(snap.start[i], snap.start[i + 1]));
  assert.deepEqual([0, 1, 2, 3, 4].map(candsOf), [[7], [1], [8], [], [7, 3]]);
  assertClose(snap.offsetM[snap.start[0]], 30, 0.2);
  assertClose(snap.offsetM[snap.start[1]], 20, 0.2);
  assertClose(snap.offsetM[snap.start[4]], 25, 0.2);
  assertClose(snap.offsetM[snap.start[4] + 1], 35, 0.2);

  // 出発点：L3 の北 40 m。候補は L3 だけ（R3 は 72 m で、40 + 20 = 60 の外）
  const o = mToLonLat(0, 340);
  const loc = g.locate(o.lon, o.lat);
  assert.deepEqual(Array.from(loc.nodes), [3]);
  assertClose(loc.offsetM[0], 40, 0.2);

  // 上限 800 m：F1 = 40 + 660 + 30 = 730、F2 = 40 + 200 + 20 = 260、F5 = 40 + 35 = 75（L3 の候補から）
  let fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, 800).dist, 800);
  assertClose(fm[0], 730, 0.5);
  assertClose(fm[1], 260, 0.5);
  assert.equal(fm[2], Infinity, '道がつながっていない');
  assert.equal(fm[3], Infinity, 'ノードがない施設');
  assertClose(fm[4], 75, 0.5);
  assertClose(fm[0], loc.offsetM[0] + 660 + snap.offsetM[snap.start[0]], 1e-3);
  assertClose(fm[1], loc.offsetM[0] + 200 + snap.offsetM[snap.start[1]], 1e-3);

  // 施設側のずれまで足すと上限を超える：F1 は 730 なので 725 では Infinity
  fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, 725).dist, 725);
  assert.equal(fm[0], Infinity);
  assertClose(fm[1], 260, 0.5);
  // 出発点側のずれ（40 m）まで足すと上限を超える：F2 は 260 なので 255 では Infinity
  fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, 255).dist, 255);
  assert.ok(Array.from(fm).every((x, i) => (i === 4 ? x <= 255 : x === Infinity)));
  // 上限が出発点のずれより小さい
  fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, 30).dist, 30);
  assert.ok(Array.from(fm).every((x) => x === Infinity));
});

test('合成グラフ（川）：直線では近いが道沿いでは遠い2点', () => {
  const g = KotoWalk.createGraph(synthetic().json);
  const a = mToLonLat(-10, 300); // 左岸 L3 のそば
  const b = mToLonLat(70, 300);  // 右岸 R3 のそば
  const straight = KotoWalk.distM(a.lon, a.lat, b.lon, b.lat);
  assertClose(straight, 80, 0.3);
  const la = g.locate(a.lon, a.lat);
  const lb = g.locate(b.lon, b.lat);
  assert.deepEqual([Array.from(la.nodes), Array.from(lb.nodes)], [[3], [7]]);
  const snap = KotoWalk.snapFacilities(g, [b]);
  const walk = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(la, 2000).dist, 2000)[0];
  assertClose(walk, 10 + 660 + 10, 0.5);
  assert.ok(walk > 8 * straight);
  // 徒歩 5 分（400 m）では届かない：直線 80 m でも
  const fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(la, 400).dist, 400);
  assert.equal(fm[0], Infinity);
});

// ------------------------------------------------------------------ nearest と locate

test('nearest：全ノード総当たりと一致（乱数の点 300 個、範囲の外も含む。既定の上限は 150 m）', () => {
  const { nodes, edges } = randomGeometric(1500, 6000, 2, 11);
  const g = KotoWalk.createGraph(makeWalkJson(nodes, edges));
  const r = rng(99);
  let found = 0;
  let notFound = 0;
  for (let t = 0; t < 300; t++) {
    // 範囲の外 1500 m まで含めて散らす
    const p = mToLonLat(-1500 + r() * 9000, -1500 + r() * 9000);
    const maxM = [undefined, 50, 300, 1000, 5000][t % 5];
    const limit = maxM === undefined ? 150 : maxM;
    let bestI = -1;
    let bestD = Infinity;
    for (let i = 0; i < g.nodeCount; i++) {
      const d = KotoWalk.distM(p.lon, p.lat, g.lon(i), g.lat(i));
      if (d < bestD) { bestD = d; bestI = i; }
    }
    const res = maxM === undefined ? g.nearest(p.lon, p.lat) : g.nearest(p.lon, p.lat, maxM);
    if (bestD <= limit) {
      found++;
      assert.equal(res.node, bestI, `点 ${t}`);
      assertClose(res.offsetM, bestD, 1e-9);
    } else {
      notFound++;
      assert.equal(res.node, -1, `点 ${t}`);
      assert.equal(res.offsetM, Infinity);
    }
  }
  assert.ok(found > 50 && notFound > 20, `見つかった ${found}、見つからない ${notFound}`);
});

test('nearest：ノード自身の位置・同じ距離のときは番号の小さいほう・空のグラフ・不正な値', () => {
  const g = KotoWalk.createGraph(synthetic().json);
  for (let i = 0; i < g.nodeCount; i++) {
    const r = g.nearest(g.lon(i), g.lat(i), 1);
    assert.deepEqual([r.node, r.offsetM], [i, 0]);
  }
  // 同じ座標のノードが2つ
  const dup = KotoWalk.createGraph(makeWalkJson([[0, 0], [0, 0], [100, 0]], [[0, 1, 1], [1, 2, 1000]]));
  const p = mToLonLat(0, 0);
  assert.equal(dup.nearest(p.lon, p.lat, 10).node, 0);
  // 空のグラフ
  const empty = KotoWalk.createGraph({ lon0: LON0, lat0: LAT0, q: Q, xy: [], e: [] });
  assert.equal(empty.nodeCount, 0);
  assert.equal(empty.nearest(LON0, LAT0).node, -1);
  assert.equal(empty.locate(LON0, LAT0).nodes.length, 0);
  assert.equal(empty.reachFrom({ nodes: new Int32Array(0), offsetM: new Float32Array(0), nearestM: Infinity }, 100).reached.length, 0);
  // 不正な座標
  assert.equal(g.nearest(NaN, 35).node, -1);
  assert.equal(g.nearest(139.74, Infinity).node, -1);
  assert.equal(g.locate(NaN, 35).nodes.length, 0);
});

test('nearest：既定の上限は 150 m（150 m より遠いノードは見つからない）', () => {
  const g = KotoWalk.createGraph(makeWalkJson([[0, 0]], []));
  const near = mToLonLat(0, 140);
  const far = mToLonLat(0, 160);
  assert.equal(g.nearest(near.lon, near.lat).node, 0);
  assert.equal(g.nearest(far.lon, far.lat).node, -1);
  assert.equal(g.nearest(far.lon, far.lat, 300).node, 0);
});

test('nearest：上限との比較は「以下」（距離ちょうどの上限で見つかり、それより少しでも小さいと見つからない）', () => {
  const g = KotoWalk.createGraph(synthetic().json);
  const r = rng(5);
  for (let t = 0; t < 30; t++) {
    const p = mToLonLat(-50 + r() * 600, -50 + r() * 600);
    const want = bruteLocate(g, p.lon, p.lat);
    let bi = -1;
    let bd = Infinity;
    for (let i = 0; i < g.nodeCount; i++) {
      const d = KotoWalk.distM(p.lon, p.lat, g.lon(i), g.lat(i));
      if (d < bd) { bd = d; bi = i; }
    }
    assert.equal(g.nearest(p.lon, p.lat, bd).node, bi);
    assert.equal(g.nearest(p.lon, p.lat, bd * (1 - 1e-12)).node, -1);
    assert.equal(g.nearest(p.lon, p.lat, bd).offsetM, bd);
    if (want.nodes.length) assert.equal(g.locate(p.lon, p.lat).nearestM, bd);
  }
});

test('nearest：外れ値でマスが多くなりすぎる場合でも正しい（locate も）', () => {
  // 北東へ約 500 km 離れた 2 点（マスを大きくして上限を守る経路）
  const json = {
    lon0: 139.0, lat0: 35.0, q: Q,
    xy: [0, 0, 5000000, 4500000, 10, 10],
    e: [0, 2, 10]
  };
  const g = KotoWalk.createGraph(json);
  assert.equal(g.nearest(139.0, 35.0, 5).node, 0);
  assert.equal(g.nearest(g.lon(1), g.lat(1), 5).node, 1);
  assert.equal(g.nearest(g.lon(1) + 0.001, g.lat(1), 300).node, 1);
  assert.equal(g.nearest(139.5, 36.0, 300).node, -1);
  // 上限なし（Infinity）でも、遠い点から最寄りを返して止まる（最寄りは原点側のノード 0）
  assert.equal(g.nearest(139.0, 34.0, Infinity).node, 0);
  assert.equal(g.nearest(120, 20, 1000).node, -1);
  // locate：原点のそばの 2 ノード（0 と 2）が候補。遠いノード 1 は入らない
  assert.deepEqual(Array.from(g.locate(139.0, 35.0).nodes), [0, 2]);
  assert.deepEqual(Array.from(g.locate(g.lon(1), g.lat(1)).nodes), [1]);
  assert.equal(g.locate(139.5, 36.0).nodes.length, 0);
});

test('locate：手計算の例（直線距離 150 m の上限、d0 + 20 m の幅、同じ距離の候補）', () => {
  // P = (0, 0) の北に、ノードを 1 本の線上に置く（北へ y m）。軸の 1 m = 約 0.0000090 度、量子化のずれは 0.11 m 未満
  const P = mToLonLat(0, 0);
  const mk = (ys) => KotoWalk.createGraph(makeWalkJson(ys.map((y) => [0, y]), []));
  const cands = (g) => Array.from(g.locate(P.lon, P.lat).nodes);

  // d0 = 100：候補は 120 m 以内。110 は入り、130 は入らない
  assert.deepEqual(cands(mk([100, 110, 130])), [0, 1]);
  // d0 = 140：候補は min(160, 150) = 150 m 以内。149 は入り、151 は入らない
  assert.deepEqual(cands(mk([140, 149, 151])), [0, 1]);
  // d0 = 149.5 は候補あり、150.5 は候補なし
  const l1 = mk([149.5]).locate(P.lon, P.lat);
  assert.deepEqual(Array.from(l1.nodes), [0]);
  assertClose(l1.nearestM, 149.5, 0.2);
  const l2 = mk([150.5, 151]).locate(P.lon, P.lat);
  assert.equal(l2.nodes.length, 0);
  assert.equal(l2.offsetM.length, 0);
  assert.equal(l2.nearestM, Infinity);
  // 南北どちらにあっても同じ。北 30 m と南 45 m：45 ≤ 30 + 20 で入る。南 55 m は入らない
  const g3 = KotoWalk.createGraph(makeWalkJson([[0, 30], [0, -45], [0, -55]], []));
  assert.deepEqual(Array.from(g3.locate(P.lon, P.lat).nodes), [0, 1]);
  // 同じ座標のノードは、距離が同じなので両方入り、番号順
  const gd = KotoWalk.createGraph(makeWalkJson([[0, 60], [0, 60], [0, 200]], []));
  const ld = gd.locate(P.lon, P.lat);
  assert.deepEqual(Array.from(ld.nodes), [0, 1]);
  assert.equal(ld.offsetM[0], ld.offsetM[1]);
  // 近い順に並ぶ
  const gs = KotoWalk.createGraph(makeWalkJson([[0, 65], [0, 50], [0, 60]], []));
  assert.deepEqual(Array.from(gs.locate(P.lon, P.lat).nodes), [1, 2, 0]);
  // 距離の値（Float32）と nearestM
  const lg = gs.locate(P.lon, P.lat);
  assert.ok(lg.offsetM instanceof Float32Array);
  assertClose(lg.offsetM[0], 50, 0.2);
  assertClose(lg.offsetM[2], 65, 0.2);
  assert.equal(lg.nearestM, KotoWalk.distM(P.lon, P.lat, gs.lon(1), gs.lat(1)));
});

test('locate：全ノード総当たりと一致（乱数の点 400 個。d0 が 150 m を超える点を含む）', () => {
  const { nodes, edges } = randomGeometric(1500, 4000, 2, 31);
  const g = KotoWalk.createGraph(makeWalkJson(nodes, edges));
  const r = rng(404);
  let far = 0;
  let single = 0;
  let multi = 0;
  let maxCand = 0;
  for (let t = 0; t < 400; t++) {
    // 範囲の外 1500 m まで含めて散らす
    const p = mToLonLat(-1500 + r() * 7000, -1500 + r() * 7000);
    const want = bruteLocate(g, p.lon, p.lat);
    const got = g.locate(p.lon, p.lat);
    assert.ok(got.nodes instanceof Int32Array && got.offsetM instanceof Float32Array, '型');
    assert.equal(got.nodes.length, got.offsetM.length);
    assert.deepEqual(Array.from(got.nodes), want.nodes.map(([v]) => v), `点 ${t}`);
    for (let k = 0; k < want.nodes.length; k++) {
      assertClose(got.offsetM[k], want.nodes[k][1], 1e-3, `点 ${t} 候補 ${k}`);
    }
    assert.equal(got.nearestM, want.d0, `点 ${t} の d0`);
    if (want.nodes.length === 0) far++;
    else if (want.nodes.length === 1) single++;
    else multi++;
    maxCand = Math.max(maxCand, want.nodes.length);
  }
  assert.ok(far >= 30 && single >= 30 && multi >= 30, `候補なし ${far}、1 つ ${single}、2 つ以上 ${multi}`);
  assert.ok(maxCand >= 3, `候補の最大 ${maxCand}`);
});

test('locate：密なグラフ（候補が多い）でも総当たりと一致する', () => {
  // 100 m 四方に 600 ノード：どの点でも候補は 20 個以上
  const r = rng(12);
  const nodes = [];
  for (let i = 0; i < 600; i++) nodes.push([r() * 100, r() * 100]);
  const g = KotoWalk.createGraph(makeWalkJson(nodes, []));
  let big = 0;
  for (let t = 0; t < 60; t++) {
    const p = mToLonLat(-60 + r() * 220, -60 + r() * 220);
    const want = bruteLocate(g, p.lon, p.lat);
    const got = g.locate(p.lon, p.lat);
    assert.deepEqual(Array.from(got.nodes), want.nodes.map(([v]) => v));
    if (want.nodes.length >= 20) big++;
  }
  assert.ok(big >= 10, `候補が 20 以上の点 ${big}`);
});

// ------------------------------------------------------------------ reachFrom・facilityMetersFromDist と、仕様の式をそのまま書いた素朴な実装

// 素朴な実装と比べる（境界の丸めを避けるため、上限との差が 0.01 m 未満の値は比べない）
function expectNear(actual, naive, maxM, msg) {
  if (Math.abs(naive - maxM) < 0.01) return false;
  if (naive > maxM) assert.equal(actual, Infinity, msg);
  else assertClose(actual, naive, 2e-3, msg);
  return true;
}

test('reachFrom：乱数グラフで、全候補の組み合わせの最小値を取る素朴な実装と一致', () => {
  const { nodes, edges } = randomGeometric(220, 2500, 2, 5);
  const n = nodes.length;
  const g = KotoWalk.createGraph(makeWalkJson(nodes, edges));
  assert.equal(g.nodeCount, n);
  assert.equal(g.edgeCount, edges.length);
  const D = allPairs(n, edges);
  const r = rng(321);
  let checked = 0;
  let finite = 0;
  let multi = 0;
  let maxReached = 0;
  for (let t = 0; t < 70; t++) {
    const p = mToLonLat(-200 + r() * 2900, -200 + r() * 2900);
    const bl = bruteLocate(g, p.lon, p.lat);
    const loc = g.locate(p.lon, p.lat);
    if (bl.nodes.length > 1) multi++;
    for (const maxM of [0.05, 120.05, 400, 800, 1200, 100000.05]) {
      const res = g.reachFrom(loc, maxM);
      const expectedReached = [];
      for (let v = 0; v < n; v++) {
        // 出発点から v まで：min over a ∈ 候補 [ 直線距離(O, a) + 道沿い(a, v) ]
        let naive = Infinity;
        for (const [a, da] of bl.nodes) naive = Math.min(naive, da + D[a][v]);
        if (!expectNear(res.dist[v], naive, maxM, `点 ${t} maxM ${maxM} ノード ${v}`)) continue;
        if (naive <= maxM) { expectedReached.push(v); finite++; }
      }
      assert.deepEqual(Array.from(res.reached).sort((a, b) => a - b).filter((v) => Math.abs(res.dist[v] - maxM) >= 0.01),
        expectedReached.filter((v) => Math.abs(res.dist[v] - maxM) >= 0.01));
      for (let i = 1; i < res.reached.length; i++) {
        assert.ok(res.dist[res.reached[i - 1]] <= res.dist[res.reached[i]], '近い順');
      }
      maxReached = Math.max(maxReached, res.reached.length);
      checked++;
    }
  }
  assert.equal(checked, 420);
  assert.ok(multi >= 10, `候補が 2 つ以上の点 ${multi}`);
  assert.ok(maxReached > 50 && finite > 1000, `届いたノードの最大 ${maxReached}、延べ ${finite}`);
});

test('facilityMetersFromDist：乱数グラフで、仕様の式をそのまま書いた素朴な実装と一致', () => {
  const { nodes, edges } = randomGeometric(220, 2500, 2, 6);
  const n = nodes.length;
  const g = KotoWalk.createGraph(makeWalkJson(nodes, edges));
  const D = allPairs(n, edges);
  const r = rng(808);
  const facilities = [];
  for (let i = 0; i < 80; i++) facilities.push(mToLonLat(-250 + r() * 3000, -250 + r() * 3000));
  const snap = KotoWalk.snapFacilities(g, facilities);
  assert.equal(snap.start.length, facilities.length + 1);
  assert.equal(snap.start[0], 0);
  assert.equal(snap.start[facilities.length], snap.node.length);
  assert.equal(snap.node.length, snap.offsetM.length);

  // 施設の候補は総当たりと一致
  const facCand = facilities.map((f) => bruteLocate(g, f.lon, f.lat));
  let noCand = 0;
  let multiCand = 0;
  for (let i = 0; i < facilities.length; i++) {
    const got = Array.from(snap.node.subarray(snap.start[i], snap.start[i + 1]));
    assert.deepEqual(got, facCand[i].nodes.map(([v]) => v), `施設 ${i}`);
    for (let k = 0; k < got.length; k++) assertClose(snap.offsetM[snap.start[i] + k], facCand[i].nodes[k][1], 1e-3);
    if (got.length === 0) noCand++;
    if (got.length > 1) multiCand++;
  }
  assert.ok(noCand >= 3 && multiCand >= 10, `候補なし ${noCand}、複数 ${multiCand}`);

  let compared = 0;
  let reachedFac = 0;
  let infFac = 0;
  for (let t = 0; t < 60; t++) {
    const p = mToLonLat(-200 + r() * 2900, -200 + r() * 2900);
    const bl = bruteLocate(g, p.lon, p.lat);
    const loc = g.locate(p.lon, p.lat);
    for (const maxM of [200, 400, 800, 1200]) {
      const fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, maxM).dist, maxM);
      assert.ok(fm instanceof Float32Array);
      assert.equal(fm.length, facilities.length);
      for (let i = 0; i < facilities.length; i++) {
        // 仕様の式：min over (a ∈ Oの候補, b ∈ Fの候補) [ d(O, a) + 道沿い(a, b) + d(b, F) ]
        const naive = naiveWalk(D, bl.nodes, facCand[i].nodes);
        if (expectNear(fm[i], naive, maxM, `点 ${t} maxM ${maxM} 施設 ${i}`)) {
          compared++;
          if (naive <= maxM) reachedFac++; else infFac++;
        }
      }
    }
  }
  assert.ok(compared > 15000 && reachedFac > 300 && infFac > 10000, `比べた ${compared}、届く ${reachedFac}、届かない ${infFac}`);
});

test('reachedSegments：乱数グラフで、両端が上限以内の辺の数と一致', () => {
  const { nodes, edges } = randomGeometric(400, 2000, 2, 8);
  const g = KotoWalk.createGraph(makeWalkJson(nodes, edges));
  const maxM = 400.05;
  const full = naiveDijkstra(nodes.length, edges, 17);
  const expected = edges.filter(([u, v]) => full[u] <= maxM && full[v] <= maxM).length;
  const seg = g.reachedSegments(g.reachFrom(loc1(17), maxM).dist, maxM);
  assert.equal(seg.length, expected * 4);
  assert.ok(expected > 5);
});

// ------------------------------------------------------------------ 入力を書き換えない

test('入力を書き換えない（凍結した入力で動く）', () => {
  const { nodes, edges } = randomGeometric(200, 1500, 2, 3);
  const json = deepFreeze(makeWalkJson(nodes, edges));
  const snapshot = JSON.stringify(json);
  const g = KotoWalk.createGraph(json);
  const facilities = deepFreeze([mToLonLat(100, 100), mToLonLat(900, 900), mToLonLat(1400, 200)]);
  const fsnap = JSON.stringify(facilities);
  const snap = KotoWalk.snapFacilities(g, facilities);
  const o = mToLonLat(300, 300);
  const loc = g.locate(o.lon, o.lat);
  const locCopy = { nodes: loc.nodes.slice(), offsetM: loc.offsetM.slice(), offsetCost: loc.offsetCost.slice(), nearestM: loc.nearestM };
  const frozenLoc = Object.freeze({ nodes: loc.nodes.slice(), offsetM: loc.offsetM.slice(), nearestM: loc.nearestM }); // 型付き配列は凍結できないので、外側だけ
  const snapCopy = { start: snap.start.slice(), node: snap.node.slice(), offsetM: snap.offsetM.slice(), offsetCost: snap.offsetCost.slice() };
  const res = g.reachFrom(frozenLoc, 800);
  const fm = KotoWalk.facilityMetersFromDist(snap, res.dist, 800);
  assert.equal(fm.length, 3);
  assert.deepEqual(loc, locCopy);
  assert.deepEqual(snap, snapCopy);

  const blocks = deepFreeze({
    type: 'FeatureCollection',
    features: [{
      type: 'Feature',
      properties: { key: 'a', pop: 10, cx: 139.74, cy: 35.57 },
      geometry: { type: 'Polygon', coordinates: [[[139.74, 35.57], [139.743, 35.57], [139.743, 35.573], [139.74, 35.573], [139.74, 35.57]]] }
    }]
  });
  const bsnap = JSON.stringify(blocks);
  const grid = KotoWalk.buildGrid(blocks, 100);
  const gr = KotoWalk.gridReach(g, snap, grid, 500);
  KotoWalk.countReach(gr, new Uint8Array(3).fill(1), 400);
  KotoWalk.shareBelow(new Int32Array([1, 2]), new Float64Array([1, 1]), 2);
  assert.equal(JSON.stringify(json), snapshot);
  assert.equal(JSON.stringify(facilities), fsnap);
  assert.equal(JSON.stringify(blocks), bsnap);

  // 型付き配列の入力（snap, grid, gridReach, mask）も変わらない
  const gridCopy = { lon: grid.lon.slice(), lat: grid.lat.slice(), block: grid.block.slice(), weight: grid.weight.slice() };
  const grCopy = { maxM: gr.maxM, maxCost: gr.maxCost, start: gr.start.slice(), fac: gr.fac.slice(), m: gr.m.slice(), ok: gr.ok.slice(), weight: gr.weight.slice() };
  const mask = new Uint8Array([1, 0, 1]);
  const counts = new Int32Array([0, 1, 2]);
  const weights = new Float64Array([1, 2, 3]);
  KotoWalk.gridReach(g, snap, grid, 500);
  KotoWalk.countReach(gr, mask, 400);
  KotoWalk.shareBelow(counts, weights, 1);
  assert.deepEqual(snap, snapCopy);
  assert.deepEqual(grid, gridCopy);
  assert.deepEqual(gr, grCopy);
  assert.deepEqual(Array.from(mask), [1, 0, 1]);
  assert.deepEqual(Array.from(counts), [0, 1, 2]);
  assert.deepEqual(Array.from(weights), [1, 2, 3]);
});

test('createGraph：不正な入力は例外', () => {
  assert.throws(() => KotoWalk.createGraph(null), TypeError);
  assert.throws(() => KotoWalk.createGraph({ lon0: 1, lat0: 1, q: 1, xy: [1, 2, 3], e: [] }), RangeError);
  assert.throws(() => KotoWalk.createGraph({ lon0: 1, lat0: 1, q: 1, xy: [1, 2], e: [0, 0] }), RangeError);
  assert.throws(() => KotoWalk.createGraph({ lon0: 1, lat0: 1, q: 1, xy: [1, 2], e: [0, 5, 10] }), RangeError);
  assert.throws(() => KotoWalk.createGraph({ lon0: 1, lat0: 1, q: 1, xy: [1, 2, 3, 4], e: [0, 1, -3] }), RangeError);
});

// ------------------------------------------------------------------ buildGrid

// buildGrid とは別の実装の内外判定（y 方向に光線を出す偶奇規則。穴に対応）
function insideIndependent(geometry, px, py) {
  const polys = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
  for (const rings of polys) {
    let crossings = 0;
    for (const ring of rings) {
      for (let i = 0; i + 1 < ring.length; i++) {
        const [x1, y1] = ring[i];
        const [x2, y2] = ring[i + 1];
        if ((x1 <= px) !== (x2 <= px)) {
          const yAt = y1 + (px - x1) * (y2 - y1) / (x2 - x1);
          if (yAt > py) crossings++;
        }
      }
    }
    if (crossings % 2 === 1) return true;
  }
  return false;
}

test('buildGrid：小さな例（穴・複数ポリゴン・代表点・人口 0）', () => {
  const sq = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]];
  const dLon = 100 / M_PER_DEG_LON;
  const dLat = 100 / M_PER_DEG_LAT;
  const X0 = 139.7;
  const Y0 = 35.6;
  // A: 外周 10×10 マス（約 1 km 四方）で、中心に 4×4 マスぶんの穴。人口 1200
  const outerA = sq(X0 + 0.5 * dLon, Y0 + 0.5 * dLat, X0 + 10.5 * dLon, Y0 + 10.5 * dLat);
  const holeA = sq(X0 + 3.5 * dLon, Y0 + 3.5 * dLat, X0 + 7.5 * dLon, Y0 + 7.5 * dLat);
  // B: 離れた小さな四角（マスの間に入って格子点が 0 個）。人口 50 → 代表点
  const bx = X0 + 20.2 * dLon;
  const by = Y0 + 20.2 * dLat;
  // C: 人口 0 で格子点も 0 個 → 何も加えない
  const cx = X0 + 30.2 * dLon;
  const cy = Y0 + 30.2 * dLat;
  // D: 2 つのポリゴンからなる MultiPolygon（各 3×3 マス）。人口 900
  const d1 = sq(X0 + 40.5 * dLon, Y0 + 0.5 * dLat, X0 + 43.5 * dLon, Y0 + 3.5 * dLat);
  const d2 = sq(X0 + 40.5 * dLon, Y0 + 10.5 * dLat, X0 + 43.5 * dLon, Y0 + 13.5 * dLat);
  const geo = {
    type: 'FeatureCollection',
    features: [
      { type: 'Feature', properties: { pop: 1200, cx: X0 + 5 * dLon, cy: Y0 + 5 * dLat }, geometry: { type: 'Polygon', coordinates: [outerA, holeA] } },
      { type: 'Feature', properties: { pop: 50, cx: bx + 0.0000005, cy: by + 0.0000005 }, geometry: { type: 'Polygon', coordinates: [sq(bx, by, bx + 0.3 * dLon, by + 0.3 * dLat)] } },
      { type: 'Feature', properties: { pop: 0, cx: cx, cy: cy }, geometry: { type: 'Polygon', coordinates: [sq(cx, cy, cx + 0.3 * dLon, cy + 0.3 * dLat)] } },
      { type: 'Feature', properties: { pop: 900, cx: 0, cy: 0 }, geometry: { type: 'MultiPolygon', coordinates: [[d1], [d2]] } }
    ]
  };
  const grid = KotoWalk.buildGrid(geo, 100);

  // 格子の起点は全体の外接矩形の南西の角 = (X0 + 0.5 dLon, Y0 + 0.5 dLat)
  const minLon = X0 + 0.5 * dLon;
  const minLat = Y0 + 0.5 * dLat;
  const counts = [0, 0, 0, 0];
  for (let i = 0; i < grid.lon.length; i++) counts[grid.block[i]]++;
  const aPoints = [];
  for (let i = 0; i < grid.lon.length; i++) {
    if (grid.block[i] === 0) {
      aPoints.push([Math.round((grid.lon[i] - minLon) / dLon), Math.round((grid.lat[i] - minLat) / dLat)]);
    }
  }
  // 起点を 0.5 マスずらしてあるので、格子点の位置は 0.5 + i（マス）。穴は 3.5〜7.5 で、中心付近の i = 4, 5 は必ず穴の中
  for (const [i, j] of aPoints) {
    assert.ok(!(i >= 4 && i <= 5 && j >= 4 && j <= 5), '穴の中心に点がない');
  }
  assert.ok(aPoints.some(([i, j]) => i === 1 && j === 1), '穴の外の点はある');
  assert.ok(aPoints.some(([i, j]) => i === 9 && j === 9), '反対の角の点もある');
  // 独立実装で数え直し
  let expectA = 0;
  for (let j = 0; j <= 40; j++) {
    for (let i = 0; i <= 45; i++) {
      if (insideIndependent(geo.features[0].geometry, minLon + i * dLon, minLat + j * dLat)) expectA++;
    }
  }
  assert.equal(counts[0], expectA);
  assert.ok(expectA > 50 && expectA < 100);

  // B は格子点が入らないので代表点 1 点（重みは人口 50）。C は人口 0 で点なし
  assert.equal(counts[1], 1);
  assert.equal(counts[2], 0);
  const iB = Array.from(grid.block).indexOf(1);
  assert.equal(grid.lon[iB], bx + 0.0000005);
  assert.equal(grid.lat[iB], by + 0.0000005);
  assert.equal(grid.weight[iB], 50);

  // D は 3×3 + 3×3 マス（格子点 4×4 ぶんから端を除く）。人口を点数で割る
  assert.ok(counts[3] >= 8 && counts[3] <= 32);
  let sumD = 0;
  for (let i = 0; i < grid.lon.length; i++) {
    if (grid.block[i] === 3) {
      assertClose(grid.weight[i], 900 / counts[3], 1e-9);
      sumD += grid.weight[i];
      assert.ok(insideIndependent(geo.features[3].geometry, grid.lon[i], grid.lat[i]));
    }
  }
  assertClose(sumD, 900, 1e-9);
  // 全体の weight の合計は人口の合計
  let total = 0;
  for (let i = 0; i < grid.weight.length; i++) total += grid.weight[i];
  assertClose(total, 1200 + 50 + 0 + 900, 1e-9);
  // 型
  assert.ok(grid.lon instanceof Float64Array && grid.lat instanceof Float64Array);
  assert.ok(grid.block instanceof Int32Array && grid.weight instanceof Float64Array);
});

test('buildGrid：間隔を変えると点の数が変わる／引数の検査／空の入力', () => {
  const geo = {
    type: 'FeatureCollection',
    features: [{
      type: 'Feature', properties: { pop: 100, cx: 139.7005, cy: 35.6005 },
      geometry: { type: 'Polygon', coordinates: [[[139.7, 35.6], [139.71, 35.6], [139.71, 35.61], [139.7, 35.61], [139.7, 35.6]]] }
    }]
  };
  const g100 = KotoWalk.buildGrid(geo);          // 既定は 100 m
  const g100b = KotoWalk.buildGrid(geo, 100);
  const g200 = KotoWalk.buildGrid(geo, 200);
  assert.equal(g100.lon.length, g100b.lon.length);
  // 約 900 m × 1100 m：100 m 間隔なら約 99、200 m 間隔なら約 25
  assert.ok(g100.lon.length > 80 && g100.lon.length < 130, String(g100.lon.length));
  assert.ok(g200.lon.length > 15 && g200.lon.length < 40, String(g200.lon.length));
  assertClose(g100.weight.reduce((a, b) => a + b, 0), 100, 1e-9);
  assertClose(g200.weight.reduce((a, b) => a + b, 0), 100, 1e-9);
  assert.throws(() => KotoWalk.buildGrid(geo, 0), RangeError);
  assert.throws(() => KotoWalk.buildGrid(geo, -5), RangeError);
  const none = KotoWalk.buildGrid({ type: 'FeatureCollection', features: [] });
  assert.equal(none.lon.length, 0);
  assert.equal(none.weight.length, 0);
  // 代表点が必要なのにない
  const bad = { type: 'FeatureCollection', features: [{ type: 'Feature', properties: { pop: 5 }, geometry: { type: 'Polygon', coordinates: [[[139.7, 35.6000001], [139.7000001, 35.6], [139.7000001, 35.6000001], [139.7, 35.6000001]]] } }] };
  assert.throws(() => KotoWalk.buildGrid(bad, 100), RangeError);
});

test('buildGrid（実データ blocks.geojson）：weight の合計・点の内外・格子の完全性', (t) => {
  const blocks = JSON.parse(fs.readFileSync(BLOCKS_PATH, 'utf8'));
  assert.equal(blocks.features.length, 155);
  const popTotal = blocks.features.reduce((s, f) => s + f.properties.pop, 0);
  assert.equal(popTotal, 524310);

  const t0 = process.hrtime.bigint();
  const grid = KotoWalk.buildGrid(blocks, 100);
  const ms = Number(process.hrtime.bigint() - t0) / 1e6;
  const np = grid.lon.length;

  // weight の合計が人口の合計に一致
  let wsum = 0;
  for (let i = 0; i < np; i++) wsum += grid.weight[i];
  assertClose(wsum, 524310, 1e-6, 'weight の合計');

  // 町丁目ごとの weight の合計 = pop。人口が 1 以上なら点が 1 つ以上ある
  const perBlockW = new Float64Array(155);
  const perBlockN = new Int32Array(155);
  for (let i = 0; i < np; i++) {
    perBlockW[grid.block[i]] += grid.weight[i];
    perBlockN[grid.block[i]]++;
  }
  for (let b = 0; b < 155; b++) {
    const pop = blocks.features[b].properties.pop;
    assertClose(perBlockW[b], pop, 1e-6, `町丁目 ${b} (${blocks.features[b].properties.name})`);
    if (pop >= 1) assert.ok(perBlockN[b] >= 1, `町丁目 ${b} に点がある`);
  }

  // 各点は block の示すポリゴンの内側（代表点で補った点を除く）
  let outside = 0;
  for (let i = 0; i < np; i++) {
    const f = blocks.features[grid.block[i]];
    if (!insideIndependent(f.geometry, grid.lon[i], grid.lat[i])) {
      outside++;
      // 外にある点は代表点そのもので、その町丁目の唯一の点
      assert.equal(grid.lon[i], f.properties.cx);
      assert.equal(grid.lat[i], f.properties.cy);
      assert.equal(perBlockN[grid.block[i]], 1);
      assert.equal(grid.weight[i], f.properties.pop);
    }
  }
  const repCount = outside; // 代表点が偶然ポリゴンの内側にある場合は数えない（下で別に確かめる）

  // 格子の起点は全町丁目の外接矩形の南西の角、間隔は stepM を度に直したもの
  let minLon = Infinity;
  let minLat = Infinity;
  let maxLon = -Infinity;
  let maxLat = -Infinity;
  for (const f of blocks.features) {
    for (const poly of f.geometry.coordinates) {
      for (const [x, y] of poly[0]) {
        minLon = Math.min(minLon, x); maxLon = Math.max(maxLon, x);
        minLat = Math.min(minLat, y); maxLat = Math.max(maxLat, y);
      }
    }
  }
  const dLon = 100 / M_PER_DEG_LON;
  const dLat = 100 / M_PER_DEG_LAT;
  const seen = new Set();
  let onLattice = 0;
  for (let i = 0; i < np; i++) {
    const fi = (grid.lon[i] - minLon) / dLon;
    const fj = (grid.lat[i] - minLat) / dLat;
    if (Math.abs(fi - Math.round(fi)) < 1e-6 && Math.abs(fj - Math.round(fj)) < 1e-6) {
      onLattice++;
      const key = Math.round(fj) * 100000 + Math.round(fi);
      assert.ok(!seen.has(key), '同じ格子点が 2 回出ない');
      seen.add(key);
    }
  }
  assert.ok(onLattice >= np - repCount - 2 && onLattice <= np, `格子上の点 ${onLattice} / ${np}`);

  // 完全性：格子のすべての位置を総当たりで調べ、どこかの町丁目に入る位置の数と一致する
  const nx = Math.floor((maxLon - minLon) / dLon) + 1;
  const ny = Math.floor((maxLat - minLat) / dLat) + 1;
  const bbox = blocks.features.map((f) => {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const poly of f.geometry.coordinates) {
      for (const [x, y] of poly[0]) {
        x0 = Math.min(x0, x); x1 = Math.max(x1, x);
        y0 = Math.min(y0, y); y1 = Math.max(y1, y);
      }
    }
    return [x0, y0, x1, y1];
  });
  let latticeInside = 0;
  const latticeKeys = [];
  for (let j = 0; j < ny; j++) {
    for (let i = 0; i < nx; i++) {
      const px = minLon + i * dLon;
      const py = minLat + j * dLat;
      for (let b = 0; b < 155; b++) {
        const bb = bbox[b];
        if (px < bb[0] || px > bb[2] || py < bb[1] || py > bb[3]) continue;
        if (insideIndependent(blocks.features[b].geometry, px, py)) {
          latticeInside++;
          latticeKeys.push(j * 100000 + i);
          break;
        }
      }
    }
  }
  // 境界上にちょうど乗る位置は実際にはほぼない。総当たりとの差は数点以内
  const diff = Math.abs(latticeInside - seen.size);
  t.diagnostic(`格子位置の総当たり ${latticeInside} / buildGrid ${seen.size}`);
  assert.ok(diff <= 3, `総当たり ${latticeInside} / buildGrid ${seen.size}`);
  const gridKeySet = seen;
  let missing = 0;
  for (const key of latticeKeys) if (!gridKeySet.has(key)) missing++;
  assert.ok(missing <= 3, `総当たりにあって buildGrid にない位置 ${missing}`);

  // 面積との整合：ポリゴン面積の合計 / (100 m)² が格子点の数に近い
  let areaM2 = 0;
  for (const f of blocks.features) {
    for (const poly of f.geometry.coordinates) {
      poly.forEach((ring, ri) => {
        let s = 0;
        for (let i = 0; i + 1 < ring.length; i++) {
          s += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1];
        }
        const a = Math.abs(s) / 2 * M_PER_DEG_LON * M_PER_DEG_LAT;
        areaM2 += ri === 0 ? a : -a;
      });
    }
  }
  const expectedPts = areaM2 / 10000;
  const regular = np - repCount;
  assert.ok(Math.abs(regular - expectedPts) / expectedPts < 0.03, `面積から ${expectedPts.toFixed(0)}、実際 ${regular}`);

  t.diagnostic(`buildGrid 実データ：点数 ${np}（うち代表点で補った点 ${repCount}）、weight 合計 ${wsum}、人口合計 ${popTotal}、` +
    `格子 ${nx}×${ny}、面積 ${(areaM2 / 1e6).toFixed(2)} km²（面積÷10^4 = ${expectedPts.toFixed(0)}）、所要 ${ms.toFixed(1)} ms`);
});
// ------------------------------------------------------------------ gridReach / countReach / shareBelow

// 町丁目の人口と、格子点の位置から grid（buildGrid と同じ形）を作る。weight = 人口 ÷ その町丁目の点の数
function makeGrid(points, blockOf, pops) {
  const cnt = new Int32Array(pops.length);
  for (const b of blockOf) cnt[b]++;
  return {
    lon: Float64Array.from(points.map((p) => p.lon)),
    lat: Float64Array.from(points.map((p) => p.lat)),
    block: Int32Array.from(blockOf),
    weight: Float64Array.from(blockOf.map((b) => pops[b] / cnt[b]))
  };
}

test('gridReach：乱数グラフで、素朴な実装（全候補の組み合わせの最小値）と一致。maxM と ok を返す', () => {
  const { nodes, edges } = randomGeometric(220, 2500, 2, 21);
  const n = nodes.length;
  const g = KotoWalk.createGraph(makeWalkJson(nodes, edges));
  const D = allPairs(n, edges);
  const r = rng(77);
  // 範囲の外まで含めて、150 m 以内にノードがない点・施設も作る
  const facilities = [];
  for (let i = 0; i < 40; i++) facilities.push(mToLonLat(-250 + r() * 3000, -250 + r() * 3000));
  facilities.push(mToLonLat(9000, 9000)); // 候補なし
  const snap = KotoWalk.snapFacilities(g, facilities);
  const facCand = facilities.map((f) => bruteLocate(g, f.lon, f.lat));
  assert.equal(snap.start[41] - snap.start[40], 0);
  const NP = 150;
  const gridPts = [];
  for (let i = 0; i < NP; i++) gridPts.push(mToLonLat(-400 + r() * 3300, -400 + r() * 3300));
  const grid = makeGrid(gridPts, gridPts.map((_, i) => i % 10), new Array(10).fill(1000));
  const maxM = 700;
  const gr = KotoWalk.gridReach(g, snap, grid, maxM);
  assert.equal(gr.maxM, maxM);
  assert.equal(gr.start.length, NP + 1);
  assert.equal(gr.ok.length, NP);
  assert.equal(gr.weight.length, NP);
  assert.ok(gr.weight instanceof Float64Array && gr.ok instanceof Uint8Array && gr.m instanceof Float32Array);
  assert.equal(gr.start[0], 0);
  assert.equal(gr.start[NP], gr.fac.length);
  assert.equal(gr.fac.length, gr.m.length);

  let okCount = 0;
  let multi = 0;
  let totalFound = 0;
  let boundary = 0;
  for (let i = 0; i < NP; i++) {
    const bl = bruteLocate(g, grid.lon[i], grid.lat[i]);
    if (bl.nodes.length === 0) {
      assert.equal(gr.ok[i], 0, `点 ${i}`);
      assert.equal(gr.start[i + 1], gr.start[i], '届く施設なし');
      continue;
    }
    assert.equal(gr.ok[i], 1);
    okCount++;
    if (bl.nodes.length > 1) multi++;
    const got = new Map();
    for (let p = gr.start[i]; p < gr.start[i + 1]; p++) {
      assert.ok(!got.has(gr.fac[p]), '同じ施設が 2 回出ない');
      got.set(gr.fac[p], gr.m[p]);
    }
    for (let f = 0; f < facilities.length; f++) {
      const naive = naiveWalk(D, bl.nodes, facCand[f].nodes);
      if (Math.abs(naive - maxM) < 0.01) { boundary++; continue; }
      if (naive <= maxM) {
        assert.ok(got.has(f), `点 ${i} 施設 ${f}（${naive}）`);
        assertClose(got.get(f), naive, 2e-3, `点 ${i} 施設 ${f}`);
        totalFound++;
      } else {
        assert.ok(!got.has(f), `点 ${i} 施設 ${f} は届かない（${naive}）`);
      }
    }
  }
  assert.ok(okCount > 60 && okCount < NP, `ok = ${okCount}`);
  assert.ok(multi >= 20, `候補が 2 つ以上の点 ${multi}`);
  assert.ok(totalFound > 100, `届いた施設の延べ数 ${totalFound}`);

  // reachFrom + facilityMetersFromDist と、まったく同じ値になる
  for (let i = 0; i < NP; i++) {
    const loc = g.locate(grid.lon[i], grid.lat[i]);
    const fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, maxM).dist, maxM);
    const viaGrid = new Float32Array(facilities.length).fill(Infinity);
    for (let p = gr.start[i]; p < gr.start[i + 1]; p++) viaGrid[gr.fac[p]] = gr.m[p];
    assert.deepEqual(Array.from(viaGrid), Array.from(fm), `点 ${i}`);
  }
});

test('gridReach.weight：合成データで、合計が人口の合計に一致し、ok = 0 の点の重みは 0', () => {
  // 道は 1 本（x = 0 から 1000 m まで 20 m おきのノードを北向きに並べた縦の道）
  const nodes = [];
  const edges = [];
  for (let i = 0; i <= 50; i++) {
    nodes.push([0, i * 20]);
    if (i > 0) edges.push([i - 1, i, 200]);
  }
  const g = KotoWalk.createGraph(makeWalkJson(nodes, edges));
  const snap = KotoWalk.snapFacilities(g, [mToLonLat(10, 500)]);
  const pops = [1200, 600, 0, 777, 5, 4000]; // 町丁目 0〜5
  const pts = [];
  const blockOf = [];
  const add = (x, y, b) => { pts.push(mToLonLat(x, y)); blockOf.push(b); };
  // 町丁目 0：道のそば 3 点（ok = 1）と、道から 400 m の 2 点（ok = 0）
  add(30, 100, 0); add(30, 300, 0); add(-40, 700, 0); add(400, 300, 0); add(-400, 800, 0);
  // 町丁目 1：ok = 1 が 1 点、ok = 0 が 3 点
  add(20, 900, 1); add(500, 500, 1); add(600, 500, 1); add(700, 500, 1);
  // 町丁目 2：人口 0。点は ok = 1 と ok = 0
  add(10, 50, 2); add(900, 900, 2);
  // 町丁目 3：すべて ok = 1
  add(5, 200, 3); add(5, 400, 3); add(5, 600, 3); add(5, 800, 3);
  // 町丁目 4：代表点のように 1 点だけ、道から遠い（ok = 0）→ ok = 1 の点がない町丁目
  add(-1000, 500, 4);
  // 町丁目 5：ok = 1 が 2 点、ok = 0 が 1 点
  add(15, 150, 5); add(15, 950, 5); add(300, 1500, 5);
  const grid = makeGrid(pts, blockOf, pops);
  const gr = KotoWalk.gridReach(g, snap, grid, 800);

  const okOf = Array.from(gr.ok);
  assert.deepEqual(okOf, [1, 1, 1, 0, 0, 1, 0, 0, 0, 1, 0, 1, 1, 1, 1, 0, 1, 1, 0]);
  const okCount = new Array(6).fill(0);
  const blockSum = new Array(6).fill(0);
  let total = 0;
  for (let i = 0; i < pts.length; i++) {
    const b = blockOf[i];
    if (gr.ok[i]) okCount[b]++;
  }
  for (let i = 0; i < pts.length; i++) {
    const b = blockOf[i];
    if (gr.ok[i] === 0 && okCount[b] > 0) assert.equal(gr.weight[i], 0, `ok = 0 の点 ${i} の重みは 0`);
    if (gr.ok[i] === 1) assertClose(gr.weight[i], pops[b] / okCount[b], 1e-9, `点 ${i}`);
    blockSum[b] += gr.weight[i];
    total += gr.weight[i];
  }
  // 重みの合計は人口の合計。町丁目ごとの合計も人口に一致
  assertClose(total, pops.reduce((a, b) => a + b, 0), 1e-9);
  for (let b = 0; b < 6; b++) assertClose(blockSum[b], pops[b], 1e-9, `町丁目 ${b}`);
  // ok = 1 の点が 1 つもない町丁目 4 は grid.weight（= 人口）をそのまま使う
  assert.equal(okCount[4], 0);
  assert.equal(gr.weight[15], grid.weight[15]);
  assert.equal(gr.weight[15], 5);
  // 面積基準の重み（ok）：ok = 1 の点だけ数える
  assert.equal(okOf.filter((x) => x === 1).length, 11);
  // 施設（10, 500）に届く点：道のそばの点は届き、ok = 0 の点は届かない
  for (let i = 0; i < pts.length; i++) if (!gr.ok[i]) assert.equal(gr.start[i + 1], gr.start[i]);
  assert.ok(gr.start[1] - gr.start[0] === 1, '(30, 100) から (10, 500) までは約 400 + 数 m');
});

test('gridReach.weight：block のない格子でも、ok を反映する', () => {
  const g = KotoWalk.createGraph(makeWalkJson([[0, 0], [0, 20]], [[0, 1, 200]]));
  const snap = KotoWalk.snapFacilities(g, []);
  const pts = [mToLonLat(5, 0), mToLonLat(900, 900)];
  const grid = { lon: Float64Array.from(pts.map((p) => p.lon)), lat: Float64Array.from(pts.map((p) => p.lat)), weight: Float64Array.of(3, 7) };
  const gr = KotoWalk.gridReach(g, snap, grid, 400);
  assert.deepEqual(Array.from(gr.ok), [1, 0]);
  assert.deepEqual(Array.from(gr.weight), [3, 0]);
});

// ------------------------------------------------------------------ weightsFor

/** 町丁目ごとの値を配る weightsFor の確認用に、block と点の数だけをもつ格子を作る。 */
function blockOnlyGrid(blockOf) {
  const n = blockOf.length;
  return { lon: new Float64Array(n), lat: new Float64Array(n), block: Int32Array.from(blockOf), weight: new Float64Array(n) };
}

test('weightsFor：手計算の例（町丁目 3 つ：すべて ok、一部が ok = 0、ok = 1 の点がない）', () => {
  // 点の並び：町丁目 0 と 1 と 2 を混ぜる
  //   点  : 0 1 2 3 4 5 6 7 8 9 10 11
  //   block: 0 1 2 1 0 1 2 0 1 0  2  1
  //   ok  : 1 1 0 0 1 0 0 1 1 1  0  0
  // 町丁目 0：点 0, 4, 7, 9 の 4 点すべて ok = 1 → 値 100 ÷ 4 = 25
  // 町丁目 1：点 1, 3, 5, 8, 11 の 5 点のうち ok = 1 は点 1 と 8 の 2 点 → 値 90 ÷ 2 = 45（ok = 0 の点は 0）
  // 町丁目 2：点 2, 6, 10 の 3 点とも ok = 0 → 値 30 を 3 点に均等に配る = 10
  const blockOf = [0, 1, 2, 1, 0, 1, 2, 0, 1, 0, 2, 1];
  const ok = Uint8Array.from([1, 1, 0, 0, 1, 0, 0, 1, 1, 1, 0, 0]);
  const grid = blockOnlyGrid(blockOf);
  const w = KotoWalk.weightsFor(grid, ok, [100, 90, 30]);
  assert.ok(w instanceof Float64Array);
  assert.deepEqual(Array.from(w), [25, 45, 10, 0, 25, 0, 10, 25, 45, 25, 10, 0]);
  // 合計は値の合計（町丁目 1 つずつも）
  assert.equal(Array.from(w).reduce((a, b) => a + b, 0), 220);

  // 値が 0 の町丁目は 0。割り切れない値は 1 点あたり 値 ÷ 点の数
  const w2 = KotoWalk.weightsFor(grid, ok, [0, 10, 1]);
  assert.deepEqual(Array.from(w2), [0, 5, 1 / 3, 0, 0, 0, 1 / 3, 0, 5, 0, 1 / 3, 0]);

  // 型付き配列の blockValues でも同じ
  assert.deepEqual(Array.from(KotoWalk.weightsFor(grid, ok, Float64Array.from([100, 90, 30]))), Array.from(w));

  // ok が全部 0 なら、全町丁目で均等に配る。全部 1 なら 値 ÷ 点の数
  assert.deepEqual(Array.from(KotoWalk.weightsFor(grid, new Uint8Array(12), [100, 90, 30])), [25, 18, 10, 18, 25, 18, 10, 25, 18, 25, 10, 18]);
  assert.deepEqual(Array.from(KotoWalk.weightsFor(grid, new Uint8Array(12).fill(1), [100, 90, 30])), [25, 18, 10, 18, 25, 18, 10, 25, 18, 25, 10, 18]);
});

test('weightsFor：格子点が 1 つもない町丁目の値は配られない（途中の町丁目も末尾も）', () => {
  // 町丁目 1 と 3（末尾）には点がない
  const grid = blockOnlyGrid([0, 0, 2]);
  const ok = Uint8Array.from([1, 0, 1]);
  const w = KotoWalk.weightsFor(grid, ok, [10, 999, 6, 888]);
  assert.deepEqual(Array.from(w), [10, 0, 6]);
  // 点が 0 個の格子でも動く
  const empty = blockOnlyGrid([]);
  assert.equal(KotoWalk.weightsFor(empty, new Uint8Array(0), [1, 2]).length, 0);
  assert.equal(KotoWalk.weightsFor(empty, new Uint8Array(0), []).length, 0);
});

test('weightsFor：blockValues の長さが町丁目の数に合わないと例外', () => {
  const grid = blockOnlyGrid([0, 1, 2, 2]);
  const ok = Uint8Array.from([1, 1, 1, 0]);
  assert.doesNotThrow(() => KotoWalk.weightsFor(grid, ok, [1, 2, 3]));
  assert.throws(() => KotoWalk.weightsFor(grid, ok, [1, 2]), RangeError); // 1 つ足りない
  assert.throws(() => KotoWalk.weightsFor(grid, ok, []), RangeError);
  // ok の長さが格子点の数と違う
  assert.throws(() => KotoWalk.weightsFor(grid, Uint8Array.from([1, 1, 1]), [1, 2, 3]), RangeError);
  // 配列でない・格子に block がない
  assert.throws(() => KotoWalk.weightsFor(grid, ok, null), TypeError);
  assert.throws(() => KotoWalk.weightsFor(grid, ok, 3), TypeError);
  assert.throws(() => KotoWalk.weightsFor({ lon: grid.lon, lat: grid.lat, weight: grid.weight }, ok, [1, 2, 3]), TypeError);
  // 値が数でない・負・有限でない
  for (const bad of [NaN, Infinity, -1, null, undefined, '5']) {
    assert.throws(() => KotoWalk.weightsFor(grid, ok, [1, bad, 3]), TypeError, String(bad));
  }
});

test('weightsFor：入力を書き換えない。結果は新しい配列', () => {
  const grid = blockOnlyGrid([0, 1, 1, 2, 0]);
  grid.weight = Float64Array.from([1, 2, 3, 4, 5]);
  const ok = Uint8Array.from([1, 0, 1, 0, 1]);
  const values = Object.freeze([100, 50, 30]); // 凍結した配列でも動く
  const gridCopy = { lon: grid.lon.slice(), lat: grid.lat.slice(), block: grid.block.slice(), weight: grid.weight.slice() };
  const okCopy = ok.slice();
  const w = KotoWalk.weightsFor(grid, ok, values);
  assert.deepEqual(grid, gridCopy);
  assert.deepEqual(ok, okCopy);
  assert.deepEqual(Array.from(values), [100, 50, 30]);
  assert.notEqual(w, grid.weight);
  w.fill(-1); // 結果を書き換えても入力に影響しない
  assert.deepEqual(grid, gridCopy);
  assert.deepEqual(Array.from(KotoWalk.weightsFor(grid, ok, values)), [50, 0, 50, 30, 50]); // 町丁目 2 は ok = 0 の 1 点だけ → 値をそのまま
  // typed array の blockValues も書き換えない
  const tv = Float64Array.from([100, 50, 30]);
  KotoWalk.weightsFor(grid, ok, tv);
  assert.deepEqual(Array.from(tv), [100, 50, 30]);
});

function handGridReach() {
  // 点 0：施設 0（300）, 1（700）／点 1：施設 1（500）／点 2：なし（ok = 0）／点 3：施設 0（100）, 1（900）, 2（1300）
  return {
    maxM: 1300,
    start: Int32Array.from([0, 2, 3, 3, 6]),
    fac: Int32Array.from([0, 1, 1, 0, 1, 2]),
    m: Float32Array.from([300, 700, 500, 100, 900, 1300]),
    ok: Uint8Array.from([1, 1, 0, 1]),
    weight: Float64Array.from([10, 20, 0, 40])
  };
}

test('countReach：手で数えた例', () => {
  const gr = handGridReach();
  const all = Uint8Array.from([1, 1, 1]);
  assert.deepEqual(Array.from(KotoWalk.countReach(gr, all, 800)), [2, 1, 0, 1]);
  assert.deepEqual(Array.from(KotoWalk.countReach(gr, all, 1000)), [2, 1, 0, 2]);
  assert.deepEqual(Array.from(KotoWalk.countReach(gr, all, 1300)), [2, 1, 0, 3]); // maxM ちょうどは使える
  assert.deepEqual(Array.from(KotoWalk.countReach(gr, all, 300)), [1, 0, 0, 1]); // 300 ちょうどは含む
  assert.deepEqual(Array.from(KotoWalk.countReach(gr, all, 99)), [0, 0, 0, 0]);
  // 施設 1 を外す
  assert.deepEqual(Array.from(KotoWalk.countReach(gr, Uint8Array.from([1, 0, 1]), 1300)), [1, 0, 0, 2]);
  // すべて外す
  assert.deepEqual(Array.from(KotoWalk.countReach(gr, new Uint8Array(3), 1300)), [0, 0, 0, 0]);
  assert.ok(KotoWalk.countReach(gr, all, 800) instanceof Int32Array);
});

test('countReach：limitM が gridReach.maxM より大きいと例外', () => {
  const all = Uint8Array.from([1, 1, 1]);
  const gr = handGridReach();
  assert.throws(() => KotoWalk.countReach(gr, all, 1300.5), RangeError);
  assert.throws(() => KotoWalk.countReach(gr, all, 1301), RangeError);
  assert.throws(() => KotoWalk.countReach(gr, all, Infinity), RangeError);
  assert.throws(() => KotoWalk.countReach(gr, all, NaN), RangeError);
  // gridReach の本物の結果でも：maxM = 500 で計算した結果に 800 は渡せない
  const { nodes, edges } = randomGeometric(100, 1500, 2, 4);
  const g = KotoWalk.createGraph(makeWalkJson(nodes, edges));
  const snap = KotoWalk.snapFacilities(g, [mToLonLat(300, 300), mToLonLat(900, 700)]);
  const grid = makeGrid([mToLonLat(100, 100), mToLonLat(700, 800)], [0, 0], [100]);
  const real = KotoWalk.gridReach(g, snap, grid, 500);
  assert.equal(real.maxM, 500);
  assert.throws(() => KotoWalk.countReach(real, Uint8Array.of(1, 1), 800), RangeError);
  assert.throws(() => KotoWalk.countReach(real, Uint8Array.of(1, 1), 500.001), RangeError);
  assert.equal(KotoWalk.countReach(real, Uint8Array.of(1, 1), 500).length, 2);
  assert.equal(KotoWalk.countReach(real, Uint8Array.of(1, 1), 400).length, 2);
  // maxM をもたない結果（古い形）も、数えずに例外
  assert.throws(() => KotoWalk.countReach({ start: gr.start, fac: gr.fac, m: gr.m, ok: gr.ok }, all, 800), RangeError);
});

test('shareBelow：手で数えた例', () => {
  const counts = Int32Array.from([2, 1, 0, 1]);
  const weights = Float64Array.from([10, 20, 30, 40]); // 合計 100
  const approx = (r, below, equal) => {
    assertClose(r.below, below, 1e-12);
    assertClose(r.equal, equal, 1e-12);
  };
  approx(KotoWalk.shareBelow(counts, weights, 1), 0.3, 0.6);
  approx(KotoWalk.shareBelow(counts, weights, 2), 0.9, 0.1);
  approx(KotoWalk.shareBelow(counts, weights, 0), 0, 0.3);
  approx(KotoWalk.shareBelow(counts, weights, 5), 1, 0);
  approx(KotoWalk.shareBelow(counts, new Float64Array(4).fill(1), 1), 0.25, 0.5); // 面積基準（同じ重み）
  approx(KotoWalk.shareBelow(counts, new Float64Array(4), 1), 0, 0); // 重みの合計が 0
  approx(KotoWalk.shareBelow(new Int32Array(0), new Float64Array(0), 1), 0, 0);
});

test('blockStats：手で数えた例（n、min、max、奇数・偶数個の中央値、ok = 0 の点、n = 0、格子点のない町丁目）', () => {
  // 町丁目 0：ok = 1 が 3 点（奇数）。ok = 0 の点に大きな値 99 があるが数えない
  // 町丁目 1：ok = 1 が 4 点（偶数）。中央の 2 つ 2 と 5 の平均 3.5
  // 町丁目 2：すべて ok = 0（n = 0）
  // 町丁目 3：格子点が 1 つもない
  // 町丁目 4：ok = 1 が 1 点
  // 町丁目 5：ok = 1 が 2 点。中央の 2 つ 3 と 4 の平均 3.5（4 と 3 の順で並ぶ）
  const block = Int32Array.from([0, 1, 0, 2, 1, 0, 1, 1, 0, 2, 4, 5, 5]);
  const ok = Uint8Array.from([1, 1, 1, 0, 1, 1, 1, 1, 0, 0, 1, 1, 1]);
  const counts = Int32Array.from([7, 5, 1, 50, 2, 4, 0, 9, 99, 60, 8, 4, 3]);
  const grid = { lon: new Float64Array(13), lat: new Float64Array(13), block, weight: new Float64Array(13) };
  const r = KotoWalk.blockStats(grid, ok, counts, 6);
  // 町丁目 0：ok = 1 の値は 7, 1, 4 → 並べて 1, 4, 7
  // 町丁目 1：5, 2, 0, 9 → 0, 2, 5, 9
  assert.deepEqual(Array.from(r.n), [3, 4, 0, 0, 1, 2]);
  assert.equal(r.min[0], 1);
  assert.equal(r.median[0], 4);
  assert.equal(r.max[0], 7);
  assert.equal(r.min[1], 0);
  assert.equal(r.median[1], 3.5);
  assert.equal(r.max[1], 9);
  for (const b of [2, 3]) {
    assert.ok(Number.isNaN(r.min[b]) && Number.isNaN(r.median[b]) && Number.isNaN(r.max[b]), `町丁目 ${b} は NaN`);
  }
  assert.equal(r.min[4], 8);
  assert.equal(r.median[4], 8);
  assert.equal(r.max[4], 8);
  assert.equal(r.min[5], 3);
  assert.equal(r.median[5], 3.5);
  assert.equal(r.max[5], 4);
  // 型と長さ（どれも blockCount）
  assert.ok(r.n instanceof Int32Array);
  assert.ok(r.min instanceof Float64Array && r.median instanceof Float64Array && r.max instanceof Float64Array);
  for (const k of ['n', 'min', 'median', 'max']) assert.equal(r[k].length, 6, k);
});

test('blockStats：n の合計は ok = 1 の点の数。末尾に格子点のない町丁目があっても長さは blockCount', () => {
  const grid = {
    lon: new Float64Array(3), lat: new Float64Array(3),
    block: Int32Array.from([0, 0, 2]), weight: new Float64Array(3)
  };
  const r = KotoWalk.blockStats(grid, Uint8Array.of(1, 0, 1), Int32Array.of(3, 4, 5), 5);
  assert.deepEqual(Array.from(r.n), [1, 0, 1, 0, 0]);
  assert.equal(r.median[0], 3);
  assert.equal(r.median[2], 5);
  assert.ok(Number.isNaN(r.median[1]) && Number.isNaN(r.max[3]) && Number.isNaN(r.min[4]));
  // 格子点が 0 個・町丁目が 0 個
  const empty = { lon: new Float64Array(0), lat: new Float64Array(0), block: new Int32Array(0), weight: new Float64Array(0) };
  const e = KotoWalk.blockStats(empty, new Uint8Array(0), new Int32Array(0), 2);
  assert.deepEqual(Array.from(e.n), [0, 0]);
  assert.ok(Number.isNaN(e.min[0]) && Number.isNaN(e.median[1]));
  assert.equal(KotoWalk.blockStats(empty, new Uint8Array(0), new Int32Array(0), 0).n.length, 0);
});

test('blockStats：countReach の結果と組み合わせた手計算、入力を書き換えない、引数の検査', () => {
  const gr = handGridReach(); // 格子点 4 つ、ok = [1, 1, 0, 1]
  const grid = { lon: new Float64Array(4), lat: new Float64Array(4), block: Int32Array.from([0, 0, 1, 1]), weight: new Float64Array(4) };
  const counts = KotoWalk.countReach(gr, Uint8Array.of(1, 1, 1), 1300); // [2, 1, 0, 3]
  const copyCounts = Int32Array.from(counts);
  const copyOk = Uint8Array.from(gr.ok);
  const r = KotoWalk.blockStats(grid, gr.ok, counts, 2);
  assert.deepEqual(Array.from(r.n), [2, 1]);
  assert.deepEqual([r.min[0], r.median[0], r.max[0]], [1, 1.5, 2]);
  assert.deepEqual([r.min[1], r.median[1], r.max[1]], [3, 3, 3]); // ok = 0 の点（0 件）は数えない
  assert.deepEqual(Array.from(counts), Array.from(copyCounts));
  assert.deepEqual(Array.from(gr.ok), Array.from(copyOk));
  // 長さが合わない
  assert.throws(() => KotoWalk.blockStats(grid, Uint8Array.of(1, 1, 1), counts, 2), RangeError);
  assert.throws(() => KotoWalk.blockStats(grid, gr.ok, Int32Array.of(1, 2, 3), 2), RangeError);
  // blockCount が小さすぎる（格子点の町丁目の番号が収まらない）
  assert.throws(() => KotoWalk.blockStats(grid, gr.ok, counts, 1), RangeError);
  assert.throws(() => KotoWalk.blockStats(grid, gr.ok, counts, -1), TypeError);
  assert.throws(() => KotoWalk.blockStats(grid, gr.ok, counts, 1.5), TypeError);
});

// ------------------------------------------------------------------ 実データ（blocks.geojson・walk.json・facilities.json）

const DATA_DIR = path.join(__dirname, '..', 'site', 'data', 'koto');
let realCache = null;
function realData() {
  if (!realCache) {
    const blocks = JSON.parse(fs.readFileSync(BLOCKS_PATH, 'utf8'));
    const walkJson = JSON.parse(fs.readFileSync(path.join(DATA_DIR, 'walk.json'), 'utf8'));
    const facilities = JSON.parse(fs.readFileSync(path.join(DATA_DIR, 'facilities.json'), 'utf8'));
    const graph = KotoWalk.createGraph(walkJson);
    const snap = KotoWalk.snapFacilities(graph, facilities);
    const grid = KotoWalk.buildGrid(blocks, 100);
    const t0 = process.hrtime.bigint();
    const gr = KotoWalk.gridReach(graph, snap, grid, 1200);
    const gridMs = Number(process.hrtime.bigint() - t0) / 1e6;
    realCache = { blocks, walkJson, facilities, graph, snap, grid, gr, gridMs };
  }
  return realCache;
}

test('実データ：locate が全ノード総当たりと一致（点 150 個。海の上・区外を含む）', (t) => {
  const { graph, facilities } = realData();
  assert.ok(graph.nodeCount > 50000);
  const r = rng(2026);
  let far = 0;
  let multi = 0;
  let maxCand = 0;
  const pts = [];
  // 区の内外に散らす（経度 139.76〜139.86、緯度 35.60〜35.72）。施設の位置と、固定の点（海の上、依頼のあった地点）も入れる
  for (let i = 0; i < 100; i++) pts.push([139.76 + r() * 0.10, 35.60 + r() * 0.12]);
  for (let i = 0; i < 40; i++) pts.push([facilities[i * 13].lon, facilities[i * 13].lat]);
  pts.push([139.780, 35.595], [139.81088, 35.66534], [139.800, 35.600], [139.74, 35.50], [139.9, 35.7], [0, 0]);
  for (const [lon, lat] of pts) {
    const want = bruteLocate(graph, lon, lat);
    const got = graph.locate(lon, lat);
    assert.deepEqual(Array.from(got.nodes), want.nodes.map(([v]) => v), `点 ${lon},${lat}`);
    for (let k = 0; k < want.nodes.length; k++) assertClose(got.offsetM[k], want.nodes[k][1], 1e-3);
    assert.equal(got.nearestM, want.d0);
    if (want.nodes.length === 0) far++;
    if (want.nodes.length > 1) multi++;
    maxCand = Math.max(maxCand, want.nodes.length);
  }
  assert.ok(far >= 3 && multi >= 50, `候補なし ${far}、複数候補 ${multi}`);
  t.diagnostic(`実データの locate：点 ${pts.length} 個、候補なし ${far}、候補が複数 ${multi}、候補数の最大 ${maxCand}`);
});

test('実データ：snapFacilities は施設ごとに総当たりと同じ候補をもち、gridReach は reachFrom と同じ値', () => {
  const { graph, facilities, snap, grid, gr } = realData();
  assert.equal(snap.start.length, facilities.length + 1);
  for (let i = 0; i < facilities.length; i += 7) {
    const want = bruteLocate(graph, facilities[i].lon, facilities[i].lat);
    assert.deepEqual(Array.from(snap.node.subarray(snap.start[i], snap.start[i + 1])), want.nodes.map(([v]) => v), `施設 ${i}`);
  }
  assert.equal(gr.maxM, 1200);
  assert.equal(gr.ok.length, grid.lon.length);
  for (let i = 0; i < grid.lon.length; i += 61) {
    const loc = graph.locate(grid.lon[i], grid.lat[i]);
    assert.equal(gr.ok[i], loc.nodes.length > 0 ? 1 : 0);
    const fm = KotoWalk.facilityMetersFromDist(snap, graph.reachFrom(loc, 1200).dist, 1200);
    const viaGrid = new Float32Array(facilities.length).fill(Infinity);
    for (let p = gr.start[i]; p < gr.start[i + 1]; p++) viaGrid[gr.fac[p]] = gr.m[p];
    assert.deepEqual(Array.from(viaGrid), Array.from(fm), `格子点 ${i}`);
  }
});

test('実データ：gridReach.weight の合計は人口の合計。ok = 0 の点の重みは 0', (t) => {
  const { blocks, facilities, grid, gr, gridMs } = realData();
  const np = grid.lon.length;
  assert.equal(gr.weight.length, np);
  const popTotal = blocks.features.reduce((s, f) => s + f.properties.pop, 0);
  assert.equal(popTotal, 524310);

  let wsum = 0;
  let ok0 = 0;
  let nonzeroOk0 = 0;
  for (let i = 0; i < np; i++) {
    wsum += gr.weight[i];
    if (gr.ok[i] === 0) {
      ok0++;
      if (gr.weight[i] !== 0) nonzeroOk0++;
    }
  }
  assertClose(wsum, 524310, 1e-6, 'weight の合計');
  assert.ok(ok0 > 0, 'ok = 0 の点がある（川や海の上）');
  assert.equal(nonzeroOk0, 0, 'ok = 0 の点の重みは 0');

  // 町丁目ごと：ok = 1 の点の重み = 人口 ÷ ok = 1 の点の数、合計 = 人口
  const nb = blocks.features.length;
  const okCnt = new Int32Array(nb);
  const sumW = new Float64Array(nb);
  for (let i = 0; i < np; i++) {
    if (gr.ok[i]) okCnt[grid.block[i]]++;
    sumW[grid.block[i]] += gr.weight[i];
  }
  let noOkBlocks = 0;
  for (let b = 0; b < nb; b++) {
    const pop = blocks.features[b].properties.pop;
    assertClose(sumW[b], pop, 1e-6, `町丁目 ${b}（${blocks.features[b].properties.name}）`);
    if (okCnt[b] === 0 && pop > 0) noOkBlocks++;
  }
  for (let i = 0; i < np; i++) {
    if (gr.ok[i]) assertClose(gr.weight[i], blocks.features[grid.block[i]].properties.pop / okCnt[grid.block[i]], 1e-9);
  }
  // 面積基準の重み（ok）の合計 = ok = 1 の点の数
  const okSum = Array.from(gr.ok).reduce((a, b) => a + b, 0);
  assert.equal(okSum, np - ok0);
  // shareBelow：below + equal + above = 1（人口基準）
  const counts = KotoWalk.countReach(gr, new Uint8Array(facilities.length).fill(1), 800);
  const sb = KotoWalk.shareBelow(counts, gr.weight, 5);
  assert.ok(sb.below >= 0 && sb.below + sb.equal <= 1 + 1e-12);
  t.diagnostic(`実データ gridReach(上限 1200 m)：${gridMs.toFixed(0)} ms、格子点 ${np}、ok = 0 の点 ${ok0}、ok = 1 の点がない町丁目（人口 1 以上）${noOkBlocks}、weight 合計 ${wsum}`);
});

test('実データ：weightsFor に pop を渡すと gridReach.weight と全格子点で一致する', (t) => {
  const { blocks, grid, gr } = realData();
  const np = grid.lon.length;
  const pops = blocks.features.map((f) => f.properties.pop);
  const w = KotoWalk.weightsFor(grid, gr.ok, pops);
  assert.equal(w.length, np);
  let maxRel = 0;
  let exact = 0;
  for (let i = 0; i < np; i++) {
    if (w[i] === gr.weight[i]) exact++;
    const diff = Math.abs(w[i] - gr.weight[i]);
    const rel = diff / Math.max(1e-300, Math.abs(gr.weight[i]));
    if (diff > 0 && rel > maxRel) maxRel = rel;
    // gridReach は町丁目の人口を grid.weight の和から求めるので、浮動小数点の丸め（相対 1e-12 程度）までは食い違いうる
    assert.ok(diff <= 1e-9 * Math.max(1, Math.abs(gr.weight[i])), `格子点 ${i}：weightsFor ${w[i]}、gridReach.weight ${gr.weight[i]}`);
  }
  // ok = 0 の点は完全に 0 で一致
  for (let i = 0; i < np; i++) if (gr.ok[i] === 0 && gr.weight[i] === 0) assert.equal(w[i], 0);
  t.diagnostic(`格子点 ${np}、完全に同じ値 ${exact}、最大の相対差 ${maxRel}`);
});

test('実データ：weightsFor に町丁目ごとに異なる正の値を渡すと、合計が値の合計に一致し、ok = 0 の点の重みは 0', () => {
  const { blocks, grid, gr } = realData();
  const nb = blocks.features.length;
  const np = grid.lon.length;
  // 町丁目ごとに異なる正の数（人口とは無関係）
  const values = [];
  for (let b = 0; b < nb; b++) values.push(1 + ((b * 37) % 101) + b / 1000);
  assert.equal(new Set(values).size, nb);
  const valuesCopy = values.slice();
  const w = KotoWalk.weightsFor(grid, gr.ok, values);
  assert.deepEqual(values, valuesCopy, 'blockValues を書き換えない');

  const okCnt = new Int32Array(nb);
  const sumW = new Float64Array(nb);
  const ptCnt = new Int32Array(nb);
  for (let i = 0; i < np; i++) {
    ptCnt[grid.block[i]]++;
    if (gr.ok[i]) okCnt[grid.block[i]]++;
    sumW[grid.block[i]] += w[i];
  }
  let total = 0;
  for (let i = 0; i < np; i++) {
    total += w[i];
    const b = grid.block[i];
    if (gr.ok[i]) assertClose(w[i], values[b] / okCnt[b], 1e-9, `点 ${i}`);
    else if (okCnt[b] > 0) assert.equal(w[i], 0, `ok = 0 の点 ${i} の重みは 0`);
    else assertClose(w[i], values[b] / ptCnt[b], 1e-9, `ok = 1 の点がない町丁目の点 ${i}`);
  }
  // 実データでは、すべての町丁目に格子点がある。合計は値の合計に一致し、町丁目ごとの合計も一致
  assert.ok(ptCnt.every((c) => c > 0), 'すべての町丁目に格子点がある');
  assertClose(total, values.reduce((a, b) => a + b, 0), 1e-6, '重みの合計');
  for (let b = 0; b < nb; b++) {
    assertClose(sumW[b], values[b], 1e-9, `町丁目 ${b}`);
  }
  // ok = 0 の点は、ok = 1 の点がある町丁目では 0
  let ok0 = 0;
  for (let i = 0; i < np; i++) if (gr.ok[i] === 0) ok0++;
  assert.ok(ok0 > 0, 'ok = 0 の点がある');
});

test('実データ：weightsFor は blockValues の長さが町丁目の数と合わないと例外（短いほう）', () => {
  const { blocks, grid, gr } = realData();
  const nb = blocks.features.length;
  assert.equal(Math.max(...grid.block) + 1, nb, '最後の町丁目にも格子点がある');
  const ones = (n) => new Array(n).fill(1);
  assert.doesNotThrow(() => KotoWalk.weightsFor(grid, gr.ok, ones(nb)));
  assert.throws(() => KotoWalk.weightsFor(grid, gr.ok, ones(nb - 1)), RangeError);
  assert.throws(() => KotoWalk.weightsFor(grid, gr.ok, ones(Math.floor(nb / 2))), RangeError);
  assert.throws(() => KotoWalk.weightsFor(grid, gr.ok, []), RangeError);
  // ok の長さが違う
  assert.throws(() => KotoWalk.weightsFor(grid, gr.ok.subarray(1), ones(nb)), RangeError);
});

test('実データ：weightsFor は入力を書き換えない（grid、ok、gridReach、blockValues）', () => {
  const { blocks, grid, gr } = realData();
  const pops = deepFreeze(blocks.features.map((f) => f.properties.pop));
  const gridCopy = { lon: grid.lon.slice(), lat: grid.lat.slice(), block: grid.block.slice(), weight: grid.weight.slice() };
  const grCopy = { maxM: gr.maxM, maxCost: gr.maxCost, start: gr.start.slice(), fac: gr.fac.slice(), m: gr.m.slice(), ok: gr.ok.slice(), weight: gr.weight.slice() };
  KotoWalk.weightsFor(grid, gr.ok, pops);
  KotoWalk.weightsFor(grid, gr.ok, pops);
  assert.deepEqual(grid, gridCopy);
  assert.deepEqual(gr, grCopy);
  assert.deepEqual(Array.from(pops), blocks.features.map((f) => f.properties.pop));
});

test('実データ：5 町丁目の届く施設数（記録用の値）と、問題の地点（経度 139.81088・緯度 35.66534）', (t) => {
  const { blocks, facilities, graph, snap, gr } = realData();
  const mask = new Uint8Array(facilities.length).fill(1);
  const lines = [];
  for (const name of ['東雲一丁目', '亀戸二丁目', '有明一丁目', '豊洲五丁目', '東陽四丁目']) {
    const p = blocks.features.find((f) => f.properties.name === name).properties;
    const loc = graph.locate(p.cx, p.cy);
    assert.ok(loc.nodes.length > 0, name);
    const row = [];
    for (const min of [5, 10, 15]) {
      const maxM = min * KotoWalk.SPEED_M_PER_MIN;
      const fm = KotoWalk.facilityMetersFromDist(snap, graph.reachFrom(loc, maxM).dist, maxM);
      const c = Array.from(fm).filter((x) => x !== Infinity).length;
      const below = KotoWalk.shareBelow(KotoWalk.countReach(gr, mask, maxM), gr.weight, c).below;
      row.push(`${min}分 ${c} 施設（人口基準 below ${(below * 100).toFixed(1)}%）`);
    }
    lines.push(`${name}：${row.join('、')}`);
  }
  // 問題の地点：最寄りの 1 ノードの選ばれ方で 1 件にも 40 件にもなっていた
  const loc = graph.locate(139.81088, 35.66534);
  const maxM = 10 * KotoWalk.SPEED_M_PER_MIN;
  const fm = KotoWalk.facilityMetersFromDist(snap, graph.reachFrom(loc, maxM).dist, maxM);
  const c = Array.from(fm).filter((x) => x !== Infinity).length;
  assert.ok(loc.nodes.length > 1, '候補が複数ある');
  // 候補を 1 つずつ単独の始点にしたときの届く施設数の範囲の中に入る（候補すべてを通れるので、単独のどれより少なくはならない）
  let minSingle = Infinity;
  let maxSingle = 0;
  for (let k = 0; k < loc.nodes.length; k++) {
    const single = { nodes: Int32Array.of(loc.nodes[k]), offsetM: Float32Array.of(loc.offsetM[k]), nearestM: loc.nearestM };
    const f1 = KotoWalk.facilityMetersFromDist(snap, graph.reachFrom(single, maxM).dist, maxM);
    const c1 = Array.from(f1).filter((x) => x !== Infinity).length;
    minSingle = Math.min(minSingle, c1);
    maxSingle = Math.max(maxSingle, c1);
    assert.ok(c >= c1, `候補 ${k} だけを始点にしたときより少ない`);
  }
  assert.ok(c >= maxSingle);
  t.diagnostic(lines.join(' ／ ') + ` ／ 問題の地点（10分）：候補 ${loc.nodes.length} 個、${c} 施設（候補 1 つずつだと ${minSingle}〜${maxSingle} 施設）`);
});


// ------------------------------------------------------------------ ブラウザの読み込み

test('実データ：blockStats は町丁目ごとの n の合計が ok = 1 の格子点の総数に一致し、素朴な実装と一致する', (t) => {
  const { blocks, facilities, grid, gr } = realData();
  const nb = blocks.features.length;
  assert.equal(nb, 155);
  const np = grid.lon.length;
  const counts = KotoWalk.countReach(gr, new Uint8Array(facilities.length).fill(1), 800);
  const r = KotoWalk.blockStats(grid, gr.ok, counts, nb);
  for (const k of ['n', 'min', 'median', 'max']) assert.equal(r[k].length, nb, k);

  let okTotal = 0;
  for (let i = 0; i < np; i++) if (gr.ok[i]) okTotal++;
  let nSum = 0;
  for (let b = 0; b < nb; b++) nSum += r.n[b];
  assert.equal(nSum, okTotal, 'n の合計 = ok = 1 の格子点の総数');

  // 仕様の文をそのまま書いた素朴な実装（町丁目ごとに配列を作って並べ替える）と比べる
  let emptyBlocks = 0;
  let halfMedians = 0;
  for (let b = 0; b < nb; b++) {
    const v = [];
    for (let i = 0; i < np; i++) if (grid.block[i] === b && gr.ok[i] === 1) v.push(counts[i]);
    v.sort((a, c) => a - c);
    assert.equal(r.n[b], v.length, `町丁目 ${b} の n`);
    if (v.length === 0) {
      emptyBlocks++;
      assert.ok(Number.isNaN(r.min[b]) && Number.isNaN(r.median[b]) && Number.isNaN(r.max[b]), `町丁目 ${b} は NaN`);
      continue;
    }
    const med = v.length % 2 === 1 ? v[(v.length - 1) / 2] : (v[v.length / 2 - 1] + v[v.length / 2]) / 2;
    if (med % 1 !== 0) halfMedians++;
    assert.equal(r.min[b], v[0], `町丁目 ${b} の min`);
    assert.equal(r.max[b], v[v.length - 1], `町丁目 ${b} の max`);
    assert.equal(r.median[b], med, `町丁目 ${b} の median`);
    assert.ok(r.min[b] <= r.median[b] && r.median[b] <= r.max[b]);
  }
  t.diagnostic(`実データ blockStats：町丁目 ${nb}、格子点 ${np}、ok = 1 の点 ${okTotal}、n = 0 の町丁目 ${emptyBlocks}、中央値が .5 の町丁目 ${halfMedians}`);
});

test('ブラウザ形式：module のない環境で <script> として読むと KotoWalk になる', () => {
  const src = fs.readFileSync(WALK_PATH, 'utf8');
  const sandbox = {};
  vm.createContext(sandbox);
  vm.runInContext(src, sandbox);
  assert.equal(typeof sandbox.KotoWalk, 'object');
  for (const name of ['distM', 'createGraph', 'snapFacilities', 'facilityMetersFromDist', 'buildGrid', 'gridReach', 'weightsFor', 'countReach', 'shareBelow']) {
    assert.equal(typeof sandbox.KotoWalk[name], 'function', name);
  }
  assert.equal(sandbox.KotoWalk.SPEED_M_PER_MIN, 80);
  assert.equal(sandbox.KotoWalk.SNAP_MAX_M, 150);
  assert.equal(sandbox.KotoWalk.SNAP_MARGIN_M, 20);
  // require で得たものと同じ公開関数の一覧
  assert.deepEqual(Object.keys(sandbox.KotoWalk).sort(), Object.keys(KotoWalk).sort());
  assert.ok(!/\b(import|export)\s/.test(src.replace(/\/\*[\s\S]*?\*\//g, '')), 'ES modules を使わない');
});

// ------------------------------------------------------------------ 速度の目安

/** 道路網に似せたグラフ：交差点を約 100 m の格子に置いてゆらがせ、道（辺）を 3 つに分けてノードを置く。 */
function streetNetwork(cols, rows, seed) {
  const r = rng(seed);
  const spacing = 100;
  const nodes = [];
  const edges = [];
  const idx = (c, rr) => rr * cols + c;
  for (let rr = 0; rr < rows; rr++) {
    for (let c = 0; c < cols; c++) {
      nodes.push([c * spacing + (r() - 0.5) * 12, rr * spacing + (r() - 0.5) * 12]);
    }
  }
  const addRoad = (a, b) => {
    const [ax, ay] = nodes[a];
    const [bx, by] = nodes[b];
    const len = Math.hypot(bx - ax, by - ay);
    let prev = a;
    for (let s = 1; s <= 3; s++) {
      let cur = b;
      if (s < 3) {
        cur = nodes.length;
        nodes.push([ax + (bx - ax) * s / 3 + (r() - 0.5) * 3, ay + (by - ay) * s / 3 + (r() - 0.5) * 3]);
      }
      const d = Math.hypot(nodes[cur][0] - nodes[prev][0], nodes[cur][1] - nodes[prev][1]);
      edges.push([prev, cur, Math.max(1, Math.round(d * 10))]);
      prev = cur;
    }
    return len;
  };
  for (let rr = 0; rr < rows; rr++) {
    for (let c = 0; c < cols; c++) {
      if (c + 1 < cols && r() < 0.97) addRoad(idx(c, rr), idx(c + 1, rr));
      if (rr + 1 < rows && r() < 0.97) addRoad(idx(c, rr), idx(c, rr + 1));
    }
  }
  return { nodes, edges, spacing, cols, rows };
}

test('速度の目安：ノード約6万・辺約7万で、locate・reachFrom（上限 1200 m）と gridReach（格子点 4,500・施設 600）', (t) => {
  const net = streetNetwork(110, 110, 2026);
  const json = makeWalkJson(net.nodes, net.edges);
  assert.ok(net.nodes.length > 55000 && net.nodes.length < 65000, `ノード ${net.nodes.length}`);
  assert.ok(net.edges.length > 65000 && net.edges.length < 75000, `辺 ${net.edges.length}`);
  assert.ok(net.edges.every((e) => e[2] <= 400), '辺は 40 m 以下');

  const t0 = process.hrtime.bigint();
  const g = KotoWalk.createGraph(json);
  const buildMs = Number(process.hrtime.bigint() - t0) / 1e6;

  // locate と reachFrom 1 回の時間（出発点は乱数。最初の 30 回は温めるので測らない）
  const r = rng(5);
  const times = [];
  const locTimes = [];
  let reachedSum = 0;
  let candSum = 0;
  for (let k = 0; k < 330; k++) {
    const src = Math.floor(r() * g.nodeCount);
    const px = g.lon(src) + (r() - 0.5) * 0.0004;
    const py = g.lat(src) + (r() - 0.5) * 0.0004;
    const l0 = process.hrtime.bigint();
    const loc = g.locate(px, py);
    const a = process.hrtime.bigint();
    const res = g.reachFrom(loc, 1200);
    const b = process.hrtime.bigint();
    if (k >= 30) {
      locTimes.push(Number(a - l0) / 1e6);
      times.push(Number(b - a) / 1e6);
      reachedSum += res.reached.length;
      candSum += loc.nodes.length;
    }
  }
  times.sort((x, y) => x - y);
  locTimes.sort((x, y) => x - y);
  const median = times[times.length >> 1];
  const mean = times.reduce((s, x) => s + x, 0) / times.length;
  const p95 = times[Math.floor(times.length * 0.95)];
  const locMedian = locTimes[locTimes.length >> 1];

  // 格子点 4,500（75×60、間隔 100 m、中央に置く）と施設 600
  const width = (net.cols - 1) * net.spacing;
  const gridLon = [];
  const gridLat = [];
  const x0 = (width - 74 * 100) / 2;
  const y0 = (width - 59 * 100) / 2;
  for (let j = 0; j < 60; j++) {
    for (let i = 0; i < 75; i++) {
      const p = mToLonLat(x0 + i * 100, y0 + j * 100);
      gridLon.push(p.lon);
      gridLat.push(p.lat);
    }
  }
  const grid = {
    lon: Float64Array.from(gridLon), lat: Float64Array.from(gridLat),
    block: new Int32Array(4500), weight: new Float64Array(4500).fill(1)
  };
  const facilities = [];
  for (let i = 0; i < 600; i++) facilities.push(mToLonLat(x0 + r() * 7400, y0 + r() * 5900));
  const s0 = process.hrtime.bigint();
  const snap = KotoWalk.snapFacilities(g, facilities);
  const snapMs = Number(process.hrtime.bigint() - s0) / 1e6;
  for (let i = 0; i < 600; i++) assert.ok(snap.start[i + 1] > snap.start[i], `施設 ${i} に候補ノードがある`);

  const g0 = process.hrtime.bigint();
  const gr = KotoWalk.gridReach(g, snap, grid, 1200);
  const gridMs = Number(process.hrtime.bigint() - g0) / 1e6;
  assert.equal(gr.ok.length, 4500);
  assert.ok(gr.ok.every((v) => v === 1));

  const g1 = process.hrtime.bigint();
  const gr2 = KotoWalk.gridReach(g, snap, grid, 1200);
  const gridMs2 = Number(process.hrtime.bigint() - g1) / 1e6;
  assert.deepEqual(Array.from(gr2.fac.slice(0, 1000)), Array.from(gr.fac.slice(0, 1000)), '同じ入力なら同じ結果');

  const c0 = process.hrtime.bigint();
  const mask = new Uint8Array(600).fill(1);
  const counts = KotoWalk.countReach(gr, mask, 800);
  const share = KotoWalk.shareBelow(counts, grid.weight, 3);
  const countMs = Number(process.hrtime.bigint() - c0) / 1e6;
  assert.ok(share.below >= 0 && share.below <= 1);

  // 結果の健全性：どの格子点の距離も上限以内で、80 m/分の 15 分 = 1200 m
  for (let p = 0; p < gr.m.length; p += 97) assert.ok(gr.m[p] <= 1200);

  t.diagnostic(
    `ノード ${g.nodeCount}、辺 ${g.edgeCount}。createGraph ${buildMs.toFixed(1)} ms。` +
    `locate 300 回：中央値 ${locMedian.toFixed(4)} ms、候補数の平均 ${(candSum / times.length).toFixed(1)}。` +
    `reachFrom(上限1200 m) 300 回：中央値 ${median.toFixed(3)} ms、平均 ${mean.toFixed(3)} ms、95% ${p95.toFixed(3)} ms、` +
    `1 回あたり届くノード数の平均 ${(reachedSum / times.length).toFixed(0)}。` +
    `snapFacilities(600) ${snapMs.toFixed(1)} ms。` +
    `gridReach(格子点 4500・施設 600・上限 1200 m) 1 回目 ${gridMs.toFixed(0)} ms、2 回目 ${gridMs2.toFixed(0)} ms` +
    `（出力の延べ ${gr.fac.length} 件）。countReach+shareBelow ${countMs.toFixed(2)} ms`
  );
  // 緩い上限（遅すぎる実装の検出だけが目的。環境の差で落ちない値にしてある）
  assert.ok(median < 50, `reachFrom の中央値 ${median} ms`);
  assert.ok(gridMs < 60000, `gridReach ${gridMs} ms`);
});

// ------------------------------------------------------------------ 距離の換算に使う緯度（refLat。city.json の lat0）

/** refLat での直線距離（refLat は distM の第5引数）で求める、総当たりの候補ノード。bruteLocate の refLat つき。 */
function bruteLocateAt(g, lon, lat, refLat) {
  const all = [];
  let d0 = Infinity;
  for (let i = 0; i < g.nodeCount; i++) {
    const d = KotoWalk.distM(lon, lat, g.lon(i), g.lat(i), refLat);
    all.push([i, d]);
    if (d < d0) d0 = d;
  }
  if (!(d0 <= 150)) return { nodes: [], d0: Infinity };
  const radius = Math.min(d0 + 20, 150);
  return { nodes: all.filter(([, d]) => d <= radius).sort((a, b) => a[1] - b[1] || a[0] - b[0]), d0 };
}

test('refLat：mPerDegLon と distM。渡さないときは 35.65 度のまま', () => {
  assert.equal(KotoWalk.DEFAULT_REF_LAT, 35.65);
  assert.equal(KotoWalk.mPerDegLon(), M_PER_DEG_LON);
  assert.equal(KotoWalk.mPerDegLon(undefined), M_PER_DEG_LON);
  assert.equal(KotoWalk.mPerDegLon(null), M_PER_DEG_LON);
  assert.equal(KotoWalk.mPerDegLon(35.65), M_PER_DEG_LON);
  assert.equal(KotoWalk.mPerDegLon(0), 111320);
  assertClose(KotoWalk.mPerDegLon(33.98), 111320 * Math.cos(33.98 * Math.PI / 180), 1e-9);
  assert.ok(KotoWalk.mPerDegLon(33.98) > M_PER_DEG_LON, '緯度が低いほど経度1度は長い');
  for (const bad of [91, -90.5, NaN, Infinity, 'abc']) assert.throws(() => KotoWalk.mPerDegLon(bad), RangeError, String(bad));

  // distM：第5引数なし = 35.65 度、あり = その緯度の式
  assert.equal(KotoWalk.distM(139.7, 35.6, 139.701, 35.602), KotoWalk.distM(139.7, 35.6, 139.701, 35.602, 35.65));
  const m33 = KotoWalk.mPerDegLon(33.98);
  assertClose(KotoWalk.distM(134.0, 33.98, 134.001, 33.982, 33.98), Math.hypot(0.001 * m33, 0.002 * M_PER_DEG_LAT), 1e-9);
  // 南北だけの距離は、緯度によらない
  assert.equal(KotoWalk.distM(134, 33.98, 134, 33.99, 33.98), KotoWalk.distM(134, 33.98, 134, 33.99));
});

test('refLat：createGraph は渡した緯度で距離を換算する（locate・nearest が総当たりと一致）。渡さないと従来どおり', () => {
  const s = randomGeometric(120, 3000, 3, 77);
  const json = makeWalkJson(s.nodes, s.edges);

  const gDefault = KotoWalk.createGraph(json);
  assert.equal(gDefault.refLat, 35.65);
  assert.equal(gDefault.mPerDegLon, M_PER_DEG_LON);
  const gExplicit = KotoWalk.createGraph(json, { refLat: 35.65 });
  const gOther = KotoWalk.createGraph(json, { refLat: 33.98 });
  assert.equal(gOther.refLat, 33.98);
  assert.equal(gOther.mPerDegLon, KotoWalk.mPerDegLon(33.98));
  assert.equal(KotoWalk.createGraph(json, {}).mPerDegLon, M_PER_DEG_LON, 'options に refLat がなければ既定');

  const r = rng(5);
  let differ = 0;
  for (let i = 0; i < 300; i++) {
    const p = mToLonLat(r() * 3300 - 150, r() * 3300 - 150);
    const a = gDefault.locate(p.lon, p.lat), b = gExplicit.locate(p.lon, p.lat);
    assert.deepEqual(Array.from(a.nodes), Array.from(b.nodes), '既定と 35.65 の明示は同じ');
    assert.deepEqual(Array.from(a.offsetM), Array.from(b.offsetM));
    assert.equal(a.nearestM, b.nearestM);

    const want = bruteLocateAt(gOther, p.lon, p.lat, 33.98);
    const got = gOther.locate(p.lon, p.lat);
    assert.deepEqual(Array.from(got.nodes), want.nodes.map(([v]) => v), `点 ${i}`);
    for (let k = 0; k < want.nodes.length; k++) assertClose(got.offsetM[k], want.nodes[k][1], 1e-3);
    assert.equal(got.nearestM, want.d0);
    const near = gOther.nearest(p.lon, p.lat, 150);
    if (want.nodes.length) assert.equal(near.node, want.nodes[0][0]);
    else assert.equal(near.node, -1);
    if (a.nearestM !== got.nearestM) differ++;
  }
  assert.ok(differ > 100, `緯度を変えると距離が変わる（${differ} 点）`);

  // 辺の長さ（道沿いの距離）は緯度に関係しない
  const loc = gDefault.locate(mToLonLat(0, 0).lon, mToLonLat(0, 0).lat);
  const locO = gOther.locate(mToLonLat(0, 0).lon, mToLonLat(0, 0).lat);
  if (loc.nodes.length && locO.nodes.length && loc.nodes[0] === locO.nodes[0]) {
    const a = gDefault.reachFrom(loc1(loc.nodes[0], 0), 1e9), b = gOther.reachFrom(loc1(loc.nodes[0], 0), 1e9);
    assert.deepEqual(Array.from(a.dist), Array.from(b.dist));
  }
  for (const bad of [{ refLat: 100 }, { refLat: NaN }]) assert.throws(() => KotoWalk.createGraph(json, bad), RangeError);
});

test('refLat：buildGrid は渡した緯度で格子の間隔を決める。渡さないと従来どおり', () => {
  const sq = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]];
  const geo = {
    type: 'FeatureCollection',
    features: [{ type: 'Feature', properties: { pop: 1000, cx: 134.01, cy: 33.99 }, geometry: { type: 'Polygon', coordinates: [sq(134.0, 33.98, 134.02, 34.0)] } }]
  };
  const gDefault = KotoWalk.buildGrid(geo, 100);
  const gExplicit = KotoWalk.buildGrid(geo, 100, { refLat: 35.65 });
  assert.deepEqual(Array.from(gDefault.lon), Array.from(gExplicit.lon));
  assert.deepEqual(Array.from(gDefault.lat), Array.from(gExplicit.lat));
  assert.deepEqual(Array.from(gDefault.weight), Array.from(gExplicit.weight));
  assert.deepEqual(Array.from(KotoWalk.buildGrid(geo, 100, {}).lon), Array.from(gDefault.lon));

  const gOther = KotoWalk.buildGrid(geo, 100, { refLat: 33.98 });
  const lons = Array.from(new Set(Array.from(gOther.lon))).sort((a, b) => a - b);
  assert.ok(lons.length > 5);
  for (let i = 1; i < lons.length; i++) assertClose(lons[i] - lons[i - 1], 100 / KotoWalk.mPerDegLon(33.98), 1e-9);
  const lonsD = Array.from(new Set(Array.from(gDefault.lon))).sort((a, b) => a - b);
  assertClose(lonsD[1] - lonsD[0], 100 / M_PER_DEG_LON, 1e-9);
  assert.ok(lons[1] - lons[0] < lonsD[1] - lonsD[0], '緯度が低いほど経度1度は長いので、同じ 100 m でも度で測った間隔は小さい');
  assertClose(gOther.weight.reduce((a, b) => a + b, 0), 1000, 1e-9);
  assert.throws(() => KotoWalk.buildGrid(geo, 100, { refLat: 120 }), RangeError);
});

test('refLat：実データに city.json の lat0 を渡した結果は、渡さない結果と一致する（江東区は 35.65）', () => {
  const { blocks, walkJson, facilities, graph, grid, gr } = realData();
  const city = JSON.parse(fs.readFileSync(path.join(DATA_DIR, 'city.json'), 'utf8'));
  assert.equal(city.lat0, KotoWalk.DEFAULT_REF_LAT);
  assert.equal(city.travel.mPerMin, KotoWalk.SPEED_M_PER_MIN);
  const g2 = KotoWalk.createGraph(walkJson, { refLat: city.lat0 });
  const grid2 = KotoWalk.buildGrid(blocks, city.gridStepM, { refLat: city.lat0 });
  assert.equal(grid2.lon.length, grid.lon.length);
  assert.deepEqual(Array.from(grid2.lon), Array.from(grid.lon));
  assert.deepEqual(Array.from(grid2.lat), Array.from(grid.lat));
  assert.deepEqual(Array.from(grid2.weight), Array.from(grid.weight));
  const snap2 = KotoWalk.snapFacilities(g2, facilities);
  const maxM = Math.max(...city.travel.minutes) * city.travel.mPerMin;
  const gr2 = KotoWalk.gridReach(g2, snap2, grid2, maxM);
  assert.equal(gr2.maxM, gr.maxM);
  assert.deepEqual(Array.from(gr2.start), Array.from(gr.start));
  assert.deepEqual(Array.from(gr2.fac), Array.from(gr.fac));
  assert.deepEqual(Array.from(gr2.m), Array.from(gr.m));
  assert.deepEqual(Array.from(gr2.ok), Array.from(gr.ok));
  assert.ok(graph.nodeCount === g2.nodeCount);
});

// ------------------------------------------------------------------ 車の物差し（費用が秒）と、メッシュ人口
// notes/data-contract.md の「車の物差し（神山町で使う。江東区の結果は変えない）」。

/**
 * 手で答えを出せる小さな道：A(0,0) と B(1000,0) を結ぶ直通の道（1000 m、180 秒 = 時速 20 km）と、
 * C(500,500) を通る回り道（A–C、C–B とも 707.1 m、各 40 秒 = 時速 63.6 km）。D(1000,1000) は B から北へ 1000 m（100 秒）。
 * 距離なら直通（1000 m）、時間なら回り道（80 秒）が近い。
 */
function carNet() {
  const nodes = [[0, 0], [1000, 0], [500, 500], [1000, 1000]];
  const edges = [[0, 1, 10000], [0, 2, 7071], [2, 1, 7071], [1, 3, 10000]];
  const json = makeWalkJson(nodes, edges);
  json.t = [1800, 400, 400, 1000];
  return json;
}
const A_ = 0, B_ = 1, C_ = 2, D_ = 3;

test('車：費用が秒のとき、距離は長いが速い回り道が最短経路になる（距離のときは直通）', () => {
  const json = carNet();
  const g = KotoWalk.createGraph(json, { accessMPerSec: 5 });
  assert.equal(g.costUnit, 'seconds');
  assert.equal(g.accessMPerSec, 5);
  const r = g.reachFrom(loc1(A_, 0), 1000);
  assertClose(r.dist[B_], 80, 1e-9, 'A→B は回り道の 40 + 40 秒');
  assertClose(r.dist[C_], 40, 1e-9);
  assertClose(r.dist[D_], 180, 1e-9, 'A→D は 80 + 100 秒');
  assert.deepEqual(Array.from(r.reached), [A_, C_, B_, D_]);
  // 上限との比較は「以下」：80 秒ちょうどは届き、79.9 秒では届かない
  assert.equal(g.reachFrom(loc1(A_, 0), 80).dist[B_], 80);
  assert.equal(g.reachFrom(loc1(A_, 0), 79.9).dist[B_], Infinity);
  // 届いた道の線も秒で判定する（両端が 80 秒以内の辺は A–C、C–B、A–B の3本）
  const seg = g.reachedSegments(g.reachFrom(loc1(A_, 0), 80).dist, 80);
  assert.equal(seg.length, 3 * 4);

  // 同じ道を t なしで作ると距離（m）で、直通の 1000 m が最短
  const jm = carNet();
  delete jm.t;
  const gm = KotoWalk.createGraph(jm);
  assert.equal(gm.costUnit, 'meters');
  const rm = gm.reachFrom(loc1(A_, 0), 5000);
  assertClose(rm.dist[B_], 1000, 1e-9, '距離では直通');
  assertClose(rm.dist[D_], 2000, 1e-9);
});

test('車：直線部分の費用は 直線距離 ÷ accessMPerSec（出発点と施設の両方）', () => {
  const g = KotoWalk.createGraph(carNet(), { accessMPerSec: 5 });
  // 出発点：A の 100 m 西。候補は min(100 + 20, 150) = 120 m 以内の A だけ
  const o = mToLonLat(-100, 0);
  const loc = g.locate(o.lon, o.lat);
  assert.deepEqual(Array.from(loc.nodes), [A_]);
  assertClose(loc.offsetM[0], 100, 0.05, '直線距離（m）');
  assertClose(loc.nearestM, 100, 0.05);
  assertClose(loc.offsetCost[0], loc.offsetM[0] / 5, 1e-4, '直線部分の費用（秒）= 100 m ÷ 5 m/秒');
  // 施設：B の 50 m 東（候補は B だけ。50 ÷ 5 = 10 秒）と、D の上（0 秒）
  const facs = [mToLonLat(1050, 0), mToLonLat(1000, 1000)];
  const snap = KotoWalk.snapFacilities(g, facs);
  assert.deepEqual(Array.from(snap.node), [B_, D_]);
  assertClose(snap.offsetM[0], 50, 0.05);
  assertClose(snap.offsetCost[0], snap.offsetM[0] / 5, 1e-4);
  assertClose(snap.offsetCost[1], 0, 0.02);
  const r = g.reachFrom(loc, 600);
  assertClose(r.dist[A_], 20, 0.01, 'A までは直線部分の 20 秒');
  assertClose(r.dist[B_], 100, 0.01, '20 + 80 秒');
  const ft = KotoWalk.facilityCostFromDist(snap, r.dist, 600);
  assert.equal(KotoWalk.facilityCostFromDist, KotoWalk.facilityMetersFromDist);
  assertClose(ft[0], 20 + 80 + 10, 0.02, '出発点 → A（20 秒）→ 回り道（80 秒）→ B → 施設（10 秒）');
  assertClose(ft[1], 20 + 180, 0.02);
  // 上限は費用の単位：110 秒の施設は 109 秒では届かない
  const ft2 = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, 109).dist, 109);
  assert.equal(ft2[0], Infinity);
  // 速さを変えると直線部分だけが変わる（10 m/秒なら 10 + 80 + 5 秒）
  const g10 = KotoWalk.createGraph(carNet(), { accessMPerSec: 10 });
  const loc10 = g10.locate(o.lon, o.lat);
  const ft10 = KotoWalk.facilityMetersFromDist(KotoWalk.snapFacilities(g10, facs), g10.reachFrom(loc10, 600).dist, 600);
  assertClose(ft10[0], 10 + 80 + 5, 0.02);
});

test('車：snapMaxM で結びつけの上限を変える（候補は min(d0 + 20, snapMaxM) m 以内）', () => {
  // 一直線の道：ノード 0(0,0) – 1(0,10) – 2(0,30) – 3(0,200)
  const json = makeWalkJson([[0, 0], [0, 10], [0, 30], [0, 200]], [[0, 1, 100], [1, 2, 200], [2, 3, 1700]]);
  json.t = [10, 20, 170];
  // 地点 P は ノード 0 の 200 m 西
  const p = mToLonLat(-200, 0);
  const gDef = KotoWalk.createGraph(json, { accessMPerSec: 4 });
  assert.equal(gDef.snapMaxM, 150);
  const l0 = gDef.locate(p.lon, p.lat);
  assert.equal(l0.nodes.length, 0, '省くと 150 m：200 m 先のノードには結びつかない');
  assert.equal(l0.nearestM, Infinity);
  assert.equal(l0.offsetCost.length, 0);

  const g = KotoWalk.createGraph(json, { accessMPerSec: 4, snapMaxM: 300 });
  assert.equal(g.snapMaxM, 300);
  const l = g.locate(p.lon, p.lat);
  assertClose(l.nearestM, 200, 0.05);
  // 候補の半径は min(200 + 20, 300) = 220 m：ノード 0（200 m）、1（200.2 m）、2（202.2 m）。ノード 3（282.8 m）は入らない
  assert.deepEqual(Array.from(l.nodes), [0, 1, 2]);
  for (let k = 0; k < 3; k++) assertClose(l.offsetCost[k], l.offsetM[k] / 4, 1e-4);
  // nearest の既定の上限も snapMaxM
  assert.equal(g.nearest(p.lon, p.lat).node, 0);
  assert.equal(gDef.nearest(p.lon, p.lat).node, -1);

  // d0 + 20 が snapMaxM を超えるとき、半径は snapMaxM で止まる：Q はノード 0 の 290 m 西
  const q = mToLonLat(-290, 0);
  const lq = g.locate(q.lon, q.lat);
  assertClose(lq.nearestM, 290, 0.05);
  // ノード 1 は sqrt(290² + 10²) = 290.17 m、ノード 2 は 291.55 m（300 以内）。どちらも入り、ノード 3 は入らない
  assert.deepEqual(Array.from(lq.nodes), [0, 1, 2]);
  const r = mToLonLat(-310, 0);
  assert.equal(g.locate(r.lon, r.lat).nodes.length, 0, '310 m 先は 300 m を超えるので結びつかない');
  // 費用が距離のグラフでも snapMaxM は効く
  const jm = Object.assign({}, json);
  delete jm.t;
  const gm = KotoWalk.createGraph(jm, { snapMaxM: 300 });
  assert.deepEqual(Array.from(gm.locate(p.lon, p.lat).nodes), [0, 1, 2]);
  assert.deepEqual(Array.from(gm.locate(p.lon, p.lat).offsetCost), Array.from(gm.locate(p.lon, p.lat).offsetM));
  // 正の有限の数でなければ RangeError
  for (const bad of [0, -1, NaN, Infinity, '300']) {
    assert.throws(() => KotoWalk.createGraph(json, { accessMPerSec: 4, snapMaxM: bad }), RangeError, String(bad));
  }
});

test('車：費用が秒で accessMPerSec を渡さないと TypeError。t の長さ・値の検査。距離のときは accessMPerSec を使わない', () => {
  const json = carNet();
  assert.throws(() => KotoWalk.createGraph(json), TypeError);
  assert.throws(() => KotoWalk.createGraph(json, {}), TypeError);
  assert.throws(() => KotoWalk.createGraph(json, { refLat: 33.98 }), TypeError);
  assert.throws(() => KotoWalk.createGraph(json, { accessMPerSec: '5' }), TypeError);
  assert.throws(() => KotoWalk.createGraph(json, { accessMPerSec: 0 }), RangeError);
  assert.throws(() => KotoWalk.createGraph(json, { accessMPerSec: -1 }), RangeError);
  assert.throws(() => KotoWalk.createGraph(json, { accessMPerSec: Infinity }), RangeError);
  assert.throws(() => KotoWalk.createGraph(Object.assign({}, json, { t: [1800, 400, 400] }), { accessMPerSec: 5 }), RangeError);
  assert.throws(() => KotoWalk.createGraph(Object.assign({}, json, { t: [1800, 400, -1, 1000] }), { accessMPerSec: 5 }), RangeError);
  assert.throws(() => KotoWalk.createGraph(Object.assign({}, json, { t: [1800, 400, NaN, 1000] }), { accessMPerSec: 5 }), RangeError);
  // t がないときは accessMPerSec を渡しても使わない（費用は距離、offsetCost は offsetM と同じ）
  const jm = carNet();
  delete jm.t;
  const g = KotoWalk.createGraph(jm, { accessMPerSec: 5 });
  assert.equal(g.costUnit, 'meters');
  assert.equal(g.accessMPerSec, null);
  const o = mToLonLat(-100, 0);
  const l = g.locate(o.lon, o.lat);
  assert.deepEqual(Array.from(l.offsetCost), Array.from(l.offsetM));
  assertClose(g.reachFrom(l, 5000).dist[B_], 1100, 0.05);
});

test('車：t のないデータでは、これまでと同じ結果（offsetCost = offsetM、options の有無、offsetCost のない loc・snap でも同じ）', () => {
  const { nodes, edges } = randomGeometric(300, 2000, 3, 11);
  const json = makeWalkJson(nodes, edges);
  const g = KotoWalk.createGraph(json);
  const g2 = KotoWalk.createGraph(json, { accessMPerSec: 1.234, snapMaxM: 150, refLat: 35.65 });
  assert.equal(g.costUnit, 'meters');
  const r = rng(5);
  const facs = [];
  for (let i = 0; i < 40; i++) facs.push(mToLonLat(r() * 2000, r() * 2000));
  const snap = KotoWalk.snapFacilities(g, facs);
  const snap2 = KotoWalk.snapFacilities(g2, facs);
  assert.deepEqual(Array.from(snap.offsetCost), Array.from(snap.offsetM));
  assert.deepEqual(snap2, snap);
  const oldSnap = { start: snap.start, node: snap.node, offsetM: snap.offsetM };   // これまでの形（offsetCost なし）
  for (let k = 0; k < 20; k++) {
    const p = mToLonLat(r() * 2000, r() * 2000);
    const l = g.locate(p.lon, p.lat);
    assert.deepEqual(Array.from(l.offsetCost), Array.from(l.offsetM));
    const d1 = Float32Array.from(g.reachFrom(l, 800).dist);
    const f1 = KotoWalk.facilityMetersFromDist(snap, d1, 800);
    const d2 = Float32Array.from(g2.reachFrom(g2.locate(p.lon, p.lat), 800).dist);
    const oldLoc = { nodes: l.nodes, offsetM: l.offsetM, nearestM: l.nearestM };
    const d3 = Float32Array.from(g.reachFrom(oldLoc, 800).dist);
    assert.deepEqual(d2, d1);
    assert.deepEqual(d3, d1);
    assert.deepEqual(KotoWalk.facilityMetersFromDist(oldSnap, d1, 800), f1);
  }
  // t = d（0.1 秒 = 0.1 m）、accessMPerSec = 1 の車のグラフは、数値として同じ結果になる（秒の経路が距離の経路と同じ計算をしている）
  const jt = Object.assign({}, json, { t: json.e.filter((_, i) => i % 3 === 2) });
  const gt = KotoWalk.createGraph(jt, { accessMPerSec: 1 });
  assert.equal(gt.costUnit, 'seconds');
  const snapT = KotoWalk.snapFacilities(gt, facs);
  assert.deepEqual(Array.from(snapT.offsetCost), Array.from(snap.offsetCost));
  const blocks = {
    type: 'FeatureCollection',
    features: [{ type: 'Feature', properties: { pop: 100, cx: LON0, cy: LAT0 },
      geometry: { type: 'Polygon', coordinates: [[[LON0, LAT0], [LON0 + 0.02, LAT0], [LON0 + 0.02, LAT0 + 0.02], [LON0, LAT0 + 0.02], [LON0, LAT0]]] } }]
  };
  const grid = KotoWalk.buildGrid(blocks, 200);
  const grM = KotoWalk.gridReach(g, snap, grid, 600);
  const grT = KotoWalk.gridReach(gt, snapT, grid, 600);
  assert.deepEqual(grT, grM);
  assert.equal(grM.maxCost, 600);
  assert.equal(grM.maxM, 600);
});

test('実データ：江東区の walk.json（t なし）は、t = d・accessMPerSec = 1 の車のグラフと gridReach が1ビットも違わない', () => {
  const { walkJson, facilities, grid, gr, graph } = realData();
  assert.equal(graph.costUnit, 'meters');
  const t = new Array(walkJson.e.length / 3);
  for (let i = 0; i < t.length; i++) t[i] = walkJson.e[3 * i + 2];
  const gt = KotoWalk.createGraph(Object.assign({}, walkJson, { t }), { accessMPerSec: 1 });
  const snapT = KotoWalk.snapFacilities(gt, facilities);
  const grT = KotoWalk.gridReach(gt, snapT, grid, 1200);
  assert.deepEqual(Array.from(grT.start), Array.from(gr.start));
  assert.deepEqual(Array.from(grT.fac), Array.from(gr.fac));
  assert.deepEqual(Array.from(grT.m), Array.from(gr.m));
  assert.deepEqual(Array.from(grT.ok), Array.from(gr.ok));
  assert.deepEqual(Array.from(grT.weight), Array.from(gr.weight));
});

// ------------------------------------------------------------------ cost: 'meters'（車の道のネットワークを、徒歩の物差しで数える）
// notes/data-contract.md の「車の物差し」：createGraph に cost: 'meters' を渡すと、t があっても辺の費用は距離、直線部分も距離。

test("cost: 'meters'：t があっても距離で数える（回り道ではなく直通が最短。直線部分も距離）。accessMPerSec は要らない", () => {
  const json = deepFreeze(carNet());
  const g = KotoWalk.createGraph(json, { cost: 'meters' });
  assert.equal(g.costUnit, 'meters');
  assert.equal(g.accessMPerSec, null);
  assert.equal(g.snapMaxM, 150);
  const r = g.reachFrom(loc1(A_, 0), 5000);
  assertClose(r.dist[B_], 1000, 1e-9, '距離では直通の 1000 m（時間では回り道）');
  assertClose(r.dist[C_], 707.1, 1e-4);
  assertClose(r.dist[D_], 2000, 1e-9);
  // 直線部分も距離：A の 100 m 西の地点 → offsetCost は offsetM と同じ
  const o = mToLonLat(-100, 0);
  const l = g.locate(o.lon, o.lat);
  assert.deepEqual(Array.from(l.offsetCost), Array.from(l.offsetM));
  assertClose(g.reachFrom(l, 5000).dist[B_], 1100, 0.05);
  // 施設の直線部分も距離
  const facs = [mToLonLat(1050, 0)];
  const snap = KotoWalk.snapFacilities(g, facs);
  assert.deepEqual(Array.from(snap.offsetCost), Array.from(snap.offsetM));
  assertClose(KotoWalk.facilityMetersFromDist(snap, g.reachFrom(l, 5000).dist, 5000)[0], 1150, 0.1);
  // accessMPerSec を渡しても使わない
  const g2 = KotoWalk.createGraph(json, { cost: 'meters', accessMPerSec: 5 });
  assert.equal(g2.accessMPerSec, null);
  assertClose(g2.reachFrom(l, 5000).dist[B_], 1100, 0.05);
  // 渡さないときは、これまでどおり t があれば秒
  assert.equal(KotoWalk.createGraph(json, { accessMPerSec: 5 }).costUnit, 'seconds');
  assert.equal(KotoWalk.createGraph(json, { accessMPerSec: 5, cost: undefined }).costUnit, 'seconds');
  assert.equal(KotoWalk.createGraph(json, { accessMPerSec: 5, cost: null }).costUnit, 'seconds');
});

test("cost: 'meters'：t を取り除いたデータと1ビットも違わない（locate・reachFrom・reachedSegments・snapFacilities・gridReach）。snapMaxM・refLat も効く", () => {
  const { nodes, edges } = randomGeometric(300, 2000, 3, 23);
  const plain = makeWalkJson(nodes, edges);
  const r0 = rng(9);
  const withT = Object.assign({}, plain, { t: plain.e.filter((_, i) => i % 3 === 2).map(() => 1 + Math.floor(r0() * 500)) });
  deepFreeze(withT);
  for (const opts of [{}, { snapMaxM: 300 }, { refLat: 33.98, snapMaxM: 300 }]) {
    const gm = KotoWalk.createGraph(withT, Object.assign({ cost: 'meters' }, opts));
    const gp = KotoWalk.createGraph(plain, opts);
    assert.equal(gm.costUnit, 'meters');
    assert.equal(gm.snapMaxM, gp.snapMaxM);
    assert.equal(gm.refLat, gp.refLat);
    const r = rng(4);
    const facs = [];
    for (let i = 0; i < 40; i++) facs.push(mToLonLat(r() * 2000, r() * 2000));
    const sm = KotoWalk.snapFacilities(gm, facs);
    const sp = KotoWalk.snapFacilities(gp, facs);
    assert.deepEqual(sm, sp);
    for (let k = 0; k < 15; k++) {
      const p = mToLonLat(r() * 2200 - 100, r() * 2200 - 100);
      const lm = gm.locate(p.lon, p.lat);
      const lp = gp.locate(p.lon, p.lat);
      assert.deepEqual(lm, lp);
      const dm = Float32Array.from(gm.reachFrom(lm, 700).dist);
      const segm = gm.reachedSegments(dm, 700);
      const dp = Float32Array.from(gp.reachFrom(lp, 700).dist);
      assert.deepEqual(dm, dp);
      assert.deepEqual(segm, gp.reachedSegments(dp, 700));
      assert.deepEqual(KotoWalk.facilityMetersFromDist(sm, dm, 700), KotoWalk.facilityMetersFromDist(sp, dp, 700));
    }
    const blocks = {
      type: 'FeatureCollection',
      features: [{ type: 'Feature', properties: { pop: 100, cx: LON0, cy: LAT0 },
        geometry: { type: 'Polygon', coordinates: [[[LON0, LAT0], [LON0 + 0.02, LAT0], [LON0 + 0.02, LAT0 + 0.02], [LON0, LAT0 + 0.02], [LON0, LAT0]]] } }]
    };
    const grid = KotoWalk.buildGrid(blocks, 200, opts.refLat ? { refLat: opts.refLat } : undefined);
    assert.deepEqual(KotoWalk.gridReach(gm, sm, grid, 600), KotoWalk.gridReach(gp, sp, grid, 600));
  }
});

test("cost: 'meters'：t は読まない（長さや値が不正でも例外にしない）。入力を書き換えない。'meters' 以外の値は RangeError", () => {
  const json = carNet();
  const bad = Object.assign({}, json, { t: [1800, 400] });
  assert.equal(KotoWalk.createGraph(bad, { cost: 'meters' }).costUnit, 'meters');
  assert.equal(KotoWalk.createGraph(Object.assign({}, json, { t: [NaN, -1, 0, 1] }), { cost: 'meters' }).costUnit, 'meters');
  assert.throws(() => KotoWalk.createGraph(bad, { accessMPerSec: 5 }), RangeError, '渡さないときの t の検査は、これまでどおり');
  const snap = JSON.stringify(json);
  KotoWalk.createGraph(json, { cost: 'meters' });
  assert.equal(JSON.stringify(json), snap);
  for (const v of ['seconds', 'm', 'METERS', '', 0, 1, true, {}]) {
    assert.throws(() => KotoWalk.createGraph(json, { cost: v, accessMPerSec: 5 }), RangeError, String(v));
  }
  // t のないデータ（江東区の walk.json の形）では、渡しても渡さなくても同じ
  const jm = carNet();
  delete jm.t;
  const a = KotoWalk.createGraph(jm, { cost: 'meters' });
  const b = KotoWalk.createGraph(jm);
  assert.deepEqual(Array.from(a.reachFrom(loc1(A_, 0), 5000).dist), Array.from(b.reachFrom(loc1(A_, 0), 5000).dist));
});

test("実データ：神山町の net.json を cost: 'meters' で（徒歩、80 m/分）。t を取り除いたものと gridReach が1ビットも違わず、用意した地点から届く施設数が記録の値と一致", () => {
  const dir = path.join(__dirname, '..', 'site', 'data', 'kamiyama');
  const net = JSON.parse(fs.readFileSync(path.join(dir, 'net.json'), 'utf8'));
  const city = JSON.parse(fs.readFileSync(path.join(dir, 'city.json'), 'utf8'));
  const fac = JSON.parse(fs.readFileSync(path.join(dir, 'facilities.json'), 'utf8'));
  const mesh = JSON.parse(fs.readFileSync(path.join(dir, 'mesh.json'), 'utf8'));
  const blocks = JSON.parse(fs.readFileSync(path.join(dir, 'blocks.geojson'), 'utf8'));
  const tr = city.travels.find((t) => t.mode === 'walk');
  const opts = { refLat: city.lat0, snapMaxM: tr.snapMaxM };
  const g = KotoWalk.createGraph(net, Object.assign({ cost: 'meters' }, opts));
  assert.equal(g.costUnit, 'meters');
  const plain = Object.assign({}, net);
  delete plain.t;
  const gp = KotoWalk.createGraph(plain, opts);
  const snap = KotoWalk.snapFacilities(g, fac);
  assert.deepEqual(snap, KotoWalk.snapFacilities(gp, fac));
  const grid = KotoWalk.gridFromMesh(mesh, blocks);
  const maxC = Math.max(...tr.minutes) * tr.mPerMin;
  const gr = KotoWalk.gridReach(g, snap, grid, maxC);
  const grp = KotoWalk.gridReach(gp, KotoWalk.snapFacilities(gp, fac), grid, maxC);
  assert.deepEqual(Array.from(gr.start), Array.from(grp.start));
  assert.deepEqual(Array.from(gr.fac), Array.from(grp.fac));
  assert.deepEqual(Array.from(gr.m), Array.from(grp.m));
  assert.deepEqual(Array.from(gr.weight), Array.from(grp.weight));
  // 道に結びつかないメッシュの人口は車と同じ 4 人（notes/kamiyama-data-report.md）
  let lost = 0;
  for (let i = 0; i < gr.ok.length; i++) if (!gr.ok[i]) lost += grid.weight[i];
  assert.equal(lost, 4);
  // 用意した地点から歩いて 5・10・15 分で届く施設数（notes/kamiyama-data-report.md の表。scripts/kamiyama/check_reach.py の値）
  const want = { '神領（役場）': [8, 10, 16], '阿野（広野）': [2, 5, 5], '阿野（阿川）': [2, 3, 4], '鬼籠野': [0, 0, 0], '下分': [0, 0, 2], '上分': [2, 2, 3] };
  for (const p of city.presets) {
    const loc = g.locate(p.lon, p.lat);
    const fm = KotoWalk.facilityMetersFromDist(snap, g.reachFrom(loc, maxC).dist, maxC);
    const got = tr.minutes.map((m) => Array.from(fm).filter((v) => v <= m * tr.mPerMin).length);
    assert.deepEqual(got, want[p.name], p.name);
  }
});

/** 2つの正方形の区域：0 は経度 0〜0.01 度、1 は 0.01〜0.02 度（緯度はどちらも 0〜0.01 度）。原点は (LON0, LAT0)。 */
function twoSquares() {
  const sq = (x0, x1) => [[[LON0 + x0, LAT0], [LON0 + x1, LAT0], [LON0 + x1, LAT0 + 0.01], [LON0 + x0, LAT0 + 0.01], [LON0 + x0, LAT0]]];
  return {
    type: 'FeatureCollection',
    features: [
      { type: 'Feature', properties: { name: '甲', pop: 100 }, geometry: { type: 'Polygon', coordinates: sq(0, 0.01) } },
      { type: 'Feature', properties: { name: '乙', pop: 50 }, geometry: { type: 'MultiPolygon', coordinates: [sq(0.01, 0.02)] } }
    ]
  };
}

test('gridFromMesh：地点はメッシュの中心、重みは人口、block は中心を含む区域（どれにも入らなければ -1）、fixedWeight', () => {
  const blocks = deepFreeze(twoSquares());
  const mesh = deepFreeze({
    meta: { source: 'test' }, size_m: 250,
    cells: [
      [5134000011, LON0 + 0.005, LAT0 + 0.005, 12],    // 甲
      [5134000012, LON0 + 0.015, LAT0 + 0.002, 7],     // 乙
      [5134000013, LON0 + 0.03, LAT0 + 0.005, 3],      // どれにも入らない（東の外）
      [5134000014, LON0 + 0.005, LAT0 - 0.001, 1],     // どれにも入らない（南の外）
      [5134000021, LON0 + 0.019, LAT0 + 0.009, 0]      // 乙（人口 0 も受け付ける）
    ]
  });
  const bsnap = JSON.stringify(blocks);
  const msnap = JSON.stringify(mesh);
  const g = KotoWalk.gridFromMesh(mesh, blocks);
  assert.deepEqual(Array.from(g.block), [0, 1, -1, -1, 1]);
  assert.deepEqual(Array.from(g.weight), [12, 7, 3, 1, 0]);
  assert.deepEqual(Array.from(g.lon), mesh.cells.map((c) => c[1]));
  assert.deepEqual(Array.from(g.lat), mesh.cells.map((c) => c[2]));
  assert.deepEqual(g.code, mesh.cells.map((c) => c[0]));
  assert.equal(g.fixedWeight, true);
  assert.ok(g.lon instanceof Float64Array && g.lat instanceof Float64Array && g.block instanceof Int32Array && g.weight instanceof Float64Array);
  assert.equal(JSON.stringify(blocks), bsnap);
  assert.equal(JSON.stringify(mesh), msnap);
  // 区域を渡さなければ、すべて -1
  assert.deepEqual(Array.from(KotoWalk.gridFromMesh(mesh).block), [-1, -1, -1, -1, -1]);
  // 空のメッシュ
  assert.equal(KotoWalk.gridFromMesh({ cells: [] }, blocks).lon.length, 0);
  // 入力の検査
  assert.throws(() => KotoWalk.gridFromMesh({}, blocks), TypeError);
  assert.throws(() => KotoWalk.gridFromMesh({ cells: [[1, LON0, LAT0, -1]] }, blocks), RangeError);
  assert.throws(() => KotoWalk.gridFromMesh({ cells: [[1, LON0, LAT0, NaN]] }, blocks), RangeError);
  assert.throws(() => KotoWalk.gridFromMesh({ cells: [[1, 'x', LAT0, 1]] }, blocks), RangeError);
  assert.throws(() => KotoWalk.gridFromMesh({ cells: [[1, LON0, LAT0]] }, blocks), RangeError);
});

test('gridReach：fixedWeight または block = -1 のときは配り直さず、ok = 1 の点は grid.weight のまま、ok = 0 の点は 0', () => {
  // 道：(0,0)–(500,0)。施設は (500,0)
  const json = makeWalkJson([[0, 0], [500, 0]], [[0, 1, 5000]]);
  json.t = [450];                               // 500 m を 45 秒（時速 40 km）
  const g = KotoWalk.createGraph(json, { accessMPerSec: 20 / 3.6 });
  const snap = KotoWalk.snapFacilities(g, [mToLonLat(500, 0)]);
  // 地点：0 は道の上、1 は道から 100 m 北（直線部分 18 秒）、2 は道から 1 km 北（結びつかない）
  const pts = [mToLonLat(0, 0), mToLonLat(0, 100), mToLonLat(0, 1000)];
  const lon = Float64Array.from(pts, (p) => p.lon);
  const lat = Float64Array.from(pts, (p) => p.lat);
  const weight = Float64Array.of(10, 20, 30);

  // 1. fixedWeight: true（block は同じ区域 0）：配り直さない
  const gFixed = { lon, lat, block: Int32Array.of(0, 0, 0), weight, fixedWeight: true };
  const r1 = KotoWalk.gridReach(g, snap, gFixed, 60);
  assert.deepEqual(Array.from(r1.ok), [1, 1, 0]);
  assert.deepEqual(Array.from(r1.weight), [10, 20, 0]);
  assert.equal(r1.maxM, 60);
  assert.equal(r1.maxCost, 60);
  assertClose(r1.m[0], 45, 0.01);
  // 地点 1 は 18 + 45 = 63 秒で、上限 60 秒では届かない
  assert.equal(r1.start[2] - r1.start[1], 0);
  const r1b = KotoWalk.gridReach(g, snap, gFixed, 70);
  assertClose(r1b.m[r1b.start[1]], 18 + 45, 0.05);
  assert.deepEqual(Array.from(KotoWalk.countReach(r1b, Uint8Array.of(1), 60)), [1, 0, 0]);
  assert.deepEqual(Array.from(KotoWalk.countReach(r1b, Uint8Array.of(1), 63.1)), [1, 1, 0]);
  assert.throws(() => KotoWalk.countReach(r1b, Uint8Array.of(1), 70.1), RangeError);

  // 2. fixedWeight がなく、block に -1 を含む：配り直さない
  const gNeg = { lon, lat, block: Int32Array.of(0, -1, 0), weight };
  assert.deepEqual(Array.from(KotoWalk.gridReach(g, snap, gNeg, 60).weight), [10, 20, 0]);

  // 3. 比べるため：fixedWeight がなく block がすべて 0 以上なら、これまでどおり区域ごとに配り直す（60 を ok = 1 の 2 点に 30 ずつ）
  const gBlocks = { lon, lat, block: Int32Array.of(0, 0, 0), weight };
  assert.deepEqual(Array.from(KotoWalk.gridReach(g, snap, gBlocks, 60).weight), [30, 30, 0]);
  // fixedWeight: false も配り直す
  assert.deepEqual(Array.from(KotoWalk.gridReach(g, snap, Object.assign({}, gBlocks, { fixedWeight: false }), 60).weight), [30, 30, 0]);

  // 4. gridFromMesh の結果をそのまま渡す（区域の外のメッシュも含む）。道に結びつかないメッシュの人口は ok = 0 の点の grid.weight の合計
  const mesh = { cells: pts.map((p, i) => [100 + i, p.lon, p.lat, [10, 20, 30][i]]) };
  const mg = KotoWalk.gridFromMesh(mesh, twoSquares());
  const r4 = KotoWalk.gridReach(g, snap, mg, 60);
  assert.deepEqual(Array.from(r4.weight), [10, 20, 0]);
  let lost = 0;
  for (let i = 0; i < r4.ok.length; i++) if (!r4.ok[i]) lost += mg.weight[i];
  assert.equal(lost, 30);
  // 人口の重みで割合を出すと、ok = 0 のメッシュの人口は入らない
  assert.deepEqual(KotoWalk.shareBelow(KotoWalk.countReach(r4, null, 60), r4.weight, 1), { below: 20 / 30, equal: 10 / 30 });
});
