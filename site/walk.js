/*
 * KotoWalk: 歩行者ネットワーク上の到達距離の計算（公共施設の教材用。名前は江東区の版から引き継いだもの）
 *
 * ブラウザでは <script src="walk.js"> で読み込むとグローバル変数 KotoWalk になり、
 * Node.js では require('./walk.js') で同じものが得られます。外部ライブラリには依存しません。
 * 公開関数の仕様は notes/data-contract.md の「site/walk.js の公開関数」を参照してください。
 *
 * 入力の配列やオブジェクトは書き換えません（createGraph は必要な値を型付き配列に写します）。
 *
 * 費用（車の物差し。notes/data-contract.md の「車の物差し」）：最短経路で足し合わせる量を「費用」と呼びます。
 * 徒歩の walk.json（辺の所要時間 t がない）では費用は距離（m）で、これまでと同じ計算です。
 * 車の net.json（t がある）では費用は所要時間（秒）で、地点・施設から道までの直線部分は
 * options.accessMPerSec（m/秒）で時間に直します。関数や結果の名前に残っている「M」（maxM、offsetM 以外の m など）は、
 * 費用の単位（m または秒）の値を表します。offsetM と nearestM だけは、どちらのときも直線距離（m）です。
 */
(function (root, factory) {
  'use strict';
  var api = factory();
  if (typeof module === 'object' && module && module.exports) {
    module.exports = api;
  } else {
    root.KotoWalk = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : (typeof self !== 'undefined' ? self : this), function () {
  'use strict';

  // ---------------------------------------------------------------- 定数と距離

  // 経度1度の長さ（m）は緯度で決まる。refLat（距離の換算に使う緯度）を渡さないときは江東区の 35.65 度（M_PER_DEG_LON）
  var DEFAULT_REF_LAT = 35.65;
  var M_PER_DEG_LON = 111320 * Math.cos(DEFAULT_REF_LAT * Math.PI / 180);
  var M_PER_DEG_LAT = 110940;
  var SPEED_M_PER_MIN = 80;
  // 地点とネットワークの結びつけ（notes/data-contract.md）：最寄りのノードが SNAP_MAX_M を超えて遠いと候補なし。
  // 候補ノード = 地点からの直線距離が min(d0 + SNAP_MARGIN_M, SNAP_MAX_M) 以下のすべてのノード（d0 = 最寄りのノードまで）。
  var SNAP_MAX_M = 150;
  var SNAP_MARGIN_M = 20;

  /** 緯度 refLat（度）での、経度1度の長さ（m）。refLat を省くと M_PER_DEG_LON（35.65 度）。 */
  function mPerDegLon(refLat) {
    if (refLat === undefined || refLat === null) return M_PER_DEG_LON;
    var lat = Number(refLat);
    if (!isFinite(lat) || lat < -90 || lat > 90) {
      throw new RangeError('refLat は -90 以上 90 以下の緯度（度）にしてください');
    }
    return 111320 * Math.cos(lat * Math.PI / 180);
  }

  /** 2点間の距離（m）。データ契約の平面近似。refLat は距離の換算に使う緯度（省くと 35.65 度）。 */
  function distM(lon1, lat1, lon2, lat2, refLat) {
    var dx = (lon2 - lon1) * mPerDegLon(refLat);
    var dy = (lat2 - lat1) * M_PER_DEG_LAT;
    return Math.sqrt(dx * dx + dy * dy);
  }

  // ---------------------------------------------------------------- グラフ

  /**
   * walk.json から graph を作る。
   * 隣接リストは CSR 形式の型付き配列。最近傍・候補ノードの探索用に、1マス約100mの一様な格子の索引も作る。
   * options.refLat：距離の換算に使う緯度（度。city.json の lat0）。省くと 35.65。walk.json の lat0（ノード座標の原点）とは別のもの。
   * options.snapMaxM：道に結びつける直線距離の上限（m。省くと SNAP_MAX_M = 150）。候補ノードは min(d0 + 20, snapMaxM) m 以内。
   * options.accessMPerSec：直線部分の速さ（m/秒）。walkJson に t があるとき（費用が秒）は必須（渡さないと TypeError）。
   *   費用が距離のときは使わない（渡しても無視する）。
   * walkJson.t（辺ごとの所要時間。0.1 秒単位、e の辺と同じ順）があれば、辺の費用は t × 0.1 秒（graph.costUnit = 'seconds'）。
   * なければ辺の長さ d × 0.1 m（graph.costUnit = 'meters'。これまでと同じ）。
   * options.cost：'meters' を渡すと、t があっても辺の費用を距離にし、直線部分も距離で数える（accessMPerSec は要らない。渡しても使わない）。
   *   省くと（undefined・null）、上のとおり t の有無で決める。それ以外の値は RangeError。
   */
  function createGraph(walkJson, options) {
    if (!walkJson || !walkJson.xy || !walkJson.e) {
      throw new TypeError('createGraph: walkJson に xy と e が必要です');
    }
    var xyIn = walkJson.xy;
    var eIn = walkJson.e;
    if (xyIn.length % 2 !== 0) throw new RangeError('createGraph: xy の長さが偶数ではありません');
    if (eIn.length % 3 !== 0) throw new RangeError('createGraph: e の長さが3の倍数ではありません');

    var lon0 = Number(walkJson.lon0);
    var lat0 = Number(walkJson.lat0);
    var q = Number(walkJson.q);
    if (!isFinite(lon0) || !isFinite(lat0) || !isFinite(q)) {
      throw new TypeError('createGraph: lon0, lat0, q が数ではありません');
    }

    var refLat = options ? options.refLat : undefined;
    var mLon = mPerDegLon(refLat);      // 経度1度の長さ（m）。以下の距離はすべてこの値で換算する

    var n = xyIn.length / 2;
    var m = eIn.length / 3;

    // 費用の単位：t があれば所要時間（秒）、なければ距離（m）。
    // options.cost が 'meters' のときは、t があっても距離（同じ道のネットワークを歩く物差しで数えるとき。t は読まない）
    var costOpt = options ? options.cost : undefined;
    if (costOpt !== undefined && costOpt !== null && costOpt !== 'meters') {
      throw new RangeError("createGraph: cost は 'meters' にしてください（省くと、t の有無で決める）（" + costOpt + '）');
    }
    var tIn = costOpt === 'meters' ? undefined : walkJson.t;
    var useTime = tIn !== undefined && tIn !== null;
    if (useTime && !(tIn.length >= 0)) throw new TypeError('createGraph: t は配列にしてください');
    if (useTime && tIn.length !== m) {
      throw new RangeError('createGraph: t の長さ（' + tIn.length + '）が辺の数（' + m + '）と合いません');
    }
    var snapMax = SNAP_MAX_M;
    if (options && options.snapMaxM !== undefined && options.snapMaxM !== null) {
      snapMax = options.snapMaxM;
      if (typeof snapMax !== 'number' || !isFinite(snapMax) || !(snapMax > 0)) {
        throw new RangeError('createGraph: snapMaxM は正の有限の数（m）にしてください（' + options.snapMaxM + '）');
      }
    }
    var accessMPerSec = null;           // 費用が秒のときだけ使う
    if (useTime) {
      var acc = options ? options.accessMPerSec : undefined;
      if (typeof acc !== 'number') {
        throw new TypeError('createGraph: 辺の費用が所要時間（t）のときは options.accessMPerSec（直線部分の速さ m/秒）が必要です');
      }
      if (!isFinite(acc) || !(acc > 0)) {
        throw new RangeError('createGraph: accessMPerSec は正の有限の数（m/秒）にしてください（' + acc + '）');
      }
      accessMPerSec = acc;
    }

    // ノードの座標
    var lonArr = new Float64Array(n);
    var latArr = new Float64Array(n);
    var i, k;
    for (i = 0; i < n; i++) {
      lonArr[i] = lon0 + xyIn[2 * i] * q;
      latArr[i] = lat0 + xyIn[2 * i + 1] * q;
    }

    // 辺（費用：長さ デシメートル → m、または所要時間 0.1 秒 → 秒）
    var eu = new Int32Array(m);
    var ev = new Int32Array(m);
    var ew = new Float64Array(m);
    var deg = new Int32Array(n + 1);
    for (i = 0; i < m; i++) {
      var u = eIn[3 * i];
      var v = eIn[3 * i + 1];
      var d = eIn[3 * i + 2];
      if (!(u >= 0 && u < n && v >= 0 && v < n) || (u | 0) !== u || (v | 0) !== v) {
        throw new RangeError('createGraph: 辺 ' + i + ' のノード番号が範囲外です');
      }
      if (!(d >= 0) || !isFinite(d)) {
        throw new RangeError('createGraph: 辺 ' + i + ' の長さが不正です');
      }
      eu[i] = u;
      ev[i] = v;
      if (useTime) {
        var tt = tIn[i];
        if (typeof tt !== 'number' || !(tt >= 0) || !isFinite(tt)) {
          throw new RangeError('createGraph: 辺 ' + i + ' の所要時間 t が不正です');
        }
        ew[i] = tt / 10;
      } else {
        ew[i] = d / 10;
      }
      deg[u]++;
      deg[v]++;
    }

    // CSR（adjStart[i]..adjStart[i+1] が i の隣接）
    var adjStart = new Int32Array(n + 1);
    for (i = 0; i < n; i++) adjStart[i + 1] = adjStart[i] + deg[i];
    var adjTo = new Int32Array(2 * m);
    var adjW = new Float64Array(2 * m);
    var fillPos = new Int32Array(n);
    for (i = 0; i < n; i++) fillPos[i] = adjStart[i];
    for (i = 0; i < m; i++) {
      var a = eu[i];
      var b = ev[i];
      var pa = fillPos[a]++;
      adjTo[pa] = b;
      adjW[pa] = ew[i];
      var pb = fillPos[b]++;
      adjTo[pb] = a;
      adjW[pb] = ew[i];
    }

    // ------------------------------------------------ 最近傍用の一様格子の索引

    var idxMinLon = 0;
    var idxMinLat = 0;
    var idxMaxLon = 0;
    var idxMaxLat = 0;
    var cellM = 100;
    var cellLon = cellM / mLon;
    var cellLat = cellM / M_PER_DEG_LAT;
    var nx = 0;
    var ny = 0;
    var cellStart = new Int32Array(1);
    var cellNodes = new Int32Array(0);

    if (n > 0) {
      idxMinLon = idxMaxLon = lonArr[0];
      idxMinLat = idxMaxLat = latArr[0];
      for (i = 1; i < n; i++) {
        if (lonArr[i] < idxMinLon) idxMinLon = lonArr[i];
        if (lonArr[i] > idxMaxLon) idxMaxLon = lonArr[i];
        if (latArr[i] < idxMinLat) idxMinLat = latArr[i];
        if (latArr[i] > idxMaxLat) idxMaxLat = latArr[i];
      }
      // 1マス約100m。外れ値でマス数が膨らむ場合だけ、マスを2倍ずつ大きくして上限を守る。
      for (;;) {
        cellLon = cellM / mLon;
        cellLat = cellM / M_PER_DEG_LAT;
        nx = Math.floor((idxMaxLon - idxMinLon) / cellLon) + 1;
        ny = Math.floor((idxMaxLat - idxMinLat) / cellLat) + 1;
        if (nx * ny <= 4000000) break;
        cellM *= 2;
      }
      var cellOf = new Int32Array(n);
      cellStart = new Int32Array(nx * ny + 1);
      for (i = 0; i < n; i++) {
        var ci = Math.floor((lonArr[i] - idxMinLon) / cellLon);
        var cj = Math.floor((latArr[i] - idxMinLat) / cellLat);
        var c = cj * nx + ci;
        cellOf[i] = c;
        cellStart[c + 1]++;
      }
      for (i = 0; i < nx * ny; i++) cellStart[i + 1] += cellStart[i];
      var cellFill = new Int32Array(nx * ny);
      cellNodes = new Int32Array(n);
      for (i = 0; i < n; i++) {
        var cc = cellOf[i];
        cellNodes[cellStart[cc] + cellFill[cc]++] = i;
      }
    }

    // 問い合わせの途中経過（nearest の中だけで使う）
    var qLon = 0;
    var qLat = 0;
    var bestNode = -1;
    var bestD2 = Infinity;
    var maxD2 = Infinity;
    var qMaxM = Infinity;

    function scanCell(i, j) {
      var c = j * nx + i;
      var end = cellStart[c + 1];
      for (var p = cellStart[c]; p < end; p++) {
        var v = cellNodes[p];
        var dx = (lonArr[v] - qLon) * mLon;
        var dy = (latArr[v] - qLat) * M_PER_DEG_LAT;
        var d2 = dx * dx + dy * dy;
        // 上限との比較は distM と同じ「sqrt(d2) が maxM 以下」。2乗での比較は丸めで食い違うので、ふるい落としにだけ使う
        if (d2 <= maxD2 && (d2 < bestD2 || (d2 === bestD2 && v < bestNode)) && Math.sqrt(d2) <= qMaxM) {
          bestD2 = d2;
          bestNode = v;
        }
      }
    }

    /**
     * 直線距離で最も近いノード。maxM（省くと snapMaxM。既定 150）以内になければ node = -1（offsetM = Infinity）。
     * 同じ距離のときは番号の小さいほう。
     */
    function nearest(lon, lat, maxM) {
      if (maxM === undefined) maxM = snapMax;
      if (n === 0 || !isFinite(lon) || !isFinite(lat) || !(maxM >= 0)) {
        return { node: -1, offsetM: Infinity };
      }
      qLon = lon;
      qLat = lat;
      bestNode = -1;
      bestD2 = Infinity;
      qMaxM = maxM;
      maxD2 = maxM * maxM * (1 + 1e-9);

      var fi = Math.floor((lon - idxMinLon) / cellLon);
      var fj = Math.floor((lat - idxMinLat) / cellLat);
      // 格子に触れる最小のリングから、格子全体を覆う最大のリングまで
      var kStart = Math.max(0, -fi, fi - (nx - 1), -fj, fj - (ny - 1));
      var kEnd = Math.max(fi, nx - 1 - fi, fj, ny - 1 - fj);

      for (var r = kStart; r <= kEnd; r++) {
        if (r >= 1) {
          // リング r のマスにあるノードは、少なくとも (r-1)*cellM だけ離れている
          var lb = (r - 1) * cellM;
          if (lb > maxM) break;
          if (bestNode >= 0 && lb * lb > bestD2) break;
        }
        var i0 = fi - r;
        var i1 = fi + r;
        var j0 = fj - r;
        var j1 = fj + r;
        var ia = Math.max(i0, 0);
        var ib = Math.min(i1, nx - 1);
        var x;
        var y;
        if (r === 0) {
          if (fi >= 0 && fi < nx && fj >= 0 && fj < ny) scanCell(fi, fj);
          continue;
        }
        if (j0 >= 0 && j0 < ny) for (x = ia; x <= ib; x++) scanCell(x, j0);
        if (j1 >= 0 && j1 < ny) for (x = ia; x <= ib; x++) scanCell(x, j1);
        var ja = Math.max(j0 + 1, 0);
        var jb = Math.min(j1 - 1, ny - 1);
        if (i0 >= 0 && i0 < nx) for (y = ja; y <= jb; y++) scanCell(i0, y);
        if (i1 >= 0 && i1 < nx) for (y = ja; y <= jb; y++) scanCell(i1, y);
      }

      if (bestNode < 0) return { node: -1, offsetM: Infinity };
      return { node: bestNode, offsetM: Math.sqrt(bestD2) };
    }

    /**
     * 地点の候補ノード（notes/data-contract.md の「地点とネットワークの結びつけ」）。
     * d0 = 最も近いノードまでの直線距離。d0 が snapMaxM（省くと SNAP_MAX_M）を超えるとき候補なし。
     * それ以外は、直線距離が min(d0 + SNAP_MARGIN_M, snapMaxM) 以下のすべてのノード（以下を含む）。
     * 候補は直線距離の近い順（同じなら番号の小さい順）。
     * offsetCost：直線部分の費用。費用が距離のときは offsetM と同じ値、秒のときは 直線距離 ÷ accessMPerSec。
     */
    function locate(lon, lat) {
      var near = nearest(lon, lat, snapMax);
      if (near.node < 0) {
        return { nodes: new Int32Array(0), offsetM: new Float32Array(0), offsetCost: new Float32Array(0), nearestM: Infinity };
      }
      var d0 = near.offsetM;
      var radius = Math.min(d0 + SNAP_MARGIN_M, snapMax);
      // 丸めで取りこぼさないよう、マスの範囲だけ ほんの少し広げる（候補かどうかは下の距離の比較で決める）
      var radLon = radius / mLon * (1 + 1e-9) + 1e-12;
      var radLat = radius / M_PER_DEG_LAT * (1 + 1e-9) + 1e-12;
      var ia = Math.max(0, Math.floor((lon - radLon - idxMinLon) / cellLon));
      var ib = Math.min(nx - 1, Math.floor((lon + radLon - idxMinLon) / cellLon));
      var ja = Math.max(0, Math.floor((lat - radLat - idxMinLat) / cellLat));
      var jb = Math.min(ny - 1, Math.floor((lat + radLat - idxMinLat) / cellLat));
      var cn = [];
      var cd = [];
      for (var j = ja; j <= jb; j++) {
        for (var i = ia; i <= ib; i++) {
          var c = j * nx + i;
          var end = cellStart[c + 1];
          for (var p = cellStart[c]; p < end; p++) {
            var v = cellNodes[p];
            var dx = (lonArr[v] - lon) * mLon;
            var dy = (latArr[v] - lat) * M_PER_DEG_LAT;
            var d = Math.sqrt(dx * dx + dy * dy);
            if (d <= radius) {
              // 距離の近い順（同じなら番号順）に挿入する
              var q2 = cn.length;
              cn.push(v);
              cd.push(d);
              while (q2 > 0 && (cd[q2 - 1] > d || (cd[q2 - 1] === d && cn[q2 - 1] > v))) {
                cn[q2] = cn[q2 - 1];
                cd[q2] = cd[q2 - 1];
                q2--;
              }
              cn[q2] = v;
              cd[q2] = d;
            }
          }
        }
      }
      var offCost;
      if (useTime) {
        offCost = new Float32Array(cd.length);
        for (var oc = 0; oc < cd.length; oc++) offCost[oc] = cd[oc] / accessMPerSec;
      } else {
        offCost = Float32Array.from(cd);
      }
      return { nodes: Int32Array.from(cn), offsetM: Float32Array.from(cd), offsetCost: offCost, nearestM: d0 };
    }

    // ------------------------------------------------ 距離の上限つき Dijkstra（二分ヒープ）

    var dist = new Float32Array(n).fill(Infinity); // 返す配列（使い回す）
    var work = new Float64Array(n).fill(Infinity); // 計算中の距離（倍精度）
    var reachedBuf = new Int32Array(n);
    var prevCount = 0;
    // 積む回数は、緩和（有向辺の数 2m 以下）+ 始点（ノード数 n 以下）を超えない
    var heapCap = 2 * m + n + 2;
    var hk = new Float64Array(heapCap);
    var hv = new Int32Array(heapCap);
    var hs = 0;

    function heapPush(key, val) {
      var cur = hs++;
      while (cur > 0) {
        var par = (cur - 1) >> 1;
        if (hk[par] > key) {
          hk[cur] = hk[par];
          hv[cur] = hv[par];
          cur = par;
        } else {
          break;
        }
      }
      hk[cur] = key;
      hv[cur] = val;
    }

    // 最小の項目を取り出す（呼ぶ前に hs > 0 を確かめる）。取り出した値は popKey, popVal に入る。
    var popKey = 0;
    var popVal = 0;
    function heapPop() {
      popKey = hk[0];
      popVal = hv[0];
      hs--;
      if (hs > 0) {
        var lk = hk[hs];
        var lv = hv[hs];
        var pos = 0;
        for (;;) {
          var l = 2 * pos + 1;
          if (l >= hs) break;
          var rr = l + 1;
          var c2 = (rr < hs && hk[rr] < hk[l]) ? rr : l;
          if (hk[c2] < lk) {
            hk[pos] = hk[c2];
            hv[pos] = hv[c2];
            pos = c2;
          } else {
            break;
          }
        }
        hk[pos] = lk;
        hv[pos] = lv;
      }
    }

    /**
     * 出発点（graph.locate の結果）から、候補ノードすべてを始点にした最短経路探索。
     * 各始点の初期値はその直線部分の費用（offsetCost。ない loc では offsetM）。maxM（費用の単位）以下のノードだけ届く。
     * 前回の結果は、触ったノードだけを戻して片づける（触ったノードは必ず届いたノードに含まれる）。
     */
    function reachFrom(loc, maxM) {
      for (var t = 0; t < prevCount; t++) {
        var old = reachedBuf[t];
        dist[old] = Infinity;
        work[old] = Infinity;
      }
      prevCount = 0;

      if (!loc || !loc.nodes || loc.nodes.length === 0 || !(maxM >= 0)) {
        return { dist: dist, reached: reachedBuf.subarray(0, 0) };
      }

      hs = 0;
      var cnt = 0;
      var ns = loc.nodes.length;
      var s;
      for (s = 0; s < ns; s++) { // 先に検査する（途中で例外にして、work に値を残さないため）
        var an = loc.nodes[s];
        if (!(an >= 0 && an < n) || (an | 0) !== an) {
          throw new RangeError('reachFrom: 候補ノードの番号が範囲外です');
        }
      }
      var offs = loc.offsetCost || loc.offsetM;
      for (s = 0; s < ns; s++) {
        var a = loc.nodes[s];
        var off = offs[s];
        if (off <= maxM && off < work[a]) {
          work[a] = off;
          heapPush(off, a);
        }
      }

      while (hs > 0) {
        heapPop();
        var key = popKey;
        var uu = popVal;
        if (key > work[uu]) continue; // 古い項目

        dist[uu] = key;
        reachedBuf[cnt++] = uu;

        var eEnd = adjStart[uu + 1];
        for (var p = adjStart[uu]; p < eEnd; p++) {
          var w = adjTo[p];
          var nd = key + adjW[p];
          if (nd <= maxM && nd < work[w]) {
            work[w] = nd;
            heapPush(nd, w);
          }
        }
      }

      prevCount = cnt;
      return { dist: dist, reached: reachedBuf.subarray(0, cnt) };
    }

    /** 両端が maxM（費用の単位）以内の辺を [lon1, lat1, lon2, lat2, ...] で返す。 */
    function reachedSegments(distIn, maxM) {
      var dd = distIn || dist;
      var cnt = 0;
      var e;
      for (e = 0; e < m; e++) {
        if (dd[eu[e]] <= maxM && dd[ev[e]] <= maxM) cnt++;
      }
      var out = new Float64Array(cnt * 4);
      var o = 0;
      for (e = 0; e < m; e++) {
        var a2 = eu[e];
        var b2 = ev[e];
        if (dd[a2] <= maxM && dd[b2] <= maxM) {
          out[o++] = lonArr[a2];
          out[o++] = latArr[a2];
          out[o++] = lonArr[b2];
          out[o++] = latArr[b2];
        }
      }
      return out;
    }

    return {
      nodeCount: n,
      edgeCount: m,
      refLat: refLat === undefined || refLat === null ? DEFAULT_REF_LAT : Number(refLat),
      mPerDegLon: mLon,
      costUnit: useTime ? 'seconds' : 'meters',
      accessMPerSec: accessMPerSec,
      snapMaxM: snapMax,
      lon: function (i2) { return lonArr[i2]; },
      lat: function (i2) { return latArr[i2]; },
      nearest: nearest,
      locate: locate,
      reachFrom: reachFrom,
      reachedSegments: reachedSegments
    };
  }

  // ---------------------------------------------------------------- 施設

  /**
   * 各施設の候補ノードと、そこまでの直線距離（CSR 形式）。
   * 施設 i の候補は node[start[i]] .. node[start[i+1]-1]（候補がなければ空）。
   * offsetCost は直線部分の費用（graph.locate の offsetCost。距離のときは offsetM と同じ値）。
   */
  function snapFacilities(graph, facilities) {
    var count = facilities.length;
    var start = new Int32Array(count + 1);
    var nodeList = [];
    var offList = [];
    var costList = [];
    for (var i = 0; i < count; i++) {
      var f = facilities[i];
      var loc = graph.locate(f.lon, f.lat);
      var lc = loc.offsetCost || loc.offsetM;
      start[i] = nodeList.length;
      for (var k = 0; k < loc.nodes.length; k++) {
        nodeList.push(loc.nodes[k]);
        offList.push(loc.offsetM[k]);
        costList.push(lc[k]);
      }
    }
    start[count] = nodeList.length;
    return { start: start, node: Int32Array.from(nodeList), offsetM: Float32Array.from(offList), offsetCost: Float32Array.from(costList) };
  }

  /**
   * 出発点から各施設までの費用（徒歩は歩く距離 m、車は所要時間 秒）。dist は graph.reachFrom の結果。
   * 各施設 = min over 候補 b [ dist[b] + 施設から b までの直線部分の費用（offsetCost） ]。
   * maxM（費用の単位）を超える施設・届かない施設（候補がない施設を含む）は Infinity。
   * 別名 facilityCostFromDist。
   */
  function facilityMetersFromDist(snap, dist, maxM) {
    var count = snap.start.length - 1;
    var out = new Float32Array(count).fill(Infinity);
    var offs = snap.offsetCost || snap.offsetM;
    for (var i = 0; i < count; i++) {
      var best = Infinity;
      for (var p = snap.start[i]; p < snap.start[i + 1]; p++) {
        var total = dist[snap.node[p]] + offs[p];
        if (total < best) best = total;
      }
      if (best <= maxM) out[i] = best;
    }
    return out;
  }

  // ---------------------------------------------------------------- 格子点

  // 平面とみなした経度緯度での点の内外判定（偶奇規則。外周と穴をまとめて数えるので穴に対応）
  function ringsContain(rings, px, py) {
    var inside = false;
    for (var r = 0; r < rings.length; r++) {
      var ring = rings[r]; // Float64Array [x0, y0, x1, y1, ...]
      var cnt = ring.length / 2;
      for (var i = 0, j = cnt - 1; i < cnt; j = i++) {
        var xi = ring[2 * i];
        var yi = ring[2 * i + 1];
        var xj = ring[2 * j];
        var yj = ring[2 * j + 1];
        if ((yi > py) !== (yj > py) && px < (xj - xi) * (py - yi) / (yj - yi) + xi) {
          inside = !inside;
        }
      }
    }
    return inside;
  }

  // GeoJSON の geometry を、外接矩形つきのポリゴンの配列にする
  function extractPolygons(geometry) {
    var polys = [];
    if (!geometry || !geometry.coordinates) return polys;
    var list;
    if (geometry.type === 'Polygon') list = [geometry.coordinates];
    else if (geometry.type === 'MultiPolygon') list = geometry.coordinates;
    else return polys;
    for (var p = 0; p < list.length; p++) {
      var rings = [];
      var minX = Infinity;
      var minY = Infinity;
      var maxX = -Infinity;
      var maxY = -Infinity;
      for (var r = 0; r < list[p].length; r++) {
        var src = list[p][r];
        var arr = new Float64Array(src.length * 2);
        for (var i = 0; i < src.length; i++) {
          var x = src[i][0];
          var y = src[i][1];
          arr[2 * i] = x;
          arr[2 * i + 1] = y;
          if (r === 0) { // 外接矩形は外周だけで決まる
            if (x < minX) minX = x;
            if (x > maxX) maxX = x;
            if (y < minY) minY = y;
            if (y > maxY) maxY = y;
          }
        }
        rings.push(arr);
      }
      if (rings.length > 0 && minX <= maxX) {
        polys.push({ rings: rings, minX: minX, minY: minY, maxX: maxX, maxY: maxY });
      }
    }
    return polys;
  }

  /**
   * 町丁目ポリゴンの内側にある格子点（stepM m 間隔）。
   * 格子は、全町丁目の外接矩形の南西の角を起点に置く。
   * 複数の町丁目に入る点（境界上）は、番号の小さい町丁目に入れる。
   * options.refLat：距離の換算に使う緯度（度。city.json の lat0）。省くと 35.65。createGraph に渡した値と同じにする。
   */
  function buildGrid(blocksGeojson, stepM, options) {
    if (stepM === undefined) stepM = 100;
    var mLon = mPerDegLon(options ? options.refLat : undefined);
    if (!(stepM > 0) || !isFinite(stepM)) throw new RangeError('buildGrid: stepM は正の数にしてください');
    var features = (blocksGeojson && blocksGeojson.features) || [];
    var nb = features.length;

    var blockPolys = new Array(nb);
    var bMinX = new Float64Array(nb);
    var bMinY = new Float64Array(nb);
    var bMaxX = new Float64Array(nb);
    var bMaxY = new Float64Array(nb);
    var minLon = Infinity;
    var minLat = Infinity;
    var maxLon = -Infinity;
    var maxLat = -Infinity;
    var b;
    for (b = 0; b < nb; b++) {
      var polys = extractPolygons(features[b].geometry);
      blockPolys[b] = polys;
      var x0 = Infinity;
      var y0 = Infinity;
      var x1 = -Infinity;
      var y1 = -Infinity;
      for (var p = 0; p < polys.length; p++) {
        if (polys[p].minX < x0) x0 = polys[p].minX;
        if (polys[p].minY < y0) y0 = polys[p].minY;
        if (polys[p].maxX > x1) x1 = polys[p].maxX;
        if (polys[p].maxY > y1) y1 = polys[p].maxY;
      }
      bMinX[b] = x0;
      bMinY[b] = y0;
      bMaxX[b] = x1;
      bMaxY[b] = y1;
      if (x0 < minLon) minLon = x0;
      if (y0 < minLat) minLat = y0;
      if (x1 > maxLon) maxLon = x1;
      if (y1 > maxLat) maxLat = y1;
    }

    var popOf = new Float64Array(nb);
    for (b = 0; b < nb; b++) {
      var pp = Number((features[b].properties || {}).pop);
      popOf[b] = isFinite(pp) && pp > 0 ? pp : 0;
    }

    var perBlock = new Int32Array(nb);
    var cells = []; // 内側にある格子点（格子の番号 j*nx+i を行の順に並べる）
    var claim = new Int32Array(0);
    var nx = 0;
    var ny = 0;
    var dLon = stepM / mLon;
    var dLat = stepM / M_PER_DEG_LAT;

    if (minLon <= maxLon && minLat <= maxLat) {
      nx = Math.floor((maxLon - minLon) / dLon) + 1;
      ny = Math.floor((maxLat - minLat) / dLat) + 1;
      claim = new Int32Array(nx * ny).fill(-1);
      for (b = 0; b < nb; b++) {
        var polysB = blockPolys[b];
        if (polysB.length === 0) continue;
        var ia = Math.max(0, Math.floor((bMinX[b] - minLon) / dLon));
        var ib = Math.min(nx - 1, Math.floor((bMaxX[b] - minLon) / dLon));
        var ja = Math.max(0, Math.floor((bMinY[b] - minLat) / dLat));
        var jb = Math.min(ny - 1, Math.floor((bMaxY[b] - minLat) / dLat));
        for (var j = ja; j <= jb; j++) {
          var py = minLat + j * dLat;
          if (py < bMinY[b] || py > bMaxY[b]) continue;
          for (var i = ia; i <= ib; i++) {
            var cidx = j * nx + i;
            if (claim[cidx] >= 0) continue;
            var px = minLon + i * dLon;
            if (px < bMinX[b] || px > bMaxX[b]) continue;
            for (var q = 0; q < polysB.length; q++) {
              var pg = polysB[q];
              if (px < pg.minX || px > pg.maxX || py < pg.minY || py > pg.maxY) continue;
              if (ringsContain(pg.rings, px, py)) {
                claim[cidx] = b;
                perBlock[b]++;
                break;
              }
            }
          }
        }
      }
    }

    // 代表点で補う町丁目：人口が1以上で、格子点が1つも入らないもの
    var repBlocks = [];
    var total = 0;
    var c;
    for (c = 0; c < claim.length; c++) if (claim[c] >= 0) total++;
    for (b = 0; b < nb; b++) {
      if (popOf[b] >= 1 && perBlock[b] === 0) repBlocks.push(b);
    }
    total += repBlocks.length;

    var lonOut = new Float64Array(total);
    var latOut = new Float64Array(total);
    var blockOut = new Int32Array(total);
    var weightOut = new Float64Array(total);
    var o = 0;
    for (c = 0; c < claim.length; c++) {
      var owner = claim[c];
      if (owner < 0) continue;
      lonOut[o] = minLon + (c % nx) * dLon;
      latOut[o] = minLat + Math.floor(c / nx) * dLat;
      blockOut[o] = owner;
      weightOut[o] = popOf[owner] / perBlock[owner];
      o++;
    }
    for (var rb = 0; rb < repBlocks.length; rb++) {
      var bi = repBlocks[rb];
      var props = features[bi].properties || {};
      var cx = Number(props.cx);
      var cy = Number(props.cy);
      if (!isFinite(cx) || !isFinite(cy)) {
        throw new RangeError('buildGrid: 町丁目 ' + bi + ' に代表点（cx, cy）がありません');
      }
      lonOut[o] = cx;
      latOut[o] = cy;
      blockOut[o] = bi;
      weightOut[o] = popOf[bi];
      o++;
    }

    return { lon: lonOut, lat: latOut, block: blockOut, weight: weightOut };
  }

  // ---------------------------------------------------------------- メッシュ人口

  /**
   * メッシュ人口（mesh.json）から、buildGrid と同じ形の地点の一覧を作る。地点はメッシュの中心で、重みはそのメッシュの人口。
   * meshJson = {meta, size_m, cells: [[メッシュコード, 中心の経度, 中心の緯度, 人口], ...]}。地点の順は cells の順。
   * block：中心を含む区域（blocksGeojson.features の番号。複数に入るときは番号の小さいほう。どれにも入らなければ -1）。
   *   内外の判定は buildGrid と同じ（偶奇規則）。blocksGeojson を省くと、すべて -1。
   * fixedWeight: true を付けて返す（gridReach は町丁目ごとに配り直さない）。code はメッシュコード（cells の順）。
   * 人口が 0 以上の有限の数でないセル、座標が数でないセルは RangeError。入力は書き換えない。
   */
  function gridFromMesh(meshJson, blocksGeojson) {
    if (!meshJson || !meshJson.cells || !(meshJson.cells.length >= 0)) {
      throw new TypeError('gridFromMesh: meshJson に cells（配列）が必要です');
    }
    var cells = meshJson.cells;
    var np = cells.length;
    var features = (blocksGeojson && blocksGeojson.features) || [];
    var nb = features.length;
    var blockPolys = new Array(nb);
    var b;
    for (b = 0; b < nb; b++) blockPolys[b] = extractPolygons(features[b].geometry);

    var lonOut = new Float64Array(np);
    var latOut = new Float64Array(np);
    var blockOut = new Int32Array(np);
    var weightOut = new Float64Array(np);
    var codeOut = new Array(np);
    for (var i = 0; i < np; i++) {
      var c = cells[i];
      if (!c || c.length < 4) throw new RangeError('gridFromMesh: cells[' + i + '] は [コード, 経度, 緯度, 人口] にしてください');
      var lon = c[1];
      var lat = c[2];
      var pop = c[3];
      if (typeof lon !== 'number' || typeof lat !== 'number' || !isFinite(lon) || !isFinite(lat)) {
        throw new RangeError('gridFromMesh: cells[' + i + '] の経度・緯度が数ではありません');
      }
      if (typeof pop !== 'number' || !isFinite(pop) || pop < 0) {
        throw new RangeError('gridFromMesh: cells[' + i + '] の人口が 0 以上の有限の数ではありません（' + pop + '）');
      }
      var owner = -1;
      for (b = 0; b < nb && owner < 0; b++) {
        var polys = blockPolys[b];
        for (var q = 0; q < polys.length; q++) {
          var pg = polys[q];
          if (lon < pg.minX || lon > pg.maxX || lat < pg.minY || lat > pg.maxY) continue;
          if (ringsContain(pg.rings, lon, lat)) { owner = b; break; }
        }
      }
      lonOut[i] = lon;
      latOut[i] = lat;
      blockOut[i] = owner;
      weightOut[i] = pop;
      codeOut[i] = c[0];
    }
    return { lon: lonOut, lat: latOut, block: blockOut, weight: weightOut, fixedWeight: true, code: codeOut };
  }

  // ---------------------------------------------------------------- 格子点ごとの重み

  /**
   * 町丁目ごとの値を格子点に配る（gridReach.weight と weightsFor が共有する、配り方の実装）。
   * その町丁目の値 ÷ その町丁目の ok = 1 の点の数（ok = 0 の点は 0）。
   * ok = 1 の点が1つもない町丁目は、fallback（点ごとの重み）があればそれをそのまま使い、
   * なければその町丁目の全格子点に均等に配る。
   * block の値は 0 以上 values.length 未満であること（呼ぶ側で確かめる）。
   */
  function spreadByBlock(block, ok, values, fallback) {
    var np = block.length;
    var nb = values.length;
    var okCount = new Int32Array(nb);
    var allCount = new Int32Array(nb);
    var i;
    for (i = 0; i < np; i++) {
      allCount[block[i]]++;
      if (ok[i]) okCount[block[i]]++;
    }
    var out = new Float64Array(np);
    for (i = 0; i < np; i++) {
      var b = block[i];
      if (okCount[b] > 0) {
        out[i] = ok[i] ? values[b] / okCount[b] : 0;
      } else if (fallback) {
        out[i] = fallback[i];
      } else {
        out[i] = values[b] / allCount[b];
      }
    }
    return out;
  }

  /**
   * 町丁目ごとの値（blockValues。年代別の人口など）を、格子点の重みに配る。
   * 配り方は gridReach.weight と同じ：その町丁目の値 ÷ その町丁目の ok = 1 の格子点の数（ok = 0 の点は 0）。
   * ok = 1 の点が1つもない町丁目は、その町丁目の全格子点に均等に配る。格子点が1つもない町丁目の値は配られない。
   * blockValues の長さは町丁目の数。格子点の block がそれに収まらないときは RangeError。
   * （grid は町丁目の数をもたないので、末尾の町丁目に格子点がないときの「長すぎる」は見分けられない。）
   * blockValues の値は 0 以上の有限の数。そうでなければ TypeError。入力は書き換えない。
   */
  function weightsFor(grid, ok, blockValues) {
    if (!grid || !grid.block || !grid.lon) throw new TypeError('weightsFor: grid に lon と block が必要です');
    if (!ok || ok.length !== grid.lon.length) {
      throw new RangeError('weightsFor: ok の長さが格子点の数（' + (grid.lon ? grid.lon.length : 0) + '）と合いません');
    }
    if (!blockValues || !(blockValues.length >= 0)) throw new TypeError('weightsFor: blockValues は配列にしてください');
    var nb = blockValues.length;
    var np = grid.lon.length;
    var i;
    for (i = 0; i < np; i++) {
      var b = grid.block[i];
      if (!(b >= 0 && b < nb) || (b | 0) !== b) {
        throw new RangeError('weightsFor: blockValues の長さ（' + nb + '）が町丁目の数と合いません（格子点 ' + i + ' の町丁目の番号は ' + b + '）');
      }
    }
    var values = new Float64Array(nb);
    for (i = 0; i < nb; i++) {
      var v = blockValues[i];
      if (typeof v !== 'number' || !isFinite(v) || v < 0) {
        throw new TypeError('weightsFor: blockValues[' + i + '] が 0 以上の有限の数ではありません（' + v + '）');
      }
      values[i] = v;
    }
    return spreadByBlock(grid.block, ok, values, null);
  }

  // ---------------------------------------------------------------- 格子点ごとの到達

  /**
   * 各格子点から maxM 以内で届く施設（CSR）。格子点も施設と同じ候補ノード方式（graph.locate）で結びつける。
   * 格子点ごとの施設の並びは施設の番号順（歩く距離の順ではない）。
   * 150 m 以内にノードがない格子点は ok = 0（届く施設なし）。
   * weight は ok を反映した人口の重み：その町丁目の人口 ÷ その町丁目の ok = 1 の点の数（ok = 0 の点は 0）。
   * ok = 1 の点が1つもない町丁目は grid.weight をそのまま使う。
   * 重みの配り方は weightsFor と同じ実装（spreadByBlock）。
   * ただし grid.fixedWeight が true、または grid.block に -1（どの区域にも入らない点）を含むとき（メッシュ人口。gridFromMesh）は、
   * 配り直さず、ok = 1 の点は grid.weight のまま、ok = 0 の点は 0 にする。
   * maxM は費用の単位（m または秒）。結果の m も費用の単位で、maxM と maxCost に同じ値を持つ。
   */
  function gridReach(graph, snap, grid, maxM) {
    var np = grid.lon.length;
    var nf = snap.start.length - 1;
    var fstart = snap.start;
    var fnode = snap.node;
    var foff = snap.offsetCost || snap.offsetM;

    var start = new Int32Array(np + 1);
    var ok = new Uint8Array(np);
    var cap = 4096;
    var facBuf = new Int32Array(cap);
    var mBuf = new Float32Array(cap);
    var size = 0;

    for (var i = 0; i < np; i++) {
      start[i] = size;
      var loc = graph.locate(grid.lon[i], grid.lat[i]);
      if (loc.nodes.length === 0) continue;
      ok[i] = 1;
      var dist = graph.reachFrom(loc, maxM).dist;
      for (var f = 0; f < nf; f++) {
        var best = Infinity;
        for (var p = fstart[f]; p < fstart[f + 1]; p++) {
          var total = dist[fnode[p]] + foff[p];
          if (total < best) best = total;
        }
        if (best <= maxM) {
          if (size === cap) {
            cap *= 2;
            var nf2 = new Int32Array(cap);
            nf2.set(facBuf);
            facBuf = nf2;
            var nm2 = new Float32Array(cap);
            nm2.set(mBuf);
            mBuf = nm2;
          }
          facBuf[size] = f;
          mBuf[size] = best;
          size++;
        }
      }
    }
    start[np] = size;

    // 人口の重み：町丁目ごとに、人口 ÷ ok = 1 の点の数（配り方は weightsFor と同じ実装 spreadByBlock）。
    // 町丁目の人口は、grid.weight をその町丁目の点について足したもの。
    // ok = 1 の点がない町丁目は、grid.weight をそのまま使う。
    var weight;
    var i2;
    var fixed = !grid.block || grid.fixedWeight === true;
    if (!fixed) {
      for (i2 = 0; i2 < np; i2++) {
        if (grid.block[i2] < 0) { fixed = true; break; }
      }
    }
    if (fixed) {
      weight = new Float64Array(np);
      for (i2 = 0; i2 < np; i2++) weight[i2] = ok[i2] ? grid.weight[i2] : 0;
    } else {
      var nb = 0;
      for (i2 = 0; i2 < np; i2++) if (grid.block[i2] + 1 > nb) nb = grid.block[i2] + 1;
      var popSum = new Float64Array(nb);
      for (i2 = 0; i2 < np; i2++) popSum[grid.block[i2]] += grid.weight[i2];
      weight = spreadByBlock(grid.block, ok, popSum, grid.weight);
    }

    return { maxM: maxM, maxCost: maxM, start: start, fac: facBuf.slice(0, size), m: mBuf.slice(0, size), ok: ok, weight: weight };
  }

  /**
   * limitM 以内で届く施設の数（facMask が 1 の施設だけ）。格子点ごと。limitM は費用の単位（m または秒。limitCost）。
   * gridReach は maxM までしか施設を持たないので、limitM が gridReach.maxM より大きいと答えられない（例外）。
   */
  function countReach(gridReachResult, facMask, limitM) {
    if (!(limitM <= gridReachResult.maxM)) {
      throw new RangeError('countReach: limitM（' + limitM + '）が gridReach の maxM（' + gridReachResult.maxM + '）を超えています');
    }
    var np = gridReachResult.ok.length;
    var start = gridReachResult.start;
    var fac = gridReachResult.fac;
    var mm = gridReachResult.m;
    var counts = new Int32Array(np);
    for (var i = 0; i < np; i++) {
      var c = 0;
      for (var p = start[i]; p < start[i + 1]; p++) {
        if (mm[p] <= limitM && (!facMask || facMask[fac[p]] === 1)) c++;
      }
      counts[i] = c;
    }
    return counts;
  }

  /** weights の合計に対する割合（0〜1）。below: counts < value、equal: counts == value */
  function shareBelow(counts, weights, value) {
    var sum = 0;
    var below = 0;
    var equal = 0;
    for (var i = 0; i < counts.length; i++) {
      var w = weights[i];
      sum += w;
      if (counts[i] < value) below += w;
      else if (counts[i] === value) equal += w;
    }
    if (!(sum > 0)) return { below: 0, equal: 0 };
    return { below: below / sum, equal: equal / sum };
  }

  /**
   * 町丁目ごとに、その町丁目の ok = 1 の格子点の counts（countReach の結果）をまとめる。
   * 返す配列の長さはどれも blockCount（町丁目の数）。格子点が1つもない町丁目も n = 0 として含める。
   * n: ok = 1 の格子点の数。min・max: 最小と最大。
   * median: n が奇数のときは小さい順に並べた中央の値、偶数のときは中央の2つの平均（小数 .5 になることがある）。
   * n = 0 の町丁目は min・median・max が NaN。ok = 0 の点は数えない。入力は書き換えない。
   * grid.block が 0 以上 blockCount 未満でないとき、ok・counts の長さが格子点の数と合わないときは RangeError。
   */
  function blockStats(grid, ok, counts, blockCount) {
    if (!grid || !grid.block || !grid.lon) throw new TypeError('blockStats: grid に lon と block が必要です');
    var np = grid.lon.length;
    if (!ok || ok.length !== np) {
      throw new RangeError('blockStats: ok の長さが格子点の数（' + np + '）と合いません');
    }
    if (!counts || counts.length !== np) {
      throw new RangeError('blockStats: counts の長さが格子点の数（' + np + '）と合いません');
    }
    if (!(blockCount >= 0) || Math.floor(blockCount) !== blockCount) {
      throw new TypeError('blockStats: blockCount は 0 以上の整数にしてください（' + blockCount + '）');
    }
    var block = grid.block;
    var n = new Int32Array(blockCount);
    var i;
    for (i = 0; i < np; i++) {
      var b = block[i];
      if (!(b >= 0 && b < blockCount)) {
        throw new RangeError('blockStats: 格子点 ' + i + ' の町丁目の番号（' + b + '）が町丁目の数（' + blockCount + '）に収まりません');
      }
      if (ok[i]) n[b]++;
    }
    // 町丁目ごとの値を、並べ替えのために 1 本の配列（CSR 形式）に集める。
    var start = new Int32Array(blockCount + 1);
    for (i = 0; i < blockCount; i++) start[i + 1] = start[i] + n[i];
    var vals = new Float64Array(start[blockCount]);
    var fill = start.slice(0, blockCount);
    for (i = 0; i < np; i++) {
      if (ok[i]) vals[fill[block[i]]++] = counts[i];
    }
    var minOut = new Float64Array(blockCount);
    var medOut = new Float64Array(blockCount);
    var maxOut = new Float64Array(blockCount);
    for (var k = 0; k < blockCount; k++) {
      var cnt = n[k];
      if (cnt === 0) {
        minOut[k] = NaN;
        medOut[k] = NaN;
        maxOut[k] = NaN;
        continue;
      }
      var part = vals.subarray(start[k], start[k + 1]);
      part.sort(); // 型付き配列の sort は数値の昇順
      minOut[k] = part[0];
      maxOut[k] = part[cnt - 1];
      medOut[k] = (cnt & 1) ? part[(cnt - 1) >> 1] : (part[cnt / 2 - 1] + part[cnt / 2]) / 2;
    }
    return { n: n, min: minOut, median: medOut, max: maxOut };
  }

  return {
    DEFAULT_REF_LAT: DEFAULT_REF_LAT,
    M_PER_DEG_LON: M_PER_DEG_LON,
    M_PER_DEG_LAT: M_PER_DEG_LAT,
    SPEED_M_PER_MIN: SPEED_M_PER_MIN,
    SNAP_MAX_M: SNAP_MAX_M,
    SNAP_MARGIN_M: SNAP_MARGIN_M,
    mPerDegLon: mPerDegLon,
    distM: distM,
    createGraph: createGraph,
    snapFacilities: snapFacilities,
    facilityMetersFromDist: facilityMetersFromDist,
    facilityCostFromDist: facilityMetersFromDist,
    buildGrid: buildGrid,
    gridFromMesh: gridFromMesh,
    gridReach: gridReach,
    weightsFor: weightsFor,
    countReach: countReach,
    shareBelow: shareBelow,
    blockStats: blockStats
  };
});
