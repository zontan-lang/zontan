# Optimizations

What Zontan takes from Rul (`github.com/rul-lang/rul`), Goose (`github.com/aardappel/goose`) and Zig
(`codeberg.org/ziglang/zig`), and how the compiler (`compiler/`)
implements it. SPEC.md §12 is the contract; this file is how the compiler meets it. The numeric targets for speed,
memory, binary size, startup and compile time, and the gaps against them, are in
[performance goals](performance-goals.md).

Rules every optimization follows:

- **Acceptance never depends on an optimization.** Types, effects, diagnostics and exit codes are identical with and
  without `--no-opt`. The only output an analysis adds is the copy report (below).
- **Checking is per function; optimizing is whole-program.** A function is type- and effect-checked from the
  signatures it calls, alone. The optimizer may use summaries of callees, because the interpreter sees the whole
  program and a wrong summary can only cost speed, never change a result.
- **Every analysis records why it gave up**, at the source span that caused it. That record is the copy report.
- **When unsure, the analysis answers "shared"**: a wrong answer costs a copy, never a wrong result.

## Decisions

Decided for the tree-walking interpreter. The native backend revisits several rows in
[Native backend: revisited decisions](#native-backend-revisited-decisions); where they conflict, that section wins.

| Source | Technique | Decision |
|---|---|---|
| Rul | Affine version tokens (consume version n, produce n+1) | **Adopt, for real**: in-place update of unshared values (below). Rul only checks version numbers; its `ArenaMutate` never writes the arena. |
| Rul | Reference tier as an oracle, every faster tier must match it or fail closed | **Adopt**: unoptimized output is the oracle (below). |
| Rul | Single forward pass, no global inference | **Adopt for checking only.** Optimization uses callee summaries (rules above). |
| Rul | `CapabilityMask` in the header | **Already the design**: `uses`. |
| Rul | Tile fusion of pipelines | **Deferred** (below). |
| Rul | SIMD lanes, SoA arenas, zone maps, schedule hints, AOT ELF, binary format | **Rejected**: a tree-walking interpreter has no codegen, agent workloads are strings and maps, and hints are bookkeeping that agents get wrong. |
| Goose | Specialization per argument property (roots), with effect summaries per specialization | **Adopt** as specialization per parameter ownership: a value passed at its last use is handed over, not copied (below). |
| Goose | In-place construction: a result is built at its final destination | **Adopt** as part of the same analysis: an update of an unshared temporary or a value at its last use happens in place. |
| Goose | Function values are compile-time entities, so `xs.filter() { … }` is the handwritten loop | **Deferred** for prelude calls (below): a constant factor agents never see, and a miscompile risk they cannot diagnose. |
| Goose | Restated loops (loop shapes the interpreter runs without building a list) | **Deferred** for `range`, `enumerate` and `chars` in `for` (below), for the same reason. |
| Goose | Tail-recursion elimination | **Adopt** for self tail calls, guaranteed by SPEC §12 (below). |
| Goose | `--bce-lines` / `KeptWhy`: report every check kept and why | **Adopt** as the copy report (below). |
| Goose | Bounds-check elimination over a difference-constraint domain, `checkfree`, index types | **Rejected**: an index check is one comparison next to a tree walk; the checks are rare in string and map code. |
| Goose | `requires`/`ensures` as facts the optimizer spends | **Deferred** (below). |
| Goose | Data stacks instead of a heap, inline variable-size layouts, `varint`, variable-size enums, relative references, `to_bytes` | **Rejected**: values are reference-counted heap objects; Zontan has no references. |
| Goose | `restrict` from distinct roots, `simd fn`, `par for`, GPU kernels, share-nothing threads | **Rejected**: value semantics has no aliasing to report, and v0 has no concurrency or numeric kernels. |

## Native backend: revisited decisions

Decided 2026-11-16 after reading Goose and Zig with the native backend in view.

**Principle.** Runtime speed comes from data representation and IR-level optimization, not from backend
sophistication. Zig's own x86_64 backend is about 192k lines and is used only for Debug builds; its release builds
still go through LLVM. The realistic target for a toolchain-free backend is Go's (about 1.5-2x C), reached through
optimizations on the SSA IR that every target shares (arm64, x86-64, wasm32), with each machine backend kept simple.
Value semantics lets the compiler do what Goose makes the writer annotate: with no aliasing, flat layout, in-place
construction and transfer by memcpy are always legal. Nothing below adds a rule an agent must plan around
(bench/ablations: Zontan's cost for agents is planning).

### Optimizations

| Source | Technique | Decision |
|---|---|---|
| Goose | Nested data stored inline, no pointers | **Adopt** as a packed representation, with no surface syntax: `List[Int]`, `List[Float]`, `List[Bool]` and lists of structs whose fields are all scalars store their elements unboxed and contiguous. After RC (native step 3). Step 2 keeps uniform 64-bit values, but every list operation goes through one codegen helper or rt routine per operation so the representation changes in one place. |
| Goose | Function values are compile-time entities | **Adopt** for native: a lambda literal or named function passed directly to a known function (prelude or user) is specialized into the callee during monomorphization; closure thunks remain the fallback. Supersedes [Deferred: prelude calls with function arguments](#deferred-prelude-calls-with-function-arguments) for native. |
| Goose | In-place construction (destination passing) | **Adopt** for native: a struct or list constructed as a call's result is written into the caller's destination; combined with Perceus reuse in step 3. |
| Goose | Bounds-check elimination | **Adopt** on the SSA IR (difference constraints over `len` and loop induction variables, as in Goose's `bce.h`). It was rejected only because a tree walk dwarfed one comparison. |
| Goose | `--bce-lines` | **Adopt**, widened into the [performance report](#performance-report). |
| Goose | Share-nothing threads; flat values passed through typed queues by memcpy | **Adopt** as the concurrency model when concurrency is designed; value semantics gives it without new rules. |
| Goose | Data stacks, inferred roots and lifetimes, enum storage mode per use site, width-specific integers, `varint`, relative references | **Still rejected**: each is a decision the writer must plan. |
| Goose | Measuring each optimization by alternating A/B runs, best of N; rows whose emitted code is byte-identical give the noise floor; verdict adopt/hold/drop (`bench/adoption.md`) | **Adopt** for every optimizer pass, measured on bench/perf. |
| Zig | Explicit allocators, no hidden allocation, `comptime` | **Rejected**: decisions for the writer; generics with monomorphization are enough. |
| Zig | Incremental compilation, `zig cc` and bundled libc | **Rejected**: whole-program builds are fast at current sizes; Zontan has no C interop. |

### Code generation and compiler engineering

| Source | Technique | Decision |
|---|---|---|
| Zig | Legalize pass: each backend declares the IR ops it does not handle, and one shared IR-to-IR pass expands them (`legalizeFeatures`) | **Adopt** before the x86-64 backend lands. |
| Zig | Instruction selection in reverse order, with liveness and register allocation in the same pass (`src/codegen/aarch64/Select.zig`) | **Adopt** as the upgrade from stack-slot codegen once step 2 is correct. |
| Zig | Instruction encodings as a data table copied from the architecture manual, with the encoder and a disassembler derived from it and round-trip tests (`aarch64/instructions.zon`) | **Adopt** for x86-64 from the start; add an arm64 disassembler when debugging output needs one. |
| Zig, Goose | The same behavior tests run on every backend, with per-backend skips, giving a pass count per backend | **Adopt**: tests/ir fixtures and the benches run under `run`, `run-ir` and every native target; the pass/skip table per target is the codegen progress metric. |
| Zig | Error return traces: each `try` that propagates an error records its site | **Adopt** for `?`: when an `Err` reaches `main`, stderr lists the `?` sites it passed. This changes output, so it lands in the interpreter, the IR interpreter and native together, with SPEC §6 updated. |
| Zig | Data-oriented compiler: intern pool, u32 indices, struct-of-arrays IR | **Adopt**: compiler data uses index tables, not pointer graphs (Zontan has no references). |
| Goose | Self-hosting test: a subset compiler built for three generations with a fixed-point check (`test/goose_in_goose`, 3.3k lines) | **Adopt**: every bootstrap builds the compiler for three generations and fails unless stage2 == stage3. |
| Zig | Bootstrap seed: a committed wasm build of the compiler plus a small wasm runner (`stage1/`), which let Zig delete its C++ compiler | **Adopt**: committed seeds build the compiler ([bootstrap](../bootstrap/README.md)), native executables instead of a wasm build and its runner. |

### Rul v0.5 revisited

Decided 2026-11-19 after reading Rul v0.5 (structured control flow, typed locals, the `CAP_DIVERGE` policy) with the
native backend in view. The rows above that rejected Rul's techniques for the tree-walking interpreter are
re-judged here.

Rul's speed claims do not carry over. `rul_bench.rs` compiles its C/Rust baselines without `-C target-cpu`, so they
run SSE2 while Rul emits AVX2 and FMA: the 1.24x over "hand-written C" and the 3.33x on Horner-50 are mostly the
instruction set. The 4.72x is all cores plus a zone map built outside the timed region on clustered data. Its tiers
agree only to `1e-9` because they reorder float sums. Its general-purpose path gives each SSA node a stack slot and
is 3.2x slower than `rustc -O` on an integer loop by its own roadmap, which keeps "no whole-program optimization
passes" as a rule. That confirms the principle above: speed comes from optimizations on the shared SSA IR.

| Source | Technique | Decision |
|---|---|---|
| Rul | Tier 2 tile fusion: a filter/map/reduce DAG runs as one loop with no intermediate column | **Done** as [pipeline fusion](#pipeline-fusion): bench/perf `pipeline` 6.1x -> 3.1x Rust. |
| Rul | Reductions with 8 accumulators in vector registers | **Hold**: only `Int` `sum` (overflow checked per lane), `min`/`max` and counts. A float `sum` keeps source order, because `--no-opt` output must match byte for byte. Revisit when a bench is bound by a reduction loop. |
| Rul | One `ScheduleHint` byte switches a pipeline to all cores | **Rejected** as a hint (agents get hints wrong). Pure lambdas over values parallelize without one; that belongs to the share-nothing concurrency design above, with float reductions kept in order. |
| Rul | Call depth and stack budget fixed by the ISA, on a stack the binary maps itself, so every tier aborts at the same point whatever `ulimit -s` is | **Adopt** with the x86-64 backend: native arm64, x86-64 and wasm report the same abort for deep recursion. |
| Rul | SoA arenas, zone maps, a binary format written by agents | **Still rejected**: agent workloads are strings, maps and lists of structs; packed lists already cover scalar structs. |
| Rul | Baselines built for a different instruction set than the measured compiler | **Avoid**: when the x86-64 backend emits SSE4/AVX2, bench/perf builds the Rust baseline with the same `-C target-feature`. |

## Performance report

`zontan build --report [--json]` lists, per source line, what the compiled program does that costs: allocations,
RC increments and decrements, bounds checks kept, copy-on-update copies and closures created, each with the reason
the optimizer kept it. It extends the [copy report](#copy-report) to the native backend and is the agent-readable
form of Goose's `--bce-lines`: an agent cannot read machine code, but it can read this. Function contracts that the
checker rejects when violated (`checkfree`, `noalloc`) are added to SPEC only if an ablation shows agents use the
report.

## In-place update

At every program point each value of type `List`, `Map`, `Str` or a struct is **unshared** (no other live value holds
its storage) or **shared**. Updates are `push`, `insert`, `remove`, `concat`, `+`/`+=` on `List` and `Str`, `sort`,
`sort_by`, `reverse`, `take`, `drop`, and `p.field = e`. An update mutates its receiver when the receiver is unshared
and at its last use; otherwise it copies once, in O(n), and mutates the copy.

SPEC §12 states only what agents act on; it stays short because it is in every prompt. The costs the interpreter must
meet for an in-place update:

| Update of an unshared value | Cost |
|---|---|
| `push` | amortized O(1) |
| `+`, `+=`, `concat` | amortized O(length of the right side) |
| `insert`, `remove` on `Map` | O(log n) |
| `p.field = e`, `take`, `drop` | O(1) |
| `reverse` | O(n) |
| `sort`, `sort_by` | O(n log n) |

**Liveness** (one backward pass per specialization). A use of a variable is its *last use* if no path reads the
variable again before it is reassigned. A temporary is always at its last use. In an update, the receiver counts as
used after its other operands, so `counts.insert(w, counts.get(w).unwrap_or(0) + 1)` has the receiver as last use.

**State** (one forward pass per specialization, iterated to a fixed point at loop heads; two states, so it converges
in at most one iteration per variable).

- Unshared after assignment from a literal, `empty_map()`, an update, a constructor (`Ok`, `Some`, a struct or enum
  literal) of unshared or scalar parts, `e?` of an unshared `e`, or a call whose summary says its result is unshared.
- A parameter is unshared in the specialization whose mode for it is *owned*, shared otherwise.
- At a use that is **not** the last use, these make the value shared: binding it to another name, storing it in a
  struct, list or map, capturing it in a lambda, `for v in x` (a lease: `x` is shared inside the body), returning
  it, reading a field or element that is itself a collection or struct (both become shared), and passing it to a
  parameter whose summary says it flows to the result (the call's result is shared too).
- The same uses at the last use **move** the value: the new holder is unshared if the value was.
- Passing it to a parameter that does not flow to the result changes nothing: `available(stock, sku)` returns an
  `Int`, so `stock` keeps its state.
- Join: unshared only if unshared on every incoming path.

**Summaries**, per specialization, computed callees first:

- for each parameter: `flows_to_result` (the result may contain its storage) and `consumed` (the body updates it, or
  hands it over to an owned parameter, at a last use);
- `result_unshared`: true when every value that reaches the result is unshared.

Within a recursive cycle, calls to members of the cycle are assumed `flows_to_result`, not `consumed`, and to return a
shared result.

**Specialization.** A call passes a parameter in *owned* mode when the parameter is `consumed` and the argument is
unshared and at its last use; `x = f(x, e)` is the usual form, because the assignment ends the old `x`. Every other
argument is passed in shared mode. The specialization key is the function plus the mode of each consumed parameter, so a function
has at most `2^k` bodies for `k` consumed parameters. Only the first four consumed parameters enter the key; the rest
are always shared. The shared body always exists; an owned body is generated only when some call needs it.

Worked case, `bench/tasks/004-inventory-ledger`: `current = apply(current, …)?` hands `current` over;
`apply` passes `stock` shared to `available` (not `flows_to_result`, state kept) and owned to `set_quantity` at its last
use; `stock.insert(sku, qty)` there is an update of an unshared value at its last use, so it is in place. `Ok(…)` and
`?` keep it unshared, so `current` is unshared after the assignment. Without this, every event copies the whole map.

Storage: every `List`, `Str`, `Map`, struct and enum value is a reference-counted heap object.
An update copies only when the count shows another holder, so a wrong "unshared" answer is
impossible: the reference count is the ground truth.

**Implemented now (no liveness analysis):** in `x = e` and `x += e` where `e` is `f(x, …)`, `x.f(…)`, either under
`?`, or `x + …`, the interpreter evaluates the other operands first and then moves `x` out of its variable into the
call, so the update is in place when nothing else holds `x`. Reading a parameter inside a function body clones it,
so `stock.insert(…)` in `set_quantity` (bench 004) still copies; the liveness pass above removes that copy.

## Map value takes

`compiler/map_takes.zt` (pass 4, before `lower_maps`) turns `o = get(m, k)` or `x = m[k]` into `o, rest =
take_map_value(m, k)` when every later use of `m` is `insert(m, k2, v)` or `m[k2] = v` with the same key (same SSA
value, same field path or equal constant), dominated by the read, and no terminator uses `m`. The take moves the value
out of its slot, leaves the static `undef` object there, and the puts write into `rest`, so the stored list or string
has one owner and `push`/`+` update it in place. Values that are inline structs are skipped (their copy is a few
words). For a map of structs, `rc.zt` also groups the field reads of a block-local struct (scalars first) when one of
them is a heap field, so the struct dies before the list is pushed and `drop ... keeping` moves the list out. Before,
the agent-shaped 020 task (`groups[k] = Group { millis: g.millis.push(ms), ... }`) was quadratic: 64 s on 2M lines
against 0.8 s for the reference; after, 0.86 s. `bench/perf/group_by` (2M lines, 50 groups): 10.5 s -> 0.25 s, Rust
musl 0.35 s, Go 0.52 s.

## Map entries view

`lower_maps` (pass 5) skips building the entry list of `entries(m)`, and of the one `for e in m` emits, when that
list is used only by `len` and by indexing, and each indexed entry only by `.key`/`.value` reads (any other use, such
as pushing `e` or passing it to a call, keeps the list). It calls `map_order(keys)` instead: an empty list when the keys
are already ascending (the common case for maps built in key order, such as parsed JSON; no allocation), else the slot
permutation from the same keyed sort `entries` uses. Item `i` reads `keys[j]`/`values[j]` of the map value taken at
the loop start, `j = i` or `order[i]`, so the order is the snapshot at loop start even when the body changes the map.
The key read at the index carries the index's site, so an out-of-range index aborts with the same message and trace.
`values(m)` returns the map's value list itself when the keys are in order. Fixture `tests/native/map_entry_views.zt`.
A/B (container, best of 7): json_std 0.405 -> 0.397 s, json 0.471 -> 0.465 s; the generated maps in both are out
of key order, so `write_map`/`render` still sort them.

## Text destinations

`compiler/destinations.zt` (pass 8, after `build_joined_text`) gives a `Str`-returning function that builds its
result from a recursive or mapped call an `.into` twin: the same body with an extra entry parameter `out`, and every
value it returns rewritten as `out + piece + piece ...`. Pieces come from flattening the single-use `concat`, `join`
and `join_wrapped` nodes in the returning block; `join` over a single-use `map(list, closure)` becomes a loop that
appends the separator and then calls the closure's `.into` twin with the text so far, and a call to another candidate
becomes a call to its twin. Values that flow to a return through block parameters of acyclic blocks (if-merges, match
arms) count as returns. The original function keeps its name and frame and runs the same rewrite starting from `""`,
so abort traces keep one `called from` line per call. Twins are made only for functions that a rewritten body calls,
so `out` stays unique along the chain and every `+` appends in place. Calls and loops stay at their original
instruction, so effects keep their order. `bench/perf/json` `render` no longer builds a string per level nor runs
`rt.list_map`; fixtures `tests/native/text_destinations.zt`, `abort_text_destination.zt`.

## Escape scan and inline puts

`std.native.scan_escape(s, start, end)` returns the first index in `[start, end)` whose byte is below 32, `"` or `\`,
or `end`. On arm64 (and x86-64 through the translator) `rt.scan_escape` tests 8 bytes at a time with exact per-lane
masks (`(b & 0x7f) + 0x60`, and `(x & 0x7f) + 0x7f` on `b ^ '"'` and `b ^ '\'`; no carry crosses a lane, so lanes
can be masked freely): an inline string is tested in its register word, a heap string with unaligned full words and
one last word ending at `end`; ranges under 8 bytes of a heap string walk bytes. Wasm walks bytes. std.json's
`read_str` and `write_quoted` call it instead of their byte loops.

`put_str(dst, at, text)` with an inline `text` stores the 8-byte register word at `dst + 16 + at` when `at + 8` fits
the allocation's size class (the bytes past the text are zero and lie past the write position), instead of boxing the
text and calling `rt.copy_bytes`. Fixture `tests/native/json_escape_scan.zt` (every length 0..20, every escape position,
inline and heap strings, `\u007f` and multi-byte characters, control bytes rejected at the right column).

## Char lists in struct fields

`view_char_fields` (compiler/char_views.zt, run before `inline_small_leaves`) extends the ASCII chars view to a
`List[Str]` field of a non-generic struct, such as a parser's `Parser { cs: text.chars(), pos: 0 }` passed around as
`mut Parser`. It fires when, across the whole program, every `make` of the struct fills the field from a `chars()`
call used only there, the field is never set, every read of it is used only by `len` and indexing, and no value that
holds the struct (directly, inside a container or inside another ADT) reaches `show`, a comparison or a builtin.
Then the struct gets two hidden fields, the text and its char count: the `make` stores `chars_view(text)` (an empty
list for ASCII text), the text and `len(text)`; `cs.len()` reads the count and `cs[i]` becomes `char_at(text, cs, i)`.
After scalarization the per-function pass sees `char_at` in loops, so `parse_string`'s `s = s + p.cs[p.pos]` fuses
into one `char_run`. Fixtures `tests/native/char_field_views.zt` (ASCII, multi-byte, empty, a shown struct and a
written field left alone) and `abort_char_field_view.zt` (same out-of-bounds message as the list).

## Page-local free lists

Blocks of the classes up to 1024 bytes live in 64 KB pages, one class per page, carved from 64 MB regions aligned to
the page size. A page's header holds its own free list, a bump pointer for blocks never handed out, the last block
start and a link. `alloc_class` takes from the class's current page (free list, then bump); when that page is
exhausted it takes the next page from the class's list of pages with free blocks, else carves a fresh one. `free`
finds the page by masking the address, pushes the block on that page's list, and links the page into its class's
list when the page had no free block and is not the current page (so a page is listed at most once and every listed
page has a free block). Larger classes keep the global per-class lists and the bump chunk, blocks of 1 MB and more
their own `mmap`.

The reason is locality, not instruction count. With one global LIFO list per class, a structure built after a large
one was dropped gets its blocks in the reverse of the drop order, spread over the whole freed region and interleaved
with every other class: json builds the parsed document from the blocks `render` freed, and walking it (`render`,
`tally`) missed the cache on most nodes. With pages, consecutive allocations of a class fill one page before moving
on. The runtime's unread live-object counter (one load and store in every `alloc` and `free`) is gone with the same
change. A/B in one container (best of 9): json 0.823, json_std 0.821, ledger 0.971, report 1.019, the rest within
noise. Fixture `tests/native/page_reuse.zt` (a 70 MB class region, frees spread over every page, reuse checked
block by block, medium and large classes).

## Constant appends

`s + "lit"` whose right side is a string constant of at most 7 bytes (an inline string) is emitted in place: an
inline `s` with room takes the bytes by shift and or; a heap `s` that is unique and has 8 spare bytes in its class
gets the constant's word stored at its end and its length bumped. Anything else calls `rt.concat`. The general site
used to test for two inline strings and call `rt.concat` for every heap destination, which is what text built with
`out + ","`, `out + "\":"` and the text destinations' `out + piece` mostly are. json 0.86 -> 0.82 on top of the
pages; code size +3-4% in the programs that build text.

## Widening landmarks

The integer range analysis (`int_ranges`, compiler/bounds.zt) iterates to a fixed point; a loop block parameter whose
range grows is widened so the iteration ends. Classic widening sends the growing side straight to `INT_MIN` or
`INT_MAX`, which loses invariants such as an LCG state `s = (s * a + c) % 2^31` staying in `[0, 2^31)`: the state
starts at `[7, 7]`, the first pass sees `[7, 1282168116]`, and the jump to `INT_MAX` keeps every later multiply
checked. Widening now jumps to the nearest landmark beyond the incoming hull. A function's landmarks are 0,
`|k| - 1` and `1 - |k|` for each `% k` with a constant `k`, `c - 1`, `c`, `c + 1` for each constant operand of an Int
compare, and each non-negative constant `band` mask. The state above goes `[7, 7]` -> `[7, 2^31 - 1]` ->
`[0, 2^31 - 1]` and stays. After `LANDMARK_ROUNDS` (8) passes the landmarks are dropped and widening is classic again,
so the pass count stays bounded as before. Sound whatever widening picks: at the fixed point every parameter range
contains the hull of its incoming ranges, and the other values are recomputed from them each pass.

Codegen: `x % 2^k` whose dividend is known non-negative is one `and` with `2^k - 1`; a dividend that may be negative
keeps the signed sequence (gap 12). In pipeline's `generate` (with `next` inlined and `Rng` scalarized) every multiply
and add is unchecked, `% 2147483648` is one `and`, `/ 65536` one `asr`, and each `% k` drops its sign fix-up.

Fixtures `tests/native/lcg_ranges.zt` (an LCG through a `mut` struct parameter with several bounds, a state that goes
negative and prints negative remainders and quotients, a `band` state, counters bounded by a compare) and
`abort_range_landmark.zt` (a state reduced `% 1000` with a huge addend from a list still aborts with the exact overflow
message).

Deferred: whole-program facts per struct field and per-function summaries of parameter and result ranges. Every case
measured so far is inlined and scalarized before the range pass, so the loop parameter is enough; add them when a hot
callee that is not inlined has a parameter or result range that decides a check. Prior art for the summaries:
Nimony's [contracts and runtime check elimination](https://github.com/nim-lang/nimony/blob/master/doc/internals/contracts_elim_rtchecks.md)
splits a routine with a `.requires` into a guarded wrapper and an unguarded body that proven call sites call (indirect
calls can only name the wrapper); most obligations were proven, yet kernels ran only 1-6% faster, so the gain is small
unless the check sits on a hot dependency chain such as the LCG above. It does not cover overflow checks (Nim 3 wraps).

## Guarded if-conversion

Gap 12 (Collatz). Three IR rewrites in pass 16 and three codegen patterns; no rule changes, every abort keeps its
message and trace.

Bit tests (compiler/bit_tests.zt, before `select_small_diamonds`): `r = x % 2^k` whose every use is `== 0` / `!= 0`
becomes `band(x, 2^k - 1)` (exact for negative `x`: a remainder is zero exactly when the low bits are); `x / 2^j` in a
block dominated by the single-predecessor target of a branch on `band(x, 2^k - 1) == 0` (then edge) or `!= 0` (else
edge), `j <= k`, becomes `shr(x, j)` (exact: the low bits are zero, so the signed fix-up adds nothing). The range
analysis knows `shr` by a constant (`[shr(lo, s), shr(hi, s)]`), so checks after a halving stay removed.

Guarded select (compiler/select.zt): a diamond's arms may now hold pure builtins (`band bor bxor bnot wrapping_*`),
`shl shr ushr` by a constant in [0, 63], `/` and `%` by a constant other than 0 and -1, and Int `+ - *`; with any of
these at most 6 non-constant instructions over both arms. Every Int `+ - *` becomes `wrapping_*` in the speculated
copy. One the range analysis already proves needs nothing more; the others ("guarded") must be affine in one base
value defined outside the arms (`s * base + o`, `|s|, |o| <= 2^31`), and each gives the exact base interval where its
result fits (`[-K, K]` for `3 * x`, `[-K - 1, K]` for `3 * x + 1`, K = 3074457345618258602); the intersection is the
safe range. Then block B ends `branch safe, F, S`: F holds renamed copies of both arms, a fresh copy of the condition's
compare (so it fuses into the select) and the selects; S re-runs the original compare and branches to the original,
untouched arms. Outside the safe range the original code runs, so an overflow aborts at the same operation with the
same message, and an arm that would overflow only when not taken never aborts. The guard is the widest power-of-two
window inside the safe range, `shr(x, n) == shr(x, 63)` (two `asr` and a `cmp`; `n = 61` for Collatz) or one
`shr(x, n) <= 0` / `>= -1` when one side is unbounded, a compare with the exact bound when it is a small immediate,
and the biased unsigned compare only when no window fits. Guarded conversion needs both arms to compute something: a
one-sided diamond would trade one branch for another plus the guard (and it confused the constant-time word lint on
`aes_ct64_keysched`'s `k += 1`). The layout puts S and the arms reached only from S after the hot blocks, so F falls
through into the join.

Codegen: `wrapping_mul` by 2^k is `lsl`, by 3, 5, 9, 17 `add x, a, a, lsl k`; a select whose operand is
`wrapping_add(w, 1)` used once and separated from it only by dead constants and the select's flag compare is
`csinc` on `w` (x86-64: `lea` + `cmov`). Collatz's loop is now `and; asr; asr; cmp; b.ne; asr; add lsl; cmp;
csinc; adds; b.vs`: 0.916 -> 0.54 s on macOS (1.25x clang -O2, 1.10x the C select prototype), 0.72 -> 0.56 s in the
container. Fixtures `tests/native/guarded_select.zt` (negative, `INT_MIN`, both sides of the window and of K, a
negative scale, a range-proven arm that wraps when not taken, two bases) and `abort_guarded_mul_high`, `_mul_low`,
`_add` (overflow at `*` on both sides and at `+`, same message and trace as `--no-opt`).

Bit-test compares (part 2): a flag compare `== 0` / `!= 0` (fused into a branch or a select) of `band(x, m)`, `m` a
logical immediate, where the `band` is used only there and only dead constants sit between them, is `tst x, m` and the
`band` emits nothing (its result gets no register; `x` is still live since nothing is defined in between). For that
shape in a guarded select, select.zt moves the single-use `band` with the compare into S and copies it into F, and the
layout still treats an S of `band` + compare as the fallback. x86-64: `TestImm` sets a logic flag kind that maps only
EQ, NE, MI, PL; it becomes `test r, imm32` or `mov` + `test r, r`. Collatz's loop is now `cmp; b.eq; asr; asr; cmp;
b.ne; asr; add lsl; tst; csinc; adds; b.vs; mov; mov; b` with the chain `x -> tst -> csinc`: macOS 0.54 -> 0.503 s
(1.08x clang -O2), container 0.516 -> 0.464 s (1.10x C). Fixture `tests/native/bit_test_compares.zt` (branch, select,
loop, `!=`, sign-bit and wide masks, a mask that is no logical immediate, a `band` used twice, materialized compares;
negative, `INT_MIN`, `INT_MAX`).

## Slot-order map sort

Maps keep insertion order in storage and iterate in key order (SPEC). `map_order` (compiler/maps.zt) returns `[]` when
the keys are already ascending, else the slot permutation that sorts them. For `Str` and `Int` keys the permutation now
comes from the runtime (`rt.str_slot_order`, `rt.int_slot_order` in lib/runtime.zt): every key becomes one unsigned
64-bit word (a `Str` its first 8 bytes big-endian, zero padded, through the inline builtin `std.native.str_word`; an
`Int` `k xor INT_MIN`), and an LSD radix sort orders (word, slot) pairs, with 8-bit digits under 65536 keys and 11-bit
digits from 65536 on (6 passes instead of 8): all histograms in one pass, digits with a single bucket skipped, two spare
lists ping-ponged, insertion sort at 32 or fewer. `Str` keys tied on a word are ordered again on the next 8 bytes, or by
byte length when no key in the run reaches past them (such keys differ only by trailing zero bytes); the runs wait on a
work list, never on the stack. The order equals `<` (unsigned bytes, shorter first). Before, `map_order` built one heap
`Entry(key, slot)` per key (a copy of every key) and ran the keyed merge sort over 24-byte records. `entries()` and
`keys()` read through the same permutation (`keys()` used to call `sort` on a copy of the keys). Other key types
(`Bytes`) keep the old path.

The runtime itself iterates `Map[Str, Str]` headers, so its maps take the slot order only when the user program pulls in
the root (`lower_runtime_maps` with `called.contains("str_slot_order")`).

`str_word` (codegen.zt `load_word_big_endian`): inline strings shift their data word and `rev`; heap strings load 8
bytes at `data + at` when 8 remain, else the 8 bytes that end at the string's end (header bytes for strings under 8
bytes, still inside the object), `rev`, and shift the bytes before `at` out. It never reads past the end. wasm builds
the word byte by byte.

Fixture `tests/native/map_slot_order.zt`: shared 8/16/24-byte prefixes, the empty key, multi-byte UTF-8,
0/1/2/31/32/33/300 keys, 70k keys with many ties, `Int` edges, each compared with `sort()` of the same keys through
`keys()`, `values()`, `entries()` and `for e in m`. Keys that differ only by trailing `\0` need `Bytes` to build, so
they live in `tests/native/bytes_map_slot_order.zt` (native only, like every `bytes_*` fixture).

Numbers (container, A/B against main 039fb34, best of 7): tokenize 0.856 (peak 109 -> 80 MB), json_std 0.912, the rest
within noise; tokenize 1.41x -> 1.27x Rust glibc. On tokenize's 550k-key map `for e in m` takes 55-60 ms before, 19 ms
with 8-bit digits and 16 ms with 11-bit digits, `keys()` 41 -> 22 -> 18 ms. Self-build time unchanged.
bench/perf/README.md "Slot-order map sort".

## Counted pushes, carried-last min/max, zero-skipping clone

Gap 5 (grid, 1.63x C). Split in the container (7000): edit_distance 109 ms vs C 45 ms, the LCS table 139 vs 98 ms, of
which building the zero table and copying its rows at first write 79 vs 49 ms. edit_distance's inner loop is about 58
instructions per cell against C's 22, and is bound by instruction count, not by its dependency chain: C variants that
add zontan's bounds, overflow and capacity checks run as fast as plain C. Hand-written zontan variants located the
cost: a preallocated row plus `min(min(sub, up), left)` order runs 62 ms; the original min order alone costs 28 ms
of that, the checked `push` 22 ms.

Four changes, none a rule an agent must plan around:

1. **Min/max codegen** reads its operands from their homes and writes the result's home (`cmp; csel`), instead of
   moving both into scratch registers first.
2. **Carried-last min/max** (pass 22, after pushed elements are forwarded): in a simple loop, a header parameter whose
   back-edge value is an Int `min` (or `max`) tree of single-use nodes is a recurrence. Leaves that depend on the
   parameter inside the loop are folded last, the others first, so the chain from one iteration to the next is one
   `cmp; csel` (`min(sub, min(up, left + 1))` becomes `min(min(sub, up), left + 1)`). Int `min` and `max` are
   associative and commutative with no overflow, so the result is the same value; Float trees are left alone.
3. **Counted pushes** (pass 22): in a simple loop whose only exit is the header's `j < bound` (`j` a header Int
   stepped by 1 on the back edge, `bound` defined outside the loop), a list parameter whose back-edge value is
   `push(xs, v)`, where `xs` is used in the loop only by that push (and by reads before it in its block) and the push
   result only by the back edge, is reserved before the loop: a new preheader block computes
   `trips = bound > j0 ? bound - j0 : 0`, `xs1 = reserve(xs0, trips)` (unique, capacity for `len + trips`, the same
   growth routine as inline-struct pushes; more than 2^28 items reserves nothing), `limit = list_capacity(xs1)` and
   `d = len(xs1) - j0`. In the loop `len(xs) == j + d`, so the push becomes `push_at(xs, j + d, v, limit)`: one compare
   with `limit`, the store and the length store, no uniqueness check and no length load (C keeps the length in a
   register; a load of the length just stored is a store-to-load dependency per iteration). `k >= limit` takes the
   ordinary push slow path, which keeps the result exact if `reserve` gave less. Single-word items only (inline-struct
   lists keep `push_fields`). wasm lowers `reserve` to the list itself and `push_at` to `push`.
4. **Zero-skipping clone**: `rt.clone` (copy-on-write of a shared list or struct) asks the allocator whether the new
   block is fresh memory (bump from a mapped heap chunk, or a new large mapping: zero pages never written). Into a
   fresh block it copies two words at a time and skips pairs that are zero, so a table of `n` references to one zero
   row (`zeros` pushes the same row) costs a read of the row per first write, and the page faults happen at the DP
   loop's own writes, as with C's `calloc`. Blocks reused from free lists are copied in full.

Measured 2026-11-23: grid 1.63x -> 1.30x C (numbers in bench/perf/README.md). Fuzz shapes `row_build` (counted push
with a three-leaf min/max recurrence) and `wide` (shared rows past the paged classes) catch a mutated counted push in
17 of 100 seed-1 programs and a dropped min/max leaf in 11.

## Known callbacks, fast paths, side cloning, inline stream status

Gap 6 (line copy, 1.45x C++). `write(f, line + "\n")` already concatenates in place, so the two-puts plan was void; the
remaining cost was `map_err` callback overhead and `Result` values made only to be tested. Four changes:

1. **Known callbacks** (compiler/callbacks.zt): a function parameter of a function type that every call site (a single
   caller) passes the same known function becomes a direct call, so the callee can be inlined.
2. **Fast paths** (compiler/fast_paths.zt, pass 7 after `inline_small_leaves`): a callee whose straight entry chain
   ends in a branch with one arm that returns after at most 8 plain instructions has that path spliced into its callers
   (fast block, an `OInlined` marker for non-transparent callees so trace frames stay exact, the original call as the
   slow block, then the rest). Without the marker a failing guard loses its "called from" line (fixture `fast_path_depth`).
3. **Side cloning** (compiler/known_variants.zt `side_cloned_once`): when not every edge into a tag test carries a made
   value, the side block is cloned for one made edge if its own values stay local and nothing reached without passing
   the test uses the tested values. On the copy loop this leaves `file_write -> tag -> branch -> +1 -> jump`, with no
   `call map_err` and no `make Result.Ok`.
4. **Inline stream status**: `next_line` and `next_chunk` load the stream status word inline and branch to the
   message stub (`abort_on_failed_stream` in codegen.zt; its constants must match the library's `STREAM_STATUS`).

Also fixed in compiler/inline.zt: `enters_code` treats any builtin with a function-typed operand as entering user
code (tests/net/serve.zt lost a trace frame). Fixtures `fast_path_{helper_loop,guard_abort,depth,arith_abort}`; mutations
that drop the marker, allow arithmetic in a fast path, or skip the clone safety check are each caught.

## Safe-limit loop splitting

Gap 5 part 2 (grid 1.30x C). The LCS inner loop runs about 24 instructions per cell against C's 11; four of the five
checks per cell are bounds checks on the two rows (`table[i]` taken out by pass 20, `table[i - 1]` read), whose
lengths the compiler cannot relate to `b.len() + 1`. C with the same checks (row length loaded per check) costs
+12 ms user of the 27 ms gap in the container at 7000. edit_distance has one ordered check on `previous[j - 1]` and
`previous[j]` per cell.

Length facts through `zeros` (rows built by counted pushes, the table of copies of one row, rows written in place
keeping their length) would need element-length facts through calls and take/put-back; they help only programs that
build their tables the same way. Splitting the loop at a safe limit helps every counted loop that indexes a list whose
length the loop does not change (`a[i] + b[i]` with `i < a.len()`, grid neighbours, DP rows), which is what agent
programs write. It is the main/post loop split of range-check elimination in JIT compilers:

1. **Shape** (pass 22, after counted pushes): an innermost simple loop whose only exit is the header's
   `j < bound` (`j` a header Int stepped by a positive constant, `bound` defined outside the loop), the compare used only
   by that branch, header instructions free of effects (constants, compares, arithmetic, `len`), at most 300
   instructions.
2. **Candidates**: `xs[j + c]` reads, writes and item-field writes (`|c| <= 2^20`, `start + c >= 0` proven by `int_ranges`
   over `strict_bounds`; otherwise the access is no candidate and keeps its check, which also covers negative indices;
   a loop with no candidate is not split) on a list whose length root (`length_roots`: set-index chains and parameters merging one root) is defined
   outside the loop, unless `bound` is `len(ys) + d` with the same root and `d + c <= 0` (already proven). Per root the
   largest `c` counts.
3. **Split**: a new preheader computes `limit = min(bound, len(x1) - c1, len(x2) - c2, ...)`, where `xk` is the
   list itself when defined outside the loop, else the header's entry argument with that root (both live there, so no
   copy is forced). A clone of the loop runs while `j < limit`; its exit jumps to the original header with the clone's
   header values, and the original loop (all checks) finishes the remaining iterations. Both run the same body in the
   same order, so output, aborts and their messages are unchanged.
4. **Facts**: `x < min(a, b)` (and `>`, failed `<=`/`>=`) teaches `x < a` and `x < b` (strict_bounds), so in the clone
   `j + c < len(xk)` proves every candidate check through `below_length`.

Built in compiler/safe_limit.zt (pass 22, after `forward_pushed_elements`; `int_mins` / `below_min_tree` in
compiler/bounds.zt for item 4). Range facts are computed once per function that has a loop of the right shape, so
functions without one pay nothing. Fixtures: `tests/native/safe_limit.zt` (lcs, pair sums, a triangle whose inner
start is the outer counter, offsets with an unknown start that must not split, a shift, a list grown while read,
item-field writes, a step other than 1) and `tests/native/abort_safe_limit_offset.zt` (`rises` reads `xs[j + 1]` past
the end: the abort and its message come from the original loop; expected output taken from `run --no-opt`). Golden `safe_limit_checks` counts `out_of_bounds` per function in
`ir --branches --target linux-arm64` of both fixtures (lcs 20, pair_sums 2, triangle 1, rises 1).

Mutations: dropping the `len - c` shift keeps the output (the clone cannot prove `j + c < len`, so the check stays) and is
caught only by `safe_limit_checks` (rises 1 -> 2); `int_mins` also collecting `max` is caught by the bounds.zt unit
test; `min(below, below)` with the original bound dropped is caught by the safe_limit fixture and by fuzz seed 1 in 1
of 100 programs. `tools/fuzz.sh 1 300`: 0 mismatches.

Measured 2026-11-24 (container, 7000): edit_distance 65 -> 56 ms (C 46), the LCS table 139 -> 133 ms (C 105, mostly
page faults both sides); grid 1.30x -> 1.23x C. A/B of all benches: grid 0.95, tokenize 0.94, the rest within noise;
stats moves +4-7% in its unchanged `map_sum` (same instructions, 64 bytes later); stats built by the old compiler
with one or two extra statements moves as much (412-450 ms), so this is code layout, not the split. Self-build 5.01 -> 5.16 s on macOS, compiler
binary +66 KB (0.5%). bench/perf/README.md "Safe-limit loop splitting".

## Deferred: loops without lists

Implement this and the next section when a bench profile shows the time; until then the unoptimized form is simpler
to keep correct.

`for i in range(a, b)` is a counted loop. `for v in xs.enumerate()` is a counted loop over `xs` that builds each
`Indexed` value. `for c in s.chars()` walks `s` one character at a time. None of them builds the list, and each
evaluates its operands once, before the loop, as the list version would. These forms are recognized only when the call
appears directly as the `for` operand.

`for i in range(a, b)` is done (lower.zt `range_bounds`), and so is `range(a, b).map(lambda)` with scalar items
("Lone map and filter stages"). `enumerate` and `chars` are still open.

## Deferred: prelude calls with function arguments

When `map`, `filter`, `fold`, `sum`, `any`, `all`, `find`, `sort_by` or `and_then` receives a lambda literal or a
named function, the call is emitted as a loop with the function body inlined, and no closure is created. The result
list is built directly in the destination of the call. `return` in an inlined lambda body ends that iteration with its
value, which is what the call would have returned from the lambda. A lambda in a variable or passed to a user
function stays a closure.

Done for `map` and `filter` with a lambda ("Lone map and filter stages") and for chains ending in `len`, `sum` or
`fold` ("Pipeline fusion"). Still open: named functions, and `fold`, `any`, `all`, `find`, `sort_by` outside a
chain (per-site helpers that call the closure).

## Self tail calls

A call of a function to itself in tail position (the value of the body, of a `return`, or of a branch in tail
position; not under `?`, an operator or a constructor) becomes a jump to the start of the body with the parameters
reassigned. SPEC §12 guarantees it, since the interpreter allows at most 10,000 nested calls. Each
iteration re-checks `requires`; `ensures` is checked for every iteration's arguments after the final result.

## Copy report

`zontan check --copies` adds every update that copies to the output: the update's span, and the span and kind of the
use that made its receiver shared (a binding, a store, a capture, a `for` lease, a call that returns the parameter,
or, for a parameter in shared mode, the call site that passed it while its argument was still live). It is the
analysis's own record, so it lists exactly the copies the running program makes.

```
app.zt: ok
lib.zt:4:5: copy: `kept` is used again at app.zt:9:12 (passed at app.zt:7:23, lib.zt:8:10)
shared.zt:16:9: copy: `b` still holds `a`, bound at shared.zt:15:13
```

`--json` adds `"copies"` after `"diagnostics"`: each entry has the update's `file`/`start`/`end`, `value`, `kind`
(`use`, `binding`, `store`, `capture`, `for`, `call`), `holder` when another variable holds the value, `at` (the
later use or the sharing event) and `via` (call sites, outermost first, when the update is in a callee).

Implementation: per function, test and lambda, a small CFG of events built from the AST: reads, definitions with the storage the new value shares (same value, holds it, part of it, holds its
contents), updates and returns. Backward liveness and forward "is also held by" facts run over it; an update copies
when its receiver is read later or a live holder exists. Parameters start held by the caller; an update at the last
use of a parameter becomes the callee's summary (`consumed`), and every call site re-checks it with the argument, so
copies are charged where the caller still uses the value. Summaries (`consumed`, `flows_to_result`) iterate to a fixed
point over the whole program. `x[i] = f(x[i])`, `let row = grid[i]; …; grid[i] = row` and the same with fields do not
count the container as a later use: the old element is overwritten, never read (SPEC §12; the native backend's
take/put does this for indexes).

Known ceilings: list `+`/`concat` and `sort` results do not track element sharing; lambda parameters are treated as
owned; a call through a closure value is not summarized.

## Oracle

`zontan run --no-opt` and `zontan build --no-opt` run only the lowering passes (closure builtins, composites, maps,
reference counting). Every optimization must satisfy: for each bench task, `tests.zt` and the hidden tests give
byte-identical output and the same abort location with and without `--no-opt`. `tests/golden.sh` passes with
`ZONTAN` set to a wrapper that adds `--no-opt` to `run`.

The randomized check is `tools/fuzz.sh <seed> <count>`: `tools/fuzz.zt` generates programs that bind, store,
capture, iterate and pass values, and each must give the same stdout, stderr and exit code from `zontan run` and
`zontan run --no-opt`. Failing programs are kept in `./fuzz-failures`. Every optimization step runs seeds 1..5 with
200 cases each before commit, natively (Linux arm64 or Docker alpine with a stage2 ELF as `ZONTAN`; the wasm
target under Node works but is slower), and must report 0 invalid, 0 unsupported and 0 mismatched. A new pass that
rewrites a loop shape the generator does not emit adds that shape to the generator in the same step.

## Pipeline fusion

`compiler/pipelines.zt` (optimizing pass, before `lower_closure_builtins`) turns a chain of `filter` and `map` stages
ending in `len`, `sum` or `fold` into one transparent helper with one loop and no intermediate list. A chain is
gathered backwards from the reducer inside one block; every intermediate list must have no other use, and every
callback must be a lambda (`OClosure` of a function), so the helper calls it directly with its captures and the
stage's call site, and `inline_small_leaves` later inlines it.

Strict semantics stay visible by a counting rule instead of a re-run: a callback is *harmless* when its body has no
calls, loops, aborts or effects (constants, comparisons, fields, Float arithmetic, Int `/` and `%` by a constant
other than 0 and -1, and a short list of pure builtins). A chain is fused only when at most one callback (stage or
`fold`) is not harmless; then the order of every abort and effect is the same as stage by stage, and the trace is
too (the helper is transparent, each callback keeps its stage's site).

The helper runs where the reducer stands, so fusing also moves a stage past the instructions written between it and
the reducer: `let kept = xs.filter(f)`, `print(..)`, `kept.len()`. A stage that is not harmless moves only when
everything it passes is order-free: a harmless instruction, a closure, or a `filter` or `map` whose callback is
harmless (`can_wait`). A `range` that a chain or a lone `map` takes over moves under the same rule, because a range
too wide for an Int aborts. Before 2026-12-23 neither was checked, and every release up to 0.3.0 runs such effects
too late; `tests/native/pipeline_effect_order.zt` and three `abort_*_before_effect.zt` hold the cases.

`==`, `to_str`, `contains`, `has_key` and `get` are harmless only when the type they walk cannot nest without bound
(`shallow`): on a recursive type they can run out of call depth.

Known limit: a call made within a few levels of the 10,000-call limit can itself overflow, and a harmless callback
moved past a `print` then overflows after it. Holding that order too would mean moving no stage past an effect.

An Int `sum` can overflow too, but the helper generates its check, so it does not count. When a stage is not
harmless, an overflow at element i does not abort at once: stage by stage, that stage still runs over every later
element before `sum` starts. The overflow branch drains instead: it runs the stages up to the last not-harmless one
over elements i+1.. (no sum) and then aborts with the sum's message for element i. If the risky stage aborts in the
drain, that abort wins, as unfused; its effects (a `print` in a `map`) come out in the same order. Every (stage,
element) pair still runs at most once. `xs.filter(f).map(fn(o) { o.qty * o.price }).sum()` is fused this way.

Not fused: chains that end in a list (`filter(f).map(g)` used as a list), `any`/`all`/`find` (short-circuiting
skips aborts of earlier stages), named functions as callbacks, chains spread over blocks.

## Lone map and filter stages

The same pass then takes every `map` or `filter` on a list whose callback is a lambda and that no chain took: the
builtin becomes a call of a transparent per-site helper (`map_each`, `filter_each`, `range_map`) with the list and the
captures as parameters. The helper walks the list and calls the lambda directly at the builtin's site, so there is one
callback per element in element order, as `rt.list_map` and the `filter` helper do, and aborts and traces are the
same; `inline_small_leaves` inlines the lambda and the closure goes when it has no other use.

The result of a `map` whose items are Int, Float or Bool is `unfilled_list(len)` filled with `set_index`:
`unfilled_list(n)` is a list of length n whose words are not cleared, which is safe because every slot is set before
anything reads the list and scalar items release nothing if the lambda aborts (`bounds.zt` knows that it has length
n, as for `new_list(n)`, so the store's bounds check goes; the uniqueness check leaves the loop); other item types
push onto `reserved_texts(len)`, a list with room for every item. A `filter` with scalar items stores every item at
`out[kept]` of `unfilled_list(len)` and adds the keep flag to `kept` with a select, so there is no branch on the
data, then `take(kept)` truncates the unique list in place (the capacity stays `len`, as in C's
`malloc(n)`; pages past the kept items are never touched); other filters push onto `list[]`.
`range(a, b).map(f)` with scalar items, when the range has no other use, does not build the range: the helper counts
from 0 to `b - a` (0 when b <= a, the wrapping difference otherwise, the count `rt.range` allocates) and passes
`a + k`. A `map` of texts whose only use is a `join` stays a builtin for `write_text_into_callers`.

Not taken: named functions as callbacks, `map` on an Option or a Result, `range(..).map` with non-scalar items (the
range is built, then walked).

Measured 2026-11-23 (bench/perf `stats`, A/B in one arm64 container): 1.578 -> 0.976 s, peak 39 -> 31 MB;
`sort_structs` 0.258 -> 0.236 s; the other benches within noise.

Measured 2026-11-19 (bench/perf `pipeline`, 2M orders): native 0.230 -> 0.110s (3.1x Rust), wasm 0.343 -> 0.169s;
with the sum drain (revenue chain fused too) native 0.100s (2.9x), wasm 0.153s, peak 158 -> 138 MB.

## Indexed split

`limit_indexed_splits` (in `compiler/split_loops.zt`, pass 0 after the split loop fusion) looks at every `s.split(sep)`
whose only uses are `pieces[k]` with a constant `k >= 0` and gives the builtin a third argument, `max k + 1`. Both
backends then call the runtime's `split_prefix(s, sep, limit)`, which returns `s.split(sep).take(limit)`: it stops
at the separator after the last needed piece. The list and its `OIndex` stay, so an index past the end still sees
the full count when there are fewer pieces than the limit, and aborts with the same message (`index 2 is out of bounds
for a list of length 2`) at the same site; the empty-separator abort is the `split` builtin's own check and does not
move. `split_text` is `split_prefix` with no reachable limit. Both search with `scan_byte` (the line streams' 8-byte
search): a one-byte separator directly, a longer one by its first byte and then `matches_at` only there.

Not limited: a `len()` of the pieces, a loop over them, a non-constant index, pieces passed on or stored.

Measured 2026-11-22 (bench/perf `http`, 100000 round trips, A/B in one container): 0.640 -> 0.422 s together with
the std.net header changes; the limit alone 0.606 -> 0.577 s, the first-byte search 0.577 -> 0.462 s.

## Runtime pipeline

`prepare_runtime` (in `compiler/zontan.zt`) runs `runtime_optimizing_passes()` = 7, 9-17 and 23 on the runtime
program after `lower_runtime_maps` and before reference counting, so `lib/runtime.zt` gets the user program's
inlining, scalarization, CSE, bit tests and float constant hoisting. The runtime roots are listed in
`IrProgram.called_from_outside`, which `is_entry_point` honours: scalarization keeps their signatures, since codegen
and the hand-written routines call them by the fixed convention. Inlined-call markers in runtime code emit no depth
check (only user calls count depth), so `render_abort` still runs at the depth ceiling. Passes 24 and 28 moved
nothing on the math routines and stay out. Applies to every target (wasm shares `prepare_runtime`).

## Float literal loads

A float constant that `fmov` cannot encode is a data word loaded by `adrp` + `ldr d` (fixup `LoadLoData`: the page
offset scaled by 8; data words are 8-aligned) instead of `mov` + three `movk` + `fmov`. The x86-64 translator decodes
the pair as `FLoadData` and emits one rip-relative `movsd`. Words are not deduplicated: binary sizes did not change on
the goal-4 programs. Measured with the math routines (bench/perf/README.md "Math routines"): all five 0.960 -> 0.859 s.

## ASCII case routine and request building (goal 4 gap 1 part 2)

`lower()` and `upper()` call `rt.ascii_case` (runtime label 56): arm64 handles 8 bytes at a time with SWAR (a word-wide
range test on `a`-`z` / `A`-`Z` sets bit 5 of those bytes only), straight into the new `Str`; wasm uses a byte loop.
`copy_bytes` moves 16 bytes per step with `ldp`/`stp` pairs. std.net builds requests without temporaries: `header_line`
returns the line itself, `header_named` and the case-insensitive compares work on ranges, `request_text` joins its
pieces once, `http_target` and `url_host` read the URL range in place, and `host_header` and `same_folded` are gone.
Fixture `tests/native/ascii_case.zt` is Bytes-free so it also runs under wasm. Numbers: bench/perf/README.md
"HTTP client, gap 1 part 2".

## Deferred: contracts as facts

A `requires` proven at a call site, or an `ensures` that implies the caller's next check, could remove a runtime
check. Agent workloads spend little time in these checks. Implement when a profile shows them, and then also report the
proven claims per function in `check --json`.
