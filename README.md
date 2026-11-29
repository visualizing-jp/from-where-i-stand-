# from-where-i-stand

俯瞰視点と主観視点を1つの画面で切り替える、データ可視化の教材です。題材は東京都江東区の公共施設です。

同じデータでも、誰の問いに答えるかで図が変わることを体験させます。

- **俯瞰視点**：区全体の地図に全施設を表示します。行政の問い「施設の配置に偏りはないか」に答える図です。
- **主観視点**：ある地点から歩いて5・10・15分で届く施設だけを表示します。住民の問い「私の近くに何があるか」に答える図です。

「私の近くに何があるか」は、題材を離れて言いかえると「このデータは、私にとってどんな意味があるか」という、より普遍的な問いです。この教材は、その問いに答える図の一例です。

主観視点では、次の3つを同時に見せます。

1. 直線距離の円の中にある施設数と、道沿いに歩いて届く施設数の差（江東区は運河が多く、橋まで回らないと届かない施設があります）
2. 区内全体のなかで、その地点より届く施設が少ない人の割合（人口基準と面積基準を切り替えられます。人口基準では、年代を選べます：全年齢、15歳未満、15〜64歳、65歳以上、うち75歳以上）
3. 届く施設の一覧と、大区分ごとの内訳

計算はすべてブラウザの中で行います。選んだ地点を外部に送信しません。

公開ページ：https://from-where-i-stand.structure-and-representation.com/

## 公開のしかた

GitHub Pages で、`gh-pages` ブランチの内容を公開しています。`gh-pages` には `site/` の中身だけを置きます。

`main` を更新しただけでは、公開ページは変わりません。`site/` を変えたら、変更を `main` に push したあと、リポジトリのルートで次を実行します。

```
sh scripts/deploy_pages.sh
```

いまの `main` の `site/` が `gh-pages` に置かれ、1分ほどで公開ページに反映されます。手元の `main` が GitHub の `main` と一致していないときは、スクリプトは公開をやめます（独自ドメインの設定 `site/CNAME` など、ほかの変更を消さないためです）。

## 手元での動かし方

静的ファイルだけで動きます。`site/` をWebサーバーで配信してください。

```
cd site
python3 -m http.server 8000
```

ブラウザで `http://localhost:8000` を開きます。`1` キーで俯瞰視点、`2` キーで主観視点に切り替わります。`L` キーで地名の表示と非表示が切り替わります。

## 構成

| 場所 | 内容 |
|---|---|
| `site/` | 配信するファイル。`index.html` `style.css` `app.js`（画面）、`walk.js`（徒歩圏の計算）、`vendor/d3.min.js`（D3 v7.9.0） |
| `site/data/` | 前処理の出力。出典とライセンスは `site/data/README.md` |
| `data-src/` | 取得した元データ（加工していないもの）と、座標の補正の一覧 `facilities/corrections.json` |
| `scripts/` | 前処理（Python）、ブラウザでの確認、検算のスクリプト |
| `tests/` | `walk.js` の単体テスト |
| `notes/` | 仕様（`ui-spec.md` `data-contract.md`）と、各作業の記録 |

## データの出典

| データ | 出典 | ライセンス |
|---|---|---|
| 施設 | 江東区「公共施設一覧」（東京都オープンデータカタログ） https://catalog.data.metro.tokyo.lg.jp/dataset/t131083d0000000024 | CC BY 4.0 |
| 町丁目の境界と人口 | 政府統計の総合窓口（e-Stat）令和2年国勢調査 小地域境界データ https://www.e-stat.go.jp/gis/statmap-search?type=2 | e-Stat利用規約 |
| 周辺の市区町村の境界 | 国土数値情報（行政区域） https://nlftp.mlit.go.jp/ksj/ | 国土数値情報の利用規約 |
| 歩行者ネットワーク | © OpenStreetMap contributors https://www.openstreetmap.org/copyright | ODbL 1.0 |

いずれも加工して使っています。加工の内容は `site/data/README.md` にあります。`site/data/walk.json` は OpenStreetMap の派生データベースで、ODbL 1.0 のもとで提供します。

## 徒歩圏の計算

- 徒歩の速さは 80 m/分 です。
- 地点（出発点、施設、区内の格子点）は、最も近い道の点から 20 m 以内（かつ 150 m 以内）にある点すべてを出入り口として、歩行者ネットワークに結びつけます。
- 歩く距離は「出発点から出入り口までの直線距離 ＋ 道沿いの最短距離 ＋ 出入り口から施設までの直線距離」の最小値です。
- 区内全体との比較は、区内に 100 m 間隔で置いた格子点（3,789点）それぞれについて同じ計算を行い、その分布のなかでの位置を示します。人口基準では、町丁目の人口をその町丁目の格子点に均等に配って重みにします。

定義の全文は `notes/data-contract.md` にあります。

## データを作り直す

Python 3 と `pyshp` `shapely` `networkx` `numpy` が必要です。

```
# 施設
python3 scripts/build_facilities.py \
  --csv data-src/facilities/131083_001_public_facility.csv \
  --boundary data-src/estat_boundary/r2ka13108.shp \
  --corrections data-src/facilities/corrections.json \
  --out site/data/facilities.json \
  --report notes/facilities-report.md

# 町丁目、区の外形、周辺の市区町村
python3 scripts/build_boundaries.py \
  --shp data-src/estat_boundary/r2ka13108.shp \
  --topojson data-src/tokyo_municipalities/13a.topojson \
  --age-zip data-src/estat_population/T001082_13.zip \
  --out-dir site/data

# 歩行者ネットワーク
# 元データ（約32MB）はリポジトリに含めていません。Overpass API から取得します。
curl -o data-src/osm/koto_highways.json \
  --data-urlencode "data@scripts/osm_query.overpassql" \
  https://overpass-api.de/api/interpreter
python3 scripts/build_walk.py data-src/osm/koto_highways.json site/data/ward.geojson site/data/walk.json
```

いまの `walk.json` は、2026-11-28 時点の OpenStreetMap から作りました。

## テストと検算

```
# 計算モジュールの単体テスト
node --test tests/walk.test.js

# Python で別に書いた実装との突き合わせ
python3 scripts/verify/verify_py.py --out scripts/verify/out/py.json
node scripts/verify/dump_js.js
python3 scripts/verify/compare.py

# ブラウザでの確認（Playwright と Google Chrome が必要。先に site/ を 8765 番で配信する）
python3 scripts/check_ui3.py
```

## 既知の限界

- 駅や建物の中の通路、地下通路も歩ける道に含まれます。改札、営業時間、信号、坂、階段による時間は考慮していません。
- 人口は2020年の国勢調査の値で、町丁目の中では均等に住んでいるとみなしています。
- 年代別の人口（15歳未満、15〜64歳、65歳以上、75歳以上）には、年齢「不詳」の人が含まれません。区全体では、人口の合計524,310人に対して、3区分（15歳未満、15〜64歳、65歳以上）の合計が518,190人で、差の6,120人が年齢「不詳」です。
- 国勢調査で人数が少ないために秘匿された町丁目は、年代別の人口を0とし、`age_merged_into` に合算先を記録しています。有明三丁目・四丁目の分は、合算先の有明二丁目に含まれています（有明二丁目だけ、年代別の合計が `pop` を上回ります）。新木場一丁目・二丁目・三丁目は、合算先が町名の単位（新木場）で、町丁目ではありません。この3町丁目の分（15〜64歳 21人、65歳以上 9人、うち75歳以上 5人。計30人）は、どの町丁目の年代別の人口にも入りません。年代別の内訳が公表されていない人数を、推定で町丁目に割り振らないためです。そのため、年代別の人口の町丁目の合計は、区全体の値より、15〜64歳で21人、65歳以上で9人、75歳以上で5人少なくなります。
- 同じ建物に入っている施設は、別々の施設として数えます。
- 施設データの防災倉庫3件は、元データの緯度の誤りを補正して載せています（`data-src/facilities/corrections.json`）。
- 保育園は「公共施設一覧」に含まれていません。
- 施設の大区分は管理上の分類で、年代と一対一には対応しません。「子育て」はこども家庭支援センター8か所とこどもプラザ1か所の9施設だけで、きっずクラブと小学校は「教育」、児童遊園は「公園・河川」に入っています。「子育て」だけに絞って「15歳未満」を選んだ結果を、「子どもが子育て施設に届くかどうか」と読むことはできません。大区分のボタンにカーソルを重ねると、含まれる小区分と件数が表示されます。
- 徒歩の速さは、年代を選んでも 80 m/分 のままです。高齢者や子どもの歩く速さの違いは反映していません。

## ライセンス

コードのライセンスは未定です。データは上の表の各ライセンスに従います。
