# データ契約（試作 v0）

パスはすべて、リポジトリのルートからの相対パスです。

- `data-src/`：取得した元データ（加工しない）
- `scripts/`：前処理スクリプト（Python）。元データのあるディレクトリの外に置き、`python3 -I scripts/xxx.py` で実行する
- `site/`：配信する静的ファイル。`site/data/` に前処理の出力を置く
- `notes/`：前処理の報告と決定事項

座標はすべて経度・緯度（度）で、小数第6位に丸めます。JSONはUTF-8、改行なしの1行出力です。

## site/data/facilities.json

公共施設の配列です。

```json
[{"id": 1, "name": "江東図書館", "cat": "教育", "sub": "図書館", "lon": 139.812345, "lat": 35.672345, "addr": "江東区南砂6丁目7番52号"}]
```

- `id`：出力順の連番（1始まり）
- `name`：元データの名称（列名は「列1」）
- `cat`：元データの「大区分」
- `sub`：元データの「小区分」
- `addr`：元データの「所在地_連結表記」

## site/data/blocks.geojson

町丁目のポリゴン（GeoJSON FeatureCollection）です。

```json
{"type": "Feature", "properties": {"key": "13108001001", "name": "清澄一丁目", "pop": 1234, "hh": 600, "cx": 139.79, "cy": 35.68}, "geometry": {...}}
```

- `key`：e-Statの `KEY_CODE`
- `name`：`S_NAME`
- `pop`：`JINKO`、`hh`：`SETAI`
- `cx`, `cy`：`X_CODE`, `Y_CODE`（代表点の経度・緯度）
- `age`：年代別の人口（令和2年国勢調査 小地域集計の統計表 T001082「年齢（5歳階級、4区分）別、男女別人口」の「総数」）。`KEY_CODE` で結合します。

```json
"age": {"u15": 266, "a15_64": 1034, "a65": 271, "a75": 127}
```

  - `u15`：15歳未満、`a15_64`：15〜64歳、`a65`：65歳以上、`a75`：75歳以上（`a75` は `a65` の内数）
  - 年齢「不詳」の人は `pop` には含まれ、`age` には含まれません。そのため `u15 + a15_64 + a65` は `pop` より小さいことがあります
  - 統計表で秘匿されている町丁目（値が `X`。人数が少ないため、ほかの地域に合算して公表されている）は、`age` の値をすべて 0 とし、`"age_merged_into": "合算先の KEY_CODE"` を付けます
    - 合算先が町丁目のとき（有明三丁目・四丁目 → 有明二丁目）：合算先の町丁目の `age` に、その分が含まれています
    - 合算先が町名の単位のとき（新木場一丁目・二丁目・三丁目 → 町名「新木場」、`KEY_CODE` = 131080430）：合算先は `blocks.geojson` にありません。この分（15〜64歳 21人、65歳以上 9人、うち75歳以上 5人。計30人）は、どの町丁目の `age` にも入れません。年代別の内訳が公表されていない人数を、推定で町丁目に割り振らないためです
  - 統計表の値が `-`（該当なし）の町丁目は、`age` の値をすべて 0 とします
  - 各年代の全町丁目の合計に、町名の単位に合算された分を足すと、統計表の江東区全体の行（`KEY_CODE` = 13108）の値に一致します

    | 年代 | 町丁目の合計 | 町名の単位に合算された分 | 区全体の行 |
    |---|---|---|---|
    | 15歳未満 | 66,472 | 0 | 66,472 |
    | 15〜64歳 | 341,695 | 21 | 341,716 |
    | 65歳以上 | 109,993 | 9 | 110,002 |
    | 75歳以上 | 54,654 | 5 | 54,659 |

## site/data/ward.geojson

江東区全体の外形（町丁目ポリゴンすべての和集合）を1つのFeatureにしたものです。

## site/data/neighbors.geojson

江東区以外の東京都の市区町村の外形です。`properties` は `{"code": "13102", "name": "中央区"}` とします。

## 距離の計算（Python と JavaScript で同じ式を使う）

2点間の距離（m）は平面近似で求めます。

```
M_PER_DEG_LON = 111320 * cos(35.65 * π / 180)
M_PER_DEG_LAT = 110940
dx = (lon2 - lon1) * M_PER_DEG_LON
dy = (lat2 - lat1) * M_PER_DEG_LAT
d  = sqrt(dx*dx + dy*dy)
```

徒歩の速さは 80 m/分 です。

## site/data/walk.json

OpenStreetMap から作る歩行者ネットワークです。このファイルには OpenStreetMap 由来のデータだけを入れます（施設や人口のデータは入れません）。

```json
{"meta": {"source": "© OpenStreetMap contributors", "license": "ODbL 1.0", "license_url": "https://opendatacommons.org/licenses/odbl/1-0/", "osm_base": "2026-11-28T04:20:30Z", "max_edge_m": 40, "nodes": 60000, "edges": 70000},
 "lon0": 139.74, "lat0": 35.57, "q": 0.000001,
 "xy": [x0, y0, x1, y1, ...],
 "e": [u0, v0, d0, u1, v1, d1, ...]}
```

- ノード i の座標は `lon = lon0 + xy[2i] * q`、`lat = lat0 + xy[2i+1] * q`（`xy` は整数）
- `e` は無向の辺。`u`, `v` はノード番号、`d` は辺の長さ（デシメートル単位の整数、1以上）。同じ辺の重複と、両端が同じノードの辺は含めません
- どの辺も長さ 40 m 以下です（長い区間には途中にノードを入れてあります）。辺は直線として描けます

## 地点とネットワークの結びつけ（出発点・格子点・施設に共通）

地点 P（出発点、格子点、施設）は、次の「候補ノード」を通ってネットワークに出入りします。

- d0 = P から最も近いノードまでの直線距離
- d0 が 150 m を超えるとき、候補ノードはありません（P はネットワークに結びつきません）
- それ以外のとき、候補ノード = P からの直線距離が min(d0 + 20, 150) m 以下のすべてのノード

最寄りの1ノードだけに結びつけると、車道と別に描かれた歩道や橋の上のノードを拾って、歩く距離が大きくずれる場所があるためです。20 m は、道の両側の歩道と車道をまとめて候補にするための幅です。

出発点 O から施設 F まで歩く距離は、次の最小値です。

```
min over (a ∈ Oの候補, b ∈ Fの候補)  [ 直線距離(O, a) + 道沿いの距離(a, b) + 直線距離(b, F) ]
```

O か F に候補ノードがないとき、歩く距離は Infinity です。上限との比較はすべて「以下」です。

## site/walk.js の公開関数

ブラウザでは `<script src="walk.js">` で読み込み、グローバル変数 `KotoWalk` を使います。Node.js では `require('./walk.js')` で同じものが得られます。

```
KotoWalk.M_PER_DEG_LON, KotoWalk.M_PER_DEG_LAT, KotoWalk.SPEED_M_PER_MIN (= 80)
KotoWalk.SNAP_MAX_M (= 150), KotoWalk.SNAP_MARGIN_M (= 20)
KotoWalk.distM(lon1, lat1, lon2, lat2) -> m

KotoWalk.createGraph(walkJson) -> graph
  graph.nodeCount, graph.edgeCount
  graph.lon(i), graph.lat(i)
  graph.nearest(lon, lat, maxM = 150) -> {node, offsetM}   // 直線距離で最も近いノード。maxM 以内になければ node = -1, offsetM = Infinity
  graph.locate(lon, lat) -> {nodes: Int32Array, offsetM: Float32Array, nearestM}
      // 「地点とネットワークの結びつけ」の候補ノードと、それぞれへの直線距離。nearestM = d0
      // 候補がないとき nodes は長さ 0、nearestM = Infinity
  graph.reachFrom(loc, maxM) -> {dist, reached}
      // loc は graph.locate の結果。候補ノードすべてを始点にし、各始点の初期値をその直線距離にした最短経路探索
      // dist: Float32Array(nodeCount)。出発点からの距離（m、出発点からノードまでの直線距離を含む）。maxM を超えるノードは Infinity
      // reached: Int32Array。届いたノードの番号（近い順）
      // 返す配列は graph が内部で使い回します。次に reachFrom を呼ぶまで有効です
  graph.reachedSegments(dist, maxM) -> Float64Array [lon1, lat1, lon2, lat2, ...]   // 両端が maxM 以内の辺

KotoWalk.snapFacilities(graph, facilities) -> snap
    // 各施設の候補ノードと直線距離（CSR 形式）: {start: Int32Array(施設数+1), node: Int32Array, offsetM: Float32Array}

KotoWalk.facilityMetersFromDist(snap, dist, maxM) -> Float32Array(施設数)
    // dist は graph.reachFrom の結果。各施設まで歩く距離 = min over 候補 b [ dist[b] + 直線距離(b, F) ]
    // maxM を超える施設、届かない施設は Infinity

KotoWalk.buildGrid(blocksGeojson, stepM = 100) -> {lon: Float64Array, lat: Float64Array, block: Int32Array, weight: Float64Array}
    // 町丁目ポリゴンの内側にある格子点。block は blocksGeojson.features の番号
    // 格子は、全町丁目の外接矩形の南西の角を起点に stepM 間隔で置く。ポリゴンの境界上の点は内側とみなす
    // weight は人口の重み = その町丁目の人口 ÷ その町丁目に入った格子点の数
    // 人口が1以上で格子点が1つも入らない町丁目は、代表点（cx, cy）を1点として加える
    // weight の合計は全町丁目の人口の合計に一致する

KotoWalk.gridReach(graph, snap, grid, maxM) -> {maxM, start: Int32Array(点数+1), fac: Int32Array, m: Float32Array, ok: Uint8Array(点数), weight: Float64Array(点数)}
    // 各格子点から maxM 以内で届く施設の番号と歩く距離（CSR 形式）
    // 候補ノードがない格子点（川や海の上など）は ok = 0
    // weight は ok を反映した人口の重み = その町丁目の人口 ÷ その町丁目の ok = 1 の格子点の数（ok = 0 の点は 0）
    //   ok = 1 の点が1つもない町丁目は、grid.weight をそのまま使う
    // weight の合計は全町丁目の人口の合計に一致する

KotoWalk.weightsFor(grid, ok, blockValues) -> Float64Array(点数)
    // 町丁目ごとの値（blockValues：長さは町丁目の数。年代別の人口など）を、格子点の重みに配る
    // 配り方は gridReach.weight と同じ：その町丁目の値 ÷ その町丁目の ok = 1 の格子点の数（ok = 0 の点は 0）
    //   ok = 1 の点が1つもない町丁目は、その町丁目の全格子点に均等に配る。格子点が1つもない町丁目の値は配られない
    // blockValues に各町丁目の pop を渡したとき、結果は gridReach.weight と一致する

KotoWalk.countReach(gridReach, facMask, limitM) -> Int32Array(点数)
    // facMask: Uint8Array(施設数)。1 の施設だけを数える。limitM 以内で届く施設数
    // limitM が gridReach.maxM より大きいときは例外を投げる

KotoWalk.shareBelow(counts, weights, value) -> {below, equal}
    // weights の合計に対する割合（0〜1）。below: counts < value、equal: counts == value
    // 重みが 0 の点は結果に影響しない

KotoWalk.blockStats(grid, ok, counts, blockCount) -> {n: Int32Array, min: Float64Array, median: Float64Array, max: Float64Array}
    // 町丁目ごとに、その町丁目の ok = 1 の格子点の counts（countReach の結果）をまとめる。配列の長さはどれも blockCount（町丁目の数）
    // n: ok = 1 の格子点の数。min・max: 最小と最大
    // median: 中央値。n が奇数のときは小さい順に並べた中央の値、偶数のときは中央の2つの平均（小数 .5 になることがある）
    // n = 0 の町丁目は min・median・max が NaN
```

区内全体との比較では、人口基準の重みに `gridReach.weight` を使い、面積基準の重みには `gridReach.ok`（ok = 1 の点を 1、ok = 0 の点を 0）を使います。
年代を選んだときの人口基準の重みは、`KotoWalk.weightsFor(grid, gridReach.ok, 各町丁目の age の値)` です。


町丁目の比較では、`KotoWalk.blockStats(grid, gridReach.ok, KotoWalk.countReach(gridReach, facMask, 分数 × 80), 町丁目の数)` を使います。
