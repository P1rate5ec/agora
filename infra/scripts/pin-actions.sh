#!/usr/bin/env bash
# Rewrite every `uses: owner/repo@tag` in .github/workflows/*.yml to `uses: owner/repo@<full sha> # <tag>`.
# Needs `gh` with API access to the actions' repositories. Annotated tags are dereferenced to the commit.
set -euo pipefail
cd "$(dirname "$0")/../.."
for f in .github/workflows/*.yml; do
  grep -oE 'uses: [A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(/[A-Za-z0-9_./-]+)?@[A-Za-z0-9_.-]+$' "$f" | sort -u | while read -r _ ref; do
    repo="${ref%@*}"; tag="${ref#*@}"; repo="$(echo "$repo" | cut -d/ -f1,2)"
    [[ "$tag" =~ ^[0-9a-f]{40}$ ]] && continue
    read -r type sha < <(gh api "repos/$repo/git/ref/tags/$tag" --jq '.object.type + " " + .object.sha')
    [[ "$type" == tag ]] && sha="$(gh api "repos/$repo/git/tags/$sha" --jq .object.sha)"
    sed -i -E "s#(uses: ${ref%@*})@${tag}\$#\\1@${sha} \# ${tag}#" "$f"
    echo "$f: ${ref%@*}@$tag -> $sha"
  done
done
