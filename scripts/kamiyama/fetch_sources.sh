#!/usr/bin/env bash
# 神山町（36342）のデータの元データを data-src/kamiyama/ に取得する。
#
# 使い方（リポジトリのルートで実行）:
#   bash scripts/kamiyama/fetch_sources.sh            # まだないファイルだけ取得
#   bash scripts/kamiyama/fetch_sources.sh --force    # すべて取得し直す
#   bash scripts/kamiyama/fetch_sources.sh --osm      # OpenStreetMap だけ取得し直す
#
# 取得したファイルごとに、取得元の URL・取得日時（UTC）・バイト数・SHA-256 を
# data-src/kamiyama/SOURCES.tsv に1行ずつ記録する（同じファイル名の行は書き換える）。
# 取得し直すと、元データの更新で内容が変わることがある。そのときは SHA-256 が変わるので、
# 出力の差分と合わせて確かめること。
#
# OpenStreetMap は Overpass API のミラー（maps.mail.ru）から取る。混んでいると失敗するので、
# 待って再試行する。取得したファイル（osm_highways.json）は大きいので git の管理から外している。
set -euo pipefail
cd "$(dirname "$0")/../.."
DST=data-src/kamiyama
mkdir -p "$DST"
LOG="$DST/SOURCES.tsv"
[ -f "$LOG" ] || printf 'file\turl\tfetched_at_utc\tbytes\tsha256\n' > "$LOG"

FORCE=0; ONLY_OSM=0
for a in "$@"; do
  case "$a" in
    --force) FORCE=1 ;;
    --osm) ONLY_OSM=1 ;;
    *) echo "unknown option: $a" >&2; exit 2 ;;
  esac
done

record() {  # record <file> <url>
  local f="$1" url="$2" now bytes sum tmp
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  bytes=$(stat -c %s "$DST/$f")
  sum=$(sha256sum "$DST/$f" | cut -d' ' -f1)
  tmp=$(mktemp)
  awk -F'\t' -v f="$f" 'NR==1 || $1 != f' "$LOG" > "$tmp"
  printf '%s\t%s\t%s\t%s\t%s\n' "$f" "$url" "$now" "$bytes" "$sum" >> "$tmp"
  { head -n1 "$tmp"; tail -n +2 "$tmp" | sort; } > "$LOG"
  rm -f "$tmp"
}

get() {  # get <file> <url>
  local f="$1" url="$2"
  if [ "$FORCE" = 0 ] && [ -s "$DST/$f" ]; then return; fi
  echo "fetch $f" >&2
  curl -sS --fail --retry 3 --retry-delay 5 -o "$DST/$f.part" "$url"
  mv "$DST/$f.part" "$DST/$f"
  record "$f" "$url"
}

if [ "$ONLY_OSM" = 0 ]; then
  ESTAT=https://www.e-stat.go.jp/gis/statmap-search/data
  KSJ=https://nlftp.mlit.go.jp/ksj
  # 令和2年国勢調査 小地域（町丁・字等）境界データ（神山町、世界測地系 JGD2011、緯度経度、シェープファイル）。人口・世帯数を含む
  get estat_boundary_r2ka36342_jgd2011.zip "$ESTAT?dlserveyId=A002005212020&code=36342&coordSys=1&format=shape&downloadType=5&datum=2011"
  # 令和2年国勢調査 地域メッシュ統計 4次メッシュ（250 m）人口及び世帯（T001142）。1次メッシュ 5034・5134
  get estat_T001142_5034.zip "$ESTAT?statsId=T001142&code=5034&downloadType=2"
  get estat_T001142_5134.zip "$ESTAT?statsId=T001142&code=5134&downloadType=2"
  get estat_T001142_definition.pdf "https://www.e-stat.go.jp/help/data-definition-information/downloaddata/T001142.pdf"
  # 国土数値情報（徳島県）
  get ksj_N03-20250101_36_GML.zip "$KSJ/gml/data/N03/N03-2025/N03-20250101_36_GML.zip"
  get ksj_P05-22_36_GML.zip "$KSJ/gml/data/P05/P05-22/P05-22_36_GML.zip"
  get ksj_P29-23_36_GML.zip "$KSJ/gml/data/P29/P29-23/P29-23_36_GML.zip"
  get ksj_P04-20_36_GML.zip "$KSJ/gml/data/P04/P04-20/P04-20_36_GML.zip"
  get ksj_P14-23_36_GML.zip "$KSJ/gml/data/P14/P14-23/P14-23_36_GML.zip"
  # 国土数値情報のコードリスト（各データの製品仕様のページから参照されているもの）
  mkdir -p "$DST/ksj_codelist"
  for c in PubOfficeCd.html SchoolClassCd-v2_0.html MedClassCd.html \
           welfareInstitution_welfareFacilityMajorClassificationCode.html \
           welfareInstitution_welfareFacilityMiddleClassificationCode.html \
           welfareInstitution_welfareFacilityMinorClassificationCode.html \
           R5_Terms_of_Use_WelfareInstitution.xlsx R3_Terms_of_Use_WelfareInstitution.xlsx; do
    get "ksj_codelist/$c" "$KSJ/gml/codelist/$c"
  done
  # 利用規約と各データのページ（ライセンスの記載の控え）
  mkdir -p "$DST/ksj_pages"
  get ksj_pages/agreement.html "$KSJ/other/agreement.html"
  get ksj_pages/KsjTmplt-P05-2022.html "$KSJ/gml/datalist/KsjTmplt-P05-2022.html"
  get ksj_pages/KsjTmplt-P29-2023.html "$KSJ/gml/datalist/KsjTmplt-P29-2023.html"
  get ksj_pages/KsjTmplt-P04-2020.html "$KSJ/gml/datalist/KsjTmplt-P04-2020.html"
  get ksj_pages/KsjTmplt-P14-2023.html "$KSJ/gml/datalist/KsjTmplt-P14-2023.html"
fi

# OpenStreetMap（道）。クエリは scripts/kamiyama/osm_query.overpassql
OSM_URL=https://maps.mail.ru/osm/tools/overpass/api/interpreter
if [ "$FORCE" = 1 ] || [ "$ONLY_OSM" = 1 ] || [ ! -s "$DST/osm_highways.json" ]; then
  for i in 1 2 3 4 5 6; do
    echo "fetch osm_highways.json (try $i)" >&2
    if curl -sS --fail --max-time 400 -o "$DST/osm_highways.json.part" \
         --data-urlencode "data@scripts/kamiyama/osm_query.overpassql" "$OSM_URL" \
       && python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["elements"], "empty"; print(d["osm3s"]["timestamp_osm_base"])' "$DST/osm_highways.json.part"; then
      mv "$DST/osm_highways.json.part" "$DST/osm_highways.json"
      record osm_highways.json "$OSM_URL (POST data=scripts/kamiyama/osm_query.overpassql)"
      break
    fi
    sleep $((20 * i))
  done
  [ -s "$DST/osm_highways.json" ] || { echo "OpenStreetMap の取得に失敗" >&2; exit 1; }
fi
echo "done" >&2
