#!/bin/sh
# site/ の中身を gh-pages ブランチに公開する（GitHub Pages 用）。
# リポジトリのルートで実行する。公開されるのは、いまの HEAD に入っている site/ の内容（site/ をまるごと。
# 自治体の一覧 site/cities.json と、自治体ごとのフォルダ site/data/<id>/（データと city.json）も含まれる）。
#   sh scripts/deploy_pages.sh
set -eu

# 公開する内容は、GitHub の main と同じでなければならない。
# 手元の main が古いまま公開すると、ほかの人が main に入れた変更（独自ドメインの CNAME など）が公開ページから消える。
git fetch -q origin main
if [ "$(git rev-parse HEAD)" != "$(git rev-parse FETCH_HEAD)" ]; then
  echo "手元の HEAD が GitHub の main と一致しません。公開をやめます。" >&2
  echo "  main が進んでいる場合： git pull --rebase origin main" >&2
  echo "  手元に未 push の変更がある場合： 先に main へ push する" >&2
  exit 1
fi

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
