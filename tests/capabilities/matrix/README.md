# Verdict matrix of the file-scope walk

`sh build.sh <zontan> <dir> [--target linux-arm64]` builds one `matrix-<mode>` per line of `modes.txt` into `<dir>`
with the scripts and cases; `sh <dir>/run.sh <dir>` prints every verdict (host or container). Compare with
`expected/macos.txt` or `expected/linux-arm64.txt`; see `docs/notes/s7-runtime.md` §8.

A line of `modes.txt` is `name|cwd|flags|prefix[|ops[|skipped]]`: the operations default to all of `run.sh`'s list,
and `skipped` is an extended regular expression of whole cases left out (the mode `deep` may read `/`, so the cases
that show the host's `/` and `/etc` are left out there). `{down}` in the start directory is the chain `d/d/...` of
`chain.sh` (256 levels under `t/data`, deeper than the walk's climb limit, so the walk starts before a root), and
`{up}` in the flags and prefix climbs it back; `mktree.sh` builds the chain and the link `tabs` only for the mode
`deep`. The `linked` operation (mode `links`) runs `ln` to put links inside a granted directory made after the start,
where a constrained walk follows them.

`tests/golden.sh` runs it as the `matrix` job on `macos-arm64` and `linux-arm64` with the compiler under test (`--bless`
rewrites the host's expected file).
