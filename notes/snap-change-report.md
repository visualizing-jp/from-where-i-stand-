# 地点とネットワークの結びつけの変更（最寄り1ノード → 候補ノードすべて）の記録

仕様：`notes/data-contract.md` の「地点とネットワークの結びつけ」「site/walk.js の公開関数」、`notes/ui-spec.md`。
実行環境：Node.js v22.23.5、Chrome（headless、Playwright）。

## 変更の理由

OpenStreetMap では歩道が車道と別の線で描かれ、つながる箇所が少ない。直線で数 m 離れた2ノードが道沿いでは数百 m 離れていることがあり、「最寄りの1ノード」の選ばれ方で届く施設数が大きく変わっていた。例：経度 139.81088・緯度 35.66534 は、旧方式で10分に **1 施設**。候補ノード方式では **37 施設**（候補7ノード。候補を1つずつ単独の始点にすると 4〜37 施設になり、全候補を通れる分だけ多い側に寄る）。

## 新方式の値（実データ、全大区分、各町丁目の代表点 cx, cy）

施設数は「歩いて届く施設」、below は人口基準（`gridReach.weight`）で「ここより届く施設が少ない」割合。旧は旧方式（最寄り1ノード、上限 300 m の施設の結びつけ）の参考値。

| 町丁目 | 5分 | 10分 | 15分 |
|---|---|---|---|
| 東雲一丁目 | 3 施設・below 15.9%（旧 2・18.8%） | 9 施設・below 9.0%（旧 7・8.2%） | 36 施設・below 20.2%（旧 33・20.4%） |
| 亀戸二丁目 | 11 施設・below 84.8%（旧 9・85.6%） | 33 施設・below 67.8%（旧 31・75.4%） | 50 施設・below 34.5%（旧 47・36.0%） |
| 有明一丁目 | 0 施設・below 0.0%（旧 0・0.0%） | 4 施設・below 3.1%（旧 3・3.7%） | 10 施設・below 2.7%（旧 10・3.8%） |
| 豊洲五丁目 | 7 施設・below 50.0%（旧 6・59.7%） | 19 施設・below 22.5%（旧 19・29.7%） | 31 施設・below 15.1%（旧 29・16.1%） |
| 東陽四丁目 | 10 施設・below 78.2%（旧 7・69.5%） | 26 施設・below 42.0%（旧 21・36.4%） | 75 施設・below 69.2%（旧 64・60.5%） |

面積基準（`gridReach.ok`）の below は、東雲一丁目 10分 42.1%、亀戸二丁目 10分 81.5%、有明一丁目 10分 31.9%、豊洲五丁目 10分 54.1%、東陽四丁目 10分 66.9%（5分・15分は `node` で同じ式を呼べば得られる）。

円の中の施設数（直線距離だけで決まる）は変わらない：東雲一丁目 5/10/15分で 3/26/58、亀戸二丁目 15/42/76、有明一丁目 1/10/17。

経度 139.81088・緯度 35.66534（10分）：新 **37 施設**（人口基準 below 80.4%、面積基準 88.9%）。旧 1 施設（旧 below 2.2%）。

## gridReach

- 上限 1200 m、格子点 3,789、施設 613。出力の延べ件数（格子点 × 届く施設）は 136,068。
- 所要時間（Node、5回）：885〜1,135 ms（多くは約 900 ms）。旧方式は 808〜881 ms。Chrome（headless）のページ内では 1,136〜1,208 ms。
- `ok = 0` の格子点：**82 点**（3,789 点中。旧方式と同じ数。川や海の上）。`ok = 1` の点が1つもない町丁目（人口 1 以上）は **0**。`ok = 0` の点の重みはすべて 0 で、`weight` の合計は 524309.9999999966（人口の合計 524,310 に 10⁻⁶ 以内で一致）。

## walk.js の変更

- 新しい：`graph.locate`、`graph.reachFrom`、`KotoWalk.facilityMetersFromDist`、定数 `SNAP_MAX_M`（150）・`SNAP_MARGIN_M`（20）。
- 形が変わった：`snapFacilities`（`{start, node, offsetM}` の CSR）、`gridReach`（`maxM`・`weight` を返す。格子点も `locate`）、`countReach`（`limitM > gridReach.maxM` で `RangeError`）、`graph.nearest`（既定の上限 150 m）。
- なくなった：`graph.reach`、`KotoWalk.facilityMeters`。

仕様にない決めごと（利用側に影響するもの）：

- `locate` の候補は、直線距離の近い順（同じなら番号順）。上限との比較は `distM` と同じ式の「以下」。
- `graph.nearest` の上限との比較も、2乗ではなく `sqrt(d2) <= maxM` で行う（2乗の比較は丸めで `distM` と食い違う）。そのため `nearest` と `locate` の d0 の扱いが完全に一致する。
- `reachFrom` は、`loc` に候補がない（または `null`）、`maxM` が不正のときは何も届かない結果を返す。`loc.nodes` に範囲外の番号があると `RangeError`（`work` を汚さないよう、探索の前に検査する）。同じノードが複数あれば初期値の小さいほうを使う。返す `dist` と `reached` は次の `reachFrom` まで有効（graph が使い回す）。ほかの `reachFrom`（`gridReach` を含む）を呼ぶと書き換わる。
- `gridReach` の格子点ごとの施設の並びは、施設の番号順（歩く距離の順ではない）。一覧は `m` で並べ直すこと。
- `gridReach.weight`：`grid.block` がなければ、`ok = 1` の点は `grid.weight`、`ok = 0` の点は 0。`ok = 1` の点がない町丁目は、仕様どおり `grid.weight` をそのまま使うので、その町丁目の `ok = 0` の点の重みは 0 にならない（実データにはない）。
- `facilityMetersFromDist` と `gridReach` の値は、同じ式で計算するので完全に一致する（テストで確認）。

## app.js の変更（画面の構成・見た目・操作は変えていない）

- `computeSubjective()`：`graph.locate`（候補がなければ `noRoad`）→ `graph.reachFrom(loc, maxM)` → `facilityMetersFromDist(walk.snap, res.dist, maxM)`。道は `reachedSegments(res.dist, maxM)`（`dist` をそのまま渡す。旧方式の「予算 = maxM − offsetM」は不要になった）。キャッシュの値から `budget`・`origin` をなくし、`loc` を加えた。
- `buildCompare()` まわり：人口基準の重みは `walk.gridReach.weight`、面積基準の重みは `walk.gridReach.ok`。`walk.areaWeights` はなくした。
- `afterDataLoaded()`：`areaWeights` の作成を削除（`snapFacilities`・`buildGrid`・`gridReach(…, 1200)` の呼び方は同じ）。

## テスト

`cd /home/claude/koto-view && node --test tests/walk.test.js`：**37 件、すべて成功**（失敗 0）。

加えたテスト：

- 手計算の合成グラフ（本通り + 行き止まりの短い道。出発点 O の最寄りは行き止まりの先端 B（8 m）、本通りの M6 が 22 m で 8 + 20 以内）：`locate` の候補（B と M6）、`reachFrom` の各ノードの距離（B 8、M6 22、A 58、M5・M7 72、M0 322）、`facilityMetersFromDist` の値（92、16、18、Infinity、352、80）が手計算と一致。最寄りの1ノード（B）だけだと M7 まで 188 m（候補方式は 72 m）であることも確認。
- `locate`：全ノード総当たりと一致（乱数の点 400 個、d0 が 150 m を超える点 30 以上を含む。密なグラフ 60 点、実データ 146 点も）。150 m の上限と d0 + 20 m の幅、同じ距離の候補、`nearest` の「以下」を手計算の例で確認。
- `reachFrom` と `facilityMetersFromDist`：乱数グラフで、仕様の式をそのまま書いた素朴な実装（Floyd–Warshall で全点対の距離を出し、全候補の組み合わせの最小値を取る）と一致。
- `gridReach`：乱数グラフで素朴な実装と一致。`gridReach.weight`：合成データ（`ok = 0` の点の重みが 0、合計が人口の合計、`ok = 1` の点がない町丁目）と実データ（`blocks.geojson`・`walk.json`・`facilities.json`）で、合計が人口の合計に一致し `ok = 0` の点の重みが 0。
- `countReach`：`limitM > gridReach.maxM` で例外（手作りの結果と、実際の `gridReach(…, 500)` の結果の両方）。
- 外した・作り直したテスト：`reach`、`facilityMeters` に関するもの（`reachFrom`、`facilityMetersFromDist` に置き換え）。速度の目安のテストは `locate`・`reachFrom` に変更（`locate` の中央値 約 0.002 ms、`reachFrom`（上限 1200 m）の中央値 約 0.12 ms）。

壊れやすさの確認：`SNAP_MARGIN_M` を 1 m 小さくする、始点の初期値を 0 にする、`ok = 0` の重みを 0 にしない、`countReach` の例外をなくす、の各変更で、それぞれテストが失敗することを確かめた（候補の境界が「以下」か「未満」かの違いだけは、距離がぴったり同じ値になる偶然がなければ現れないので、テストでは見つからない）。

## ブラウザの確認（`scripts/check_ui2.py`）

Python の `http.server`（site/ を 8765 番で配信、確認後に停止）に対して実行。**115 項目すべて成功**、コンソールのエラー・警告、通信の失敗、外部サーバーへの通信はなし。スクリーンショットは `notes/shots3/`（pc・sp の2画面幅）。

- 届く施設数と割合は、数値を直接書かず、同じページで `KotoWalk` を仕様の式どおりに呼んで求めた値（REF）と一致することを確認：`locate` → `reachFrom` → `facilityMetersFromDist`、`gridReach`（上限 1200 m）→ `countReach` → `shareBelow`。人口基準は `gridReach.weight`、面積基準は `gridReach.ok`。対象は 3 地点（東雲一丁目・亀戸二丁目・有明一丁目）、面積基準、15分、教育だけの絞り込み、地図クリックの地点、経度 139.81088・緯度 35.66534（REF と画面が一致：37 施設、人口基準 80%）。
- 円の中の施設数は数値のまま：東雲一丁目・10分で 26、亀戸二丁目・10分で 42、有明一丁目・5分で 1。REF の直線距離の集計とも一致。
- 道がない地点（経度 139.780・緯度 35.595、海上）：REF でも候補ノードなし、画面は「この近くに歩ける道のデータがありません」、比較・一覧は出ない。
- 旧スクリプトの期待値（東雲一丁目 7、亀戸二丁目 31、有明一丁目 0）は、新方式の値（9、33、0）に置き換わった。有明一丁目・5分は 0 のまま。
- 変えた箇所：スクリーンショットの保存先（`shots3/`）、期待値の扱い、上記の確認項目の追加、コンソール・通信の問題がないことの確認項目、失敗があるときの終了コード。画面の操作手順は同じ。

## 利用側への連絡

- `scripts/verify/`（別の担当が書き換える）の `dump_js.js` と、`scripts/real_check.js`、`scripts/review_tmp/` の一部は、なくなった `KotoWalk.facilityMeters` と `graph.reach` を呼んでいるので、そのままでは動かない。`scripts/real_check.js` は今回の作業の対象外なので手を付けていない。
- `notes/walk-module-report.md` は旧方式の記録で、この変更の記録で置き換わる部分（`graph.reach`、`facilityMeters`、`snapFacilities` の形、`gridReach` の並び）がある。
