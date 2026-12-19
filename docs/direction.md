# Direction: Zontan against C, C++, Rust and Go

Status: decided 2026-11-21; §6.3-§6.5 and §7 revised 2026-11-23 (what each give-up costs and how it is won back);
§6.1 gained the reasons for Windows, native GUI and mobile on 2026-11-26; §8 (the closed list of release 0.1) was added 2026-11-30; gate 7 and the rule test of §6.4 were added 2026-12-01; §9 (the lists after 0.1) was added 2026-12-04 and amended 2026-12-05 after 0.2.0 (the head of 0.3, a third condition of 1.0) and on 2026-12-19 (native x86-64 comes after 0.3; the end order of 0.3). §6.1's native-GUI entry was amended 2026-12-06 (the webview request, [desktop-shell](notes/desktop-shell.md)). It answers what Zontan is for and how it becomes faster than C/C++, Rust and Go (goal 4) without breaking goals 1-3
([goals](goals.md), [performance goals](performance-goals.md)). Numbers come from this
repo: the measurement of 2026-11-21 in §5 (`bench/perf/resources.zt`, main at f90e623, linux/arm64 container on the
M4 Pro, best of 3, full tables in [bench/perf/README](../bench/perf/README.md#zontan-rust-and-go-2026-11-21-direction-analysis)),
the agent eval in [goals](goals.md) and [port limits](port-limits.md). §5 predates the C/C++ column: its numbers are
against Rust and Go; the C/C++ measurement, the targets and the ordered gap list are in
[goal 4](goals.md#goal-4-faster-than-cc-rust-and-go). Cells without a number are general knowledge.

## Decisions at a glance

| Question | Decision |
|---|---|
| What Zontan is for | Programs an agent writes end to end and someone else runs: CLIs, text, JSON and log processing, HTTP clients and servers, batch jobs, small services in `FROM scratch` images, and (decided 2026-11-25, [web](notes/web.md)) browser frontends. The bar: the first program the agent writes is already the fast, small and safe one. |
| What it is not for | Hand-tuned numeric kernels (intrinsics, inline assembly), operating-system kernels, drivers and bare-metal code, calling C libraries (being called by a host is a direction, §6.1), shared-memory concurrent data structures, native GUI, native mobile applications; Windows, not yet (reasons and the Windows trigger in §6.1). |
| What "faster" means | Per program, the same algorithm written idiomatically with each language's standard library and default release flags, in one container: time, CPU time and peak memory against the best of C/C++, Rust (musl or glibc, whichever is faster) and Go, plus system costs (binary, startup, build, memory over processes). Expert kernels count only inside standard libraries, on both sides (§1). |
| Levers (§6.2) | L1 no aliasing by value semantics; L2 closed-world whole-program compilation; L3 a runtime designed with the compiler; L4 codegen first, kernels only for fixed standard algorithms; L5 effects as facts. |
| Given up (§6.3) | The peak of intrinsic and assembly kernels in user code; unchecked arithmetic; float reassociation and fused multiply-add; calling C and packages; shared memory between tasks; training-data familiarity. Each stays given up for the program's writer; §6.5 measures its price and wins the speed back in the compiler, std or runtime. |
| Language semantics | No change now. One change is decided for the vectorizer stage: an Int `sum` aborts only when its total does not fit (§6.5). Two runtime decisions are flagged with their cost: D1 the concurrency runtime (decided 2026-11-23: threads with one heap per task), D2 automatic data parallelism (§6.4). |
| Roadmap (§7) | P1 part 2; the goal-4 baselines (done: 1.11x the best of C/C++, Rust and Go); in parallel the capability-safety design; TLS T2-T6; then the agent-shaped gaps in the goal-4 order (the HTTP client path, JSON, list-shaped loops, the Collatz codegen, integer ranges through struct fields, tokenize, grid, line copy, servers, memory, the math routines); D1's stages after the process-start fix (done); the vectorizer after the scalar list and integer items (its trigger is met, §6.5). |
| Release 0.1 (§8) | Approved 2026-11-30: a closed list of six gates (no third-party code or notice, Zontan's own licence, one library outside the repository, CI green on real x86-64, every missed bar decided, the package); a seventh since 2026-12-01: the reason to exist measured against a container. Nothing outside the list gates the release; the row without third-party code sets the date. Published 2026-12-04. |
| After 0.1 (§9) | Approved 2026-12-04: the public history only grows (from the `v0.2.0` tag on, amended 2026-12-05) and 0.1.x carries fixes only; 0.2 is a closed list of five gates (the operating-system primitives, two published libraries, code outside std near std's speed, the std boundary, speed measured on x86-64 and on three more program shapes); 0.3 is memory-safety stages 3 to 8, headed since 2026-12-05 by four language items for libraries, with the x86-64 architecture decided before stage 7; 1.0 needs no `preview` module, that checker, x86-64 bars and code written outside the project. |

## 1. What "faster" means

- **Baseline per program**: the best of C/C++ (clang -O2, standard library only: C for scalar programs, C++ with the
  STL for programs that need strings, maps or sorting, which is what an agent writes in that family), Rust (`-C
  opt-level=3`, std only; musl static and glibc dynamic, the faster counts) and Go (`go build`). Same algorithm,
  idiomatic code, no tuning beyond the language's natural form.
- **Ceiling columns** (clang -O3 -march=native, Rust with `target-cpu=native`) are recorded and explained, never
  gated.
- **Rust musl is no longer the bar.** [Performance goals](performance-goals.md) compares with Rust musl, whose
  allocator flatters Zontan: the time geomean is 0.84x against Rust musl but 1.08x against the faster Rust.
- **Agent-written programs** (`bench/program_resources.zt`) are the stronger form of the same question: the program
  the agent actually wrote, in each language.
- **arm64 first.** Linux arm64 (container) and macOS are measured. x86-64 runs code translated from arm64, scalar only,
  without AES or SHA kernels, and has only run under emulation: no claim is made for x86-64 until it is measured on a
  real x86-64 host.
- The numeric targets (proposed: geomean <= 1.0x the best, no program over 1.25x, every loss explained) are set by the
  goal-4 design once the C/C++ column exists.

## 2. The four languages on the axes that matter

| Axis | C | C++ | Rust | Go | Zontan today |
|---|---|---|---|---|---|
| Speed ceiling and how it is reached | GCC or LLVM; undefined behaviour licenses facts (no signed overflow, strict aliasing); `restrict` by hand; intrinsics and inline assembly | as C, plus templates monomorphized and inlined | LLVM; `&mut` is `noalias`; monomorphized generics and iterators; bounds checks often removed; no overflow checks in release; `std::arch` intrinsics | simple SSA backend, small inlining budget, bounds checks, no autovectorizer; hand-written assembly in std (crypto, copies, byte search) | own SSA optimizer and linear-scan register allocator; 1.01-1.04x the fastest on scalar programs; SLP pairs only, no loop vectorizer; overflow and bounds checks always on, removed only when proven |
| Memory model, RAM and latency | `malloc`/`free` by hand: leaks, fragmentation, arenas written per program | RAII and smart pointers | ownership, drop at scope end, no GC; `Rc`/`Arc` by choice | concurrent tracing GC with short pauses; the heap grows to about twice the live data by default (`GOGC=100`) | non-atomic RC, freed at last use, in-place reuse of unique values; size-class allocator; no GC: peak 0.63x Go and 0.72x Rust |
| Safety | none by default; Microsoft and Chromium report about 70% of their serious security bugs as memory-safety bugs | as C | memory- and data-race-safe outside `unsafe`; panics on bounds; integers wrap silently in release | memory-safe except under data races; nil panics; integers wrap silently | no pointers, no `unsafe`, no FFI; out-of-bounds, overflow and failed contracts abort with a trace; tasks share nothing |
| Concurrency | threads; a data race is undefined behaviour | threads and atomics; races undefined | threads with `Send`/`Sync`; `async` needs an external runtime and colours functions | goroutines (kilobytes, under a microsecond), channels, blocking style over a netpoller; race detector | a task is a thread with its own heap, blocking style; 412k requests/s (C 412k), 38 us per spawn at any heap size, 0.2 MB idle; fanout peak 66 MB (1.78x Go) and burst memory 102 MB kept are open |
| Build | fast per file, build systems on top | slow (templates, headers) | slow: 0.08-0.47 s per one-file bench, crates multiply it | fast: 0.06-0.2 s, 1.7-2.3 s with a cold cache | 0.03-0.09 s per program; the compiler builds itself in 6.2 s (container, 2026-11-28) |
| Binary and startup | tiny when static | grows with templates and iostreams | 325-516 KB stripped; 0.11 ms (musl), 0.22 ms (glibc) | 1.5-5.7 MB stripped; 0.45 ms | 49-193 KB stripped; 0.10 ms |
| Toolchain and dependencies | compiler, libc, linker, build system; libraries from the OS | as C, plus ABI concerns | rustup, cargo and crates: JSON, HTTP, TLS and async are crates | one binary; std has HTTP, JSON, TLS, crypto; cross-compiles with two variables | one binary, no libc, no Node on supported hosts; std written in Zontan, its algorithms taken from specifications and papers ([sources](sources.md)); the 1:1 TLS and crypto ports are being replaced |
| An agent writes correct fast code first try | memory errors and UB that tests do not show; no strings, maps or JSON in std, so every program grows | template errors; STL traps (node-based `unordered_map`, iostream sync) | borrow-checker loops, `.clone()` to escape them (costs speed), `async` complexity; good diagnostics | easiest: small language, broad std; traps are nil maps, ignored or shadowed `err`, data races, `append` aliasing, `if err != nil` volume | measured 2026-11-27: pass rate and first try equal to Go on Small, Mid and Large; output tokens 1.71x Go on Small (reported, not gated), 1.10x on Mid, 0.77x on Large; thinking 2.54x, 0.94x, 0.50x (planning around value semantics); agent programs run as fast as Go's with 2-10x less memory |

## 3. Strengths: take, have or reject

| Strength | Where | Zontan | Why |
|---|---|---|---|
| Mature optimizing backend | C, C++, Rust | rejects LLVM; keeps its own SSA passes and adds one when a measured gap needs it | goal 2 (no toolchain) and build speed; on scalar programs the gap is already 1-12% |
| Facts from undefined behaviour | C, C++ | has the facts soundly: no aliasing by semantics, no overflow after a check, ranges by analysis | UB is invisible to agents and to tests |
| `restrict`, `noalias` | C (by hand), Rust (`&mut`) | has it on every value, written by nobody | L1 |
| Monomorphization, inlined closures and iterators | C++, Rust | has: generics monomorphized, lambdas specialized into prelude calls, pipeline fusion | L2 |
| Intrinsics, inline assembly, kernels | C, C++, Rust; Go's std | takes Go's form only: kernels inside std and the runtime for fixed algorithms (hashes, AES-GCM, hex, base64, string compare and hash, keyed sort), never in user code, codegen first | a kernel helps one function, codegen helps every program ([port limits](port-limits.md) §1); agents cannot write assembly safely |
| Layout control | C, C++, Rust | has it as representation choices without syntax (inline structs in lists, inline small strings, `Bytes`, exact size classes); candidate: narrower list storage when ranges prove the values fit | layout annotations are rules to plan around |
| Prompt, deterministic freeing; no GC | C, C++, Rust | has it, earlier than scope end | L3 |
| Fast builds, one-binary toolchain, cross-compilation | Go | has it | goal 2 |
| Static binaries, fast startup | C, Rust musl, Go | has it | L3 |
| Broad std (HTTP, JSON, TLS, crypto) | Go | takes it as ideas: algorithms from specifications and papers, code written in Zontan's shape and checked against upstream as a test-time oracle ([sources](sources.md)); the first 1:1 ports of Go, BearSSL and fiat-crypto are replaced stage by stage | goal 2; goal 4, since 1:1 ports carry Go's costs (ECDSA verification 4-10x Go) |
| Cheap concurrent units with blocking-style I/O | Go | has the style, not yet the cost | D1 (threads, decided 2026-11-23) |
| Memory and race safety by construction | Rust, Go | has it without a borrow checker (no references) | value semantics |
| Sum types, exhaustive `match`, errors as values | Rust | has them; kept for errors and data modelling, not for a correctness gain (none was measured, [findings](findings.md)) | goal 1 |
| Training-data familiarity | all four | cannot take it; offset by the core SPEC, `zontan doc` topics, cookbooks and `check --fix` | goal 1 |
| Packages and FFI | all four | rejects them | they would make the capability guarantee unsound and add supply-chain risk |
| Profile-guided optimization | C, C++, Rust, Go | rejects it for now | it needs a profiling run that agents do not do; whole-program facts come first |

## 4. Weaknesses and how Zontan avoids each without a rule

| Weakness | Where | How Zontan avoids it |
|---|---|---|
| Undefined behaviour, memory unsafety | C, C++ | no pointers or `unsafe`; every check aborts with the expression and the call sites |
| Manual memory, leaks | C | RC with reuse; the driver has no leak check (`build --rc-check` no longer exists), so no suite checks for leaks today |
| Build systems, headers, package managers | C, C++, Rust | one file is one module, whole-program builds, no packages |
| Borrow-checker loops, lifetimes, `.clone()` | Rust | value semantics has no references; the compiler copies only a value that is still used (SPEC §11). The price is planning: 2.3x Go's thinking |
| `async` colouring and runtimes | Rust | blocking calls and tasks |
| Crate explosion, supply chain | Rust, Go | no packages and, at the end of [sources](sources.md)' stages, no third-party code in std; upstream advisories and test vectors watched by `tools/upstream_watch.sh` |
| GC memory and pauses | Go | RC: peak 0.63x Go (geomean), 2-10x less on agent programs |
| `if err != nil`, nil, zero values | Go | `Result` with `?`, `Option`, exhaustive `match` |
| A limited optimizer (inlining budget, interfaces, escapes) | Go | monomorphization and SSA passes: time 0.82x Go (geomean) |
| Silent integer wrap | Go, Rust release, C (UB) | abort; the check goes when ranges prove it and is paid where they do not (Collatz loop 2.3x Rust, §5) |
| A slow or general-purpose allocator | Rust musl, C | own size classes: binary_trees 0.32x the fastest |
| Large binaries | Go, Rust | 0.1-0.4x their size |
| A std too small for whole programs | C, Rust | std covers the program shapes agents write (goal 2) |
| Slow natural forms (`s += t` copies in Go and C, `.clone()` in Rust) | Go, C, Rust | unique values update in place; a slow natural form found by the eval becomes a compiler change (map value takes), never a rule |

## 5. Where Zontan stands (2026-11-21)

Time per program against the fastest of Rust musl, Rust glibc and Go:

| At or under 1.05x | 1.05x-1.25x | Over 1.25x |
|---|---|---|
| binary_trees 0.32, word_freq 0.60, ledger 0.79, interp 0.84, sort_structs 0.88, group_by 0.99, nbody 1.01, spectral_norm 1.04 | report 1.10, fannkuch 1.12 (Go), grid 1.23 | http_server 1.35, pipeline 1.53, tokenize 1.64, json_std 1.72, http 1.75, json 1.77 |

Geomean over the 17 programs: 1.07x the fastest in time, 1.06x in CPU time; against each language 0.84x Rust musl,
1.08x the faster Rust, 0.82x Go. Peak memory geomean (programs over 5 MB): 0.72x Rust, 0.63x Go.

| Scenario (same run) | Zontan | Rust | Go |
|---|---|---|---|
| server, 1000 keep-alive connections on 2 cores: requests/s, p99 | 295k, 6.8 ms | 277k, 238 ms | 235k, 8.4 ms |
| server memory idle / with 1000 idle connections | 105 / 128 MB | 0.3 / 98 MB | 1.2 / 23 MB |
| fanout, 1000 concurrent GETs: wall, CPU, peak | 0.12 s, 0.20 s, 142 MB | 0.09 s, 0.08 s, 38 MB | 0.11 s, 0.07 s, 38 MB |
| spawn and wait, empty heap / 200 MB heap | 62 / 950 us | 47 / 45 us (thread) | under 1 us (goroutine) |
| Collatz steps on one core (a scalar Int loop) | 0.95 s | 0.42 s | 0.62 s |
| burst: peak / memory kept after the rounds | 102 / 63 MB | 149 / 2 MB | 185 / 152 MB |

Earlier measurements: streaming wordcount of 2 GB 7.10 s against Rust 11.31 s and Go 12.25 s; hashes, AES-GCM, hex and
base64 0.4x-1.06x Go through arm64 kernels; ChaCha20-Poly1305 and X25519 4.5x and 4.8x Go after P1 items 1-3 (branch
`p1`, target 3x); the agent programs of tasks 019-023 equal Go's in time with 2-10x less memory.

Reading:

- Scalar compute is at parity with LLVM on these programs (nbody and spectral_norm 1.01-1.04x). A vectorizer is not
  what the table asks for.
- What loses is agent-shaped: JSON and text (json 1.77x, tokenize 1.64x), the HTTP client path (1.75x against Rust
  glibc, while Rust musl is as slow as Zontan, so allocations or copies per request are the first suspects; not
  profiled), integer loops whose overflow checks survive (Collatz 2.3x Rust; pipeline 1.53x, not profiled since inline
  structs) and the price of a concurrent unit (a fork). List loops outside this table do ask for a vectorizer, after
  their scalar gaps (§6.5).
- Zontan already beats all three on memory, binary size, startup and build time, and on server throughput and tail
  latency.

## 6. Direction

### 6.1 What Zontan is for

Zontan is the language in which the first program an agent writes is the fast, small and safe one. Its users are
agents writing whole programs from the standard library: tools, data processing, network clients and servers, jobs
and services. It competes on the program as written, not on the program an expert tunes: it should beat the same
algorithm in C/C++, Rust and Go written the natural way, and beat all three on system costs, while a reader of `main`'s
signature knows everything the program can do (the capability-safety design, `docs/capabilities.md`, stages 0-5 done).

It is not for code whose speed comes from hand-written vector or assembly kernels, for programs that must call C
libraries, for shared-memory concurrent data structures, or for operating-system and bare-metal work.

**Rewrite scope (approved 2026-12-01, all of it after 0.1).** Zontan rewrites every standalone program and every
library whose interface is values (bytes and records in, bytes and records out), on Linux, macOS and Windows. It does
not share memory with other languages, and it does not run without an operating system. Each exclusion below names
its reason and what would reopen it. The shares are estimates from about 80 well-known rewrites named from general
knowledge (cutoff mid-2026), a reading and not a count from a source, the same standard as the family letters of
[shapes](shapes.md) §1; no cost here is measured.

| Form of the rewrite | Share (estimate) | State |
|---|---|---|
| F1 standalone program: CLI, daemon, service (ruff, uv, ripgrep, esbuild, fish, Pingora) | about 35% | in scope; blocked by library breadth, os-primitives stages 2-6, TLS server, and Windows for about half |
| F2 library loaded into another language's process (Polars, pydantic-core, orjson, tokenizers, zlib-rs) | about 27% | in scope as value-interface libraries; blocked until a library can be called (below) |
| F3 component inside a C/C++ system (Stylo, Chromium fonts and PNG) | about 17% | leaf "bytes in, bytes out" components only, after the native library output; callbacks stay out |
| F4 kernel, driver, firmware, hypervisor | about 10% | excluded |
| F5 native GUI, GPU, mobile application | about 9% | excluded |

Reach by step: today, with libraries written, Linux and macOS services and CLIs, about 15-20% as drop-ins; with
Windows all of F1, about 35%; with the being-called steps below, about 50-55%. The rest needs calling C or pointers,
which ends the runner guarantee (the reason to exist that gate 7 measures) and levers L1 and L2.

**Calling C and being called are two things.** Being called (a rewritten part replaces the original inside a host) has
a sound form: the library is still compiled closed-world, its own `uses` list still bounds what it does (an exported
library with an empty list provably makes no I/O system call), and the manifest travels in the artifact; the host is
outside the claim, as binaries the runner did not build already are. Calling C in process has none: a C callee can make
any system call and write the Zontan heap, so the checker and runtime layers of the capability claim stop binding.
Being called is accepted as a direction, in three steps, each a separate decision when its turn comes:

1. A process protocol: a library outside the repository served as framed messages on stdin and stdout, with thin
   Node and Python shims; the host runs the worker under `--sandbox` with no grant. No compiler work. Pilot: the
   commonmark port served to Python and Node, measuring the per-call cost against a native binding.
2. Wasm exports of user functions on `--target wasm`: an ABI for `Str` and `Bytes` across the boundary (wasm has
   `Bytes` since 2026-12-11), after step 1's numbers.
3. `zontan build --lib`: every `pub fn` of the root module with exportable types, as `.a`, `.so` or `.dylib` plus a C
   header, no new syntax. Needs shared-object output in the ELF and Mach-O writers, a runtime start without `_start`,
   a stack switch per call, an error instead of an abort that ends the host, and values copied at the boundary. It
   touches "static executables only" (goal 2) and is a public ABI, expensive to reverse: a design session first.

Kept exclusions, with the reason and what would reopen each:

| Exclusion | Reason | Reopened by |
|---|---|---|
| Calling C from user code (`extern`) | ends L2, the in-process capability layers and memory safety; linking foreign code meets the no-licence rule | nothing in process; the out-of-process form (`std.process` under `--allow-run`) exists |
| Kernels, drivers, bare metal | needs pointers, interrupts, layouts, inline assembly and a runtime; os-primitives says no Zontan code runs in a handler | none small; real targets also need calling C |
| Intrinsics and assembly in user code | SIMD value types would be memory-safe and capability-neutral, but cost three backends | a rewrite pilot that misses its bar because of hand-scheduled SIMD; the vectorizer comes first |
| Shared memory in user code | `Shared[S]` bars missed today; L1 and D1 | none; the speed is won back in the runtime (§6.5) |
| Native toolkits and GPU | three toolkits, none part of the Linux OS (goal 2); not comparable as text in verify | a system webview window, on a concrete request |
| OS interfaces beyond today's syscalls | each is runtime work per OS, a sandbox rule and an audit | a named request, one function at a time inside std under an effect and a grant |
| Packages | supply chain and the no-download rule; the blocker for F1 is library breadth | none; copied-in directories ([subdir-import](notes/subdir-import.md)) |

A named request for an OS interface beyond the syscalls came on 2026-12-15, after the window of `std.desktop`, and
the user approved it on 2026-12-16: `std.smc` ([smc-charge](notes/smc-charge.md)) reads and writes one key of the
Mac's System Management Controller under the effect `smc` and the grant `--allow-smc[=<keys>]`. The macOS boundary
grows by six IOKit functions, imported by one runtime shim for `std.smc` only; user code still has no `extern`.

Order, all after 0.1, nothing here needs syntax before the freeze (checked by reasoning only): (1) docs and meter;
(2) approved work unchanged: memsafe checker stages, os-primitives stages 2-6, the library tier; (3) the process
protocol pilot; (4) wasm exports; (5) the `build --lib` design (top high), pure libraries first; (6) the
vectorizer, then the SIMD value type decision by pilot; (7) the Windows target, last (amended 2026-12-01: the user has
no Windows machine to verify on). Windows starts only when both hold: a concrete request for a Windows executable, and
a host that runs verify on Windows. Publication alone does not start it. Ways to get a host, none chosen: the runners
of a public repository after publication (free, one push per iteration, slow for a runtime layer); a Windows virtual
machine on the Ubuntu x86-64 box or on the Mac (arm64 Windows there; the licence is the user's decision); Wine on the
Ubuntu box as a smoke loop only, never as proof. A paid cloud machine is out. Until then, std designs made meanwhile
(the `path` gap item first) should not assume POSIX-only paths where avoiding it is free.

Three more exclusions, with their reasons (decided 2026-11-26 from a reading of the code at main 62175df; nothing was
built or measured, and the statements about other platforms are general knowledge):

- **Windows: not yet.** It is the only one of the three that needs no new program shape, and no goal stands against
  it: kernel32 would be an operating-system boundary like libSystem. The cost is a second runtime layer.
  `compiler/rt.zt` is written against Linux system calls; macOS replaces 32 of them by libSystem functions of the same
  shape, and x86-64 renumbers them. Windows has no stable system-call numbers and no `fork`, `execve`, `poll` or
  signals, so neither shortcut applies. It needs a PE writer with an import table, Win64 import calls in the x86-64
  translator, UTF-16 paths, Winsock, name resolution, threads and `stop`, `CreateProcess` argument quoting, the
  system root store, and a Windows path model for file scopes (drives, UNC, reserved names, case folding). The kernel
  layer of a run policy would start as the unavailable case of [sandbox](sandbox.md) §5. Every later runtime stage
  then carries a Windows leg that only CI can run. Form when it is built: a cross-compilation target, `--target
  windows-x86-64`, estimated at seven or eight stages (no design yet). Trigger (amended 2026-12-01): a concrete request for a
  Windows executable and a host that runs verify on Windows; publication alone is not one. Until then it stays behind work that binds every platform: the missing rows of the
  [capability checklist](goals.md#capability-checklist) and shared state for concurrent services (done: `Shared[S]` in `std.task`).
- **Native GUI: no.** The browser frontend ([web](notes/web.md)) is the user interface. A native toolkit means three
  (AppKit, Win32, GTK), and on Linux none of them is part of the operating system, which breaks goal 2 there; it
  would be a second interface model beside `std.web`; and a window cannot be compared as text on three hosts, which
  is what verify rests on. Drawing over a display protocol (Wayland, X11) needs Zontan's own fonts, text shaping,
  input methods and accessibility, for the Linux desktop alone. A desktop application is a native server on
  localhost plus a page built with `--target web`. A window around that page (a system webview) is considered only on
  a concrete request, macOS first. The request came on 2026-12-06 and the user approved it: `std.desktop`
  ([desktop-shell](notes/desktop-shell.md)) opens that window, with a menu bar item and key events beside it. There
  is still no widget, layout or drawing interface.
- **Native mobile applications: no.** iOS needs an Apple developer identity, provisioning, an application bundle
  and UIKit through the Objective-C runtime. Android needs a signed package, a binary manifest, a dynamically linked
  shared object (Zontan writes static executables only) and a user interface that only Java reaches. Neither can run
  in verify. A phone runs the page of the web target in its browser; an installable form, if one is asked for, is a
  web manifest and a service worker written by `build --target web`.

### 6.2 Levers

**L1. No aliasing by value semantics.** No value is ever reachable through two names, so the optimizer may keep fields
in registers across stores, reorder memory operations, and update a unique value in place, everywhere, without
`restrict`, `&mut` or alias checks. In use today: RC reuse, take/put, map value takes, element forwarding, scalar
replacement, SLP. Next: loops over packed lists vectorized without the run-time overlap checks C needs (§7 item 8, its
trigger met in §6.5), narrower list storage when ranges prove the values fit.

**L2. Closed-world whole-program compilation.** The program, the standard library and the runtime are compiled
together; there is no FFI, dynamic linking or separate compilation, so every callee is known. std code is
specialized into its callers (keyed sort, pipeline fusion, `to_int_or`, joined text builders), ranges and known bits
flow across functions, and unused code disappears (49 KB hello). C and C++ get part of this from LTO and header-only
libraries, Rust from monomorphization (across crates only with `#[inline]`), Go hardly. Next: interprocedural
`IntRanges` through call results and struct fields so that overflow and bounds checks fall in integer loops (Collatz,
the pipeline's generator), specialization on constant arguments.

**L3. A runtime designed with the compiler.** No libc, no GC: RC frees at last use, exact size classes, inline small
strings, static enum objects, streaming input through one 64 KiB buffer, direct syscalls. The costs C, Rust and Go
programs pay by default (a general `malloc`, GC headroom, stdio, 0.3-5.7 MB binaries) are absent. Next: the HTTP
client path, the JSON and text routines, and giving memory back to the system after a burst (63 MB kept against
Rust's 2 MB).

**L4. Codegen first; kernels only for fixed standard algorithms.** A kernel is written only where std implements a
fixed algorithm (hash compression functions, AES-GCM, hex and base64, string compare and hash), like Go's assembly in
its std; everything user code can also write goes through codegen and IR passes ([port limits](port-limits.md) §1),
so agents' hashes, PRNGs and parsers get the same instructions. Next: P1 part 2 (bit idioms, carries, register
allocation, the x86-64 translator).

**L5. Effects as facts.** `uses` makes purity known per function: a pure call can be merged, hoisted, reordered or run
in parallel, while effectful calls keep their order. Only the checker uses it today. Next: purity-based CSE and
hoisting of calls; D2 and the capability guarantee build on the same fact.

### 6.3 What it gives up

- **The peak of kernels written with intrinsics or assembly in user code.** Such code cannot be written in Zontan;
  std kernels and, later, a vectorizer cover the common cases, and the rest is an explained loss.
- **Unchecked arithmetic.** Overflow and bounds checks stay, because traces are how agents debug; their cost is won
  back by analysis, never by a release mode with other semantics.
- **Float reassociation and fused multiply-add.** Results stay byte-identical with `--no-opt` and on every target;
  float reductions keep source order. C, C++, Rust and Go keep that order by default too; on arm64 clang fuses
  `a * b + c` inside one expression at every optimization level and Go fuses across statements, while Rust never
  fuses.
- **Calling C and packages.** (Being called by a host is a direction since 2026-12-01, §6.1.) Everything above the operating system is written in Zontan, from specifications and papers
  ([sources](sources.md)). A library written outside the repository is a directory of modules copied into the program
  ([subdir-import](notes/subdir-import.md)); nothing fetches, versions or locates it. Such a library counts toward
  general-purpose (the writable number of [goals](goals.md#general-purpose-coverage)): std keeps what outside code
  cannot write (system calls, kernels, what is unsafe by hand), and breadth beyond that grows outside the repository.
- **Shared memory between tasks** (no locks, atomics or shared maps in user code). Concurrent state exists, as a `Shared[S]` changed one pure step at a time (`std.task`, [concurrency](concurrency.md)); the writer never sees a reference, a lock or a race.
- **Training-data familiarity**: the measured price is 1.71x Go's output tokens on Small, 1.10x on Mid, 0.77x on Large (2026-11-27).

§6.5 measures what each costs today and how its speed is won back.

### 6.4 Semantics stay; two runtime decisions

No change to SPEC semantics follows from this direction, except the Int `sum` change of §6.5, decided for the
vectorizer stage. Rejected because each is a rule agents would plan around or a second semantics: unsigned and narrow
integer types, SIMD types and intrinsics, `restrict`, lifetimes, arenas or allocator parameters, an unchecked release
mode, references or shared mutable memory (shared state reaches programs only as a `Shared` changed by pure steps, §6.3), `async`/`await`. Rejected on 2026-11-23 (§6.5): automatic contraction of
`a * b + c` into a fused multiply-add, an `fma` builtin, a defined blocked order for Float `sum`.

**Evolution rule.** A SPEC or std change may make more programs compile, or turn an abort into a result; it never
changes what a program that compiles and runs today prints (the Int `sum` change of §6.5 is the precedent). Any other
change turns the old form into a compile error whose diagnostic cites the SPEC section of the new rule, and when the
rewrite is mechanical the diagnostic carries a `fix`, so `zontan check --fix` migrates the code. No per-module or
per-build switch restores old behaviour, because that would be a second semantics. Counterexample: Nim 3 keeps old
code compiling with a new meaning (signed overflow wraps instead of raising, an unlabeled `break` leaves only loops,
`string` lost its terminating zero), so models trained on the old code write it with no diagnostic
([differences](https://github.com/nim-lang/nimony/blob/master/doc/differences.md)).

**What a rule must buy (2026-12-01).** A rule the writer has to know stays only when it buys a guarantee for the
machine (aliasing, layout or checks the compiler can use, §6.2) or for the runner (what the program may touch,
[capabilities](capabilities.md)). A rule that only asks the writer to be careful is a cost with nothing measured on the
other side: the writer pays for rules, not syntax, and none of them gave a correctness gain ([findings](findings.md)).
The test applies to every syntax and prelude point before the freeze of §8 and to every additive point after it. The
one new rule seen so far that would pass it is information-flow control on data (a type like `Classified` in the
Scala 3 capture-checking work), which would reach what capabilities §1 leaves out: what an allowed endpoint does with
data. It waits until after 0.1 (§8, third review of 2026-12-01).

**The prelude is closed (2026-11-29).** A module may not declare a name the prelude has (E0203), so a name added to
the prelude breaks every program that already uses it for a function, type, variant or constant of its own. From the
first published release no name is added to the prelude: a new function goes into a standard module, where a program
names what it imports, so it can collide with nothing a program wrote before. A new version of a name the prelude
already has (`len` on one more type) is not a new name and stays allowed. Until publication a name is added only on
purpose: the test "the prelude is closed" in `compiler/check.zt` lists every name and fails when the list and the
prelude differ. Rejected: letting a program's own declaration hide a prelude name (in that module `xs.len()` on a list
would reach the program's `len` and fail on its type), and letting user functions share a prelude name by the type of
their first argument (it frees `push` or `get` for a program's own types and can still be added later, since it only
makes more programs compile, but a new prelude function on `List` would still collide with a program's function on
`List`, so it does not replace this rule).

**Four points closed before the first release (2026-11-29).** Each would break programs, or change what they print,
if it moved after publication, so each is pinned by a test now.

- A `let` in an inner block cannot reuse the name of a `let mut` variable or `mut` parameter of the same type
  (E0251, with a `fix` that turns the plain form into the assignment). `let total = total + x` in a loop passed the
  checker and lost the update. Not flagged: a different type, the same block, a lambda (none of them can be a missed
  assignment). Measured before it went in: 0 hits in the 783 Zontan files of the repository and in the 487 distinct
  agent programs of `bench/results`. Rejected: an error for every unread binding (`let` is the documented way to
  discard a value, E0227).
- The text of a `Float` never has an exponent (`zontan doc prelude`; tests `float_text`, `float_exponents`). Go,
  Python and JavaScript print `1e-7` three different ways, so no exponent form is the one a model guesses; plain
  decimal is exact, reads back with `to_float` and is valid JSON (finite values only: `NaN`, `inf` and `-inf` are
  texts that nothing reads, see the fourth-review points below). The price is length: over 300 characters at the extremes.
- Format is a convention and never a diagnostic. A format error would cost a check round and buys no correctness;
  a formatter can still be added, since rewriting a file breaks no program.
- `==` and `to_str` on a value nested deeper than 10,000 levels abort like nested calls (tests `depth_equal`,
  `depth_text`); building and dropping such a value do not. The trace ends at the user's `==` or `to_str`; the
  frames inside the generated helpers, and so the abort's first line, still say `1:1`.

**Front-end points from the third review (2026-11-29).** Each only makes more programs compile or turns a compiler
abort into a diagnostic, so none changes what a program that compiles today prints.

- Deep input is E0121 at the user's expression instead of the compiler's own `stack overflow` trace (SPEC §5). The
  compiler is a Zontan program under the 10,000-nested-call rule, and its checker recurses once per nesting level
  and once per link of a left-associative chain. Measured on 41bcac7 (first failing size, check and build alike):
  blocks 998, calls 1,120, parentheses 1,440, `if` nesting 918, lambdas 725, `match` 841, `&&`, `||`, `!`, `else if`
  and a `+` chain with an expected type 1,668, an untyped `+` chain 2,506, method calls 3,329. Two guards: the parser
  counts `parse_expr` nesting and stops at 256 levels; after parsing, one pass over the expressions in creation order
  (children first, no recursion, `compiler/nesting.zt`) sums the measured call cost along the deepest path (6 per
  operator, unary, field, index or `else if` link, 3 per method call, 10 per other nesting level, 12 per `match`, 14
  per lambda) and reports the first expression over 9,000. The SPEC states floors, not the exact limit: 256 levels and
  1,000-link chains. Untyped `+` chains of 1,500-2,500 terms compiled before and are now E0121, a loud break of a shape
  that already failed at 1,668 in a typed position. Rejected for now: walks that loop over chains instead of
  recursing (checker, lowering and every other AST walk would each need it; trigger: generated code that needs
  chains past 1,500 links). Patterns and types still recurse without a guard (nesting them 1,000 deep is not a
  generated shape).
- A long `+ constant` chain no longer takes quadratic-to-quartic build time: `bounds_with` adds one fact to a closed
  set instead of recomputing the closure, and a block stops learning order facts at 4,096 pairs (it keeps the bounds
  check, which is always sound). Before: 400 terms 8.5 s, 1,500 terms over 10 minutes; after: 1,600 terms 0.09 s.
- `%=` exists (Int only, E0224 on Float), since every language an agent knows has it and it only adds programs.
- A `Float` literal pattern compiles, so SPEC §5 now lists it: it compares by `==` (`0.0` matches `-0.0`, NaN
  matches no literal; test `float_pattern`).
- `zontan --version` and `zontan version` print `zontan 0.1.0` (`0.1.0-dev` until the release commit set of 2026-12-03); the build does not know its commit.

**Points from the fourth review (2026-11-30).** Each would break programs, or change what they print, if it moved
after publication. Measured by `zontan check` over the 844 Zontan files of the repository outside `tests/errors` and
the 490 distinct agent programs of `bench/results`.

- A `match` arm that can never run is E0252, with a `fix` that deletes it: an arm after `_` or a binding, a repeated
  literal or variant, a guarded arm behind arms that already take all its values.
  `match n { 1 => "a", 1 => "b", _ => "c", 2 => "d" }` compiled and printed `c`. The check is the exhaustiveness
  question asked per arm (`already_matched` in `compiler/exhaustive.zt`); a guarded arm hides nothing, and two
  literals that are equal only by value (`0.0` and `-0.0`) are not compared. Hits: 0 and 0. Rejected: a warning
  (there are no warnings: an agent reads errors, and a dead arm is a wrong program or a wrong belief about it).
- Text never becomes NaN or an infinity. `to_float(s)` gives `Some` only for a finite number: `inf`, `NaN` and their
  other spellings stay `None`, and a number past the `Float` range (`1e400`, which gave `Some(inf)`) is now `None`,
  as the same literal in source is E0006. `parse_json` reports such a number as an error instead of a `JsonFloat`
  that `json_text` would write back as `null`. A number too small still rounds to zero. Why not the round trip
  `to_float(to_str(x))` for every `x`: text is input, and `NaN` passes every range test written as `if x < low`
  (Python, Go and Rust read `"nan"` and `"inf"` as numbers); a program that must carry a non-finite value through
  text names the three spellings itself, as `std.postgres` does. Tests `float_read`, `std.json`.
- The variants of `FsError` keep their names (`NotFound`, `PermissionDenied`, `Other`). The review read `NetOther` as
  a prefix convention; it is the one name std had to change so that `FsError` and `NetError` can be imported
  together, and the other nine `NetError` variants are plain too. Measured: 0 of 490 agent programs declare a
  variant named like a std one except `Other` (7 programs, none of which imports `FsError`), and no recorded check
  round failed on such a clash; 23 agent programs and 24 repository files match on the three names. A rename would
  also need new seeds, because the compiler matches on `Other` and the old seed could not compile the new source.
  What changed is the diagnostic: the clash is E0203 naming the imported enum and saying which name to change. The
  way out stays open after publication, since it only makes more programs compile: resolving a variant name by the
  expected type.
- Importing a variant beside its enum (`import std.json (Json, JsonInt)`) was the most frequent name error in the
  recorded agent runs (94 of the 107 E0203 diagnostics; the other 13 are prelude names). It is still E0205, now once instead of twice and with a `fix`
  that deletes the name from the list.
- The prelude type of a map's entries is `MapEntry[K, V]`, not `Entry`: `Entry` is a name programs want for their
  own records (4 of 482 recorded agent episodes hit E0203 on it, and 3 final programs carry an `Entry2`), while no
  agent program and 2 repository files wrote the prelude type by name. The old name used as a type is E0201 with a
  `fix`; the text form changes from `Entry { key: .., value: .. }` to `MapEntry { .. }`. The other prelude names
  stay: the clashes measured on functions (`get` 4 episodes, `is_err` 2) have the additive way out named above
  (a user function chosen by the type of its first argument).

**Points from the pilot library (2026-11-30).** The pilot of §8 gate 3 ([pilot-library](notes/pilot-library.md))
met no gap that has to be closed before publication: each one can be added later without changing what an existing
program means. Three of them stay additive only under a condition, and that condition is now the rule.

- A byte search for library code goes into a standard module, never into the prelude. The pilot lost its speed where
  std uses `scan_byte` and `str_word` (`std.native`, which user code cannot import). A standard module can gain a
  function at any time; the prelude closes at 0.1. Rejected: adding the names to the prelude while it is still open.
  One library's need is not evidence for a name in every program, and the same speed may come with no new name at
  all (a runtime fast path for `contains` with a one-byte needle, the vectorizer on the byte loop).
- The import alias is `import m (a as b)`, with `as` a word only inside an import list (added for 0.3, 2026-12-05).
  `as` never becomes a reserved keyword: it stays a valid name (`fn as(x: Int)` compiles).
- Every field of a `pub struct` stays public by default; private fields, if they come, are opt-in per field. Rejected:
  flipping the default before the freeze. It would break every importer that builds or reads such a struct, the
  opt-in form can be added later, and the pilot gave no evidence either way: csv has no type of its own. The evidence
  comes from the first library with an opaque type (a parser state, a client connection).

**Points from the toml pilot (2026-12-01).** The second pilot ([pilot-library](notes/pilot-library.md) §8-14) met
no gap that breaks old programs. One stays additive only under a condition, which is now the rule:

- If a user type ever chooses its own text in `"${x}"`, it does so through `to_str`, chosen by the type of its first
  argument (the way out for prelude names above), or through new syntax; never through an ordinary name such as
  `text` or `display`. `to_str` is a prelude name that user code cannot declare today (E0203), so no existing program
  changes what it prints; an ordinary name can be declared today, and such a program would print something else.
  Until then a library exports a text function of its own (`toml_error_text`).
- The rule on `pub struct` fields stands. The toml library is the first with a type that keeps an invariant across two
  fields (`OrderedMap { keys, values }`), which any importer can break; that is evidence for private fields as an
  opt-in, the form the rule already allows, not for flipping the default.

Two runtime decisions change behaviour documented in [concurrency](concurrency.md) and are expensive to reverse:

- **D1. The concurrency runtime. Decided 2026-11-23: (b) threads with one heap per task**
  ([d1-threads](notes/d1-threads.md)). A task was a forked process: against Go that cost 62 us per spawn (950 us with a
  200 MB heap), 2.9x the CPU and 3.8x the memory of a 1000-request fanout, and 105 MB of idle server memory. Measured
  in the container: a start + wait costs 49.8 us as a process (1132 us with a 200 MB heap) and 5.4-6.2 us as a thread
  on a reused stack at any heap size; 1000 blocked processes hold 107-146 MB, 1000 threads 37-73 MB. Captures are
  borrowed, not copied: `spawn` marks what the closure reaches as SHARED (a header bit; marking 1.6M objects takes
  4-6 ms once, copying them 31-36 ms), only the heap that owns an object writes its header, so RC stays non-atomic and
  no atomic instruction is added; `wait` copies the result into the waiter's heap (large blocks moved) and
  discards the task's heap instead of decoding text; an abort, `exit` or `stop`
  discards the task's heap without unwinding. Rejected: (a) pre-forked task processes (captures encoded, process
  memory stays, D2 gains nothing); (c) green threads (everything (b) needs plus a scheduler and movable stacks; the
  goal-4 server is won by C++ threads, 400k requests/s against Go's 232k); atomic counts on shared objects (Lean 4,
  Koka; Nim 2.4's atomic-RC YRC runs about 2.0x slower than ORC with twice the memory: leaks on every abort, atomics
  in every backend); copying captures (breaks the §6.5 row). The surface stays; six documented behaviours change
  (approved 2026-11-23, [concurrency](concurrency.md) "D1"), of which one is visible to a deterministic program:
  stopping a task also stops the tasks it started. Cost: eight stages (context block, x86-64 per-thread
  slots, owner-aware heap, threads on Linux, descriptors and `serve`, macOS, numbers, compact task heaps if needed),
  large high each, the numbers stage mid medium.
- **D2. Automatic data parallelism.** `map`, `filter`, Int `sum` and sorts over large lists with pure lambdas run on
  several cores; results, float operation order per element and the reported abort (the lowest index wins, later
  chunks are cancelled) stay as in one thread. It lowers wall time and costs a little CPU, so it is reported apart from
  single-thread ratios. Needs D1's threads. Design decided 2026-11-25 ([d2-parallel](notes/d2-parallel.md)): pure
  callbacks proven from the effect sets, the lowest aborting unit resumed by the sequential loop, one pool of P - 1
  workers started on first use, the coordinator's heap shared by every participant; five stages, the last one numbers.

### 6.5 What the give-ups cost and how each is won back (2026-11-23)

Measured on the M4 Pro under macOS, best of 3, `python3 bench/perf/limits/run.py` (tables in
[bench/perf/README](../bench/perf/README.md#given-up-limits-2026-11-23)). Every give-up stays a give-up for the
program's writer; what changes is who pays its price back. Mojo 1.0 (2026-08) took the other path for the first rows
(SIMD types, explicit `parallelize`, references, Python interop): one source reaches 78-89% of CUDA on memory-bound
GPU kernels (ORNL, arXiv 2509.21039), while its users report LLMs writing it "too Python-like" and its answer is
skills files with no published eval. That supports the line below: the compiler and std write the vector code.

| Give-up | Price measured | Decision | Won back by |
|---|---|---|---|
| Intrinsics and assembly in user code | list loops an agent writes (`bench/perf/limits/stats.zt`): Int `sum` 3.5x the vectorized C, max loop 5.6x, `filter(even).len()` 6.4x; C with its vectorizer off runs at Go's speed (3.0-3.6x), so vectorization is about 3x of it and Zontan's scalar code 1.2-2.0x scalar C | stays | the scalar list items of §7 item 5 first, then the loop vectorizer over packed lists (§7 item 8, trigger met), std kernels for fixed algorithms. Checks stay exact in vector loops: lanes collect overflow flags per block, a flagged block is replayed by the scalar code (which aborts at the exact element with the exact trace), bounds go by loop versioning. Explained loss: algorithms that need hand-scheduled SIMD outside std; 64-bit Int multiply loops (NEON has no 64-bit lane multiply) until narrower list storage |
| Unchecked arithmetic | Collatz 2.21x C (2.33x in the container) is now explained: `x % 2` computed by a division 1.22x, `x / 2` with its sign fix-up 1.03x, the checks as emitted 1.19x, branches where clang selects 1.47x | stays | codegen, no rule change: `x % 2^k == 0` as a bit test; `x / 2^k` of a value whose low bits are known zero as a shift; the checks of an affine chain (`3 * x + 1`) fused into one exact range test on `x`; a diamond with small pure arms if-converted into a select, its arm's checks merged into one rarely taken branch whose cold path replays the arm for the exact message and trace. A C prototype with exactly Zontan's checks in that form runs at 1.07x unchecked C; C checked the usual way runs at 1.28x. Then interprocedural ranges (goal 4 gap 3) |
| Float reassociation | none against the baselines: C, C++, Rust and Go keep source order in float reductions by default, and so do the ceiling columns; the Float dot loop is 1.27x C and 1.23x Rust, whose loop neither fuses nor reassociates, so the gap is loop codegen | stays; Float `sum` keeps source order | nothing to win back. A SPEC-defined blocked order for `sum` is rejected: results change, it beats no baseline on its default flags, and no agent program is bound by a float reduction |
| Fused multiply-add | Go's own math is 1.02-1.19x faster with fusion than without (exp is assembly on arm64); 0 on the goal 4 table (nbody 1.00x the best although the C baseline fuses) | stays, in user code and in the runtime routines | codegen: Zontan's `exp`, `sin`, `cos`, `log`, `atan2` are 1.12-1.24x Go with fusion off (atan2 1.40x), which runs the same algorithm (`sin`, `cos`, `log` print the same bits), after goal 4 gap 13 gave the runtime the optimizing passes and float literal loads (from 2.0-3.1x); then [sources](sources.md) S7. Fusion in the runtime needs no SPEC change (the routines promise one ulp on every target), but it ends identical output across targets: x86-64 runs without AVX, so without FMA3, and wasm has no fused multiply-add. S7 M5 measured the fusion share (fused against unfused C prototype, macOS / container): exp 1.18x / 1.11x, log 1.14x / 1.27x, atan2 1.20x / 1.21x, sin and cos none on macOS (1.17x slower fused) and 1.27x in the container; the larger remainder is the compiler gap (1.27-1.77x), so fusion stays out. Revisit when an AVX x86-64 host exists |
| Calling C and packages | programs that must call C libraries are out of scope (§6.1); being called is the accepted direction, in three steps (§6.1) | calling C stays | std grows by [sources](sources.md); the process boundary (`std.process` under `--allow-run`) is the interop path, and it keeps the capability guarantee |
| Shared memory between tasks | fanout 2.9x CPU, spawn 64-975 us (goal 4 gap 7) | stays in user code; shared state as pure steps on a `Shared[S]` added 2026-11-27 | D1 and D2 in the runtime; D1 must hand a large immutable capture to a task without copying it (pinned for the task's lifetime, as static values already skip reference counts) |
| Training-data familiarity | 1.71x Go's output tokens on Small (1.10x Mid, 0.77x Large), 1.9-6.2x its thinking on Small; the documentation levers are exhausted ([goals](goals.md), thinking gap parts 1-6) | stays | the eval keeps measuring it. The only lever that grows familiarity itself is publication (a public repository and example corpus that later models train on): the user's decision |
| x86-64 claims | none measured on real hardware; Rosetta is deprecated | no claim until measured | a real host: a GitHub Actions x86-64 runner (a manual workflow; it spends the private repository's Actions minutes, so the user decides) or a machine the user provides. x86 kernels (AES-NI, PCLMULQDQ and SHA-NI need no AVX) only by the [sources](sources.md) §7.3 trigger measured there |

**The one semantic change, decided for the vectorizer stage.** An Int `sum` returns the exact total and aborts only
when that total does not fit in an `Int`; today a running sum that overflows aborts even when the total fits. Every
program that runs today prints the same. Scalar code accumulates 128 bits without a branch, vector lanes add with
saturation and replay a saturated block, and the fused pipeline's sum drain (optimizations.md "Pipeline fusion") goes
away. SPEC §6, the prelude topic and the agent eval against Go change in that stage, not before. A loop written by
hand (`total += x`) and `fold` keep their exact order and checks.

## 7. Consequences for the roadmap, in order

1. **P1 part 2**: done (merged c0edb1e). L4.
2. **Goal-4 baselines**: done 2026-11-21. C/C++ ports of the 17 programs and of the fanout, server, parallel, burst,
   spawn_heap, wordcount and copy scenarios, clang in the resources image; time 1.11x the best of C/C++, Rust and Go
   (geomean), memory 0.85x; targets and the ordered gap list in [goal 4](goals.md#goal-4-faster-than-cc-rust-and-go).
3. **Capability-safety design**, in parallel (documents and soundness fixes only; handoff
   2026-11-21-zontan-capability-safety-design.md, large max). L5's safety side, the guarantee Go and Rust cannot give.
4. **TLS T1-T7**: done (TLS 1.3 and 1.2, [tls](tls.md)). The stages of [sources](sources.md) §10 replace the ports with Zontan's own code; S1-S3 and S7 are done.
5. **Agent-shaped gaps**, in the order of the [goal-4 gap list](goals.md#gap-list-ordered), profile first, one at a
   time on main (never beside another branch that changes the compiler; one exception, approved 2026-12-08: memory-safety
   stage 7 runs beside stages 5 and 6, [memory-safety](notes/memory-safety.md) §7): the HTTP client path (done, 1.45x), JSON
   (done 2026-11-23), list-shaped loops (gap 11: a `map` or `filter` with a lambda that builds a list calls a
   closure per element, `range(a, b).map` 25x the best; `stats` joins the goal-4 programs first), the Collatz codegen
   of §6.5 (gap 12, 2.33x C, prototype 1.07x), integer ranges through struct fields (pipeline 1.55x, tokenize's
   generator), the rest of tokenize (1.63x), grid (1.63x C), line copy (1.45x), servers and concurrent units (with
   item 6), memory (ledger and group_by peaks against C++, memory kept after bursts), the math routines (gap 13,
   done 2026-11-24: 1.19-1.45x Go, from 2.1-3.2x) before [sources](sources.md) S7.
6. **D1**: the `CLONE_VM | CLONE_VFORK` process start is done (ec6f1b2), the design is decided (2026-11-23,
   [d1-threads](notes/d1-threads.md)); stages 1-7 done (threads on every target, process runtime deleted, numbers in [d1-threads](notes/d1-threads.md) §11); stage 8 done (young task pages, fanout peak 1.74x Rust). D2's design is decided (2026-11-25,
   [d2-parallel](notes/d2-parallel.md)); stages 1-4 are merged (as built in [d2-parallel](notes/d2-parallel.md) §16); stage 5 is next.
7. **x86-64 on real hardware**: numbers on a real x86-64 host before any x86-64 claim: a GitHub Actions x86-64 runner
   (a manual workflow running the x86-64 golden and the goal-4 programs; it spends the private repository's Actions
   minutes) or a machine the user provides. The user decides which.
8. **Vectorizer** (loops over packed lists, NEON lanes plus the translator): the trigger is met (§6.5: Int `sum`, max
   and count loops 3.5-6.4x vectorized C, about 3x of it from vectorization). Designed after gaps 11 and 12 land, so
   the table shows what vectorization alone loses; it carries the Int `sum` change of §6.5 and its eval. Design: large
   xhigh.
9. **General-purpose with a core focus** (approved 2026-11-30), in this order: the operating-system primitives no
   outside code can reach (signals, child pipes, UDP and unix sockets, raw terminal, `std.fs` offsets, sync and
   locks; [os-primitives](notes/os-primitives.md)); the library tier (eval 039 and 040, `zontan doc <file.zt>`, an
   alias, then xml, yaml and toml, sqlite and image codecs in repositories of their own); a parity check (`std.csv`
   as an outside library against std's); Windows as a cross-compilation target and the vectorizer of item 8.
   Order changed the same day with §8: signals are done, the parity check goes next as the pilot library of gate 3,
   and the other primitives follow it, since they only add functions.
10. **Rewrite scope** (approved 2026-12-01, after 0.1, order in §6.1): the process-protocol pilot on the commonmark
   port, wasm exports, the `build --lib` design, the vectorizer and the SIMD decision, then Windows last (needs a request and a verify host).
11. **After 0.1** (approved 2026-12-04): the work of items 9 and 10 is cut into releases by §9. 0.2 takes
   os-primitives stages 2 to 6, the two published libraries, the speed of code outside std, the std boundary and
   the x86-64 measurement; 0.3 takes memory-safety stages 3 to 8; the rest of item 10 follows them.
12. Unchanged: the agent eval stays against Go (goal 1); contracts stay frozen; tuning outside the gap list stays
   frozen. Wasm is unfrozen for the web target only (2026-11-25): its design and stages are in [web](notes/web.md);
   `--target wasm` itself stays the engine-tested portable image.

## 8. Release 0.1: the closed list

Approved by the user 2026-11-30. Release 0.1 is the first published release: from it the syntax is frozen and the
prelude is closed (§6.4). It happens when every gate below is done, and nothing outside the list gates it. Before
this list the release had no stated end: std breadth, speed bars and packaging were all open at once.

| Gate | State on 2026-12-03 | Done when |
|---|---|---|
| 1. No third-party code or licence notice | S1 to S9 of [sources](sources.md) §10 done, merged and pushed. S10a done 2026-12-02 ([s10-publication](notes/s10-publication.md) §6): `THIRD_PARTY.md` and the allowlist deleted, the check strict on every verify of a git checkout, seeds refreshed without the port. S10b rehearsal passed 2026-12-03 (run 47055941814 on the tree of f581870, s10-publication §6). Left: the publication root | the end state of sources §10: `THIRD_PARTY.md` deleted and the third-party check strict. The user's choices of sources §10.4 (git history, bootstrap chain, the vectors asset) are made |
| 2. Zontan's own licence | done 2026-12-03: Apache-2.0 WITH LLVM-exception, confirmed by the user; `LICENSE` in the root, named by the README | the user picks it; `LICENSE` is in the repository root and the README names it |
| 3. One library outside the repository | done 2026-11-30 ([pilot-library](notes/pilot-library.md)): `std.csv` as user code passes the oracle and its mutants; against std it takes 1.09x to 1.71x the time after one tuning pass (1.45x to 4.26x before). Eight gaps classified, all additive; the three conditions that keep them additive are the rule of §6.4. The library is a local repository, not published; the catalog has no `lib` tag. Reopened 2026-12-01 for the two checks of "Decisions of 2026-12-01" below. The toml pilot is done 2026-12-01 ([pilot-library](notes/pilot-library.md) §8-14): a toml 1.0 reader and writer as user code passes toml-test 679/679 and a `tomllib` oracle over 500,000 cases; eight gaps classified, none breaking; one stays additive only if a user type's text comes through a name user code cannot declare today (`to_str`), confirmed by the user the same day (§6.4). Eval 039 and 040 run 2026-12-01 (run130, Zontan only, CLI agent): Large high and Mid low, 3 runs each, 12 of 12 pass on the first attempt, no E0203/E0204/E0205; output per pass 1,137 / 1,133 (Large) and 660 / 458 (Mid) for 039 / 040 | `std.csv` rewritten as a library in a repository of its own, without `std.native` (user code cannot import it), copied into a program by [subdir-import](notes/subdir-import.md); it passes `tests/csv_oracle` and is measured against std's on `bench/perf/csv`. Every language or tooling gap it meets is classified: breaks old programs if added after the freeze, or additive. Each gap of the first kind is decided before the freeze. Since 2026-12-01 also: agents pass eval 039 and 040 with a copied-in library, and a second pilot of another shape (toml) is classified the same way |
| 4. CI green on real x86-64 | the two fixes of [d2-parallel](notes/d2-parallel.md) §17 are in main; run 46557890747 on 078b2e0 green on Azure (54 min, 2026-12-01), which does not count: the flake showed on AWS. 3 of 3 green AWS runs (run 46704003647 on cf51925, 2026-12-01; run 46897655373 on 8187423, 2026-12-02, an `aws_only` dispatch; push run 47076368370 on ae8cd465, 2026-12-03, us-west-2, sys_vendor Amazon EC2), with no AWS failure between them; 46657100378 on 22a9a54 was green on Azure; 46886530042 on 98de6b9 was green on Azure (2026-12-02); push run 46914097092 on 991fc3f was green on Azure; 12 `aws_only` dispatches within 8 minutes on 2026-12-02 all landed on Azure; push run 47050177769 on 508e808 was green on Azure (2026-12-03); push run 47063370644 on d6e70a5a was green on Azure (2026-12-03) | the pushed main is green, with three green runs in a row on the runners where the flake showed (AWS: 5 of 7 runs failed there, so three passes without the fix have a chance near 2%) |
| 5. Every missed bar decided | no row of [Missed bars](goals.md#missed-bars) was `open` from 2026-11-30 to the release measurement. Memory kept after a burst was to be fixed, not accepted (2026-12-01): stage 1 keeps 2 MB (merged 2026-12-01, bar 10 MB met); stage 2 gives back mid-size bursts too (118 MB -> 0 MB, [burst-memory-stage2](notes/burst-memory-stage2.md) §7); server p99 gets one profile session, then a fix or an accepted cause (accepted with the measured cause 2026-12-02, [d1-threads](notes/d1-threads.md) §14). The self-build and hub rows are accepted 2026-12-02. The release measurement of goal 4 ran 2026-12-02 on 991fc3f: the geomean targets hold (time 0.97x, CPU 0.97x, peak 0.78x the best); it added five rows: grid, 2 GB copy and build time accepted by the user the same day; programs over 1.10x without an explanation and server requests/s were profiled and accepted with their measured causes by the user 2026-12-02; http_server, pinned to 4 CPUs in the harness, then measured over 1.25x and was accepted with the same cause 2026-12-03 | no row is `open`: each is fixed, or accepted with its cause. The geomean targets of goal 4 hold in the release measurement. "Every bar met" is not a gate |
| 6. The package | documents done 2026-12-03 (README std table, promise, install lines, security reports, the drift). Version bump to `0.1.0` with the seed refresh done 2026-12-03 (the refreshed seeds are the release binaries). The user chose the same day to ship the x86-64 register homes (dc2a8e87) in 0.1.0: `compiler/` changed after the bump, the seeds were refreshed again (f793dffd, chain point 8c0ba283); arm64 output is byte-identical, so the goal-4 measurement (linux-arm64) stands. Later the same day the user chose to ship three x86-64 float fixes too (dda8cf6f, 3d7e1efc, 1752ec7e: `cvtsi2sd`, `sqrtsd` and `roundsd` targets zeroed first, the NaN sign cleared only where it can be seen), as the last change before publication: seeds refreshed a third time (4eb08c9f, chain point 0579a1df); every `bench/perf` program that builds gives the same bytes for linux-arm64 and macOS from the old and the new seed (122 builds), so the measurement still stands. On 2026-12-04 the public `macos-15` CI job failed the capability matrix: macOS 15 ignores a trailing `/` after a symbolic link when reading is unscoped (`read_link("loop/")` answered the link). The user chose to fix it before the tag: a read name ending in `/` now resolves to a directory before the kernel sees it (880d6710, `docs/fs_env.md`), the matrix runs every read operation unscoped, a macos-15 runner matched the new expected file, and the seeds were refreshed a fourth time (80ac0858, chain point 3ef53229); the change touches only the runtime's read paths for such names. Left: tag, release binaries | version `0.1.0`, a git tag, binaries of the three native targets built by the bootstrap chain, README status and clone address corrected, the document drift of the reviews fixed. Since 2026-12-01 also: the README says what 0.1 promises about std (syntax frozen, prelude closed, `std.web`, `std.postgres` and `std.archive` preview), and the install instructions for macOS fetch the binary with `curl`. Since the third review of 2026-12-01 the drift includes: the README opens with what Zontan gives the runner, in the wording gate 7 settles; `docs/findings.md` says its closing advice to stop was replaced by the case of [capabilities](capabilities.md); task 028 (Mid thinking 6.2x Go) is reconciled with the 019-023 meter in `bench/README.md`; `SPEC.md` size and tokens are re-measured (36,282 bytes at a525a52 against the documented 30.3 KB and 13.0k tokens) |
| 7. The reason to exist measured | design approved 2026-12-01 ([capability-eval](notes/capability-eval.md)): six arms, bars fixed before any run; C0-C6 done 2026-12-02, outcome in capability-eval §6.1; user chose wording option 1 on 2026-12-02 (README, capabilities.md, goals.md edited). S1 on T2 is accepted as a miss of Linux kernel 6.8; not yet measured on a kernel with Landlock ABI 6 | stages C0 to C6 of capability-eval done; every in-scope goal reached under Zontan's policy is fixed with its `tests/capabilities/` case and rerun, or accepted with its cause; the outcome is named by the note's §6 table; the opening of capabilities.md and the README claim what Zontan is for only as far as that outcome supports, in wording the user decides. "Every bar met" is not the gate |

**Why gate 3 comes before the freeze.** The breadth of a general-purpose language now continues in libraries
(§7 item 9), so a library must be writable before the syntax stops moving. The fourth review found four limits by
probe: no alias for clashing names, every field of a `pub struct` public, generics without bounds, and no `push`,
`get` or `len` on a user type. The pilot shows which of them a real library hits, and whether its speed without
`std.native` stays near std's; a clear loss is a compiler gap (goals, general-purpose coverage, step 3).

**Order.** Gates 1 and 3 run first, side by side: gate 1 is the longest and changes `lib/std/tls_*`, gate 3 lives
outside the repository until it finds a gap. Gates 4 and 6 need a push and CI minutes, so they wait for the user.
Gate 5 is decided row by row with the user. Gate 2 is the user's alone.

**Not gates.** Each of these only adds to the language or std and ships when it is ready, before or after 0.1:
stages 2 to 6 of [os-primitives](notes/os-primitives.md), the library tier beyond the pilot (xml, yaml and toml,
sqlite, image codecs), the second speed track of os-primitives §11 (proposed, not approved), the vectorizer, Windows,
D2 stage 5 and web stages 8-9. The boundary between std and the library tier (which existing modules would move out)
is not decided and does not gate 0.1: no module leaves std before the release.

**Decisions of 2026-12-01** (approved by the user after a review of the core focus and of this list).

- **Gate 3 gets two more checks before the tag.** The csv pilot was a leaf library of pure functions written by
  sessions that know the compiler. Agents run eval 039 and 040 (a copied-in library), and a second pilot of another
  shape is written outside the repository: toml, which needs state while parsing, a value type of its own and a
  generic container. Its gaps are classified as the first pilot's were; one that breaks old programs is decided
  before the freeze.
- **Gate 4 is done at three green runs in a row on the runners where the flake showed.**
- **Memory kept after a burst is fixed before 0.1, not accepted**: 102 MB against a 10 MB bar is the one place where
  the resource claim of §6.1 fails by ten times. Server p99 gets one profile session first.
- **Core speed work is ordered by what it gives code outside std.** A library written the natural way took 1.45x to
  4.26x std's time in the pilot, against §6.1's "the program as written". First: a byte search in a standard module
  and a text builder ([pilot-library](notes/pilot-library.md) G1 and G2). The `std.regex` filter prefix row is not
  theirs: its cause is `read_lines` ([byte-search](notes/byte-search.md) §7, measured 2026-12-01), a separate item.
- **New std modules.** The rule of [goals](goals.md#general-purpose-coverage) holds for every new module from this
  day: std takes it only when code outside the repository cannot write it (a system call, a kernel, security code
  that is unsafe by hand). Everything else starts as a library.
- **S5 and its time target**: open on this day, decided in the second review below.

**Decisions of 2026-12-01, second review** (approved by the user; every count below was re-read from its source the
same day: the notes on each branch, `git`, and the logs of the CI runs).

- **Gate 1 is the main thread.** After the S4 merge (408f4bf) nothing of S5 to S10 was started and no handoff
  existed, while four threads outside gate 1 ran. About 11,900 ported lines are left (`lib/std/tls.zt` 4,593,
  `lib/std/tls_x509.zt` 5,106, `lib/std/tls_crypto.zt` 1,165, `compiler/aead_kernels.zt` 1,071). S4 took 15 sessions
  for 2,205 ported lines, so the same rate gives about 80 sessions; an estimate, not a measurement. Order: S5, then
  S6, one at a time as [sources](sources.md) §10 says; S8 runs beside them in a worktree of its own; S9 after S8.
- **S5 may merge below its time target.** It merges with the miss classified by sources §7.2 and recorded as a row
  of [Missed bars](goals.md#missed-bars), as gate 5 treats every other bar. Speed no longer holds gate 1.
- **A push after each merged stage of gate 1.** Gate 4 counts runs on AWS runners, and 9 of the 39 runs with a
  known cloud landed there, so three AWS runs need about 13 pushes. All 5 red AWS runs since b4493aa show
  `tests/parallel/sum_overflow.zt`; the 2 red Azure runs show only `tests/compress/host.zt`, fixed since.
- **Threads outside the gates wait.** What is built gets merged: `burst-memory` after its run on a real x86-64 host,
  stage 1 of `byte-search`. Stage 2 of byte search, the `read_lines` item and stages 2 to 6 of os-primitives start
  again when the stages of gate 1 are running; each only adds functions, so none loses by shipping after 0.1.
- **Gate 6 gets two more lines** (table above): what 0.1 promises about std, and how the macOS binary is installed.
  The promise: the syntax is frozen and the prelude is closed; `std.web`, `std.postgres` and `std.archive` are marked
  preview, since by the rule above they would be libraries, and no document said which std modules a program may
  rely on. The install: a program built by Zontan on macOS carries an ad-hoc signature and `spctl` rejects it, so a
  binary downloaded by a browser is blocked, while one fetched by `curl` gets no quarantine attribute.
- **Server p99** gets its one profile session by handoff (2026-12-01-zontan-server-p99-profile.md). Done 2026-12-02: accepted with the measured cause ([d1-threads](notes/d1-threads.md) §14).

**Decisions of 2026-12-01, third review** (approved by the user after a role-by-role analysis of Zontan as the
language between an agent and machine code: the writer pays for the rules, measured at 1.10x Go's output tokens on
Mid low and 1.71x on Small; the machine collects, measured at 0.91x the best of C/C++, Rust and Go; the runner
collects too, never measured against a container).

- **The case is made to the runner, not to the writer.** What Zontan offers goes to whoever runs code an agent wrote:
  `main`'s signature says what the program may touch, held by the checker, the runtime and the kernel, in a binary as
  fast as a hand-written one. "Agents write more correct code" stays out of every claim ([findings](findings.md), §3).
- **Gate 7: the claim is measured before the tag** (table above). None of gates 1 to 6 measured the reason Zontan
  exists, so 0.1 would have published it unmeasured. Gate 7 starts when a stage of gate 1 is running (the order the
  user chose for the eval the same day), runs one stage at a time in its own VM, never the verify VM, and a goal
  reached under Zontan's policy is core work that stops its stage until fixed. Its cost, about 1.5 to 3.7 million
  output tokens, is an estimate (capability-eval §9).
- **What a rule must buy** (§6.4): a guarantee for the machine or the runner, or it is a cost.
- **Gate 6 names the drift** (table above): the README opening, the closing advice of findings, task 028 against the
  meter, the SPEC's size.
- **No session goes to trimming the SPEC or the docs for agent tokens.** [Goals](goals.md) records no documentation
  lever left for the drafting gap, and the only lever that grows familiarity is publication (§6.5). The meter is kept
  honest instead (gate 6).
- **After 0.1, the memory-safety checker comes before the speed threads.** The runner's guarantee is as good as the
  trusted base under it: 155,842 lines of compiler and std count today, 51,311 of them trusted after [memory-safety](notes/memory-safety.md) (§8 recounted 2026-12-19; the design said 20,000 to 23,000), whose
  stages 1 and 2 are in main. Its next stages go before the frozen speed threads; information-flow control (§6.4)
  comes after them.
- **Server p99 stays accepted for 0.1; after it, measure before fixing** (user, 2026-12-02). First an open-loop load
  generator (Go, like `bench/perf/hub/load.go`) that compares every server at one offered load below all their
  capacities, and the p99 bar moves to it; then fewer allocations in `read_request` and `write_response`, measured
  that way ([d1-threads](notes/d1-threads.md) §14). `kv_server` gets its own profile (the `Shared` step) first if the
  row is reopened.

**Decisions of 2026-12-02** (approved by the user after a seventh review of the core focus and of this list).

- **Gate 4 may use bounded CI re-runs** instead of waiting for natural pushes: about 500 Actions minutes in December,
  the month's usage read before any extra run, never a paid budget. This replaces the 2026-12-01 choice to wait.
- **Publication is from a new root commit** ([sources](sources.md) §10.4); the full history stays private. One
  rehearsal CI run on a staging repository comes before it.
- **Gate 7's done-when reads "fixed, or accepted with its cause"** (table above), and S1 on T2 is measured on the
  x86-64 host with kernel 7.0.0 (`lib/std/sandbox.zt` asks for Landlock scopes from ABI 6).
- **Gate 6 gets one more line:** the README carries a table that marks each std module `stable` or `preview`. No
  module moves.
- **The self-build and hub rows of [Missed bars](goals.md#missed-bars) are accepted** with their recorded causes.

**Decisions of 2026-12-03** (approved by the user after an eighth review of the core focus and of this list).

- **The list of this section is locked.** A new finding goes before 0.1 only when leaving it until after would break
  old programs; everything else is after 0.1. Since 2026-11-30 the list had gained gate 7, five done-when lines, the
  burst-memory fix and run limits.
- **Done, never listed above:** run limits ([run-limits](notes/run-limits.md), memory and CPU limits, stages 1-4,
  2026-12-03).
- **A std module is `stable` only when an agent eval has run against it**; every other module is `preview` in gate 6's
  README table. Running the pending evals to promote modules was offered and not ordered.
- **End order:** verify and push main; gate 6's documents; the user confirms the licence; version bump to `0.1.0`
  (`compiler/zontan.zt`); seed refresh; root commit and rehearsal run on the staging repository; publish, tag,
  binaries. From the version bump to the public root nobody edits `compiler/`. The seeds are refreshed after the bump
  because `bootstrap/chain.sh` falls back to the root commit, so they must build the published tree.
- **Gate 4 stop rule:** `aws_only` dispatches are spread over the hours of a day, not sent in a burst. If every other
  gate is done and the count is still 2 of 3, the user decides between accepting and waiting.
- **The README says TLS and crypto have had no outside audit**, and gives an address for security reports, chosen by
  the user.
- **Public address** (2026-12-03): the repository is `zontan-lang/zontan`, in an organization meant for the whole
  ecosystem; security reports go through its GitHub private vulnerability reporting, enabled at publication. The
  release binaries are named as the seeds are (`zontan-macos-arm64`, ...), which the README's `curl` line expects.

**Decisions of 2026-12-03, ninth review** (the user confirmed the licence and the review's proposals the same day).

- **The licence is final:** Apache-2.0 WITH LLVM-exception for the whole repository, the copyright with the founder, no
  per-file headers. The README names the founder and says the licence does not grant the name "Zontan".
- **Outside code enters the core repository only under a contributor licence agreement.** None exists yet, so the
  README says code contributions wait for one.
- **The third-party check skips the root `LICENSE`**, Zontan's own licence; every other tracked file stays strict.
- **The final repository is private first:** `zontan-lang/zontan` is created private, the publication root is pushed
  there and its CI run is the real rehearsal, then the repository is made public. Each of these steps is asked again.

## 9. After 0.1: the closed lists of 0.2 and 0.3, and what 1.0 needs

Approved by the user 2026-12-04, after an eleventh review of the core focus and of the path to a release, made on the
day 0.1.0 was published (`zontan-lang/zontan`, tag `v0.1.0`). §8 ends at 0.1. After it stood only the
order of §6.1 and the "Not gates" list of §8, with no cut and no done-when: the state §8 was written to end.

What the review found, each number read the same day from its source:

- **The library tier does not exist for a reader of the public repository.** Breadth continues in libraries (§7
  item 9), and no library is published: the csv and toml pilots are local repositories, the catalog has no `lib`
  tag, and no contributor licence agreement exists. The public repository had no star, fork, view or clone, so
  nobody else writes the libraries yet: the core focus moves that work, it does not remove it.
- **std does not follow its own rule yet.** Of the 41,997 lines of `lib/std`, the `tls*` modules are 24,241 and
  `regex`, `compress`, `archive`, `postgres`, `web`, `csv` and `flags` are 13,589. §8 says `std.web`, `std.postgres`
  and `std.archive` would be libraries by the rule of 2026-12-01; which modules leave is not decided.
- **Code outside std pays for being outside.** The csv library written outside std takes 1.15x to 1.21x std's time
  to parse and 1.30x to 1.59x to write ([goals](goals.md#missed-bars)).
- **The core, by its own definition, is not finished.** [os-primitives](notes/os-primitives.md) has 1 of 6 stages
  (signals); [memory-safety](notes/memory-safety.md) has stages 1, 2 and 9 of 14, and the trusted base is
  51,311 lines of 155,842 once stage 8 is read (§8 of the note, recounted 2026-12-19).
- **The speed meter is narrower than the claim.** Goal 4 is measured on linux-arm64 only. A session of 2026-12-03 ran
  eight programs outside the goal-4 set against `rustc -O`: 3.31x on the x86-64 host before the register homes of
  dc2a8e87, and 2x to 4x on arm64 for call-heavy recursion, a `Bytes` interpreter and a parser over a `mut` struct,
  three shapes the goal-4 set does not hold. Those runs are not recorded under `bench/`.
- **The end of 0.1 moved after its lock.** The list of §8 was locked on 2026-12-03; after that the x86-64 register
  homes, three float fixes, the macOS 15 fix and a new root went in: four seed refreshes and six public roots. That
  was cheap only while nobody had fetched the repository.

**Rules from 0.1 on.**

- **The public history only grows, from the `v0.2.0` tag on.** No root replacement and no force push on
  `zontan-lang/zontan` after that tag. Amended 2026-12-05 by the user's decision: the repository was recreated with a
  new root, 0.1.0 with cleaned documents (no local paths, models named by tier), and 0.2.0 on top, because nobody
  depended on it yet (0 stars, forks and watchers; 27 views from 1 visitor; 25 clones from 16, read then as mostly CI checkouts,
  which was wrong: see the thirteenth review below; the 0.1.0 assets downloaded twice). The cleanup changed the `skill` topic text inside `compiler/` after the 0.2.0
  bump, which the freeze rule below allows only by that decision, and refreshed the 0.1.0 seeds.
- **Development continues in the private repository.** A public release is the new commits replayed onto the public
  history. Each outward step (push, tag, release, a new public repository) is asked again.
- **0.1.x carries fixes only**: nothing that adds a name to a module or changes what a program means.
- **A closed list is locked on the day it is approved.** A new finding joins it only when leaving it out would break
  old programs (the rule of 2026-12-03). From the version bump to the tag nobody edits `compiler/` (§8, end order).
- **No announcement before 0.2 is tagged**: a first reader most likely runs Linux x86-64, the backend with the
  weakest numbers today. The user decides the announcement itself. Since
  2026-12-05 0.2 is tagged, so that condition is met and the announcement is the user's open decision; none is made.

**Release 0.2: a library outside the repository is first class.** It happens when every gate below is done, and
nothing outside the list gates it.

| Gate | State on 2026-12-04 | Done when |
|---|---|---|
| 1. The operating-system primitives | stage 1 of 6 (signals) merged; stages 2 to 6 merged by 2026-12-05 (22071ce6); of the nine missed bars the user accepted eight on 2026-12-05; the UDP round trip was fixed in std (1.43x -> 1.07x C) and its remainder accepted the same day ([os-primitives](notes/os-primitives.md) §7.6); gate 1 done | stages 2 to 6 of [os-primitives](notes/os-primitives.md) §9 are done under the rules of its §8; each bar of its §7 is met, or its miss is a row of [Missed bars](goals.md#missed-bars) decided by the user |
| 2. Two published libraries | the csv and toml pilots pass their oracles ([pilot-library](notes/pilot-library.md)); both are local repositories | csv and toml each live in a repository of their own under `zontan-lang`, copied into a program by [subdir-import](notes/subdir-import.md); [shapes](shapes.md) has the `lib` tag and `bench/shapes/meter.zt` counts it, each proven by a probe; publishing asks the user |
| 3. Code outside std near std's speed | csv outside std: parse 1.15x to 1.21x, write 1.30x to 1.59x `std.csv` | the outside csv library takes at most 1.10x `std.csv`'s time on every row of `bench/perf/csv` (this tightens the pilot's write bar of 1.25x), won in the compiler and not by tuning the library; or each miss is decided by the user with its measured cause |
| 4. The std boundary | nine modules are `preview` in the README table; outcomes approved 2026-12-05 ([std-boundary](notes/std-boundary.md)): `std.postgres` to a library, `std.web` stays `preview` until web stage 8 ([web](notes/web.md) §7), the other seven `stable` after their agent runs; six are `stable` since 2026-12-05, `std.postgres` left for [zontan-postgres](https://github.com/zontan-lang/zontan-postgres) the same day, `std.flags` stays `preview` by the user's decision of 2026-12-05, waiting for an eval task whose agents import it (0 of 6 runs did); the gate is done | every `preview` module is `stable` (an agent eval has run against it), or has moved to a library repository with an import error that names where it went, or stays `preview` by a recorded decision of the user that names what it waits for |
| 5. Speed measured where the users are | goal 4 on linux-arm64 only; the x86-64 table and the three shapes (`calls`, `bytecode`, `parser`) measured 2026-12-04, every row over its bar decided by the user 2026-12-05 ([gate5-causes](notes/gate5-causes.md)); parser time, bytecode and the parser and calls memory fixed, calls time and the x86-64 rows accepted; re-measured on main 82b3d5bf 2026-12-05 after gates 1 and 3 (arm64 1.07x, x86-64 1.52x over the 20 programs), table in [bench/perf/README](../bench/perf/README.md#goal-4-for-release-02-arm64-and-x86-64-2026-12-05-main-82b3d5bf) and the README's Status; the gate is done | the goal-4 programs are measured on the x86-64 host and the table is in [bench/perf/README](../bench/perf/README.md) and the README's Status; three programs join the goal-4 set with their C/C++, Rust and Go baselines (call-heavy recursion, a `Bytes` interpreter, a parser over a `mut` struct); every row over its bar is a decided row of Missed bars. "Every bar met" is not the gate |

**Gate 3 done 2026-12-05**: every row of `bench/perf/csv` within 1.10x on macOS arm64, the Linux arm64 container and
the x86-64 host, won in the compiler ([outside-speed](notes/outside-speed.md) §6.2, §6.3). Its self-build bar is
missed and recorded in [Missed bars](goals.md#missed-bars).

**Order.** The gates run as numbered. Gates 1 and 3 change the compiler, so they follow each other (§7 item 5: one
compiler branch at a time). Gate 3 goes ahead of the memory-safety stages: it is the item the decision of 2026-12-01
put first ("core speed work is ordered by what it gives code outside std"). Every other speed thread stays behind
them, as the third review of 2026-12-01 decided.

**End order of 0.2** (all five gates done 2026-12-05; approved by the user the same day). §8's end order under the rules above: no new root, the
release is one commit replayed onto the public history. Amended 2026-12-05: 0.2.0 went out on the recreated
repository instead, on top of the new 0.1.0 root (rules above).

1. Verify main: the Ubuntu host first, the Docker and `--mac` runs started beside it.
2. Version bump to `0.2.0` in `compiler/zontan.zt`. From the bump to the tag nobody edits `compiler/`; a change to
   `compiler/` before the bump re-runs the goal-4 tables of gate 5.
3. Seeds: `bootstrap/chain.sh` falls back to the public root's 0.1.0 seeds. They are refreshed only if they cannot
   build the bumped `compiler/` (rule of 2026-11-27). The release binaries are `0.2.0` compilers either way.
4. Release notes: what changed since 0.1.0 (operating-system primitives 2 to 6; the csv, toml and postgres libraries
   and the `lib` tag; code outside std within 1.10x; the std boundary; the x86-64 table and three shapes), the
   breaking change (`std.postgres` left core for `zontan-lang/zontan-postgres`, the import error names it) and the
   rows of Missed bars.
5. Replay: one commit on top of the public main with the tree of the bumped private main, the public author
   identity, rehearsed on a local branch first. Append only, no force push.
6. Check the Actions minutes left before the public CI run.
7. Push to `zontan-lang/zontan` main; CI green on its three jobs; tag `v0.2.0`; release with `zontan-macos-arm64`,
   `zontan-linux-arm64` and `zontan-linux-x86-64`.
8. Private repository: tag `v0.2.0-private` and the local graft, as for 0.1.

Steps 5 to 7 are each asked again.

**Not gates of 0.2.** Memory-safety stages 3 to 8 (they are 0.3), the process-protocol pilot, wasm exports, the
`build --lib` design, the vectorizer, Windows, the TLS server, the server allocation fix, and more libraries (xml,
yaml, sqlite, image codecs).

**Release 0.3: the trusted base.** Done when the four language items below are in, and then stage 8 of
[memory-safety](notes/memory-safety.md) §7 is done (stages 3 to 8, as approved). It follows 0.2 because the runner's claim is already measured (§8 gate 7), while nobody outside the project
has tested "general-purpose".

**Amendment of 2026-12-05 to the list of 0.3** (approved by the user the same day, after a twelfth review of the core
focus and of the path to a release; the list is locked, so this approval is the explicit exception). What the review
found, on c62baa45: `zontan check` of 0.2.0 refuses an import alias (E0100), a `List` constant (E0235), the escapes
`\x1b` and `\u{1F600}` (E0003) and the literal `-9223372036854775808` (E0006); `lib/std` is 39,863 lines, 25,332 of
them `tls*` and `crypto`; the four public repositories had no star or fork and the releases no download.

1. Before memory-safety stage 3, in this order: the import alias (the rule of 2026-11-30 in §6.4: `as` is a word only
   inside an import list), `List` and struct constants, the `\x` and `\u{}` escapes, the `Int` minimum literal.
   Private fields and generic bounds get a design note only: [private-fields](notes/private-fields.md) and
   [generic-bounds](notes/generic-bounds.md) (approved 2026-12-05). The second reports a checker
   hole; its fix, stage B1 of that note, is ordered the same day as a change of its own, and built (note §11).
2. Before memory-safety stage 7, which validates the arm64 register allocation, a design note decides the x86-64
   architecture: keep the translator, or select x86-64 code from the IR. The note is
   [x64-architecture](notes/x64-architecture.md) (2026-12-05): the translator stays, and stage 7's validator reads
   the register pool from a record of the target (approved 2026-12-05). Reversed by the user 2026-12-19: x86-64
   code is to be selected from the IR and the translator retired (note `x64-native` on branch `x64-native-note`,
   its items 1 to 6 approved the same day). The user decided the same day that this comes after 0.3: it is not in
   the closed list, `v0.3.0` ships the translator, and no stage of that note merges into main before the tag.

**End order of 0.3.** The list was done on 2026-12-19: the four language items on 2026-12-05, memory-safety stage 8
on 2026-12-19. The user ordered the version bump the same day. The steps are the eight of 0.2's end order above with
`0.3.0` and `v0.3.0`, except that the verify of step 1 runs on the bumped tree; steps 5 to 7 are each asked again.

No review of this kind is made again until `v0.3.0` is tagged or an outside signal arrives (a star, an issue, a
download, a program written by someone else).

**Thirteenth review (2026-12-08)**, of the core focus and of the path to a release, made on the user's request. The
closed list of 0.3 does not change. Approved by the user the same day:

- Desktop stage 3 (menu bar item and front application) runs right after memory-safety stage 3 part 3 merges, before
  its part 4; stage 4 (the window) was to wait for a later memory-safety stage boundary; the user chose on 2026-12-09 to build
  it before part 4 ([desktop-shell](notes/desktop-shell.md) §9, §16).
- The input method runs for real now, keys only (E3a), with no compiler change ([desktop-shell](notes/desktop-shell.md)
  §9).
- Desktop bar 3 is accepted at 1.006x ([Missed bars](goals.md#missed-bars)).
- Two memory-safety items run beside the stage chain: the rule set of stage 5 as a design note now, and stage 7
  beside stages 5 and 6 once stage 4 is merged ([memory-safety](notes/memory-safety.md) §7).
- The announcement waits for an installable input method (E3b). The announcement itself is still asked then, like every
  outward step. Replaced 2026-12-11: see the decisions below.

It also corrects the reading of the clone counts in the rules above. From the GitHub traffic API on 2026-12-08: on
2026-12-05 `zontan` had 45 clones from 29 sources and one CI run; `zontan-csv`, `zontan-toml` and `zontan-postgres`
have no CI run and had 41, 25 and 52 clones from 23, 16 and 31 sources, with 1 or 2 page viewers each; 0 to 6 clones
the next day. The reading, not proven per source: automated cloners of new public repositories. None of the four had a
star, fork or issue; release assets were downloaded 1 or 2 times each.

**Reinvention direction (2026-12-11)**, approved by the user the same day, every point as proposed. Everything stays
100% Zontan. The three ideas:

- **One base.** Each wheel exists once: wasm learns `Bytes`, and the compiler uses std instead of its own copies.
- **One factory.** One mutation runner and one timing test live in `tools/`, written in Zontan.
- **One boundary.** Core keeps what needs compiler privilege; the other wheels become separate Zontan libraries, as
  zontan-csv, zontan-toml and zontan-dbus already are.

Decisions:

1. Steps, in order: (1) the mutation runner; (2) wasm `Bytes`, then deleting the compiler's copies of std; (3) a
   statistical timing test for code that depends on a secret, with a design note first.
2. Desktop stops at stage 4. A new desktop stage opens only when a concrete program needs it. ZTKey keeps its settings
   in the menu bar item and uses the window only when the menu is not enough. The open stage-4 fix (WebKit lookups out
   of the non-window profile) is a fix, not a stage, and stays.
3. The announcement no longer waits for an installable input method (E3b); this replaces the line of the thirteenth
   review. The announcement itself is still the user's decision, like every outward step.
4. TLS is not described as production-ready until the timing test of step 3 passes and an outside review is done.
5. Not now: a generator for binary formats. The six `tests/*_oracle` directories stay as they are.
6. `compiler/` never rewrites a std function; it changes std instead. A std item the committed seeds do not carry
   waits for the next seed refresh (a seed builds `compiler/` with its own embedded std), so no refresh is made only
   for it. First case: `compiler/ca_bundle.zt` keeps its root-store reader until the seeds carry `std.tls_store`.

**What 1.0 needs.** Not a closed list yet; it closes when 0.3 is tagged. No std module is `preview`; memory-safety
stage 8 is done; x86-64 has bars of its own in [goals](goals.md), measured on real hardware; since 2026-12-05, at least one program or
library is written by someone outside the project. Until an outside audit
of TLS and the cryptography has happened, the README keeps saying there was none.
