#!/bin/sh
set -eu

script=$0
sources=${ZONTAN_UPSTREAM_SOURCES:-$(dirname "$0")/upstream_sources.txt}
cache=${ZONTAN_UPSTREAM_CACHE:-$HOME/.cache/zontan-upstream}
show_diff=0
include_unported=0
self_test=0

for arg in "$@"; do
  case $arg in
    --diff) show_diff=1 ;;
    --all) include_unported=1 ;;
    --self-test) self_test=1 ;;
    *) echo "usage: upstream_watch.sh [--diff] [--all] [--self-test]" >&2; exit 2 ;;
  esac
done

trim() { printf '%s' "$1" | sed 's/^ *//; s/ *$//'; }

newest_ref() {
  repo_dir=$1
  url=$2
  case $url in
    https://go.googlesource.com/go) git -C "$repo_dir" tag -l 'go1.26' 'go1.26.[0-9]*' | sort -V | tail -n 1 ;;
    https://go.googlesource.com/crypto) git -C "$repo_dir" tag -l 'v*' | sort -V | tail -n 1 ;;
    *) echo refs/watch/head ;;
  esac
}

sync_cache() {
  url=$1
  repo_dir=$cache/$(printf '%s' "$url" | sed 's#^[a-z]*://##; s#[^A-Za-z0-9._-]#_#g')
  if [ ! -d "$repo_dir" ]; then
    mkdir -p "$cache"
    git clone -q --bare --filter=blob:none "$url" "$repo_dir" 2>/dev/null
  fi
  git -C "$repo_dir" fetch -q --tags origin '+HEAD:refs/watch/head'
  printf '%s' "$repo_dir"
}

check_source() {
  component=$1 url=$2 paths=$3 pin=$4
  repo_dir=$(sync_cache "$url")
  latest=$(newest_ref "$repo_dir" "$url")
  if ! git -C "$repo_dir" rev-parse -q --verify "$pin^{commit}" >/dev/null; then
    echo "$component: pin $pin not found in $url"
    return 1
  fi
  set -f
  numstat=$(git -C "$repo_dir" diff --numstat "$pin" "$latest" -- $paths)
  set +f
  if [ -z "$numstat" ]; then
    echo "$component: unchanged ($pin)"
    return 0
  fi
  summary=$(printf '%s\n' "$numstat" | awk '{f++; if ($1 != "-") a += $1; if ($2 != "-") d += $2} END {printf "%d files, +%d -%d", f, a, d}')
  echo "$component: changed: $summary ($pin -> $latest)"
  printf '%s\n' "$numstat" | awk '{print "  " $3}'
  if [ "$show_diff" = 1 ]; then
    set -f
    git -C "$repo_dir" diff "$pin" "$latest" -- $paths
    set +f
  fi
  return 1
}

run_watch() {
  any_changed=0
  while IFS='|' read -r component url paths pin status; do
    component=$(trim "$component")
    [ -z "$component" ] && continue
    status=$(trim "${status:-}")
    if [ "$status" = "not ported" ] && [ "$include_unported" = 0 ]; then
      continue
    fi
    if printf '%s' "$(trim "$pin")" | grep -Eq '^[0-9a-f]{64}$' || [ "$(trim "$pin")" = sha256 ]; then
      continue
    fi
    check_source "$component" "$(trim "$url")" "$(trim "$paths")" "$(trim "$pin")" || any_changed=1
  done < "$sources"
  return "$any_changed"
}

run_self_test() {
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  git init -q "$work/repo"
  git -C "$work/repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m empty
  echo one > "$work/repo/a.txt"
  git -C "$work/repo" add a.txt
  git -C "$work/repo" -c user.name=t -c user.email=t@t commit -q -m first
  first=$(git -C "$work/repo" rev-parse HEAD)
  printf 'demo | file://%s/repo | a.txt | %s | ported\nskipped | file://%s/repo | a.txt | %s | not ported\n' "$work" "$first" "$work" "nonexistent" > "$work/sources.txt"
  export ZONTAN_UPSTREAM_SOURCES=$work/sources.txt ZONTAN_UPSTREAM_CACHE=$work/cache

  sh "$script" > "$work/out1" || { echo "self-test: expected exit 0 on unchanged"; exit 1; }
  grep -q 'demo: unchanged' "$work/out1" || { echo "self-test: expected unchanged line"; exit 1; }
  grep -q skipped "$work/out1" && { echo "self-test: not ported row must be skipped"; exit 1; }

  echo two > "$work/repo/a.txt"
  git -C "$work/repo" -c user.name=t -c user.email=t@t commit -q -am second
  if sh "$script" > "$work/out2"; then echo "self-test: expected exit 1 on change"; exit 1; fi
  grep -q 'demo: changed: 1 files, +1 -1' "$work/out2" || { echo "self-test: expected changed line"; cat "$work/out2"; exit 1; }
  echo "self-test: ok"
}

if [ "$self_test" = 1 ]; then
  run_self_test
else
  run_watch
fi
