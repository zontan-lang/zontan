#!/bin/sh
set -eu
export ZONTAN_SAFE_IR=strict
export PYTHONDONTWRITEBYTECODE=1

mode=docker
quick=0
force=0
while [ $# -gt 0 ]; do
    case $1 in
        --mac) mode=mac ;;
        --host) mode=host ;;
        --quick) quick=1 ;;
        --force) force=1 ;;
        *) break ;;
    esac
    shift
done
repo=${1:-$(cd "$(dirname "$0")/.." && pwd)}

default_seeds="1 2 3 4 5"
if [ "$mode" != docker ]; then default_seeds=""; fi
seeds=${ZT_FUZZ_SEEDS-$default_seeds}
fuzz_count=200
if [ "$quick" = 1 ]; then
    seeds=1
    fuzz_count=100
fi
if [ "$mode" = mac ]; then
    x=${ZT_ORACLE:-$HOME/.cache/zontan-native/oracle-mac}
    target=macos
elif [ "$mode" = host ]; then
    x=${ZT_ORACLE:-$HOME/.cache/zontan-native/oracle-host}
    target=""
else
    x=${ZT_ORACLE:-$HOME/.cache/zontan-native/oracle}
    target=linux
fi

jobs=${ZT_JOBS:-6}
case $jobs in ''|*[!0-9]*|0) echo "verify: ZT_JOBS must be a positive integer"; exit 2 ;; esac

lock_class=$mode
. "$(dirname "$0")/verify/lock.sh"
. "$(dirname "$0")/verify/passed.sh"
container=zt-verify-$$
scratch=$(mktemp -d)
clean_up() {
    docker rm -f "$container" > /dev/null 2>&1 || true
    release_locks
    rm -rf "$scratch"
}
trap clean_up EXIT
trap 'exit 130' INT TERM

outside_staged=${ZT_OUTSIDE_STAGED:-}
if [ -z "$outside_staged" ]; then
    outside_staged=$scratch/outside
    sh "$repo/tools/verify/outside.sh" stage "$repo" "$outside_staged" || { echo "verify: FAILED"; exit 1; }
fi
checkout=copy
if git -C "$repo" ls-files --error-unmatch tools/verify.sh > /dev/null 2>&1; then checkout=git; fi
run_kind="$mode $checkout quick=$quick seeds=$seeds count=$fuzz_count"
this_run=$(pass_key "$run_kind" "$repo" "$outside_staged")
if [ "$force" = 0 ] && passed_at=$(passed_on "$this_run"); then
    echo "verify: ok (this tree passed the same verify on $passed_at and was not run again; --force runs it)"
    exit 0
fi
tree_listing "$repo" > "$scratch/tree-at-start"
acquire_locks "$lock_class" "oracle-$(echo "$x" | shasum | cut -c1-12)"

phase_start=$(date +%s)
phase() {
    now=$(date +%s)
    echo "phase $1: $((now - phase_start)) s"
    phase_start=$now
}

source_key() {
    (cd "$repo" && find compiler lib bootstrap -type f | sort | xargs cat | shasum | cut -d' ' -f1)
}

key="$mode $(source_key)"
if [ "$force" = 0 ] && [ -x "$x/stage2" ] && [ "$(cat "$x/stage2.key" 2>/dev/null)" = "$key" ]; then
    echo "bootstrap: skipped (compiler/ lib/ unchanged since last good stage2)"
else
    rm -f "$x/stage2.key"
    bootstrapped=1
    bootstrap_log=$(ZONTAN_BOOTSTRAP_DIR=$x nice -n 10 sh "$repo/bootstrap/bootstrap.sh" ${target:+--target $target} 2>&1) || bootstrapped=0
    if [ "$bootstrapped" = 0 ]; then
        echo "$bootstrap_log"
        if [ -f "$x/stage3" ] && ! cmp -s "$x/stage2" "$x/stage3"; then echo "verify: fixed point lost (stage2 != stage3)"; else echo "verify: bootstrap failed (log above)"; fi
        exit 1
    fi
    echo "$bootstrap_log" | grep -E 'stage2 == stage3|seed|error|differ' || true
    echo "$key" > "$x/stage2.key"
fi
phase bootstrap

chain_replay_needed() {
    points="$repo/bootstrap/chain/points.txt"
    [ -f "$points" ] || return 1
    [ "$(shasum -a 256 < "$repo/bootstrap/zontan-linux-arm64" | cut -d' ' -f1)" = "$(tail -n 1 "$points" | cut -d' ' -f3)" ] || return 0
    base=$(git -C "$repo" merge-base main HEAD 2>/dev/null || echo HEAD)
    ! git -C "$repo" diff --quiet "$base" -- bootstrap/chain.sh bootstrap/chain
}

if [ "$mode" = docker ] && chain_replay_needed; then
    ZONTAN_CHAIN_DIR=$x-chain nice -n 10 sh "$repo/bootstrap/chain.sh" || { echo "verify: seed chain FAILED"; exit 1; }
    phase chain
fi

verify_skips=""
if [ "$checkout" = git ]; then
    sh "$repo/tools/third_party_check.sh" "$repo" || { echo "verify: FAILED"; exit 1; }
else
    echo "verify: not a git checkout, third-party check skipped"
    verify_skips=" (third-party check skipped)"
fi

mkdir -p "$x/repo" "$x/gold/bench" "$x/gold/lib"
rm -rf "$x/repo/tools" "$x/gold/tests" "$x/gold/tools" "$x/gold/compiler" "$x/gold/lib" "$x/gold/bench/perf" "$x/gold/bench/tasks"
cp -R "$repo/tools" "$x/repo/"
cp -R "$repo/tests" "$repo/tools" "$repo/compiler" "$repo/SPEC.md" "$x/gold/"
cp -R "$repo/bench/perf" "$repo/bench/tasks" "$x/gold/bench/"
cp -R "$repo/lib" "$x/gold/"
rm -rf "$x/outside" && cp -R "$outside_staged" "$x/outside"
rm -rf "$x/gold/.vectors"
if [ -f "$repo/tests/tls/vectors.sha256" ]; then
    vectors_cache=${ZONTAN_VECTORS_CACHE:-$HOME/.cache/zontan-native/vectors}
    if ! ZONTAN_VECTORS_CACHE=$vectors_cache python3 "$repo/tools/tls_vectors.py" --check > /dev/null 2>&1; then
        ZONTAN_VECTORS_CACHE=$vectors_cache python3 "$repo/tools/tls_vectors.py"
        ZONTAN_VECTORS_CACHE=$vectors_cache python3 "$repo/tools/tls_vectors.py" --limbo
    fi
    ZONTAN_VECTORS_CACHE=$vectors_cache python3 "$repo/tools/tls_vectors.py" --check || { echo "verify: FAILED"; exit 1; }
    cp -R "$vectors_cache" "$x/gold/.vectors"
fi
if [ -f "$repo/tools/mathgen.py" ]; then
    nice -n 10 python3 "$repo/tools/mathgen.py" --check || { echo "verify: FAILED"; exit 1; }
    nice -n 10 python3 "$repo/tools/test_mathgen.py" || { echo "verify: FAILED"; exit 1; }
fi
if [ -f "$repo/tools/math_accuracy.py" ]; then
    math_log=$(nice -n 10 python3 "$repo/tools/math_accuracy.py" --count 1000 2>&1) || { echo "$math_log" | grep -E '^(FAIL|math_accuracy)'; echo "verify: FAILED"; exit 1; }
    echo "$math_log" | tail -1
fi

rm -f "$x/tls-fixture"
if [ -f "$repo/tests/tls/fixture/build.sh" ]; then
    case $mode in
        docker) fixture_platform="linux arm64" ;;
        *) fixture_platform="$(uname -s | tr 'A-Z' 'a-z') $(uname -m | sed 's/aarch64/arm64/; s/x86_64/amd64/')" ;;
    esac
    if fixture=$(sh "$repo/tests/tls/fixture/build.sh" $fixture_platform); then
        cp "$fixture" "$x/tls-fixture"
    elif [ "$mode" = host ]; then
        echo "verify: tls fixture build failed, interop skipped"
        verify_skips="$verify_skips (tls interop skipped)"
    else
        echo "verify: tls fixture build failed"; exit 1
    fi
fi

oracle_env=""
if [ -n "${ZT_FUZZ_ORACLE:-}" ]; then oracle_env="$ZT_FUZZ_ORACLE"; fi

checks='
rm -f $W/failed $W/native.full $W/noopt.full $W/wasm.full $W/wasm-engine-ready
cat > $W/noopt <<EOF
#!/bin/sh
if [ "\$1" = run ] || [ "\$1" = test ]; then c=\$1; shift; exec $W/stage2 \$c --no-opt "\$@"; fi
exec $W/stage2 "\$@"
EOF
chmod +x $W/noopt
rm -rf $W/failures $W/fuzz-out $W/fuzz-elapsed && mkdir $W/fuzz-out
(
    t_fuzz=$(date +%s)
    seed_count=$(echo $SEEDS | wc -w)
    [ $seed_count -ge 1 ] || seed_count=1
    case_jobs=$(( GJOBS / seed_count ))
    [ $case_jobs -ge 1 ] || case_jobs=1
    for s in $SEEDS; do echo $s; done | xargs -r -P $GJOBS -n 1 sh -c "ZONTAN_FUZZ_JOBS=$case_jobs ZONTAN=$W/stage2 ZONTAN_FUZZ_ORACLE=$ORACLE nice -n 5 sh $W/repo/tools/fuzz.sh \$1 $COUNT $W/failures > $W/fuzz-out/\$1 2>&1 || touch $W/failed" sh
    echo $(( $(date +%s) - t_fuzz )) > $W/fuzz-elapsed
) &
(
    t_outside=$(date +%s)
    OUTSIDE_JOBS=$GJOBS sh $W/repo/tools/verify/outside.sh run $W/stage2 $W/outside > $W/outside.out 2>&1 || touch $W/failed
    echo "phase outside (overlapped with golden): $(( $(date +%s) - t_outside )) s" >> $W/outside.out
) &
outside_pid=$!
prepare_wasm_engine() {
    if [ ! -f $W/seed.wasm ]; then
        echo "wasm golden: $W/seed.wasm missing (rerun with --force)"
        return 1
    fi
    t_engine=$(date +%s)
    if ! $W/stage2 build $W/seed.wasm -o $W/seed-native > $W/seed-native.log 2>&1; then
        echo "wasm golden: translating seed.wasm failed"
        cat $W/seed-native.log
        return 1
    fi
    echo "wasm seed translated: $(( $(date +%s) - t_engine )) s"
    touch $W/wasm-engine-ready
    t_engine=$(date +%s)
    if (cd $W && ZONTAN_ENGINE=$W/stage2 ./seed-native build compiler/zontan.zt --target wasm -o seed-fixed.wasm > seed-fixed.log 2>&1) && cmp -s $W/seed.wasm $W/seed-fixed.wasm; then
        echo "wasm fixed point: seed-native == stage2 ($(( $(date +%s) - t_engine )) s)"
    else
        echo "wasm fixed point: LOST"
        cat $W/seed-fixed.log
        return 1
    fi
}
if [ "$WASM" = 1 ]; then
    { prepare_wasm_engine > $W/wasm-engine.out || touch $W/failed; } &
    engine_pid=$!
fi
cd $W/gold
if [ -d $W/gold/.vectors ]; then export ZONTAN_VECTORS_CACHE=$W/gold/.vectors; fi
t=$(date +%s)
golden() {
    label=$1
    shift
    env "$@" GOLDEN_JOBS=$GJOBS sh tests/golden.sh > $W/$label.full 2>&1 || touch $W/failed
    echo "$label golden: $(tail -1 $W/$label.full)"
}
tls_env=""
if [ -x $W/tls-fixture ]; then tls_env=ZONTAN_TLS_FIXTURE=$W/tls-fixture; fi
golden native ZONTAN=$W/stage2 $tls_env ${WEB_ENV:-}
if [ "$QUICK" = 0 ]; then golden noopt ZONTAN=$W/noopt GOLDEN_GUARD_HEAP=0 $tls_env; fi
if [ "$WASM" = 1 ]; then
    wait $engine_pid
    cat $W/wasm-engine.out
    if [ -e $W/wasm-engine-ready ]; then
        t_engine=$(date +%s)
        golden wasm ZONTAN=$W/seed-native ZONTAN_ENGINE=$W/stage2
        echo "phase wasm golden: $(( $(date +%s) - t_engine )) s"
    fi
fi
cat $W/native.full $W/noopt.full $W/wasm.full 2>/dev/null | awk "/^FAIL/ { shown = 1; print; next } shown && /^  / { print; next } { shown = 0 }"
echo "phase golden: $(( $(date +%s) - t )) s"
wait $outside_pid
cat $W/outside.out
cd $W
t=$(date +%s)
wait
for s in $SEEDS; do if [ -s $W/fuzz-out/$s ]; then echo "fuzz $s: $(tail -1 $W/fuzz-out/$s)"; else echo "fuzz $s: did not run"; touch $W/failed; fi; done
echo "phase fuzz (overlapped with golden): $(cat $W/fuzz-elapsed) s, waited $(( $(date +%s) - t )) s after golden"
'

gjobs=$jobs
wasm=0
if [ "$mode" != docker ] && [ "$quick" = 0 ]; then wasm=1; fi

if [ "$mode" = mac ]; then
    W=$x SEEDS=$seeds COUNT=$fuzz_count QUICK=$quick GJOBS=$gjobs ORACLE=$oracle_env WASM=$wasm WEB_ENV=ZONTAN_WEB_BROWSER=1 nice -n 10 sh -c "$checks"
elif [ "$mode" = host ]; then
    W=$x SEEDS=$seeds COUNT=$fuzz_count QUICK=$quick GJOBS=$gjobs ORACLE=$oracle_env WASM=$wasm nice -n 10 sh -c "$checks"
else
    platform=linux/arm64
    docker_wasm=0
    if [ "$mode" = docker ] && [ "$quick" = 0 ]; then docker_wasm=1; fi
    docker run --rm --name "$container" --platform $platform -v "$x:/w" -e W=/w -e SEEDS="$seeds" -e COUNT=$fuzz_count -e QUICK=$quick -e GJOBS=$gjobs -e ORACLE="$oracle_env" -e WASM=$docker_wasm alpine nice -n 10 sh -c "$checks"
fi
phase checks
if [ "$mode" = mac ]; then
    if sh "$repo/tests/desktop_real/run.sh" "$x/stage2" > "$x/desktop_real.log" 2>&1; then
        grep -E '^(PASS|SKIP|NOTE)' "$x/desktop_real.log" || true
    else
        cat "$x/desktop_real.log"
        touch "$x/failed"
    fi
    phase desktop_real
    if sh "$repo/tests/smc_real/run.sh" "$x/stage2" > "$x/smc_real.log" 2>&1; then
        grep -E '^(PASS|SKIP)' "$x/smc_real.log" || true
    else
        cat "$x/smc_real.log"
        touch "$x/failed"
    fi
    phase smc_real
fi
if [ -e "$x/failed" ]; then echo "verify: FAILED"; exit 1; fi
if [ ! -s "$x/native.full" ]; then echo "verify: FAILED (checks left no golden log; was $x replaced by another run? set ZT_ORACLE to a private dir)"; exit 1; fi
if ! remember_pass_of_untouched_trees "$this_run" "$run_kind" "$repo" "$outside_staged"; then
    echo "verify: this pass is not remembered, the tree changed during the run:"
    tree_listing "$repo" | diff "$scratch/tree-at-start" - | grep '^[<>]' | head -5
fi
echo "verify: ok$verify_skips"
