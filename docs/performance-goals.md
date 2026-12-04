# Performance and resource goals

Zontan's case rests on speed, static binaries and no toolchain ([findings](findings.md)). These goals make that
case checkable: each dimension has a numeric target, the program that measures it, and today's value. Work that does
not move a metric toward its target is not performance work; when every target is met, effort goes to std breadth.
No target may be reached by adding a rule or annotation that the program's writer must plan around
([optimizations](optimizations.md#native-backend-revisited-decisions)).

## How it is measured

`bin/zontan run bench/perf/resources.zt [program ...] [--runs N] [--size program=N]` builds every bench/perf program, plus
`bench/perf/micro/hello` and `micro/spawn`, in Zontan (`--target linux-arm64`), C/C++ (clang -O2, glibc dynamic and
static), Rust (`rustc -C opt-level=3`, musl static and glibc dynamic) and Go, and runs them in one linux/arm64
container (`bench/perf/Dockerfile`: Rust slim trixie, Go, clang): best-of-3 time and peak RSS from
`time -f "%e %M"` (10 ms resolution, so a run must take at least 0.2 s to give a ratio), stripped and unstripped
binary size, compile time and compiler peak RSS per program, 1000 hello-world runs, and the compiler's self-build.
Outputs are checked equal.

Since goal 4 (2026-11-21) time and memory are compared with the best of C/C++, Rust and Go
([goals](goals.md#goal-4-faster-than-cc-rust-and-go), which holds the targets, today's values and the ordered gap
list); the Rust musl numbers below are goal 3's history. Rust musl was the first baseline because it is the fastest
common choice that also ships one static binary. Musl's allocator is
slower than glibc's, which flatters Zontan on allocation-heavy programs (`binary_trees`, `word_freq`); `run.py`'s
macOS Rust column (system allocator) is the cross-check for those. `run.py` times Rust on macOS and Zontan in Linux,
so its native/Rust ratio mixes two operating systems (json 1.6x there, 1.17x here); use `resources.zt` for ratios.

## Targets

Measured 2026-11-19 (Apple M-series, Colima VM). Ratios are Zontan / Rust; lower is better.

| Dimension | Target | Now | Over target |
|---|---|---|---|
| Run time | goal 4: against the best of C/C++, Rust and Go, geomean <= 1.0x over the 17 programs, every program <= 1.25x | 1.11x (2026-11-21; 0.84x against Rust musl alone) | see [goal 4](goals.md#goal-4-faster-than-cc-rust-and-go) |
| Peak memory | goal 4: against the best, geomean <= 1.0x over programs with > 5 MB peak, every program <= 1.5x | 0.85x (0.73x against Rust musl) | none (ledger 1.41x, group_by 1.38x against C++) |
| Binary size | hello <= 100 KB unstripped on linux-arm64; every bench <= 0.5x Rust stripped | hello 77 KB (Rust 388 KB); worst http_server 227 / 516 KB = 0.44x | none |
| Startup | hello <= Rust | 0.33 ms vs 0.49 ms | none |
| Compile time | every bench <= 0.1 s and <= 32 MB compiler peak | 0.02-0.05 s, 11-16 MB (rustc -O: 0.4-0.9 s) | none |
| Self-build | <= 7 s and <= 300 MB in the container | 5.2-6.3 s (load-dependent), 188 MB, 6.1 MB binary | none |
| Tasks | `spawn` + `wait` of a trivial task <= 100 us | 38 us, 31 us with a 200 MB heap (C pthread 38 us; 2026-11-27, threads) | none |
| Programs | `run("true")` <= 1.2x Go and Rust; capture of a 100 MB `cat` <= 1.2x Go in time and peak | 197 us (Go 219, Rust 169: 0.90x, 1.17x); 0.11 s / 128 MB (Go 0.13 s / 259 MB, Rust 0.07 s / 96 MB) | none; with a 200 MB parent heap 1035 us against 206 (Go) and 158 (Rust), no target |
| Servers | `http_server` <= 1.0x, `http` <= 1.1x | 0.71x, 1.03x | none |
| Shared state ([shared-state](notes/shared-state.md) §7, §12.8-12.9) | `kv_server` <= 1.05x the plain server; one `Int` step <= 1.25x the best mutex at 1 and 4 threads; empty `Shared` <= 100 KB; hub of 1,000 clients an explained CPU loss against Go | `kv_server` 1.02x requests/s, 0.98x CPU; step 8 / 24 ns against Rust 4 / 15 and C++ 4 / 17 (2x, 1.6x); empty `Shared` 98 KB; hub (shared log) 2.01 us per delivery against Go 2.17 (0.93x), p50 51.8 ms against 2.8, peak 171 against 38 MB; the outbox form 12.85 us (5.9x) | step bar missed at 1 and 4 threads; hub latency and memory against Go |
| Crypto ([crypto](crypto.md) §7) | md5, sha1, sha256, sha512, hmac_sha256, hex and base64 both ways over 256 MB <= 1.2x Go on macOS and in the container; sha256 and hmac_sha256 of 64 bytes <= 1.2x Go; hashing a file through `read_chunks` with flat peak | hex / from_hex / base64 / from_base64 of 256 MB met (stage 1): 0.37x / 0.62x / 0.63x / 1.01x Go on macOS, 0.40x / 0.66x / 0.68x / 0.98x in the container (`bench/perf/encode`); hashes met (stage 2, arm64 kernels in `compiler/hash_kernels.zt`, `bench/perf/hash`, `bench/perf/hmac`): md5 / sha1 / sha256 / sha512 / hmac_sha256 of 256 MB 0.97x-1.06x Go on macOS and in the container, `read_chunks` file 1.1x with flat peak, 64-byte sha256 0.4x and hmac 0.85x-1.06x; x86-64 runs the reference code (no target) | none |
| TLS primitives ([crypto](crypto.md) §11, [port limits](port-limits.md)) | AES-128-GCM seal and open of 256 MB <= 1.2x Go on macOS and in the container; ChaCha20-Poly1305 >= 500 MB/s and X25519 <= 66 us (stage P1) | AES-GCM met (arm64 kernels in `compiler/aead_kernels.zt`, `bench/perf/tls`): seal / open 0.95x / 0.96x Go on macOS, 0.89x / 0.91x in the container; after stage P1 (codegen only, same ported sources) ChaCha20-Poly1305 seal 515 MB/s on macOS and 486-495 MB/s in the container (2.4x Go, 1.6x Go purego), X25519 30 / 31 us (1.4x Go); x86-64 numbers recorded in port limits §1 item 7 (no target) | ChaCha20-Poly1305 seal 1-3% under 500 MB/s in the container only |
| Signature verification ([crypto](crypto.md) §11, TLS T2) | RSA-2048 verify <= 3x Go, ECDSA P-256 <= 3x Go, P-384 <= 1.2x Go, P-521 recorded | container, us per verify: RSA-2048 PKCS#1 v1.5 46 (2.1x Go), PSS 46 (2.1x), RSA-4096 160 (1.6x), P-256 347 (10.2x Go, 3.2x purego), P-384 1295 (4.0x; Go's first call with its table build 1246), P-521 3223 (3.7x); profile and levers in [port limits](port-limits.md) §1 "Signature verification" | P-256 and P-384: about 40% of each verify decodes the curve constant B per point operation (Go caches it with `sync.OnceValue`), 18-30% allocates fiat element structs, and P-384 runs `[u1]G` without Go's lazy table |
| TLS connections ([tls](tls.md) §8, T5) | handshake client cpu <= 2x Go and wall <= 1.2x (ECDSA P-256 leaf under P-384, RSA-2048 chain); 1 KB gets on new connections <= 1.3x; 1 GB download and upload <= 1.2x, RSS flat; 100 connections <= 5 MB | container: ECDSA chain cpu 0.57x / wall 0.46x, RSA chain cpu 0.70x / wall 0.74x, gets 0.52x, download 0.97x (peak 2 MB at 128 MB and 1 GB), upload 1.14x, 100 connections +1.8 MB (Go +5.2); macOS: ECDSA 0.59x / 0.61x, RSA 0.71x / 0.82x, gets 0.61x, download 0.99x, upload 1.11x | none for time and memory; https binary 1.11 MB stripped (1 MB target) and build 0.56 s (0.2 s) missed ([tls](tls.md) §8 levers) |
| Wasm | every bench <= 1.6x native (`run.py`) | 1.2-1.6x native (no Node: the engine is Zontan's own, [wasm-engine](notes/wasm-engine.md)) | none |
| Streaming input | `read_lines(path)` peak flat with file size and no slower than stdin `read_line()`; `read_file` of 2 GB peaks <= 2.1 GB | 2 GB: 7.10 s / 12 MB vs stdin 7.40 s / 12 MB (Rust 11.31 s, Go 12.25 s); `read_file` 1907 MB, `read_bytes` 1907 MB (0.41 s) | none |

Per program (size as in `run.py` except nbody 10M, spectral_norm 3000, word_freq 10M, pipeline 10M):

| program | time | peak | rust peak | zontan peak | size (stripped) Rust / Zontan |
|---|---|---|---|---|---|
| nbody | 1.08x | 1.00x | 0.8 MB | 0.8 MB | 452 / 52 KB |
| binary_trees | 0.18x | 0.46x | 17.5 MB | 8.0 MB | 452 / 50 KB |
| fannkuch | 1.07x | 1.00x | 0.8 MB | 0.8 MB | 452 / 50 KB |
| spectral_norm | 1.04x | 1.00x | 0.8 MB | 0.8 MB | 452 / 52 KB |
| word_freq | 0.65x | 0.18x | 445.5 MB | 78.9 MB | 452 / 59 KB |
| interp | 0.53x | 1.00x | 0.8 MB | 0.8 MB | 452 / 55 KB |
| tokenize | 1.41x | 1.03x | 106.5 MB | 109.6 MB | 452 / 64 KB |
| sort_structs | 0.88x | 0.88x | 130.8 MB | 115.4 MB | 452 / 56 KB |
| grid | 0.59x | 1.00x | 438.2 MB | 437.8 MB | 452 / 53 KB |
| json | 1.25x | 0.67x | 471.6 MB | 317.7 MB | 452 / 94 KB |
| ledger | 1.04x | 1.12x | 195.8 MB | 218.9 MB | 452 / 67 KB |
| report | 0.81x | 0.93x | 157.8 MB | 146.2 MB | 452 / 72 KB |
| pipeline | 1.54x | 1.00x | 381.8 MB | 382.5 MB | 452 / 56 KB |
| http | 1.03x | 1.00x | 0.8 MB | 0.8 MB | 516 / 154 KB |
| http_server | 0.71x | 1.00x | 0.8 MB | 0.8 MB | 516 / 176 KB |

Other targets' hello sizes: linux-x86-64 140 KB, macOS arm64 85 KB, wasm 4 KB plus a 6.5 KB launcher.

## Gaps, ranked

Superseded on 2026-11-21 by the ordered gap list of [goal 4](goals.md#goal-4-faster-than-cc-rust-and-go); the items
below are the 2026-11-19 state.

1. **pipeline time (1.54x).** Profile before inline structs, of 10M, best of 5 in the container: generating the orders 0.20 s (Rust 0.09 s;
   latency-bound on the LCG chain, about 10 cycles per `% 2^31` step, plus one `alloc_class` per order), fused loops
   about 0.10 s after branchless filters, whole program 0.33 s (Rust 0.18 s). The loops are memory bound (8 B pointer
   plus a 48 B block per element); the revenue chain stays branchy because its `qty * price` can overflow.
2. **pipeline memory (1.00x, done).** Orders are stored inline in the list (40 bytes each), so 10M orders take
   the same 382 MB as Rust's `Vec`.
3. **tokenize (1.43x time).** Not profiled since step 14.
4. **Task spawn (done).** Tasks are threads with their own heap (D1): 38 us at any heap size, 2026-11-27, equal to a C pthread (the 140 us fork of 2026-11-19 is gone).

Done: **large blocks outside the size classes** (2026-11-19). Blocks of 1 MB and more get their own `mmap`, are
unmapped on free, and a unique list that outgrows one moves with `mremap(MREMAP_MAYMOVE)` on Linux (map-copy-unmap
on macOS; wasm unchanged). Peak fell for tokenize 1.61x -> 1.07x, sort_structs 1.47x -> 1.12x, ledger 1.43x ->
1.35x, pipeline 2.20x -> 1.93x, self-build 269 -> 198 MB ([numbers](../bench/perf/README.md#large-blocks-2026-11-19-own-mmap-munmap-on-free-mremap-on-growth)).
Since 2026-11-23 large blocks of a recycled class are cached (`rt.zt` `emit_alloc`/`emit_free`): a class becomes
recycled when it is freed once and then mapped again; after that a freed block of the class goes on a per-class list
instead of `munmap` while the cache holds at most 64 MB (`LARGE_CACHE_BYTES`), and a large `alloc` takes it back. Any
large `alloc` that still has to `mmap` first unmaps every cached block, so blocks nobody asks for again do not stay
resident. A loop that frees and allocates the same big lists each round no longer faults their pages in again
(stats: page faults about 12% of the time -> under 1%), and no bench's peak moved (a first version that cached every
freed block raised tokenize 109 -> 143 MB and json_std 192 -> 208 MB with the blocks growing lists leave behind).

Done: **fused chains with an overflowing stage and an Int `sum`** (2026-11-19). On a `sum` overflow the fused
loop drains the earlier stages over the remaining elements before reporting it, so the first abort is the unfused
one. The revenue chain fuses: pipeline 3.00x -> 2.67x time, 738.5 -> 687.6 MB
([numbers](../bench/perf/README.md#pipeline-sum-drain-2026-11-19)).

Done: **exact size classes for fixed-size objects** (2026-11-19). A class is now 4 * log2 plus a quarter step
(16, 24, 32, 40, 48, 56, 64, 80, 96, ...; the byte size comes from a 192-word table). Structs, variants, tuples
and closures are allocated in the smallest class that holds them (the class is a compile-time constant, entry
`alloc_class`), clones keep an exact class; lists and strings still round up to a power of two, so growth stays
doubling. Peak fell for pipeline 1.80x -> 1.60x, ledger 1.35x -> 1.19x, sort_structs 1.12x -> 0.94x, report
1.04x -> 0.95x, json 0.76x -> 0.68x, word_freq 144 -> 79 MB, self-build 198 -> 192 MB; times unchanged by A/B
([numbers](../bench/perf/README.md#exact-size-classes-2026-11-19)).

Done: **no tag word in structs and tuples** (2026-11-19). A product has one shape, so its fields now start at
+8 right after the header; enum variants and lists keep header, tag or length, then items from +16. Peak fell for
pipeline 1.60x -> 1.40x (every bench now under the 1.5x target), ledger 1.19x -> 1.11x, sort_structs 0.94x ->
0.88x, tokenize 1.07x -> 1.03x, self-build 192 -> 188 MB; times unchanged by A/B
([numbers](../bench/perf/README.md#no-tag-word-in-structs-and-tuples-2026-11-19)).

Done: **branchless fused filters** (2026-11-19). When every stage from the first filter on is cheap (cannot abort,
allocates nothing) and the reduce is `len`, an Int or Float `sum` or a cheap `fold`, the fused loop runs all stages
and ANDs the filters into a select instead of branching per filter; Int `sum` overflow is one `adds` + flag branch
(`add_overflows`), Float `sum` adds `-0.0` for skipped items, `fcsel` on arm64 and x86-64. pipeline 0.526 -> 0.389 s
by A/B (0.45 -> 0.33 s in `resources.zt`), ledger, sort_structs, report and json unchanged
([numbers](../bench/perf/README.md#branchless-fused-filters-2026-11-19)).

Done: **inline structs in lists** (2026-11-20, [design](inline-structs.md)). A struct or tuple of at most 8
scalar fields (Int, Float, Bool, Unit) is stored by value in its list at stride `words * 8`; reads are views
that copy only when the list may change, pushes of literals store fields directly (`push_fields`). pipeline
1.83x -> 1.54x time and 1.40x -> 1.00x peak (535.0 -> 382.5 MB), A/B against the pointer layout: ledger 0.90x, pipeline 0.85x, rest equal
([numbers](../bench/perf/README.md#inline-structs-in-lists-2026-11-20)). Scalarizing literals into stores (design
step 3) is not needed: `push(make S(...))` already becomes `push_fields` within a block.

Done: **line streams** (2026-11-20, [design](bytes.md) stage 1). `read_lines(path)`, `read_lines()` and
`read_all()` read through one 64 KiB buffer per stream with an 8-bytes-at-a-time newline search and an ASCII copy
path; `read_file` sizes its buffer with `lseek`. wordcount over 2 GB: `read_lines(path)` 7.10 s at a flat 12 MB
container peak (stdin 7.40 s, Rust 11.31 s, Go 12.25 s); `read_file` of 2 GB peaks at 1907 MB instead of about 2x
([numbers](../bench/perf/README.md#streaming-input-2026-11-20)). `read_bytes` returns `Bytes` (stage 2, 2026-11-20): 2 GB peaks at 1907 MB, 0.41 s.

Measured since: spawn against heap size (38 us at 0 MB, 31 us at 200 MB) and idle RSS of a `serve` worker (0.2 MB at idle, 66 MB with 1000 idle connections), 2026-11-27. Not measured yet: compile time against program
size beyond the compiler itself (self-build 6.2 s in the container, 2026-11-28; 7.5-7.9 s on 2026-11-27, see d2-parallel.md 15.15).

## Next steps

The order is goal 4's gap list ([goals](goals.md#goal-4-faster-than-cc-rust-and-go)); the two steps below are folded
into its items 3 and 7.

1. **pipeline time** (inline structs are done; the order loop no longer allocates, what is left is the LCG latency
   chain and the overflow-checked revenue chain). Try: widen ranges in `compiler/bounds.zt` to the next constant-derived threshold so the LCG chain keeps
   `[0, M-1]` and the `% 2^k` and overflow checks drop.
2. **Profile tokenize and the spawn path** with `zt-perf`, then set the next step from what the profile shows.
   Measure fork cost with a 200 MB parent heap before changing the task design.
