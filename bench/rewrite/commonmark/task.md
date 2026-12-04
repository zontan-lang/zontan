# Rewrite task: commonmark.js

An agent ports the CommonMark reference implementation to a target language as a drop-in replacement for its
command-line program in HTML mode. The same prompt runs for Zontan, Go and Rust (`run_port.sh`); only the language
name differs, and the Zontan agent also gets the body of `zontan doc skill` as an appended system prompt.

| Field | Value |
|---|---|
| Original | https://github.com/commonmark/commonmark.js, tag `0.31.2`, commit `cb2c2303d3550ec6ef28ceb2841f148e8761eebf` |
| Ported scope | `lib/` without `render/xml.js`, `bin/commonmark` with `--smart`; dependencies `entities` (HTML entity table) and `mdurl` (encode) as data in `source/deps/` |
| Left out | `--to xml/ast`, `--sourcepos`, `--safe`, `--time` |
| Interface | `commonmark [--smart] [file...]`: files concatenated, else standard input; HTML on standard output |
| Oracle, visible to the agent | 730 cases from upstream's own `test/test.js`: spec 652, smart punctuation 15 (`--smart`), regression 32, pathological 31; byte equality |
| Oracle, held out | `oracle diff` against `node upstream/bin/commonmark` on 347 UTF-8 markdown files (3.69 MB) collected from `upstream/node_modules` |
| Workload | `corpus`: the 347 corpus files concatenated (3,690,708 bytes); `spec10`: `upstream/test/spec.txt` repeated to 10,046,225 bytes; both on standard input, best of 10 wall time |
| Ceiling columns | `cmark` and `pulldown-cmark`, time only, never gated |

Nothing third-party enters the repository (`docs/sources.md` §10.1): `prepare.sh` fetches the original, builds it and
writes the cases, the corpus and the agent's `source/` copy under `~/.cache/zontan-native/rewrite/commonmark/`.
The agent works in `$REWRITE_WORK/commonmark/<lang>/` (default `~/.zontan-rewrite-work`), outside the cache, so `corpus/`
and the other ports are not beside it. The harness verifies against the cache's own `cases/`, with `original/` moved
aside and, on macOS, under `sandbox-exec` denying every process execution except the oracle and the port; a Zontan port
is also refused when `zontan effects ./commonmark` shows `process` or `net`. On Linux the sandbox step is not applied
yet: the Go and Rust controls are checked there only by the removed `original/`. `sh bench/rewrite/commonmark/planted_ports.sh` plants six wrong ports (`planted/`) and requires each to be refused by the
check it names; a row refused by another check, or one that cannot run on the host (the sandbox row off macOS), fails.
Pilot ports from before this change
live in `ports/<lang>/` of the cache.

```
sh bench/rewrite/commonmark/prepare.sh
bin/zontan build bench/rewrite/oracle.zt -o ~/.cache/zontan-native/rewrite/bin/oracle
sh bench/rewrite/commonmark/run_port.sh zontan     # also go, rust; ZT_AGENT is the agent CLI; PORT_MODEL (a tier), PORT_EFFORT override
```

`run_port.sh` drives the agent CLI in print mode (no setting sources, no MCP, an allowlist of tools) for up to 6 rounds. After each
round it builds the port itself and runs the oracle from the pristine cases with `PATH=/usr/bin:/bin:...`, so a port
that shells out to `node` fails; below 730 it resumes the session with the oracle's report. `rounds/` holds each
round's stream-json (usage in the last line), the build log, the oracle output and `info` (pass count per round).

## Results 2026-11-26

Large, effort high, Apple M-series arm64, macOS 26, node 26.13.1, compiler at 86c1511. Verified by the measuring
session, not taken from the agents: rebuilt, 730/730 with a clean `PATH`, held-out 347/347 plain and `--smart`, no
process calls, outputs byte-equal to node on both workloads.

| | node | Zontan | Go | Rust |
|---|---|---|---|---|
| Visible / held-out | 730 / reference | 730 / 347 | 730 / 347 | 730 / 347 |
| `corpus` ms | 196.4 | 69.5 | 43.5 | 28.7 |
| `spec10` ms | 306.8 | 145.7 | 90.0 | 58.4 |
| Peak RSS `spec10` MB | 376 | 150 | 128 | 67 |
| Binary bytes, stripped | | 551,944 | 2,498,488 | 534,616 |
| Code lines (tables apart) | 3,130 ported | 3,342 (+576) | 3,046 (+entities.json) | 3,349 (+3,950) |
| Rounds, turns, minutes | | 1, 91, 27.9 | 1, 114, 25.9 | 1, 137, 54.5 |
| Output tokens, USD | | 157,401, 7.43 | 152,007, 7.40 | 188,458, 8.61 |

Rust's agent spent its extra half hour on speed after passing; Zontan's and Go's stopped at pass. Ceilings (cmark,
pulldown-cmark) not measured. Pathological inputs, all byte-equal to node: 2,000-level nested list node 9,237 ms,
Zontan 3,814, Go 30, Rust 1,524; `[a](` x 20,000 node 6,127, Zontan 2,030, Go 1,220, Rust 331.

Zontan profile on `spec10` (perf, linux-arm64 build): `read_all_input` UTF-8 check through `lossy_text`
code point by code point about 10%, a 12-way byte compare chain (`is_main_special`) 7.5%, string building
(`concat`, `copy_bytes`, `alloc_class`) about 12%; the rest is flat parser code.

### Unicode in std (branch `unicode`)

The port's UTF-8 decoder and encoder have std counterparts since std.unicode (`code_point_at`, `from_code_point`). Its
punctuation ranges (`\p{P}`, `\p{S}`) and case-folding pairs stay in the port: character classes and case mapping
beyond ASCII are out of std by decision of 2026-11-27 ([unicode](../../../docs/unicode.md) §1). A port that needs them
carries its own table, as this one does.

Re-port (copy `ports/zontan-unicode`, 31 lines fewer), both ports built with the `unicode` branch, interleaved best of
15, outputs byte-equal to node:

| Port | `spec10` wall | `spec10` CPU | `corpus` wall | `corpus` CPU |
|---|---|---|---|---|
| original | 120.5 | 117.9 | 57.6 | 55.7 |
| std.unicode calls | 115.2 | 112.4 | 57.1 | 55.3 |

### Zontan-side fixes, same port source (branch `rwgaps`)

The Zontan port rebuilt with each compiler, source unchanged; outputs byte-equal to node on both workloads. Best of
10, nice 10, same Mac; the baseline re-timed in the same session.

| Compiler | `corpus` ms | `spec10` ms | `spec10` / Go (87.8) |
|---|---|---|---|
| main 86c1511 | 66.7 | 141.0 | 1.61x |
| + UTF-8 word scan, no copy (91d3548) | 61.0 | 127.7 | 1.45x |
| + OR of `==` to bit tests (976d9a4) | 59.0 | 119.1 | 1.36x |
| + in-place append copies in blocks (fc0cada) | see below | see below | |

The fix 3 row was timed in a later session under heavier load, so its numbers are not comparable with the rows
above. Interleaved best of 15 in one run (`inter.py`: wall, user+sys CPU, max RSS):

| Binary | `spec10` wall | `spec10` CPU | `corpus` wall | `corpus` CPU | `spec10` RSS |
|---|---|---|---|---|---|
| Zontan 976d9a4 | 125.5 | 123.2 | 59.5 | 58.1 | 150 MB |
| Zontan fc0cada | 123.6 | 121.4 | 59.8 | 58.3 | 150 MB |
| Go | 89.1 | 126.6 | 42.1 | 54.2 | 126 MB |
| Rust | 58.5 | 57.2 | 28.0 | 27.0 | 69 MB |

Wall vs CPU: Go's wall lead comes from its GC running on other cores. Go with `GOMAXPROCS=1` ran spec10 in 128.1 ms
wall (Zontan 976d9a4 130.7 in that run); `GOGC=off` 85.4 ms at 201 MB. In a Linux container on one CPU budget the same
Zontan build used 153 ms task-clock vs Go 159 ms. Per CPU the Zontan port is ~0.96x Go on spec10 and ~1.0x on corpus;
Rust uses ~2.1x less CPU than either. A goal bar "time <= 1.0x Go" has to say wall or CPU.

Port memory: 391,217 `Node` values (23 fields, stored inline in a `List[Node]`) take ~100 MB; on darwin a large
unique list is copied when it grows (Linux uses `mremap`).
