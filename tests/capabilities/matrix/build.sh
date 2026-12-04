set -eu
zontan=$1
out=$2
shift 2
here=$(cd "$(dirname "$0")" && pwd)
. "$here/chain.sh"
mkdir -p "$out"
cp "$here/mktree.sh" "$here/run.sh" "$here/chain.sh" "$here/cases.txt" "$here/modes.txt" "$out/"
while IFS='|' read -r name cwd flags prefix mode_ops skipped_cases; do
    $zontan build $(echo "$flags" | sed "s|{up}|$chain_up|g") "$here/matrix.zt" -o "$out/matrix-$name" "$@"
done < "$here/modes.txt"
