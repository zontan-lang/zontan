#!/bin/sh
set -u
usage="usage: run.sh <zontan> cpu|latency|agent|revoke|cpu-split|latency-split|sample"
zontan=${1:?$usage}
what=${2:?$usage}
here=$(cd "$(dirname "$0")" && pwd)
real=$here/../../../tests/desktop_real
bin=$HOME/.cache/zontan-native/desktop-bars
out=$bin/out
label=dev.zontan.desktop-bar
mkdir -p "$out"

[ -x "$bin/keys_zt" ] || (cd "$here" && "$zontan" build keys.zt -o "$bin/keys_zt") || exit 1
[ -x "$bin/keys_c" ] || clang -O2 "$here/keys.c" -framework ApplicationServices -o "$bin/keys_c" || exit 1
for program in observer typist; do
    [ -x "$bin/$program" ] || (cd "$real" && "$zontan" build $program.zt -o "$bin/$program") || exit 1
done

cpu_keys=10000

newer() {
    [ "$bin/$1" -nt "$here/$2" ]
}

build_profile_tools() {
    newer taskinfo taskinfo.c || clang -O2 "$here/taskinfo.c" -o "$bin/taskinfo" || exit 1
    newer handoff handoff.c || clang -O2 "$here/handoff.c" -framework ApplicationServices -framework AppKit -lobjc -o "$bin/handoff" || exit 1
    newer keys_stamp keys_stamp.zt || { (cd "$here" && "$zontan" build keys_stamp.zt -o "$bin/keys_stamp.new") &&
        mv "$bin/keys_stamp.new" "$bin/keys_stamp"; } || exit 1
}

under_test=
agent_loaded=
cleanup() {
    [ -n "$under_test" ] && kill "$under_test" 2>/dev/null && wait "$under_test" 2>/dev/null
    [ -n "$agent_loaded" ] && launchctl bootout "gui/$(id -u)/$label"
    under_test=
    agent_loaded=
}
trap cleanup EXIT
trap 'exit 130' INT TERM

wait_ready() {
    tries=0
    while [ $tries -lt 100 ]; do
        grep -q '^ready' "$1" 2>/dev/null && return 0
        tries=$((tries + 1))
        sleep 0.1
    done
    echo "no ready line: $(cat "$1" 2>/dev/null)"
    exit 1
}

start_under_test() {
    name=$1
    shift
    "$bin/$@" > "$out/$name.stdout" 2> "$out/$name.err" &
    under_test=$!
    wait_ready "$out/$name.err"
}

percentiles() {
    received=${2:-$out/$1.observer}
    tag=${3:-down}
    awk -v tag="$tag" 'FILENAME ~ /typist$/ { posted[++p] = $2; next }
         $1 == tag { got[++g] = $2 }
         END { if (p != g) { print "lost keys: " p " posted, " g " seen" > "/dev/stderr"; exit 1 }
               for (i = 1; i <= p; i++) printf "%d\n", got[i] - posted[i] }' "$out/$1.typist" "$received" |
        sort -n | awk -v run="$1" '{ v[NR] = $1 }
            END { if (NR) printf "%s: p50 %.0f us, p99 %.0f us, max %.0f us (%d keys)\n", run,
                  v[int(NR * 0.50)] / 1000, v[int(NR * 0.99)] / 1000, v[NR] / 1000, NR }'
}

usage_delta() {
    printf '%s\n%s\n' "$1" "$2" | awk -v keys=$cpu_keys '
        { for (i = 1; i < NF; i += 2) { if (NR == 1) was[$i] = $(i + 1); else now[$i] = $(i + 1) } }
        END { d["user_ns"]; for (k in now) d[k] = now[k] - was[k]
              printf "  cpu %.3f s (user %.3f, sys %.3f), per key: %.1f us, %.2f switches, %.2f mach + %.2f unix calls, %.0f instructions, P-core cycles %.0f%%, wakeups %.2f\n",
                  (d["user_ns"] + d["sys_ns"]) / 1e9, d["user_ns"] / 1e9, d["sys_ns"] / 1e9,
                  (d["user_ns"] + d["sys_ns"]) / keys / 1e3, d["csw"] / keys, d["mach_calls"] / keys,
                  d["unix_calls"] / keys, d["instructions"] / keys, d["cycles"] ? 100 * d["p_cycles"] / d["cycles"] : 0,
                  (d["interrupt_wakeups"] + d["idle_wakeups"]) / keys
              for (k in d) if (k ~ /^thread.*_user_ns$/) { t = k; sub(/_user_ns$/, "", t)
                  cpu = d[k] + d[t "_sys_ns"]; if (cpu > 1e7) printf "  %s: %.3f s (sys %.3f), %.0f instructions per key\n", t, cpu / 1e9, d[t "_sys_ns"] / 1e9, d[t "_instructions"] / keys }
              for (k in was) if (k ~ /^thread.*_user_ns$/ && !(k in now)) { t = k; sub(/_user_ns$/, "", t); printf "  %s: exited during the run\n", t } }'
}

cpu_run() {
    name=$1
    under_test=
    "$bin/observer" 1500 600000 > "$out/cpu.observer" 2> "$out/cpu.ready" &
    observer=$!
    wait_ready "$out/cpu.ready"
    start_under_test "$@"
    shift
    before=$("$bin/taskinfo" "$under_test")
    [ -z "${sampling:-}" ] || sample "$under_test" 20 -mayDie -file "$out/$name.sample" > /dev/null 2>&1 &
    "$bin/typist" 5 $(awk -v keys=$cpu_keys 'BEGIN { for (i = 0; i < keys; i++) print 0 }') > "$out/cpu.typist"
    after=$("$bin/taskinfo" "$under_test")
    wait $observer
    echo "$name: keys seen $(grep -c '^down' "$out/cpu.observer")"
    usage_delta "$before" "$after"
    cleanup
}

load_agent() {
    cat > "$out/$label.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>Label</key><string>$label</string>
<key>ProgramArguments</key><array><string>$bin/keys_zt</string></array>
<key>ProcessType</key><string>Interactive</string>
<key>RunAtLoad</key><true/>
<key>StandardErrorPath</key><string>$out/agent.err</string>
</dict></plist>
PLIST
    rm -f "$out/agent.err"
    launchctl bootstrap "gui/$(id -u)" "$out/$label.plist" || exit 1
    agent_loaded=1
    wait_ready "$out/agent.err"
}

latency_run() {
    "$bin/observer" 1500 600000 > "$out/$1.observer" 2> "$out/$1.ready" &
    observer=$!
    wait_ready "$out/$1.ready"
    [ -z "$2" ] || $2
    "$bin/typist" 10 $(awk 'BEGIN { for (i = 0; i < 2000; i++) print 0 }') > "$out/$1.typist"
    wait $observer
    percentiles "$1"
    cleanup
}

terminal_started() {
    start_under_test keys_zt keys_zt
}

c_started() {
    start_under_test keys_c keys_c
}

reads_started() {
    start_under_test reads handoff reads
}

handoff_started() {
    start_under_test handoff handoff handoff
}

spin_started() {
    start_under_test spin handoff spin 200
}

stamp_started() {
    start_under_test stamp keys_stamp 2000
}

latency_split() {
    latency_run "$1" "$2"
    [ "$1" = stamp ] && percentiles stamp "$out/stamp.stdout" got | sed 's/^stamp:/stamp, program got the key:/'
    case $1 in handoff|spin) sleep 0.3; cat "$out/$1.stdout" ;; esac
}

case $what in
    cpu)
        build_profile_tools
        cpu_run keys_zt keys_zt
        cpu_run keys_c keys_c
        ;;
    cpu-split)
        build_profile_tools
        cpu_run reads handoff reads
        cpu_run handoff handoff handoff
        cpu_run spin handoff spin 200
        cpu_run app handoff app
        cpu_run keys_zt keys_zt
        cpu_run keys_c keys_c
        ;;
    sample)
        build_profile_tools
        sampling=1
        cpu_run keys_zt keys_zt
        ;;
    latency-split)
        build_profile_tools
        latency_split without ""
        for program in c reads handoff spin terminal stamp; do
            latency_split $program ${program}_started
        done
        ;;
    latency)
        latency_run without ""
        latency_run terminal terminal_started
        ;;
    agent)
        load_agent
        cleanup
        latency_run without ""
        latency_run agent load_agent
        ;;
    revoke)
        echo "type anywhere, then turn Accessibility off for the application that runs this (120 s limit)"
        perl -e 'alarm 120; exec @ARGV' "$bin/keys_zt"
        echo "keys_zt exit $?"
        ;;
    *)
        echo "$usage"
        exit 2
        ;;
esac
