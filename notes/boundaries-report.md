# 境界データ処理の記録

スクリプト：`scripts/build_boundaries.py`

```
cd /home/claude/koto-view && python3 -I scripts/build_boundaries.py \
  --shp data-src/estat_boundary/r2ka13108.shp \
  --topojson data-src/tokyo_municipalities/13a.topojson \
  --out-dir site/data
```

向きの確認：`scripts/node_check/check_orientation.mjs`（d3-geo の `geoArea`）

## 出力

| ファイル | Feature数 | サイズ（bytes） |
|---|---|---|
| site/data/blocks.geojson | 155 | 192,086 |
| site/data/ward.geojson | 1 | 11,513 |
| site/data/neighbors.geojson | 52 | 133,967 |

いずれも FeatureCollection、UTF-8、改行なし1行、座標は小数第6位。geometry は全Featureで MultiPolygon にそろえた。

## blocks.geojson

- 入力は173ポリゴン。`S_NAME` が空のポリゴンが18件あり除外した（KEY_CODE `131080460` が16件、`131089990` が2件。人口・世帯はいずれも0）。
- 残る155ポリゴンの KEY_CODE は155種類で重複がなく、複数ポリゴンに分かれている町丁目はなかった。スクリプトには、同じ KEY_CODE を1つの MultiPolygon にまとめ、属性は1回だけ採用する処理が入っている。この処理は実データでは動かなかったため、合成データ（離れた2つの箱）でまとめられることだけ確認した。
- 人口合計 524,310（e-Statの江東区総数と一致）、世帯合計 264,278。
- 町の形は間引かず、丸め（小数第6位）と連続する重複点の除去のみ。丸め後に不正になった形はなく、修復は0件。

## ward.geojson

- 173ポリゴンすべて（無名の水面ポリゴンを含む）を丸め後に和集合化した。結果は1パート、穴なし。
- 町丁目155件の和集合は ward の内側に収まっている（はみ出し0）。

## neighbors.geojson

- 13a.topojson のデルタ符号化アークを、スクリプト内で `transform` を使って復元した。
- 53件のうち江東区（13108）を除いた52件を出力した。この TopoJSON に含まれる東京都の自治体は53件で、島しょ部などは含まれない。コードの重複はなく、同じコードを統合する処理は発生しなかった。
- 穴を持つのは3箇所（飛び地を囲む形）。穴は反時計回りになっている。
- 形は間引いていない。

## 向きの確認

- 外周は時計回り、穴は反時計回りにそろえた（shapely の `orient(sign=-1)`）。出力後に Python 側でも全環を符号付き面積で確認した（外周が反時計回りのものは0、穴が時計回りのものは0）。
- Node.js v22 + d3-geo で `geoArea` を各Featureに適用した。半球は 2π ≈ 6.283 sr。

| ファイル | Feature数 | 最大面積（sr） | 半球以上のFeature |
|---|---|---|---|
| blocks.geojson | 155 | 5.745e-8（新砂三丁目） | 0 |
| ward.geojson | 1 | 1.515e-6 | 0 |
| neighbors.geojson | 52 | 5.553e-6（奥多摩町） | 0 |

- 検査が有効なことの確認として、ward.geojson の環を逆順にして測ると 12.566 sr（半球より大きい）になった。向きが逆だと検出できる。
- 面積の目安：奥多摩町は 5.553e-6 sr × 地球半径² で約225 km²、ward は約61 km²（水面を含む）。

## 留意点

- 近隣区の形（国土数値情報系のTopoJSON）と ward（e-Stat町丁目の和集合）は出典が違うため、境界で少し重なる。重なりが出たのは中央区・港区・墨田区・江戸川区で、大きいものでも約 8.8e-6 deg²（港区、おおよそ0.1 km²未満）。背景に描くときは neighbors を先に、ward・blocks を後に描けば見た目には影響しない。
- 全ポリゴンは丸め後も `is_valid`（shapely）を満たしている。
