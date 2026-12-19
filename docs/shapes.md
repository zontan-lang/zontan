# Program shapes: a meter for "general-purpose"

`SPEC.md` calls Zontan general-purpose, and [direction](direction.md) §6.1 says its users are agents writing whole
programs from the standard library: tools, data processing, network clients and servers, jobs and services. Goals
1-4 each have a measuring program; this claim had only the capability checklist of [goal 2](goals.md#capability-checklist),
with no order and no trigger for its missing rows. This document is the meter: 44 program shapes agents are commonly
asked to write, each tagged by what std does for it today, with a probe that proves the tag. The number and the
ordered gap list are in [goals](goals.md#general-purpose-coverage). Written 2026-11-28 at main 2974cce.

## 1. Decisions

Each design point was decided for agents (the user delegated them); the reason follows the pick.

1. **Where the shapes come from.** Five families of work, named in §2, each a kind of task agents are given and
   graded on. A shape is one line in this document's own words; nothing is copied from any benchmark or list, and the
   family letters of a row are this author's reading from general knowledge (2026-11), not counts. Why: a list drawn
   from one place mirrors that place's taste; five unrelated families make a shape that appears in many of them a
   shape agents really get.
2. **Weight = the number of families a shape is a core task kind of, capped at 3.** Why: frequency data that could be
   cited without copying does not exist; breadth across unrelated families is the proxy, and three levels are as fine
   as that reading is. The meter checks the rule (a row whose weight is not `min(3, letters)` fails), and prints the
   unweighted numbers beside the weighted ones so the effect of the weights is visible.
3. **Tags: `std`, `process`, `lib`, `gap`.** `std`: written from std alone. `process`: the shape's job is to run other
   programs (`std.process`, which breaks `FROM scratch`), reported apart. `lib`: written from a library published in a
   repository of its own under `zontan-lang` and copied into the program by [subdir-import](notes/subdir-import.md);
   reported apart and never in the `std` number (2026-12-04, gate 2 of direction §9). A library that std also covers
   (csv) tags no row `lib`; its probe sits in the proofs of the std row. `gap`: the program needs a piece that a Go
   program would get from an import (Go std or a common module) and Zontan's std does not have, unless the program
   can replace it in about 20 lines with the same behavior. Why Go: every bar in [goals](goals.md) is against Go, and
   Zontan has no package ecosystem, so whatever a Go agent imports, std must carry or the agent must write.
4. **"Without it" says how far a gap is from writable.** `own ~N`: the program can carry the piece in about N lines
   (measured where a repo program has it, else estimated), so an agent writes it in one task at a cost in tokens and
   bugs; `beyond`: more than an agent writes correctly in one task (an engine, a codec, a protocol client,
   cryptography by hand); `none`: no program can, the operating-system capability is not reachable from std and there
   is no FFI. Why: the approved tag "cannot be written" hides the difference between a CSV parser an agent writes
   (eval 007 does, 75 lines) and signals, which nobody can; the order of std work needs both.
5. **A tag is proven, not argued.** A covered row names its proof: a probe under `bench/shapes/` (a program, its
   arguments, standard input and expected output, run by the meter), or an eval task, a `zontan doc` program or the
   compiler, which golden or the eval harness already runs. A covered row without a proof counts as uncovered. A `lib`
   row names a probe in a directory starting with `lib-` that has a `libs` file, one line `<directory> <repository>
   <revision>` per library: the meter clones the repository, checks out the revision, copies the directory next to
   the probe's `main.zt` and runs it, so the probe fails when the library, its pinned revision or subdir-import
   breaks. `tools/verify.sh` also takes the pinned revisions through `check`, `test` and `build` (`tools/verify/outside.sh`). A gap row names its missing std items in order. Why: a probe turns a claim into a test that fails when std regresses;
   gap rows need no probe until their item lands, and the stage that adds an item writes the probes of the shapes it
   closes and re-tags them (part of that stage's definition of done).
6. **The number.** Weighted coverage = covered weight / total weight, given three ways: `std` (the headline),
   `std` + `process`, and writable at all (`std`, `process`, `lib` and `own` gaps). The meter also prints `lib` (the
   rows tagged `lib`) and `std` + `process` + `lib`, apart, and the library probes it ran. Why: the first is what agents
   get from std, the second adds the one shape that must run other programs, the third separates std breadth (step 4
   of the focus order) from operating-system capabilities; a library is a separate repository an agent must be told
   about, so it never raises the `std` headline.
7. **Gap items are std stages**, each what one session builds (`stat and rename` is one item, not two), ordered by the
   weight of the shapes they close alone, then by the total weight of the shapes that need them, then by estimated
   cost, smallest first. Why: a stage that closes shapes by itself pays off at once; one that is only part of what a
   shape misses (`url` was one, for S23 and S28) pays off with its partner, so it is scheduled with that partner.
8. **No new eval task now.** Probes prove the language can; the eval proves agents do. Each step-4 stage adds one
   eval task for the heaviest shape it closes. Binary formats stay probe-proven (S14) until `deflate` lands, whose
   archive task covers them; programs of several thousand lines are proven by the compiler (S39), and the agent side
   is eval 018 (a multi-module project), since a one-task eval of a 3,000-line program costs more than it measures.
9. **Scope is direction §6.1.** Shapes outside it (native GUI, mobile, kernels, programs that must call C libraries
   or GPUs) are not listed, so the number reads against what Zontan is for, not against everything. Each of those
   exclusions has its reason and reopening trigger in direction §6.1 (rewrite scope, 2026-12-01).

## 2. Families

| Letter | Family |
|---|---|
| A | Function and algorithm benchmarks: a function or a stdin-to-stdout program graded by tests (HumanEval and MBPP style sets, competitive programming, exercise sets) |
| L | Library-call benchmarks: tasks graded on using a language's standard and popular libraries (files, text, time, data formats, network, crypto, images, plots) |
| T | Terminal and operations benchmarks: an agent in a shell sets things up, munges files, builds, serves, converts and repairs (Terminal-Bench style) |
| R | Repository benchmarks: fixing or extending real projects (SWE-bench style: web frameworks, command-line tools, parsers, data and test tools) |
| S | Everyday requests to coding assistants: scripts and small services (glue between APIs, reports, scheduled jobs, folder clean-up, dev tools) |

## 3. Catalog

The meter reads this table; keep one row per line and the column order. `Missing` lists gap items separated by `;`.
`Proof` lists proofs separated by `, `: `bench/shapes/<dir>` (run by the meter), `eval NNN`, `doc <topic>`, or a path.

| Id | Shape | Families | Weight | Tag | Missing | Without it | Proof |
|---|---|---|---|---|---|---|---|
| S01 | Search a directory tree for a literal string and print `path:line: text` | L T S | 3 | std | - | - | bench/shapes/s01-tree-search |
| S02 | Filter or rewrite lines by a regular expression given at run time (grep -E, sed -E) | L T S | 3 | std | - | - | eval 037, bench/shapes/s02-regex-grep |
| S03 | Count, sort, dedupe or cut the fields of standard input lines (sort, uniq -c, cut) | A T S | 3 | std | - | - | bench/shapes/s03-line-filter |
| S04 | Copy a directory tree into a backup folder and verify the copy | T S | 2 | std | - | - | bench/shapes/s04-tree-copy |
| S05 | Act on files by size or age: delete old files, rotate logs, copy only what changed | L T S | 3 | std | - | - | bench/shapes/s05-rotate-sync |
| S06 | Move or rename many files by a pattern (sort a folder by extension, bulk rename) | L T S | 3 | std | - | - | bench/shapes/s06-sort-by-extension, eval 031 |
| S07 | Read a `key = value` or INI config with defaults | L S | 2 | std | - | - | eval 005 |
| S08 | Read a TOML file (config, manifests) | R S | 2 | lib | - | - | bench/shapes/lib-toml |
| S09 | Render a text, Markdown or HTML report from records (tables, totals, escaping) | L R S | 3 | std | - | - | eval 019, eval 027, bench/shapes/s09-html-report |
| S10 | Read CSV with quoted fields, group and total, write CSV back | L T S | 3 | std | - | - | eval 034, doc std.csv, bench/shapes/lib-csv |
| S11 | Read JSON, select, validate and reshape records, write JSON | L T R S | 3 | std | - | - | bench/shapes/s11-json |
| S12 | Parse logs or numbers and print grouped statistics and percentiles | L T S | 3 | std | - | - | eval 020, doc stdin |
| S13 | Parse timestamps, bucket by hour or day, compute durations, print RFC 3339 | L T S | 3 | std | - | - | bench/shapes/s13-timestamps |
| S14 | Read and write a binary file format (fixed header, big- and little-endian fields) | L T | 2 | std | - | - | bench/shapes/s14-binary |
| S15 | Compress or decompress `.gz` files and gzip streams | L T S | 3 | std | - | - | eval 035, doc std.compress |
| S16 | Hash files, write and verify a manifest, sign it with HMAC | L T | 2 | std | - | - | eval 025 |
| S17 | Encrypt or decrypt data with a key or password (AES-GCM, ChaCha20-Poly1305) | L S | 2 | std | - | - | eval 038, doc std.crypto |
| S18 | Read or write XML (feeds, sitemaps, config) | L S | 2 | gap | xml | own ~150 | - |
| S19 | Solve an algorithmic or numeric problem from standard input (graphs, search, dynamic programming, simulation) | A T S | 3 | std | - | - | eval 008, eval 023 |
| S20 | Parse and run or translate a small language (calculator, interpreter, assembler, Markdown to HTML) | A R | 2 | std | - | - | eval 012, eval 015, eval 028, bench/rewrite/commonmark |
| S21 | Apply business rules to records (ledger, inventory, rejected commands with reasons) | A R S | 3 | std | - | - | eval 004, eval 009 |
| S22 | Call an HTTP JSON API with headers, retries and pagination, over HTTPS | L R S | 3 | std | - | - | eval 021, eval 026 |
| S23 | Fetch web pages and follow their links (relative URLs, redirects, HTML) | L S | 2 | gap | html | own ~100 | - |
| S24 | Query a database server or a key-value store over the network (PostgreSQL, Redis) and act on the rows | L R S | 3 | lib | - | - | eval 036, bench/shapes/lib-postgres |
| S25 | Send an email notification over SMTP | L S | 2 | std | - | - | tests/tls/starttls.zt |
| S26 | Poll endpoints on an interval, time them, log lines with timestamps, alert on failure | T S | 2 | std | - | - | doc std.time |
| S27 | Serve an HTTP JSON API with routing, query parameters and shared state | L T R S | 3 | std | - | - | eval 022, eval 030, doc http-server |
| S28 | Serve the files of a directory with content types and path-traversal safety | T S | 2 | std | - | - | bench/shapes/s28-static-files, eval 045 |
| S29 | A line-protocol TCP service with many clients (chat, pub/sub) | L R | 2 | std | - | - | eval 029, doc chat-hub |
| S30 | Run many jobs or downloads in parallel with a limit, results in input order | L S | 2 | std | - | - | eval 023, eval 030, doc parallel |
| S31 | Run a job on a schedule (every N minutes, at a time of day) and log with timestamps | T S | 2 | gap | time zones | own ~40 | - |
| S32 | A long-running service that stops cleanly on SIGTERM or Ctrl-C and reloads on SIGHUP | R T | 2 | std | - | - | bench/shapes/s32-service, eval 041, doc signals |
| S33 | Serve HTTPS (TLS on the server side) | R T | 2 | gap | tls server | beyond | - |
| S34 | A UDP or unix-socket client or service (DNS query, syslog, StatsD, local IPC) | T | 1 | std | - | - | bench/shapes/s34-datagram |
| S35 | A browser page (forms, lists, server requests) served by its own native server | R S | 2 | std | - | - | doc web-page |
| S36 | Run other programs (git, compilers, test runners) and summarize their output | T R S | 3 | process | - | - | eval 024 |
| S37 | A command-line tool with subcommands and flags (`--name=value`, `-v`, `--help`, usage errors) | L R S | 3 | std | - | - | eval 032, tests/flags_oracle |
| S38 | A full-screen terminal program that reads single key presses | S | 1 | std | - | - | bench/shapes/s38-keys, tests/terminal |
| S39 | A program of several thousand lines over many modules (compiler, code generator) | R | 1 | std | - | - | compiler |
| S40 | Start long-running programs, read their output while they run, restart them on exit | T | 1 | process | - | - | bench/shapes/s40-supervisor |
| S41 | Resize, convert or draw images (thumbnails, PNG charts) | L S | 2 | gap | deflate; image codecs | beyond | - |
| S42 | List, extract or create `.zip` and `.tar` archives (`.tar.gz` included) | L T S | 3 | std | - | - | eval 042, bench/shapes/s42-archives, doc std.archive |
| S43 | Read or query a SQLite database file | L T S | 3 | gap | sqlite | beyond | - |
| S44 | Download files over HTTP or HTTPS (images, archives, any binary body) and save or hash them | L T S | 3 | std | - | - | bench/shapes/s44-download |
| S45 | Read a YAML file (config, manifests) | R S | 2 | gap | yaml | own ~150 | - |
| S46 | A utility that reads or sets a hardware control of the machine (charge limit, sensors) | S | 1 | std | - | - | doc std.smc |

Notes on rows whose tag is not obvious:

- S04: `read_bytes` and `write_bytes` copy the content; file modes and times are not kept (that is S05's `stat`).
- S06: without `rename` a move is copy and remove, which is not atomic, doubles the I/O and loses modes.
- S09: eval 019 and 027 print text reports; the probe renders the same records as an HTML table and a Markdown table
  with their escaping.
- S08, S45: until 2026-12-04 one row, "YAML or TOML", missing `yaml toml`. The toml library
  ([pilot-library](notes/pilot-library.md) §8-14, passes toml-test 1.0 679/679 and a `tomllib` oracle) covers the TOML
  half as a library, so the row split: S08 is `lib`, S45 keeps `yaml`. The split adds weight 2 to the total, so the
  `std` headline moved from 80.0% (84/105) to 78.5% (84/107) with no std change.
- S24: `lib` since 2026-12-05: `std.postgres` left std for [zontan-postgres](https://github.com/zontan-lang/zontan-postgres) ([std-boundary](notes/std-boundary.md) §4.3), so the
  `std` headline moved from 78.5% to 75.7% (81/107). `lib-postgres` answers the library from a listener of its own.
- S10: `lib-csv` proves the csv library of the pilot too; the row stays `std` because `std.csv` covers it.
- S10: `std.csv` ([csv](csv.md)); before it the program carried the CSV parser of the eval 007 reference (about 75 lines).
- S11: `Json` objects are `Map[Str, Json]` ordered by key; a fixed field order (a report, a manifest) is a list of keys given to `json_text_ordered`, `json_pretty_ordered` or `ordered_keys` ([json](json.md) "Field order", 2026-11-29). The probe writes its report in the order `paid`, `skipped`, `invalid`; bench/perf/resources.zt walks its tables with `ordered_keys`.
- S17: `std.crypto` ([aead](notes/aead.md), done 2026-11-29) seals and opens with AES-GCM and ChaCha20-Poly1305; a password
  is `pbkdf2_sha256` into a key. Before it a program could not import `std.tls_cipher` (E0204) and writing the ciphers by
  hand was `beyond` because hand-written cryptography is unsafe, not because it is long.
- S22, S27: percent-decoding of a query takes a program about 15 lines; under the 20-line rule.
- S23: `html` means pulling links out of pages; Go's std has no HTML parser, a Go agent imports one.
- S15, S42: `std.compress` ([deflate](notes/deflate.md), done 2026-11-29) gives `.gz` alone. A `.zip` (local headers, central directory, CRC-32) or `.tar` (512-byte
  records, octal fields, checksum) container is more than 20 lines on top of it, so archives are their own row and
  item; until 2026-11-28 both were one row that `deflate` would have closed.
- S24, S43: a wire-protocol client (PostgreSQL, Redis) is possible without FFI and is the item `database`, done by the library. A SQLite
  file needs the file format and a query engine in Zontan, since the C library cannot be called
  ([direction](direction.md) §6.1): the item `sqlite` has no stage planned, and S43 stays open until one is decided.
  Until 2026-11-28 both were one row that a wire client would have closed.
- S25: SMTP with implicit TLS (port 465) works over `connect_tls` with about 40 lines of protocol; port 587 starts TLS
  on the open connection with `start_tls` (`tests/tls/starttls.zt`, an SMTP listener in the fixture).
- S31: UTC schedules work with `std.time` (`utc`, `to_nanos`); "at 02:00 local time" needs the host's time zone, so the row stays a gap for `time zones`.
- S28: a binary body is sent with `write` (the head) and `write_bytes` (the file), about 3 lines, so `http bytes` is
  not among its missing items. Covered since `std.path` and `std.url` (2026-12-17): `join_under` and `decode_component`
  answer `/../secret` and its encoded forms with 404, probe `bench/shapes/s28-static-files`.
- S46: on Apple silicon Macs through the SMC keys of `std.smc` (2026-12-18); other machines' controls (Linux
  `sysfs` files) are files, reached with `std.fs`. Its proof is the doc's example, a real read of the charge band.
- S44: covered since `http bytes` (2026-11-29): `http_get_bytes` returns any body as `Bytes`, probe
  `bench/shapes/s44-download`, eval task 033. Before it, `http_get` answered a body that is not UTF-8 (a PNG) with
  `BadResponse`.

## 4. Running the meter

From the repository root:

```
bin/zontan run bench/shapes/meter.zt bin/zontan
```

It checks every row (weight rule, tag and column values, proof paths), runs each `bench/shapes` probe in a fresh
copy of its directory (`args`, one argument per line; `stdin`; `expected` standard output; exit 0), and prints the
numbers, the ordered gap items and the targets of [goals](goals.md#general-purpose-coverage). It exits 1 when a row
is malformed or a probe fails; a missed target does not fail it. `zontan test bench/shapes/meter.zt` runs its own
tests. It is itself shape S36, written in Zontan.

When std gains a gap item: write the probe of every shape the item closes, change their tags to `std` and their
`Missing` to `-`, run the meter, and copy its numbers into goals.md.

## 5. Scope of the top gap items

Order and weights are in [goals](goals.md#general-purpose-coverage). Each paragraph is a starting point for the
stage's design session, not the design: std API is public API ([direction](direction.md) §6.4), so each gets its own.

**`stat and rename` (weight 6: S05, S06).** Done 2026-11-28 ([fs_env](fs_env.md) has the design); the rest of this paragraph is the scope it started
from. `std.fs` gains `stat(path) -> Result[FileInfo, FsError]` (`size`,
`modified_nanos`, `is_dir`, `is_file`, `mode`) and `rename(from, to)`, plus `set_mode(path, mode)` if the design
finds tar or copy needing it. Linux `statx`/`renameat`, macOS `stat`/`rename`; file scopes of the run policy
([capabilities](capabilities.md)) must cover both paths of a rename. Bar: within 1.0x Go's `os.Stat` and `os.Rename`
(system-call bound; met, 0.97x and 0.83x on Linux). Oracle: the host's `stat` command and Python's `os.stat` on files the test creates; rename
across directories, onto an existing file, and across file systems (an error, as in Go).

**`time format` (weight 7: S13, S26, S31).** Civil time in UTC: a timestamp in nanoseconds (what `now_nanos`
returns) to and from RFC 3339 text, and to and from its fields (year, month, day, hour, minute, second, nanosecond,
weekday). Names a model guesses first: `format_rfc3339(nanos)`, `parse_rfc3339(text) -> Result[Int, Str]`, a
`DateTime` struct with `utc(nanos)` and back; durations stay `Int` nanoseconds. Offsets are parsed (`+07:00`) and
turned into UTC; local time zones are a later item (S31). Bar: format and parse within 1.0x Go's `time.Format` and
`time.Parse` with `time.RFC3339Nano` (met on Linux arm64: format 0.81x, parse 0.76x, `utc` 0.44x). Oracle: Go's
`time` over every day of the Int nanosecond range (1677-2262; 1600-2400 does not fit in Int nanoseconds), each with a
varying fraction and its last nanosecond, offset text made by Go, and RFC 3339's own examples
(`tests/time_oracle/run.sh`, 640k lines); Go is a dev-only dependency. Done: see [time](time.md).

**`deflate` (weight 8: S15 alone, S41 and S42 with a partner).** Raw deflate, zlib and gzip, both directions, on `Bytes` and on `Chunks` streams:
`gzip(data)`, `gunzip(data) -> Result[Bytes, Str]`, `deflate`/`inflate`, with a level. It is the first item of S41
(PNG), the whole of S15 (`.gz`) and the compression under S42 (`.zip` entries, `.tar.gz`). Written from RFC 1951
and 1952 under the clean-room rules of [sources](sources.md). Bar: within 1.0x Go's `compress/flate` and
`compress/gzip` in time, and output no larger than Go's at the default level. Oracle: round trips through Go and the
host's `gzip`, the RFC's fixed and dynamic block cases, and corrupt streams that must fail without an abort.

**`http bytes` (weight 3: S44), done 2026-11-29 ([http-bytes](notes/http-bytes.md)).** Placed ahead of its rank in the gap list: `http_get` fails on a valid response
whose body is not text, which is a limit of a function std already has, not a missing module. Scope: every
`std.net` HTTP function that carries a body gets a twin whose body is `Bytes` (`http_get_bytes`,
`http_post_bytes`, `http_request_bytes`, `write_request_bytes`, `read_response_bytes`, `read_request_bytes`,
`write_response_bytes`), with `HttpResponseBytes` and `HttpRequestBytes` as the structs; the decoding of
`lib/runtime.zt` is shared and only the UTF-8 check differs. The text functions keep their behavior, `BadResponse`
included ([direction](direction.md) §6.4). The twins pass the same run-policy gate as the text functions
([capabilities](capabilities.md)). Bodies stay in memory, as today; a download larger than memory is a later item.
Bar: `http_get_bytes` of a 64 MB body within 1.0x Go's `http.Get` plus `io.ReadAll`. Oracle: Go's `net/http` as
server and client over bodies of every byte value, chunked and sized, plus the cases of `tests/net`.

**`archives` (weight 3: S42, after `deflate`).** Design: [archives](notes/archives.md) (`std.archive`, done
2026-11-30; S42 is covered). `.tar` and `.zip` readers and writers over `Bytes` and files: list
entries, extract with path-traversal safety, create. Needs `set_mode` and times from [fs_env](fs_env.md) (its
trigger names the archive stage). Bar and oracle: Go's `archive/tar` and `archive/zip`, and the host's `tar` and
`unzip` on archives the test creates.

**`flags`, `csv`, `regex`, `database` (weight 3 each, in that order of cost).** `flags`: a parser of `--name value`,
`--name=value`, `-v`, `--`, repeated flags and a leading subcommand, with generated usage text and exit 2 on a usage
error; there is no speed bar, the bar is tokens: an eval task with flags written in fewer output tokens than Go's
`flag` version. `csv`: RFC 4180 reader and writer (`parse_csv`, `csv_text`), within 1.0x Go's `encoding/csv`,
oracle Go and eval 007's cases. `regex`: an RE2-style engine (no backtracking, linear time), within 1.0x Go's
`regexp`, oracle Go's `regexp` on generated patterns. `database`: a design of its own first (which wire protocol,
authentication, results as rows of `Json` or of typed values).

**`url` (weight 4, done 2026-12-17: S28 closed by stage U1, redirects by stage U2; S23 waits for `html` alone).** URL parsing and resolution (`parse_url`, `resolve(base, ref)`), percent-encoding and
decoding of paths and queries, and redirects (`http_follow`; `http_get` keeps returning the 3xx). Bar: within 1.0x Go's
`net/url`. Oracle: RFC 3986 §5.4's resolution examples and Go's `net/url` on a corpus the test generates.

`aead` (weight 2) is the cheapest item of all: the code is in `std.tls_crypto` and needs a public home in
`std.crypto` with a nonce rule that makes reuse hard.
