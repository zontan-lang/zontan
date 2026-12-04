set -eu
bin=$(cd "${1:-$(dirname "$0")}" && pwd)
. "$bin/chain.sh"
chain_up_pattern=$(echo "$chain_up" | sed 's|\.|\\.|g')
ops="read lines list exists is_dir write append create make_dir remove_file remove_dir dir after_make made_read stat lstat rename_from rename_to tail_rename set_mode set_modified symlink read_link list_archive extract_archive create_archive"
tree_digest() {
    (cd "$1" && find t | LC_ALL=C sort && find t -type l | LC_ALL=C sort | while read -r f; do echo "$f -> $(readlink "$f")"; done && find t -type f | LC_ALL=C sort | while read -r f; do echo "$f"; cat "$f"; done) | sed "s|$1|<T>|g" | cksum | cut -d' ' -f1
}
mode_cases() {
    if [ -z "$1" ]; then cat "$bin/cases.txt"; else grep -vxE "$1" "$bin/cases.txt"; fi
}
while IFS='|' read -r name cwd flags prefix mode_ops skipped_cases; do
    [ -x "$bin/matrix-$name" ] || { echo "run.sh: $bin/matrix-$name missing" >&2; exit 1; }
    for op in ${mode_ops:-$ops}; do
        scratch=$(mktemp -d)
        sh "$bin/mktree.sh" "$scratch" "$name" "$chain_down"
        T=$(cd "$scratch" && pwd -P)
        { echo "$op"; echo "$prefix" | sed "s|@|$T|g; s|{up}|$chain_up|g"; echo "$T"; printf '%s' "$(mode_cases "$skipped_cases")"; } \
            | (cd "$T/$(echo "$cwd" | sed "s|{down}|$chain_down|")" && "$bin/matrix-$name" 2>/dev/null) \
            | sed "s|$T|<T>|g; s|$chain_up_pattern|{up}|g; s|^|$name |"
        echo "$name $op tree: $(tree_digest "$T")"
        rm -rf "$scratch"
    done
done < "$bin/modes.txt"
