lock_root=${ZT_LOCK_ROOT:-$HOME/.cache/zontan-native/verify-locks}
held_locks=""

release_locks() {
    for lock in $held_locks; do rm -rf "$lock"; done
    held_locks=""
}

reclaim_stale_lock() {
    mkdir "$1.reclaim" 2>/dev/null || return 1
    if [ "$(cat "$1/pid" 2>/dev/null || true)" = "$2" ]; then rm -rf "$1"; fi
    rmdir "$1.reclaim"
}

take_lock() {
    if mkdir "$1" 2>/dev/null; then
        echo $$ > "$1/pid"
        held_locks="$held_locks $1"
        return 0
    fi
    owner=$(cat "$1/pid" 2>/dev/null || true)
    if [ -n "$owner" ] && ! kill -0 "$owner" 2>/dev/null; then
        reclaim_stale_lock "$1" "$owner" && take_lock "$1"
        return
    fi
    return 1
}

acquire_locks() {
    mkdir -p "$lock_root"
    announced=0
    while :; do
        all=1
        for name in "$@"; do
            take_lock "$lock_root/$name" || { all=0; break; }
        done
        [ "$all" = 1 ] && return 0
        release_locks
        if [ "$announced" = 0 ]; then
            echo "verify: waiting for $name (held by pid $(cat "$lock_root/$name/pid" 2>/dev/null || echo '?'))"
            announced=1
        fi
        sleep "${ZT_LOCK_POLL:-5}"
    done
}
