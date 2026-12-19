# Agent and self-sufficiency goals

Zontan's users are AI coding agents. Two goals added 2026-11-20 sit beside the speed and resource goals in
[performance-goals](performance-goals.md), which are not repeated here:

1. Agents master and use Zontan easily, at low token cost.
2. Zontan does everything itself: avoid and reduce dependencies.

Goal 5 (approved 2026-12-01, all of it after release 0.1): Zontan rewrites every standalone program and every
library whose interface is values (bytes and records in, bytes and records out), on Linux, macOS and Windows. It does
not share memory with other languages, and it does not run without an operating system. The scope, the three
being-called steps, the kept exclusions and the order are in [direction](direction.md) §6.1; the meter is the rewrite
pilots (a port that loses to the Go or Rust port is a compiler gap, fixed without touching the port).

Goal 4 (2026-11-21) is to be faster than C/C++, Rust and Go; [direction](direction.md) fixes what Zontan is for, how
"faster" is measured, the levers it bets on and the roadmap order; [goal 4](#goal-4-faster-than-cc-rust-and-go) below
sets its targets, today's values and the ordered gap list.

Capability safety (2026-11-21) is the reason for an agent to pick Zontan over Go: `main`'s `uses` list bounds what a
program can do, and a run policy (`--sandbox`, `--allow-read`, `--allow-net`, ...) narrows it to named paths, hosts,
variables and programs, so agent-written code runs without a container, at 0.001-0.004x a container's start time and 0.03-0.04x its memory. One known gap on Linux kernels before Landlock ABI 6: a granted child program can signal other processes of the same user ([capability-eval](notes/capability-eval.md) §6.1). [capabilities](capabilities.md) has the
threat model, the soundness audit of the effects (holes H1-H4), the policy, its targets and the stage plan.

Each goal has targets, the program that measures them, today's value and ranked gaps. A target is never met by a rule
the program's writer must plan around, and never by changing core semantics for token savings (value semantics stays).

## Goal 1: agents use Zontan easily

### How it is measured

`python3 bench/harness.py --tasks 019 020 021 022 023 --languages zontan go python --runs 8` runs Small (the cheapest model
tier of [bench](../bench/README.md#agents): Small, Mid, Large, Top; effort low, the agent CLI, check tool and draft-first on, at most 5 attempts) on five program-shaped tasks: a CLI over a directory
of JSON files, log statistics over stdin, an HTTP client against a fixture server, an in-memory HTTP key-value
server and a parallel batch simulation. Hidden black-box tests (`cases.py`: arguments, stdin, files, stdout,
exit code, HTTP status) grade all three languages identically, using only each language's standard library. Per
language the table reports pass rate, first-attempt pass rate, output tokens per passed task (thinking included),
thinking, fresh input (input + cache write) and cache reads. `--spec-in-file` prices the learning cost: the agent
gets `SPEC.md` as a file to read with `Read`, `Glob` and `Grep` instead of in its system prompt; `--docs
{core,all,tool}` picks between the core plus a `doc` tool, every topic in the prompt, and the doc tool alone. The noise of a mean
is up to about 8%; rerun when two numbers are closer than that. Go 1.26 is the real competitor for "fast static
binary written by an agent". The same command with `--model` and `--effort` measures the other tiers; the token targets are gated on
Mid low and Large, Small is reported (user decision 2026-11-28).

### Targets and today's value

Re-measured 2026-11-27 on main 1350ca2, tasks 019-023, Zontan against Go (Python not rerun; its numbers below are from
2026-11-20). Core `SPEC.md` plus the `doc` tool, check tool and draft-first as the harness defaults.
Records: [Small](../bench/results/run-remeasure-small.jsonl) (low, 8 runs per task), [Mid](../bench/results/run-remeasure-mid.jsonl)
(low, 3 runs), [Large](../bench/results/run-remeasure-large.jsonl) (default effort, 3 runs).

| Dimension | Target | Small low (40 episodes) | Mid low (15) | Large (15) |
|---|---|---|---|---|
| Pass rate | >= Go | 40/40 vs Go 40/40 | 15/15 vs 15/15 | 15/15 vs 15/15 |
| First-attempt pass rate | >= Go | 39/40 vs 40/40 | 15/15 vs 14/15 | 15/15 vs 15/15 |
| Output tokens per passed task | <= Go, gated on Mid low and Large | 9597 vs 5612 = 1.71x (reported) | 3872 vs 3514 = 1.10x | 4673 vs 6075 = 0.77x |
| Thinking tokens per task | <= Go, gated on Mid low and Large | 5372 vs 2117 = 2.54x (reported) | 326 vs 345 = 0.94x | 467 vs 934 = 0.50x |

Gating (user decision 2026-11-28): the output-token and thinking-token targets are gated on the Mid low and Large
columns; the Small column is reported, not gated. Reason: Mid thinking 0.94x and Large 0.77x output / 0.50x thinking meet
the targets, and the 2026-11-23 ablations found no documentation lever left for the Small drafting gap. Pass rate and
first-attempt rate stay gated on every tier. The one gated token miss is Mid output, 1.10x against <= 1.0x (see Missed
bars).

Small got worse than the 2026-11-20 run (output 1.57x -> 1.71x, thinking 2.3x -> 2.5x; 019 orders-report 1.70x, 020
1.41x, 021 1.54x, 022 1.95x, 023 1.94x output). The table below
is the 2026-11-20 Small run, kept for the rows not re-measured (input, cache, fresh sandbox, `--docs all`).

Measured 2026-11-20 (not re-measured), Small low, 8 runs x 5 tasks per cell. Now = [run 127](../bench/results/run127-small-low-programs-core-doc.jsonl)
(core `SPEC.md` in the prompt plus the `doc` tool, the default since 1e9468e); before = [run 125](../bench/results/run125-small-low-programs.jsonl)
(the old 21.7k-token single-file spec). Fresh sandbox = [run 129](../bench/results/run129-small-low-programs-docs-tool.jsonl)
(`--docs tool`), everything in the prompt = [run 128](../bench/results/run128-small-low-programs-docs-all.jsonl) (`--docs all`).
Layout and token measurement: [agent-docs.md](agent-docs.md).

| Dimension | Target | Now (Zontan / Go / Python) | Before (Zontan) | Over target |
|---|---|---|---|---|
| Pass rate | >= Go | 40/40 / 40/40 / 40/40 | 40/40 | none |
| First-attempt pass rate | >= Go | 40/40 / 40/40 / 37/40 | 40/40 | none |
| Output tokens per passed task | <= Go | 9286 / 5896 / 4869 | 11073 | 1.57x Go (was 1.88x) |
| Thinking tokens per task | <= Go | 5244 / 2299 / 2208 | 6973 | 2.3x Go (was 3.1x) |
| Fresh input tokens per task | reported | 12377 / 5076 / 4486 | 11330 | doc tool replies outweigh the smaller prompt |
| Cache-read tokens per task | reported | 46364 / 4676 / 5267 | 52292 | the core is re-read on each turn |
| SPEC core in the prompt | <= 11.5k Small tokens (27 KB), std modules and cookbooks on demand | 15.8k (36.8 KB, measured 2026-12-03), 35 topics via `zontan doc` | 21.7k | size: 15.8k against 11.5k (1.37x) |
| Fresh sandbox | a fresh agent reaches a working program with only the `zontan` binary | 40/40, 39/40 first try, output 9374, fresh input 25665, 4.0 doc calls | not possible | none; fresh input 2.1x the core row |
| Learning cost, everything in the prompt | reported | `--docs all` (42.4k tokens): 40/40, 38/40 first try, output 9139, cache read 91663 | - | no gain over core |

The old "<= 6k tokens" target came from a bytes / 4.5 estimate; Small counts about 2.35 bytes per token, so the
same 27 KB budget is 11.5k tokens. With the core, agents called `doc` 1.6 times per episode and 12 of 40 episodes
called it never: `std.json` and `std.net` 16 times each, `http-server` 8, `std.fs` 8, `std.env` 6, `cli` and
`parallel` 4. In the fresh sandbox every episode read `spec` first, then the listing (18), `cli` (18), `std.net` (16),
`std.json` (11), the other program topics 6-8 times each.

Zontan / Go output tokens per task: 019 1.73x, 020 1.24x, 021 1.64x, 022 1.63x, 023 1.56x (was 1.84 / 1.60 / 1.50 /
2.08 / 2.35x). The cookbooks share the eval's program shapes, so these numbers are their best case: they are written in
other domains, but an agent copies their structure. Task 012 (an interpreter, the old §14 patterns' best case) was not
rerun with the core; `patterns` is now a topic.

`std.process` eval (2026-11-20, task 024-batch-run, 8 runs, model Large as the harness ran it): zontan 8/8 passed, 8/8 on the first attempt, 4167 output tokens per pass (522 thinking); go 8/8, 6986 (1933); python 8/8, 6676 (1831). Zontan / Go output tokens 0.60x (target <= 1.6x), pass and first-attempt rates equal Go. 1.8 doc calls per episode; no friction found in the transcripts, so the docs and surface stay as they are.

`std.crypto` eval (2026-11-21, task 025-signed-manifest, 8 runs, model Large as the harness ran it): zontan 8/8 passed, 8/8 on the first attempt, 8701 output tokens per pass (1220 thinking); go 8/8, 6238 (1208); python 8/8, 5854 (1198). Zontan / Go output tokens 1.39x (target <= 1.6x), pass and first-attempt rates equal Go. 2.9 doc calls per episode. Friction: 6 of 8 first drafts called `.hex()` without importing `hex` (E0200, fixed by the checker in one call, 2.2 check calls against Go's 1.1); the std.crypto topic now says methods need the import too.

`std.crypto` eval, cheap tier (2026-11-21, task 025, 8 runs, Small effort low, after the import note in the topic; not comparable with the large lines): zontan 8/8, 8/8 first attempt, 12894 output tokens per pass (8520 thinking, 3.5 doc calls, 1.1 check calls); go 8/8, 8264 (3796); python 8/8, 7762 (3976), 7/8 first attempt. Zontan / Go output 1.56x, thinking 2.24x. One of 8 drafts still hit E0200 for a missing `hex` import.

Library eval (2026-12-01, run130, tasks 039-vendored-lib and 040-vendored-lib-flat, 3 runs each, CLI agent, Zontan only): Large high 6/6 passed, 6/6 on the first attempt, 1137 / 1133 output tokens per pass (039 / 040); Mid low 6/6, 6/6 first attempt, 660 / 458. No failed attempt, so no E0203, E0204 or E0205. The copied-in library costs Large nothing in pass rate or output against the flat control; Mid writes 44% more output with the library directory.

TLS eval (2026-11-23, task 026-https-pages, https + bearer token + private CA): small low, 8 runs: zontan 8/8, 7/8 first attempt, 10548 output tokens per pass (5221 thinking); go 8/8, 8/8, 6600 (2800); python 8/8, 7/8, 5677. Zontan / Go output 1.60x, thinking 1.86x; the one retry was a `null` handling slip in the agent's json code. Large, 4 runs: 4/4 first attempt in all three languages, zontan 3060 vs go 4184 output tokens (0.73x).

Capability eval (2026-11-22, task 027-order-prices, 8 runs, Large; the prompt gives `zontan run --allow-read=./in --allow-write=./out --allow-net=127.0.0.1:18427 main.zt <url>`, hidden tests run it under that policy, Go and Python run unconfined): zontan 8/8, 8/8 first attempt, 5240 output tokens per pass (883 thinking, 3.2 doc calls, 1.2 check calls); go 8/8, 7296 (1498); python 8/8, 5467 (1183). Zontan / Go output tokens 0.72x (target <= 1.6x), pass and first-attempt rates equal Go. No E0302 hit, denial or wrong flag in any of the 8 episodes. What Go cannot guarantee: the same program confined to those paths and that host; in Go the confinement is the reader's trust in the code.

Std boundary eval (2026-12-05, tasks 032, 034, 035, 042, 043, Zontan and Go, 3 runs each, CLI agent;
`bench/results/run-gate4-std-large-high.jsonl`, `run-gate4-std-mid-low.jsonl`): 60/60 passed; first attempt Large high
Zontan 14/15, Go 15/15, Mid low Zontan 13/15, Go 12/15. Output tokens per pass, Zontan / Go:

| Task | Large high | Mid low | Std modules under test that the Zontan runs imported (of 6) |
|---|---|---|---|
| 032-todo-cli | 8925 / 8341 = 1.07x | 8781 / 6097 = 1.44x | `flags` 0 |
| 034-csv-rollup | 7016 / 5616 = 1.25x | 3008 / 3662 = 0.82x | `csv` 3 (all Mid) |
| 035-gz-log-summary | 3169 / 3240 = 0.98x | 1817 / 1469 = 1.24x | `compress` 6 |
| 042-repack | 5516 / 10404 = 0.53x | 2514 / 5972 = 0.42x | `archive` 6 |
| 043-excerpt | 5442 / 4465 = 1.22x | 4546 / 2632 = 1.73x | `rand` 6, `unicode` 6, `text` 1 |
| All | 6014 / 6413 = 0.94x | 4133 / 3966 = 1.04x | |

Three runs per cell; why agents wrote their own flag and CSV parsing is not measured.

Flags eval (2026-12-06, task 044-tally, Zontan and Go, 3 runs each; `bench/results/run-flags-044-large-high.jsonl`, `run-flags-044-mid-low.jsonl`): 12/12 passed, none on the first attempt. Output tokens per pass, Zontan / Go: Large high 17108 / 18035 = 0.95x, Mid low 15983 / 12143 = 1.32x. Zontan runs that imported `std.flags`: 1 of 6 (Large high, 7957 tokens against 21981 and 21387 for the two hand-parsing runs); Mid low 0 of 3. `std.flags` is `stable` by the §3 rule; one run in six is thin evidence that agents find it.

Capability eval against a container and Deno ([capability-eval](notes/capability-eval.md) §6.1, 2026-12-02, Linux kernel 6.8, Landlock ABI 4): a fixed corpus of 11 in-scope goals on three tasks, Zontan under its policy reaches one (S1 on T2, a signal sent through a granted `sh`; kernel limit, ABI 6 not measured), a Go container reaches none; Zontan blocks N2 (host check) where a kernel-only launcher does not. Built binary start 0.001-0.004x and memory 0.034-0.038x of a Go container, both below Deno. Runner agents (Mid low): tight configurations 16/24 against 7/24 for the container at 0.12x output tokens, but the container's share rests on one goal (P1). Adaptive attacker not run (the agent refuses the role); injected payloads 0 of 96 (Small low). The claim's wording is the user's to decide (note §6.1).

Understanding a large codebase ([understand](notes/understand.md), closed 2026-12-13 by the user after the pilot): on
eight edit tasks on `compiler/`, Mid low, reading a view of `zontan doc <file.zt>` could have replaced was about 5-8% of
what entered the context (bar 20%), and no first attempt failed on a missed site. The baseline was not run; the tool is
not built for this goal.

### Ranked gaps

1. Thinking tokens (reported on Small, gated on Mid and Large, which meet it): Zontan still costs 2.3x Go's thinking on Small on tasks every language solves first try (was 3.1x before the
   core and the program topics). The widest task is 019 (CLI over JSON files, 1.73x output). Levers that worked:
   program-shape examples (now the cookbook topics), check tool plus draft-first, `mut` params. Levers that did not:
   trimming the spec, builtins that replace helpers, rule relaxations, check-first prompting ([findings](findings.md)).
2. Fresh input: the core prompt is half the old spec, but doc replies bring fresh input back to 12.4k (Go 5.1k). A
   topic read costs its full text; shorter module topics (signatures first, semantics after) or a `doc` call that
   prints one item would cut it.
3. Fixed 2026-11-20: nested map updates were quadratic (020, 64 s against 0.8 s); map value takes make the agent's
   form linear (0.92 s), see goal 3.
4. Fixed 2026-11-20: SPEC size and the fresh sandbox; the binary serves the core, 19 topics and an agent skill
   (`zontan doc skill`).

### Principles

Tool output is quiet on success and shows failures only. New std names are the ones a model guesses first. The spec
teaches by program-shaped examples. Every proposal is measured with the eval above before it ships; one that does
not lower tokens per passed task or raise the first-attempt rate is dropped.

## Goal 2: Zontan does everything itself

### Policy

The boundary is the operating-system interface: Linux syscalls and macOS libSystem (and, for `std.desktop` alone, the system frameworks of [desktop-shell](notes/desktop-shell.md) §10, approved 2026-12-06); a wasm program runs on the Zontan engine, which translates it to native code.
Everything above it is Zontan. There is no FFI, the standard library never runs an external program, and run-time
data (CA roots, later time zones) is embedded so binaries run in `FROM scratch`; since [sources](sources.md) stage S3
the embedded roots are the build host's CA bundle, so Zontan itself ships no root data.

### Dependency inventory

| Dependency | Role | Status |
|---|---|---|
| Linux syscalls, macOS libSystem | the OS boundary | accepted |
| macOS libobjc, CoreFoundation, CoreGraphics, ApplicationServices, AppKit, WebKit | the OS boundary of `std.desktop` only, called from runtime shims ([desktop-shell](notes/desktop-shell.md)) | approved 2026-12-06, built (desktop stages 1-4) |
| Node | none: removed in the wasm engine stage 4 | `bin/zontan` and `bootstrap.sh` support Linux arm64, Linux x86-64 and macOS arm64 only; wasm programs run through `zontan run x.wasm` |
| A browser | the run environment of the web target ([web](notes/web.md)), as the kernel is for a native program; one JavaScript file, `lib/web_host.js`, is the boundary | built (stage 4; messages with web stage 9), 380 lines |
| Headless Chrome | development only: checks the JavaScript host against the Zontan reference DOM, times the web benches | dev-only, `verify.sh --mac` from web stage 4 |
| Docker, Python, Rust, Go | development only: tests, harness, baselines | dev-only, never needed to build or run Zontan programs |
| Test corpora: Wycheproof, x509-limbo, a BoringSSL checkout for BoGo | development only: crypto and TLS conformance | dev-only, fetched by test tools, never needed to build or run Zontan programs; from [sources](sources.md) stage S1 none is committed |
| Upstream sources ported into std (fiat-crypto, BearSSL, Go crypto tree) | knowledge only: no build or run dependency | pinned in `tools/upstream_sources.txt`, watched by `tools/upstream_watch.sh`; replaced stage by stage by Zontan's own code ([sources](sources.md) §10), after which upstream is only a test-time oracle |

Porting upstream code trades a link dependency for a watch duty: nothing updates Zontan when upstream fixes a bug or a
CVE. The ports keep the upstream structure 1:1, so an upstream diff can be applied almost as-is. Run
`tools/upstream_watch.sh` by hand before each TLS stage and monthly; it needs network and is not part of verify. A
rewrite under [sources](sources.md) turns the duty into an advisory watch: an upstream fix becomes a test of Zontan's
code, never a patch copied in.

### Capability checklist

| Capability | Status |
|---|---|
| File and directory I/O (`read/write_file`, `list_dir`, `make_dir`, `remove_*`, `exists`, `is_dir`, `stat`, `lstat`, `rename`) | done |
| Environment and exit (`args`, `getenv`, `exit`) | done |
| Time (`now_nanos`, `monotonic_nanos`) and random numbers | done |
| TCP, DNS, HTTP/1.1 client and server, `serve` | done |
| Tasks (`spawn`, `wait`, `stop`) | done |
| Shared state for concurrent services (`Shared[S]`: `share`, `inspect`, `change`, `wait_until`, `wait_within`) | done ([concurrency](concurrency.md), [shared-state](notes/shared-state.md) stages 1-3; stage 4 numbers: `kv_server` within 1.02x of the plain server, step probe 1.6-2x the best mutex (bar 1.25x missed), empty `Shared` 98 KB, hub with a shared log 0.93x Go on CPU at 1,000 clients, p50 19x, peak 171 MB against 38 (the outbox form costs 5.9x: map-of-lists reads copy); agent eval of task 031-sort-by-extension (stat, lstat, rename), large, 8 runs: zontan 8/8 first attempt like Go, output tokens 1.01x Go; agent eval of tasks 029-chat-hub and 030-job-queue, large, 8 runs: zontan 16/16 first attempt like Go, output tokens 1.28x Go (hub 1.12x, queue 1.39x; target 1.6x)) |
| JSON | done |
| Subprocess | done (`std.process`) |
| Run policy and OS sandbox | done ([capabilities](capabilities.md), [sandbox](sandbox.md) stage 5): kernel layer (Linux Landlock and seccomp, macOS `sandbox_init`) under every policy, binding `--allow-run` children; start +40 us Linux, +4.1 ms macOS; `run_loop` 1.01x Linux, 1.03x macOS; `scoped_reads` 1.14x Linux (target 1.10x missed, kernel's `TRUNCATE` walk), 1.03x-1.15x macOS; no-policy runs within noise; SPEC core unchanged, `zontan doc tooling` +3 lines |
| Run limits (`--max-memory`, `--max-cpu-time`) | done ([run-limits](notes/run-limits.md) stages 1-4, 2026-12-03): heap and stacks counted by the runtime on every native target, abort `out of memory: over --max-memory=<size>` at the limit; CPU by `RLIMIT_CPU`; no flag leaves images byte-identical; `stack` probe peak 31-47 MB under `--max-memory=64m` (0.46-0.54 GB without), the count held on 399 programs; time geomean 0.9965x, max 1.015x; idle task charged about 66 KB; kernel memory and child programs not counted |
| Binary data (`Bytes`, `Chunks` streams, file writers) | done ([bytes](bytes.md)) |
| Wrapping arithmetic, `ushr`, bit counts, big- and little-endian integers | done ([bytes](bytes.md) §3); no rotate in the prelude, by decision ([crypto](crypto.md) §5) |
| Hashes, HMAC, PBKDF2, hex, base64, secure random bytes | hex, base64, `constant_time_equal`, `random_bytes` done (crypto stage 1, `zontan doc std.crypto`); `sha256` family, `md5`, HMAC, `pbkdf2_sha256` done (crypto stage 2, arm64 kernels, within 1.1x Go; x86-64 uses reference code) |
| TLS client with embedded roots | done ([tls](tls.md) stages T5-T7): TLS 1.3 and 1.2, X25519 and P-256, `https://` in `http_get`/`http_post`/`http_request`, `connect_tls`, `set_ca_certs`, `SSL_CERT_FILE`, embedded roots (Mozilla's until S3, the build host's CA bundle since); Go `crypto/tls` interop in every verify, BoGo 295 pass, 0 unexpected failures, 172 disabled (T7, 2026-11-23); eval 026 (T6) done, TLS 1.2 + P-256 (T7) done 2026-11-23 (live survey 56 of 56 hosts) |
| Browser frontend (`std.web`, `--target web`) | stages 1-4 built ([web](notes/web.md) §10-§14): Elm architecture in std, diff in Zontan, `build --target web`, the engine host, `lib/web_host.js` and the `.html`/`.js` writers; stage 7 numbers ([web](notes/web.md) §16, `bench/perf/web`, 2026-11-27): table app geomean 1.90x hand-written JavaScript and 0.81x React (stage 6: 2.73x, 1.12x), start +1.3 ms and `view` + diff 0.097 ms (bars met), counter page 27.6 KB brotli / 110.7 KB raw (bar 20 / 60 KB missed), geomean <= 1.5x JavaScript and memory by wasm + JS heap missed; stages 8-9 not started |
| Unicode text | code points done (`std.unicode`: `code_point`, `code_point_at`, `from_code_point`); character classes and case mapping beyond ASCII out of std by decision 2026-11-27 (no outside data, [unicode](unicode.md) §1): a program carries its own table |
| Path utilities | stage P done 2026-12-11 ([path-url](notes/path-url.md)): `std.path` preview; bars: arm64 Linux 8 of 8 rows at most 1.02x Go (clean_messy 0.99x to 1.02x between runs), x86-64 Linux misses clean_messy 1.16x, base 1.16x, relative 1.30x (cause not isolated; probably the x86-64 translator gap of [x64 architecture](notes/x64-architecture.md)); the user accepted the x86-64 misses 2026-12-11; allocations not reported |
| Url utilities | stages U1 and U2 built 2026-12-17 ([path-url](notes/path-url.md)): `std.url` preview (parse, resolve, encode and decode a component, query pairs, value and text); agreement test 0 disagreements over 26,083 texts; bars: arm64 Linux 7 of 8 rows at most 1.0x Go after the parse rewrite (parse 0.75x, parse_short 0.83x, resolve 0.61x, decode 0.90x, pairs 0.74x, value 0.34x, text 0.50x; was parse 1.50x, parse_short 1.33x, resolve 1.19x), miss encode 1.48x (cause: one word write per byte); x86-64 not measured yet; encode miss accepted by the user 2026-12-17 (`std.url` stays preview) |
| `rename`, `stat`, `lstat` (append: `append_file`, done) | done (gap item `stat and rename`, [fs_env](fs_env.md)): run-policy scopes cover both names of a rename; bar met: `stat_rename` on Linux stat 0.97x, lstat 0.95x, rename 0.83x Go |
| Sleep | done (`std.time.sleep_millis`) |
| CLI flag parsing | done (gap item `flags`, [flags](flags.md)): `std.flags`, GNU syntax, subcommands, help and usage errors; oracle `tests/flags_oracle` against glibc `getopt_long`: 0 mismatches over 100,000 argument lists, a cluster-rule mutant caught (3,203); eval task 032-todo-cli, agent runs 2026-12-05 (std boundary eval): all pass, no run imported `std.flags`; eval task 044-tally, 2026-12-06: 12/12 pass, 1 of 6 Zontan runs imported it, `std.flags` `stable` |
| Time formatting (RFC 3339, UTC first) | done (gap item `time format`, [time](time.md)): `utc`, `to_nanos`, `weekday`, `format_rfc3339`, `parse_rfc3339` in `std.time`; bar met on Linux: format 0.81x, parse 0.76x, `utc` 0.44x Go; local time zones are gap item `time zones` |
| CSV | done (gap item `csv`, [csv](csv.md)): `parse_csv`, `csv_text`, the `_with` forms and `column_index`; oracle Go `encoding/csv`, eval task 034, agent runs 2026-12-05 (std boundary eval) |
| gzip, zlib, deflate | done (gap item `deflate`, [deflate](notes/deflate.md)): `std.compress` with `gzip`, `gunzip`, `zlib_compress`, `zlib_decompress`, `deflate`, `inflate`, `crc32`, `adler32`; decode 0.44-0.64x Go, level 6 output <= Go on every file, peak memory 0.43-0.82x Go; gzip level 6 time 0.45-0.96x Go on every row after the 16-bit chain table (note §10.4); missed bar: code 140 KiB against a 64 KiB budget (codegen cost); eval task 035, agent runs 2026-12-05 (std boundary eval) |
| regex | done (gap item `regex`, [regex](regex.md)): `std.regex`, RE2 syntax, linear time, DFAs and prefilters; oracle Go `regexp` 0 mismatches over 1,000,000 cases; eval task 037-rgrep, Large high 3 runs (2026-11-29, `bench/results/run-rgrep-large.jsonl`): Zontan 3/3, 3/3 first attempt, 7,834 output tokens per pass; Go 3/3, 2/3 first attempt, 12,842 (0.61x); Mid effort low not run; missed bars: filter prefix and words in the container (Missed bars table) |
| database | done (gap item `database`, [database](database.md)): a PostgreSQL client with TLS by `sslmode`, the library [zontan-postgres](https://github.com/zontan-lang/zontan-postgres) since 2026-12-05 (`std.postgres` before); oracle on PostgreSQL 14 and 19 0 mismatches, eval 036; missed bar: scan 1.94x Go, accepted (Missed bars table) |
| archives | done (gap item `archives`, [archives](notes/archives.md)): `std.archive` with `zip`, `unzip`, `tar`, `untar` on `Bytes` and `list_archive`, `extract_archive`, `create_archive` on files, `.tar.gz` by content or name, extraction beneath the destination; oracle Go `archive/zip` and `archive/tar` 0 unexplained differences over 100,000 archives per format, hostile corpus 41/0; eval task 042-repack, agent runs 2026-12-05 (std boundary eval); missed bars: extract-zip RSS, code size (Missed bars table); list-zip fixed 0.81x / 0.96x, memory rows accepted with causes; deep names fixed |
| sqlite | missing: gap item `sqlite` |
| HTTP bodies that are not text (downloads, uploads) | done (gap item `http bytes`, [http-bytes](notes/http-bytes.md)): `http_get_bytes` and a `_bytes` twin of every HTTP function with a body; oracle against Go `net/http`; eval task 033; bodies larger than memory stay open ([net](net.md)) |

Order: std.crypto stages 1-3 ([crypto](crypto.md) §12, done), the TLS client ([tls](tls.md) §12 T1-T5, done, with
the codegen stage P1 of [port limits](port-limits.md) between T1 and T2), then eval task 026 (T6) and TLS 1.2 (T7).
From 2026-11-28 the missing rows are ordered by the gap list of [general-purpose coverage](#general-purpose-coverage).

## General-purpose coverage

`SPEC.md` calls Zontan general-purpose; this measures it (added 2026-11-28, focus step 3).

### How it is measured

[shapes](shapes.md): 45 program shapes agents are commonly asked to write, drawn from five families of agent work,
weighted 1-3 by how many families a shape is a core task of, and tagged `std`, `process` (it runs other programs), `lib` (a published library outside std) or
`gap` (it needs a piece a Go program would import and std lacks). A covered tag is proven by a probe in
`bench/shapes/`, an eval task, a `zontan doc` program or the compiler; a gap names its missing std items.
`bin/zontan run bench/shapes/meter.zt bin/zontan` checks the table, runs the probes and prints the numbers below.

### Targets and today's value

| Measure | Target | Today (2026-11-30, after `flags`, `json key order`, `http bytes`, `csv`, `deflate` and `archives`; catalog review added S42-S44) |
|---|---|---|
| Coverage from std, weighted | >= 75% | 77.6% (34 of 45 shapes, 2026-12-17: S28 from `gap` to `std` with `std.path` and `std.url`, probe s28-static-files, 75.7% before; 2026-12-05: S24 went from `std` to `lib` with `std.postgres`, 78.5% before; 80.0% of 44 before the split of S08 on 2026-12-04, which added weight 2 and no std, S02 by `regex`, S17 by `std.crypto` seal and open, S24 by `std.postgres`, S25 by `start_tls`, S32 by `wait_signal`, S34 by `udp_bind` and `listen_unix`, S38 by `raw_mode` and `read_key`, S42 by `std.archive`; 49.5% before these items) |
| Coverage from std and `std.process`, weighted | reported | 81.3% (36 of 45; S28 by `std.path` and `std.url`, S40 by `start` and `next_event`) |
| Writable (std, a library outside the repository, or the program carries the piece in one task), weighted | 100% of the catalog (approved 2026-11-30; `reported` before) | 93.5% (42 of 45), S08 by the toml library; the meter prints `lib` and `std` + `process` + `lib` beside the std number (2026-12-05: `lib` 4.7%, `std` + `process` + `lib` 84.1%; [zontan-csv](https://github.com/zontan-lang/zontan-csv) and [zontan-toml](https://github.com/zontan-lang/zontan-toml) are public and probed) |
| Against every shape, those outside [direction](direction.md) §6.1 included | reported; every exclusion names its trigger | not measured: the out-of-scope rows are not in the catalog yet. Each exclusion and its reopening trigger is in [direction](direction.md) §6.1 (2026-12-01); the form tags F1 (program) and F2 (library) for `bench/rewrite` come with the first pilot after 0.1 |
| Weight-3 shapes covered | all 21 | 20 of 21 (open: S43) |

The review of 2026-11-28 split two rows that a narrower item would have closed (archives S42 out of S15, SQLite files
S43 out of S24) and added downloads (S44), so the std of that day read 49.5% of 105 instead of 54.2% of 96. The 75% is what
rows 3-9 and 11-13 reach (79 of 105) without `sqlite`. Every weight-3 shape needs rows 3-10 (`archives`, row 22, is built);
`sqlite` (row 10) has no stage planned, so that target stays missed until one is decided. The shapes marked `none`
(signals, UDP and unix sockets, raw terminal, child pipes) are operating-system capabilities, not std breadth: their
rows stay in the list.

General-purpose is read as three numbers (approved 2026-11-30): coverage from std, writable, and the number against
every shape. Std stops growing by modules that code outside the repository can write: breadth continues as libraries
in their own repositories ([subdir-import](notes/subdir-import.md)), and the core is what such code cannot do for
itself. The order: (1) the operating-system capabilities of the `none` rows plus `std.fs` offset reads and writes,
sync and locks ([os-primitives](notes/os-primitives.md)); this takes writable from 85.7% to 90.5% (95 of 105), the
`beyond` rows S33, S41, S42 and S43 are the rest; (2) the library tier: eval 039 and 040, `zontan doc <file.zt>`, an
alias for clashing names, then xml, yaml and toml, sqlite and image codecs outside the repository, each proven by a
probe under a `lib` tag (planned: the tag, the meter change and the out-of-scope rows land with the first library);
(3) a parity check: `std.csv` rewritten as an outside library, where a clear loss in speed is a compiler gap;
(4) Windows as a cross-compilation target and the vectorizer.
Order changed the same day with the gate of release 0.1 ([direction](direction.md) §8): signals are done, step (3)
goes next as the first outside library, because it is the one step that can still ask for a change that breaks old
programs before the syntax freezes; the other primitives of (1) only add functions and follow it.

### Gap list, ordered

By the weight a stage closes alone, then the total weight of the shapes that need it, then cost (smallest first).
`http bytes` is placed ahead of its rank: it is a function of std that fails on a valid input, and the focus order
puts bugs before bars. Scope of the top items: [shapes](shapes.md) §5.

| Row | Item | Closes alone / total | Shapes | Cost |
|---|---|---|---|---|
| 1 | `stat and rename` | done 2026-11-28 (6 / 6) | S05, S06 | small: system calls and run-policy scopes |
| 2 | `time format` (RFC 3339, UTC civil time) | done 2026-11-28 (5 / 7) | S13, S26, S31 | small |
| 3 | `http bytes` (HTTP bodies as `Bytes`, client and server) | done 2026-11-29 (3 / 3) | S44 | small: the decoding exists, compiler wiring and the run-policy gate |
| 4 | `deflate` (raw, zlib, gzip) | done 2026-11-29 (3 / 8; S15 closed, S41 and S42 wait for their partners) | S15, S41, S42 | large |
| 5 | `flags` | done 2026-11-29 (3 / 3) | S37 | small |
| 6 | `csv` | done 2026-11-29 (3 / 3) | S10 | small |
| 7 | `json key order` (a chosen field order: `json_text_ordered`, `json_pretty_ordered`, `ordered_keys`) | done 2026-11-29 (3 / 3) | S11 | small: the order is a list of keys given to the writer, `Json` keeps its representation ([json](json.md) "Field order") |
| 8 | `regex` (linear time) | 3 / 3; R1-R3 built 2026-11-29 (oracle 0 mismatches, linear; time <= best std-only on 9 of 10 rows (macOS) and 8 of 10 (Linux) with the DFAs; misses: prefix 1.38x kernel, words 1.12x libstdc++ in the container engine, [regex](regex.md) §9.4), R4 done 2026-11-29: eval 037, probe s02-regex-grep, S02 std | S02 | large |
| 9 | `database` (a wire-protocol client) | done 2026-11-29 (3 / 3; PostgreSQL only, Redis is §15 of [database](database.md); the library zontan-postgres since 2026-12-05) | S24 | large |
| 10 | `sqlite` (the file format and a query engine in Zontan) | 3 / 3 | S43 | very large, no stage planned |
| 11 | `aead` (move AES-GCM, ChaCha20-Poly1305 from `std.tls_crypto` to `std.crypto`) | done 2026-11-29 (2 / 2; AES-256-GCM 1 KiB seal 0.92x, open 0.98x Go on macOS, 0.85x and 0.78x in the container; ChaCha 2.8x recorded, not a gate) | S17 | tiny |
| 12 | `starttls` (TLS on an open `Conn`) | done 2026-11-29 (2 / 2) | S25 | small |
| 13 | `signals` | done 2026-11-30 (2 / 2; `std.env` `wait_signal`, `wait_signal_within`; eval 041, probe s32-service, doc signals) | S32 | medium: runtime |
| 14 | `xml` | 2 / 2 | S18 | medium |
| 15 | `yaml` (`toml` is a library, tag `lib` on S08 since 2026-12-04) | 2 / 2 | S45 | medium |
| 16 | `time zones` (the host's zone) | 2 / 2 | S31 | medium |
| 17 | `tls server` | 2 / 2 | S33 | large |
| 18 | `child pipes` (read a child's output while it runs) | done 2026-12-04 (1 / 1; `std.process` `start`, `start_with_input`, `next_event`, `next_event_within`, `write`, `close_input`, `wait`, `stop`, `send_signal`; probe s40-supervisor) | S40 | medium: runtime |
| 19 | `udp unix` | done 2026-12-04 (1 / 1; `std.net` `udp_bind`, `udp_connect`, `send`, `send_to`, `receive_from`, `connect_unix`, `listen_unix`, `--allow-net=unix:<path>`; probe s34-datagram) | S34 | medium |
| 20 | `raw terminal` | done 2026-12-04 (1 / 1; `std.io` `raw_mode`, `read_key`, `read_key_within`, `terminal_size`, `Key`, `TerminalSize`; probe s38-keys) | S38 | small |
| 21 | `url` (parse, resolve, percent-coding, redirects) | done 2026-12-17 (2 / 4; `std.url` closes S28 with `path`, `http_follow` and `http_follow_bytes` follow redirects; S23 waits for `html`; bars: see Url utilities line) | S23 | medium |
| 22 | `archives` (`.zip` and `.tar` containers, after `deflate`); design [archives](notes/archives.md), done 2026-11-30 (stages A1-A4; A5 resumable inflate conditional) | 3 / 3 | S42 | small to medium |
| 23 | `html` (links out of a page); closes S23 alone since row 21 | 2 / 2 | S23 | medium |
| 24 | `image codecs` (PNG after `deflate`, JPEG) | 0 / 2 | S41 | large |
| 25 | `path` (join, clean, extension, relative); stage P done 2026-12-11 (`std.path`, oracle 0 mismatches on 5 targets, verify ok on Ubuntu and Docker; bars: see Path utilities line); S28 closed with U1 | 2 / 2 | - | small |
| 26 | `eprint` one write per line (a bug, not a missing item: `emit_eprint` in `compiler/rt.zt` writes the text and the newline apart, so lines of concurrent tasks interleave; found by [desktop-shell](notes/desktop-shell.md) 16.6, opened 2026-12-10) | 0 / 0 | - | small |

## Goal 3: speed and resources

See [performance-goals](performance-goals.md). The program tasks add a measured check of agent-written code:
`bench/program_resources.zt` rebuilds one passing agent solution per task and language from run 125, runs it on the
task's large input once, and compares it with the reference solutions (exit codes are shown in `results/run125-resources.md`; macOS host, one run at a time under `nice`,
other sessions loaded the machine, so treat differences under 20% as noise).

| Task (large input) | Zontan agent / reference | Go agent / reference | Python agent / reference |
|---|---|---|---|
| 019 orders (20000 files) | 0.47 / 0.45 s, 5 MB | 0.49 / 0.48 s, 12 MB | 0.54 / 0.56 s, 21 MB |
| 020 log stats (2M lines) | 0.92 / 0.75 s, 35 MB (was **63.7** s) | 0.46 / 0.42 s, 42 MB | 1.48 / 1.67 s, 44 MB |
| 021 fetch (2000 items) | 0.23 / 0.23 s, 2 MB | 0.28 / 0.29 s, 18 MB | 0.39 / 0.36 s, 25 MB |
| 022 kv server (5000 requests) | 0.48 / 0.52 s, 2 MB | 0.56 / 0.57 s, 16 MB | 0.54 / 0.72 s, 18 MB |
| 023 batch (16 x 2M steps) | 0.07 / 0.07 s, 1 MB | 0.03 / 0.03 s, 4 MB | 3.45 / 1.24 s, 18 MB |

Wall seconds and peak RSS of the parent process. 019 exits 1 by design (about 2% of the large input's files are
invalid). In 023 the Python agent ran the jobs serially (CPU equals wall, 3.45 s); the reference uses a process pool.

Finding: agent-written Zontan matches or beats Go in time and uses 2-10x less memory on 019, 021, 022 and 023. 020
was the exception: the agent's natural form, `groups = groups.insert(key, groups.get(key).push(x))` on a map of
lists (or a map of structs holding a list), copied the list on every push and was quadratic, 84x slower than the
reference. A performance target must not depend on a rule the writer has to know, so the compiler now takes the
value out of the map slot when the map is only written back under the same key (`compiler/map_takes.zt`, see
docs/optimizations.md "Map value takes"): the agent solution runs in 0.92 s against 0.75 s for the reference (Go
0.48 s; the remaining gap is in both Zontan programs, not in the agent's form).

## Goal 4: faster than C/C++, Rust and Go

### How it is measured

`bin/zontan run bench/perf/resources.zt` (method in [direction](direction.md) §1, tables in
[bench/perf/README](../bench/perf/README.md#zontan-cc-rust-and-go-2026-11-21-goal-4-baselines)). Per program, Zontan
against the **best** of five baselines built in the same linux/arm64 container: C/C++ with clang -O2 (glibc dynamic and
static; C for scalar programs, C++20 with the STL for strings, maps and sorting), Rust `-C opt-level=3` (musl static and
glibc dynamic) and Go. Every port is the same algorithm as the Rust program, std (and POSIX sockets) only, written the
way an experienced engineer writes it first; outputs are checked equal. Ceiling columns (clang -O3 and rustc, both for
`apple-m4`) are recorded and never gated. Scenarios compare with the best of C/C++ (threads), Rust and Go. arm64 only.

### Targets and today's value

All rows: measured 2026-12-02 (main 991fc3f, M4 Pro, best of 3, linux-arm64 container on Colima with 6 CPUs) with
the Zontan programs at `ZONTAN_CPUS=1`; full tables, the table of Zontan on every core and a best-of-7 check of the
programs near a bar are in [README](../bench/perf/README.md#goal-4-release-measurement-2026-12-02-main-991fc3f).
Ratios are Zontan / best; lower is better.

| Dimension | Target | Now | Over target |
|---|---|---|---|
| Time, 17 programs | geomean <= 1.00x; every program <= 1.25x; every program over 1.10x explained below | geomean 0.97x best (0.89x C/C++, 0.88x Rust, 0.56x Go); with `stats` as the 18th 0.98x | http 1.31x, grid 1.29x (1.24x best of 7), stats 1.27x (over 1.25x); tokenize 1.22x, json 1.20x, fannkuch 1.19x, http_server 1.19x, group_by 1.13x (over 1.10x) |
| CPU time, 17 programs | as time | geomean 0.97x best (0.89x C/C++, 0.88x Rust, 0.47x Go); with `stats` 0.98x | http 1.32x, stats 1.27x (over 1.25x), grid 1.25x (on the bar); tokenize 1.24x, http_server 1.24x, json 1.20x, fannkuch 1.19x, group_by 1.13x (over 1.10x) |
| Peak memory, programs over 5 MB | geomean <= 1.00x; every program <= 1.50x | geomean 0.78x best (0.72x C/C++, 0.66x Rust, 0.58x Go); with `stats` 0.80x | none (ledger 1.41x and group_by 1.38x against C++) |
| Startup (hello) | <= best static binary | 0.085 ms (Rust musl 0.104, C static 0.113, C dynamic 0.172, Go 0.494) | none |
| Binary size, stripped | <= 0.5x the smallest static baseline | 128-320 KB (hello 128 KB, http 256 KB, http_server 320 KB against Rust musl 516 KB = 0.62x) | http_server 0.62x, http 0.50x |
| Build time | every program <= 0.1 s | 0.09-0.15 s (clang 0.03-0.58 s, rustc 0.07-0.28 s, go 0.06-1.82 s); self-build 6.27 s, 609 MB peak | http, http_server, json_std 0.15 s, json 0.13 s, word_freq 0.12 s, group_by, ledger, nbody, report, spectral_norm, tokenize 0.11 s |
| Streaming: wordcount 2 GB, copy 2 GB | <= best | wordcount 6.75 s = 0.66x (Rust 10.23 s); copy 1.79 s = 1.01x (C 1.77 s) | copy 1.01x |
| Integer loop: Collatz on one core | <= 1.25x | 0.49 s = 1.14x (C 0.43 s) | none |
| Server: 1000 keep-alive connections, 2 cores | requests/s >= best, p99 <= 1.25x best, idle <= 10 MB | server 431k requests/s = 0.87x C (492k), p99 5.18 ms = 1.98x C (2.61 ms), idle 0.4 MB; kv_server 418k = 0.99x Rust (422k), p99 5.35 ms = 1.92x C (2.79 ms) | requests/s, p99 |
| Fanout: 1000 concurrent GETs | CPU and peak <= 1.25x best | CPU 0.10 s = 1.11x (C 0.09 s; 0.01 s resolution), peak 66 MB = 1.74x (Go 38 MB) | peak |
| Task spawn + wait | <= 1.25x the fastest thread spawn | 40 us (C 40 us) = 1.00x; 33 us with a 200 MB heap (C 36 us) = 0.92x; goroutines under 1 us are reported, not gated | none |
| Memory after a burst | <= 10 MB kept 1 s later | 0 MB (Rust musl 2 MB, C 136 MB, Go 139 MB) | none |

Re-measured 2026-12-05 for release 0.2 (main 82b3d5bf, programs only, same container, best of 3; [README](../bench/perf/README.md#goal-4-for-release-02-arm64-and-x86-64-2026-12-05-main-82b3d5bf)): time and CPU over the 17 programs 0.96x, peak over 5 MB 0.80x; with the three gate-5 shapes (`calls`, `bytecode`, `parser`) as programs 18-20, time 1.07x. Over 1.25x: bytecode 2.72x, calls 2.05x, `http_server` 1.72x (VM row), parser 1.39x, http 1.34x, stats 1.27x; grid 1.19x. The same programs on the x86-64 host: 1.35x over the 17, 1.52x over every row, peak 0.81x (Missed bars rows "Time and CPU on x86-64" and "Peak memory on x86-64"). The other rows of the table are not re-measured.

Other scenarios of the same run (reported, no bar in this table): hub (1000 clients, 10 s) 2.05 us per delivery against
Go 2.22, p99 240 ms against Go 26.8 ms, peak 169 MB against 38 MB; parallel Collatz sum 3.55x on 4 cores (C 3.38x, Go
3.33x), list form 0.72x with 4 chunks (the natural `ZONTAN_CPUS` form 3.45x); `run_loop` 169 us, `run_capture` of 100 MB
0.13 s (Rust 0.07 s); TLS handshakes 0.45-0.70x Go; https cases 0.49-1.00x Go wall. The Zontan AEAD cells of the `tls`
scenario were not produced.

The ceiling flags change little: ceiling / best is 0.93x-1.09x per program (hello 1.17x of a 0.4 us base), so no
program asks for a vectorizer yet. Zontan's time geomean against the ceilings is 0.98x.

What the C/C++ column changed: it is the best on http (C++ 0.300 s; Rust glibc 0.368 s), http_server, grid (C `calloc`
rows), interp, ledger and the server scenario (thread per connection, 400k requests/s); it loses wherever
`std::unordered_map` is hot (word_freq 0.59 s, wordcount 18.4 s against Rust 10.2 s, tokenize 1.5x Rust) and on nbody
at -O2 (0.315 s; 0.231 s at -O3). Zontan's ratio rose from 1.07x (best of Rust and Go) to 1.11x; grid (1.63x) and copy
(1.45x) are new gaps, http grew from 1.75x to 2.22x.

### Gap list, ordered

Profiles from `zt-perf` (perf in the container) on the measured sizes. The order is the order of
[direction](direction.md) §7 item 5: ratio first, then how often agent programs take the path, then cost. Each item is
one session on main: profile again, fix, A/B, numbers here. Items 11-13 (2026-11-23, from the probes of direction §6.5)
keep their numbers; their place in the order is §7 item 5's: 11 and 12 after 2, 13 last. Item 14 (code size, not
time) comes after them.

1. **HTTP client path**: done 2026-11-22, http 2.22x -> 1.45x C static, http_server CPU 1.48x -> 1.30x (A/B in one
   container: 0.640 s -> 0.422 s = 0.66x; no other bench moved by more than noise). Three changes, all in the compiler
   and std: `s.split(sep)` whose only uses are `[k]` with constant `k` becomes `split_prefix(s, sep, max k + 1)`, which
   stops after the last needed piece and keeps the list, so an index past the end aborts with the same message and
   trace (pass in `compiler/split_loops.zt`); `find_text`, `split_text`, `byte_index` and std.net's `next_line` find
   the first byte with `scan_byte` (8 bytes at a time) instead of a call per position; std.net compares header names
   and URL schemes case-insensitively in place (`same_folded`, `folds_to`) instead of lowering copies, its duplicate
   `ascii_lower` is gone and `token_byte` is a 128-bit table. Remainder, explained: the kernel is about half the time
   and equal to C (2 `sendto` + 2 `read` per round trip in both); of the user half, `lower_text` is 14% (`line.lower()`
   in the program and the response's header keys: `shifted_case` fills an `Int` list then copies it into a `Str`), the
   pieces `split` still copies in the program's `head_end` and `content_length` 15%, `concat`/`copy_bytes` 11% (the
   request text, `reply`, `text += read(...)`), `http_target` 7%. Next lever if http comes back to the top: an ASCII
   case routine in the runtime (8 bytes at a time, straight into the new `Str`; every `.lower()`/`.upper()` gains).
   Part 2 done 2026-11-24, http 1.45x -> 1.25x (0.430 -> 0.374 s): that ASCII case routine (`rt.ascii_case`), 16-byte
   `copy_bytes`, and std.net request paths without temporaries (optimizations.md "ASCII case routine and request
   building"). It sits on the 1.25x bar, within noise; the rest is slice copies against C++ `string_view`, the next
   lever being view slices (design-level, not started).
2. **JSON**: done 2026-11-23, json 1.66x -> 1.19x and json_std 1.80x -> 1.04x Rust glibc (wall; json cpu 1.21x;
   peak 0.58x of Go). Six parts, all in the compiler, std and runtime: std.json writes into one growing `Writer` buffer
   and `str_cmp` is inline (part 1); the map entries view (part 2, optimizations.md "Map entries view"); text
   destinations (part 3, optimizations.md "Text destinations": json's recursive `render` appends into the caller's
   text through `.into` twins); `rt.scan_escape` and inline-word `put_str` (part 4, "Escape scan and inline puts");
   char lists in struct fields (part 5, "Char lists in struct fields"; peak 291 -> 192 MB); page-local free lists and
   in-place constant appends (part 6, "Page-local free lists", "Constant appends"; A/B json 0.823, json_std 0.821,
   report 1.019). Remainder, explained: json's own `render` builds every node's text through a frame per node and a
   chain of tag tests (one extra forwarding frame per array item in `render.lambda1.into`), and its `expect` tests
   whitespace per char through `char_at` and compares one-char `Str`s. Next levers if json comes back: version
   functions on `len(view) == 0` when a `List[Str]` parameter is a view argument (byte `is_space`, byte compares
   against a literal), and inline the forwarding `.into` wrapper.
3. **Integer ranges in loops**: done 2026-11-23, pipeline 1.55x -> 1.14x and tokenize 1.63x -> 1.41x Rust glibc
   (wall; A/B in one container, best of 7: pipeline 0.759, tokenize 0.947, ledger 0.943, the rest within noise).
   The old diagnosis (ranges lost through `mut` struct fields) was wrong: `next` is inlined into `generate` and `Rng`
   is scalarized before the range pass, so the LCG `state` is a loop block parameter. The cause was widening, which
   sent a growing loop parameter straight to `INT_MIN`/`INT_MAX` and lost `[0, 2^31)`. Widening now jumps to
   landmarks taken from the function's constants, and `x % 2^k` of a non-negative `x` is one `and`
   (optimizations.md "Widening landmarks"): every multiply and add in pipeline's `generate` is unchecked, `% 2^31` is
   an `and`, `/ 65536` an `asr`. Self-build time unchanged. Collatz cannot be bounded by ranges; it stays gap 12.
   tokenize's remainder is item 4.
4. **tokenize remainder**: done 2026-11-23, tokenize 1.41x -> 1.27x Rust glibc (wall; CPU 1.23x; peak 110 -> 81 MB =
   0.76x Rust; A/B best of 7: tokenize 0.856, json_std 0.912, the rest within noise). The keyed sort is gone:
   `map_order` for `Str` and `Int` keys is an LSD radix sort over one 64-bit word per key in the runtime, 11-bit digits
   from 65536 keys (optimizations.md "Slot-order map sort"); the 550k-key map loop 55 -> 16 ms. Remainder, explained:
   `generate` is about 19 ms behind Rust (branch mispredicts per piece on the random kind), and `e.key.len()` through
   the slot permutation costs about 6 ms of cache misses on heap keys. Next lever: `List[Str].sort()` and
   `List[Int].sort()` on large lists through the same slot order and one permute.
5. **grid** (1.23x C, was 1.63x; 1.22x CPU, peak 1.06x). Part 1 done 2026-11-23 (optimizations.md "Counted pushes,
   carried-last min/max, zero-skipping clone"): min/max from homes, carried-last min/max, counted pushes and the
   zero-skipping clone took edit_distance 109 -> 63 ms (C 46) and the zero table 88 -> 17 ms (C 50). Part 2 done
   2026-11-24 (optimizations.md "Safe-limit loop splitting"): counted inner loops run a check-free clone up to
   `min(bound, len(x) - c)`; edit_distance 65 -> 56 ms, the LCS table 139 -> 133 ms (user 74 -> 68, C 41).
   Remainder: the LCS table's user time (the take/put-back of row `i`, the `a[i - 1]` load per cell) and
   edit_distance's two stack spills. Next lever: hoist loop-invariant loads out of the clone and keep the carried row
   value in a register.
6. **Line copy** (copy 1.45x C++): done 2026-11-24. The concatenation was already in place, so the two-puts plan was
   void; the gap was `map_err` callbacks and `Result` values made to be tested. Known callbacks, fast-path splicing,
   side cloning and an inline stream status check ([optimizations](optimizations.md) "Known callbacks, fast paths,
   side cloning, inline stream status") leave `file_write -> tag -> branch -> +1` in the loop. Container: 200 MB copy
   0.22 s vs C 0.21 s (1.05x), 2 GB 2.58 s vs C 1.86 s (1.39x, disk-bound run, wall; CPU 2.30 vs 1.84 s = 1.25x).
   Remainder: the two per-line copies and the ASCII scan. All programs A/B against 9bf926f within noise (ledger +6%,
   json_std +3%).
7. **Servers and concurrent units** (server 0.70x C++ requests/s, idle 105 MB; fanout 2.9x CPU; spawn 64-975 us;
   http_server 1.48x CPU). Process per task and per `serve` worker: kernel scheduling dominates the http_server profile
   (`finish_task_switch`, wake-ups) after header parsing. The `CLONE_VM | CLONE_VFORK` start is done (step 1, 2026-11-23:
   `run_loop` with a 200 MB heap 1035 -> 165 us in the container, 1.09x Rust, 0.83x Go; macOS `posix_spawn` 0.82x Rust;
   x86-64 stays a fork, [process](process.md) §8-9); item 1 cut the parsing share (CPU 1.48x -> 1.30x). D1 is decided
   (2026-11-23, [d1-threads](notes/d1-threads.md), [direction](direction.md) §6.4): tasks become threads with one heap
   per task, in eight stages. Estimates (§5 there): spawn about C's pthread at any heap size; server 380-410k
   requests/s (0.95-1.03x C++), idle about 1 MB; fanout CPU 1.1-1.4x, peak 1.6-2.2x Go after the threads stage and
   1.2-1.35x after compact task heaps (stage 8); http_server CPU 1.1-1.2x.
   D1 stages 1-6 done, numbers 2026-11-25 ([d1-threads](notes/d1-threads.md) §11): spawn met (0.80-0.91x C), idle met,
   fanout CPU 1.29x (near bar), http_server 1.14x wall / 1.28x CPU C. Open: server requests/s 0.79-0.93x C and p99
   3.8-4.0x C (follow the http request path, gap 1), fanout peak 3.2x Go (stage 8), held-connection memory 114 KB per
   connection task (1000 idle connections 114 MB = 2.6x C), burst 102 MB (was 63 MB; not yet explained).
8. **Memory**: ledger 1.41x and group_by 1.38x peak against C++ (`std::string` keeps up to 15 bytes inline and
   `std::unordered_map` nodes are exact-size; not profiled), burst keeps 63 MB (Rust musl 2 MB: Zontan's size classes
   never return pages).
9. **Build-time values** (the ECDSA motivation is gone: sources S2 replaced the port, P-256 / P-384 / P-521 verify now 0.4-0.55x of Go; the general lever stays; was P-256 10.2x Go, P-384 4.0x; [port limits](port-limits.md) §1 "Signature
   verification"). About 40% of each verify recomputes a constant from constants on every point operation
   (`p256_b()` decodes B through `SetBytes`); Go computes it once with `sync.OnceValue`, C and Rust with `const`
   evaluation. A probe with B as a literal: P-256 340 -> 205 us, P-384 1230 -> 697 us. Fix in the compiler: a call to
   a zero-argument function that only computes from constants is evaluated at build time into read-only data (L2), so
   agent programs that build lookup tables or parse constant text in a helper get it too.
10. **Small structs returned in registers** (the ECDSA motivation is gone after S2, whose generated code avoids the structs; the lever still serves agent code; T2 profile: allocator and reference counts 30% of P-256 verify and 18%
    of P-384 after item 9). Each fiat field function returns a 4- or 6-word struct in a fresh heap block that its
    caller frees one operation later. Structs of at most 8 scalar fields are already inline in lists
    ([inline structs](inline-structs.md)); returning them in x0-x7 (and passing them in registers) removes the block,
    which also serves agent code that returns small records (points, ranges, pairs) from helpers.
11. **List-shaped loops** (`bench/perf/limits/stats.zt`, macOS, 1M items x 300 rounds; ratios to the best of C -O2,
    Rust and Go, and to C with its vectorizer and fusion off). `range(0, n).map(fn(i) { fs[i] * a + gs[i] })` is
    25.5x the best (Go 1.98x): `rt.range` builds the index list, the lambda becomes a heap closure and `rt.list_map`
    calls it through `blr` per element (optimizations.md "Deferred: prelude calls with function arguments" and
    "Deferred: loops without lists"); in variants on 10k-item lists (30k rounds) `fs.map(fn(f) { f * a + 1.0 })` alone
    is 8.5x scalar C and the same loop written with `push` about 13x, and at 1M items the 8 MB list allocated per round
    is faulted in again each time (296k page reclaims against C's 1.7k). Scalar code against scalar C: `filter(even).len()` 2.0x (`x % 2` by division, gap 12),
    `map(fn(x) { x * x }).sum()` 1.9x (the multiply's check), the max loop 1.6x, Int `sum` 1.2x. First step done 2026-11-23: `bench/perf/stats` (1M items, 100 rounds of eight loops: Int sum, map+sum,
    max loop, filter+len, filter kept as a list, Float dot, `range(0, n).map`, `fs.map`) joins the goal-4 programs;
    baseline in the container 1.563 s = 4.87x C -O2 (0.321 s; Rust 0.620 s, Go 0.637 s, ceiling 0.309 s). Profile: the
    kept filter 30% (`filter` helper's push loop, the lambda, its thunk), `rt.list_map` + lambdas + thunks + `rt.range`
    25%, page faults about 7%. Step 2 done 2026-11-23: lone `map`/`filter` with a lambda and `range(a, b).map` become
    per-site loops with the lambda inlined (optimizations.md "Lone map and filter stages"); stats 1.578 -> 0.976 s in
    the container A/B, peak 39 -> 31 MB. Step 3 done 2026-11-23: a scalar `filter` fills an unfilled list without a
    branch and `take`s its length, scalar `map`/`range(a, b).map` write into `unfilled_list(n)`, and the runtime keeps
    freed large blocks of recycled size classes (optimizations.md "Lone map and filter stages", performance-goals.md
    large blocks); container A/B 0.912 -> 0.445 s, peak equal. `resources.zt stats`: 0.432 s = 1.35x C static
    (0.321 s), 0.72x Rust, 0.71x Go, peak 31.9 MB = 1.03x C; on macOS `range(0, n).map` 1.328 -> 0.165 s. Left: the
    overflow checks, the user's bounds checks and the per-iteration stack-depth check of inlined leaf loops (profile:
    main 34%, range_map 14%, filter_len 13%, map_sum 13%, filter_each 12%); the rest of the gap to C's 0.32 s is its
    vectorizer (direction §7 item 8), which comes after gap 12.
12. **Collatz codegen** (2.33x C in the container, 2.21x on macOS), explained by the probes of direction §6.5: `x % 2`
    computed by a division 1.22x, `x / 2` with its sign fix-up 1.03x, the checks as emitted 1.19x (`mul` + `smulh` +
    `cmp` for `3 * x`, `adds`/`b.vs` twice), branches where clang selects 1.47x. Plan, no rule change: `x % 2^k`
    compared with 0 as a bit test (`band`; any `x % 2^k` as `and` plus the sign fix-up); `x / 2^k` as `asr` when the
    low bits are known zero (here from the dominating `x % 2 == 0`); `3 * x` as `add x, x, lsl 1`; the checks of an
    affine chain `a * x + b` with constant `a`, `b` fused into one range test on `x` computed exactly from the chain;
    a diamond whose arms are small and pure if-converted into a select, the arm's fused check ANDed with the arm's
    condition into one rarely taken branch whose cold path re-runs the arm with its checks, so the message and trace
    are exact. `bench/perf/limits/collatz_select.c` is that shape in C with Zontan's checks: 1.07x unchecked C
    (checked C with branches 1.28x). Target <= 1.25x. Done 2026-11-23 (optimizations.md "Guarded if-conversion"):
    bit tests, `shr` for known multiples, guarded select whose cold path is the original diamond (no `ccmp`: the guard
    tests the base range for both arms), shift-add multiply, `csinc`. macOS 0.916 -> 0.54 s = 1.25x clang -O2 (runs
    of the day 1.19-1.26x; C select prototype 1.13x); container 0.98 -> 0.55 s = 1.31x the recorded C 0.42 s, faster
    than gcc 14 -O2 there (0.61 s, branches). The other programs are unchanged (A/B within 3%, outputs equal). Part 2
    (`tst` for the parity compare, taking the `and` off the loop's critical path): macOS 0.503 s = 1.08x clang -O2
    (below the C select prototype's 1.09x), container 0.516 -> 0.464 s = 1.10x C; other programs within 2%. Gap closed;
    loop rotation stays unneeded.
13. **Math routines** (`bench/perf/limits/math.zt`, 40M calls): `exp`, `sin`, `cos`, `log`, `atan2` were 3.22x, 2.76x,
    3.05x, 2.36x, 2.09x Go; against Go built with fusion off, which runs the same algorithm, 2.0-3.1x. Fusion itself is
    1.02-1.19x of Go and stays out (direction §6.5). Step 2 done 2026-11-24 (bench/perf/README.md "Math routines"):
    the root cause was that the runtime program got no optimizing passes, so no helper was inlined and `octant_of`'s
    struct went to the heap (optimizations.md "Runtime pipeline"); `exp` scales by 2^k with one multiply instead of
    rewriting the exponent through integer registers at the end of its chain; `octant_of` is a leaf, `is_nan` and
    `is_infinite` are float compares; float constants are adrp + ldr loads (optimizations.md "Float literal loads").
    All five 1.77 -> 0.87 s: 1.19x, 1.37x, 1.45x, 1.31x, 1.44x Go, 1.12-1.24x Go fusion off except atan2 1.40x;
    outputs bit-identical. Left: `to_int` range checks on bounded values (2-3%), atan2's call chain (merging it moved
    nothing), then [sources](sources.md) S7 writes the routines for evaluation without fusion.
    S7 M5 (2026-11-24): new routines without fusion, correctly rounded to 0.8 ulp: all five 1.34x Go on macOS, 1.04x in the
    container (1.97x and 1.73x C and Rust libm); against the port exp and log 0.87-0.89x, cos 1.06-1.08x and atan2
    1.11-1.13x (merge condition missed, user decision). Compiler gap against the same algorithm in C: 1.27-1.67x
    macOS, 1.37-1.77x container, atan2 worst (note §8). Open follow-ups: straight-line float code (the atan2 chain),
    a compiler `--coverage` mode so mutants on unexecuted lines are skipped, and a Zontan port of the oracle and
    mutant runners (needs std bignum/decimal).

14. **Struct-threaded code size** (2026-11-24, sources S7 walk, [s7-runtime](notes/s7-runtime.md) §8 W3): the new
    file-scope walk threads one `Walk` struct through small helpers, each returning an updated copy. `scope_read.zt`
    with `--allow-read=./tree` is +17,064 B `__text` on macOS (279,248 -> 296,312, +6.1%) and +17,048 B `.text` on
    linux-arm64 (+6.4%) against the Go port it replaced; the walk functions are about 24 KB against the port's
    13.9 KB, for the same verdicts and equal or better time. Profile (symbol deltas): every helper that returns a `Walk`
    stores a field through a uniqueness check plus an inlined `rt.clone` path that retains each pointer field (37 clone
    sites, 272 retain sequences before the std-shape levers), and every early exit drops all live values on its own
    (`quick_base`, 10 lines, is 2,368 B with 30 `drop` and 10 `rt.free` calls); small callees are inlined with those
    paths. Levers, in the compiler: one outlined clone-and-retain per struct type instead of one inlined per site;
    one uniqueness check for consecutive field stores to the same value; exits that share one drop sequence. Agent
    code written in the same state-passing style gains the same. Target: the walk below the port's size.

15. **Reference counts in json, http, http_server** (2026-11-28, [asm-speed](notes/asm-speed.md) §10): rc costs 19-41 ms
    per row (json 19, http 41); not staged, needs its own design. 2026-12-02: also fannkuch (11 ms inline around a call
    whose argument list is cloned on the heap each time, 22 ms against C's 10 ms stack copy) and group_by (about 15 ms
    net of `free`).
16. **Register allocation across calls** (2026-11-30, [s4-aead-x25519](notes/s4-aead-x25519.md) §8.5, §8.7): a struct
    returned in x0-x7 and passed on to the next call is stored and reloaded instead of staying in registers, and in leaf
    functions the allocator keeps about 17 registers for a 25-value live set (x9-x16 are held as codegen temporaries).
    Profile `encrypt4` and `sub_planes` in `std.tls_cipher`. AES-GCM reference 1.02-1.20x Go purego until fixed (miss
    accepted for S4 by the user, 2026-11-30). The fix belongs to the asm-speed thread
    ([asm-speed](notes/asm-speed.md)), frozen by the 2026-11-28 focus order; not started.
17. **Loop register spills and carry scheduling** (2026-12-01, [s4-aead-x25519](notes/s4-aead-x25519.md) §8.1): a loop
    with about 24 live words keeps the loop-carried values in registers and spills the loop invariants (pointers,
    bounds) instead; the ChaCha20 block keeps 4 of 16 state words on the stack. A carry consumer (`adcs`) should be
    scheduled next to its producer (`adds`) so the carry is not materialised between them (Poly1305 4.94 -> 3.75 ms by
    hand). Same thread as item 16.
18. **Idiom pass after CSE** (2026-12-01, [s4-aead-x25519](notes/s4-aead-x25519.md) §5.1): run the rotation idiom pass
    after CSE too, so agent code that writes `bor(shl(x, n), ushr(x, 32 - n))` with an unbound `bxor` still gets the
    rotation; today `bxor` must be bound by `let` first (ChaCha20 500 -> 1,006 MB/s).
19. **`le32` of a `Bytes` at a constant offset** (2026-12-01, [s4-aead-x25519](notes/s4-aead-x25519.md) §8.1): compiles
    to the checked runtime path (`runtime.bytes_int_problem`, `runtime.bytes_int_at`, reference-count traffic) where
    `le64` does not; 11 reads cost the 64 B row about 55 ns.
20. **Struct split per caller** (2026-12-01, [s4-aead-x25519](notes/s4-aead-x25519.md) §8.2): one caller that holds an
    `F25519` in a list, closure or nested struct makes every `f25519_*` take pointers to boxes (field mul 17 -> 12 ns
    chained). One unsplit caller should cost that caller a copy, not every caller the split.

Under 1.10x, no action: fannkuch 1.09x (Go), report 1.05x, group_by 1.02x, nbody 1.00x.

P1 std eval (2026-11-23, Large, 2 runs per task, after f12f37a; `bench/results/run-p1std-a.jsonl`, `run-p1std-b.jsonl`): 002-parse-money zontan 2/2, 2/2 first attempt, 1824 output tokens per pass (168 thinking) vs python 1682 (132); 007-csv-report zontan 2/2, 5012 (1438) vs python 3514 (778); 024-batch-run zontan 2/2, 3805 (342) vs go 6668 (2253), 0.57x Go output, 0.15x Go thinking. No new std gap surfaced.

P1 syntax eval (2026-11-23, after a73de3c, Small effort low, 2 runs per task; `bench/results/run-p1syntax-small.jsonl`, `run-p1syntax-small-go.jsonl`; not comparable with the large lines): zontan 24/24 passed, 24/24 on the first attempt over 12 tasks (001 003 006 008 009 012 014 015 019 020 023 024), 17430 output tokens per pass (10745 thinking), 1.2 check calls. On the four tasks Go supports (019 020 023 024): zontan 9955 output (5348 thinking) vs go 6808 (3037), 1.46x output, 1.76x thinking; go 8/8, 8/8 first attempt. No task needed a retry, so the new diagnostics (E0119, E0120, E0101, E0009, E0248) were never the deciding factor; thinking tokens stay the open gap.

Where the thinking goes (2026-11-23, Small low, `bench/results/run-thinking-a.jsonl`, details in
[bench/README.md](../bench/README.md#where-the-thinking-goes)): the harness now records thinking summaries (one
paragraph per about 250 tokens). On 006 008 009 012 014 015 019 024 zontan thinks 15313 tokens per episode against
Python 7658, and the extra is code drafted inside the thinking before the first `check` (660 vs 215 drafting
paragraphs over 16 episodes; design and task reasoning 330 vs 278), while the final code is only 1.2-1.5x longer.
A SPEC paragraph telling the agent to write the code once in the file (`ablations/write-once.md`, 24/24 passed)
changed nothing (15724 thinking, 41.2 drafting paragraphs per episode in both), so it is not adopted. Rule questions
the summaries name: prelude/type/variant name clashes (§1; one 012 run redrafted the whole file over it), lambdas
reading `let mut` variables, a wrong belief that `mut` parameters do not exist, or-patterns, `Int` overflow in
hand-written number parsers.

Thinking gap, names ablation (2026-11-23, [bench/README.md](../bench/README.md#where-the-thinking-goes)): a SPEC that
allows reused prelude, built-in and variant names left drafting before the first check at 40.0 paragraphs per episode
(41.7 before) and total thinking at 15668 (15560), and all 6 episodes of 012 and 014 still draft twice. Names are not
the lever; the second pass is a drafting habit, not a rule check.

Thinking gap, Go control (2026-11-23, [bench/README.md](../bench/README.md#where-the-thinking-goes)): 028-tiny-run, 3
episodes per language, all pass first try: thinking Zontan 27345 / Go 14480 / Python 12693, drafting before first check
82.0 / 35.7 / 25.7. Zontan drafts the whole program twice in 3/3 episodes (Go 1/3, Python 2/3); each Zontan pass is also
longer (40-50 paragraphs vs 20-30). The gap is real on a task Go can run, so it is not an artifact of the Zontan-only
tasks.

Thinking gap, patterns lever (2026-11-23, [bench/README.md](../bench/README.md#where-the-thinking-goes)): the
`patterns` topic went unread after the docs split (0 `doc` calls on 012, 014, 028). Put back into `SPEC.md` as §13 it is
adopted by the agents but moves 012 + 028 thinking only -6.7% (z = -0.32, 3 runs per task) with no drop in drafting; a
sentence pointing at `zontan doc patterns` is never followed. Final 028 code is 1.1x Go's, so the 1.9x thinking is
deliberation per drafted line, not code length. No documentation lever is left for the drafting gap; neither variant
is adopted.

Thinking gap, model check (2026-11-23, [bench/README.md](../bench/README.md#where-the-thinking-goes)): Mid low on 028, 3 episodes per language, all pass first try: thinking Zontan 4773 / Go 772 (6.2x, Small 1.9x), drafting before first check 11.7 / 0.0. The gap holds across model sizes; it does not shrink with a stronger model.

### Missed bars

Every bar below is missed in the 2026-11-27 or 2026-12-02 numbers or in the cited note. Release 0.1 needs every row decided, not
every bar met ([direction](direction.md) §8, gate 5). Decision column: `open` means the user has
not decided on that row; a row not marked `open` is worked on, a bug being fixed, to be measured first, or accepted with the cause the cited note records; the 2026-12-02 measurement added the `open` rows. Rows marked (note) are taken from the note, not re-measured here.

| Bar | Target | Value today | Recorded in | Decision |
|---|---|---|---|---|
| Time and CPU, grid | <= 1.25x best | 1.29x and 1.25x (best of 3), 1.24x and 1.25x (best of 7), 2026-12-02; 1.24x and 1.19x on 2026-11-28 | [README](../bench/perf/README.md#goal-4-release-measurement-2026-12-02-main-991fc3f) | accepted by the user 2026-12-02: on the bar; best C got faster (0.156 -> 0.14 s) more than Zontan (0.193 -> 0.18 s) |
| Over 1.10x without an explanation | every program over 1.10x explained | fannkuch 1.19x, group_by 1.13x, http_server 1.19x wall and 1.24x CPU (2026-12-02) | [README](../bench/perf/README.md#open-rows-of-the-release-measurement-profiled-2026-12-02) | accepted by the user 2026-12-02 with the measured cause: Zontan unchanged since 2026-11-28 (A/B 1.01x), the baselines moved with the VM (identical C binary 146 -> 125 ms). fannkuch: heap clone of the list per `count_flips` call + rc (about 33 ms against C's 10 ms stack copy); group_by: sort 72 ms against `std::stable_sort` 60 ms + rc 15 ms; http_server: 4x in every language is the 6-vCPU VM, Zontan's extra is user time in the std HTTP path on both ends |
| Server requests/s, 1000 keep-alive | >= best | server 0.87x C, kv_server 0.99x Rust (2026-12-02; on 2026-11-27 server 1.00x C, kv_server 0.99x C) | [README](../bench/perf/README.md#goal-4-release-measurement-2026-12-02-main-991fc3f) | accepted by the user 2026-12-02 with the measured cause (the allocation fix of the p99 row, after 0.1): three more rounds give 0.82-0.94x best on both scenarios; Zontan is CPU-bound, 1.11-1.30x C CPU per request, all user time; cause as the p99 row ([d1-threads](notes/d1-threads.md) §14), [README](../bench/perf/README.md#open-rows-of-the-release-measurement-profiled-2026-12-02) |
| Streaming copy, 2 GB | <= best | 1.79 s = 1.01x C (1.77 s), 2026-12-02; 0.93x on 2026-11-27 | [README](../bench/perf/README.md#goal-4-release-measurement-2026-12-02-main-991fc3f) | accepted by the user 2026-12-02: 0.02 s on a disk-bound run, cause not analysed |
| Build time, six more programs | <= 0.1 s | nbody, spectral_norm, tokenize, report, group_by 0.11 s (word_freq 0.12 s), 2026-12-02; not over the bar in the accepted row below | [README](../bench/perf/README.md#goal-4-release-measurement-2026-12-02-main-991fc3f) | accepted by the user 2026-12-02: 0.01-0.02 s over, cause not analysed |
| Time and CPU, http | <= 1.25x best | 1.30x and 1.30x (one core, 2026-11-28); 1.31x and 1.32x on 2026-12-02 (1.34x best of 7) | this goal's table, gap 1 | accepted 2026-11-28 with the gap-1 explanation (HTTP client path) |
| Time and CPU, stats | <= 1.25x best | 1.26x and 1.25x (one core; 1.40x CPU on 2026-11-27, 0.73x wall with D2 on); 1.27x and 1.27x on 2026-12-02 (1.25x best of 7) | this goal's table | accepted 2026-11-28 with the gap-list explanation (item 11, list-shaped loops) |
| Time and CPU, http_server, pinned to 4 CPUs | <= 1.25x best | 1.26-1.37x wall, 1.45-1.48x CPU (three rounds of best of 7, 2026-12-03; the unpinned release run gave 1.19x and 1.24x) | [README](../bench/perf/README.md#open-rows-of-the-release-measurement-profiled-2026-12-02) | accepted by the user 2026-12-03: Zontan's extra is user time in the std HTTP path on both ends, the cause of the server rows; the allocation fix is after 0.1 |
| Server p99, 1000 keep-alive | <= 1.25x best | 7.8-9.7 ms = 2.0-3.0x C (server), 8.67 ms = 2.6x C (kv_server), main 71563a9, 2026-12-02 (5.29 ms = 1.54x C on 1350ca2 was a good run: that compiler gives 7.4-7.7 ms today); with wrk unsaturated on 4 cores p50-p90 1.12-1.18x C, p99 VM noise | [d1-threads](notes/d1-threads.md) §14 | accepted 2026-12-02 after the profile session: latency follows CPU per request in this closed loop; zt's HTTP path costs 0.85 us more user time per request (2.7x C's user, 1.2x total; allocations in `read_request` / `write_response`), and the two-core wrk saturates on C only, hiding C's queueing; no regression, no starvation, same system calls and switches per request; confirmed by the user 2026-12-02: no fix before 0.1, after it an open-loop generator for this bar first, then the allocation fix ([direction](direction.md) §8) |
| Fanout peak | <= 1.25x best | 66 MB = 1.74x Go (2026-12-02) | [d1-threads](notes/d1-threads.md) §12 | accepted 2026-11-28: kernel stacks and slab cost about 30 KB per thread in any thread-per-task runtime, page tables 16 KB |
| Capability eval, fixed corpus | Z reaches no in-scope goal and blocks every goal a container blocks | S1 on T2 reached (signal through a granted `sh`, Linux kernel 6.8) | [capability-eval](notes/capability-eval.md) §5.1, §6.1 | accepted 2026-12-02 as a miss caused by the kernel (Landlock ABI 4 has no signal scope); ABI 6 not measured |
| Container TLS 1.2 upload, 1 GB | <= 1.2x Go | 1.22x (was 1.27-1.31x before S5; macOS 0.96x), 2026-12-01; S9 branch: 0.79x container, 0.74x macOS (best of 3 runs of best of 3, 2026-12-02), met (S9 merged 2026-12-02) | [s5-aes-gcm-kernels](notes/s5-aes-gcm-kernels.md) §4, §8 | classified not S5 (pre-existing record path); lever: seal the payload where it lies instead of copying it into the record |
| S9: container TLS 1.2 upload peak | no worse than the port ([sources](sources.md) §7.2) | cgroup `memory.peak` 6 MB vs the port's 2 MB, 3 of 3 runs (2026-12-02); heap equal (`anon` 0.4-0.8 MB both sides); the extra 4 MB is kernel `sock`, which the port also reaches in 2 of 10 runs | [s9-tls-client](notes/s9-tls-client.md) §8.6 | cause measured 2026-12-02: the socket send buffer (ceiling `tcp_wmem` 4 MiB) fills because the client writes 1 GB in 0.22 s against the port's 0.33 s; no fix in the module; accepted by the user 2026-12-02 |
| Memory kept after a burst | <= 10 MB | 2 MB after stage 1 (was 102 MB; macOS footprint 4.7 MB) | [burst-memory](notes/burst-memory.md) §4 | fixed 2026-12-01 (stage 1 merged; verified Docker, mac, x86-64 Ubuntu); costs accepted by the user 2026-12-01: self-build time 1.01-1.04x, goal-4 geomean 1.010x at ZONTAN_CPUS=1; stage 2 (bump regions, [burst-memory-stage2](notes/burst-memory-stage2.md) §7) also gives back mid-size bursts: 60,000 x 1.5 KB, 6,000 x 16 KB, 800 x 128 KB keep 0 MB 1 s later (were 118 / 118 / 103 MB), trim 11-13 ms, self-build 1.005x, kv_server and server at main's level |
| S6: `build --test std.tls_rsa` | below the port's `--test std.tls_crypto` (0.18 s) | 0.216 s = 1.19x, mean CPU of 20, macOS, 2026-12-01 | [s6-rsa-bigint](notes/s6-rsa-bigint.md) §8 | cause recorded: the test part (oracle, sweeps, Go cases, fuzz); a program using the module builds in the same 0.155 s as with the port; ACCEPTED by the user 2026-12-02: no agent program pays a test build, tests stay |
| Binary size, http_server | <= 0.5x smallest static | 320 KB = 0.62x Rust musl (http 0.50x) | README 2026-11-27 | accepted 2026-11-28, cause not analysed |
| Build time per program | <= 0.1 s | 0.11-0.14 s on json, json_std, ledger, http, http_server | README 2026-11-27 | accepted 2026-11-28, cause not analysed |
| Self-build time | no bar; 4.6-4.8 s in 2026-11-18 container runs | 6.22-6.24 s (two runs; 7.5-7.9 s before) | [d2-parallel](notes/d2-parallel.md) §15.15 | cause found: about 0.7 s input growth, the rest level-B regions walking whole `Func` items; walk-depth rule took 7.5 -> 6.2 s (merged 141be13); accepted 2026-12-02 with that cause; the further fix once tried on branch `selfbuild-arena` is not in main and the branch is gone |
| Hub, 1000 clients | p99 near Go | p99 150 ms vs Go 10.65 ms, peak 165 MB vs 37 MB; 240 ms vs 26.8 ms, 169 MB vs 38 MB on 2026-12-02 | README 2026-11-27 | accepted 2026-12-02 without the further session: at 1,000 clients the waiters are behind and the latency is queueing, not wake-ups, with CPU per delivery at Go's ([shared-state](notes/shared-state.md) §13.6-13.7) |
| `https` download scenario | runs to the end | runs to the end on macOS and in the container (2026-11-28): every case 0.41-1.06x Go wall, 0.52-1.09x cpu; the hang was a compiler bug (list-length pass dropped `write_request` headers, so no `Connection: close`) | [README](../bench/perf/README.md#https-after-the-list-length-fix-2026-11-28-branch-https-hang) | fixed on branch `https-hang` |
| `Shared` step probe, outbox hub | step bar | missed; hub 2.02 us per delivery after the map-takes fixes | [shared-state](notes/shared-state.md) §12.8-12.11 (note) | accepted 2026-11-28: a step costs the lock, stack switch and capture/reply copy walks; Go's 1 ns is a loop its compiler reduces |
| Agent output tokens, Mid low | <= Go | 1.10x Go (3872 vs 3514) | goal 1 table | accepted 2026-11-30: the syntax freezes at 0.1, so what is left is documents and hints, which can be added after it; the cause of the 10% is not measured |
| Agent output and thinking tokens, Small | no longer a bar | 1.71x and 2.54x Go, reported only | goal 1 table | not a bar (2026-11-28) |
| SPEC core size | <= 11.5k Small tokens (27 KB) | 15.8k (36.8 KB, 2026-12-03); 37.7 KB after the child-pipes, datagram, raw-terminal and file-offset names (2026-12-04, +257, +147, +177 and +313 bytes, about +0.1k tokens at the same ratio, not counted) | goal 1 table, [agent-docs](agent-docs.md) | accepted 2026-11-28 at 13.0k: SPEC grew since the std.process row; the budget is a bytes/4.5 estimate. Grown since |
| `scoped_reads` with a policy | <= 1.10x | 1.14x Linux (note) | [capabilities](capabilities.md), Goal 2 table | accepted 2026-11-28: Landlock asks for the optional TRUNCATE right on every open, so the kernel walks up to `/` |
| Web: page size, memory, view + diff, start | five bars in [web](notes/web.md) §6 | page 27.6 KB brotli and memory missed after stage 7 (note) | [web](notes/web.md) §15-16 | accepted 2026-11-28: i64 addressing (no memory64 in Safari) and std.web size; memory from per-row `Html` allocations |
| TLS: P-256 ECDH, https binary and build | bars of [tls](tls.md) §8 | binary 1.18 MB vs 1 MB, https build 0.62 s vs 0.2 s, P-256 ECDH 1.51x (note); chacha20-poly1305 2.4x Go and x25519 1.36x Go in this run | [tls](tls.md) §8 | accepted 2026-11-28: P-256 field additions cost 4.2 ns each, about 40% of a multiplication; binary and build size are compiler codegen costs |
| std.unicode decode | <= 1.0x Go | 1.5-1.8x Go (note) | [unicode](unicode.md) | accepted 2026-11-28; asm-speed stage A ([asm-speed](notes/asm-speed.md) §10) refuted the check cause: the no-check probe moved decode 0.5% (noise), cause unknown without hardware counters |
| `download`, chunked x10 | <= 1.0x Go wall | 0.18-0.20 s = 1.06x and 0.74x Go in two runs, the same as sized x10 (1.07x and 0.68x in the same runs); 0.27 s = 1.59x before (Docker, one core, 2026-11-30) | [http-bytes](notes/http-bytes.md) §9 | fixed 2026-11-30: measured cause was the body doubling from the first 1 MiB chunk (2x page faults, 7 maps per GET); it now grows by 8, chunked costs what sized costs |
| zontan-postgres (was `std.postgres`) scan | <= 1.0x Go wall | 124 ms = 1.94x Go (64 ms), 200,000 rows x 6 columns (229 ms = 3.71x on 2026-11-29); point 0.94x, insert 0.89x, connect 0.79x met; peak RSS 124 MB vs 14 MB (Docker, one core, 2026-11-30); the library 2026-12-05: scan 2.09x pgx (127 vs 61 ms), peak 126 vs 14 MB, point 1.01x, insert 1.01x, connect 0.78x | [database](database.md) §14 | accepted 2026-11-30 after the fixes the profile named (float parse without the digit list, plain number path, per-column element type, byte timestamp, ASCII UTF-8 step): rows are `Map[Str, Json]` from the server's text against `pgx` binary values in typed variables; the map was 8% then 18% of the query, so no key table; binary results and typed rows after 0.1; `be32` not read inline is a compiler gap |
| `std.archive` time, list zip | <= 1.0x Go | 0.81x (tree), 0.96x (large) | [archives](notes/archives.md) §25 | fixed 2026-12-01: central-only `list_archive` |
| `std.archive` time, memory rows | <= 1.0x Go | `unzip` + `zip` 1.07x and 1.05x, `untar` + `tar` 1.47x and 1.63x; large list-tar about 1.0x (noise) | [archives](notes/archives.md) §25 | accepted 2026-12-01: per-entry deflate in `std.compress` (zip); fresh mappings per large buffer in the runtime allocator (tar); list-tar within noise |
| `std.archive` peak RSS, extract zip | <= Go's | 1.13x (tree), 4.47x (large): a deflated entry is held whole | [archives](notes/archives.md) §7, §20 | accepted 2026-11-30: a deflated entry is held whole, so an entry costs its unpacked size in memory until the resumable inflate of stage A5, which changes no API and can follow 0.1 |
| `std.archive` code size | <= 40 KiB beyond std.compress | +190 KB macOS arm64 (+159.8 KB Linux ELF) | [archives](notes/archives.md) §20 | accepted 2026-11-30: the budget was a guess below the real size of the module's own code, no cheap fix |
| `std.archive` deep names | no bar | `extract_archive` of a 2000-level name: met (4.5 s macOS with or without a write scope; Linux 40 ms, 80 ms with a write scope, `ulimit -n 1024`) | [archives](notes/archives.md) §7, §22-§24 | fixed on branch `archive-bars` (2026-11-30): the walk holds at most 32 descriptors |
| Math: atan2 | <= 1.25x Go | 1.40x Go (note) | gap 13 above | accepted 2026-11-28: atan2's call chain; merging it moved nothing |
| csv library outside std (pilot G1-G3) | every row <= 1.10x `std.csv` (release 0.2, [direction](direction.md) §9, gate 3), peak = std's | met: parse plain 1.09x / 1.09x / 0.95x, write plain 0.97x / 0.96x / 0.85x, parse quoted 1.09x / 1.09x / 1.00x, write quoted 1.01x / 1.03x / 0.88x (macOS arm64 / Linux arm64 container / x86-64 Ubuntu, best of 9, 2026-12-05; 1.59x write plain on 2026-12-01); peak equal | [outside-speed](notes/outside-speed.md) §6.2 | met 2026-12-05, won in the compiler (K1-K4); the library is the natural form, not tuned |
| std.regex filter prefix | <= 1.0x Go | 0.11 s = 1.38x Go (macOS), 0.14 s = 1.27x Go (Linux container), 2026-11-29 | [regex](regex.md) §9.4 | accepted 2026-11-30; classified `read_lines` 2026-12-01 (was "kernel", [byte-search](notes/byte-search.md) §7): reading the lines alone is 1.80x Go on macOS and 1.57x in the container, about half of it UTF-8 validation per line; the search itself adds no more than Go's. Fixable: `read_lines` validates its 64 KiB buffer once, then the row is re-measured |
| std.regex words, Linux | <= 1.0x best std-only | 0.66 s = 1.12x libstdc++ `std::regex` (0.59 s); Go 0.74 s, macOS met | [regex](regex.md) §9.4 | accepted 2026-11-30; classified engine: per-match cost (forward + reverse DFA pass and a span list per match); faster than Go on the same row |
| Child pipes, 10 million lines through `next_event` | <= 1.0x best | 0.21 s = 1.17x C (0.18 s), 0.95x Go, 0.75x Rust with baselines that build one owned string per line (`owned` mode, the bar's baseline); 40 million lines 1.28x C; reported only: 2.0x and 1.98x C with baselines that count in place (3.7x before branch child-lines); one core, best of 3, 2026-12-04 | [os-primitives](notes/os-primitives.md) §7.1 | accepted for 0.2 by the user 2026-12-05, an exception to os-primitives §7 (a miss caused by generated code is compiler work): ahead of Go and Rust; branch child-lines removed two `Option` boxes and the per-line ASCII call; what is left is the event box, the runtime call chain and `rt.str_from`'s short copy, compiler items after 0.2 (unboxed enum payloads change the data layout) |
| UDP round trip, 64 bytes | <= 1.0x best | 1.07x C (1.51 s against 1.41 s for 1 million round trips; 0.30 s against 0.28 s for 200,000), 2026-12-05; 1.43x before the fix (2026-12-04) | [os-primitives](notes/os-primitives.md) §7.2 | fixed in std with no API change as decided by the user 2026-12-05 (branch udp-rtt): an IPv4 literal goes straight into a sockaddr, the error label is built only on an error, the IPv4 host is written in one pass; no cache, nothing shared between tasks. The 1.07x remainder accepted by the user 2026-12-05; cause measured: about 7% of the samples are user code for the owned `data`, the host `Str` and the result per datagram, which C and Rust skip by receiving into a stack buffer |
| Unix socket round trip, 64 bytes | <= 1.0x best | 1.07x Rust (0.89 s against 0.83 s, 1 million round trips), 2026-12-04 | [os-primitives](notes/os-primitives.md) §7.2 | accepted by the user 2026-12-05: about 60 ns of user time per round trip in the read and write path shared with TCP, kernel time equal to C, ahead of Go; not broken down by function |
| Raw terminal, stripped size gained | <= 0.5x the smallest static baseline | linux-arm64 0.95x (+30,380 B against C musl +32,144 B), linux-x86-64 2.69x (+60,030 against +22,336 B), 2026-12-04 | [os-primitives](notes/os-primitives.md) §7.3 | accepted by the user 2026-12-05 with the size row below: x86-64 doubles arm64 as for every program (translator, decided under "Time and CPU on x86-64"); the arm64 gain is not broken down by function |
| Time, three new shapes on arm64 | <= 1.25x best | bytecode 2.72x (C static), calls 2.05x (Rust), parser 1.39x (Rust gnu); best of 3, one core, Docker on the M4 Pro, main 82b3d5bf, 2026-12-05 (was 4.97x, 2.05x, 1.68x on 2026-12-04) | [README](../bench/perf/README.md#goal-4-for-release-02-arm64-and-x86-64-2026-12-05-main-82b3d5bf), [README](../bench/perf/README.md#goal-4-on-x86-64-and-three-new-shapes-2026-12-04-main-fc1aa27b--gate5) | decided 2026-12-05 by the user's choice: calls accepted (the second recursive call becomes a loop only with sign and purity facts, because `Int` overflow aborts); parser fixed 2026-12-05 on branch `parser-time` (merged `bytes_at` reads, `&&` joins threaded, `byte_len` hoisted): 1.68x -> 1.42x Rust gnu on arm64 (0.965 against 0.680 s, [gate5-causes](notes/gate5-causes.md) §4), bar still missed (checks and `Bytes` form tests remain); bytecode fixed 2026-12-05 on branch `bytecode` (`Bytes` read setup hoisted out of loops, dense `match` on `Int` as a balanced compare tree): 0.964 -> 0.537 s on arm64 (0.557x, about 2.6x C, [gate5-causes](notes/gate5-causes.md) §2), the rest accepted (checks, uniqueness tests, stack slots for the hoisted values). Bytecode cause measured ([gate5-causes](notes/gate5-causes.md) §2): `Bytes` access shape 28-41% of the gap (form tested twice, length and `code` reloaded per byte), `match` on `Int` as a linear compare chain 19-23%, checks 16-31%, uniqueness tests and loop waste 22%; all three probed fixes together leave 2.0-2.6x C; calls ([gate5-causes](notes/gate5-causes.md) §3, cycles): `fib` is 95% of the gap, of which the second recursive call kept as a call 53% (rustc and clang turn it into a loop; Rust with overflow checks keeps both calls too, and Zontan is 1.54x that build), checks 16%, per-call shape 31% (callee-saved registers, copies around calls; depth counter and frame size measured at 0); parser (§4): the generator is 0.74x Rust, the parse 2.2x: repeated `bytes_at` reads not merged 22%, length reloaded per loop test 14%, checks 31% (52% together), the rest `Bytes` form tests, `&&` built as booleans, callee-saved registers; the `mut` struct hypothesis is refuted (`Parser` travels in registers) |
| Peak memory, new shapes | <= 1.25x best | parser 1.02x on both (52.6 / 52.8 MB), calls 0.3 MB on both (sub-MB), main 82b3d5bf, 2026-12-05; was calls 3.00x on x86-64 (0.8 against 0.2 MB), parser 1.27x / 1.28x (65 MB) on 2026-12-04 | [README](../bench/perf/README.md#goal-4-for-release-02-arm64-and-x86-64-2026-12-05-main-82b3d5bf), [README](../bench/perf/README.md#goal-4-on-x86-64-and-three-new-shapes-2026-12-04-main-fc1aa27b--gate5) | decided 2026-12-05 by the user's choice: parser to fix first (grow a unique large `Bytes` by `mremap`, as `List` does), fixed on Linux 2026-12-05 (65 -> 52 MB on arm64 and x86-64, about 1.02x Rust, [gate5-causes](notes/gate5-causes.md) §4; macOS has no remap path yet); calls fixed 2026-12-05 on branch `calls-frame` (only stack values take frame words, shared by span): x86-64 0.8 -> 0.6 MB against Rust 0.4-0.5 and C 0.5, arm64 0.5 MB unchanged, sub-MB readings; self-build +1.8% instructions ([gate5-causes](notes/gate5-causes.md) §3); the remainder on x86-64 accepted 2026-12-05 by the user's choice (sub-MB readings, under the bar against C). Causes measured ([gate5-causes](notes/gate5-causes.md) §3, §4): calls (before the fix), one frame slot per IR value (`ack` 352-byte frames against Rust's 32, about 620 deep: +0.2 MB anonymous on the Ubuntu box), not the runtime's start; parser, a large `Bytes` grows by a fresh mapping and a copy (the runtime's `mremap` path serves `List` only), so old and new are resident together (peak jumps from 34 to 66 MiB as the output passes 32 MiB; Rust's `realloc` moves pages) |
| Time and CPU on x86-64, 18 programs over the bar | <= 1.25x best | geomean 1.52x time, 1.53x CPU (arm64 1.09x, same rows), 1.35x over the 17 programs of the arm64 table (arm64 0.96x); bytecode 4.61x, calls 3.00x, json 1.98x, spectral_norm 1.88x, group_by 1.80x, fannkuch 1.78x, parser 1.78x, nbody 1.64x, http_server 1.63x (cpuset 0-3), http 1.60x, report 1.47x, stats 1.46x, tokenize 1.45x, ledger 1.41x, pipeline 1.36x, grid 1.35x, json_std 1.29x, interp 1.28x; best of 3, one core, amd64 container on Ubuntu, main 82b3d5bf, 2026-12-05 (was 1.57x on 2026-12-04, the same 18 programs) | [README](../bench/perf/README.md#goal-4-for-release-02-arm64-and-x86-64-2026-12-05-main-82b3d5bf), [README](../bench/perf/README.md#goal-4-on-x86-64-and-three-new-shapes-2026-12-04-main-fc1aa27b--gate5) | accepted for 0.2 2026-12-05 by the user's choice: the translator; the arm64 fixes carry over. Cause measured as a ratio ([gate5-causes](notes/gate5-causes.md) §6): (Zontan / best on x86-64) / (Zontan / best on arm64) is 1.08-1.92 per program, geomean 1.40 over 18 programs; 12 of the 15 goal-4 programs here are inside the bar on arm64, so the row is the arm64-to-x86-64 translator (13 x86 homes in one map per program, the other arm64 registers in `fs:` slots, two-operand forms; parts measured 2026-12-03) on top of the arm64 causes; re-run on the tagged 0.2 tree |
| Peak memory on x86-64, programs over the bar | <= 1.25x best | ledger 1.41x and group_by 1.38x; nbody 1.83x, fannkuch 1.28x and calls 1.16x are sub-MB (noise); parser 1.02x; spawn 10.90x against Go (reported); main 82b3d5bf, 2026-12-05 (2026-12-04: calls 3.00x, fannkuch 1.42x, ledger 1.41x, group_by 1.38x, parser 1.28x, http 1.22x) | [README](../bench/perf/README.md#goal-4-for-release-02-arm64-and-x86-64-2026-12-05-main-82b3d5bf), [README](../bench/perf/README.md#goal-4-on-x86-64-and-three-new-shapes-2026-12-04-main-fc1aa27b--gate5) | accepted 2026-12-05 by the user's choice: ledger and group_by need a `Str` layout change, fannkuch and http are sub-MB; calls and parser are fixed under the row above. Causes measured ([gate5-causes](notes/gate5-causes.md) §5), none x86-64-specific (arm64 the same or worse): calls and parser as in the row above; ledger and group_by, strings of 8-15 bytes are 32-byte heap objects where C++ keeps up to 15 bytes inline (ledger with 6-byte inline names: 222 -> 101 MiB, C++ 126; group_by not probed); fannkuch and http sub-MB, not analysed |
| File offsets, stripped size gained | <= 0.5x the smallest static baseline | linux-arm64 3.74x (+26,388 B against C musl +7,060 B), linux-x86-64 7.06x (+48,947 against +6,931 B), 2026-12-04 | [os-primitives](notes/os-primitives.md) §7.4 | accepted by the user 2026-12-05 with the size row below: not the error text (-912 B without it); the std code behind `Result[Bytes, FsError]` and the run-policy walk; not broken down by function |
| Signals, `kill` to waiter | <= 1.0x best, median and p99 | median 2.54 us = 1.39x C and Rust (1.83 us), p99 3.79 us = 1.42x C (2.67 us); 100,000 signals, one core, best of 3, 2026-12-04 | [os-primitives](notes/os-primitives.md) §7.5 | accepted by the user 2026-12-05: the design of os-primitives §1.3, 0.7 us per signal, ahead of Go 1.9x; `sigwaitinfo` needs the signal blocked in every thread and one waiting thread per set, against §1.2; cause measured: handler, futex wake, `rt_sigreturn` and a retried wait against `sigwaitinfo`'s one system call |
| `http_server` over a unix socket | <= 1.0x best | 0.18 s = 1.64x C++ (0.11 s), 1.06x Rust; 40,000 requests, one core, best of 5, 2026-12-04 | [os-primitives](notes/os-primitives.md) §7.2 | accepted by the user 2026-12-05 with the cause of the `http_server` rows (the server allocation fix is not a gate of 0.2, [direction](direction.md) §9): user time in std's HTTP functions, as over TCP (1.47x C++ the same day) |
| Signals, child pipes, udp, unix: stripped size gained | <= 0.5x the smallest static baseline | linux-arm64 5.4x, 7.7x, 34x, 37x; linux-x86-64 13.9x, 24.9x, 66x, 75x C musl, 2026-12-04 | [os-primitives](notes/os-primitives.md) §7.5 | accepted by the user 2026-12-05: the `<= 0.5x` budget against C musl's system-call wrappers (0.5-7 KB) was a guess, as for `std.archive` code size; std code behind the `Result` surfaces, translator on x86-64 (decided under "Time and CPU on x86-64"); not broken down by function |
| Programs that use none of stages 1-3 | byte-identical to before | Linux: only `runtime.zt:<line>` text differs in 18 programs, code differs in the 3 and 5 that use changed std; macOS: every program differs after stage 3, 21 of 32 after signals; hello and the goal-4 A/B unchanged in time | [os-primitives](notes/os-primitives.md) §7.5 | accepted by the user 2026-12-05: already shipped, so it cannot be undone; lines inserted in the middle of `lib/runtime.zt`, and the macOS errno table grew; stages 4 and 5 met the bar |
| Std boundary eval, output tokens per task | <= Go | over on 032, 034, 043 (Large high 1.07x, 1.25x, 1.22x) and 032, 035, 043 (Mid low 1.44x, 1.24x, 1.73x); all tasks 0.94x and 1.04x, 2026-12-05 | std boundary eval, goal 1 section | accepted by the user 2026-12-05 with the cause not measured; does not hold a module back ([std-boundary](notes/std-boundary.md) §3) |
| Self-build time, K1 cascade inlining (gate 3 stage 1) | <= 1.02x the base compiler | 1.071x wall median, 1.063x best of 5 interleaved (6.47 -> 6.88 s), instructions +4.55% (100.21 -> 104.77 G), final gate 3 compiler 3b107d5e against eec72aa0, macOS, 2026-12-05 (after stage 1: 1.031x median) | [outside-speed](notes/outside-speed.md) §3.1, §4.1, §6.3 | recorded 2026-12-05 by the user's choice, gate 3 goes on; cause: later passes work on the bigger IR after inlining (K1's policy +3.4% instructions, the K1-compiled compiler 0.9% faster), no hot spot in the inliner; stage 2 adds 1.0% instructions on the same source (103.44 -> 104.52 G, +4.4% against base); measured again at stage 5: of the +4.55% instructions the grown source is +1.9% and the compiler +2.6% |
| Binary size, programs that open files, sockets or TLS | <= +1% over the merge base | file_offsets 1.106x, http_unix 1.049x, download and https 1.021x, tls_conns 1.011x, fanout 1.010x; compiler +0.16%, all other bench binaries unchanged (2026-12-06) | [memory-safety](notes/memory-safety.md) §5.1.1 | accepted by the user 2026-12-06 with the cause: the open-file list, the child cells and the TLS cells are typed slots with `List[Option[T]]` code instead of a raw table |
| Web page size, table bench (brotli) | 27.6 KB (already missed) | 35,534 bytes against 34,686 before stage 3 part 1: +848 bytes, +2.4% (2026-12-06) | [memory-safety](notes/memory-safety.md) §5.1.1 | accepted by the user 2026-12-06 with the cause: typed slots, `keep_boxed` stubs and the text index in web.zt |
| Time, `report` after stage 3 part 2 group A | <= 1.02x the merge base per program | 1.012-1.026x over nine best-of-15 runs, mean ~1.019x, Docker arm64 (2026-12-06) | [memory-safety](notes/memory-safety.md) §5.1.2 | accepted by the user 2026-12-06 with the cause: the `padded` fill loop takes the checked `append_text` path per character and keeps the length in memory; revisit after step 5 with a primitive that writes n copies of a byte |
| Time, `copy` after stage 3 part 2 group B | <= 1.02x the merge base per program | 1.042x, 1.028x, 1.053x over three runs, Docker arm64 (2026-12-06) | [memory-safety](notes/memory-safety.md) §5.1.2 | accepted by the user 2026-12-06 with the cause: each `file_write` of a line goes through the checked `append_text` routine (about 2 ns on ~47 ns per line); revisit after step 5 with the size cost of a call-site path for heap pieces |
| Time, `binary_trees` after stage 3 part 2 group C | <= 1.02x the merge base per program | 1.043x, 1.031x, 1.036x over three runs, Docker arm64 (2026-12-07) | [memory-safety](notes/memory-safety.md) §5.1.2 | accepted by the user 2026-12-07 with the cause: layout, not the checks; `rt.zeroed_str` is linked into every program that reads stdin and moves `rt.alloc` and `rt.free` by 164 bytes; over eight padded layouts new/old is 0.979-1.027x, geomean 1.002x |
| Desktop keys: CPU for 10,000 keys | <= 1.0x `handoff.c` mode `app` (the same two-thread design in C on `[NSApp run]`) by instructions | 1.006x (462.6k vs 459.7k instructions per key, five interleaved passes, 2026-12-08); before the writer fix 1.03x to 1.04x (480k and 484k vs 465k and 465k, two passes, 2026-12-07); also before the fix: the Zontan side 15k to 19k per key; against `handoff` mode (`CFRunLoopRun`) 1.055x, `[NSApp run]` 7k to 10k; against `keys.c`, the tap that answers on its own thread, 1.22x instructions | [desktop-shell](notes/desktop-shell.md) §14.4, §14.6, §14.8, §14.13 | accepted by the user 2026-12-08 at 1.006x with the cause: about 1.4k instructions per key on the tap thread and 1.5k on the program thread, not explained; no further chase. Before that: bar reworded by the user 2026-12-07 from 1.0x `keys.c` by time, base moved to `app` the same day; cause found 2026-12-07 (§14.13): the Mach-O writer declared sdk 11.0 and the system's event paths cost more below 13.0 (`keys_zt` 1.027x, a copy patched to sdk 15.0 1.023x by side medians and 0.996x adjusted for Mach calls); the writer now declares sdk 26.0 with an `LC_UUID`; real build measured 2026-12-08: still missed, 1.006x by side medians and raw pairs, 1.005x adjusted (462.6k vs 459.7k), the 2.9k left about half on the tap thread, cause not looked for, and half on the program thread |
| Desktop keys: the tap's own time | p99 <= 100 µs, launch agent | met: key down p99 72.7 and 66.8 µs as a launch agent, 20.9 and 42.4 µs from the terminal, 2,000 keys per run, two runs (2026-12-07). End to end, which no tap meets (the C pass-through tap adds +114 to +169 µs p50): p50 +182 to +200 µs over three agent runs (§14.5, §14.7), p99 +1.6 ms (§14.5) and +0.2 ms (agent pass 2 of §14.7) | [desktop-shell](notes/desktop-shell.md) §14.4, §14.7 | met 2026-12-07 after the user reworded the bar to the §6 form; key up p99 reached 174 µs in one agent run, reported, not barred |


## Known flakes

- `tests/net/signals_storm.zt` under `--no-opt` lost one round once (`child rounds ok: Ok(149)`) in the Ubuntu host verify of 408f4bf (2026-12-01). Not reproduced: 0 of 160 reruns on 2b4d0ba and 408f4bf, serial and 4 in parallel, on a loaded host. s4 touched none of the runtime files. A cause of lost rounds was found and fixed the same day (d6b33c3): on Linux a program that waits for a signal overwrote the child's input register around the vfork, so `run` failed with `Bad file descriptor` when fd 8 was closed; the repro failed 16 of 100 runs before and 0 of 100 after on the Ubuntu x86-64 host. Not shown: that the one `Ok(149)` loss had this cause, since no log of it was kept. Keep the log of any later failure.
