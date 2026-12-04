#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
cache=${ARCHIVE_BENCH_CACHE:-"$HOME/.cache/zontan-native/archive-bench"}
runs=${ARCHIVE_BENCH_RUNS:-5}
zontan=${ZONTAN:-"$root/bin/zontan"}
rows="create-zip create-tar create-tgz list-zip list-tar list-tgz extract-zip extract-tar extract-tgz memory-zip memory-tar"

mkdir -p "$cache/bin"
if [ ! -d "$cache/tree" ]; then
    cp -R "$(go env GOROOT)/src" "$cache/tree"
fi
if [ ! -d "$cache/large" ]; then
    (cd "$root/bench/perf/deflate" && go run deflate.go corpus "$cache/large" "$root")
fi
(cd "$here" && GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -o "$cache/bin/archive_go" archive.go)
"$zontan" build --target linux-arm64 "$here/archive.zt" -o "$cache/bin/archive_zt"

for corpus in tree large; do
    rm -rf "$cache/work-$corpus"
    mkdir -p "$cache/work-$corpus/go" "$cache/work-$corpus/zt"
    for row in $rows; do
        for program in go zt; do
            docker run --rm --platform linux/arm64 -e GOMAXPROCS=1 -e ZONTAN_CPUS=1 -v "$cache:/c" alpine \
                "/c/bin/archive_$program" "$row" "/c/$corpus" "/c/work-$corpus/$program" "$runs" | sed "s/^/$corpus\t$program\t/"
        done
    done
done
