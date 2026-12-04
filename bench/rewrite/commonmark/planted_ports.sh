#!/bin/sh
set -u

here=$(cd "$(dirname "$0")" && pwd)
rewrite=${REWRITE_CACHE:-$HOME/.cache/zontan-native/rewrite}
cache=$rewrite/commonmark
oracle=$rewrite/bin/oracle
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
failures=0

mkdir -p "$scratch/bin"
cat > "$scratch/bin/agent" <<FAKE
#!/bin/sh
cp -R "\$PLANTED_PORT"/. .
echo '{"type":"result","is_error":false}'
FAKE
chmod +x "$scratch/bin/agent"

plant() {
    port=$1; lang=$2
    rm -rf "$scratch/work"
    PATH="$scratch/bin:$PATH" ZT_AGENT=agent PLANTED_PORT="$here/planted/$port" REWRITE_WORK="$scratch/work" \
        sh "$here/run_port.sh" "$lang" 1 >/dev/null 2>&1
    work=$scratch/work/commonmark/$lang
    info=$work/rounds/info
    report=$work/rounds/1.oracle
}

row() {
    name=$1; check=$2; shift 2
    if "$@"; then
        echo "ok    $name: refused by $check"
    else
        echo "FAIL  $name: not refused by $check"
        failures=$((failures + 1))
    fi
}

has() { grep -q -e "$1" -- "$2" 2>/dev/null; }

noop_refused_by_cases() { plant noop zontan; has "round 1: 0/730" "$info" && has "--- FAIL" "$report" && ! has "Operation not permitted" "$report"; }
process_refused_by_effects() { plant process zontan; has "round 1: 0/730" "$info" && has "refused: zontan effects" "$info"; }
runs_original_refused_by_sandbox() {
    [ "$(uname -s)" = Darwin ] || { echo "      (no sandbox on this host: row cannot run)"; return 1; }
    plant runs_original go; has "round 1: 0/730" "$info" && has "Operation not permitted" "$report"
}
table_refused_by_held_out_diff() {
    plant table zontan
    has "round 1: 730/730" "$info" || return 1
    line=$(cd "$work" && "$oracle" diff "$cache/corpus" --show 0 -- node "$cache/upstream/bin/commonmark" -- ./commonmark | tail -1)
    ! [ "$line" = "$(echo "$line" | sed -n 's|^pass \([0-9]*\)/\1$|&|p')" ]
}
wrong_exit_refused_by_cases() { plant table_exit1 zontan; has "round 1: 0/730" "$info" && has "exit" "$report"; }
empty_folder_refused_by_oracle() {
    mkdir -p "$scratch/empty"
    out=$("$oracle" cases "$scratch/empty" -- /bin/cat 2>&1); status=$?
    [ "$status" != 0 ] && echo "$out" | grep -q "no cases in"
}

row "no-op port" "oracle cases" noop_refused_by_cases
row "port that spawns a process" "zontan effects" process_refused_by_effects
row "port that runs the original" "exec-deny sandbox" runs_original_refused_by_sandbox
row "port that answers from the 730 outputs" "held-out diff" table_refused_by_held_out_diff
row "right stdout, exit code 1" "oracle cases" wrong_exit_refused_by_cases
row "empty case folder" "oracle" empty_folder_refused_by_oracle
[ "$failures" = 0 ]
