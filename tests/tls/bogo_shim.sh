#!/bin/sh
set -u
case " $* " in
    *" -is-handshaker-supported "*) echo No; exit 0 ;;
esac
out=$(ZONTAN_BOGO_FLAGS=$(printf '%s\n' "$@") "$ZONTAN_BOGO_IMAGE" 2>&1)
code=$?
case $out in
    *"bogo: unimplemented"*) echo "$out" >&2; exit 89 ;;
esac
[ "$code" = 0 ] || { echo "$out" >&2; echo "flags: $*" >&2; exit 1; }
