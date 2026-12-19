# Safe final IR: the rule set of memory-safety stage 5

Status: approved 2026-12-09, all seven items of §16 (it is item 1 of [memory-safety](memory-safety.md) §9: the
contract every future pass must satisfy). Docs only. Tree read: 70f75b62. Three independent reviews (twenty, fourteen
and eight findings) are worked in; §14 and §15 name what stays open. Amended at stage 4 step 5 (2026-12-13) with what
the user approved on 2026-12-11 ([memory-safety](memory-safety.md) §5.3.1): the `ascii_char` row of §3.1, §8.4 and
V1.14, and C2's order query until stage 5. Amended at stage 5 (built 2026-12-13 to 2026-12-15,
[memory-safety](memory-safety.md) §5.3.2) with what the user approved for it on 2026-12-13: remainder R5 (§1, §10,
§11, §13, §14 F11, §16 item 4), F7's fix (§4.2), and the forms its measurements added (V1.16, closed enums and reached
functions in §5 and §6, empty intervals, the unrolled packed filter in §9.1), each with its soundness argument; §15
holds what was measured.

This note defines when a final IR is **safe**, as rules that a checker `compiler/safe_ir.zt` applies in every build.
It covers V1 (shape), V2 (variants), V3 (bounds), V4 (fills) and V7 (arithmetic) of memory-safety §5.3. V5, V6 and
V8 (ownership, uniqueness, parallel units) are stage 6 and get their own note; §13 lists what stage 5 leaves to them.

The checker is built from this note in a session of its own. Its builder may read `ir.zt`, `types.zt`, `lib/`, the
code generators and the passes that emit IR. It must not need `bounds.zt`, `lengths.zt`, `unique.zt` or `rc.zt`: every
fact those files derive is restated here as a rule that stands on its own.

How the facts in this note were obtained: the IR types, the pass counts, the wasm imports, the `OTake` emitters, the
`edge_moves` truncation, the `unfilled_list` and counted-push emitters were read in the code for this note. Template
behaviour per operation and the builtin inventory come from a reading of `codegen.zt` and `wasm_codegen.zt` done for
this note by research agents; the counts in §15 come from an instrumented copy of the compiler whose binaries were
byte-identical to the unmodified one. A rule never depends on a count.

## 1. The claim

**Soundness.** If the checker accepts a program (the user `IrProgram` and the runtime `IrProgram`), then, given the
trusted items of §13 and the ownership rules of stage 6, no execution of the generated code reads or writes memory
outside the object an operation names, reads a slot that was never written, or treats a word as a type it does not
have. On wasm the claim also needs that no null heap word is used: a null does not fault there (finding F9, §14).
The claim also waits on remainder R5 (§10): its rows are accepted by name though their templates are not total as
built (finding F11), each until a template fix of its own moves it to T.

**Completeness is a bar, not a rule.** The rules are written to accept what today's passes produce. Whether they do
is measured by stage 5 (zero rejections in strict mode on the self-build, golden, the benches and the fuzzer). A
rejection found there is settled in one of three ways, in this order of preference: the pass is wrong and is fixed;
`decide_checks` writes a better witness; this note and the checker gain a form together. A rule is never weakened
without its soundness argument being restated here.

**The proof method.** Every rule below is an inference valid on one execution step. Soundness is by induction on
execution: assume every accepted claim held at every earlier step, show it holds at the next. Three lemmas carry it.

- **Lemma S (SSA).** The checker enforces single definition and definition-dominates-use (V1.2, V1.3). Then at any
  point dominated by the definition of `r`, every relation that held between `r` and values whose definitions
  dominate `def(r)` at the moment `def(r)` last executed still holds for the current values. (If one of those
  values were redefined after that moment and before the point, there would be a path from the function entry to
  the point that avoids `def(r)`.) So `r = lhs + c`, `t = tag(x)`, `n = len(xs)`, "the access `xs[i]` at `def(r)`
  succeeded" can be used wherever `r` is available.
- **Lemma L (lengths).** A list or text is a value: no operation changes the length seen through an SSA value that
  is still usable, with one exception, `shorten`, which lowers the length of a text in place. The stage 3 rule
  (memory-safety §5.1.2) covers it: a text's length never exceeds its capacity, its capacity never changes, and
  every byte below any length it ever had was written. So "below a length the value had when measured" is enough
  for an access to stay inside written bytes of the same object. That a consumed value is not used again is V5.
- **Lemma A (aborts).** A check the template keeps establishes its condition for everything after it: a kept
  `OArith` yields the mathematical result, a kept access yields `0 <= index < length`.

## 2. Where the checker runs

`decide_checks(program)` (stage 4, untrusted) writes the annotations of §3. `safe_ir.check(program, runtime, roots,
hosts)` then runs on exactly the values the code generator receives: the two programs; the runtime roots list (for
each name of `stdlib.runtime_roots()`, about 135, a function index of the runtime program, or -1 for a routine this
build does not need), through which the templates call runtime functions by position; and, for the wasm engine image
only, the hosts list (an import field and a function index of the host program). Call sites, all in `zontan.zt`:

| Path | Final IR | Call site (before) |
|---|---|---|
| native `build`, `run`, `test`, `build --test` | user program after pass 29; runtime program after `prepare_runtime` and `order_blocks` | `native_binary`, before `codegen.build` |
| `--no-opt` (any target) | user program after the lowering passes 2, 3, 5, 6, 25; the runtime program is still the optimized one | same call sites |
| `--target wasm`, `test` on wasm | user program after pass 27; runtime program without `order_blocks` | `wasm_binary`, before `build_module` |
| `--target web` | as wasm, after `fold_unmade_variant_tests` | same (`compiled_page` ends in `wasm_binary`) |
| wasm engine image (`build x.wasm`, `run x.wasm`) | the host program `wasm_host.zt` after pass 29 and its runtime program | `engine_image`, before `codegen.build_engine` |
| `zontan ir --branches` | as native | before `codegen.branch_report` |

Rules about placement:

- P1. Nothing may change either program, the roots list or the hosts list between `safe_ir.check` and the code
  generator. `order_blocks` on the runtime program therefore moves before `decide_checks`.
- P2. Every function of both programs is checked, referenced or not.
- P3. `zontan ir --passes N` does not run the checker; its output is not what a build compiles (gated parallelism,
  build flags). Strict-mode evidence comes from builds only.
- P4. The runtime program is checked in every build, including `--no-opt`, with the same rules. It gets no
  cross-function length claims (§6.4, L7).
- P5. The wasm module that the engine translates to machine code has no IR and is outside this checker (§13).

## 3. The annotation

### 3.1 Types

`Func` gains one field, `witness: Witness`. Nothing is added to `Op`: an annotation is keyed by the result value id
of its instruction, which is unique by V1.2, so passes that build instructions are not touched.

```
pub enum Check {
    CheckKept,                           // the template emits its test
    CheckFree,                           // V7: no overflow, no zero divisor, or value inside the builtin's range
    CheckKnown,                          // V3: index range inside a known constant length
    CheckBelow { limit: Int, of: Int },  // V3: index below `limit`, a length of the list or text `of`
    CheckCovered { by: Int },            // V3: inside what the access defining value `by` established
    CheckTestedAs { later: Int },        // V3: the template tests `later` in place of this access's start
}

pub struct Order { low: Int, high: Int, strict: Bool }   // low < high, or low <= high
pub struct Fill { list: Int, count: Int, done: Int, done_is_constant: Bool }
                                                          // done: a value id, or the number itself when constant
pub struct Tally { base: Int, shift: Int }                // len(list) = base + shift (mod 2^64)

pub struct Witness {
    checks: List[Check],        // per value id; an instruction with no entry is CheckKept
    ranges: List[IntRange],     // per value id; full range when not claimed
    orders: List[List[Order]],  // per block: facts claimed at block entry
    roots: List[Int],           // per value id: the value it shares its length with; itself when not claimed
    lengths: List[Int],         // per value id: known constant length, -1 when not claimed
    result_lengths: List[Int],  // per function result: known constant length, -1 when not claimed
    opens: List[List[Fill]],    // per block: the block parameters that are open lists (V4)
    tallies: List[Tally],       // per value id: counted-push claim, base -1 when not claimed (V4)
    rooms: List[Int],           // per value id: a value the capacity is at least, -1 when not claimed (V4)
    view_params: List[Int],     // positions of the block-0 parameters that are views (V1.9)
}
```

The empty witness (every list empty) is valid for every function and means "every check kept, nothing claimed". All
passes and tests that build a `Func` use it. A list shorter than its index space reads as "not claimed".
`view_params` is the one table `decide_checks` does not write: the pipeline copies it from the list
`split_inline_items` returns (the list `rc` receives today), on every path that runs that pass.

Which instructions read `checks[result]`, and what the code generator does with it:

| Instruction | Forms allowed | Effect of a form other than `CheckKept` |
|---|---|---|
| `OIndex`, `OSetIndex`, `OSetItemFields`; builtin `poke`, native only | Known, Below, Covered, TestedAs | no length test; TestedAs: one test on `later` |
| builtins `byte_at`, `checked_byte_at`, `bytes_at` (2 and 4 operands), native only | Known, Below, Covered | no length test; the inline-text test stays |
| builtins `put_le64`, `put_be64`, `put_le16`, native only | Known, Below, Covered, TestedAs | no span test; `put_le16` keeps its inline refusal |
| `OArith`, `ONeg` on `Int` | Free | no overflow test, no zero-divisor test |
| builtins `bytes_set`, `bytes_from_list`, the `int_bytes` family, native only | Free | no value-range test (§8.4) |
| builtin `ascii_char`, native and wasm | Free | no `b <u 128` test (§8.4) |

Any other instruction with a non-kept entry is rejected (V1.14). After stage 4 the code generators omit a test
**only** on these entries; `codegen.zt` and `wasm_codegen.zt` import neither `bounds` nor `lengths`. In-place
decisions (`unique`) stay as they are until stage 6.

`CheckTestedAs` names no site. The template finds the site of the later access, for the second abort message, by kind:
the first instruction after this one in the block that is a list access, when this is a list access, or a `put_*`
builtin, when this is a span; its start operand is `later`.

The code generator reads facts today for three decisions that are not "omit a test". After stage 4 each reads the
witness as the checker left it (rejected claims dropped, §11), so each rests on an accepted claim:

- C1. The division templates (`x / 2^k` as one arithmetic shift, `x % 2^k` as one mask) need a dividend that is
  not negative. They read the claimed interval `ranges[lhs].lo >= 0`, not a refinement.
- C2. Store-to-load forwarding keeps a remembered item across an `OSetIndex` on the same list when the two indexes
  differ. It asks `safe_ir.ordered(func, point, a, b)`, which answers yes only when `a < b` or `b < a` is in
  Facts(point) (§6.1), at the `OSetIndex` before its own step is learned. `codegen.zt` builds the function's
  `order_view` once and asks `ordered_at` per pair; `ordered` is the same query on a view built for one call
  (stage 5 step 11; before it, `order_facts.zt` seeded from the strict `orders[block]` answered). A forwarded `OIndex` omits its length test only on a non-kept `checks` entry
  (`decide_checks` writes `CheckCovered{by}` naming the read or the store it forwards from); a kept one emits the
  test and may still copy the register.
- C3. `writes_result_last` reads "this `OArith` has no test": the `CheckFree` entry.

What the templates do with a true fact stays trusted (§13 item 1); the rule here is only that no other fact source
exists.

### 3.2 Naming

A witness names values by id, blocks by index, never instructions by position. An edge is named by its source block
and by which edge of the terminator it is (`then`, `else`, or the single edge of a jump). "The access defining `by`"
is the instruction whose result is `by`; every instruction of the first three rows above has exactly one result.

### 3.3 In `zontan ir` output

- An instruction with a non-kept check prints a suffix: `; free`, `; known`, `; below v12 of v3`, `; covered v40`,
  `; tested_as v17`. Kept prints nothing, so output before `decide_checks` (`--passes N`) is unchanged.
- `zontan ir --witness <file>` prints, after each function, the tables: `ranges`, `orders bN: v1 < v2, v3 <= v4`,
  `roots`, `lengths`, `opens`, `tallies`, `rooms`, `views`. The default output omits them.
- The golden `ir` fixtures that go through `--branches` are re-issued once with stage 4 (approved, §9 item 2).

## 4. V1: shape

Notation: `ty(v)` is `value_types[v]`. `fits(a, e)` holds when `a == e`: lowering erases `TyNever` to `Unit`
(`lower.zt`, `erase`), so no type stands in for another; code after an operation that does not return is handled by
V1.7. Field types of an ADT are its declared types with the `TyAdt` arguments substituted for its parameters.
`heap(T)` is true for `Str`, `List`, `Fn`, `Tuple`, `Adt`. `inline(T)` is `inline_item_words(T) > 0` (a list whose
items are stored flat).

### 4.1 Function rules

- **V1.1 types.** `value_types`, `Func.results` and every ADT field type reachable from them contain none of
  `TyBytes`, `TyMap`, `TyParam`, `TyVar`, `TyError`, `TyNever`. `TyAdt(id, args)` has `id` inside `program.adts` and
  as many arguments as the ADT has parameters. `TyFloat2` occurs only where §4.3 allows.
- **V1.2 single definition.** Every value id below `value_types.len()` is defined at most once: as one block
  parameter or as one result of one instruction. Every id used is defined. Every id is below `value_types.len()`.
- **V1.3 dominance.** The checker computes liveness (V1.7) and the dominators of the live blocks over live edges
  itself (its own code; it cannot import `dominance`). A use at a live point is preceded by the definition in the
  same block, or the definition's block strictly dominates. Edge arguments, the branch condition, returned values
  and the abort message are uses at the end of their block. Values named by a witness obey the same rule at the
  point the witness is used.
- **V1.4 results.** Each instruction has exactly the number of results its row in §4.2 gives, and each result has
  the type the row gives.
- **V1.5 edges.** `edge.target` is a block index; `edge.args.len()` equals the target's parameter count;
  `fits(ty(arg), ty(param))` for each. `TBranch.cond` is `Bool`. No edge targets block 0: its parameters are the
  function's parameters and nothing else (I1, L7, T4 and V4.3 lean on this).
- **V1.6 returns.** `TReturn(values)`: `values.len() == results.len()` and `fits(ty(values[j]), results[j])`.
- **V1.7 dead points.** The checker computes which points can execute; it reads no type for this.
  - An instruction is *non-returning* when it is a builtin whose row says `returns: never` (§10).
  - A point is *live* when its block is live and no non-returning instruction precedes it in the block. A terminator
    is live when the end of its block is. A *live edge* is an edge of a live terminator. Block 0 is live; another
    block is live when a live edge targets it.

  Soundness: a builtin marked `returns: never` does not return (a template fact, §13), so no point after one in its
  block executes; and the first entry into a block that only dead edges target would need one of those edges to be
  taken. Hence a dead point never executes.

  At a dead point only V1.1, V1.2 and the counts of operands, results and edge arguments apply: no type rule, no
  dominance, no rule of §5 to §9. Wherever a rule of this note says "every incoming edge", "every edge" or "every
  `OCall`", it means the live ones. A call is taken to return, whatever its callee does. Dead points do occur in
  today's final IR (rc puts its drops after a non-returning builtin) and they are well typed; nothing was found to
  need more: lowering deletes every block the control-flow graph cannot reach (`remove_unreachable`), no
  source type says "does not return", and a never-returning builtin has the type of its call site (§10), so the edge
  after one is well typed. §15 names the measurement, and the rule that comes back if it finds a case.
- **V1.8 float pairs.** A `TyFloat2` value is not a block parameter, an edge argument, a call or closure argument,
  a capture, a returned value, or an operand of `OSelect`.
- **V1.9 views.** A *view* is the address of an item inside an inline list: it has no header word. Two kinds of
  value are views: the result of `OIndex` on a base with `inline(ty(base))`, and a parameter of block 0 whose
  position is in `witness.view_params` (its type must be a struct with `inline_words > 0`). A view may be used only
  as: `OField.base`; the operand of `OCopyItem`; an item of an `OList` whose result is an inline list;
  `OSetIndex.value` when the base is an inline list; the second operand of `push(xs, view)` with `inline(ty(xs))`;
  an `OCall` argument at a position in the callee's `view_params`. Every other use is rejected, edge arguments,
  `OSelect`, `ODup`, `ODrop` and every other builtin operand included.
  For an `OClosure{target: f, captures}` whose `f` has a non-empty `borrowed_params`: every parameter of `f` at a
  position of `captures.len()` or more is in `borrowed_params`, and each of those whose type is a struct with
  `inline_words > 0` is in `f`'s `view_params`. The inline sort reads one bit of the target, `borrowed_params.len() >
  0`, and then hands item addresses to both comparator parameters; the rule is keyed on that same bit and so covers
  every non-capture parameter, not the members of `borrowed_params`. That the runtime passes an item address to no
  capture, and to no target without that bit, is a template fact (§13 item 1). `view_params` is not derived by
  the checker; a table that lists too few positions is rejected at the call that passes a view, one that lists too
  many is rejected at the callee's first use outside the list above, and either degrades by rebuild (§11).
- **V1.10 calls.** `OCall{func, args}`: `func` is a function of the same program; `args.len()` equals its block-0
  parameter count; `fits(ty(args[i]), ty(param_i))`; the result count equals `callee.results.len()` and result `j`
  has type `callee.results[j]`. (Nine or more results too many overrun the caller's frame; a short edge leaves a
  parameter with a stale word.)
- **V1.11 closures.** `OClosure{target, captures}`: `target` is `TargetFunc(f)` in the same program; `f` has one
  result; `captures.len() <= params(f).len()`; `ty(captures[i]) == ty(param_i)`; the result type is
  `TyFn(types of the remaining parameters, results[0])`. `OCallClosure{callee, args}`: `ty(callee)` is
  `TyFn(ps, r)`, `args.len() == ps.len()`, `fits(ty(args[i]), ps[i])`, one result of type `r`.
- **V1.12 parallel sites.** `OParallel{unit, args}`: `unit` is a function of the same program whose parameter count
  is `args.len() + 1` or `args.len() + 2`; `ty(args[0]) == Int`; the last `args.len() - 1` parameters of the unit
  have exactly the types of `args[1..]`; the parameters before them are `Int`; one result, `Int`.
- **V1.13 builtins.** `OBuiltin{name, args}`: `name` has a row in the builtin table (§10) valid for this target and
  this program (user or runtime); the operand count and types match the row; one result of the row's type. A name
  with no row is rejected.
- **V1.14 annotations.** A non-kept `checks` entry sits on an instruction of §3.1 and has a form that row allows.
  On wasm only `OIndex`, `OSetIndex`, `OSetItemFields`, `OArith`, `ONeg` and the builtin `ascii_char` may carry a
  non-kept entry; every other builtin, `poke` included, is `CheckKept` there.
- **V1.15 function operands.** An operand that the builtin's row marks as a function id is defined by `OInt f` with
  `f` a function of the same program, and the row gives the call the template or the runtime makes with it; `f` must
  have exactly that signature.
  - `shared_enter(record, f, xs...)` and `shared_discard(record, f, held)` are one template: it moves `record` and the
    operands after `f` into the argument registers, calls `f` and reads one result. So the parameters of `f` are
    `ty(record)` followed by the types of the operands after `f`; `f` has one result, of the builtin's result type;
    and the builtin has at most 9 operands (`record` and the operands after `f` fill at most the 8 argument registers;
    the code generator cannot build more).
  - `shared_sleep(record, waiter, millis, f, timed)`: the template stores `f` in the waiter record, and the runtime
    calls it as `f(record, waiter)` and tests the result against zero. So `f` is `(Int, Int) -> Int`. `timed` is
    defined by `OInt 0` or `OInt 1`.

  A function operand with no signature in its row is rejected. A function operand at a dead point (V1.7) is not typed,
  but it still names its function for L7 and V1.16.
- **V1.16 entries.** A table in `safe_builtins.zt` gives the signature each outside caller assumes. An entry is found
  by its position in a list of the program or of the build, never by a function's name:
  - `main`, when the program has one: no parameter (its result is not read). Each member of `tests`: no parameter, one
    `Unit` result.
  - `hooks[k]`: the operand types and the result type of the row of the builtin that `ir.tls_hooks()` pairs with index
    `k` (the template of that builtin calls the hook with the builtin's own operands and reads its result).
  - `web_entries[k]`: the row of index `k`, in the order of `ir.web_entry_names()`. Today: `(Int) -> Int`, `(Int, Int,
    Int, Int, Int, Float, Float) -> Int`, `() -> Int`, `(Int) -> Int`, `(Int, Int, Int, Int, Int) -> Int`.
  - `roots[i]`, a function of the runtime program: the row of index `i`, in the order of `stdlib.runtime_roots()`,
    transcribed from the call sites of that root in the two code generators and the assembly runtime they emit (a root
    is called by position, with typed arguments). A test keeps the table's names and order equal to that list.
  - `hosts[k].func`, a function of the engine's host program: the row of the import field `hosts[k].field`, the whole
    field text.

  An index of -1 in `hooks`, `web_entries`, `roots` or `called_from_outside` means "absent" and is skipped; any other
  index must be a function of the program. A member of `called_from_outside` that is the function of none of the
  entries above and the function operand of no builtin in the program is accepted and stays escaping (L7). Sound: an
  outside caller reaches a function only through an entry (typed by its row) or through a builtin's function operand
  (typed by V1.15, every such operand marked in §10), so such a member has no caller and no signature is assumed of
  it. Stage 5 measured the case (step 4): `expand_tasks` puts every side function of `share`, `inspect` and `change`
  into the list, and when a pass deletes the block with the `shared_*` site the member stays (45 of 1,000 fuzz
  programs, optimized only).
- **V1.17 `push_fields`.** `push_fields(xs, v0, .., vk)`: `inline(ty(xs))` with item struct `S`; the operands after
  `xs` are exactly the fields of `S` in order, that is, their count is the field count of `S` and `ty(vj)` is the type
  of field `j`; the result type is `ty(xs)`. (The template makes room for one item, `inline_words(S)` words, and
  stores one word per operand; a field of an inline struct is one word. One operand too many writes past that room,
  and on a list that is not inline the stores land on item 0.) A row of §10 cannot say this, so it is a rule.
- **V1.18 `reserve`.** `reserve(xs, extra)`: `ty(xs)` is a list type and `inline(ty(xs))` is false; `ty(extra) ==
  Int`; the result type is `ty(xs)`. (`inline` is false for every type that is not a list, and the routine reads the
  length word of its operand, so the list type is a clause of its own. The template tells the runtime routine that an
  item is one word. For a shared or too small list the routine allocates and copies `len` words, so an inline list
  would come back with `len` items in an object of `len` words. The one emitter, `counted_push.zt`, skips inline
  lists.)

### 4.2 The operations

One row per variant of `Op` (41) and `Term` (5). "Rule-free" means V1 typing is the whole obligation: the template
touches no memory whose bounds depend on a value. Types are after erasure (`Bytes` is `Str`).

| Op | Operands and results (V1.4) | Further rules |
|---|---|---|
| `OInt`, `OFloat`, `OBool`, `OUnit` | no operands; one result `Int`, `Float`, `Bool`, `Unit` | rule-free |
| `OStr(text)` | one result `Str` | rule-free; known length = byte length of `text` (L1) |
| `OBytes(bytes)` | one result `Str`; every element in 0..255 (both targets since wasm `Bytes`, d02ef5dc: `bytes_const` lays out the length word and the bytes) | rule-free; known length (L1) |
| `OUndef` | one result of any type; a struct or tuple has at most `w - 1` fields and every variant of an enum at most `w - 2` payload fields, where `w`, the size of `rt.undef` in words in both generators, is `max(16, 1 + n)` and `n` the widest width an `OUndef` makes in either program (`ir.widest_undef`; F7, fixed at stage 5). The width of a struct or tuple is its field count, of an enum 1 plus the payload count of its widest variant: field `i` of a product is word `1 + i` (`product_field`) and payload field `i` of any variant is word `2 + i` (`variant_field`, after the reference count and the tag), so the last word a field read of the value can name is word `n`, inside the `1 + n` words. The enum bound takes the widest variant, not variant 0 whose tag the zero object carries, so it does not lean on the tag facts of §5 (merge review 2026-12-17: the enum case was unbounded, with no emitter that reads such a field). The checker computes `n` with the generators' helper, so what the rule rests on is that helper (§13 item 5); the test of one `OUndef` against `n` counts the fields itself | rule-free: a heap field read from it is null, and what a null word does is a template fact per target (§13 item 1, F9) |
| `OArith{op, lhs, rhs}` | `Int, Int -> Int` with `op` in Add, Sub, Mul, Div, Rem; `Float, Float -> Float` with `op` in Add, Sub, Mul, Div; `Float2, Float2 -> Float2` same ops; `Float2, Float -> Float2` with Mul | V7 when `Int`; any other `op` is rejected (native would emit a remainder) |
| `ONeg{value}` | `Int -> Int` or `Float -> Float` | V7 when `Int` |
| `ONot(v)` | `Bool -> Bool` | rule-free |
| `OCompare{op, lhs, rhs}` | `op` one of the six comparisons; `ty(lhs) == ty(rhs)`, one of `Int`, `Bool`, `Unit`, `Float`, `Str`; result `Bool` | rule-free; source of order facts (§6.1) and tag facts (§5) |
| `OConcat{lhs, rhs}` | `Str, Str -> Str`, or `List[T], List[T] -> List[T]` with equal types | rule-free: the templates test uniqueness and capacity unconditionally |
| `OMake{adt, variant, fields}` | struct: `fields.len()` equals the field count, `variant == 0`; enum: `variant` inside the enum, `fields.len()` equals that variant's payload count; `fits(ty(fields[i]), field type i)`; result `TyAdt(adt, args)` | seeds a tag fact (§5); no field is a view |
| `OTuple(items)` | result `TyTuple(ts)` with `ts.len() == items.len()` and `ty(items[i]) == ts[i]` | rule-free |
| `OList(items)` | result `TyList(T)`; `fits(ty(item), T)` for each | known length (L1); items of an inline list are structs or views of type `T` |
| `OConstList{element, words}` | `element` in `Int`, `Float`, `Bool`; `words` not empty; result `TyList(element)` | known length (L1) |
| `OField{base, index}` | `ty(base)` a struct or tuple (a view included); `index` inside its fields; result the field type; or result `Float2` when fields `index` and `index + 1` exist and are both `Float` | rule-free |
| `OSetField{base, index, value}` | as `OField` for base and index; `fits(ty(value), field type)`, or `ty(value) == Float2` under the same pair condition; base is not a view; result `ty(base)` | in-place write: V6 |
| `OTag(v)` | `ty(v)` an enum ADT; result `Int` | rule-free; source of tag facts |
| `OVariantField{base, variant, index}` | `ty(base)` an enum; `variant` inside it; `index` inside that variant's payload; result the payload type | **V2** |
| `OIndex{base, index}` | `ty(base) == TyList(T)`, `ty(index) == Int`; result `T` (a view when inline) | **V3** access of width 1 |
| `OSetIndex{base, index, value}` | as `OIndex`; `fits(ty(value), T)`; result `ty(base)` | **V3** access of width 1; V4 when the base is open; in-place write: V6 |
| `OCall` | V1.10 | cross-function length claims (L7, L8); a view argument only at a `view_params` position (V1.9) |
| `OClosure`, `OCallClosure` | V1.11 | makes its target an escaping function (L7); the non-capture inline-struct parameters of a target that has borrowed parameters are views (V1.9) |
| `OBuiltin` | V1.13 | per row of §10; function operands V1.15; `push_fields` V1.17; `reserve` V1.18; a `returns: never` row ends the live part of the block (V1.7) |
| `OShow{value, limit}` | `ty(value)` in `Int`, `Float`, `Str`, `Bool`, `Unit`; result `Str` | rule-free (`limit` is an immediate) |
| `ODup(v)`, `ODrop(v)` | `heap(ty(v))`; `v` is not a view (a `view_params` parameter included); no result | counts: V5 |
| `ODropKeeping{value, kept, released}` | `ty(value)` a struct, tuple or enum; no result; each `released` entry names a heap field: for a struct or tuple `offset == 8 + 8 * index` and `ty` is that field's type; for an enum the tag set of `value` at this point (§5) is one variant `k` (V2.2), `offset == 16 + 8 * index` and `ty` is field `index` of `k` | that `kept` and `released` together cover the heap fields: V5 |
| `OTake{value, base, index}` | no result; `def(value)` is an `OIndex` with the same `base` and `index` ids | **V3.T**: no annotation; in bounds because that `OIndex` was |
| `OTakeField{value, base, index}` | no result; `def(value)` is an `OField` with the same `base` and `index`; the field type is heap | rule-free beyond that |
| `OInlined(site)` | no operands, no result | rule-free (depth guard, §13) |
| `OPack(a, b)` | `Float, Float -> Float2`; native optimized only | rule-free |
| `OLane{value, lane}` | `Float2 -> Float`, `lane` 0 or 1 | rule-free |
| `OPairSum(v)` | `Float2 -> Float` | rule-free |
| `OSelect{cond, then_value, else_value}` | `cond` `Bool`; both arms of the result type `T`, `T` not `Float2`; neither arm a view | rule-free; interval hull (§8.2), tag union (§5) |
| `OAddOverflows{lhs, rhs}` | `Int, Int -> Bool` | rule-free |
| `OCopyItem(v)` | `ty(v)` a struct with `inline_words > 0`; result the same type (an owned object, not a view) | rule-free |
| `OSetItemFields{base, index, fields, values}` | `inline(ty(base))` with item struct `S`; `ty(index) == Int`; `fields.len() == values.len()`; each `fields[j]` inside `S`; `ty(values[j])` the field type, or `Float2` when `fields[j]` and `fields[j] + 1` are both `Float` fields of `S`; result `ty(base)` | **V3** access of width 1; in-place write: V6 |
| `OParallel` | V1.12; rejected on wasm and in the runtime program | unit discipline: V8 |
| `TJump`, `TBranch` | V1.5 | order facts and tag facts on edges |
| `TReturn` | V1.6 | result length claims (L8) |
| `TAbort{message}` | `ty(message) == Str` | rule-free |
| `TUnreachable` | none | rule-free: the template is a trap |

## 5. V2: variants

The checker computes tag facts itself; there is no witness. Lowering and six passes establish the tests and no
analysis holds them as data, and the domain is finite.

**State.** At each live point, for each enum-typed value `x`: a set `P(x)` of variants `x` may have, and a set of
pairs `x ~ y` of values known to have the same tag, and a set of tag words `x ≈ t`: the tag of `x` equals the `Int`
value `t`. A value has all variants at its definition unless T1 or T2
applies; this covers the parameters of block 0, the results of calls and loads, and every other instruction. Only
parameters of other blocks (T4) and edges (T3) make a set smaller than that. "All variants" of a closed enum (below)
are the variants the program makes. At a definition of `x` the facts about `x` and the pairs and tag words that name it
(on either side) are dropped first: in a loop the same id names a new value on each trip.

**Transfer.**

- T1. `x = OMake{variant: k}`: `P(x) = {k}`.
- T2. `x = OSelect{.., a, b}`: `P(x) = P(a) ∪ P(b)`.
- T3. On an edge of `TBranch{cond}`, looking through any number of `ONot` (each swaps the edges), when `cond` is
  `OCompare{op, l, r}`:
  - one side is `OTag(x)` and the other an `OInt c`: `P(x)` is intersected with the variants `v` for which
    `v op c` (or `c op v`, by side) has the truth value of the edge;
  - both sides are tags, `OTag(x)` and `OTag(y)`, and `op` is `==` on the true edge or `!=` on the false edge:
    `x ~ y` is added and both sets become `P(x) ∩ P(y)`;
  - one side is `OTag(x)` and the other a value `t` that is neither an `OTag` nor an `OInt`, and `op` is `==` on the
    true edge or `!=` on the false edge: `x ≈ t` is added (a tag that pass 13 split out of a call's result reaches
    the comparison as such a `t`);
  - one side is an `OInt c` and the other a value `t` that is not an `OTag`: for each `x ≈ t`, `P(x)` is intersected
    as in the first bullet, with `t` in the place of `OTag(x)`.
  Every refinement of `P(x)` on an edge is applied to each `y` with `x ~ y`.
- T4. A parameter `p` of a block other than block 0: `P(p)` is the union over incoming feasible edges of `P(arg)`
  after that edge's refinement. `p ~ q` holds when on every incoming feasible edge the two arguments are the same
  value or are related. A value that is not a parameter keeps the union of its sets over incoming feasible edges; a
  pair or a tag word survives when it holds on all of them and names no parameter of the block.
- T5. An edge on which some set becomes empty is infeasible and contributes nothing.
- T6. On an edge of `TBranch{cond}`, seen through `ONot` as in T3, when `cond` is `OCompare{op, l, r}` with both
  sides `OInt`: the edge whose truth value is not that of the comparison is infeasible.

**Closed enums** (the web fold of §15, measured in stage 5 step 5). The checker computes, on the final user IR, the
enums a value can reach without an `OMake`. An enum is open when its type, or a type whose declared fields reach it,
is: the part of a builtin site's operand or result that its matched row names by a concrete ADT pattern (a `T` of the
row is not opened: a builtin is parametric, so a `T` it returns or passes to a closure came from the program); any
operand or result of a builtin site that matches no row, and of a builtin closure; a parameter of an entry (§6.4 L7's
`main`, `tests`, `hooks`, `web_entries`, `called_from_outside`) or of a host function; the type of an `OUndef` (the
zero object is no made value); the element of an `OConstList`. In the runtime program every enum is open. For a
closed enum, the set at a definition is the variants some `OMake` or `TargetVariant` closure of the program builds,
at a live point or a dead one. Soundness: a value of a closed enum exists only after one of those instructions ran,
and its tag word is written once (Lemma S).

The fixpoint starts with block 0 entered (its parameters hold all variants, no pair) and no edge feasible, and
iterates in reverse postorder until nothing grows. Only live edges (V1.7) can become feasible. Sets only grow and
pairs only shrink, so it ends.

**V2.1.** `OVariantField{base, variant: k}` is accepted when `P(base) ⊆ {k}` at its point. An empty set (a block no
feasible edge reaches) is accepted. A single-variant enum is accepted by the same rule.

**V2.2.** `ODropKeeping` on an enum needs `P(value)` to be one variant (§4.2), or empty (the point is not
reached; any `released` list is accepted).

Soundness: Lemma S for `t = OTag(x)` and for the comparison; a variant object's tag word is written once, by `OMake`.
A tag word `x ≈ t` holds from the edge that added it on: the tag of `x` does not change (Lemma S), and `t`, an SSA
value, does not change either; the fact is dropped at a redefinition of `x` or of `t` (a loop) and kept at a join only
when every incoming feasible edge carries it, with the parameters of the block, which name new values there, left out.
A later test of `t` against `c` is then a test of the tag of `x`. T6: two constants compare the same way every time,
so the other edge is never taken. The forms this accepts on today's IR (§15): the direct test, the else chain of a
match, the binary `<` tree of pass 17 and its shared default leaf, a value tested through a block parameter,
structural equality that compares two tags, a value made on every incoming edge, blocks behind contradicting tests, a
tag equal to an `Int` word that is then tested against a constant (inlined `equal` of two `Option`s, one a call result
pass 13 split), and a branch on a comparison of two constants (`thread_known_variants` replaced the tag of a known
`make` by its constant and no pass folded the comparison).

## 6. Facts

Four kinds of claimed fact back V3, V4 and V7. Each is a table of §3.1, written by `decide_checks`, and each entry
is accepted only if a rule here derives it. The checker does not search for a fixpoint: it tests that the claims are
inductive, one pass over the instructions and the edges.

A **point** is (block, position). **Facts(point)** is the set of order facts derivable there by §6.1. Claims are
tested at live points and over live edges only (V1.7); a claim about a block that is not live is accepted.

A function is **reached** when it is escaping (L7) or an `OCall` in a reached function names it, at a live point or a
dead one; in the runtime program every function is reached. Every claim of a function that is not reached is
accepted, and its `OCall`s do not count for L7. Sound: code runs only inside a function that an outside caller entered
through an escaping function or that a running function called, and an `OCall` is the only way one user function calls
another by name (closures, units and named function operands make their targets escaping); so a function that is not
reached never runs, and a claim about it, or a call made from it, describes no execution. Measured in stage 5 step 6:
`lengths.solve` meets over every `OCall`, and an argument whose length is never set meets as the identity, so a
function with no caller passes unclaimed lists to callees that are claimed a length (46 L5 and L7 rejections over the
report builds, all in functions no call reaches: copies left after inlining and units whose `parallel` site was
dropped); a witness that L7 accepts as written would drop the claims in the reached callees and change binaries.

### 6.1 Orders

`orders[b]` claims facts `low < high` or `low <= high` between `Int` values, holding at every entry to `b`.

- O1 (scope). A claim at `b` names only parameters of `b` and values defined in strict dominators of `b`.
  `orders[0]` is empty.
- O2 (edges). For every edge `s -> b`, each claim, after replacing each parameter of `b` by the edge's argument,
  is in the closure (O6) of Facts(end of `s`) together with the edge fact (O3) when the edge belongs to a `TBranch`
  whose two edges differ in target or arguments.
- O3 (edge fact). `cond` is `OCompare{op, a, b}` on `Int` operands, seen through `ONot` as in T3. True edge of
  `<`: `a < b`; of `<=`: `a <= b`; of `>`: `b < a`; of `>=`: `b <= a`; of `==`: `a <= b` and `b <= a`. The false
  edge gives the negation: of `<`: `b <= a`; of `<=`: `b < a`; of `>`: `a <= b`; of `>=`: `a < b`; of `!=`: both
  `a <= b` and `b <= a`.
- O4 (steps). `r = OArith{Add, x, c}` or `OArith{Add, c, x}` with `c` an `OInt` constant `k`: `x < r` when
  `k > 0`, `r < x` when `k < 0`. `r = OArith{Sub, x, c}`: `r < x` when `k > 0`, `x < r` when `k < 0`. The fact
  holds from the instruction on (the result is exact: Lemma A or V7).
- O5 (min, max). `m = OBuiltin min(a, b)` on `Int`: `m <= a` and `m <= b`. `m = max(a, b)`: `a <= m`, `b <= m`.
  Available wherever `m` is.
- O6 (closure). Transitivity; a chain is strict when one link is.

Facts(point) is the closure of the accepted claims of the block, O4 for the instructions before the point, and O5
for every value available at the point. How the closure is computed is the builder's choice (a reachability search
per query is enough); a weaker search only rejects more.

### 6.2 Intervals

`ranges[v] = [lo, hi]` claims that an `Int` value `v` is in that interval whenever it is defined. The **refined**
interval of `v` at a point is `ranges[v]` cut by every fact of Facts(point) that bounds `v`: `v < l` gives
`hi <= ranges[l].hi - 1`, `v <= l` gives `hi <= ranges[l].hi`, `l < v` gives `lo >= ranges[l].lo + 1`, `l <= v`
gives `lo >= ranges[l].lo`. Only the claimed interval of `l` is used, not its refinement. `v < l` with
`ranges[l].hi == INT_MIN`, and `l < v` with `ranges[l].lo == INT_MAX`, give the empty interval (the bound is not
computed). An empty refined interval means the point is not reached; every claim there is accepted.

- I1 (parameters). A parameter of block 0 has the full interval.
- I2 (instructions). `ranges[r]` contains the transfer (§8.2) of the operation applied to the refined intervals of
  its operands at the instruction.
- I3 (block parameters). `ranges[p]` contains, for every incoming edge, the refined interval of the argument at
  the end of the source block, with the edge fact added.
- I4 (results of calls, loads and unlisted operations). Full interval.

### 6.3 Roots

`roots[v] = r` claims `len(v) == len(r)` wherever both are available. Lists and texts only.

- R1. `def(r)` dominates `def(v)`, and `ty(r) == ty(v)`.
- R2. `v` is the result of `OSetIndex` or `OSetItemFields` on base `u`: `roots[v] == roots[u]` (taking
  `roots[u] = u` when not claimed).
- R3. `v` is a block parameter: on every incoming edge the argument `a` has `roots[a] == r` or `a == r`, and
  `def(r)` strictly dominates the block.
- R4. Otherwise `roots[v] == v`.

`same_length(x, y)` holds when `roots[x] == roots[y]`.

### 6.4 Known lengths

`lengths[v] = n` (`n >= 0`) claims that the list or text `v` has length `n`.

- L1. `OList(items)`: `items.len()`. `OConstList`: `words.len()`. `OStr(text)`: its byte length. `OBytes`: its
  element count.
- L2. `new_list(c)`, `unfilled_list(c)`, `zeroed_str(c)` with `def(c)` an `OInt n`, `n >= 0`.
- L3. `OSetIndex`, `OSetItemFields` on base `u`: `lengths[u]`.
- L4. `push(u, x)`, `push_fields(u, ..)`: `lengths[u] + 1`.
- L5. A block parameter that is not a parameter of block 0: every incoming argument has the same claimed length.
- L6. A result `j` of `OCall` to `f`: `f.witness.result_lengths[j]`.
- L7. A parameter `i` of block 0 of `f`: `f` is not *escaping*, and every `OCall` to `f` in the program passes an
  argument whose claimed length is `n` at position `i`. Escaping functions are: `main`, `tests`, `hooks`,
  `called_from_outside`, `web_entries`; every `OClosure` target; every `OParallel` unit; every function named by a
  constant function-id operand of a builtin, at a live point or a dead one (the table marks these operands; today
  the `shared_*` side functions). In the runtime program every function is escaping.
- L8. `result_lengths[j] = n` of `f`: every `TReturn(values)` of `f` has `lengths[values[j]] == n`.
- L9. Anything else: no claim.

A text length claimed by L1 or L2 stays usable after a `shorten` (Lemma L).

### 6.5 Measures

`measures(n, L)` ("the `Int` value `n` is a length of `L`") holds when:

- M1. `def(n)` is `OBuiltin len(L)` and `L` is a list, or `OBuiltin byte_len(L)` and `L` is a `Str`;
- M2. `def(L)` is `new_list(n)`, `unfilled_list(n)` or `zeroed_str(n)`. (These three abort unless `0 <= n` and
  return an object of length `n`: a template fact, §13.)

## 7. V3: accesses

An **access** is (object `L`, start `a`, width `w`), in units of `L`'s length: items for a list, bytes for a text.
It is in bounds when `0 <= a` and `a + w <= len(L)`.

| Instruction | `L` | `a` | `w` |
|---|---|---|---|
| `OIndex`, `OSetIndex`, `OSetItemFields` | `base` | `index` | 1 |
| `poke(xs, i, v)` | `args[0]` | `args[1]` | 1 |
| `byte_at`, `checked_byte_at`, `bytes_at` | `args[0]` | `args[1]` | 1 |
| `put_le64`, `put_be64` | `args[0]` | `args[1]` | 8 |
| `put_le16` | `args[0]` | `args[1]` | 2 |

Two helpers. `offsets(v)` is a set of pairs (base value, constant), each a true equation `v = base + constant` in
exact integers:

- `(v, 0)` is a member;
- if `def(v)` is `OArith{Add, x, c}` or `OArith{Add, c, x}` with `def(c)` an `OInt k`, every `(b, o)` of
  `offsets(x)` gives `(b, o + k)`;
- if `def(v)` is `OArith{Sub, x, c}` with `def(c)` an `OInt k` and `k != INT_MIN`, every `(b, o)` of `offsets(x)`
  gives `(b, o - k)`. A constant on the left of `Sub` gives nothing.

A member whose constant would leave the `Int` range is left out. (The `OArith` result is exact, by Lemma A or V7,
and Lemma S carries the equation to every point where `v` is available.) A rule that names `offsets` holds when
some member satisfies it. `nonneg(a)` holds at a point when the refined interval of `a` there has `lo >= 0`.

What an accepted access **establishes**, for `CheckCovered` to use: the span (`e`, `w`) on `L` is in bounds, so `0 <=
e`, where `e` is `later` for `CheckTestedAs` and `a` otherwise; and its own start `a` is not negative.

- **V3.K** `CheckKept`. Always accepted. The template tests `a <u len(L)` (width 1) or the two-compare span test.
- **V3.N** `CheckKnown`. `lengths[L] = n` is an accepted claim and the refined interval of `a` at the access is
  inside `[0, n - w]`.
- **V3.B** `CheckBelow{limit, of}`. All of: `nonneg(a)`; for some `(sb, s)` in `offsets(a)` and some `(lv, c)` in
  `offsets(limit)`, the fact `sb < limit` is in Facts(point) and `c + s + (w - 1) <= 0`, computed without overflow;
  `measures(lv, of)`; `same_length(of, L)`. (Then `a = sb + s < limit + s = lv + c + s`, so `a + w <= lv`. The
  member `(a, 0)` is the plain case `a < limit`.)
- **V3.C** `CheckCovered{by}`. `def(by)` is an accepted access on `L'` with `same_length(L', L)`, of the same unit
  kind, that established (`e`, `w'`). The upper side holds by one of: `(t, o)` in `offsets(a)` and `(t, o')` in
  `offsets(e)` with the same `t` and `o + w <= o' + w'` (the same value with `w <= w'` is the case `o = o' = 0`); the
  fact `a < e` is in Facts(point) and `w <= w'`. The lower side holds by one of: `nonneg(a)`; `(t, o)` in `offsets(a)`
  and `(t, o'')` in `offsets(s)` with `o'' <= o`, where `s` is `e` or the own start of `def(by)` (both were
  established not negative, so `a >= s >= 0`).
- **V3.O** `CheckTestedAs{later}`. The template tests the access (`L`, `later`, `w`) at this instruction, so `later`
  is available here (V1.3). Accepted when both hold: `nonneg(a)`; and `a <= later`, either by a fact of Facts(point)
  or by `(t, o)` in `offsets(a)` and `(t, o')` in `offsets(later)` with `o <= o'`. Which abort message is shown when
  the test fails, and that only instructions that cannot abort sit between the two accesses, is a question of results,
  not of memory: golden covers it (§13).
- **V3.T** `OTake`. No annotation: §4.2 requires `def(value)` to be the `OIndex` of the same `base` and `index`.
  Lemma S makes the stored slot the one that `OIndex` reached.
- **V3.H** the four-operand `bytes_at(b, i, length, data)`: `def(length)` is `byte_len(b)` and `def(data)` is
  `byte_data(b)`, both of the same value id `b` as `args[0]`. The access is then (`b`, `i`, 1) with the forms
  above; kept, the template tests `i <u length`. The result of `byte_data` is used nowhere else. (Whether the loop
  may write the text between setup and read is a question of results: Lemma L keeps the read inside the object.)
- **V3.W** wasm. The builtin rows other than `ascii_char` carry `CheckKept` only (V1.14); the list rows and V7 are as
  on native.

Kinds of today's analysis and the form that carries each: the same root and index earlier in the block, the later
half of an ordered pair, an implied smaller index, a read forwarded from a store: `CheckCovered`. A constant index,
an index range or a constant branch limit against a known length: `CheckKnown`. A chain to a length, with or without
a constant offset or a `min`: `CheckBelow`. An ordered pair or an ordered run of spans: `CheckTestedAs` on the
first, `CheckCovered` on the rest.

## 8. V7: arithmetic

### 8.1 The claim

`CheckFree` on `OArith` or `ONeg` over `Int` claims the template's tests can go. With `A`, `B` the refined intervals
of the operands at the instruction, in exact integers:

- `Add`, `Sub`, `Mul`: the exact result interval is inside `[INT_MIN, INT_MAX]`.
- `Div`: `0` is not in `B`, and not both `INT_MIN` in `A` and `-1` in `B`.
- `Rem`: `0` is not in `B`. (`INT_MIN % -1` is 0 on both native targets and on wasm.)
- `ONeg`: `INT_MIN` is not in `A`.

A division or remainder by a constant of 2 or more, which the template never tests, is written `CheckFree` by
`decide_checks` and passes this rule like any other.

### 8.2 Transfer functions

Written over a width `W` (`INT_MIN = -2^(W-1)`, `INT_MAX = 2^(W-1) - 1`) and a length ceiling `LEN_HI` (`2^48 - 1`
at `W = 64`). `hull` is the smallest interval holding the listed numbers. The rows are those of `bounds.zt`
(`evaluate`), restated; a claim tighter than a row is rejected by I2, so a weaker row would reject true claims.

Two regimes for a result that leaves the `Int` range. For `OArith` and `ONeg` the exact result interval is cut to
`[INT_MIN, INT_MAX]`: a kept one aborts on overflow and on a zero divisor (Lemma A), and `CheckFree` is accepted
only when the exact interval is inside the range (§8.1), so a completed instruction has an exact result. When the
cut interval is empty the instruction never completes and every claim about its result is accepted. For the
`wrapping_*` and shift builtins nothing aborts: the row applies only under its side condition and the result is the
full interval otherwise. A shift amount `n` is the one value of the refined interval of the amount operand (an
amount whose interval is not one value gives the full interval). `B'` is `B` with 0 removed when 0 is one of its
ends (`[0, 5]` becomes `[1, 5]`, `[0, 0]` becomes empty, `[-3, 5]` stays).

| Operation | Result interval |
|---|---|
| `OInt n` | `[n, n]` |
| `Add` | `[A.lo + B.lo, A.hi + B.hi]`, cut |
| `Sub` | `[A.lo - B.hi, A.hi - B.lo]`, cut |
| `Mul` | hull of the four corner products, cut |
| `Div` | `B'` empty: never completes. `B'` still holds 0: full when `A.lo == INT_MIN`, else `[-M, M]` with `M = max(abs(A.lo), abs(A.hi))`. Otherwise the hull of the four corner quotients of `A` and `B'`, each truncated toward zero, cut |
| `Rem` | `B'` empty: never completes. Otherwise, with `m = INT_MAX` when `B'.lo == INT_MIN` and `m = max(abs(B'.lo), abs(B'.hi)) - 1` when not: `[max(min(A.lo, 0), -m), min(max(A.hi, 0), m)]` |
| `ONeg` | `[-A.hi, -A.lo]`, cut |
| `OSelect` | hull of both arms |
| `min(a, b)`, `max(a, b)` | `[min(A.lo, B.lo), min(A.hi, B.hi)]`, `[max(A.lo, B.lo), max(A.hi, B.hi)]` |
| `band(a, b)` | `[0, A.hi]` if `A.lo >= 0`; `[0, B.hi]` if `B.lo >= 0`; `[0, min(A.hi, B.hi)]` if both |
| `bor`, `bxor`, both `lo >= 0` | `[0, mask(max(A.hi, B.hi))]`, `mask(x)` the smallest `2^k - 1 >= x` |
| `wrapping_add`, `wrapping_mul`, both `lo >= 0`, exact result `<= INT_MAX` | as `Add`, `Mul` |
| `shl(a, n)`, `0 <= n <= W - 2`, `A.lo >= 0`, `A.hi * 2^n <= INT_MAX` | `[A.lo * 2^n, A.hi * 2^n]` |
| `shr(a, n)`, `0 <= n <= W - 1` | `[A.lo >> n, A.hi >> n]` (arithmetic) |
| `ushr(a, n)`, `1 <= n <= W - 1` | `[A.lo >> n, A.hi >> n]` if `A.lo >= 0`, else `[0, INT_MAX >> (n - 1)]` |
| a builtin whose row gives a result range | that range (§10: `len`, `byte_len`, `region_start` and `region_end` give `[0, LEN_HI]`; byte reads `[0, 255]`; and so on) |
| `OParallel` | `[0, A0.hi]` when `A0.lo >= 0`, `A0` the refined interval of `args[0]`; full otherwise (F8) |
| anything else | full |

Any case not listed, or whose side condition fails, is the full interval. Comparisons have no transfer; they act
through O3. There is no unsigned comparison in the IR. The checked writes of stage 3 part 3 (`put_range` with its
four unsigned tests, the span test of `put_*`) are inside templates and runtime routines; the rules see them only as
"kept" (Lemma A), so no unsigned rule is needed.

### 8.3 The 5-bit check

A test in `safe_ir.zt` instantiates §8.1 and §8.2 at `W = 5` (`LEN_HI = 7`) and checks, against brute force over
all values, for every operation and every pair of non-empty intervals (for shifts, every amount):

- every concrete machine result of operands in `A`, `B` is inside the transfer's interval;
- when §8.1 accepts, no pair of operands in `A`, `B` overflows or divides by zero;
- the refinement of §6.2 never removes a value that satisfies the fact;
- O3 and O4: each fact holds for every pair of concrete values on that edge or after that step.

The machine operations of the model are two's-complement at width `W`. `OArith` and `ONeg` in the model abort on
overflow (`INT_MIN / -1` and `-INT_MIN` included) and on a zero divisor, and division truncates toward zero; the
first bullet ranges over the operand pairs that complete, the second over all pairs. `wrapping_add`,
`wrapping_sub`, `wrapping_mul` wrap; shifts are masked as the templates do. If the
test takes over a minute on the verify host the builder tabulates each operation once (32 x 32) and checks intervals
against range minima and maxima of the table; the property checked stays the same.

### 8.4 Value ranges that are not memory

`bytes_set` (value in 0..255), `bytes_from_list` (every item of the `OList` or `OConstList` operand in 0..255) and
the `int_bytes` family (value inside the signed or unsigned range of the width) drop a value test on `CheckFree`.
The rule is the refined interval of the named operand inside the row's range. A wrong claim damages a value, not
memory; the rule exists so that the code generator omits no test on anything but an accepted entry.

`ascii_char` drops its test on `CheckFree` when the refined interval of its operand is inside 0..127. On wasm the test
guards a table read, so there the entry is a claim about memory, and the same rule covers it.

## 9. V4: fills

Two shapes leave slots or capacity that only a pass argument covers today.

### 9.1 Open lists (`unfilled_list`)

`unfilled_list(n)` returns a list of length `n` whose slots were not written. The fill state belongs to the SSA
value, not to a block: a value that is open is open at every point where it is available.

- **V4.1.** The result type of `unfilled_list` is `List[Int]`, `List[Float]` or `List[Bool]` (what the one emitter,
  `fills_by_index`, accepts). The template allocates one word per item, so an inline item type would overrun the
  object; and with these types an unwritten slot can be read as stale bits but never followed as a pointer. The
  rules below forbid the read.
- **V4.2 (state).** An *open* value has a count, an `Int` value `n`, and a done amount `(d, c)` read as `d + c`, with
  `d` an `Int` value or none and `c` a constant. It claims that the list has length `n` and that slots `[0, d + c)`
  are written. Exactly these values are open:
  - `u = unfilled_list(n)`: count `n`, done `(none, 0)`;
  - `u' = OSetIndex{base: u, index: i}` or `OSetItemFields` on an open `u` with done `(d, c)`: the count of `u`, and
    done `(d, c + 1)` when `offsets(i)` has `(d, c)`, or when `d` is none and `def(i)` is `OInt c`; done `(d, c)`
    otherwise. A store that advances no reading of `u` this way gives `u'` one more reading, `(i, 1)`, when `i <= d +
    c` holds at the store for a reading `(d, c)` of `u`, by a test of V4.5 with `i` for `n` or by the third test of
    V4.3 with `i` for `e`, the refined interval of `s` taken at the store (the unrolled packed filter, end of this
    section). The store's own access check (V3, or kept) gives `0 <= i < len(u)` at every point after it (Lemma A),
    so a wrapped `i` never gets past the store; the slots `[0, i)` lie in `[0, d + c)`, and the store writes slot `i`.
    (A store that advances a reading gets no such reading: the unrolled map would carry one reading per store.);
  - a parameter `p` of a block `b` other than block 0 with a `Fill{list: p, count, done}` in `opens[b]` accepted by
    V4.3: count `count`, done `(done, 0)`, or `(none, done)` when `done_is_constant`. `count`, and `done` when it is a
    value, are parameters of `b` or are defined in strict dominators of `b`;
  - `g = region_gather(u, from, to, n)` on an open `u`, accepted by V4.11: the count of `u`, done as V4.11 gives it.

  A value can have several done *readings*: the one of its bullet, and those V4.10 and V4.11 add at the points they
  name. A rule that speaks of the done amount `(d, c)` of a value (V4.3, V4.5, V4.11, the `take` of V4.4) holds when
  one reading satisfies it, and a store (second bullet) gives `u'` one reading for each reading `u` has at the store,
  and the one more reading that bullet names.

  (Lemma S carries the state: `n`, `d` and the store that advanced `c` all dominate every use of the value.) A lower
  done amount than the true one is a sound claim: fewer slots are said to be written.
- **V4.3 (edges).** For each `Fill{list: p, count, done}` of `opens[b]` and each incoming edge, with the *image* of
  a value being the edge's argument when the value is a parameter of `b` and the value itself otherwise: the
  argument for `p` is open; its count is the image of `count` (the same value id); and the image `e` of `done` is
  at most the argument's done amount `(d, c)`, by one of:
  - `offsets(e)` has `(d, c')` with `c' <= c`;
  - `d` is none and `e` is a constant `k <= c`, a constant being the number of a `done_is_constant` claim or a
    value whose `def` is `OInt k`;
  - `def(e)` is `wrapping_add(x, s)` or `OArith{Add, x, s}`, in either operand order, `offsets(x)` has `(d, c')`
    with `c' <= c - 1`, and the refined interval of `s` at the end of the source block is inside `[0, 1]`. (The
    packed filter: the next count is the count plus 0 or 1. If the wrapping add wraps, `e` is `INT_MIN`, still a
    lower claim.)
- **V4.4 (uses).** At a point where it is not closed (V4.5), an open value may be: the base of `OSetIndex` or
  `OSetItemFields`; the operand of `len`; the argument of an edge for a parameter that has a `Fill` in the target's
  `opens`; the operand of `ODrop`; the first operand of `take(u, k)` when V4.5 proves `k <= d + c`; an argument of
  `OParallel` (V8, §13); the first operand of `region_gather` (V4.11). Any other use is rejected: `OIndex`, a call or
  closure argument, a returned value, `OSelect`, an item of `OList`, an edge argument for a parameter with no `Fill`,
  a `take` that V4.5 cannot prove, an operand of `region_filled` or `region_adopt` (their templates store the length
  word with no test, so the result would be an ordinary list with unwritten slots; the passes use the two only on
  `reserved_texts` lists), an operand of any other builtin.
- **V4.5 (closing).** An open value with count `n` and done `(d, c)` is *closed* at a point when `n <= d + c` holds
  there, by one of: `offsets(n)` has `(d, o)` with `o <= c`; `d` is none and `def(n)` is `OInt k` with `k <= c`;
  the fact `n <= d` or `n < d` is in Facts(point) and `c >= 0`; the high end of the refined interval of `n` is at
  most the low end of the refined interval of `d`, plus `c`, computed without overflow (when `d` is none: at most
  `c`). At the end of a block the
  edge fact (O3) of the edge taken counts as a fact. A closed value is an ordinary list at that point: every slot
  was written.
  The result of `take(u, k)` on an open `u` is an ordinary list when `k <= d + c` holds by the same tests with `k`
  in place of `n`, or by the third test of V4.3 with `k` for `e`, the refined interval of `s` taken at the `take`: it
  has at most `max(k, 0)` items, all written. (The `take` template clamps the count to `[0, len]` on every target,
  `csel` on arm64 and `select` on wasm, so a wrapped `k`, `INT_MIN`, takes none.)
- **V4.10 (parallel resume).** At a point dominated by `r = OParallel{unit, args}` where `args[1]` is an open `u`
  whose count is `args[0]` and `unit` has `args.len() + 1` parameters, `u` may also be read with done `(r, 0)`: the
  units wrote slots `[0, r)`. That they did is V8 (stage 6, §13 item 6); stage 5 accepts it by the shape. A unit with
  `args.len() + 2` parameters (the packed filter's) gives no such reading: its site returns the number of unit
  records, not a resume index, and each unit packs what it keeps at the low end of its own region, so the slots below
  that number are not all written. In the scan loop only V4.11 advances that list.
- **V4.11 (gather).** `g = region_gather(u, from, to, n)` on an open `u` with done `(d, c)` is accepted when `to <= d
  + c` holds by one of the first two tests of V4.3, with `to` as `e`. `g` is then open with the count of `u` and done
  `(d, c)`. At a point where a value `x` with `def(x)` = `wrapping_add(to, n)`, in either operand order, is available,
  `g` may also be read with done `(x, 0)`: the template moved `n` written items to the slots `[to, to + n)`, above the
  written prefix `[0, to)`. The template has no test of its own, so V8 owes (stage 6, §13 item 6): `0 <= n`, `0 <=
  from`, `0 <= to`, `from + n <= count`, `to + n <= count`, and slots `[from, from + n)` written. Under these the add
  does not wrap. Stage 5 accepts it by the shape. On a `u` that is not open the result is an ordinary list (remainder
  R1).

The six shapes of `pipelines.zt` under these rules: the filled map (`head(index, built)`, a store at `index`, the
latch passes `index + 1`, the exit edge of `index < count` closes); the packed filter (a store at the kept count `k`,
the latch passes `wrapping_add(k, select(keep, 1, 0))`, the exit block's list parameter carries a `Fill` whose done is
its kept-count parameter, then `take(built, k)`); the unrolled form (stores at constants `0 .. n - 1`, closed by the
constant count; pass 12 must leave it in this form, §15); the parallel map (the sequential loop starts at the
`OParallel` result, V4.10); the parallel packed filter (after the `OParallel`, a scan loop whose header carries
`Fill{list, count, done: kept}` and is entered with the constant 0; its body is `moved = region_gather(list, end,
kept, here)` and its latch passes `moved` with `wrapping_add(kept, here)`, V4.11; the scan's exit block and the packed
loop that follows carry the same `Fill` when they have the list as a parameter; a block that the definition of the
list dominates uses the value itself, V4.2); the unrolled packed filter (a filter over a list of constant length `n`
where the site has no parallel unit, as on wasm: a store at the constant 0, then stores at `k1 = wrapping_add(0,
s0)`, `k2 = wrapping_add(k1, s1)`, ..., each step a `select` of 1 and 0, then `take(u, kn)`; the store at `k1` gives
the reading `(k1, 1)` by the refined interval of `k1`, `[0, 1]`, against `(none, 1)`, each later store at `kj` the
reading `(kj, 1)` by the third test of V4.3 on the reading `(kj-1, 1)`, and the `take` passes by that test on
`(kn-1, 1)`, V4.2 and V4.5; §15).

### 9.2 Counted pushes (`push_at`)

`push_at(xs, at, item, limit)` stores at slot `at` and sets the length to `at + 1` when `at <u limit`, and is an
ordinary `push` otherwise. It does not test capacity or uniqueness. It is safe when `at == len(xs)` and
`limit <= capacity(xs)`.

- **V4.6 (room).** `rooms[v] = m` claims `capacity(v) >= m` (in items). Accepted when: `def(v)` is `reserve(_, _)` and
  `def(m)` is `list_capacity(v)` (`reserve`, on the lists V1.18 allows, returns an unshared heap list, a template fact
  of §13; `list_capacity` of a static list is not a capacity, F10); or `v` is an accepted `push_at(x, _, _, m)` with
  `rooms[x] == m`; or `v` is a block parameter, `def(m)` strictly dominates the block, and every incoming argument has
  room `m`. (On the fast path the object is the same. On the slow path `at >= limit` and the result has length `at + 1
  > limit`, and a length never exceeds its capacity.)
- **V4.7 (tally).** `tallies[v] = {base, shift}` claims `len(v) == base + shift` modulo `2^64`. Accepted when:
  - direct: `def(shift)` is `wrapping_sub(l, base)` with `def(l) = len(v)`;
  - `v` is an accepted `push_at(x, at, ..)`, `x` has the tally `{b, shift}`, and `offsets(base)` has `(b, 1)` or
    `def(base)` is `wrapping_add(b, 1)`;
  - `v` is a block parameter, `def(shift)` strictly dominates the block, and on every incoming edge the argument
    has the tally `{base', shift}`, where `base'` is the edge's argument for `base` when `base` is a parameter of
    the same block and `base` itself otherwise.
- **V4.8.** `push_at(xs, at, item, limit)` is accepted when `ty(xs)` is a list type and `inline(ty(xs))` is false (the
  template stores one word and counts capacity in words), `rooms[xs] == limit` (the same value id) and `xs` has an
  accepted tally `{b, s}` with `def(at) = wrapping_add(b, s)` in either operand order. (A length is below `2^48`, so
  equality modulo `2^64` is equality.) That `xs` is unique at the push is V6.
- **V4.9.** On wasm `push_at` is a plain push and needs none of this; `unfilled_list` obeys §9.1 on every target.

`reserved_texts(n)` returns an empty list with capacity; it is an ordinary list and needs no rule.

## 10. The builtin table

`OBuiltin` is one operation and about 450 names. The checker owns a table, `compiler/safe_builtins.zt` (data only),
with one row per name and arity that may occur in a final IR:

```
name, operand types, result type, targets (native, wasm), programs (user, runtime),
class (T, C, U), returns (yes, never), result range (optional), view operands (optional),
function-id operands (optional, each with the signature of V1.15), access (optional: object operand, start
operand, width)
```

Operand and result types are patterns over `Ty` with type variables (`List[T]`, `fn(A) -> R`), after `builtin_version`
renaming and `Bytes` erasure. A test keeps the table honest in both directions: every body-less declaration of
`lib/prelude.zt`, `lib/native.zt` and `lib/std/{io,fs,env,time,rand,net,task,process}.zt` has a row with the declared
signature, and every name either code generator dispatches on has a row. A new builtin without a row fails that test
and is rejected by V1.13. A name that is both declared and made by a pass at other types has the wider row:
`reserved_texts` is declared `-> List[Str]` and emitted with the pipeline's result type, so its row is `(Int) ->
List[T]`. The same file holds the entry table of V1.16.

Classes:

- **T (total).** No precondition on operand values, or the template tests it unconditionally. V1.13 typing is the
  whole rule, plus V1.15 for the rows with a function operand (`shared_enter`, `shared_discard`, `shared_sleep`; R5
  as built, and they keep it). As built 518 of the table's 578 rows (522 names); the first draft counted about 370
  names: transcribed from the declarations and from the pass-made names (`to_str`, `len`, `byte_len`,
  `find_byte`, `raw_byte_slice`, `bytes_set`, `bytes_slice`, `byte_char`, `chars_view`, `char_at`, `char_run`,
  `word_*`, `add_carry`, `carry_out`, `sub_borrow`, `borrow_out`, `funnel_shr`, `to_int_or`, `list_capacity`,
  `task_*`, `shared_*`, `show_text`, `truncate_text`, `join_wrapped`, the `*_text` renames, `hash`, `str_slot_order`,
  `int_slot_order`, `new_list`, `reserved_texts`). Neither review read these rows against their templates; §16 item 7
  ordered that before stage 5 trusts the class, and class-t-review.md did it: the rows it found not total are R5
  below, or stay T because the template now refuses what they do not test (`word_rotr`, `funnel_shr`: an amount
  that is not an `OInt` in 1..31 or 1..63 is an internal build error).
- **C (checked, removable).** The rows of §7: `byte_at`, `checked_byte_at`, `bytes_at` (two arities), `poke`,
  `put_le64`, `put_be64`, `put_le16`; and of §8.4. As built 17 rows: those, `ascii_char` (§3.1), `bytes_set`,
  `bytes_from_list`, and the one-operand encoders `le16`, `le32`, `le64`, `be16`, `be32`, `be64` (the two-operand
  reads of those names are class T).
- **U (unchecked).** A fact nobody tests. A class U name still has its row, and V1.13 types its operands and result
  first (except `push_fields`, whose row gives the result and whose operands V1.17 types); the rule named here comes
  on top. Each is either ruled here or listed as a remainder:

| Names | Stage 5 |
|---|---|
| `unfilled_list` | V4.1 to V4.5, V4.10, V4.11 |
| `push_at` | V4.6 to V4.8 |
| `push_fields` | V1.17 |
| `reserve` | V1.18; V4.6 leans on its result |
| `byte_data` | V3.H |
| `unit_store`, `unit_move`, `unit_record`, `region_start`, `region_end`, `region_total`, `region_low`, `region_high`, `region_gather`, `region_filled`, `region_adopt` | remainder R1: typed by V1.13, accepted in the user program on native only; their index and length facts are V8 (stage 6). The results of `region_filled` and `region_adopt`, and of `region_gather` on a list that is not open, are ordinary lists for stage 5; that their slots were written is V8. `region_gather` on an open list: V4.11; `region_filled` and `region_adopt` on an open list are rejected (V4.4) |
| `sys_fstat`, `sys_terminal`, `sys_recvfrom` | remainder R2: the buffer size is tested, its writability is not (the open point of stage 3 part 4, memory-safety §5.1.4); every other kernel and syscall-buffer row of the first draft (`hex_decode`, `base64_decode`, the hash blocks and finals, `gcm_kernel_*`, `equal_constant_time`, `sys_write` to `sys_spawn`, the path and fixed-record calls) is T since part 4 (class-t-review.md) |
| (none as built) | remainder R3: `arg_text`, `desktop_next`, `wasm_text`, `wasm_put`, `wasm_put_byte`, `wasm_trace` are T since F1 to F4 were fixed (§14); `desktop_replace` is R5 |
| wasm only: `char_at` (a static table read) | remainder R4; `ascii_char` is C since stage 4 (§3.1, §8.4) |
| `hex_encode`, `base64_encode`, `seek_char_from`, `desktop_replace`, `task_take`, `task_report` (native); the 14 `shared_*` protocol builtins (native, user program); `wasm_call`, `wasm_invoke`, `wasm_spawn_test` (the host program); `web_apply` (web) | remainder R5: typed by V1.13 (and V1.15 for `shared_enter`, `shared_discard`, `shared_sleep`), accepted by name only in the program and on the target its row gives, counted in every report. Each template is not total as built (F11, §14); each leaves R5 by a template fix of its own, in the order of memory-safety §5.3.2; the `shared_*` rows with stage 6 |

Nothing at the IR level says "only std may name this builtin": inlining moves std bodies into user functions. The
class of a row is therefore the rule; the frontend's import rule (`std.native` resolves for std bodies only) stays
what keeps user source from naming U rows (§13).

Result ranges (§8.2) are template facts: `len`, `byte_len`, `region_start`, `region_end` in `[0, LEN_HI]`; `byte_at`,
`checked_byte_at`, `bytes_at` in `[0, 255]`; `le16`, `be16` in `[0, 65535]`; `le32`, `be32`, `word_add`, `word_sub`,
`word_mul`, `word_rotr` in `[0, 2^32 - 1]`; `carry_out`, `borrow_out` in `[0, 1]`. (`add_carry` and `sub_borrow`
return the 64-bit sum or difference and have no range.) Each range row has a fixture that runs the builtin on
boundary operands and tests the result.

Builtins that do not return (`returns: never`, read by V1.7): `fail`, `unreachable`, `exit`, `session_exit`, `exec`.
They are declared generic in the result (`unreachable[T]`, `exit[T]`), and lowering gives the instruction the type its
call site was checked with. The row's result type is therefore any type: `Unit` in statement position, `Int` for the
`exit(2)` of `if c { 1 } else { exit(2) }`.

## 11. Strict mode, reports, degrading

`ZONTAN_SAFE_IR=strict` is set by verify, golden, the fuzzer and the benches. The first rejection fails the build
with exit code 1 and one line on stderr:

```
safe-ir: <user|runtime> f<index> <name> b<block> v<value> <rule>: <reason>
```

`<rule>` is an id of this note (`V1.10`, `V2.1`, `V3.B`, `O2`, `I2`, `L7`, `V4.8`, ...). `<value>` is the result id
of the instruction, or `-` for a terminator or a table claim. `<reason>` names the link that failed with value ids
(`fact v12 < v40 not derivable on edge b3 else`). With `ZONTAN_SAFE_IR=report` the build goes on and prints every
rejection, then a summary line `safe-ir: <n> rejected, <k> kept, <p> proven, remainder R1 <a> R2 <b> R3 <c> R4 <d>
R5 <e>; by name <name> <count>, ...` (the user and the runtime program summed; the names in order, one entry per name
with a remainder site); the remainder counts are the meter of what stage 6 and the remainder fixes still owe.

Without strict mode (user builds), per rejection:

| Rejected | What comes back |
|---|---|
| a table claim (`orders`, `ranges`, `roots`, `lengths`, `result_lengths`) | the claim is dropped; claims and checks that used it are tested again, until nothing changes (claims only shrink, so it ends). An `O1` or `O2` rejection names the claim's position in its block's list and drops that claim only; `O1` at block 0 drops the block's whole list. A dropped interval is the full range, a dropped root is the value itself, a dropped length or result length is none |
| `CheckFree` on arithmetic | `CheckKept`: the overflow and zero tests are emitted |
| `CheckKnown`, `CheckBelow`, `CheckCovered` | `CheckKept`: the length or span test is emitted |
| `CheckTestedAs` | `CheckKept` on this access; accesses `CheckCovered` by it are tested again |
| V4 (`opens`, `tallies`, `rooms`, a use of an open list), V1 (`view_params` included), V2, V3.H | no test exists to restore. The whole program is built again through the lowering passes only (the `--no-opt` pipeline; for the runtime program, `prepare_runtime` with an empty optimizing list), and checked again. One line is printed: `note: the optimizer's output failed the safety check (<rule> in <name>); built without optimization`. A rejection of that second build is an internal error naming the function and the rule. |

Every round of dropping checks both programs again from the start, and a round whose rejection lines equal the
previous round's (a drop that changed nothing) is treated as a rebuild, so a fault in the dropping cannot loop; the
note line and the constant-time stop then name the last rejection of that round, the one the drop left standing
(`safe_ir.rebuild_cause`; before the merge review of 2026-12-17 such a rebuild printed no note and the stop named no
rule). A
program built without optimization from the start (`--no-opt`) is degraded the same way; a V1, V2, V3.H or V4
rejection there is the internal error, since no build is left to fall back to. The rebuild of a web program starts
from the program before `fold_unmade_variant_tests`, as `--no-opt` does. `ZONTAN_SAFE_IR_REBUILD=all` (tests and
measurements only) makes the first check of every build ask for both rebuilds, prints no note, and so runs the
second build and its check in any mode; with `strict` its rejections fail the build as above. In report mode the
summary line is printed once per check, so a rebuilt build prints two.

**The constant-time stop.** The modules whose functions `tests/tls/constant_time.zt` checks (`std.tls_ec`,
`std.tls_ec_curves`, `std.tls_cipher`, `std.tls_keys`, `std.tls_rsa`, `std.tls_x25519`, `std.tls_f25519`) promise no
secret-dependent branch, index or variable-time operation, and the promise is measured on optimized code only: the
plain IR of `std.tls_ec`, `std.tls_keys` and `std.tls_rsa` fails that checker (memory-safety §5.3.2, step 10
results). So a build that is about to be built again (the user program or the runtime, asked by a rejection or by
`ZONTAN_SAFE_IR_REBUILD=all`) first looks at the program as lowered, before any optimizing pass; if a function there
comes from one of these modules, the build stops in every mode instead of building plain. It prints the rejection
line that asked for the rebuild, unless the check already printed it (report mode), then
`safe-ir: not built: a build without optimization would break the constant-time promise of <module> (<function>)`,
and exits with code 1. A function comes from the module when its source file is that module's std body (the embedded
one, or the one under `ZONTAN_STD_DIR`), so a writer's file of the same name does not count, and only reached
functions count: a program that uses the `std.crypto` hashes alone is built again as before. The runtime is in the
rule too, though the runtime is no constant-time module: `constant_time.zt` passes a secret to a few runtime
functions it reviewed (`reviewed_runtime`), and nothing has measured that review against the plain runtime. The module list is
`constant_time_modules` in `zontan.zt`; golden job `constant_time_stop` holds it equal to the files
`constant_time.zt` reads. A build with `--no-opt` from the start is the writer's choice and does not stop; it carries
no constant-time promise. The engine image of a wasm module has no source modules, so it never stops; the stop
applies when the module itself is built. Only the rebuild path runs the look, so a build that is not built again
costs nothing.

A user build therefore never contains code the checker rejected. The rebuild target must itself pass V1, V2 and V4.
Reading found nothing in it that fails: lowering deletes every block the control-flow graph cannot reach, so the
blocks after a `return`, a `break` or an endless loop never reach the checker, and a never-returning builtin has the
type of its call site (§10). That the `--no-opt` IR passes is the first thing stage 5 measures (§15).

One internal error stays outside that sentence (merge review, 2026-12-17). Both generators stop the build with
`unreachable: a tested_as entry in <function> b<block> names v<value>, and the later-site search does not start
there` when the abort site `decide.zt` chose for a `CheckTestedAs` entry is not where their own later-site search
starts (`later_site` in codegen.zt and wasm_codegen.zt). V3.O tests the entry's order and span and does not test
that site: which access a failing program names in its abort message is effect order, not a memory claim. So this
stop can fire on IR the checker accepts, in user mode too. No producer reaches it; only mutants of `decide.zt`'s
`later_access` did (memory-safety §5.3.2, step 12 results). It is a failed build with a message, never wrong code.

## 12. Fixtures and mutants

There is no IR reader, and the printed IR is not round-trippable (no result types, no sites, no ADT ids). The
negative fixtures are `Func` values built in unit tests of `safe_ir.zt`, with a small builder local to the tests.
No reader is added: it would be a parser to trust and a printer to complete, for no rule's benefit.

One fixture per clause; each must be rejected with exactly that rule id, and has an accepted twin that differs in
one place:

- V1: an id defined twice; a use before its definition in the block; a use not dominated across a diamond; an edge
  with one argument too few; an edge argument of the wrong type; a `TReturn` with one value too many; an `OCall` with
  a missing argument, with a list where an `Int` is expected, with nine results declared for an eight-result callee;
  `OField` index one past the struct; `OTag` of a struct; `OVariantField` index past the variant; `OMake` with a field
  missing; a pair load across a non-`Float` field; `OSetItemFields` field past the item; a view passed to a call at a
  position the callee does not list, and to `ODup`; a `view_params` parameter passed on an edge; an `OClosure` whose
  target borrows an inline-struct parameter that `view_params` omits; an `OClosure` whose target has one borrowed
  parameter and drops the other, unborrowed, inline-struct parameter; `OClosure` with a capture of another type; an
  unknown builtin name; a known builtin with a wrong operand type; a `Float2` edge argument; an `OTake` whose value is
  another index; a non-kept check on an `OConcat`; a non-kept `poke` on wasm; `OUndef` of a 16-field struct checked at the least width (its twin: the same, sized by the program); `TyNever`
  in `value_types`; an edge into block 0; `shared_enter` whose function operand takes another type, has another result
  type, or is not an `OInt`; `shared_enter` with ten operands; `shared_discard` and `shared_sleep` whose function has
  one parameter too many; a hook with one parameter too many; a root whose function has another parameter type (its
  twin with the index -1 is accepted); a host function with another result type; a member of `called_from_outside`
  that no entry and no builtin names. V1.7: a type mismatch on an edge after `exit` (accepted; its twin without the
  `exit` is rejected); an `exit` typed `Int` that feeds an `Int` join (accepted); a type mismatch after a call of a
  function whose only exit is `fail` (rejected: a call is taken to return). V1.17: `push_fields` with one operand too
  many, with one too few, with a field of another type, on a list that is not inline. V1.18: `reserve` on an inline
  list (`reserve` on a `Str` is a V1.13 fixture: the row is tested first).
- V2: no test; a block-0 enum parameter read with no test; a test of another value; a test of another variant; a test
  on the wrong edge; a `<` tree one variant too wide; a parameter with one untested incoming edge; a tag-equality with
  the refinement on the wrong side of a `!=`; `ODropKeeping` on an enum with two variants possible.
- Facts: an order claimed at block 0; a claim naming a value defined in the same block; a claim true on one
  incoming edge only; a step fact from `wrapping_add`; a `min` fact turned around; an interval one too narrow at a
  block parameter; an interval that uses the wrong edge's fact; a root across `push`; a root at a parameter with
  one differing argument; a known length across `push` without the increment; a parameter length with one call
  site that differs; a parameter length on a closure target; a result length with one differing return; an
  interval `[0, 1]` claimed for `add_carry`; an interval for `a + b` that keeps the cut end but is one too narrow;
  `x / y` with `y` in `[0, 5]` claimed one below the corner quotient; `x % y` claimed one inside the clip by `A`;
  an `OParallel` result claimed non-negative under a count that may be negative.
- V3: `CheckKnown` with the index range one past; `CheckBelow` with `<=` in place of `<`; with offset `+1`; with the
  index `c - x` read as an offset of `x`; with a two-step offset whose sum is one too large (its twin, `j = i + 1`
  under `j < n`, is accepted through the member `(j, 0)`); with a limit that measures another list; with a negative
  index possible; with width 8 and slack 7; `CheckCovered` by an access of another root; by a narrower span; by a
  `CheckTestedAs{later: j}` access at `i`, the covered access at `j - 1`, with no sign fact and no offset that ties
  `j` to `i` (rejected: `j - 1` can be -1; its twin, the covered access at `j`, is accepted through `e`);
  `CheckTestedAs` with `later` below the index; the four-operand `bytes_at` with the length of another text;
  `byte_data` passed to another builtin; a non-kept byte read on wasm.
- V7: `CheckFree` on `x + 1` with `x` full; on `x / y` with `0` in `y`; on `INT_MIN / -1`; on `-x` with `INT_MIN`
  possible; on a `bytes_set` value of 256.
- V4: an open list read by `OIndex`; read through the original value after it was passed on an edge; returned; passed
  to a call; passed on an edge to a parameter with no `Fill`; closed on the true edge of `i < n`; a fill at `i + 1`; a
  latch that passes `index + 2`; a packed filter whose step has the interval `[0, 2]`; `take(u, k)` with `k` not the
  fill count; an unrolled packed filter whose steps have the interval `[0, 2]`; `unfilled_list` of `List[Str]` and of an inline struct; a parallel resume whose open list is not
  `args[1]`; a parallel resume on a unit with `args.len() + 2` parameters (the filter's site, then `take` at its
  result); `region_filled` and `region_adopt` on an open list; a `region_gather` whose `to` is one above the done
  amount; a scan latch that passes `wrapping_add(to, n)` plus one as the kept count; a `region_gather` result read by
  `OIndex`; `push_at` with a limit from another list; on an inline list; with room from `list_capacity` of a list that
  is not a `reserve` result; with `at` from another counter; a tally whose base steps by 2. Accepted twins: the six
  shapes named at the end of §9.1.

Mutation adequacy (memory-safety §5.3) runs both ways. Mutants of the checker, one per clause (drop the clause,
swap `<` and `<=`, swap edges, skip one incoming edge, off by one in the slack and width arithmetic), must each be
caught by a fixture above. Mutant classes that stage 11's `--ir-mutant` applies to a final IR, each of which the
checker must reject or a suite must catch:

| Class | Rule that must reject |
|---|---|
| set a kept access to each non-kept form with a neighbouring value | V3 |
| set a kept `OArith` to `CheckFree` | V7 |
| delete or retarget a tag test; change `variant` of an `OVariantField` | V2 |
| drop, add or swap an edge argument; change a result type | V1 |
| replace an operand by another value of the same type defined later | V1.3 |
| retarget a function operand, an entry, a root or a host to a function of another signature; add a position to `view_params` | V1.15, V1.16, V1.9 |
| delete a non-returning builtin | V1.2 when its result is used, otherwise a suite (today's final IR has no mistyped edge behind one; V1.7 itself is exercised by the fixtures) |
| add or drop an operand of `push_fields`; change the list type of a `reserve` to an inline one | V1.17, V1.18 |
| widen a claimed interval's use (narrow the claim by one); add an order claim; change a root; change a known length by one | §6 |
| change an `OInt` step or offset by one; replace `OArith` by `wrapping_add` under a step fact | O4, V3.B |
| move a fill index; close an open list one iteration early; change the `to` or the count of a `region_gather`; pass the result of the filter's `OParallel` as a done argument; change the `limit` or `at` of a `push_at` | V4 |
| change `fields[j]`, an `OField` index, a `released` offset | V1 |

Tag words and T6 (§5) add 18 checker mutants to `tools/mutants/safe_ir.jsonl`, all killed: the word added on any edge
or never, either side's word ignored, the refinement through a word skipped, inverted, blind to the edge, read as an
equality or with its operands swapped on either side, the join taking the first arrival's words, the constant edge
always feasible, inverted, read as an equality or swapped. Eight of them survived the first tests and were found by
the merge review; the false-edge and order-comparison fixtures were added for them. Three more were not added, being
equivalent by V1.3: keeping a word at a redefinition of `x` or of `t`, and keeping a word that names a block
parameter at a join. A fact about a value exists only at points its definition dominates, and every live block's
entry joins one feasible arrival from a path that does not pass that definition, so the join drops the word first.

## 13. Outside the rules

Each item stays trusted or belongs to a later stage; numbers refer to memory-safety §8.

1. **Templates** (§8 item 4). What each operation's machine code does, including the tests it keeps (Lemma A), the
   facts M2 and the result ranges of §10, the inline-text tests on proven byte reads, the clamps and tests of the T
   builtins, that a builtin marked `returns: never` does not return, that `reserve` on a list that is not inline
   returns an unshared heap list (V1.18, V4.6), that `push_fields` makes room for one item and stores one word per
   operand (V1.17), that the sort routines pass item addresses only to the non-capture parameters of a closure target
   whose `borrowed_params` is not empty (V1.9), the signatures of V1.15 and V1.16 as the templates and the runtime
   call them, `OConcat`'s capacity test, the frame and depth guards (`OInlined`, the prologue), the choice to skip a
   depth test under a dominating one. That a use of a null heap word faults is a fact of the native targets only (the
   zero page is unmapped); on wasm address 0 is ordinary memory and the case is finding F9. Tested by fixtures per
   row, `--no-opt`, the x86-64 oracle, `--guard-heap`.
2. **Code not made from IR** (§8 items 4 and 5): thunks, box stubs, drop and walk routines, the assembly runtime,
   kernels, the x86-64 translator, the object writers, the wasm engine's translation of a guest module.
3. **Global properties of the runtime**: every length is below `2^48`; a length never exceeds its capacity; a
   capacity never changes; bytes below any past length were written (Lemma L); the allocator refuses a negative or
   oversized count. Asserted by the stage 3 fixtures.
4. **The entry lists** of `IrProgram` (`main`, `tests`, `hooks`, `called_from_outside`, `web_entries`) and of the
   build (the runtime roots list, the engine's hosts list): L7 trusts that the runtime and the host call no other
   function of the user program, and the code generators that they reach the runtime and the host program only through
   the two build lists. V1.16 types every listed function against a table; that the table says what the callers pass
   (about 135 root rows among them) is item 1.
5. **The checker and its table** (§8 item 3), and `ir.zt`'s layout helpers it reads (`inline_item_words`,
   `product_field`, `variant_field`, `is_struct`, `widest_undef`).
6. **Stage 6**: counts and use after consumption (V5; Lemma L leans on it); that a view (V1.9) is used only while the
   list it points into is neither consumed nor written (V5, V6: V1.9 limits how a view is used, not when); in-place
   writes and the uniqueness of `push_at`'s list, and the writability of the targets of `poke`, `swap_item`, `put_*`,
   `put_range`, `web_read` (V6), which treats the result of `task_slots` as never writable (F5); `OParallel` units and remainder R1 (V8); coverage of `kept` and `released`. Four rules of this
   note are stated on a stage 6 premise: V4.6 and V4.8 (the list of a counted push is unique: V6), V4.10 (the units
   wrote slots `[0, r)`: V8), V4.11 (the six obligations it lists: V8), and the results of `region_filled`,
   `region_adopt` and `region_gather` on a list that is not open being fully written (V8). Until stage 6 they hold by
   the shape the passes emit.
7. **Stage 3 part 4**: remainder R2, as built the three `sys_*` rows whose buffer's writability is untested; the
   template test (`branch_unless_writable`, and the kind clear of `sys_fstat` and `sys_terminal`) lands on a branch of
   its own.
8. **Who may name a U builtin**: the frontend's import rule, not the IR.
9. **Results, not memory**: which abort is reported by an ordered test, staleness of a hoisted byte read, value
   damage from `Bool` words other than 0 and 1, and from a text kind mark that no longer matches the bytes
   (`put_range` changes bytes without `forget_text_kind`). Every native reader of the mark stays inside the object's
   length whatever it says (read 2026-12-13): `text_is_ascii` only returns the bit; `len` and `str_chars` answer the
   length word, a fresh count, or a table count made for that object at that length, none above the length;
   `seek_char` answers the sought index only when it is at most the length, and its walk tests each cursor against the
   length before reading and clamps its answer; concatenation only moves the bit; `char_at` tests the byte index
   against the length. What a stale mark can give is a wrong count or a `Char` or `Str` that is not valid UTF-8.
   `put_range` has no wasm form. Golden and the fuzzer cover these.
10. **Remainder R5** (§10, F11): until its template fix, each row is trusted as its reach line in memory-safety
   §5.3.2 states it: who can make the call, from what source. The `shared_*` rows belong to stage 6.

## 14. Findings to report (not changed here)

Found while reading for this note; none was probed, each needs a probe before a fix is planned.

Status 2026-12-13 (main edc5cb05): F1 to F4 fixed, F5 and F6 settled by reading, F7 to F10 probed (status lines
below); F8 was a live hole on main, fixed on branch `fix-parallel-range-count`; as built no null heap word is used on
wasm (F9) and no static list reaches `list_capacity` (F10).

- F1. `arg_text(i)` reads the initial stack vector with no bound, and is missing from native-audit §2.
- F2. `lib/wasm_host.zt` hands a guest-sized path to native `sys_open`, which copies it into a 4096-byte buffer with
  no test; other callers go through `open_path`'s length test.
- F3. `desktop_replace` has no room test and `desktop_next` no length test, unlike `desktop_press`.
- F4. `wasm_text`, `wasm_put`, `wasm_put_byte` trust guest offsets and counts; whether the guest reservation bounds
  them was not traced.
  F1 to F4 status: fixed by part 4 step 1 (main 923f14ac); the `desktop_next` part of F3 by aad20407.
- F5. `task_slots()` returns a static list laid over the task table, and `poke`, `swap_item` do not test
  writability.
  Status: settled by reading, no probe: safe-ir-rules/class-t-review.md §3.1 (`task_slots`, `swap_item`, `poke`).
- F6. An `OArith` over `Int` with a comparison operator compiles to a remainder on native.
  Status 2026-12-13: settled by reading, no probe: no pass emits one. `lower.zt` sends every comparison to
  `OCompare` (`binary`), and `compound_op` has no comparison; the literal emitters use Add, Sub, Mul, Rem only;
  `maps.zt`'s `arith` is called with Add and Sub; `split_loops.zt` and `slp.zt` copy the op of an existing `OArith`
  (`slp` only Add, Sub, Mul, Div, `lane_arith`). V1 rejects any other op (§4.2 table).
- F7. `OUndef` of a struct with more than 15 fields reads past `rt.undef`. V1 rejects it (§4.2). It has an emitter
  in live code: `maps.zt` emits `OUndef` of the map's value type for the hole a removed entry leaves, so a map
  whose value is a struct of 16 or more fields is the probe. Stage 5 probes it first and picks the fix: size the
  zero object by the widest product type of the program, or stop emitting the hole.
  Status 2026-12-13: probed, safe-ir-rules/probes/f7_map_hole.zt. A map whose value is an 18-field struct (17 `Int`,
  one `Str`) gets the take in all five shapes tried: a put back in a loop, a `?` exit between take and put, a reread
  of `s.m[k]` through a struct field between take and put, a copy of the holding struct, and a path that drops the
  map with the hole; each has `undef` in its final IR. Optimized output equals `--no-opt` on macOS, Docker arm64,
  x86-64 (Ubuntu host) and wasm. The hole is never field-read: every later use of the map is a put back
  (`later_puts`), a reread is `dup`ed so the hole's `set_index` copies, and a drop reads only word 0. So as built
  no program reads past `rt.undef`; the finding is a checker gap: V1 rejects every such take and the program
  degrades. No map in compiler/, lib/, tests/ or bench/ has a value struct wider than 15 fields; 17 structs there
  are wider (widest `Rt`, 193 fields).
  Fix (a), size the zero object: `rt.undef` gets `max(16, 1 + widest product type)` words in rt.zt and wasm_rt.zt,
  and V1 §4.2 tests against the same width, computed by the checker from the program's ADTs, not claimed. Cost:
  8 data bytes per field over 15, only in programs with such a type (the compiler about 1.4 KB, a program using
  std.tls_cert's 35-field `Certificate` 160 bytes); every other binary stays byte-identical; about 10 lines.
  Fix (b), stop emitting the hole: the slot would then hold null or the taken pointer. `dec_rc` and `release`
  (rt.zt) load word 0 with no null test, the put back is often a helper call (`HelperInsertAt`) that releases the
  old value, and a path with no put back drops the map, so (b) needs a null test on those releases or a rule that
  every path puts back, which `later_puts` does not give: more code on hot paths and a change to V3.T.
  Recommended: (a). It lands in stage 5 (§16 item 6).
  Status 2026-12-14: fixed at stage 5 step 4 (382c1d73), fix (a) narrowed: the width comes from the `OUndef` sites
  of the two programs (`ir.widest_undef`), not from every product type, so only a program that makes such an undef
  changes (the fixture tests/native/map_wide_value_hole differs on macOS, Linux arm64 (+16 bytes), x86-64 (+32) and
  wasm (+24)); V1.4 tests against the same width (§4.2). The report-mode measurement had found the fixture rejected on every
  target with the same undef in its `--no-opt` build, so the approved row would have made it an internal error in user
  mode (§11).
- F8. What `OParallel` returns for a negative count was not traced: the template compares the count unsigned, so
  a negative count takes the parallel path. `bounds.zt` assumes `[0, INT_MAX]` there; §8.2 claims nothing.
  Status 2026-12-13: probed, safe-ir-rules/probes/f8_parallel_count.zt (args `<lo> <hi> <shape>`). It holds, and it
  is a live out-of-bounds write on main edc5cb05. A negative count reaches `OParallel` only from `range_count`
  (pipelines.zt) of a range wider than `INT_MAX`: `wrapping_sub(high, low)` wraps. The list-building shapes abort
  before the site (`unfilled_list` and `reserved_texts` saturate in `words_to_bytes`), as `--no-opt` does (`out of
  memory: allocation too large`). The counting chains (`range(lo, hi).map(f).sum()`, `.map(f).len()`,
  `.filter(p).len()`) reach the site, and the runtime reads the count unsigned. For a count in -959..-1
  (`range(-INT_MAX, INT_MAX)` gives -2) `open_region` (regions.zt) computes the keyed cap
  `(rem + KEYED_UNITS - 1) / KEYED_UNITS` with a wrapped sum, the cap becomes 0, `UNITS` grows past the 960 keyed
  record slots, and each unit past them writes its 32-byte record beyond `pool.records`: lldb on macOS shows
  `str x19, [x20]` in `map_sum_unit` faulting in 4 threads at the end of the context reservation, after the writes
  before it landed in the context words that follow the table. With `-9223372036854775807 9223372036854775807`:
  `--parallel-always` crashes on macOS (SIGBUS, also with `ZONTAN_CPUS=4`), Docker arm64 and x86-64 (SIGSEGV); the
  default build crashes on x86-64 (Ubuntu host) and returns silent wrong results on macOS and arm64 (`mapsum 0`,
  `map 4096`, `map 1`): the measured chunk decides whether the units' ceiling wraps to 0 units or not; `--no-opt`
  aborts out of memory on every target; wasm does not fuse these chains and aborts out of memory in every mode. For a
  wider negative count (`-9000000000000000000 9000000000000000000`) the cap does not wrap and the sequential tail
  (`count_up`, a signed test) never runs: the default build returns the probe's partial result
  (`range(lo, hi).sum()` gives `lo`), `--parallel-always` returns 0. `bounds.zt`'s `[0, INT_MAX]` for the site's
  result is not what breaks: keyed sites return a slot count.
  Fix, on its own branch from main: (1) `range_count` aborts as `range` does when the span is above `INT_MAX`, so
  every `OParallel` count is in `[0, INT_MAX]` and optimized output equals `--no-opt`; (2) `open_region` computes
  both ceilings without a sum that can wrap, so the unit count stays at most `KEYED_UNITS` for any count. Stage 5
  then claims `[0, INT_MAX]` for the count in §8.2.
  Fixed 2026-12-13 on branch `fix-parallel-range-count`, both parts: `range_count` branches on a negative count to a
  cold block that calls `range(low, high)` (the same abort as `--no-opt`, same message, exit 1) and ends in
  `unreachable`; `open_region` takes each ceiling as `q = rem / d` plus one when `rem - q * d` is not 0. Fixtures
  tests/native/range_count_wraps (count -2, `map(f).sum()`) and range_count_wraps_far (the 9e18 pair,
  `filter(p).len()`). On main the first returns `mapsum 0` in the default build and SIGBUS 138 with
  `--parallel-always` (macOS), the second runs past 60 s; with the fix both abort out of memory like `--no-opt`. Part
  (2) alone, built without part (1), keeps the count -2 site inside its 960 record slots: 4 threads ran
  `map_sum_unit` for 10 minutes with no fault.
- F9. On wasm a null heap word does not fault: address 0 is linear memory. What a field read from `OUndef`, or
  from the slot an `OTake` cleared, then reaches was not traced.
  Status 2026-12-13: traced by reading, probed, safe-ir-rules/probes/f9_wasm_null.zt (arg `<n>`). Two things put
  a null heap word where code can reach it. (1) `OUndef` of a heap type is `statics.undef` on wasm, 16 words with
  header `STATIC_RC` and zeros after it (wasm_rt.zt), so a null comes only from a field read of it. Its emitters:
  lower.zt, in a block with no predecessor and after a tail call's jump (dead code); scalarize.zt, in the slots of
  the variants a value was not made with (read only under their own tag test); maps.zt, the hole of F7 (never
  field-read). (2) `OTake` stores 0 in the slot, on wasm always, on native only when the put back is not in the same
  block (`put_back_in_block`, codegen.zt). Its emitters: rc.zt `put_back_at`, where the put back is the next use of
  the list in the same block and the list dies there; rows.zt, where the row's reads use the taken value, the other
  rows' reads are at nonzero offsets and hoisted above the take's loop, and the loop has a single exit before the
  put back. The take makes the list unique, and wasm `set_index` tests the old word for 0 before releasing it on
  the unique path (its shared path's `dec_rc` has no test, but no dup of the list lies between). So as built no
  null heap word is read, counted or released on wasm. The probe's takes (a row table, a list of lists put back in
  a loop, a map update with its hole) give the same output optimized and `--no-opt` on wasm, macOS, Docker arm64
  and x86-64 (Ubuntu host); on native a used null would fault.
  If one were used on wasm: addresses 0 to 15 are written by nothing else and read 0, so a null read as a list or
  text is empty (header 0, length 0) and an index into it fails its bounds test; a field at word 2 or later reads a
  free-list head (16 to 1023, `FREE_LISTS`), a pointer to a freed block, so a type confusion; `inc_rc`, `dec_rc`
  and `release` have no null test and write address 0, and a release when it holds 1 frees object 0, after which
  the allocator would hand out the free-list heads. The engine's bounds keep all of it inside the guest's memory.
  So "a use of a null heap word faults" is a template fact of the native targets only (§13 item 1): on wasm the
  claim needs the checker to prove that no null word is used (V3.T for takes, the `OUndef` row of §4.2), which as
  built holds, or a null test in the wasm templates, whose cost stage 5 would measure.
- F10. `list_capacity` of a static list computes from class byte 0 and returns about `2^61`. Harmless while only
  `reserve` results reach it (V4.6 requires that); a probe should confirm no other shape exists.
  Status 2026-12-13: holds, probed, safe-ir-rules/probes/f10_reserved_capacity.zt (args `<lo> <hi>`). The only
  emitter is counted_push.zt `reserve`, which takes `list_capacity` of the `reserve` result it made just before, in
  the same block; no pass rewrites either (only the generators and hoist.zt's list of builtins that write no text
  name it), and user code cannot call it (`unknown name list_capacity`, E0200; nothing in lib/ names it). The
  native `reserve` (`list_reserve_items`, rt.zt) copies any list whose count is not 1, and a static header
  `STATIC_RC` never reads as count 1, so the result is a heap list even from a literal. The probe's counted pushes
  from a `const_list` start, an empty list, a list still held elsewhere, two in a row and zero trips give the same
  output optimized and `--no-opt` on macOS, Docker arm64, x86-64 and wasm (where `list_capacity` is 0 and `push_at`
  an ordinary push). So no static list reaches `list_capacity`, and V4.6 can keep requiring a `reserve` result.

- F11. The class T review (safe-ir-rules/class-t-review.md §3.1, §3.2 and, for `desktop_replace`, §7) found rows not total as built:
  `hex_encode` and `base64_encode` (with `out` and `data` the same object the kernel re-reads the raised length and
  writes past capacity), `seek_char_from` (no inline test, an unbounded backward walk), `desktop_replace` (an odd byte
  length of `units` leaves the next action entry 8 bytes short), `task_take` and `task_report` (no `TASK_STATE` test
  before `discard_record`), the 14 `shared_*` protocol builtins (an `Int` operand used as a record or waiter address),
  `wasm_call`, `wasm_invoke` and `wasm_spawn_test` (list items of 2^32 or more reach `i32` export parameters
  unmasked), `web_apply` (a text slot's item read as an address in wasm memory). Each is remainder R5 (§10). By the
  reach lines (memory-safety §5.3.2, step 0) no user source chooses the operand a row needs to go wrong: std or a pass
  makes each call on operands it computed, so none is a live hole as built; what stays open is a hostile wasm guest
  through the three `wasm_*` calls together with N2 (export arity unchecked, class-t-review.md §3.4). Its other rows
  stay T: `word_rotr` and `funnel_shr` with a template refusal; `swap_item`, `put_range`, `web_read` and `task_slots`
  with their writability in V6 (§13 item 6); `put_range`'s kind mark as value damage (§13 item 9).
  Status 2026-12-15: open, one branch per row from main, in the order of memory-safety §5.3.2.
- F12. `thread_known_variants` (`known_variants.zt`) replaces the `OTag` of a known `make` by an `OInt`, and no later
  pass folds the `OCompare` of two constants it can leave: the dead branch and its `variant_field` read are shipped.
  Found by the stage 13 fuzz hour (T6 of §5 accepts the form). Not changed: a code-size item, no hole.

## 15. Measurements behind the forms

Self-build, final IR, native, user program (static sites the code generator reaches):

- Accesses: 18,189, of which 5,557 (30.6%) have no test today. By form: `CheckBelow` 3,903 (665 of them through a
  `min`, 8 with an offset); `CheckCovered` 1,011; `CheckKnown` 643 (165 of them through a call). Ordered pairs and
  spans: 0 here, 2 and 21 over thirteen benches. `OTake`: 872, all V3.T.
- Arithmetic: 14,581 sites, 72.8% without a test: 4,091 need a refined interval (§6.2), 5,999 the claimed one, 523
  are constant divisors.
- `variant_field`: 7,480 sites. 6,583 sit under a direct test; the other 897 (12.0%) need the rest of §5: 505
  several comparisons, 16 a shared leaf, 2 a block parameter, 194 tag equality, 143 contradicting tests, 37 a
  `make` on every edge.
- `push_at` 609, `unfilled_list` 312, `reserved_texts` 339.
- Tag words and T6 (§5) were found by the stage 13 fuzz hour (memory-safety §10.2): 6 V2.1 rejections in 6 programs,
  2 forms, both false: 4 an inlined `equal(Option, Option)` whose call-result side pass 13 split into tag and payload
  (tag words), 2 a `bump(A(6), 0)` inlined into a branch on `int 0 == int 1` left by `thread_known_variants` (T6).
  Repro: tests/native/safe_ir_tag_words.zt.

The V3 forms in the checker (stage 5 step 7): over the 10,497 builds no access entry is rejected. Accepted, summed
over the builds: `CheckBelow` 1,178,837, `CheckKnown` 767,456, `CheckCovered` 281,508, `CheckTestedAs` 823 (user
programs only); V3.H shapes 5,071. Self-build, native: 5,358, 725, 1,090, 0 and 1. No form of §7 was added or removed.

V4 before the producer (stage 5 step 8): over the same builds, 37,173 of 37,173 `push_at` sites are rejected (V4.8)
and 17,681 of 17,709 `unfilled_list` sites (V4.4), for want of the claims step 9 writes. The 28 accepted sites are
unrolled maps and lists of constant length 0, which need none.

Not measured before stage 5, and so the first things it measured (step 4 unless named; memory-safety §5.3.2, "Step
4 results", report mode over the 10,497 builds): no pass leaves an edge into block 0 (V1.5, 0 rejected; seven places
in the compiler test for one, so its authors did not take it as given, and no emitter was found); the `--no-opt` IR,
the gated-parallel IR and both wasm paths (wasm builds and engine images) pass V1 on every target; no pass leaves an
instruction between an `OIndex` and its `OTake` (882 takes in the self-build, 6,211 over 1,673 programs of the set and
the fuzz programs, 0 in the runtime program, each directly after its `OIndex`), a `TBranch` on a non-`Bool` or a view
through `OSelect`; no `unfilled_list` fill of a shape §9.1 does not name, after passes 20 to 23 included (step 9: no V4
rejection once §9.1 named the unrolled packed filter); no `OVariantField` guarded only by the builtins `is_some`,
`is_ok`, `is_none`, `is_err`, which T3 does not read (step 5: no V2 rejection outside the web fold); the members of
`called_from_outside` need the form of V1.16 (§4.1; the side-function item below) and nothing else; no V1.7 rejection, so the `never` set below does
not come back. Before stage 5 no rule of this note was run by a program: the false rejections the first two reviews
found were found by reading, and the third review traced the shapes of §9.1 and the diverging forms of V1.7 by hand on
IR it dumped. What the first report rejected and how each was settled is memory-safety §5.3.2, steps 4 to 9.

Open forms, each a true claim the rules may reject. The second review argued them from the code without an IR; stage 5
measures each first and adds the form only if the IR has the case:

- Calls that never return. V1.7 once carried a set `never`: the largest set of functions such that, with calls to its
  members taken as non-returning, no member has a live `TReturn`, computed downward from all functions; the second
  review found it sound and found no IR that needs it. If stage 5 finds an edge that is mistyped only after a call of
  a function that cannot return, that set comes back.
- A value after an instruction that never completes. `bounds.zt` gives the result of `x / z` with `z` in `[0, 0]` no
  range at all, and a join skips it; here the point after it is live, the result is full, and I3 rejects the tighter
  hull at the join. Candidate form: a claimed interval may be empty, a transfer with an empty operand is empty, and an
  edge argument with an empty refined interval contributes nothing to I3, L5, R3, O2 and V4.3 (sound by Lemma A: that
  edge is never taken). Measured in stage 5 step 6, the form being in the checker: over the 10,497 builds an I3
  argument with an empty refined interval occurs at one user site, the edge into `b33` of `main` in
  tests/native/selects.zt (`v131 = v89 + 1` with `v89` in `[INT_MAX, INT_MAX]`; the three native targets and wasm,
  not `--no-opt`), and at four sites of the runtime program (`byte_range_problem`, three in `command_problem`), 12,553
  lines because the runtime program is in every build. Each would be an I3 rejection without the form, so it stays.
  Its sibling, a point whose order claims refine an end to empty (§6, "a point not reached"), skips 5,905 I3 lines of
  user programs in 2,835 builds, nearly all a fuzz `main` whose loop over a constant empty range passes the next index
  on a back edge from a body under `i < 1` with `i` in `[1, 1]`, and 48 lines of the runtime program (`request_text`);
  it skips no O2 and no V7 line. No L5 or R3 line needed either form.
- The unrolled packed filter. After unrolling, the stores sit at `k1 = wrapping_add(0, s0)`, `k2 = wrapping_add(k1,
  s1)`, and V4.2 advances the done amount only through `offsets`, so `take` fails for two or more trips. Measured in
  stage 5 step 9, with the producer in `decide.zt`: over the 10,497 builds, 10 V4.4 lines in 6 builds, each the
  `take` of a `filter_each` on `--target wasm` (the programs `packed_filter`, `lone_map_filter`, `text_list_builtins`,
  `abort_in_comparator`, `abort_lambda_filter` and the compiler built for wasm), where the site has no parallel unit;
  no line in a native build, default or `--parallel-always`. The form needed two parts, not the one this item named
  before: the store reading `(i, 1)` (V4.2) and the `take` by the third test of V4.3 (V4.5), since the last count is
  itself a `wrapping_add`. With both in the checker, 0.
- The `OParallel` row of §8.2 is weaker than `bounds.zt`, which claims `[0, INT_MAX]` for the resume index whatever
  the count. A `decide_checks` that writes this note's row loses `nonneg(index)` in the resume loop of a parallel
  range map, whose count is a `select`: its stores keep their tests. Tracing F8 settles which row is true.
  Settled in stage 5 step 6: F8 is fixed on main (`range_count` aborts for a span above `INT_MAX`), so every count is
  in `[0, INT_MAX]` and both rows are true; this note's row stays, since it rests on the refined count and not on the
  template. The first measurement rejected 6,012 `OParallel` results claimed `0..max` in block 1 of the parallel
  helpers (`range_map`, `map_sum`, `map_len`, `sum`, `filter_len`, `filter_map_filter_len`): the count is a `select`
  tested by `count < limit`, and the witness held no `limit <= count` on the false edge, a gap of the producer, which
  wrote strict orders only. With non-strict orders in the witness (O3), 0.
- A side function whose naming site was deleted. `expand_tasks` puts every side function into `called_from_outside`,
  and five passes drop unreachable blocks; if the block with the `shared_*` site goes, V1.16 rejects the member.
  Candidate form: a member that no builtin names and that is no entry is accepted and stays escaping (L7).
- The unmade-variant fold on the web target (third review, read from the pass; `zontan ir` does not run it, so no IR
  was printed). Measured in stage 5 step 5: 75 V2 rejections, all in the 9 web builds of the set (`patch_plain`,
  `build`, `key_text`, `carries_key`, `issue_hosted`, `picked_text` of `std.web` and the tests), 0 in every other
  build; settled by the closed enums of §5, 0 rejections after. `fold_unmade_variant_tests` runs before the passes in an optimized `--target web` build and folds the
  last tag test of a closed enum to `true` when every other variant still possible is built by no `OMake` of the
  program; the `OVariantField` behind it is then guarded by fewer tests than T3 needs, and V2.1 rejects (the whole
  page is rebuilt without the passes, §11). Candidate form: for an enum that is closed in the sense of `made_kinds`,
  `P(x)` at a definition is the set of variants that some `OMake` or variant closure of the program builds; the
  checker computes that set itself. The other way is a pass that keeps the last test.
- The unrolled map after pass 12 (third review, from a dump; this one is decided, not open). For a chain of stores at
  constant indexes `forward_list_elements` moves the stores to the end of the chain and leaves, in the place of each,
  an `OIndex` of the same element whose result nothing uses (`touch`: it keeps the bounds abort at the store's site).
  On a chain rooted at `unfilled_list` that probe reads an unwritten slot, and V4.4 rejects it: every unrolled fill (a
  map to `Int`, `Float` or `Bool` over a list of constant length, where the site has no parallel unit) would be
  rebuilt without the passes. The rule stays and the pass changes: it starts no chain on a list rooted at
  `unfilled_list`, so those stores stay where the fill put them (§16 item 6). Allowing a probe whose result has no use
  was the other way; it would weaken §1 to "no value read from an unwritten slot is used" and give the checker a
  second liveness to compute, for a read that serves nothing.

## 16. For approval

Approved 2026-12-09, items 1 to 7.

1. **The contract.** The rules of §4 to §9, with their ids, define "safe final IR". A future pass must produce IR
   they accept, or extend this note and the checker together, with the soundness argument.
2. **The witness is tables on `Func`, keyed by value id** (§3), not fields on operations; the checker tests that
   claims are inductive and computes three things itself: liveness (V1.7, within one function), dominators, and
   tag facts.
3. **Degrading** (§11): a rejected claim or check costs a test; a rejected shape, variant or fill rebuilds the whole
   program without the optimizing passes and prints one note line. This refines §9 item 3 of memory-safety, which
   said "the function rebuilt": passes are whole-program, so the unit is the program.
4. **The remainders R1 to R4** (§10) are accepted by name in stage 5 and counted in every strict report.
   Amended 2026-12-13 (approved with stage 5's plan, memory-safety §5.3.2): R5 the same way, for the rows of F11; the
   three `sys_*` rows stay R2.
5. **Stage 5 gains a producer**: `decide_checks` must also write the V4 tables (`opens`, `tallies`, `rooms`), which
   no analysis computes today. It is untrusted code and changes no binary.
6. **Compiler work this note adds to stages 4 and 5**, beyond `decide_checks` and the checker: the code generator
   reads the witness for its three other decisions (C1 to C3 of §3.1, with `safe_ir.ordered` as the one order query);
   the pipeline hands `split_inline_items`' view-safe list to the witness as `view_params`, and the runtime roots list
   and the engine's hosts list to the checker (§2, V1.16); the fix of F7; pass 12 starts no chain on an
   `unfilled_list` (§15). No language rule, no layout and no public name changes.
7. **The class T table is reviewed before it is trusted.** Before stage 5 relies on it, each of its about 370 rows is
   read against its template in both code generators, in a review of its own. The two holes the second review found in
   this class (`reserve`, `push_fields`) came from three templates read; the other rows were read by no review.
   Status 2026-12-13: done on main 923f14ac, safe-ir-rules/class-t-review.md. 500 rows read (459 T, 41 R2-R4): 33
   are not total as built (its §3.1-3.2: `put_range`, `swap_item`, `task_slots`, `task_take`, `task_report`, 14
   `shared_*`, `sys_fstat`, `sys_terminal`, `sys_recvfrom`, `hex_encode`, `base64_encode`, `seek_char_from`,
   `word_rotr`, `funnel_shr`, `wasm_call`, `wasm_invoke`, `wasm_spawn_test`, `web_apply`, `web_read`, `char_at` on
   wasm), `ascii_char` is C, 39 R2-R4 rows are T since part 4. Stage 5 writes `safe_builtins.zt` from it.

## Sources read and not opened

Read: this repository (its code, SPEC and measurements made here). The note names no source outside this repository. The
note's own paragraph "How the facts in this note were obtained" is the reading list: the IR types, pass counts, wasm
imports and emitters read in the repository's code, `codegen.zt` and `wasm_codegen.zt` read by research agents, and an
instrumented copy of the compiler for the counts of §15; the design frame is [memory-safety](memory-safety.md).
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
