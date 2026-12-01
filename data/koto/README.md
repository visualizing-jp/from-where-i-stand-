# データの出典とライセンス

このフォルダのファイルは、次の公開データを加工して作成したものです。作成者はいずれも原データの提供者ではありません。

| ファイル | 原データ | 提供者 | ライセンス |
|---|---|---|---|
| `facilities.json` | 公共施設一覧 https://catalog.data.metro.tokyo.lg.jp/dataset/t131083d0000000024 | 江東区（東京都オープンデータカタログ） | クリエイティブ・コモンズ・ライセンス 表示 4.0 国際 https://creativecommons.org/licenses/by/4.0/deed.ja |
| `blocks.geojson` `ward.geojson` | 令和2年国勢調査 小地域（町丁・字等）境界データ（江東区） https://www.e-stat.go.jp/gis/statmap-search?type=2 | 政府統計の総合窓口（e-Stat） | 政府統計の総合窓口（e-Stat）利用規約 https://www.e-stat.go.jp/terms-of-use |
| `blocks.geojson`（`age` `age_merged_into`） | 令和2年国勢調査 小地域集計 統計表 T001082「年齢（5歳階級、4区分）別、男女別人口」（東京都） https://www.e-stat.go.jp/gis/statmap-search/data?statsId=T001082&code=13&downloadType=2 | 政府統計の総合窓口（e-Stat） | 政府統計の総合窓口（e-Stat）利用規約 https://www.e-stat.go.jp/terms-of-use |
| `neighbors.geojson` | 国土数値情報（行政区域） https://nlftp.mlit.go.jp/ksj/ | 国土交通省 | 国土数値情報ダウンロードサイトの利用規約 https://nlftp.mlit.go.jp/ksj/other/agreement_01.html |
| `walk.json` | OpenStreetMap https://www.openstreetmap.org/copyright | © OpenStreetMap contributors | Open Database License (ODbL) 1.0 https://opendatacommons.org/licenses/odbl/1-0/ |

## 加工の内容

- `facilities.json`：空行と、住所も座標も江東区の外にある1件（日光高原学園）を除きました。緯度の小数第1位が誤っていた防災倉庫3件（平野防災倉庫、総合区民センター防災倉庫、東大島第二防災倉庫）は、緯度に0.1度を足して座標を直しました（住所の町丁目の中に入ることを確かめています）。経度の小数点が欠けていた1件（豊洲小学校）は小数点を補いました。
- `blocks.geojson`：名称のないポリゴン（水面など、人口0）を除き、座標を小数第6位に丸めました。統計表 T001082 の「総数」の4項目（15歳未満、15〜64歳、65歳以上、75歳以上）を `KEY_CODE` で結びつけ、`age`（`u15` `a15_64` `a65` `a75`）として付けました。値が `-`（該当なし）の項目は0にしました。値が `X`（秘匿。人数が少ないため、ほかの地域に合算して公表されている）の町丁目は、`age` をすべて0とし、統計表の `HTKSAKI`（合算先の町丁字コード）から求めた合算先の `KEY_CODE` を `age_merged_into` に入れました（有明三丁目・四丁目 → 有明二丁目、新木場一〜三丁目 → 町名「新木場」`131080430`）。有明二丁目の `age` には、有明三丁目・四丁目の分が含まれます。新木場の合算先は町名の単位で `blocks.geojson` にないため、新木場一〜三丁目の分（15〜64歳 21人、65歳以上 9人、うち75歳以上 5人。計30人）は、どの町丁目の `age` にも入っていません。年代別の内訳が公表されていない人数を、推定で町丁目に割り振らないためです。年齢「不詳」の人は `pop` には含まれ、`age` には含まれません。
- `ward.geojson`：町丁目ポリゴンすべての和集合です。
- `neighbors.geojson`：江東区以外の市区町村を取り出しました。
- `walk.json`：歩ける道を選び、江東区の外形から600m以内の範囲で、いちばん大きくつながった部分を残し、形を簡略化しました。このファイルは ODbL 1.0 のもとで提供します。OpenStreetMap 以外のデータは含みません。

`city.json` は、この自治体（江東区）の設定です（文言、距離の換算に使う緯度、徒歩の速さと分数、用意する地点、出典の行など）。データではないので、上の表にはありません。項目の意味は `notes/data-contract.md` の「city.json」の節にあります。

前処理のスクリプトは `scripts/` にあります。
