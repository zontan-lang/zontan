# Inline structs in lists

Status: design, 2026-11-19, reviewed against the code the same day (findings folded in: the boxes path for
comparators that own their arguments, comparator parameters split instead of wrapped, store rewrites before the
`OIndex` split, `owned_on_entry` checked by the verifier, cross-block elision as a second pass, SLP pairing of
`OSetItemFields`, map place updates stay copies). Steps 1 and 2 implemented 2026-11-20 (A/B vs pointer layout:
ledger 0.90x, pipeline 2M 0.85x time and 107 -> 77 MB peak, no bench slower; self-build of the same source equal).
SPEC is unchanged: this is a representation change, invisible to programs except in speed and memory.

## Why

`pipeline` 10M is 1.83x Rust in time and 1.40x in peak (535 MB vs 382 MB). Each `Order` is an 8 B pointer in the
list plus its own 48 B block (header and 5 fields); Rust holds 40 B inline. What the layout costs, from the profile
in [performance goals](performance-goals.md):

- one `alloc_class` per order in `generate` (9.5% of the profile) and 10M single-block frees when the list is
  dropped (5%);
- 56 B of memory traffic per element in the fused loops, which are memory bound (0.95 ns per element, 59 GB/s);
- a pointer chase per element, which turns into cache misses once the blocks are not in allocation order.

[Optimizations](optimizations.md#native-backend-revisited-decisions) already decided this in 2026-11-16: "lists of
structs whose fields are all scalars store their elements unboxed and contiguous". This document settles how.

## Decisions

### 1. Which element types are inline

`inline_words(adts, ty) -> Int` in `compiler/ir.zt`, next to `product_field`, is the only rule. A `List[T]` is
inline when `inline_words(T) > 0`:

- `T` is a struct (not an enum, not a tuple), after substituting its type arguments;
- it has 1 to 8 fields;
- every field is `Int`, `Float`, `Bool` or `Unit`.

The result is the field count; an element takes `8 * inline_words` bytes and starts at `list + 16 + i * stride`.

Why this rule:

- **A pure function of the element type.** The IR is monomorphized before the backends (`lower.zt` `instance`,
  `drop_label` rejects `TyParam`), so every op knows its element type. `List[Order]` has one layout everywhere:
  in generics, in `List[List[Order]]` (the outer list holds pointers to inline inner lists) and in the values list
  of a `Map[K, Order]` (maps lower to `List[K]`/`List[V]`).
- **Scalar fields only.** No field needs RC, so an inline list is, for copying and freeing, a scalar list with a
  stride: `drop` is one `free`, clone and COW unsharing are a word copy, `concat`/`slice`/`gather` copy words, and
  `element_flag` stays 0 (no `dup_items`). Every routine that would need an RC walk at stride stays out of this step.
  The motivating types are all covered: `Order` (pipeline), `Body` (nbody), `Account` and `Totals` (map values in
  ledger and report), `Indexed[Int]` (`enumerate` of a `List[Int]`), `MapEntry[Int, Int]`, and compiler types such as
  `Interval` and `Offset`. Structs with `Str` fields (`Person`, `Txn`, `Item`) keep pointers; those benches are
  already at 0.89-0.94x time. See [Extension: pointer fields](#extension-pointer-fields).
- **At most 8 fields.** An element copy (materializing, gathering after a sort, copying between lists) stays
  within one cache line, and a derived list (a `filter` result) costs at most 64 B per element instead of a shared
  8 B pointer. Larger all-scalar records are rare in agent code and keep sharing.
- **At least 1 field.** A zero stride breaks capacity arithmetic; an empty struct is not worth a special case.
- **Not tuples.** The language has no tuples; the compiler never builds a list of tuples (maps lower to a tuple
  *of* lists).
- **Not enums.** `Option[Int]` and friends have variable shape; inlining them needs a tag plus the widest payload.
  Not needed for any measured case.

### 2. What `xs[i]` produces: views and copies

A struct value in the IR stays a pointer `p` whose field `k` is at `p + product_field(k) = p + 8 + 8k`. Reading an
element of an inline list produces one of two things:

- **A view**: `p = list + 8 + i * stride`. Every field load through it is unchanged (`OField`, SLP pair loads,
  keyed-sort key paths), but there is no header at `p`: a view must never be dup'd, dropped, freed, cloned, made
  unique, stored as a pointer, captured or returned.
- **A copy**: a fresh block (`alloc_class` of `product_field(n)`, then `n` words copied from `view + 8`). It is an
  ordinary owned struct value.

`OIndex` on an inline list always means "view". A new op `OCopyItem(value)` turns a view (or any struct pointer)
into a fresh owned block. Choosing between them is RC's job, with one guard in front:

**Whitelist.** A view may only be used as:

1. the base of `OField`;
2. an argument of `OCall` at a *view-safe* parameter (below);
3. the operand of `OCopyItem`;
4. the stored value of an inline store: `push`, `OSetIndex` or `OList` into an inline list (these copy the fields;
   see 4).

Any other use (a consuming use, `OCallClosure`, `OMake`, `OClosure`, a builtin, a terminator, an edge argument)
gets a copy first.

**View-safe parameters.** Parameter `p` of `f` is view-safe when `p` is in `f.borrowed_params` and every use of `p`
in `f` is on the whitelist with "view-safe" read recursively: a greatest fixed point over the call graph, starting
from all borrowed parameters of inline type. Being listed is not enough on its own: `insert_in_func` dups on entry
(`owned_on_entry`, rc.zt:680) any listed parameter its own analysis finds not borrowed, and comparator parameters
are never pruned from the list (rc.zt:148). Whitelisted uses are all borrows, so they keep `borrowing.borrowed[p]`
true; `check_views` asserts it. A view-safe parameter may receive views or real blocks; it never touches the
header either way. Without `infer_borrowed_params` (`--no-opt`) the only borrowed parameters are sort comparators,
so `--no-opt` passes views only to them and copies for other calls.

**The rewrite, inside `insert_rc`** (pass 24, a lowering pass, so it runs with `--no-opt` too), in a new module
`compiler/inline_items.zt`, in this order:

0. *Store rewrites first:* `OSetItemFields` (3), `push_fields` and the `OList` fields form (4). They match on
   `r = OIndex(...)` and `OSetField`/`OMake` chains, which the split below would otherwise hide behind an
   `OCopyItem` (an `OSetField` is not a whitelisted use).
1. *Before RC.* For each `r = OIndex(xs, i)` on an inline list: if some use of `r` is not on the whitelist, split it
   into `r0 = OIndex(xs, i); r = OCopyItem(r0)`. `r0`'s only use is the adjacent `OCopyItem`, a borrow, so RC
   elides it; `r` is a fresh owned value (not a projection), dropped by RC after its last use. The same split is
   applied to the parameters of `sort_by` comparators of inline element type (6): `p' = OCopyItem(p)` before each
   use of `p` that is not on the whitelist.
2. *RC as today.* Whitelisted uses are all `Borrow` mode, so for each remaining `r` RC does one of: elide it
   (borrowed projection, `elide_borrowed_projections`), treat it as borrowed from a borrowed source
   (`borrowed_values`), or insert `ODup(r)` / `OTake` right after the `OIndex` because `r` outlives what it may
   borrow.
3. *After RC.* An inline `OIndex` immediately followed by `ODup(r)` or `OTake { value: r }` becomes
   `r0 = OIndex(xs, i); r = OCopyItem(r0)` and the `ODup`/`OTake` is deleted: `r` is now an owned block, exactly what
   the dup would have produced, and RC already placed its drops. Every other inline `OIndex` result is a view.

This is option (a) of the handoff (copy only when the value escapes) without a new escape analysis: SSA plus "an
update happens only at the last use of its receiver" means a view stays valid exactly as long as RC would let a
borrowed item pointer stay valid, and that is what RC already computes. (The one in-place write before a last use,
`rows.zt` emitting `OTake` on a table of rows, rows.zt:213, only touches lists whose items are lists, never inline
lists.) A view of `xs` used in the same
instruction that consumes `xs` (`xs = xs.push(xs[0])`, a swap `xs[i] = xs[j]`) fails `root_kept`, gets an `ODup`, and
becomes a copy.

**Cross-block views** (step 2, performance). `elide_borrowed_projections` only elides within one block, so
`for o in orders { if o.status == 1 { total += o.qty } }` over a local `orders` would copy every element (today it
costs an inc and a dec). Extension, for inline `OIndex` results only: when the projection's root has no `Consume`
use and no terminator use anywhere in the function, and `r` has no terminator use, elide `r` with uses in any block,
rewriting those uses into uses of the root (the existing trick that keeps the root live until the last use of the
view). The root is then never updated in place while any view of it is live. It runs as a second pass, after the
in-block elision has filled `roots` for every block: blocks are not in dominance order (`for_loop` creates the exit
block before the body, lower.zt:1700-1707), so the in-block pass can meet a use before its root is known, and using
`base` instead of the full root chain would let the root be dropped while a view of it is live.

**Verifier.** After `insert_rc`, `check_views` walks every function: values defined by an inline `OIndex` and
view-safe parameters may appear only in whitelisted positions, and every view-safe parameter has
`borrowing.borrowed[p]` (no `owned_on_entry` dup). A violation is an internal compiler error ("view escapes"),
never silent corruption. It runs on every build; the fuzzer and golden suites then catch a bad rewrite as an error
instead of a crash.

### 3. Mutation of an element

There are no interior references in the language: `mut` arguments are `NAME { "." NAME }` (SPEC §11), and
`xs[i].f = v` lowers to `r = OIndex(xs, i); r1 = OSetField(r, f, v); ys = OSetIndex(xs, i, r1)` (`lower.zt`
1778-1801). So the question is only how to make that cheap. New op:

`OSetItemFields { base, index, fields: List[Int], values: List[Int], site }` produces the list with element
`index`'s fields `fields[j]` set to `values[j]`, in order. Codegen: bounds check (site of the `OSetIndex`), make
the list unique (COW through the existing `make_unique` stub, word copy of `2 + len * stride` words), then one
store per field. No allocation; scalar fields need no release.

Pre-RC rewrites in `inline_items.zt`, per block:

- `r = OIndex(xs, i)`, a chain `r1 = OSetField(r, k1, a1) ... rn = OSetField(r(n-1), kn, an)` where every
  intermediate has exactly one use, and `ys = OSetIndex(xs, i, rn)` with the same `xs` and `i` values, and no use of
  `r` after the `OSetIndex`: replace the chain and the `OSetIndex` by
  `ys = OSetItemFields(xs, i, [k1..kn], [a1..an])` at the `OSetIndex` position. `r` keeps its other uses (reads
  before the write) and its own bounds check.
- `ys = OSetIndex(xs, i, m)` with `m = OMake(S, f)` used only there: `ys = OSetItemFields(xs, i, [0..n-1], f)`.

Both forms appear in nbody (`bodies[i].vx -= dx * mj`, all fields read before the write) and in `elements.zt`
flushes. Without this rewrite nbody would allocate and free a 56 B block per updated body per step, so it lands
in step 1 with the layout. Today SLP pairs adjacent float stores of the flushed `OSetField` chain
(slp.zt:188-199); `slp.zt` must pair adjacent `Float` fields of an `OSetItemFields` the same way (one 16-byte
store), or nbody loses them.

Any other `OSetIndex` into an inline list copies the value's fields into the slot (the value operand becomes a
borrow, see 4).

### 4. Stores, RC of fields, copies

- **Stores borrow.** For an inline list, the element operand of `push`, `OSetIndex` and each item of `OList` is a
  `Borrow` in `rc.zt` `operand_modes` (today they consume). The store copies `stride` words from `value + 8`; a view
  needs nothing more, an owned block is dropped by RC after its last use. `operand_modes` needs the value types and
  `adts` to decide; pass them from `func_modes`.
- **`push_fields`.** `push(xs, m)` with `m = OMake(S, f)` used only there becomes
  `OBuiltin("push_fields", [xs] + f)`, so `orders.push(Order { ... })` writes five words into the slot and allocates
  nothing. `builtin_consumes("push_fields", 0)`; the fields are scalars.
- **`OList` of struct literals** whose items are all single-use `OMake`s becomes an empty `OList` followed by one
  `push_fields` per item; other inline `OList`s copy each item.
- **`cse.zt`** asks `consumed_operands` (cse.zt:54, 159), which is `operand_modes(op, [])`; it must get the same
  store-borrow modes as RC, so pass it the types too.
- **Old slot contents** are scalars: overwriting them needs no release. `OTake` never survives on an inline list
  (step 3 of the rewrite turns it into a copy; the later `OSetIndex` overwrites the slot).
- **Drop** of an inline list is `free` only (`gen_drop` in both backends skips the item walk).
- **COW unshare** (`unshare_list`, wasm `unshare`) clones `2 + len * stride` words, no `dup_items`.
- **`element_flag` / `flag_of`** become `items_are_pointers(element) = is_heap(element) && inline_words(element) == 0`.
  Every site that asks "are items RC pointers" goes through it.

### 5. Stride and addressing

- Length at +8 stays the element count, so `len`, bounds checks, `bounds.zt` and `lengths.zt` facts are unchanged.
- View address: `list + 8 + i * stride`. arm64: `add_lsl` when the stride is 16, 32 or 64 bytes, else `mov` the
  stride and `mul` (both translated by the x86-64 backend; `madd` with an addend is not, so do not emit it); a
  constant index folds into `add_imm`. The `items_address` cache (`x11 = list + 16`) becomes `list + 8` for inline
  lists. wasm: `i32` arithmetic.
- Capacity: a list's byte capacity is `class_bytes - 16` as today; room for one more element is
  `(len + 1) * stride <= capacity_bytes`. Growth keeps doubling (`alloc` rounds to a power of two; Linux large
  blocks `mremap`), so a 400 MB list touches only the pages it fills.
- The codegen store-to-load forwarding (`fg.stored`, `forward_item`) is off for inline lists: the stored block is
  freed after its fields are copied.

### 6. Runtime routines

Element-agnostic routines take one more argument, `w` = words per item (1 for every non-inline list), in both
backends: `list_push` (slow path), `list_concat`, `list_slice`. Copy counts become `len * w`, item addresses
`16 + i * w * 8`. `push_fields` uses the same grow path as `push` and then stores the fields itself.

`sort_by` on an inline list has two paths, chosen at the call by what codegen already decides with
`borrows_args` (codegen.zt:898-915):

- **Views**, when the comparator is an `OClosure` of a `borrow_comparator_args` target in the same function (the
  target has no other callers, rc.zt:116-140). Build a temporary word list of views (`list + 8 + i * stride`), run
  the existing routine on it with `flag = 0` and `owned = 0` (the comparator sort, or the keyed sort: `record_fill`
  loads the item word and follows `product_field` key paths, which works on views unchanged), then gather: a fresh
  inline list gets `stride` words from each sorted view. Both routines copy their input first
  (`copy_list_for_sort`, rt.zt:1675-1693), so there are two temporaries to free, or the views list is handed over
  owned to skip that copy. The target's parameters are made view-safe by the split in 2 (an `OCopyItem` inside the
  target before any non-whitelisted use), not by a wrapper: the comparator stays the function `closure_sort_keys`
  inspects, and its calls keep their trace lines and depth. An `OCopyItem` adds no trace line, so `run` and
  `run --no-opt` still print the same traces even when they place copies differently.
- **Boxes**, for any other comparator: a closure passed in as a parameter, chosen at run time
  (`xs.sort_by(if desc { by_b } else { by_a })`), or used elsewhere. Its target owns its parameters and drops them,
  so it must get real blocks. Build a word list of fresh copies of every element, run the existing routine with
  `flag = 1` and owned arguments exactly as for a pointer list today, gather the sorted copies into a fresh inline
  list, then release the copies and the temporary lists. One allocation per element, only on this path.

New routines per backend: `views_of(list, stride)`, `boxes_of(list, stride)` (copies in the struct's exact class),
`gather(items, stride)`, `release_boxes(items)`.

`map` whose source or result element is inline is lowered to an IR helper loop in `closures.zt` (add it to the
`wanted` condition next to `filter`), not to `rt` `list_map`: the generic view/copy/store rules then apply, and a
lambda inlined into the loop reads through views and stores through `push_fields`. `filter`, `fold`, `any`, `all`,
`find`, `sum`, `get`, `reverse`, `enumerate`, `contains`, `==`, `show`, map entries and task serialization are
already IR loops over `OIndex`/`push` and need nothing.

### 7. Fused pipelines

Nothing to change in `pipelines.zt`. The fused loop reads `item = OIndex(list, i)` and the inlined callbacks read
`OField(item, k)`; the list is a borrowed parameter of the helper, so `item` is a view and each field is one load
at `list + 16 + i * stride + 8k`. Building a collected inline list straight from a `map` stage is a follow-up.

### 8. Push and builders

`push_fields` covers struct literals pushed directly. `pushed.zt` (forwarding the last pushed element) and
`joined.zt` work on IR values and are unaffected; a forwarded struct value is the same SSA value the store copied
from. `scalarize.zt` can later treat `push` into an inline list as a non-escaping use of a split struct and emit
`push_fields` from its slots (step 3).

### 9. Other interactions

- **Maps**: `Map[K, S]` keeps `S` values in an inline `List[S]`. `m.get(k)` copies (it is wrapped in `Some`),
  `m[k] = v` copies `v`'s fields in. `m[k].f += 1` does not reach the `OSetItemFields` pattern: `maps.zt` reads
  `OIndex(values1, slot)` in one block (maps.zt:224-232) and writes `OSetIndex(values2, slot, ...)` in another
  (maps.zt:263-273). It stays a copy, an in-place field update of the copy, and a copy back: the same one allocation
  per update as today, where updating the shared struct clones it. Lowering a map place update into one block is a
  follow-up if ledger or report show it.
- **Tasks**: serialization is IR (`tasks.zt`), so it reads through views and rebuilds with pushes.
- **Legalized `==` / `show` / `contains`**: helper calls with view-safe parameters (opt) or copies (`--no-opt`).
- **std bodies** (`std.json`): no inline types.
- **Runtime written in Zontan** (`lib/runtime.zt`): goes through `insert_rc` too; it has no list of an inline type.
- **x86-64**: translated from arm64; only `mul`, `add_lsl`, `add_imm`, `ldr`/`str`/`ldp`/`stp` are used.
- **`drop_keeping.zt`, `exit_drops.zt`, SLP, `unique.zt`**: views are never dropped; `OCopyItem` results are
  ordinary blocks; `unique.zt` marks `OSetItemFields` results unique like `OSetIndex`.

### 10. Cheaper alternative, costed

Widening ranges in `compiler/bounds.zt` so the LCG chain in `generate` keeps `[0, M-1]` (the `% 2^k` and overflow
checks go, about 40 -> 16 cycles per order, about 0.1 s of the 0.2 s `generate`), plus batch allocation of
same-class blocks. It cuts time, not footprint: peak stays 1.40x and the fused loops stay at 56 B per element. It
is orthogonal to this design and small, so it is worth doing too (see the plan).

Expected from inline structs alone, 10M orders: peak 535 MB -> about 410 MB (1.05x Rust); time 0.33 s -> about
0.25 s (no `alloc_class` per order, one `free` instead of 10M, 13 passes over 400 MB instead of 560 MB), about
1.4x Rust. With the bounds widening as well, about 1.0x.

## Plan

Each step is one commit on a branch, and passes the full verify before the next starts.

0. **Bounds widening for the LCG chain** (independent, optional first): `compiler/bounds.zt` only; A/B pipeline,
   ledger, report, json, tokenize.
1. **Layout and correctness, all backends.** `inline_words` in `ir.zt`; ops `OCopyItem` and `OSetItemFields`
   (`op_operands`, `with_operands`, `map_operands`, `op_text`, codegen `calls_code`); builtin `push_fields`;
   `compiler/inline_items.zt` (store rewrites, then pre-RC splits of `OIndex` results and comparator parameters,
   view-safe parameters, post-RC conversion, `check_views`) called from `insert_rc`; store operands as borrows in
   `rc.zt` and `cse.zt`; SLP pairing of `OSetItemFields` float fields; arm64 and wasm codegen for view `OIndex`
   (`item_offset` and `items_address` are hard-coded to `16 + 8k` and `+16` today, codegen.zt:1021, 1558),
   `OCopyItem`, `OSetItemFields`, inline `OSetIndex`/`OList`/`push`/`push_inline`/`push_fields`, drop, unshare, `w`
   in concat/slice/push routines, `sort_by` by views or boxes and gather, `map` lowered by `closures.zt`. The x86-64
   backend follows arm64.
2. **Views where they pay.** Cross-block elision for inline `OIndex`; in `infer_borrowed_params`, a consumed inline
   element no longer makes its list `dirty` (it is a copy, not a borrow of the list's storage). A/B every bench.
   Step 1 alone turns the inc/dec of a multi-block loop over a local list into an allocation, copy and free per
   element (the compiler's own loops too), so merge into `main` only after step 2 and its A/B.
3. **Scalarize into stores** (skipped 2026-11-20: pipeline's order loop already compiles to `push_fields`, so no allocation remains): `scalarize.zt` emits
   `push_fields`/`OSetItemFields` from split struct slots.
4. **Measure and document** (done 2026-11-20): `resources.zt` table, bench/perf/README.md section, performance-goals.md rows.

### Fixtures (tests/native, with expected stdout/stderr)

- `inline_items_basic`: push of literals and of variables, index reads, `for`, `len`, `==`, `show`, `contains`,
  `get`, `find`, `reverse`, `enumerate` (of `List[Int]`: inline `Indexed[Int]`), `take`, `drop`, `+`, list
  literals, an empty list, a 1-field and an 8-field struct, a 9-field all-scalar struct and a struct with a `Str`
  field (both stay pointers), `Bool`, `Float` and `Unit` fields.
- `inline_items_update`: `xs[i].f = v`, `xs[i].f += 1`, two fields of one element, a field of `st.items[i]` through a
  `mut` parameter, `xs[i] = S { ... }`, swap `xs[i] = xs[j]`, an update of a shared list (the old one still prints
  the old values), `xs = xs.push(xs[0])` across a growth, a read of `xs[i]` kept across `xs[i].f = v`.
- `inline_items_escape`: an element stored in a map, in another struct, in an `Option`, captured by a lambda,
  returned from a function, passed to a non-inlined function that keeps it and to one that only reads it, an
  element of a list that is dropped while a copy lives on, and the same under `--no-opt`.
- `inline_items_sort`: `sort_by` with a keyed comparator, a comparator that calls a helper, a comparator that
  stores its argument (split inside the comparator), a comparator passed in as a parameter and one chosen by `if`
  (boxes path), a non-strict comparator (same result as the pointer layout), stability, and an abort inside each
  kind of comparator (same trace as the pointer layout, with and without `--no-opt`).
- `inline_items_nested`: `List[List[Order]]`, `Map[Int, Account]` with `m[k].f += 1`, `Map[Str, S]` entries, a task
  that returns a `List[S]`.
- `inline_items_large`: 1M elements pushed, filtered, summed and sorted (growth past 1 MB, `mremap`).
- `abort_inline_index`, `abort_inline_set`, `abort_inline_sort`: out-of-bounds read, write and an abort inside a
  comparator, with traces identical to the pointer layout.
- `tools/fuzz.zt` gains lists of a scalar struct: push, index, field update, copy to another list, pass to a
  function, sort_by.

### Acceptance

- pipeline 10M: peak <= 1.1x Rust, time <= 1.4x Rust (<= 1.1x with step 0).
- `zt-ab`, best of 11, no bench slower than noise; nbody, ledger, report, sort_structs, json, tokenize and
  word_freq named in the commit message.
- Full verify: `sh tools/verify.sh` (Linux) and `--mac` (also runs the wasm-hosted
  golden with `ZONTAN="node <oracle>/seed.mjs"`; plain `sh tests/golden.sh` on a Mac runs macOS native, not
  wasm), `sh zt-x64-golden/run.sh <repo>`; fuzzer seeds 1..5 x 200; bootstrap
  stage2 == stage3; self-build <= 7 s and <= 300 MB (now 4.6 s, 190 MB).

## Extension: pointer fields

Not in this design; decide after step 4 measures it. Lifting the scalar-only rule means: `drop` walks pointer fields
at stride; `OCopyItem`, gather, concat, slice and COW unshare increment pointer fields; `OSetItemFields` releases the
old field value; a view's field reads stay borrows of the list. All of it lives in the routines named in 4 and 6,
which is why every copy goes through them. Candidates: `Person`, `Txn`, `Item` (sort_structs, ledger, report).
