#!/bin/sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
work=${WORK:-$HOME/.cache/zontan-native/aead-bench}
mkdir -p "$work"
sh "$here/build.sh" "$work"
[ -f "$work/data" ] || head -c 17000000 /dev/urandom > "$work/data"

ZONTAN_CPUS=1
export ZONTAN_CPUS

for algorithm in aes chacha; do
    for sealer in zt go; do
        for opener in zt go; do
            "$work/aead_$sealer" $algorithm seal "$work/data" "$work/sealed"
            "$work/aead_$opener" $algorithm open "$work/sealed" "$work/plain"
            cmp "$work/data" "$work/plain"
            echo "check $algorithm sealed by $sealer opened by $opener: ok"
        done
    done
done

for algorithm in aes chacha; do
    for lang in zt go; do
        printf "%s " "$lang"
        "$work/aead_$lang" $algorithm bench "$work/data" | tr '\n' '|'
        echo
    done
done
