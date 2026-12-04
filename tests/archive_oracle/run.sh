#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
chunks=${ARCHIVE_ORACLE_CHUNKS:-2}
per_chunk=${ARCHIVE_ORACLE_PER_CHUNK:-10000}
pairs=${ARCHIVE_ORACLE_PAIRS:-300}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

cd "$here"
go build -o "$work/oracle" oracle.go hostile.go

chunk=1
while [ "$chunk" -le "$chunks" ]; do
    "$work/oracle" corpus "$work/corpus.txt" "$chunk" "$per_chunk"
    $zontan run check.zt read "$work/corpus.txt" "$work/result.txt"
    "$work/oracle" compare "$work/corpus.txt" "$work/result.txt"
    chunk=$((chunk + 1))
done

mkdir "$work/written"
$zontan run --allow-write="$work/written" check.zt write "$work/written" "$pairs"
"$work/oracle" verify "$work/written"

mkdir "$work/hostile"
"$work/oracle" hostile-make "$work/hostile"
$zontan run check.zt hostile "$work/hostile" "$work/verdicts.txt"
"$work/oracle" hostile-check "$work/hostile" "$work/verdicts.txt"

scoped="$work/s"
mkdir "$scoped"
"$work/oracle" hostile-make "$scoped"
$zontan run --allow-read="$scoped" --allow-write="$scoped" check.zt hostile "$scoped" "$scoped/verdicts.txt"
"$work/oracle" hostile-check "$scoped" "$scoped/verdicts.txt"
