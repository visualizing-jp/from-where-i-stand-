#!/bin/sh
# site/ の中身を gh-pages ブランチに公開する（GitHub Pages 用）。
# リポジトリのルートで実行する。公開されるのは、いまの HEAD に入っている site/ の内容。
#   sh scripts/deploy_pages.sh
set -eu

if git fetch -q origin gh-pages 2>/dev/null; then
  parent="-p FETCH_HEAD"
else
  parent=""
fi

tree=$(git rev-parse HEAD:site)
# 前回の公開と中身が同じなら何もしない
if [ -n "$parent" ] && [ "$(git rev-parse FETCH_HEAD^{tree})" = "$tree" ]; then
  echo "site/ は前回の公開と同じです。何もしません。"
  exit 0
fi

# shellcheck disable=SC2086
commit=$(git commit-tree "$tree" $parent -m "site/ を公開（main $(git rev-parse --short HEAD)）")
git push origin "$commit:refs/heads/gh-pages"
echo "gh-pages に公開しました: $commit"
