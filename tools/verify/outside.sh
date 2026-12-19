#!/bin/sh
set -eu

self=$(cd "$(dirname "$0")" && pwd)/$(basename "$0")

usage() {
    cat <<'USAGE'
usage: sh tools/verify/outside.sh stage <zontan repository> <destination>
       sh tools/verify/outside.sh run <zontan> <staged directory>

Code written outside Zontan's repository must keep passing under the compiler being verified.

stage exports each outside repository into <destination>/<name>:
  1. the libraries pinned in bench/shapes/lib-*/libs, each cloned once per revision into $ZONTAN_OUTSIDE_CACHE
     (default ~/.cache/zontan-native/outside);
  2. each line `<git checkout> <revision>` of $ZT_OUTSIDE_REPOS (default ~/.config/zontan/outside-repos), for
     repositories that exist on this machine only. The revision is resolved on every run, so `HEAD` follows the
     checkout. Without the file there is no such repository.

run takes every .zt file of every staged repository through `<zontan> check`, through `test --session` when the
file has a test block and through `build --session` when it has a main, $OUTSIDE_JOBS files at a time (default 4).
One failing step fails the run.
USAGE
}

export_revision() {
    repository=$1
    revision=$2
    name=$(basename "$repository" .git)
    checkout=""
    if [ -d "$repository" ]; then
        checkout=$repository
        revision=$(git -C "$checkout" rev-parse --verify --quiet "$revision^{commit}") || {
            echo "outside: $repository has no revision $2"
            return 1
        }
    fi
    exported=$cache/$name-$revision
    if [ ! -d "$exported" ]; then
        clone=$cache/clone.$$
        partial=$exported.partial.$$
        rm -rf "$clone" "$partial"
        if [ -z "$checkout" ]; then
            checkout=$clone
            git clone --quiet "$repository" "$clone" || { echo "outside: cannot clone $repository"; return 1; }
            git -C "$clone" rev-parse --verify --quiet "$revision^{commit}" > /dev/null || {
                echo "outside: $repository has no revision $revision"
                rm -rf "$clone"
                return 1
            }
        fi
        mkdir "$partial"
        git -C "$checkout" archive -o "$partial.tar" "$revision" || { echo "outside: cannot export $repository $revision"; rm -rf "$clone" "$partial" "$partial.tar"; return 1; }
        tar -xf "$partial.tar" -C "$partial" || { echo "outside: cannot extract $repository $revision"; rm -rf "$clone" "$partial" "$partial.tar"; return 1; }
        rm -f "$partial.tar"
        if [ -z "$(find "$partial" -name '*.zt' | head -1)" ]; then
            echo "outside: $repository $revision has no .zt file"
            rm -rf "$clone" "$partial"
            return 1
        fi
        [ -d "$exported" ] || mv "$partial" "$exported"
        rm -rf "$exported/$(basename "$partial")"
        rm -rf "$clone" "$partial"
    fi
    [ ! -e "$destination/$name" ] || { echo "outside: two repositories are named $name"; return 1; }
    cp -R "$exported" "$destination/$name"
}

pinned_and_local_repositories() {
    for libs in "$zontan_repository"/bench/shapes/lib-*/libs; do cut -d' ' -f2,3 "$libs"; done
    if [ -f "$local_repositories" ]; then grep -v '^[[:space:]]*\(#\|$\)' "$local_repositories" || true; fi
}

stage() {
    zontan_repository=$1
    destination=$2
    cache=${ZONTAN_OUTSIDE_CACHE:-$HOME/.cache/zontan-native/outside}
    local_repositories=${ZT_OUTSIDE_REPOS:-$HOME/.config/zontan/outside-repos}
    rm -rf "$destination"
    mkdir -p "$destination" "$cache"
    pinned_and_local_repositories | sort -u > "$destination.list"
    while read -r repository revision; do
        export_revision "$repository" "$revision" || { rm -f "$destination.list"; return 1; }
    done < "$destination.list"
    rm -f "$destination.list"
}

step() {
    label=$1
    shift
    if "$@" < /dev/null > "$job/log" 2>&1; then return 0; fi
    echo "FAIL outside $name/${file#./}: $label" >> "$job/out"
    head -20 "$job/log" | sed 's/^/  /' >> "$job/out"
    echo "$label" >> "$job/failed"
}

run_file() {
    zontan=$1
    job=$2
    repository=$(cat "$job/repository")
    file=$(cat "$job/file")
    name=$(basename "$repository")
    cd "$repository"
    step check "$zontan" check "$file"
    if grep -q '^test "' "$file"; then step test "$zontan" test --session "$file"; fi
    if grep -q '^fn main' "$file"; then step build "$zontan" build --session "$file" -o "$job/program"; fi
    touch "$job/finished"
}

add_file_jobs_of() {
    name=$(basename "$1")
    (cd "$1" && find . -name '*.zt' | sort) > "$scratch/files"
    if [ ! -s "$scratch/files" ]; then
        echo "FAIL outside $name: no .zt file"
        failed=$((failed + 1))
    fi
    while read -r file; do
        files=$((files + 1))
        job=$scratch/jobs/$(printf '%06d' "$files")
        mkdir "$job"
        (cd "$1" && pwd) > "$job/repository"
        echo "$file" > "$job/file"
    done < "$scratch/files"
}

collect_file_job() {
    if [ -s "$1/out" ]; then cat "$1/out"; fi
    if [ -s "$1/failed" ]; then failed=$((failed + $(wc -l < "$1/failed"))); fi
    [ -e "$1/finished" ] && return
    echo "FAIL outside $(basename "$(cat "$1/repository")")/$(sed 's|^\./||' "$1/file"): gave no result"
    failed=$((failed + 1))
}

run() {
    zontan=$1
    staged=$2
    scratch=$(mktemp -d)
    trap 'rm -rf "$scratch"' EXIT
    mkdir "$scratch/jobs"
    repositories=0
    files=0
    failed=0
    for repository in "$staged"/*/; do
        [ -d "$repository" ] || continue
        repositories=$((repositories + 1))
        add_file_jobs_of "$repository"
    done
    if [ "$files" -gt 0 ]; then
        ls "$scratch/jobs" | sed "s|^|$scratch/jobs/|" | xargs -P "${OUTSIDE_JOBS:-4}" -n 1 sh "$self" file "$zontan" || true
        for job in "$scratch/jobs"/*; do collect_file_job "$job"; done
    fi
    echo "outside: $repositories repositories, $files files, $failed failed steps"
    [ "$files" -gt 0 ] || { echo "outside: nothing staged in $staged"; return 1; }
    [ "$failed" = 0 ]
}

case ${1:-} in
    stage) [ $# = 3 ] || { usage; exit 2; }; stage "$2" "$3" ;;
    run) [ $# = 3 ] || { usage; exit 2; }; run "$2" "$3" ;;
    file) run_file "$2" "$3" ;;
    *) usage; exit 2 ;;
esac
