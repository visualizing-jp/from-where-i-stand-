# データ契約（試作 v0）

パスはすべて、リポジトリのルートからの相対パスです。

- `data-src/`：取得した元データ（加工しない）
- `scripts/`：前処理スクリプト（Python）。元データのあるディレクトリの外に置き、`python3 -I scripts/xxx.py` で実行する
- `site/`：配信する静的ファイル。自治体の一覧 `site/cities.json` と、自治体ごとのフォルダ `site/data/<id>/`（前処理の出力と、自治体の設定 `city.json`）を置く。江東区は `site/data/koto/`
- `notes/`：前処理の報告と決定事項

座標はすべて経度・緯度（度）で、小数第6位に丸めます。JSONはUTF-8、改行なしの1行出力です。ただし、人が書き換える設定（`cities.json`、`city.json`）は、読みやすい形に整えた JSON です。

以下の見出しの `site/data/koto/` は、江東区のフォルダです。ほかの自治体のフォルダにも、同じ名前のファイルを置きます（自治体ごとに内容が違うファイルの扱いは「city.json」の節）。

## site/cities.json

自治体の一覧です。起動時に最初に読みます。

```json
{"default": "koto", "cities": [{"id": "koto", "name": "江東区"}]}
```

- `cities`：選べる自治体。`id` は URL の `?city=<id>` に使う名前で、データのフォルダ `site/data/<id>/` の名前と同じにする。`name` は自治体名
- `default`：既定の自治体の `id`。`?city=` がない・空・`cities` にない `id` のときは、この自治体を出す（`default` も一覧にないときは、先頭の自治体）

## site/data/koto/city.json

自治体ごとの設定です。画面の文言、距離の換算に使う緯度、移動の手段と分数、用意する地点、出典の行など、「江東区」に固有で、コードに書いていた値をここに置きます。`app.js` が起動時に `cities.json` → 選んだ自治体の `city.json` → その自治体のデータ（`facilities.json` `blocks.geojson` `ward.geojson` `neighbors.geojson`、道のネットワーク（`travel.mode` が `walk` なら `walk.json`、`car` なら `net.json`。`travels` があるときは、そのどれかが `car` なら `net.json`）、`population.method` が `mesh` なら `mesh.json`。ファイル名は自治体によらず同じ）の順に読み、このファイルから文言・緯度・物差し・地点・出典・見出しを作ります。`<title>`（「公共施設　俯瞰と主観」）は、どの自治体でも `index.html` のままです。神山町の `city.json` は `scripts/kamiyama/build_city.py` が作ります（直すときはスクリプトを直して実行し直す）。

上段の見出し（`<h1>`）は、`cities.json` に自治体が2つ以上あり、`title` が `name` で始まるとき、`name` の部分を自治体のドロップダウン（`<select id="city-select" aria-label="自治体">`、選択肢は `cities.json` の順）にして「［江東区 ▾］の公共施設　俯瞰と主観」の形にします。選ぶと URL を `?city=<id>` にして読み込み直します。自治体が1つのときは `title` を文字のまま出します。

```json
{
  "id": "koto", "name": "江東区", "title": "江東区の公共施設　俯瞰と主観",
  "words": {"resident": "区民", "inside": "区内", "whole": "区全体", "outside": "区外", "border": "区境", "compare": "区内全体"},
  "lat0": 35.65,
  "travel": {"mode": "walk", "label": "徒歩", "verb": "歩いて", "minutes": [5, 10, 15], "defaultMinutes": 10, "mPerMin": 80,
             "note": "80 m を1分として計算（年代によらず同じ）",
             "roads": "歩ける道", "listOrder": "歩く分数の短い順", "network": "歩行者ネットワーク"},
  "categories": ["公園・河川", "教育", "..."],
  "neighborLabels": ["中央区", "港区", "..."],
  "presets": [{"name": "亀戸二丁目"}, "..."],
  "population": {"method": "blocks", "age": true, "note": "...", "noteAge": "..."},
  "views": {"blocks": true},
  "blockSelect": true,
  "sources": [{"label": "施設", "name": "江東区「公共施設一覧」", "url": "https://...", "after": "（CC BY 4.0）を加工"}, "..."],
  "gridStepM": 100
}
```

- `id`：自治体の id。フォルダ `site/data/<id>/` の名前と同じにする（違うときは、フォルダの名前で読み込み、コンソールに警告を出す）
- `name`：自治体名。地図の `aria-label`（「江東区の地図。…」）に使う
- `title`：上段の見出し（`<h1>`）の文字
- `words`：文言の言い分け。文の中の語を、自治体に合わせて入れ替える
  - `resident`：住民（「区民」。年代つきは「15歳未満の区民」のように前に年代を付ける）
  - `inside`：自治体の中（「区内」。「区内全体との比較」「区内の地点」「区内の格子点」を作る）
  - `whole`：自治体全体（「区全体」。「区全体の件数」「区全体を表示」を作る）
  - `outside`：自治体の外（「区外」。町丁目の比較の注意書き「区外の施設は数えていない…」）
  - `border`：自治体の境（「区境」。同じ注意書き「区境の町は実際より少なく出ます」）
  - `compare`：全体との比較の言い方（「区内全体」。タブ「区内全体との比較」、計算中の「区内全体を計算中」。神山町は「町全体」）。省くと `inside` + 「全体」
- `lat0`：距離の換算に使う緯度（度）。経度1度の長さ M_PER_DEG_LON = 111320 × cos(lat0 × π / 180) を決める（江東区 35.65）。`createGraph`・`buildGrid`・`distM` の `refLat` に渡す。`walk.json` の `lat0`（ネットワークの座標の原点）とは別のもの
- `travel`：物差し（移動の手段と時間）
  - `mode`：移動の手段。`walk`（費用は距離 m）か `car`（費用は所要時間 秒。下の「車の物差し」）。それ以外のときは、読み込みを止めてエラーを出す
  - `label`：手段の名前（「徒歩」。操作の帯のラベルと、分数のボタンの `aria-label`「徒歩の分数」）
  - `verb`：「…て届く」の言い方（「歩いて」。「歩いて10分で届く施設」「歩いて届く道」など）
  - `minutes`：選べる分数（江東区・神山町とも 5・10・15）。大きい分数の円が地図に収まる表示から、地名を町名から町丁目名に切り替える。`gridReach` の上限は、`minutes` の最大 × `mPerMin`（車は × 60 秒）
  - `defaultMinutes`：起動時に選んでいる分数。`minutes` のどれか
  - `mPerMin`：歩く速さ（m/分。江東区は 80）。年代によらず同じ。`walk` のときだけ使う。直線距離の円の半径も 分数 × `mPerMin`
  - `accessKmh`・`circleKmh`・`snapMaxM`：`car` のときの、地点・施設から道までの直線部分の速さ、直線距離の円の半径を決める速さ（半径 = 分数 × `circleKmh`）、道に結びつける直線距離の上限（下の「city.json の travel（車のとき）」）。`snapMaxM` は `walk` でも書けば使う（省くと 150 m）
  - `note`：操作の帯に添える文。全角の「（」から後ろ（「（年代によらず同じ）」）は、狭い幅で別の行へ折り返せる別のまとまりとして出し、町丁目の比較では出さない。「（」の前は、読点「、」のあとでだけ折り返す（神山町の長い注記が、狭い幅で帯からはみ出さないように）
  - `caveat`：`note` のあとに、同じ大きさで添える文（神山町「車を運転できる人にとっての数です」）。省略できる
  - `roads`：道の言い方（「歩ける道」／「車の通れる道」）。「この近くに歩ける道のデータがありません」「歩ける道のデータを読み込み中」を作る。省くと「歩ける道」
  - `listOrder`：届く施設の一覧の見出しの補足（「歩く分数の短い順」／「かかる分数の短い順」。「（歩く分数の短い順・N 件）」）。省くと「歩く分数の短い順」
  - `network`：道のネットワークの名前（「歩行者ネットワーク」／「車の道のネットワーク」。読み込みに失敗したときの「…を読み込めませんでした」）。省くと「歩行者ネットワーク」
- `categories`：施設の大区分の名前を、表示の順に並べた配列（江東区は件数の多い順にしてある）。書いていない大区分（`facilities.json` にあるもの）は、件数の多い順にそのあとへ並べる。省略すると、件数の多い順。`facilities.json` に1件もない名前は出さない
- `neighborLabels`：名前を地図に添える周辺の市区町村（`neighbors.geojson` の `name`）。画面の中に代表点があるものだけ描く
- `presets`：用意する地点（操作の帯のボタン。順に並べる）。`name` は、同じ名前の町丁目（`blocks.geojson` の `name`）の代表点（`cx`, `cy`）が地点になる。`lon` と `lat` を書けば、それが地点（町丁目に関係ない場所を置くとき）。どちらもなければ、そのボタンは出さない
- `population`：人口の置き方
  - `method`：`blocks`（小地域の中は均等）か `mesh`（メッシュ人口。`mesh.json` のメッシュの中心を比較の地点にし、重みはメッシュの人口。`KotoWalk.gridFromMesh`）。それ以外のときは、読み込みを止めてエラーを出す。`mesh` のときは、基準は人口だけ（「基準」の切り替えと年代のボタンを出さない）
  - `age`：`blocks.geojson` に年代別の人口（`age`）があるか。`false` のときは、年代のボタンを出さず、人口基準は全年齢だけ
  - `note`：「区内全体との比較」の図の下に出す、人口（全年齢）の注記
  - `noteUnlinked`：`mesh` のときに `note` のあとへ「。」でつなぐ文。`{n}` を、道に結びつけられないメッシュ（`gridReach.ok` が 0）の人口の合計に置き換える（神山町「道につながらない {n} 人を除く」→「令和2年国勢調査の 250 m メッシュ人口。道につながらない 4 人を除く」）。人数が 0 のときは書かない
  - `noteAge`：同じ、年代を選んだときの注記（省略すると `note`）。面積基準の注記は「`words.inside` に `gridStepM` m 間隔で置いた地点。川や海の上を除く」で、ここには書かない
- `views`：`blocks`：「町丁目の比較」（上段の右端のボタンと 3 キー）を出すか。`false` のときは、ボタンを隠し、3 キーも効かない
- `blockSelect`：操作の帯に、区域（町丁目）のドロップダウンを出すか。`false` のときは出さない（神山町。大字が5つで面積が広く、代表点が山の中になるため）。省くと出す
- `sources`：出典の行（地図の下）。1つが1行で、「`label`：（`name` を `url` へのリンクにしたもの）`after`」を作る（`after` は、リンクのあとに続く文字。ライセンスなどを書く）
- `gridStepM`：「区内全体との比較」と「町丁目の比較」に使う格子点の間隔（m。江東区は 100）
- `travels`：選べる移動の手段（省略できる。神山町は車と徒歩の2つ）。1項目は `travel` と同じ形で、`mode` が手段の名前（`car` か `walk`。同じ `mode` を2つ置かない）。省くと `travel` の1つだけ（江東区）
  - 並びの順に、操作の帯の手段の切り替えのボタン（`label` の文字、`id="mode-<mode>"`）を置き、先頭が起動時の手段（`state.mode`）。2つ以上あるときだけ切り替えを出す（`notes/ui-spec.md`「手段の切り替え」）
  - 手段を変えると、見出し・分数のボタン・注記（`note`、`caveat`）・凡例・道の言い方（`roads`）・一覧の補足（`listOrder`）・計算（費用と上限、円の半径）が、その項目の値に変わる。`minutes`・`defaultMinutes` は手段ごと（手段を変えたとき、同じ分数があれば保ち、なければその手段の `defaultMinutes`）
  - `travels` があるときは `travel` を読まない（神山町では、`travel` は `travels` の先頭と同じ中身にしてある。`scripts/kamiyama/check_reach.py` などが `travel` を読むため）
  - 道のネットワークは、`car` の手段が1つでもあれば `net.json`、徒歩だけなら `walk.json`。`net.json` を徒歩で数えるときは、`createGraph` に `cost: 'meters'` を渡して、辺の所要時間 `t` を使わず距離で数える（上限は 分数 × `mPerMin`、直線部分も距離、結びつけの上限はその項目の `snapMaxM`）。円の半径は 分数 × `mPerMin`
  - 手段ごとのグラフ（`createGraph`・`snapFacilities`）と、全体との比較の計算（`gridReach`、上限はその手段の `minutes` の最大 × 1分あたりの費用）は、その手段を最初に使ったときに作って持っておく（もう一方の手段の数を数えるときも「使ったとき」に入る）
  - 地名を町名から町丁目名に切り替える倍率は、先頭の手段の最大の分数の円で決める（手段を変えても変えない）
- `notes`：データの注意の文（文字列の配列。省略できる。神山町は4つ）。俯瞰視点は大区分の一覧の下に見出し「このデータの注意」と箇条書きで常に出し、主観視点はパネルの最後の折りたたみ（`<details id="city-notes">`、見出し行「このデータの注意（N）」、既定は閉じている）に出す。省くか空のときは、どちらも出さない（江東区）。町丁目の比較では出さない

`travel.mode` が `car` のときの計算と、`population.method` が `mesh` のときの扱いは、下の「車の物差し」にあります。画面の側の換算：届くかどうかの上限 = 分数 × 60 秒、円の半径 = 分数 × `circleKmh` ÷ 60 × 1000 m（円との比較の文は 1,000 m 以上を km で小数第1位まで。末尾の .0 は書かない（「10 km」）。未満は m。徒歩はこれまでどおり m）、一覧の分 = 所要時間（秒）÷ 60 の切り上げ（1分未満は1分。徒歩と同じ丸め方）。

## site/data/koto/facilities.json

公共施設の配列です。

```json
[{"id": 1, "name": "江東図書館", "cat": "教育", "sub": "図書館", "lon": 139.812345, "lat": 35.672345, "addr": "江東区南砂6丁目7番52号"}]
```

- `id`：出力順の連番（1始まり）
- `name`：元データの名称（列名は「列1」）
- `cat`：元データの「大区分」
- `sub`：元データの「小区分」
- `addr`：元データの「所在地_連結表記」

## site/data/koto/blocks.geojson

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

## site/data/koto/ward.geojson

江東区全体の外形（町丁目ポリゴンすべての和集合）を1つのFeatureにしたものです。

## site/data/koto/neighbors.geojson

江東区以外の東京都の市区町村の外形です。`properties` は `{"code": "13102", "name": "中央区"}` とします。

## 距離の計算（Python と JavaScript で同じ式を使う）

2点間の距離（m）は平面近似で求めます。緯度は、自治体ごとに `city.json` の `lat0`（距離の換算に使う緯度。江東区は 35.65）です。

```
M_PER_DEG_LON = 111320 * cos(lat0 * π / 180)      // lat0 = 35.65（江東区）
M_PER_DEG_LAT = 110940
dx = (lon2 - lon1) * M_PER_DEG_LON
dy = (lat2 - lat1) * M_PER_DEG_LAT
d  = sqrt(dx*dx + dy*dy)
```

徒歩の速さは、自治体ごとに `city.json` の `travel.mPerMin`（江東区は 80 m/分）です。

## site/data/koto/walk.json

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
KotoWalk.DEFAULT_REF_LAT (= 35.65)
KotoWalk.M_PER_DEG_LON (= DEFAULT_REF_LAT での経度1度の長さ), KotoWalk.M_PER_DEG_LAT, KotoWalk.SPEED_M_PER_MIN (= 80)
KotoWalk.SNAP_MAX_M (= 150), KotoWalk.SNAP_MARGIN_M (= 20)
KotoWalk.mPerDegLon(refLat) -> m   // 緯度 refLat（度）での経度1度の長さ = 111320 * cos(refLat * π / 180)。省くと M_PER_DEG_LON。-90〜90 の数でないときは RangeError
KotoWalk.distM(lon1, lat1, lon2, lat2, refLat) -> m   // refLat は距離の換算に使う緯度（省くと 35.65）

// 距離の換算に使う緯度 refLat（city.json の lat0）：固定値ではなく、グラフと格子を作るときの options.refLat で渡す。
//   省くと 35.65（江東区）で、渡さない呼び出しの結果は変わらない。createGraph と buildGrid には、同じ値を渡す。
//   walk.json の lat0（ノードの座標の原点）とは別のもの。南北の距離（M_PER_DEG_LAT）は緯度によらない。

KotoWalk.createGraph(walkJson, options) -> graph      // options = {refLat}（省略可）
  graph.nodeCount, graph.edgeCount
  graph.refLat, graph.mPerDegLon                      // このグラフが距離の換算に使っている緯度と、経度1度の長さ（m）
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

KotoWalk.buildGrid(blocksGeojson, stepM = 100, options) -> {lon: Float64Array, lat: Float64Array, block: Int32Array, weight: Float64Array}
    // 町丁目ポリゴンの内側にある格子点。block は blocksGeojson.features の番号
    // 格子は、全町丁目の外接矩形の南西の角を起点に stepM 間隔で置く（間隔を度に直すのに options.refLat の緯度を使う。createGraph と同じ値にする）。ポリゴンの境界上の点は内側とみなす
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


町丁目の比較では、`KotoWalk.blockStats(grid, gridReach.ok, KotoWalk.countReach(gridReach, facMask, 分数 × 徒歩の速さ（city.json の travel.mPerMin）), 町丁目の数)` を使います。

## 車の物差し（神山町で使う。江東区の結果は変えない）

移動の手段が車のとき（city.json の `travel.mode` が `car`）は、道の種類ごとに速さが違うので、届くかどうかを距離ではなく所要時間で数えます。計算の形（候補ノードによる結びつけ、最短経路、比較は「≤」）は徒歩と同じで、足し合わせる量を「距離（m）」から「費用」に広げます。費用は、徒歩では距離（m）、車では所要時間（秒）です。

### site/data/<id>/net.json（車の道のネットワーク）
walk.json と同じ形に、辺ごとの所要時間を足したものです。OpenStreetMap 由来のデータだけを入れます。

```json
{"meta": {"source": "© OpenStreetMap contributors", "license": "ODbL 1.0", "license_url": "https://opendatacommons.org/licenses/odbl/1-0/", "osm_base": "...", "max_edge_m": 40, "cost": "seconds",
          "speeds_kmh": {"trunk": 40, "primary": 35, "secondary": 30, "tertiary": 30, "unclassified": 20, "residential": 20, "service": 15, "track": 10}, "nodes": 0, "edges": 0},
 "lon0": 134.2, "lat0": 33.88, "q": 0.000001,
 "xy": [x0, y0, ...],
 "e": [u0, v0, d0, ...],
 "t": [t0, t1, ...]}
```

- `xy`、`e` は walk.json と同じです（`d` は辺の長さ、デシメートル単位の整数）。
- `t` は辺ごとの所要時間（0.1 秒単位の整数、1以上）で、`e` の辺と同じ順です。所要時間 = 長さ ÷ その道の種類の速さ。`*_link` は元の種別と同じ速さです。
- 車が通れない道（footway、path、steps、pedestrian、cycleway、`access=no`・`private`、`motor_vehicle=no`）は入れません。
- 町の外にも、町の外接矩形から 2 km の範囲の道を入れます（町の外を回る経路を数えるため）。最大の連結成分だけを残します。

### city.json の travel（車のとき）
```json
"travel": {"mode": "car", "label": "車", "verb": "車で", "minutes": [5, 10, 15], "defaultMinutes": 10,
           "accessKmh": 20, "circleKmh": 40, "snapMaxM": 300,
           "note": "国道は時速 40 km、県道は 30〜35 km、集落への細い町道は 20 km と仮定（国の道路交通センサスの徳島県・山間部の値をもとに設定）"}
```
- `accessKmh`：地点・施設から道までの直線部分を進む速さ（道に出るまで、道から建物まで）。
- `circleKmh`：直線距離の円の半径を決める速さ（半径 = 分数 × circleKmh。いちばん速い道の速さ）。
- `snapMaxM`：道に結びつける直線距離の上限（徒歩の 150 m に当たる値。山あいでは建物から道までが遠いので 300 m）。候補ノードの条件は min(d0 + 20, snapMaxM) m 以内です。

### site/walk.js の広げ方
```
KotoWalk.createGraph(netJson, options) -> graph     // options = {refLat, accessMPerSec, snapMaxM}（どれも省略可）
    // netJson に t があれば、辺の費用は所要時間（秒 = t × 0.1）。なければ距離（m = d × 0.1）で、これまでと同じ
    // graph.costUnit = 'seconds' | 'meters'
    // accessMPerSec：直線部分の速さ（m/秒）。費用が秒のとき、候補ノードへの直線距離 ÷ accessMPerSec を直線部分の費用にする
    //   （費用が秒で accessMPerSec を渡さないときは TypeError）。費用が距離のときは使わない
    // snapMaxM：結びつけの直線距離の上限（省くと 150）
  graph.locate(lon, lat) -> {nodes, offsetM, offsetCost, nearestM}
    // offsetCost：候補ノードへの直線部分の費用（距離のときは offsetM と同じ値、秒のときは offsetM ÷ accessMPerSec）
  graph.reachFrom(loc, maxCost) -> {dist, reached}       // dist と maxCost は費用の単位（m または秒）
  graph.reachedSegments(dist, maxCost)
KotoWalk.snapFacilities(graph, facilities) -> {start, node, offsetM, offsetCost}
KotoWalk.facilityMetersFromDist(snap, dist, maxCost) -> Float32Array   // 名前はそのままで、費用の単位の値を返す（別名 facilityCostFromDist を足す）
KotoWalk.gridReach(graph, snap, grid, maxCost)          // m は費用の単位。maxM は maxCost と同じ値を両方の名前で持つ
KotoWalk.countReach(gridReach, facMask, limitCost)
```
- 費用が距離のとき（`t` のない walk.json）は、これまでの結果と1ビットも変わらないこと。

#### 同じ道を徒歩で数える：`cost: 'meters'`（2026-12-01 に足したもの）
```
KotoWalk.createGraph(netJson, {refLat, cost: 'meters', snapMaxM})
    // cost: 'meters'：netJson に t があっても、辺の費用を距離（m = d × 0.1）にし、地点・施設から道までの直線部分も距離で数える
    //   （graph.costUnit = 'meters'、graph.accessMPerSec = null。accessMPerSec は要らず、渡しても使わない）。
    //   t は読まない（長さや値の検査もしない）。結果は、netJson から t を取り除いて cost を渡さずに作ったグラフと1ビットも同じ
    // cost を省く（undefined・null）と、これまでどおり t の有無で決める。'meters' 以外の値（'seconds' を含む）は RangeError
```
- 神山町の徒歩（`travels` の `walk`、80 m/分）は、車の道のネットワーク `net.json` を `cost: 'meters'` で使い、上限は 分数 × `mPerMin`（m）、結びつけの上限は `snapMaxM`（300 m）です。`refLat` は車と同じ `lat0`。
- 画面は、車と徒歩のグラフを別々に作って持ちます（`reachFrom` の結果の配列はグラフごとに使い回されるので、手段ごとに別のグラフにする）。

### 人口の置き方がメッシュのとき（city.json の population.method が mesh）
- `site/data/<id>/mesh.json`：`{"meta": {...}, "size_m": 250, "cells": [[メッシュコード, 中心の経度, 中心の緯度, 人口], ...]}`。人が住むメッシュ（人口 1 以上）で、中心が自治体の中にあるものだけです。
- 区内全体との比較の地点は、格子点の代わりにメッシュの中心を使い、重みはそのメッシュの人口です。
```
KotoWalk.gridFromMesh(meshJson, blocksGeojson) -> {lon, lat, block, weight}
    // buildGrid と同じ形。block は、中心を含む区域（blocksGeojson.features の番号。どれにも入らなければ -1）。weight は人口
KotoWalk.gridReach(...) の weight：grid.block に -1 を含む、または grid.fixedWeight が true のときは、町丁目ごとの配り直しをせず、
    ok = 1 の点は grid.weight のまま、ok = 0 の点は 0 にする（gridFromMesh は fixedWeight: true を付けて返す）
```
- 道に結びつけられないメッシュ（ok = 0）の人口は、比較に入りません。その人数を画面の注記に出せるよう、`gridReach` の結果から数えます。

### 実装で決めたこと（walk.js、2026-12-01。上の仕様の意味は変えずに、書かれていなかった点を補う）
- 費用の単位を決めるのは `t` の有無だけです（`meta.cost` は見ません）。`t` が `null`・`undefined` のときは距離です。
- 入力の検査：費用が秒で `accessMPerSec` が数（number）でないとき（省いたときを含む）は TypeError。0 以下・無限大・NaN は RangeError。`snapMaxM` は正の有限の数でなければ RangeError（費用が距離のときも同じ）。`t` の長さが辺の数と違うとき、`t` の値が 0 以上の有限の数でないときは RangeError（`d` と同じく、0 は受け付けます）。
- `graph` に `costUnit`（`'seconds'` | `'meters'`）、`accessMPerSec`（費用が距離のときは `null`）、`snapMaxM`（省いたときは 150）を持たせます。
- `graph.nearest(lon, lat, maxM)` の `maxM` の既定値は `snapMaxM` です（省いたときは 150 で、これまでと同じ）。
- `offsetM` と `nearestM` は、費用の単位によらず直線距離（m）のままです。`offsetCost` は Float32Array で、倍精度の直線距離を `accessMPerSec` で割ってから Float32 に丸めます（Float32 の `offsetM` を割るのではない。差は 10⁻⁶ 秒程度）。距離のときは `offsetM` と同じ値です。
- `reachFrom` は `loc.offsetCost` を初期値に使い、`offsetCost` のない `loc`（これまでの形）では `offsetM` を使います。`facilityMetersFromDist` と `gridReach` も、`snap.offsetCost` がなければ `snap.offsetM` を使います。
- `snapFacilities` の結果は `{start, node, offsetM, offsetCost}`（`offsetM` は m、`offsetCost` は費用の単位）。
- `reachedSegments(dist, maxCost)`、`countReach(gridReach, facMask, limitCost)` の上限も費用の単位です。`countReach` は `gridReach.maxM`（= `maxCost`）と比べます。
- `city.json` の値から呼ぶときの換算（画面の側）：`accessMPerSec` = `accessKmh` ÷ 3.6、`snapMaxM` = `travel.snapMaxM`、`gridReach` の上限 = `minutes` の最大 × 60 秒、`countReach` の上限 = 分数 × 60 秒。直線距離の円の半径 = 分数 × `circleKmh` ÷ 60 × 1000 m。
- `gridFromMesh(meshJson, blocksGeojson)`：地点の順は `cells` の順です。結果に `code`（メッシュコードの配列。`cells` の順）を足しています。中心を含む区域の判定は `buildGrid` と同じ内外判定（偶奇規則）で、複数に入るときは番号の小さい区域にします。`blocksGeojson` を省くと `block` はすべて -1 です。人口は 0 以上の有限の数を受け付け（`mesh.json` には 1 以上だけが入る約束）、それ以外と座標が数でないセルは RangeError、`cells` がないときは TypeError です。
- `block` に -1 を含む地点の一覧は、`weightsFor` と `blockStats` に渡せません（区域の番号の検査で RangeError）。メッシュ人口の自治体で年代別の重みや区域ごとの比較を出すときは、別の作り方が要ります（いまは未対応）。
- 道に結びつけられないメッシュの人口（画面の注記の人数）は、`gridReach` の結果からは直接返しません。`gridReach.ok[i] = 0` の点について `grid.weight[i]` を足して求めます。
