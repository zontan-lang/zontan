#!/bin/sh
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
chain=$root/bootstrap/chain
points=$chain/points.txt
work=${ZONTAN_CHAIN_DIR:-$HOME/.cache/zontan-native/chain}
[ $# -eq 0 ] || { echo "chain: usage: chain.sh" >&2; exit 2; }

say() {
    echo "chain: $1"
}

fail() {
    echo "chain: $1" >&2
    exit 1
}

has_commit() {
    git -C "$root" cat-file -e "$1^{commit}" 2>/dev/null
}

commit_or_root() {
    if has_commit "$1"; then echo "$1"; else git -C "$root" rev-list --max-parents=0 HEAD; fi
}

sha_of() {
    shasum -a 256 "$1" | cut -d' ' -f1
}

committed_seed_sha() {
    git -C "$root" cat-file blob "$(commit_or_root "$1"):bootstrap/zontan-$2" 2>/dev/null | shasum -a 256 | cut -d' ' -f1
}

field() {
    echo "$1" | cut -d' ' -f"$2"
}

cross_seeds_of_commit() {
    for seed in macos-arm64 linux-x86-64; do
        if git -C "$root" cat-file -e "$(commit_or_root "$1"):bootstrap/zontan-$seed" 2>/dev/null; then
            printf ' %s=%s' "$seed" "$(committed_seed_sha "$1" "$seed")"
        fi
    done
}

unpack() {
    mkdir -p "$2"
    git -C "$root" archive "$(commit_or_root "$1")" compiler | tar -x -C "$2"
}

add_point() {
    commit=$1
    kind=$2
    unpack "$commit" "$run/$commit"
    if [ "$kind" = patch ]; then
        unpack "$commit" "$run/$commit/bridge"
        (cd "$run/$commit/bridge" && patch -p1 -s < "$chain/$commit.patch")
    fi
    echo "$commit $kind $3${4:-}" >> "$run/replay.txt"
}

last_line=$(tail -n 1 "$points")
last_commit=$(field "$last_line" 1)
previous_line=$(tail -n 2 "$points" | head -n 1)
previous_commit=$(field "$previous_line" 1)
previous_sha=$(field "$previous_line" 3)

run=$work/runs/$(date +%s)-$$
mkdir -p "$work/runs"
rm -rf "$work"/runs/*
mkdir -p "$run" "$work/kept"
: > "$run/replay.txt"

if [ -f "$work/kept/$previous_commit" ] && [ "$(sha_of "$work/kept/$previous_commit")" = "$previous_sha" ]; then
    cp "$work/kept/$previous_commit" "$run/start"
elif [ "$(committed_seed_sha "$previous_commit" linux-arm64)" = "$previous_sha" ]; then
    git -C "$root" cat-file blob "$(commit_or_root "$previous_commit"):bootstrap/zontan-linux-arm64" > "$run/start"
elif ! has_commit "$last_commit" && [ "$(committed_seed_sha "$last_commit" linux-arm64)" = "$(field "$last_line" 3)" ]; then
    git -C "$root" cat-file blob "$(commit_or_root "$last_commit"):bootstrap/zontan-linux-arm64" > "$run/start"
else
    fail "no compiler for point $previous_commit: its committed linux-arm64 seed is not the listed stage2"
fi
chmod +x "$run/start"
echo "$last_line" > "$run/points"

while read -r commit kind sha; do
    seeds=""
    [ "$commit" = "$last_commit" ] && seeds=$(cross_seeds_of_commit "$commit")
    add_point "$commit" "$kind" "$sha" "$seeds"
done < "$run/points"

tree_sha=$(sha_of "$root/bootstrap/zontan-linux-arm64")
tree_kind=""
if [ "$tree_sha" != "$(field "$last_line" 3)" ]; then
    tree_kind=direct
    mkdir -p "$run/tree"
    cp -R "$root/compiler" "$run/tree/compiler"
    if [ -f "$chain/pending.patch" ]; then
        tree_kind=patch
        mkdir -p "$run/tree/bridge"
        cp -R "$root/compiler" "$run/tree/bridge/compiler"
        (cd "$run/tree/bridge" && patch -p1 -s < "$chain/pending.patch")
    fi
    tree_seeds=""
    for seed in macos-arm64 linux-x86-64; do
        tree_seeds="$tree_seeds $seed=$(sha_of "$root/bootstrap/zontan-$seed")"
    done
    echo "tree $tree_kind $tree_sha$tree_seeds" >> "$run/replay.txt"
fi

{
cat <<'EOF'
set -eu
[ "$(sha256sum /w/start | cut -d' ' -f1)" = "$1" ] || { echo "chain: the container sees another start compiler"; exit 1; }
previous=/w/start
replayed=0
while read -r point kind want seeds; do
    started=$(date +%s)
    cd "/w/$point"
    builder=$previous
    if [ "$kind" = patch ]; then
        (cd bridge && "$previous" build compiler/zontan.zt -o ../bridged)
        chmod +x bridged
        builder=./bridged
    fi
    "$builder" build compiler/zontan.zt -o stage1
    chmod +x stage1
    ./stage1 build compiler/zontan.zt -o stage2
    chmod +x stage2
    ./stage2 build compiler/zontan.zt -o stage3
    cmp -s stage2 stage3 || { echo "chain: $point: stage2 != stage3"; exit 1; }
    got=$(sha256sum stage2 | cut -d' ' -f1)
    [ "$got" = "$want" ] || { echo "chain: $point: stage2 $got is not $want"; exit 1; }
    for pair in $seeds; do
        target=${pair%%=*}
        ./stage2 build compiler/zontan.zt --target "$target" -o "seed-$target"
        [ "$(sha256sum "seed-$target" | cut -d' ' -f1)" = "${pair#*=}" ] || { echo "chain: $point: --target $target differs from its committed seed"; exit 1; }
    done
    rm -f stage1 stage3 bridged seed-*
    echo "chain: $point $kind ok in $(( $(date +%s) - started ))s${seeds:+, seeds match:$seeds}"
    previous=/w/$point/stage2
    replayed=$((replayed + 1))
done <<'POINTS'
EOF
cat "$run/replay.txt"
cat <<'EOF'
POINTS
[ "$replayed" = "$2" ] || { echo "chain: replayed $replayed of $2 points"; exit 1; }
EOF
} > "$run/replay.sh"

count=$(wc -l < "$run/replay.txt" | tr -d ' ')
say "replaying $count points in docker linux/arm64"
started=$(date +%s)
docker run -i --rm --platform linux/arm64 -v "$run:/w" alpine sh -s -- "$(sha_of "$run/start")" "$count" < "$run/replay.sh"
say "done in $(( $(date +%s) - started ))s"
while read -r commit _; do
    [ "$commit" = tree ] || cp "$run/$commit/stage2" "$work/kept/$commit"
done < "$run/replay.txt"

[ -n "$tree_kind" ] || exit 0
refresh=$(git -C "$root" log -1 --format=%h "$(commit_or_root "$last_commit")..HEAD" -- bootstrap/zontan-linux-arm64)
point="$tree_kind $tree_sha"
rename=""
[ "$tree_kind" = patch ] && rename=" and rename bootstrap/chain/pending.patch to"
if [ -n "$refresh" ] && [ "$(committed_seed_sha "$refresh" linux-arm64)" = "$tree_sha" ]; then
    say "the seeds refreshed in $refresh descend from point $last_commit, but $refresh is not a point: append"
    say "  $refresh $point"
    say "to bootstrap/chain/points.txt${rename:+$rename $refresh.patch}"
    exit 1
fi
say "the seeds in the tree descend from point $last_commit; after committing them, append"
say "  <that commit> $point"
say "to bootstrap/chain/points.txt${rename:+$rename <that commit>.patch}"
