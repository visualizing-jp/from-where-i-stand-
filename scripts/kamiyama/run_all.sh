#!/usr/bin/env bash
# 神山町のデータを最初から作り直す（リポジトリのルートで実行）。
#   bash scripts/kamiyama/run_all.sh     （sh scripts/kamiyama/run_all.sh でも、bash で実行し直す）
# 元データがなければ取得する（取得済みのファイルはそのまま使う）。各スクリプトの検査の結果（JSON）は
# scripts/kamiyama/out/ に書く（git の管理の外）。どのスクリプトも、検査に失敗すると止まる。
[ -n "${BASH_VERSION:-}" ] || exec bash "$0" "$@"   # sh（dash）で呼ばれたときは bash で実行し直す（pipefail のため）
set -euo pipefail
cd "$(dirname "$0")/../.."
bash scripts/kamiyama/fetch_sources.sh
mkdir -p scripts/kamiyama/out
for s in build_boundaries build_facilities build_mesh build_net build_city check_reach; do
  echo "== $s" >&2
  python3 -I "scripts/kamiyama/$s.py" > "scripts/kamiyama/out/$s.json"
done
du -cb site/data/kamiyama/* | tail -n 1 >&2
