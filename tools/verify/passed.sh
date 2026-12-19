passed_root=${ZT_VERIFY_PASSED:-$HOME/.cache/zontan-native/verify-passed}

files_of_tree() {
    if [ -e .git ]; then git ls-files -z -co --exclude-standard; else find . -type f -print0; fi
}

tree_listing() {
    (cd "$1" && files_of_tree | xargs -0 shasum 2> /dev/null | sort)
}

tree_digest() {
    tree_listing "$1" | shasum | cut -d' ' -f1
}

pass_key() {
    echo "$1 $(tree_digest "$2") $(tree_digest "$3")"
}

pass_record() {
    echo "$passed_root/$(echo "$1" | shasum | cut -d' ' -f1)"
}

passed_on() {
    cat "$(pass_record "$1")" 2> /dev/null
}

remember_pass() {
    mkdir -p "$passed_root"
    date '+%Y-%m-%d %H:%M' > "$(pass_record "$1")"
}

remember_pass_of_untouched_trees() {
    key_at_start=$1
    shift
    [ "$(pass_key "$@")" = "$key_at_start" ] || return 1
    remember_pass "$key_at_start"
}
