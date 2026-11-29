# site/walk.js の実装とテストの記録

対象：`site/walk.js`（公開関数の仕様は `notes/data-contract.md`）、`tests/walk.test.js`。
実行環境：Node.js v22.23.5、2コアの Xeon 2.30GHz。

## 実装の要点

- ブラウザでは `<script src="walk.js">` でグローバル変数 `KotoWalk` になり、Node.js では `require` で同じものが得られる（UMD 形式）。外部ライブラリには依存しない。`vm` で `module` のない環境に読み込むテストもある。
- `createGraph`：`xy` と `e` を型付き配列に写す（入力は書き換えない）。隣接リストは CSR（`adjStart`、`adjTo`、`adjW`）。辺の長さは `d`（デシメートル）÷10 の m で、座標から計算し直さない。ノード番号と長さを検査し、不正なら `RangeError`。
- `graph.nearest`：1マス約100m の一様な格子の索引（CSR）。問い合わせ点のマスから外側へリング状に調べ、リング r のノードは (r-1)×マスの幅 以上離れていることを使って打ち切る。同じ距離なら番号の小さいノード。外れ値でマス数が400万を超える場合だけ、マスを2倍ずつ大きくして上限を守る（そのときも打ち切りの条件はマスの幅で計算している）。
- `graph.reach`：距離の上限つき Dijkstra。二分ヒープ（`Float64Array` と `Int32Array`）で、古い項目は取り出したときに捨てる方式。ヒープの容量は有向辺の数 + 2 で足りる。計算中の距離は倍精度、返す `dist` は `Float32Array`。`dist` と `reached` は graph が使い回し、次の呼び出しで前回届いたノードだけを戻すので、毎回の初期化は届いた範囲の分で済む。`reached` は内部バッファの `subarray`（近い順）。範囲外のノードや不正な `maxM` は、届いたノードなし（`dist` はすべて `Infinity`）を返す。
- `graph.reachedSegments`：全辺を走査し、両端の `dist` が `maxM` 以下の辺を返す。
- `snapFacilities`：`nearest(…, 300)`。
- `facilityMeters`：予算 `maxM - origin.offsetM` で `reach` を呼び、`origin.offsetM + dist + 施設の offsetM` が `maxM` 以下の施設だけ値を入れる。
- `buildGrid`：各ポリゴンの外接矩形で絞ってから、経度緯度を平面とみなした偶奇規則で内外を判定する（外周と穴の全リングを数えるので穴に対応）。格子は全町丁目の外接矩形の南西の角を起点に、`stepM / M_PER_DEG_LON`、`stepM / M_PER_DEG_LAT` 間隔。境界上でどちらにも入る点は、番号の小さい町丁目に入れる。点の並びは格子の行順（南から北、西から東）で、代表点で補った点が最後。
- `gridReach`：施設をノードごとにまとめた CSR を作ってから、格子点ごとに `nearest(…, 150)` と `reach(node, maxM - offsetM)` を呼ぶ。出力の CSR は倍々で伸ばす配列に書き、最後に切り詰める。
- `countReach`、`shareBelow`：仕様どおり。`shareBelow` は weights の合計が 0 なら `{below: 0, equal: 0}`。

### 仕様にない決めごと（画面側の担当に伝える）

- `nearest` が見つけられなかったとき、`offsetM` は `Infinity`。`snapFacilities` の `node = -1` の施設も `offsetM = Infinity`。
- `gridReach` の格子点ごとの施設の並びは、届いたノードの近い順。歩く距離の順とは限らない（施設のずれがあるため）。一覧を作るときは `m` で並べ直すこと。
- `facilityMeters` は内部で `graph.reach` を呼ぶので、その後の `graph.reach` の結果（`dist`）は、予算 `maxM - origin.offsetM` で計算したものになる。直後に `reachedSegments(dist, maxM)` を呼ぶ使い方で問題ない（`dist` は届いたノードだけ有限）。ただし `gridReach` や別の `reach` を呼ぶと上書きされる。
- `buildGrid` の戻り値に、代表点で補った点を示す印はない（契約どおり）。見分けるには `lon, lat` が `cx, cy` と等しいかを見る。代表点が必要な町丁目に `cx, cy` がなければ `RangeError`。
- `weight` の合計は浮動小数点の誤差で 524310 にぴったりは一致しない（実測 524309.9999999955、差は 5×10⁻⁹）。画面の表示は丸めてよい。

## テスト結果

`tests/walk.test.js`：22 件、すべて成功（失敗 0）。

| 分類 | 内容 |
|---|---|
| 合成グラフ（手計算） | 川をはさんで橋が1本だけの9ノード。左岸 L3 から右岸 R3 は直線で約60 m、道沿いでは 300+60+300 = 660 m。`reach` の距離 `[300,200,100,0,360,460,560,660,Infinity]`、届いたノードの順、上限650 m で R3 が `Infinity`、上限ちょうど（660 m）は含む、上限0、孤立ノード、前回の結果が残らないこと、`reachedSegments`（6辺。川の向こうとの直結や R2-R3 が入らない）、`facilityMeters`（地点側40 m + 道沿い + 施設側のずれ。F1 = 730 m、F2 = 260 m、F5 = 720 m。上限725 m で F1 だけ `Infinity`、255 m で全部 `Infinity`）、川をはさむ2点（直線80 m、歩くと680 m） |
| `nearest` | 乱数の点300個（範囲の外1.5 kmまで、上限 既定/50/300/1000/5000 m）で、全ノード総当たりと一致（ノード番号と距離）。ノード自身、同じ座標、空のグラフ、不正な座標、外れ値で索引のマスを大きくする経路 |
| `reach` | 乱数グラフ（700ノード）で、素朴な Dijkstra（配列を毎回走査）と一致。25個の始点×5つの上限＝125通りで、距離、届いたノードの集合、近い順を確認。`reachedSegments` の辺の数も一致 |
| `buildGrid` | 小さな例（穴、MultiPolygon、代表点、人口0、間隔の変更、不正な引数、空の入力）。実データは下記 |
| `gridReach` | 乱数グラフ（600ノード、施設41件、格子点120個。150 m 以内にノードがない点を含む）で、総当たりの最寄りノード + 素朴な Dijkstra で数えた結果と、届く施設の集合と距離が一致。`facilityMeters` とも一致 |
| `countReach`、`shareBelow` | 手で数えた小さな例（上限ちょうどを含む、施設の絞り込み、重みが同じ場合、合計0） |
| その他 | 入力を書き換えない（凍結した入力で動かす）、`createGraph` の不正な入力、`<script>` 形式での読み込み、速度の目安 |

### 実データ `blocks.geojson` への `buildGrid`

- 町丁目 155 件（すべて MultiPolygon、穴なし）、人口の合計 524,310。人口 0 の町丁目は 11 件。
- 格子点の数：**3,789 点**（格子 71×118 のうち、町丁目の内側にあるもの）。代表点で補った点：**0 点**（人口1以上の町丁目にはすべて格子点が入った）。
- `weight` の合計：**524309.9999999955**（許容 10⁻⁶ で 524,310 に一致）。町丁目ごとの合計も人口に一致。
- すべての点が `block` の示すポリゴンの内側（別実装の内外判定で確認）。格子上の位置の重複なし。
- 格子のすべての位置を別実装で総当たりし、どこかの町丁目に入る位置と `buildGrid` の点が一致（総当たり 3,789、buildGrid 3,789。テストの許容は3点以内）。
- 面積との整合：町丁目の面積の合計 37.92 km² ÷ (100 m)² = 3,792 に対し、点は 3,789。
- 所要時間：約4 ms。

## 速度の目安

乱数で作った道路網に似たグラフ（交差点を約100 m の格子に置いてゆらがせ、道を3分割。3%の道を欠く）。ノード 58,652、辺 69,828、辺の長さはすべて 40 m 以下。実際の歩行者ネットワークは区内の道がもっと細かいため、届くノード数は多くなる可能性がある。3回測った範囲を示す。

| 項目 | 結果 |
|---|---|
| `createGraph` | 16〜23 ms |
| `reach`（上限 1200 m）1回 | 中央値 0.08〜0.09 ms、95%点 0.10〜0.12 ms（300回、1回あたり届くノード数の平均 1,322） |
| `snapFacilities`（施設600件） | 約1.5〜1.9 ms |
| `gridReach`（格子点 4,500、施設 600、上限 1200 m） | 約 365〜430 ms（出力は延べ 147,784 件） |
| `countReach` + `shareBelow`（4,500点） | 約 2 ms |

テストの速度の判定は、遅すぎる実装を見つけるための緩い上限（`reach` の中央値 50 ms 未満、`gridReach` 60 秒未満）にしてある。実際の値は `node --test` の出力の診断行（`# ノード …`）に出る。

## テストの実行方法に関する注意

この環境の Node.js v22.23.5 では、指示の `node --test tests/` は、ディレクトリを1つのファイルとして読もうとして失敗する（`Cannot find module '/home/claude/koto-view/tests'`）。テストの内容とは無関係。次のどれかなら22件が通る。

```
cd /home/claude/koto-view && node --test tests/walk.test.js
cd /home/claude/koto-view && node --test "tests/**/*.test.js"
```

引数なしの `node --test` は、`scripts/node_check/neg_test.mjs`（別の担当のスクリプト。相対パス `../../site/data/ward.geojson` を開くため、ルートから実行すると ENOENT で失敗する）も拾うので、このテストの合否の確認には向かない。

## 追加：`KotoWalk.weightsFor(grid, ok, blockValues)`（年代別の重み）

仕様は `notes/data-contract.md` の「site/walk.js の公開関数」。町丁目ごとの値（年代別の人口など）を、`gridReach.weight` と同じ配り方で格子点の重みにする。

### 実装の要点

- 配り方は内部関数 `spreadByBlock(block, ok, values, fallback)` の1か所だけにある。町丁目ごとに、値 ÷ その町丁目の ok = 1 の点の数を ok = 1 の点に置き、ok = 0 の点は 0。ok = 1 の点が1つもない町丁目は、`fallback`（点ごとの重み）があればそれをそのまま使い、なければその町丁目の全格子点に均等に配る（値 ÷ 点の数）。
- `weightsFor` は入力を検査して `spreadByBlock` を `fallback` なしで呼ぶ。戻り値は新しい `Float64Array`。入力（`grid`、`ok`、`blockValues`）は書き換えない。
- `gridReach` は、格子点ごとの人口の重みを求める部分を `spreadByBlock` に置き換えた。町丁目の人口は従来どおり `grid.weight` を町丁目ごとに足したもの、ok = 1 の点がない町丁目は `fallback` に `grid.weight` を渡して、従来どおり `grid.weight` をそのまま使う。計算の順序は変えていないので、`gridReach.weight` の値は変更前と同じ。`grid.block` のない格子は従来どおり `ok ? grid.weight : 0`。
- 例外：`grid.block` がない、`ok` の長さが格子点の数と違う、`blockValues` が配列でない（`TypeError`／`RangeError`）、格子点の `block` が `blockValues` の長さに収まらない（`RangeError`）、`blockValues` に 0 以上の有限の数でない値がある（`TypeError`）。最後の検査は仕様にない決めごと（欠損が NaN のまま合計に混ざるのを防ぐため）。

### 仕様の確認が必要な点

- `blockValues` が長すぎる場合は、末尾の町丁目に格子点がなければ見分けられない（`grid` が町丁目の数をもたず、仕様も「格子点が1つもない町丁目の値は配られない」としているため）。短すぎる場合（`grid.block` の最大値 + 1 に満たない）は `RangeError`。実データでは最後の町丁目（154）にも格子点があるので、長さ 154 以下は例外、155 は通る。町丁目の数まで厳密に確かめるには、`buildGrid` が町丁目の数（たとえば `blockCount`）を返す必要がある。これは契約の変更になるので、今回は行っていない。
- `weightsFor(grid, ok, pop)` と `gridReach.weight` は、実データで最大の相対差 4.7×10⁻¹⁵（1,475 点は完全に同じ値）。`gridReach` は町丁目の人口を `grid.weight` の和から求めるため、浮動小数点の丸めの分だけ食い違う。

### テスト結果

`node --test tests/walk.test.js`：45 件すべて成功（失敗 0。既存の 37 件を含む）。追加は 8 件、`<script>` 形式のテストの関数名の一覧に `weightsFor` を足した。

| テスト | 内容 |
|---|---|
| 手計算の例 | 町丁目 3 つ（すべて ok の町丁目 0：100 ÷ 4 = 25、一部が ok = 0 の町丁目 1：90 ÷ 2 = 45 と 0、ok = 1 がない町丁目 2：30 ÷ 3 = 10）を点の並びを混ぜて確認。値 0、割り切れない値、型付き配列の入力、ok が全部 0／全部 1 |
| 格子点のない町丁目 | 途中・末尾の町丁目の値は配られない。点が0個の格子 |
| 例外 | 長さが足りない、空、`ok` の長さ違い、配列でない、`block` なし、NaN・Infinity・負・null・undefined・文字列の値 |
| 入力を書き換えない（合成） | 凍結した `blockValues`、`grid`、`ok` が変わらない。結果は新しい配列で、書き換えても入力に影響しない |
| 実データ：pop | `blockValues` に各町丁目の `pop` を渡した結果が `gridReach.weight` と全 3,789 格子点で一致（許容 10⁻⁹） |
| 実データ：別の値 | 町丁目ごとに異なる正の数を渡し、合計が値の合計に一致（許容 10⁻⁶）、町丁目ごとの合計も一致、ok = 1 の点は 値 ÷ ok の数、ok = 0 の点（ok = 1 がある町丁目）は 0 |
| 実データ：長さ | 155 は通り、154・77・0 は `RangeError` |
| 実データ：入力 | 凍結した `pop` の配列で動き、`grid` と `gridReach` の結果が変わらない |

テストは `pop` と形だけを使い、`blocks.geojson` の `age` には依存しない。
