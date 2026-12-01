# データの出典とライセンス（神山町）

このフォルダのファイルは、次の公開データを加工して作成したものです。作成者はいずれも原データの提供者ではありません。

| ファイル | 原データ | 提供者 | ライセンス |
|---|---|---|---|
| `facilities.json`（`src` が `P05`） | 国土数値情報 市町村役場等及び公的集会施設データ（2022年、徳島県） https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-P05-2022.html | 国土交通省 | クリエイティブ・コモンズ・ライセンス 表示 4.0 国際（国土数値情報ダウンロードサイトコンテンツ利用規約 https://nlftp.mlit.go.jp/ksj/other/agreement.html ） |
| `facilities.json`（`src` が `P29`） | 国土数値情報 学校データ（2023年、徳島県） https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-P29-2023.html | 国土交通省 | 同上（CC BY 4.0） |
| `facilities.json`（`src` が `P04`） | 国土数値情報 医療機関データ（2020年、徳島県） https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-P04-2020.html | 国土交通省 | 同上（CC BY 4.0） |
| `facilities.json`（`src` が `P14`） | 国土数値情報 福祉施設データ（2023年、徳島県） https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-P14-2023.html | 国土交通省 | CC BY 4.0（一部制限）。下の「福祉施設データの利用条件」を参照 |
| `blocks.geojson` `ward.geojson` | 令和2年国勢調査 小地域（町丁・字等）境界データ（神山町、世界測地系 JGD2011） https://www.e-stat.go.jp/gis/statmap-search?type=2 | 政府統計の総合窓口（e-Stat） | 政府統計の総合窓口（e-Stat）利用規約 https://www.e-stat.go.jp/terms-of-use |
| `mesh.json` | 令和2年国勢調査 地域メッシュ統計 4次メッシュ（250 m）人口及び世帯（統計表 T001142、1次メッシュ 5034・5134） https://www.e-stat.go.jp/gis/statmap-search/data?statsId=T001142&code=5034&downloadType=2 ・ https://www.e-stat.go.jp/gis/statmap-search/data?statsId=T001142&code=5134&downloadType=2 | 政府統計の総合窓口（e-Stat） | 政府統計の総合窓口（e-Stat）利用規約 https://www.e-stat.go.jp/terms-of-use |
| `neighbors.geojson` | 国土数値情報 行政区域データ（2025年1月1日、徳島県） https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2025.html | 国土交通省 | 国土数値情報ダウンロードサイトコンテンツ利用規約 https://nlftp.mlit.go.jp/ksj/other/agreement.html |
| `net.json` | OpenStreetMap https://www.openstreetmap.org/copyright | © OpenStreetMap contributors | Open Database License (ODbL) 1.0 https://opendatacommons.org/licenses/odbl/1-0/ |

取得元の URL・取得日時・SHA-256 は `data-src/kamiyama/SOURCES.tsv` にあります（2026-12-01 取得。OpenStreetMap のデータの時点は `net.json` の `meta.osm_base`）。

## 福祉施設データの利用条件（未確認の点があります）

国土数値情報の福祉施設データ（P14）は「CC BY 4.0（一部制限）」で、都道府県・政令指定都市・中核市ごとに利用条件の一覧表があります。

- 2021年度（令和3年度）版の一覧表では、徳島県は「公開可・商用利用不可」でした。
- 2023年度（令和5年度）版の一覧表には、徳島県の行がありません（制限なしと読めます）。
- 2023年度版のデータの中には、2021年度以前に集めた記録がそのまま残っている可能性があり、その記録に 2021年度の条件（商用利用不可）がかかるかどうかは確認できていません。

この教材は商用ではありませんが、扱いが確定するまで、P14 に由来する施設には `facilities.json` で `"src": "P14"` を付けて区別しています（20件）。P14 を外すときは、この20件を除けば足ります（P04・P05 と重なっていた施設は、P04・P05 の記録として残しているので、外しても消えません）。

## 加工の内容

- `facilities.json`：4つのデータから、行政区域コードが 36342 の施設を取り出しました（医療機関データには行政区域コードがないので、所在地が「名西郡神山町」で始まるもの）。すべて町の外形の中にあることを確かめています。
  - `cat`（大区分）はデータごとに「役場・集会施設」（P05）、「学校」（P29）、「医療」（P04）、「福祉」（P14）としました。`sub`（小区分）は、各データの分類コードを、コードリストの名前に直したものです（P05 は施設分類を短くした名前：役場、支所・出張所、公民館、集会施設。P29 は学校分類、P04 は医療機関分類（病院・診療所・歯科診療所）、P14 は福祉施設の小分類。小分類が「－」（細分しない）のときは中分類の名前）。
  - 同じ施設が重複して載っているもの（名前が同じで、位置が 100 m 以内）は1件にまとめました。別のデータとの重複は、P05 > P29 > P04 > P14 の順で先のデータの記録を残しました（医院・歯科医院 6件が P04 と P14 の両方に、地域包括支援センターが P05 と P14 の両方に載っていた）。地域包括支援センターは、P05 の分類（集会施設）ではなく P14 の分類（福祉・地域包括支援センター）にしました。同じデータ（P14）の中で、同じ施設が複数の分類で載っていたもの（4施設・5件）は1件にし、`sub` に分類を「／」でつないで入れました。名前の違う施設は、同じ建物にあっても別の件として残しています。
  - 名称は元データのままです。ただし、空白の連続は全角空白1つにまとめ、学校データの名称の先頭の「名西郡神山町」は除きました（「名西郡神山町広野小学校」→「広野小学校」）。
  - `addr` は「神山町」から始まる形にそろえ、全角の数字を半角にしました。
- `blocks.geojson`：小地域（大字）5区域。座標を小数第6位に丸めました。人口・世帯数は境界データの属性（JINKO・SETAI）です。年代別の人口は入れていません。
- `ward.geojson`：小地域ポリゴンすべての和集合です。
- `neighbors.geojson`：神山町以外の市町村のうち、町の外接矩形を 10 km 広げた範囲にかかるものを、15 km 広げた矩形で切り取り、約 20 m の許容で簡略化しました（隣り合う境界は共有したまま）。国土数値情報の町境と e-Stat の町境は、場所によって最大 300 m ほどずれます。
- `mesh.json`：250 m メッシュの「人口（総数）」です。メッシュの中心が町の外形の中にあり、人口が 1 以上のメッシュ（452）を入れました。中心の経度・緯度はメッシュコードから計算しています（メッシュも小地域境界も JGD2011）。人口の合計は 4,632 人で、小地域の合計 4,647 人より 15 人少なくなります（中心が町の外にあるメッシュの人を含まないため）。
- `net.json`：車が通れる道（国道・県道・町道・林道など。歩道や小道、通行止めの道は除く）を選び、町の外接矩形を 2 km 広げた範囲で、いちばん大きくつながった部分を残し、形を簡略化して、辺ごとの所要時間を足しました。速さは道の種類ごとに、国道（trunk）40、主要地方道（primary）35、一般県道（secondary）と tertiary 30、町道など（unclassified・residential）20、敷地内の道（service）15、林道など（track）10 km/h です。このファイルは ODbL 1.0 のもとで提供します。OpenStreetMap 以外のデータは含みません。

`city.json` は、この自治体（神山町）の設定です（文言、距離の換算に使う緯度、車の物差し、用意する地点、出典の行など）。データではないので、上の表にはありません。`scripts/kamiyama/build_city.py` が作ります。項目の意味は `notes/data-contract.md` の「city.json」と「車の物差し」の節にあります。

前処理のスクリプトは `scripts/kamiyama/` にあります（`bash scripts/kamiyama/run_all.sh` で、元データの取得から出力の検査まで通して実行します）。
