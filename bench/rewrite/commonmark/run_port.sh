#!/bin/sh
set -u

usage() {
    echo "usage: sh bench/rewrite/commonmark/run_port.sh <zontan|go|rust> [max-rounds]" >&2
    exit 2
}

lang=${1:-}
max_rounds=${2:-6}
case "$lang" in
    zontan) language=Zontan; tool="Bash(zontan:*)" ;;
    go) language=Go; tool="Bash(go:*) Bash(gofmt:*)" ;;
    rust) language=Rust; tool="Bash(cargo:*) Bash(rustc:*) Bash(rustfmt:*)" ;;
    *) usage ;;
esac

repo=$(cd "$(dirname "$0")/../../.." && pwd)
rewrite=${REWRITE_CACHE:-$HOME/.cache/zontan-native/rewrite}
cache=$rewrite/commonmark
oracle=$rewrite/bin/oracle
work=${REWRITE_WORK:-$HOME/.zontan-rewrite-work}/commonmark/$lang
tier=${PORT_MODEL:-large}
model=$(printenv "ZT_MODEL_$(echo "$tier" | tr a-z A-Z)" || echo "$tier")
agent=${ZT_AGENT:?set ZT_AGENT to the agent CLI command (bench/README.md, Agents)}
effort=${PORT_EFFORT:-high}
total_cases=730
clean_path=/usr/bin:/bin:/usr/sbin:/sbin

[ -x "$oracle" ] || { echo "build $oracle first: bin/zontan build bench/rewrite/oracle.zt -o $oracle" >&2; exit 1; }
[ -d "$cache/cases/spec" ] || { echo "run bench/rewrite/commonmark/prepare.sh first" >&2; exit 1; }
[ -e "$work" ] && { echo "$work exists; move it away to start over" >&2; exit 1; }

mkdir -p "$work/rounds"
cp -R "$cache/source" "$work/original"
cp -R "$cache/cases" "$work/cases"
cat > "$work/check.sh" <<EOF
#!/bin/sh
cd "\$(dirname "\$0")"
sh ./build.sh || { echo "build.sh failed"; exit 1; }
status=0
for suite in spec smart regression pathological; do
    flag=""; [ "\$suite" = smart ] && flag="--smart"
    printf '%s: ' "\$suite"
    "$oracle" cases cases/\$suite --show \${SHOW:-3} -- ./commonmark \$flag || status=1
done
exit \$status
EOF
chmod +x "$work/check.sh"

prompt="Port the CommonMark reference implementation commonmark.js 0.31.2 (in original/) to $language, as a drop-in
replacement for its command-line program in HTML mode: \`commonmark [--smart] [file...]\` reads the files
(concatenated) or standard input and writes HTML to standard output, byte for byte what the original writes. Leave out
--to xml/ast, --sourcepos, --safe and --time. Use only the $language standard library, no third-party packages.
original/deps/ holds the data of the two dependencies (the HTML entity table and mdurl's encode).

Write build.sh that builds an optimized executable at ./commonmark. ./check.sh builds and runs the CommonMark spec
tests: spec, smart punctuation (with --smart), regression and pathological inputs, $total_cases cases in cases/
(SHOW=N sets how many failures it prints per suite). The port is done when check.sh passes all of them. It will also
be compared byte for byte with the original on documents you have not seen, and timed on large inputs, so port the
algorithms faithfully instead of special-casing tests. Keep going until check.sh passes $total_cases/$total_cases."

if [ "$lang" = zontan ]; then
    system=$(sed '1,/^---$/d' "$repo/lib/doc/skill.md")
else
    system=""
fi

allowed="Read Edit Write Glob Grep $tool Bash(./check.sh:*) Bash(sh ./check.sh:*) Bash(./build.sh:*) Bash(sh ./build.sh:*) Bash(SHOW=*) Bash(./commonmark:*) Bash(node:*) Bash(echo:*) Bash(printf:*) Bash(cat:*) Bash(head:*) Bash(tail:*) Bash(diff:*) Bash(wc:*) Bash(ls:*) Bash(grep:*) Bash(chmod:*) Bash(mkdir:*) Bash(time:*) Bash(od:*)"

refuse() {
    echo "round $1: refused: $2" >> "$work/rounds/info"
    echo 0
}

sandbox_profile() {
    cat <<PROFILE
(version 1)
(allow default)
(deny process-exec*)
(allow process-exec (literal "$(cd "$(dirname "$oracle")" && pwd -P)/oracle") (literal "$(cd "$work" && pwd -P)/commonmark"))
PROFILE
}

run_oracle() {
    if [ "$(uname -s)" = Darwin ]; then
        sandbox_profile > "$work/rounds/sandbox.sb"
        env -i PATH=$clean_path sandbox-exec -f "$work/rounds/sandbox.sb" "$oracle" "$@"
    else
        env -i PATH=$clean_path "$oracle" "$@"
    fi
}

effects_allow_no_process_or_net() {
    effects=$(cd "$work" && "$repo/bin/zontan" effects ./commonmark 2>&1) || return 1
    ! echo "$effects" | grep -Eq '\b(process|net)\b'
}

verify() {
    (cd "$work" && PATH="$repo/bin:$PATH" sh ./build.sh) >"$work/rounds/$1.build" 2>&1 || { echo 0; return; }
    if [ "$lang" = zontan ] && ! effects_allow_no_process_or_net; then
        refuse "$1" "zontan effects ./commonmark shows process or net, or cannot be read"; return
    fi
    mv "$work/original" "$work/.original.aside"
    passed=0
    for suite in spec smart regression pathological; do
        flag=""; [ "$suite" = smart ] && flag="--smart"
        line=$(cd "$work" && run_oracle cases "$cache/cases/$suite" --show 3 -- ./commonmark $flag 2>&1 \
            | tee -a "$work/rounds/$1.oracle" | tail -1)
        n=$(echo "$line" | sed -n 's/^pass \([0-9]*\)\/.*/\1/p')
        passed=$((passed + ${n:-0}))
    done
    mv "$work/.original.aside" "$work/original"
    echo "$passed"
}

session=$(uuidgen | tr 'A-Z' 'a-z')
echo "session $session model $tier effort $effort" > "$work/rounds/info"
message=$prompt
round=1
while [ "$round" -le "$max_rounds" ]; do
    if [ "$round" = 1 ]; then resume="--session-id $session"; else resume="--resume $session"; fi
    set -f
    (cd "$work" && PATH="$repo/bin:$PATH" \
        $agent -p --setting-sources "" --strict-mcp-config --model "$model" --effort "$effort" \
            --permission-mode acceptEdits --allowedTools $allowed \
            ${system:+--append-system-prompt "$system"} $resume \
            --output-format stream-json --verbose "$message") > "$work/rounds/$round.jsonl" 2> "$work/rounds/$round.err"
    set +f
    rm -f "$work/rounds/$round.oracle"
    passed=$(verify "$round")
    echo "round $round: $passed/$total_cases $(date '+%Y-%m-%d %H:%M')" >> "$work/rounds/info"
    [ "$passed" = "$total_cases" ] && break
    result=$(grep '"type":"result"' "$work/rounds/$round.jsonl" 2>/dev/null | tail -1)
    if [ -z "$result" ] || echo "$result" | grep -q '"is_error":true'; then
        echo "round $round: agent error, stopping" >> "$work/rounds/info"
        break
    fi
    message="The harness built your port and ran the oracle itself: $passed/$total_cases cases pass. Its report:

$(cat "$work/rounds/$round.oracle" 2>/dev/null || cat "$work/rounds/$round.build")

Keep going until all $total_cases pass."
    round=$((round + 1))
done
echo "done" >> "$work/rounds/info"
