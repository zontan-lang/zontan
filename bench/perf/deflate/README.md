# deflate bench

`go run deflate.go corpus <dir> <repo>` builds the corpus (docs/notes/deflate.md §4), `deflate_go pack` makes the
packed inputs, and `measure <files>` prints one TSV row per file and level (gzip, gunzip, raw deflate, inflate; best
of 5) for either program. Run Go and Zontan interleaved in one container under the Docker lock; the container and
macOS tables are in docs/notes/deflate.md §10.
