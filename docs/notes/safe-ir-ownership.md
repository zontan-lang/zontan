# Safe final IR, part 2: ownership (the rule set of memory-safety stage 6)

Status: approved by the user 2026-12-17 (§17 items 1-10), after two reviews whose findings are worked in and a read-back between
them (§13, last three entries); what the second review added has had no review. Docs only. Tree read: main 2f502975,
and at 722def4c `parallel.zt` for V8.2 and the ranges the second review named (the two trees differ in `parallel.zt`
and `lower.zt` only); the stage 5 note and checker were read on branch `memsafe-s5` at f631c5ec
([safe-ir-rules](safe-ir-rules.md) there is newer than the copy on main).

This note completes the definition of a **safe** final IR that [safe-ir-rules](safe-ir-rules.md) began. It covers V5
(counts and use after consumption), V6 (uniqueness of in-place writes) and V8 (parallel units) of
[memory-safety](memory-safety.md) §5.4, the ownership columns of the builtin table, and every item that
safe-ir-rules §13 item 6 left to stage 6. Rule ids of that note (V1.x, V2.x, V3.x, V4.x, O1-O6, I1-I4, L1-L9, M1,
M2, P1-P5) are used here without restating them; its notation (`ty`, `heap`, `inline`, `def`, `offsets`, `Facts`,
`measures`, `same_length`, live points, reached functions) is used as defined there.

The stage 6 builder works from this note. It may read `ir.zt`, `types.zt`, `lib/`, the code generators and
`safe_ir.zt`. It must not need `rc.zt`, `unique.zt`, `parallel.zt` or `pipelines.zt` to build the checker: what those
files emit is restated here. (The steps of §16 that change those files read them, as any change does.)

How the facts were obtained. Read in the code for this note: `rc.zt` (the operand modes, the borrowed-parameter
inference, the put-back searches), `unique.zt`, `parallel.zt`, and in `codegen.zt` and `rt.zt` the templates of
`push_at`, `poke`, `swap_item`, `put_le64`, `put_be64`, `put_le16`, `put_range`, `branch_unless_writable`,
`shared_root`, `shared_set_root`, `shared_wait_*`, `unit_store`, `unit_move`, `unit_record`, `region_end` and its
three siblings, `region_gather`, `region_filled`, `region_adopt`, `unfilled_list`, `reserved_texts`, `reserve`, the
forwarded `OIndex`, and every place that marks a value unique. The other builtin rows of §5, the wasm side, the region
runtime (`regions.zt`) and the pipeline shapes come from three research readings made for this note and were not read
again; §17 item 7 orders that reading before the rows are trusted. Read later, for the second review: the take and the
run of a region in `regions.zt`, the site template and the entry of the sort driver (§8.1, Q2, Q3). The counts of §14
come from `zontan ir --passes 30` on the compiler's own source and from a scratch copy that prints `borrowed_params`.
A rule never depends on a count.

## 1. The claim

**Soundness.** If the checker accepts a program under the rules of safe-ir-rules and of this note, then, given the
trusted items of §12, no execution of the generated code uses a heap object after its last count was given up,
gives up a count it does not hold, writes in place an object that another holder can still read, or lets a worker
thread of a parallel region write a header or a slot of an object that existed before the region, other than the
slots of the region's output list that its own unit owns. With that, the stage 5 claim holds without its "given the
ownership rules of stage 6" clause, and Lemma L's premise (a consumed value is not used again) is discharged.

**Completeness is a bar.** As in stage 5: the rules are written to accept what today's passes produce after the
changes §16 orders; zero strict rejections is measured (§15). A rejection is settled by fixing the pass, by a better
witness, or by a new form with its soundness argument, in that order.

**The proof method.** Induction on execution steps, with three invariants. A *count* of an object is one unit of its
reference count. A *slot* is a word of an object that holds a heap value (a field, a list item, a capture).

- **Invariant C (counts).** At every point, for every live object, its reference count is at least the number of
  slots of live objects that hold it (a slot that a frame's state calls holed, §6.2, is not counted: its count
  moved to the taken value), plus, for every frame on the stack, the credits (§6.2) that frame's state
  gives to the values that name it. A value the state calls usable names a live object of its type. (Static
  objects and objects marked SHARED by the thread runtime are outside the sum: their count paths are §12 items.)
- **Invariant U (unique).** When the state calls a value unique, its object's count is exactly 1, that count is the
  frame's own credit, and the object is neither static nor SHARED.
- **Invariant P (regions).** While a region runs, a worker executes only functions V8 accepted for that region's
  unit, with the leading parameters the runtime guarantees (§8.1).

Each rule below is shown to keep these three on one step. Lemma S of safe-ir-rules carries relations between SSA
values; holes (§6.2) are the one piece of state that is not a relation between values and so is tracked per point.

## 2. Where the checker runs

Same call sites and placement rules as safe-ir-rules §2 (P1 to P5). Inside `safe_ir.check`, V1, V2, V3, V4 and V7
run first; V5, V6 and V8 use V1's typing, liveness and dominators, V2's tag sets, the facts of §6 there, and V4's
fill states. Both programs are checked in every build, `--no-opt` included (`insert_rc` is a lowering pass, so
every final IR has explicit counts).

A new untrusted pass, `decide_writes` (§7.2), runs with `decide_checks`, after the last pass that changes the
program and before the checker. Like `decide_checks` it only writes the witness.

Three whole-program tables are computed by the checker itself, once per program, before the per-function work: the
*clean positions* (§7.3), the *alias-written list types* (V5.8; one set for both programs) and the *unit summaries*
(§8). None is read from a pass.

## 3. The annotation

`Witness` (safe-ir-rules §3.1) gains four tables. Nothing is added to `Op`.

```
pub enum Write {
    WriteTested,   // the template emits its run-time shared test (the default)
    WriteUnique,   // V6: the written object is unique; no test
}

pub struct Witness {
    ...
    lent: List[Int],            // parameters of blocks other than 0 that hold no count (V5)
    writes: List[Write],        // per value id; no entry reads as WriteTested
    unshares: List[List[Int]],  // per block: list values the template makes unshared before the block's jump
    sorts: List[Int],           // results of `sort_by` whose comparator may run on worker threads (V8.13)
}
```

- `writes[v]` is read on `OSetField`, `OSetIndex` and `OSetItemFields`, keyed by the result, and on `OTake` and
  `OTakeField`, keyed by the operand `value` (they have no result; when several takes name one `value` the entry
  covers them all, and V6.2 holds at each). On any other instruction a `WriteUnique` entry is rejected (V6.0).
- `unshares[b]` replaces `unique.zt`'s `unshared_before_jump`: for each listed value the template runs the un-share
  routine (clone when the count is above 1) after the block's last instruction.
- `sorts` replaces the code generators' own call of `parallel.zt`'s `sort_comparators`: the general parallel sort,
  which runs the comparator on worker threads, is emitted only for a listed `sort_by`.
- `lent` is written by `insert_rc`, which knows the set as its borrowed block parameters; every pass after it that
  adds, removes or renumbers block parameters keeps it (as `view_params` is kept today).
- `Func.borrowed_params` and `IrProgram.level_b_units` exist already and are read as claims: V5 and V8 test them.

After stage 6 the code generators omit a shared test **only** on `WriteUnique`, un-share before a jump **only** what
`unshares` lists, and run a comparator on worker threads **only** for a `sort_by` in `sorts`. `codegen.zt` and
`wasm_codegen.zt` no longer import `unique` and no longer keep a unique set of their own; the put-back decision that
reads `in_place_root` reads `writes` instead (§16 step 1). On wasm `OTake` always nulls the slot and `push_at` is a
plain push; the rules are the same.

In `zontan ir`: a `WriteUnique` instruction prints the suffix `; unique`; `--witness` adds the tables `lent`,
`unshares bN: v1, v2` and `sorts`. Output before `decide_writes` is unchanged.

## 4. The operations

One row per `Op` and `Term`, extending safe-ir-rules §4.2 (its typing columns are not repeated). **Mode** of each
heap operand: *borrow* (must be usable, §6.3) or *consume* (takes one credit). **Result** class of a heap result:
*fresh* (one credit at its definition), *fresh-unique* (fresh, and unique, §7), *projection of* a lender (no
credit), *static* (never counted), or none. Scalar operands and results are not tracked. A row not listed
(`OInt`, `OFloat`, `OBool`, `OUnit`, `OArith`, `ONeg`, `ONot`, `OTag`, `OInlined`, `OPack`, `OLane`, `OPairSum`,
`OAddOverflows`) has no heap operand and no heap result.

| Op | Operand modes | Result | Rules |
|---|---|---|---|
| `OStr`, `OBytes`, `OUndef` (heap type) | none | fresh (the object is static; the count instructions never free it) | V5 |
| `OCompare` on `Str`, `OShow` | borrow | `OShow`: fresh | V5 |
| `OConcat{lhs, rhs}` | `lhs` consume, `rhs` borrow | fresh | V5; the template tests uniqueness itself (class `tested`) |
| `OMake`, `OTuple` | every field consume | fresh-unique; fresh, and not unique, for an `OMake` of an enum variant whose fields are all scalar (the template names a static object when they are constants) | V5 |
| `OList(items)` | items consume; borrow when the result is an inline list | fresh-unique | V5 |
| `OConstList` | none | static when every use of the result in the function is `OIndex.base`, the operand of `len`, `ODup` or `ODrop`; otherwise fresh-unique | V5.1 |
| `OField`, `OVariantField` | base borrow | projection of the base | V5.3 |
| `OIndex` | base borrow | projection of the base (a view when the base is inline) | V5.3 |
| `OSetField{base, index, value}` | base consume, value consume | fresh-unique | V5.4 when the base has a hole; write: V6 |
| `OSetIndex{base, index, value}` | base consume; value consume, borrow when the base is inline | fresh-unique | V5.4 when the base has a hole; write: V6 |
| `OSetItemFields` | base consume; values are scalar | fresh-unique | write: V6 |
| `OCopyItem(view)` | borrow | fresh-unique | V5 |
| `OCall{func, args}` | `args[i]` borrow when parameter `i` of `func` is in its `borrowed_params`, else consume | every heap result fresh | V5.5; V6.3 |
| `OClosure{target, captures}` | captures consume | fresh | V5.5 |
| `OCallClosure{callee, args}` | callee borrow, args consume | fresh | V5.5 |
| `OBuiltin` | per row of §5 | per row | V5 (alias writers: V5.8), V6.1, V6.5, V6.6, V8 |
| `OSelect` | scalar arms only: a heap result type is rejected (V5.0) | none | no emitter makes a heap select; its result would have no owner rule |
| `ODup(v)` | `v` borrow | none; `v` gains a credit | V5.2 |
| `ODrop(v)` | `v` consume | none | V5.2; of a base with field holes: V5.4 |
| `ODropKeeping{value, kept, released}` | `value` consume | none; each `kept` value gains a credit | V5.K |
| `OTake{value, base, index}` | `base` holds exactly one credit; not consumed | none; `value` gains a credit, `base` gets an item hole, enters `stale` and becomes unique | V5.4; write: V6 |
| `OTakeField{value, base, index}` | the same | none; `value` gains a credit, `base` gets a field hole, enters `stale` and becomes unique | V5.4; write: V6 |
| `OParallel{unit, args}` | every heap argument borrow | scalar | V8 |
| `TJump`, `TBranch` | an edge argument for an owned parameter: consume; for a lent parameter: borrow, root-lent (V5.6). `cond`: scalar | | V5.6 |
| `TReturn(values)` | consume | | V5.7 |
| `TAbort{message}` | borrow | | nothing after it is live |
| `TUnreachable` | none | | |

A view (V1.9) is a projection of its inline list that never holds a credit: V1.9 already rejects `ODup`, `ODrop` and
every consuming use of one.

## 5. The builtin table

`compiler/safe_builtins.zt` (stage 5, data only) gains per row:

```
modes     per operand: borrow | consume
writes    per operand: none | tested | bytes | alias | unique
retains   per operand: yes | no      (the template or the runtime may keep the operand after the call returns,
                                      with a count of its own or without one, the result and its slots included)
result    fresh | fresh-unique | alias(operands) | static | scalar
effect    pure | effectful           (V8.2)
level_a   yes | no                   (V8.3)
runs_code no | operands | runtime | other
                                     (the template or the runtime calls IR functions. operands: only its
                                      function-typed operands, while the instruction runs, on the calling
                                      thread unless V8.13 allows workers; runtime: a function of the runtime
                                      program, and what it reaches there; other: a function-id operand, a
                                      hook, an operand that runs later or on another thread)
lends     per function-typed operand: owned | lent
                                     (lent: the template passes items to the closure without a count; the
                                      sorts. This is the bit V1.9 reads)
```

The default row is: every operand borrow, writes none, retains no, result fresh (or scalar by type), `effectful`, not
level A, runs no code, lends nothing. `effect` defaults to effectful so that a new row is safe until someone reads it.
`retains` has the same caution where the result could carry the operand: for a heap operand of a builtin whose result
has heap type, a row that does not state `retains` reads as `yes`, and `decide_writes` strikes it like a stated one.
With a scalar result a missing entry reads as `no`.

Meaning of `writes`, each a fact of the template (§12 item 1):

- `tested`: the template writes in place only behind its own count-and-shared test, and clones otherwise.
- `bytes`: the template writes bytes of a text, or its length inside the stage 3 rule (Lemma L), through whoever
  names it. No slot that holds a count is touched, so no ownership rule depends on it. What another holder then
  reads is a question of results (§12 item 8).
- `alias`: the template writes a slot through a borrowed operand without a test, keeping the length and the slot
  type. With scalar items (`poke`, on `List[Int]` only) it is as `bytes`. With heap items it is the alias-writer
  rule V5.8.
- `unique`: the template writes with no test and needs the operand to be unique: V6.5.

`retains: yes` stands on every operand of which a count, or the bare word, can outlive the instruction under a name
other than the operand's own: in a slot of the task or the process, in a box or a task record, in the hands of a
runtime function, in a slot of the result (`ok_or` stores its second operand in the `Err` it makes: finding G9), or as
the result itself with a count of its own (`unboxed` may return its second operand). An operand returned as the result
without a count is an `alias(...)` entry instead; V6.1 strikes both kinds. A builtin that a template lowers to a call
of the runtime program adds a count to each heap operand, and the runtime function owns that count: it may store the
operand or return it as its result. Such a row says `yes` until the review of §17 item 7 has read in the function's
body that it does neither. Only V6 reads the column (V6.1, V6.3), and no rule of this note writes a text through
`unique`, so the entry matters for lists, structs, tuples and variants.

**After stage 6 the table is the one source.** Readers: `rc.zt` (`builtin_consumes`, the builtin half of
`is_projection` and the `ascii_char` exemption become queries of `modes` and `result`); `decide_writes`; `parallel.zt`
(`level_a_builtins` and the purity test become queries of `level_a` and `effect`); the two code generators, for their
lists of instructions that invalidate remembered loads (`inst_writes_memory`, `clobbers_stored` read `writes`); and
the checker. The templates are what the rows describe; they do not read the table to decide what to emit. This narrows
the sentence of memory-safety §5.4 ("one table that `rc.zt`, the code generator and the checker all read") and is
listed for approval. A test holds every row with a `consume`, `alias`, `unique`, `retains: yes`, `alias(...)` or
`static` entry to a fixture under `--guard-heap` that would fail if the row lied (a use after the consuming call; a
second holder across an alias write; a drop of a retained operand). A `retains: yes` that is only cautious, on a
runtime-call row or by the default for heap results, has no such fixture.

The rows that are not the default, from the reading named at the top (R = read again for this note; R2 = read by the
second review, §13):

| Names | Entry |
|---|---|
| `push(xs, x)` | modes: 0 consume, 1 consume (1 borrow when `inline(ty(xs))`); writes 0 `tested`; result fresh |
| `push_at(xs, at, item, limit)` (R) | modes: 0 and 2 consume; writes 0 `unique`; result fresh-unique |
| `push_fields(xs, ..)`, `reserve(xs, n)` (R), `concat`, `take`, `drop`, `bytes_set` | operand 0 consume; writes 0 `tested`; `reserve`: result fresh-unique |
| `unwrap_or(o, d)` (R) | result `alias(0, 1)` |
| `ok_or(o, e)` (R2) | operand 1 `retains: yes`: the template stores it in the payload of the new `Result`, with a count (finding G9) |
| `unboxed(box, otherwise)` (R2) | operand 1 `retains: yes`: the template may return it as the result, with a count of its own |
| `to_str(s)` on `Str` (R) | result `alias(0)`; on other types the default row |
| `ascii_char` | result static |
| `poke(xs, i, v)` (R) | writes 0 `alias` (items are `Int`) |
| `swap_item(xs, at, v)` (R) | writes 0 `alias`; operand 0 `retains: no`; operand 2 `retains: yes` (the template adds the slot's count); result fresh (the old item leaves with the slot's count). The template refuses inline lists and `Float` items at build time |
| `append_text`, `shorten`, `put_str_word`, `sys_read_more`, `sys_read_more_bytes`, `sys_pread_more`, `sys_getrandom`, `sys_getdents`, `desktop_next`, `desktop_text`, `hex_encode`, `base64_encode`, the hash and GCM kernels' output operands, and the other `sys_*` buffer fillers of the R2 rows | writes `bytes` on the buffer operand (behind `branch_unless_writable`: not inline, not static, not another thread's) |
| `put_le64`, `put_be64`, `put_le16` (R), `put_range` (R), `sys_fstat`, `sys_terminal`, the address buffer of `sys_recvfrom` | writes `bytes`; no writability test at all (finding G2) |
| `web_read(text)` (web target) | writes `bytes`, inside the room test stage 3 part 4 gave it. Whether it tests writability was not read: it stands with the row above until §17 item 7 reads it |
| `task_slots` | result fresh for counts (a static object, as the rows below the table); bound by V6.6 |
| `len` on `Str`, `text_is_ascii`, `seek_char`, `seek_char_from` | default row; they may set a text kind bit in the header of a text that is neither static nor SHARED (§12 item 7) |
| `unfilled_list`, `reserved_texts`, `new_list`, `zeroed_str` | result fresh-unique |
| `unit_store(out, i, v)` (R) | writes 0 `unique` under V8.6; operand 2 `retains: yes` when heap (stored without a count); level A |
| `unit_move(out, i, v)` (R) | writes 0 `unique` under V8.6; operand 2 consume; not level A (`parallel.zt` lists `unit_store` and `unit_record` only) |
| `unit_record` (R) | level A; V8.7 |
| `region_start`, `region_end`, `region_total`, `region_low`, `region_high` (R) | scalar; the template reads the thread's record table with no test on the index: V8.8, static |
| `region_gather`, `region_filled`, `region_adopt` (R) | operand 0 consume; writes 0 `unique`; result fresh-unique; V8.9 to V8.12 |
| `shared_set_root(rec, v)`, `shared_wait_keep(w, v)`, `shared_wait_reply(w, v)` (R) | operand 1 consume, `retains: yes` |
| `shared_discard(rec, f, held)` | operand 2 consume |
| `share_object(v)` | operand 0 `retains: yes`: the object is SHARED from here on, so it is unique no longer (Invariant U). Its users were not read (§17 item 7) |
| `slot_put(name, v)` | operand 1 `retains: yes` (the template adds a count and stores the value in the slot). `slot_get` and `slot_take` are default rows: a result with a count of its own |
| `keep_boxed(v)`, `task_spawn(f, ..)`, `connection_task(f, ..)` | operand 0 `retains: yes` (the box and the task record hold it); `task_spawn` and `connection_task`: `runs_code: other` (the operand runs later, on the task's thread) |
| every builtin that a template lowers to a call of the runtime program (`serve`, the text routines, `join_wrapped`, the slot orders, the problem builders) | every heap operand `retains: yes`, as said above the table; `runs_code: runtime` (the runtime function is IR code of the other program: it swaps items of slot lists itself, and through a hook, the TLS record reader for one, it runs IR of the user program again) (R2) |
| `shared_root`, `shared_wait_step`, `shared_wait_take` (R) | result fresh: the template loads a record slot without a count and leaves the slot as it is (remainder R6, §12 item 5) |
| `sort_by`, `map`, `filter` and every other row that calls a function-typed operand before it returns | `runs_code: operands`; the sorts: `lends: lent` on the comparator |
| `shared_enter`, `shared_discard`, `shared_sleep`; the hooks | `runs_code: other` |
| the `level_a` rows | `unit_store`, `unit_record`, `len`, `byte_len`, `to_float`, `max`, `min`, `is_some`, `is_none`, `is_ok`, `is_err`, `sqrt`, `floor`, `ceil`, `float_bits`, `wrapping_add`, `wrapping_sub`, `wrapping_mul`, `band`, `bor`, `bxor`, `bnot`, `shl`, `shr`, `ushr`, `mul_high`, `crc32_word`, `crc32_byte`, the word builtins (`word_add`, `word_sub`, `word_mul`, `word_rotr`, `funnel_shr`, `add_carry`, `carry_out`, `sub_borrow`, `borrow_out`), the deep comparisons |
| the `pure` rows | the `level_a` rows; every other row that meets all four: its declaration has no `uses` clause; it takes no handle of the operating system; it reads and writes no state of the thread or the task (so not `slot_full`, `slot_get`, `slot_take`, `slot_put`, the stdin builtins, `task_slots`); it has no `writes: alias` entry on a list with heap items (so not `swap_item`). For a `runs_code: runtime` row the four are asked of the runtime function and of everything it reaches, hooks included. A missing `uses` clause is not enough: `swap_item` and the slot builtins have none. Transcribed from `compiler/stdlib.zt` by IR name (`builtin_version` renames included). The research found no table keyed by IR name today: this column is new data and its transcription is part of §17 item 7 |

Results that are static objects but that `insert_rc` treats as fresh (`target`, `policy_text`, `test_manifest`,
`task_slots`, the stdin builtins, `to_str` of `Bool` and `Unit`, `byte_char` and `char_at` on ASCII) stay `fresh`:
a count instruction never frees a static object (§12 item 1).

## 6. V5: counts

### 6.1 Classes

Every value of heap type has one class, fixed by its definition:

- **static**: a static `OConstList` (§4), a builtin result whose row says static.
- **caller-lent**: a parameter of block 0 that is in `borrowed_params`.
- **fresh**: every other parameter of block 0; a parameter of another block that is not in `witness.lent` (an
  *owned* block parameter); every instruction result the rows of §4 and §5 call fresh or fresh-unique.
- **projection**: the result of `OField`, `OVariantField`, `OIndex` (lender: the base) and of a builtin whose row
  says `alias(...)` (lenders: the listed operands that have heap type).
- **lent block parameter**: a parameter of a block other than 0 that is in `witness.lent`.

**V5.0.** `borrowed_params` names only block-0 parameters; `lent` names only heap parameters of blocks other than 0;
no id twice. `OSelect` has no heap result type. A scalar entry of `borrowed_params` says nothing and is read as
absent: `insert_rc` gives a closure target that a sort lends to all its non-capture parameters, the scalar ones
included, and V1.9 asks for that whole list.

### 6.2 State

The state at a point has, for the heap values available there:

- `credits(v)`, a number `>= 0`: counts of `v`'s object that this frame holds through `v`;
- `holes`: a set of *field holes* `(b, i, t)` and *item holes* `(b, x, t)`: slot `i` of the struct or tuple `b` (or
  the item of list `b` at the index value `x`) was moved out into the value `t`, and holds a stale word or null. A
  field hole is *nulled* or not, by the take that made it (V5.4);
- `stale`: a set of values that may no longer name what their class says: a projection that an alias write may
  have cut loose (V5.8), a value that a template may have pointed at a clone (V5.4, V6.4). A stale value is usable
  only through its credits;
- `unique`: the set of V6.

At the entry of block 0: a fresh parameter has 1 credit; everything else 0; no holes; nothing stale; nothing unique.

### 6.3 Usable

`usable(v)` at a point holds when `credits(v) >= 1`, or when `v` is not in `stale` and one of:

- `v` is static or caller-lent;
- `v` is a lent block parameter;
- `v` is a projection, every lender of `v` is usable, and no hole covers `v`. A field hole `(b, i, t)` covers
  `OField{b, i}` results (and `OVariantField` results of that slot) and, through the lender chain, everything
  projected from them; an item hole `(b, x, t)` covers every projection whose base is `b`.

A value with a hole of its own is *holed*; §6.5 limits how a holed value is used.

Sound: a projection with no credit names the object a slot of its lender holds. While the lender is usable its object
is live (Invariant C), and the slot still holds the same word unless a write replaced it. A write through the IR
consumes the lender (every in-place row of §4 has `base` consume), a take leaves a hole, and a write through an alias
is V5.8. A caller-lent value is held by the caller for the whole call (V5.5). A value in `stale` has lost these
arguments and keeps the one that rests on its own count.

### 6.4 The transfer rules

Borrowed operands of an instruction are tested **after** its consumptions are subtracted. (`insert_rc` emits an
`ODup` first when one instruction both consumes and borrows a value, so the value keeps a credit through the
instruction; and a projection whose lender the same instruction consumes is rejected, because the callee may give
up the lender's count before it reads the projection.)

- **V5.1 definitions.** A fresh result gets 1 credit. A static value needs none: `ODup`, `ODrop` and every consume of
  it are accepted without a credit and change nothing.
  (Real IR consumes one: the result of `ascii_char` is passed on an edge to an owned block parameter that is returned,
  §14. Whoever receives it, an owned block parameter, a parameter of the callee, the caller of a return, then holds a
  credit that no count backs. The invariants survive only because the object is static: Invariant C leaves static
  objects out of its sum, the count instruction that later spends the credit never frees one (§12 item 1), and the
  receiver is not unique through it, because a static value is in `unique` at no point and so fails V6.1's edge clause
  for the parameter. A join of a static and a counted argument is the same case.)
- **V5.2 counts.** `ODup(v)`: `usable(v)`; `credits(v) += 1`. `ODrop(v)` and every consume operand, of a value that is
  not static: `credits(v) >= 1`, `v` is not holed (but for the drop that V5.4 allows), `credits(v) -= 1`. A value
  consumed twice by one instruction needs 2. A consume of a caller-lent value or of a lent block parameter needs a
  credit like any other (an `ODup` gave it).
- **V5.3 borrows.** A borrow operand must be usable. So must the base of every projection at its definition.
- **V5.K `ODropKeeping{value, kept, released}`.** `value` is consumed (V5.2). Each `kept[j]` has `def` = `OField` or
  `OVariantField` with base `value`, is not in `stale`, the field indexes are pairwise distinct, and each gets 1
  credit. The field indexes of `released` (from the offsets V1 typed) are pairwise distinct and disjoint from the kept
  ones, and the two sets together are exactly the heap fields of the struct, the tuple, or the one variant V2.2 gives.
  (The template either frees the shell after releasing the `released` fields, so each kept field's slot count passes
  to the kept value; or, when others hold the shell, gives up one count and adds one to each kept value. A field in
  both lists would be released and kept: one count for two owners. A stale kept value names a clone, or an object cut
  loose, and not what the slot holds, so the slot's count would go to the wrong name. With this clause no rule gives a
  credit to a stale value that has none: `ODup` needs it usable and a take needs it out of `stale`.)
- **V5.4 takes and put-backs.** `OTakeField{value: t, base: b, index: i}`: `credits(b) == 1`, exactly; `b` is not
  holed; `def(t)` is `OField{b, i}` (V1); `credits(t) == 0` and `t` is not in `stale`; then the hole `(b, i, t)` is
  added, `credits(t) = 1`, `b` enters `stale` and becomes unique (V6.1), and every result of an `alias(...)` builtin
  that has `b` among its lenders, directly or through other such results, enters `stale`. `OTake{value: t, base: b,
  index: x}`: the same with `def(t)` = `OIndex{b, x}` and the item hole `(b, x, t)`; `inline(ty(b))` is false. While
  `b` has field holes, the only uses of `b` are: the base of `OField{b, j}` for a `j` that is not out; the put-back
  `OSetField{b, i, w}` of a hole `(b, i, t)`, which consumes `b` and `w` as usual and removes the hole (its result is
  a new value with no hole); and `ODrop(b)`, which consumes `b` and ends its holes, and which is accepted only when
  every open hole of `b` is *nulled*. The hole of `OTakeField{value: t, base: b, index: i}` is nulled when no
  `OSetField` with base `b` and index `i` stands after the take in the instruction list of the take's block, at a live
  point or at a dead one. While `b` has the item hole `(b, x, t)`, the only use of `b` is the put-back `OSetIndex{b,
  x, w}` with the same value id `x`. A holed value is not duplicated, lent, returned, passed on an edge as an
  argument, or taken from again, and a value with an item hole is not dropped.
  (The take template un-shares `b` first: when others hold the object it gives up one count, clones, and stores the
  clone as `b`. From then on `b` may name another object than before, one with count 1. Exactly one credit keeps the
  state true: more would be counts of the old object, which `b` no longer names. The state may be below the true count
  (§6.5); the count the template gives up is then one that no rule can reach, and the old object leaks. `b` in `stale`
  takes its class away: a caller-lent value, a lent block parameter or a projection that was taken from names the
  clone, which the put-back's result owns. An alias result over `b` still names the old object, which this frame may
  hold no longer, or which has the hole: it goes with `b` unless it has a count of its own. `OField` results of `b`
  read before the take stay right, because a clone holds counts of the same field objects. The slot's count moves to
  `t`; the slot then holds a stale word, or null. Both field-take templates decide which by reading the rest of the
  take's block as text: they store null only when no put-back of that slot follows there, and a dead instruction
  counts as one that follows. That is the nulled hole of the rule. (On wasm `OTake` nulls always.) The put-back
  template never releases the old word. For a field it stores `w`. For an item the native template stores `w`, or
  emits no store: when `w` was made from the taken item `t` by a chain of writes, each with the link before it as its
  base and each `WriteUnique`, and no `WriteTested` take from `t` came between, the slot still holds the address of
  that very object, and where the first link is a tested write of `t` the store stands only on that write's clone
  path. Both rest on the pointer staying the same along the chain. After §16 step 1 this choice reads `writes`; it is
  a template fact of §12 item 1. The drop of a holed base is what `insert_rc` emits on an edge where the base dies
  while a field is out, an early exit between the take and the put-back (§14). Its template releases the heap fields
  behind a null test for each slot that a take of the function names, on both targets. The slot of a nulled hole is
  null there. The slot of a hole that is not nulled holds the stale word, and that drop would release it a second
  time: `take_field t <- s.0; drop t; drop s; x = exit(c)` with the put-back `set_field s.0 = w` behind the `exit` is
  such a block, and no rule about live points sees the put-back. Hence the nulled clause, which reads the block as the
  templates do. A hole that is not nulled never leaves its block on a live edge: the put-back that follows it either
  runs, and ends the hole, or is dead, and then so is the end of the block. So the meet of V5.6 needs no word about
  it. A put-back at a live point after the drop is a use of `b` after its one credit went, which V5.2 rejects, `b`
  being stale and V5.K giving it no credit back. Lists have no such template, so an item hole ends only at its
  put-back.)
- **V5.5 calls.** `OCall` operands follow the callee's `borrowed_params`: the caller keeps what it lends usable
  for the whole instruction (V5.3), and the callee, by V5.2 in its own body, gives up no count of a caller-lent
  value that it did not add. `OClosure` whose target has a non-empty `borrowed_params` is accepted only as the
  operand of a builtin whose row says `lends: lent` for that operand (the sorts, V1.9); as a capture, an edge
  argument, a returned value, a field, or the callee of `OCallClosure` it is rejected. (`OCallClosure` consumes its
  arguments; a target that treats them as lent would leak them, and a target that treats lent items as owned would
  release the runtime's. Open point Q1 of §13.)
- **V5.6 edges.** For an edge to block `b` with parameters `p_k` and arguments `a_k`: when `p_k` is owned, `a_k` is
  consumed and `p_k` starts with 1 credit; when `p_k` is in `lent`, `a_k` must be *root-lent*: not in `stale`, and
  caller-lent, a lent block parameter, static, or a usable projection whose every lender is root-lent and that is not
  an exposed read (V5.8). A value that does not dominate the target leaves the state, and its holes with it (its
  credit is then a leak, §6.6). The entry state of a block is the **meet** over its live incoming edges: `credits` is
  the minimum; `holes` must be equal on every edge (else rejected), after the edge's arguments are replaced by the
  target's parameters in both places of a hole, the index value `x` and the taken value `t` (a take hoisted over a
  loop carries both on its edges); `stale` is the union; `unique` is the intersection (V6.1). The target's own
  parameters start anew on every edge, a back edge included: an owned one with 1 credit, a lent one with none, neither
  in `stale`, and an owned one in `unique` by V6.1's edge clause alone. Nothing that a parameter held on an earlier
  visit of its block, a credit, a `stale` or a `unique` entry, is carried round the loop.
  (A root-lent value hangs, through slots that neither this function nor anything it runs can write, from an object
  the caller holds until the function returns: an IR write consumes its base, a tested write and a take clone what
  others hold, and the slots an alias row can write are the exposed reads, left out here. That is why a lent block
  parameter is usable everywhere and why it needs a table: a parameter whose drops pass 27 removed looks the same in
  the IR as one that never held a count. A `lent` entry that is wrong is rejected here, at an edge, or at the first
  consume of the parameter.)
- **V5.7 returns.** `TReturn(values)`: each heap value is consumed; no hole is open.
- **V5.8 alias writers.** `W`, the alias-written list types, is one set per build: the `ty(args[0])` of every live
  `OBuiltin`, in a reached function of the user program or of the runtime program, whose row has `writes: alias` on a
  list with heap items (today: `swap_item`). A type of one program stands for the type of the other that prints the
  same, which is how `compiler/slots.zt` pairs the slot lists that cross between the two. An *exposed read* is a value
  `v` with `def(v)` = `OIndex{b, _}` and `ty(b)` in `W`. At an instruction that is such a builtin on a list of type
  `T`, every exposed read with `ty(b) == T` enters `stale`; at an instruction that can run other IR code (`OCall`,
  `OCallClosure`, `OParallel`, a builtin whose `runs_code` is not `no`), every exposed read does. Both whatever the
  read's credits, and **before** the operands of that instruction are tested. So an exposed read, or a projection of
  one, is lent to a call only while the read holds a credit; and by V5.6 it never feeds a lent block parameter.
  (After `old = swap_item(xs, i, v)` the slot holds `v` and `old` leaves with the slot's count. A projection `x =
  ys[i]` read earlier, through `xs` or through any other value that names the same list object, names `old`'s object
  with no slot behind it; `drop old` would free it. Only a list of the same type can be that object, and only an
  `OIndex` reads a list slot. A callee can do the same to a list the caller lent it, hence the call clause; and it can
  do so while it still reads what the caller lent, hence the order: the caller's promise of V5.5 needs a count, or a
  slot that nobody can write. A read that holds a credit stays usable through it and falls back on nothing when the
  credit is gone. The runtime program swaps items of slot lists on its own, and a builtin that calls it can come back
  into the user program through a hook; so both programs feed `W`, and a `runs_code: runtime` row counts as a call
  here. Measured, §14: the reads these types have without a credit today are operands of `is_some` in the same block,
  which this accepts.)

### 6.5 The fixed point

The checker computes the entry state of every live block as the greatest fixed point of the transfer rules: block 0
starts from §6.2; every other live block starts unvisited; a worklist applies a block's instructions to its entry
state and meets the result into each live successor; a block whose entry state changed is processed again. Credits
only fall, `stale` only grows, `unique` only shrinks, and `holes` is fixed by the first visit (a later difference
is a rejection), so it ends. Rejections are reported from a last pass over the stable states.

Why the minimum and not equality: pass 27 removes drops from the blocks of `main` that reach the exit without a
call, so two edges into one join can carry different credits for one value, on purpose. Any state at or below the
true counts keeps Invariant C; the meet picks the largest such that every edge supports.

### 6.6 Leaks

A credit that is given up by no rule is a leak: a credit left at a live `TReturn`; a credit of a value that leaves
scope on an edge; a credit above the minimum at a join; a field of an `ODropKeeping` in neither list is ruled out
by V5.K instead. A leak is never unsafe. **V5.L**: in strict mode a leak outside `program.main` is a rejection; in
`main` and in every other mode leaks are counted in the summary line (`leaked <n>`) and nothing else happens.
Nothing after a `TAbort`, a `TUnreachable` or a `returns: never` builtin is a leak (dead points, V1.7). The
alternative, report only, is in §17 item 4.

### 6.7 What V5 says about each construct of memory-safety §5.4

- Projections "borrowed from their base until `ODup`": the projection class and V5.2.
- Closure captures: consumed by `OClosure` (the closure object owns them); a closure target's capture parameters
  are fresh parameters of its block 0.
- Task spawn and wait, `Shared`: `expand_tasks` lowers them to calls, closures and the `shared_*`/`task_*` rows of
  §5 before the final IR; their operands follow the rows. The three move-out rows are remainder R6.
- `skip_drops_before_exit`: V5.L.
- Views: a view never holds a credit; its lender is the inline list, so §6.3 makes it unusable once the list is
  consumed, which every IR write of the list does. A take never names an inline list (V5.4), and an `unshares`
  entry applies to a value the jump consumes (V6.4), so no view lives across a clone of its list. This is item 2
  of safe-ir-rules §13 item 6.

## 7. V6: uniqueness

### 7.1 The unique set

**V6.1.** `unique` is part of the V5 state. A value enters it:

- at its definition, when its row of §4 or §5 says fresh-unique;
- `b`, at `OTake{base: b}` and `OTakeField{base: b}` (the template has just un-shared it);
- a value listed in `unshares[blk]`, at the end of `blk` (V6.4);
- an owned block parameter, when on every live incoming edge its argument is unique at the end of the source.

A value leaves it: at `ODup(v)`; when it is an operand that a builtin's row lists in `alias(...)` (the result may be
that very object under a second name: finding G7); when it is the borrow operand of an `OCall` at a position that is
not *clean* (§7.3), of an `OParallel` at a position that is not clean in the unit, or of a builtin whose row says
`retains: yes` for that operand (a slot outside the frame, a slot of the result, or the result itself may hold it:
finding G9); at a join where one edge lacks it. A consume ends the value, and its uniqueness with it.

Not sources: a call result (the callee may return something it also kept), a projection, a value that gains its
credit by `ODup` or by a take, a forwarded `OIndex` (finding G4), `push`'s result (unshared in fact; it may become a
fresh-unique row when a measurement asks).

Invariant U holds: a fresh-unique row is a template fact (a new allocation, or an object the template just
un-shared, count 1, held by the result). The frame's one credit is the only count until an `ODup` (leaves the set),
a consume (ends the value), or a lend. A lend to a clean position adds no count that outlives the call (§7.3); the
objects reachable from other frames or slots cannot name it, since a count would exist for each. An alias result
is a second name without a count. The lender is struck at the builtin and not at a later `ODup` of the result:
that needs no record of who is an alias of whom, it is what the fix of G7 does in the code generators, and it
costs only an in-place write to a value between its use as the default of an `unwrap_or` (or as the operand of
`to_str`) and its next consume.

### 7.2 Claims

`decide_writes` writes `writes` and `unshares`. It is untrusted: today's `unique.zt` analysis plus what the code
generator's own set adds, moved behind the annotation.

- **V6.0.** A `WriteUnique` entry sits on one of the five instructions of §3.
- **V6.2.** `WriteUnique` on `OSetField`, `OSetIndex`, `OSetItemFields` with base `b`, or on a take with base `b`,
  is accepted when `b` is in `unique` in the state before the instruction. (The template then stores in place
  without reading the count; by Invariant U nobody else can read the object. For a take: no clone is made.)
- **V6.4 `unshares[blk]`.** Each entry `v` has a list type, `credits(v) == 1` exactly at the end of `blk`, and is
  passed exactly once by the block's `TJump`, for an owned parameter. At the end of `blk` it enters `stale`, and
  so do the alias results over it (V5.4). (The routine returns `v` itself when its count is 1; otherwise it gives
  up one count and stores as `v` a clone holding counts of its items: the rebinding of V5.4, under the same two
  conditions. The jump consumes the one credit, so no later use of `v` sees the switch, whatever its class, and
  projections of `v` do not outlive the jump, V5.6.)
- **V6.5 builtin targets.** A builtin operand whose row says `writes: unique` must be in `unique` before the
  instruction, or meet the V8 rule its row names. Today: `push_at`'s list (this is the premise of V4.6 and V4.8);
  the `unit_*` and `region_*` rows under V8.6 and V8.9 to V8.12.
- **V6.6 the task table.** The result of `task_slots` is a static list laid over the live task table. Its only uses
  are `OIndex.base`, the operand of `len`, `ODup` and `ODrop` (the uses of a static `OConstList`, §4): it reaches no
  call, no edge and no writer. (`poke` and `swap_item` test the index only: finding F5 of safe-ir-rules. The one
  reader today, `finished_problem` in `lib/runtime.zt`, hands the result to a helper that searches it. Pass 7 inlines
  the helper in the optimized runtime program (a probe of the same shape, §14), but the lowering-only runtime program
  that §10 falls back on keeps the call, and this rule would reject the fallback. §16 step 5 therefore moves the
  search into the function that calls `task_slots`: the list is then used by `OIndex` and by count instructions only,
  with or without the passes. One reader does not ask for a wider rule, nor for a writability test in the two
  templates.)

### 7.3 Clean positions

**V6.3.** Position `i` of function `f` is *clean* when parameter `p` of `f` at that position is caller-lent and, with
the *identity aliases* of `p` being `p` itself, every lent block parameter that some edge feeds with an identity
alias, and every `alias(...)` builtin result that has an identity alias among its listed operands:

- no identity alias is the operand of `ODup`;
- an identity alias is a borrow operand of `OCall` only at clean positions of the callee, of `OParallel` only at
  clean positions of the unit, and of a builtin only where the row says `retains: no`.

The checker computes the clean positions of the whole program as a greatest fixed point over the call graph (start
with every caller-lent position clean, strike until stable). Parameters of closure targets, entries and units'
leading `Int` parameters are not positions an `OCall` lends to; a unit's trailing parameters are positions for its
`OParallel` sites.

(A count on the lent object that survives the call can only come from an `ODup` of a value that names the same
object. Inside the callee those values are exactly the identity aliases: a projection names another object, and
V5.2 lets the callee consume nothing of `p` that it did not `ODup`.)

The alternative, "every lend clears `unique`", needs no summary but makes binaries differ from today's (the code
generator keeps uniqueness across every call today), so §16 step 1 could not hold byte-identity. Decided: the
clean summary. It also turns today's unchecked assumption into a tested one (finding G4).

### 7.4 The targets of safe-ir-rules §13 item 6.3

| Target | Settled by |
|---|---|
| `OSetField`, `OSetIndex`, `OSetItemFields`, the takes | `WriteTested` (template test) or V6.2 |
| `push_at`'s list | V6.5 |
| `poke` | row `alias` on scalar items: no count slot is written; V3 keeps the index inside the list. A static `List[Int]` as the target is a question of results (§12 item 8) |
| the result of `task_slots` | V6.6: it reaches neither `poke` nor `swap_item` |
| `web_read` | row `bytes` (§5) |
| `swap_item` | row `alias`; V5.8; the old item leaves with the slot's count and the new one gains one (row) |
| `put_le64`, `put_be64`, `put_le16`, `put_range` | row `bytes`: V3 (or the template's span test) keeps the bytes inside the text, and an inline text is refused by the kept test, or cannot have the proven width. The missing writability test is finding G2: a static or another thread's text is written in place, which changes results, not memory outside the object |
| the text builders and buffer fillers | row `bytes`, behind `branch_unless_writable` |

## 8. V8: parallel units

`OParallel` occurs in the user program on native only (V1.12). A **site** is a live `OParallel` instruction in a
reached function; its result value names it. A function is a **unit** when a site names it. An
`OParallel` at a dead point or in an unreached function is not a site: it names no unit and runs nothing, and its
target is judged as any other function is when something else reaches it. For a unit `U` with
parameters `q_0, q_1, ...`: `lo = q_0`, `hi = q_1`; `U` is *keyed* at a site with `args.len() + 2 == params` and
then `rec = q_2`; the trailing parameters correspond to `args[1..]`. `U` *has an output* when its body contains a
live `unit_store` or `unit_move`; the output parameter `out` is then the one that corresponds to `args[1]`.

### 8.1 What the runtime guarantees (trusted, §12 item 3)

For a site with count `n = args[0]`, `0 <= n`: every call of the unit has `0 <= lo < hi <= n`; the ranges of the
calls of one region are pairwise disjoint; a call that returns normally is *completed*; a call that aborts or is
cancelled is not. A non-keyed site returns `r` with `0 <= r <= n` such that completed calls cover `[0, r)`. A keyed
site returns `m`, the number of records; record `s < m` was written by a completed call whose range starts where
record `s - 1`'s ends (at 0 for `s = 0`). When no region runs the site returns 0. Workers are waited for before
the site returns.

The records live in a table of the running thread's context. A region writes it from record 0 and nothing clears it:
after a keyed site it holds that site's `m` records until the same thread runs its next region, and above `m` whatever
older regions left. A site that runs no region (no worker pool, a count under the gate, no free pool, too many
arguments) returns 0 and leaves the table as it was. A site reached while a region is open is one of these, on a
worker and on the coordinator alike: there is one pool per process, its owner word is held from the take until the run
of the region returns, which is after the workers were waited for and covers the probe calls of the unit, and a
refused take makes the site store 0 without writing the argument block or the record table (`regions.zt`: `emit_take`
181-185 and 210-212, `emit_run` 339-345, 410 and 432; the site template, `codegen.zt:5124-5125` and 5147-5148; read at
722def4c). The record readers read entry `s` of the table with no test on `s`. A region is run, on the thread that
executes them, only by an `OParallel` and by what can run other code of the program or of the runtime: a call, a
closure call, a builtin that is not level A (the sorts run regions of their own). Nothing else changes the table
between two instructions of one function.

### 8.2 Rules for every unit

- **V8.1 callers.** A unit is named by no `OCall`, no `OClosure`, no function-id operand and no entry list. All
  live sites of one unit agree on keyed or not. (So §8.1 describes every execution of its body.)
- **V8.2 purity.** With *reach(U)* being `U` and every function reached from it through `OCall`, `OClosure{target}`
  and `OParallel{unit}`: no function of reach(U) has a block-0 parameter of function type, and none contains at a
  live point
  - a builtin whose row is `effectful`, has `runs_code: other`, or has `writes: alias` on a list with heap items;
  - an instruction with a result of function type that is not an `OClosure`.

  (Recomputed from the IR and the table; `Func.effects` is not read. `OClosure` is an edge because a closure value is
  how a lambda reaches the code that calls it: finding G1. By the parameter clause and the last one, every function
  value in a frame of reach(U) was made by an `OClosure` of that same function, or came to a block parameter from one.
  So an `OCallClosure`, and a builtin that calls its function-typed operands (`runs_code: operands`: a sort inside a
  callback, a loop that a lowering pass left with a closure call), run only functions of reach(U), which the other
  clauses judge. `parallel.zt` asks a narrower question, once, of the IR at the start of pass 1 (`pure_funcs`: nothing
  in `Func.effects`, no `OCallClosure`, no function value from outside, over the same three edges). The final IR
  differs from that IR in two ways, and both are admitted here. It can hold a closure call that pass 1 did not see, a
  `map` inside a callback that a pass lowered to a loop: the two clauses about function values carry the argument. And
  it can hold a site in the reach of a unit, because the units and their sites are made after the query ran: a
  callback that calls a function with a pipeline of its own (probe, §14). Such a site is sound by §8.1: reached while
  a region is open it runs no region, returns 0 and leaves the record table alone. So a worker starts nothing, and the
  inner unit runs only when its site is reached outside every region, where it is judged as any unit is. A site keeps
  the reach out of level A (V8.3). A `runs_code: runtime` row is not barred as such: what its runtime function does is
  what the row's `effect` says (§5, the `pure` rows), trusted with the table. The `alias` clause repeats what the
  `pure` column of §5 already says, on purpose: a worker that swaps an item of a list older than the region lets two
  workers free one old item. Writers of bytes and of scalar items stay allowed: what they change is results, §12 item
  8.)
- **V8.3 level.** One of:
  - *level A*: every function of reach(U) has only live instructions that are `OInt`, `OFloat`, `OBool`, `OUnit`,
    `OStr`, `OUndef`, `OArith`, `ONeg`, `ONot`, `OCompare`, `OField`, `OTag`, `OVariantField`, `OIndex`, `OCall`,
    `OInlined`, `OPack`, `OLane`, `OPairSum`, `OSelect`, `OAddOverflows`, builtins whose row says `level_a`, static
    `OConstList`, and `ODup`/`ODrop` of a static `OConstList`; and `level_b_units[U]` is false. (An `OStr` names a
    static object and no count instruction on it is allowed here, so a function that drops one is level B. `OParallel`
    is not in the list either: a reach that holds a site is level B, as in today's pass.);
  - *level B*: `level_b_units[U]` is true, the build has no guard heap, and every parameter type of `U` is
    walkable (`types.walkable`: no function type, no map inside). The list-nesting bound of today's pass is a cost
    rule and is not checked.
- **V8.4 parameters.** Every heap parameter of `U` is caller-lent, and at every site the arguments are usable
  (V5.3) and `nonneg(args[0])`.
- **V8.5 the output is only a store base.** In a unit with an output, the only use of `out` in `U` is operand 0 of
  `unit_store` or `unit_move`, in `U` itself; `out` is passed to no call. At a live point of a reached function,
  `unit_store` and `unit_move` occur only in a unit's own body, with `out` as operand 0 (a unit whose site a pass
  struck stays in the program as a function nothing reaches, and is not judged). The output is a *scalar output* when
  the item type of `ty(out)` is `Int`, `Float` or `Bool` (the types of V4.1) and a *word output* otherwise; the list
  type of a word output is not inline and its item type is a heap type (one word per slot). At a site the
  corresponding argument `args[1]` has `def` = `unfilled_list(c)` for a scalar output and `reserved_texts(c)` for a
  word output, with `c` the same value id as `args[0]`, and `args[1]` is in `unique` before the site. A value that is
  open (V4.2), reserved or gathering (V8.9) is an argument of an `OParallel` only as `args[1]` of a site whose unit
  has an output, and one value is that of at most one live site.

What level A buys (Invariant C for workers): no instruction of a level-A reach allocates or changes a count, so a
worker writes no header of a pre-region object, with the one exception of §12 item 7. What level B needs at run
time (the share walk over every heap argument but the output, the arena, SHARED tests in the code of reach(U), the
gather and clear walks) is the thread runtime's discipline and stays trusted (memory-safety §5.4, last paragraph);
V8.3 checks the three things the IR can break: the flag, the guard heap, the walkable types. V8.5 covers the one
object the walk skips.

### 8.3 Facts at a unit's entry

By V8.1 and §8.1 these hold at every point of a unit where the values are available, and the checker adds them to
Facts:

- **E1.** `lo < hi`.
- **E2.** `z <= lo` for every value `z` with `def(z)` = `OInt k`, `k <= 0`; and `ranges[lo]`, `ranges[hi]` may be
  claimed inside `[0, INT_MAX]` (an exception to I1).
- **E3.** `hi <= m` for every value `m` with `def(m)` = `len(q)`, `q` a trailing list parameter of the unit such that
  at every live site, with `x` the corresponding argument, either `measures(args[0], L)` and `same_length(L, x)` hold
  for some `L`, or `def(args[0])` is `OInt n` and `lengths[x] = n` holds at the site (pass 9 rewrites a `len` of known
  length to its constant after the units are made). (`hi <= n = len(x)`, and a list's length does not change, Lemma
  L.)

Three order rules are added to §6.1 of safe-ir-rules, for every function:

- **O7 (bounded step).** `r = wrapping_add(x, s)`, in either operand order, where the refined interval of `s` at
  the instruction is inside `[0, 1]` and a fact `x < y` is in Facts there: `x <= r` and `r <= y`. (`x < y` rules
  out the wrap.)
- **O8 (exact min, max).** `m = max(a, b)` with `b <= a` in Facts: `m <= a`. `m = min(a, b)` with `a <= b` in
  Facts: `a <= m`.
- **O9 (reflexive).** `x <= x` for every `Int` value `x`. (O6 closes over the facts and has no base case for a
  value against itself; the entry edges of the range-map and filter headers need `lo <= lo`.)

### 8.4 Stores and records

- **V8.6 stores.** `unit_store(out, i, v)` and `unit_move(out, i, v)` in a unit: `lo <= i` and `i < hi`, each by a
  fact of Facts(point), or through `offsets(i)` as V3.B does (`(sb, s)` with `lo <= sb` and `s >= 0`; `(sb, s)`
  with `sb < hi` and `s <= 0`). The builtin follows the output, and any other pairing is rejected:
  - scalar output: `unit_store`;
  - word output of a non-keyed unit: `unit_move`, which consumes `v` (V5.2). The slot owns the value, and
    `region_filled` only sets the length;
  - word output of a keyed unit: `unit_store` of a root-lent `v` (V5.6). The slot holds a word without a count
    until `region_adopt` adds one.

  (In bounds: `0 <= lo <= i < hi <= n`, and V8.5 gives `out` room for `n` words. Inside the unit's own range, so no
  other worker writes that slot. A root-lent `v` in a unit is static or hangs from a site argument, every heap
  parameter of a unit being caller-lent (V8.4); V8.12 keeps those arguments usable and whole until the slot gets
  its count. A `unit_store` of a root-lent value into the word output of a non-keyed unit would make, through
  `region_filled`, a list whose items hold no count: its drop would release the items of the source.)
- **V8.F what a call wrote.** In a unit with an output, `out` has *readings* `(d, c)`, `d` an `Int` value and `c` a
  constant, each claiming that this call has written every slot of `[lo, d + c)`. `out` is a parameter of block 0
  and is passed on no edge (V8.5), so a reading belongs to points, not to a value. A `Fill`
  whose `list` is the `out` of the unit it stands in is a *unit fill*: V4.2's demand that `list` be a parameter of
  the block does not apply to it, V4.3 does not judge it, and this rule does. Every other `Fill` in a unit is
  V4's. The readings:
  - `(lo, 0)` at every point;
  - `(done, 0)` at every point of `b` and of the blocks `b` dominates, for a `Fill{list: out, count: hi, done}` of
    `opens[b]` with `done` a parameter of `b`. The `Fill` is accepted when on every live incoming edge the image
    `e` of `done` (V4.3) is at most `d + c` for a reading `(d, c)` that `out` has at the end of the source block:
    by one of the three tests of V4.3, or because the fact `e <= d` or `e < d` is in Facts there, the edge fact
    included, and `c >= 0`;
  - `(d, c + 1)` at every point after a store `unit_store(out, i, v)` or `unit_move(out, i, v)` in its block and
    at every point of the blocks that block strictly dominates, when `out` has the reading `(d, c)` at the store
    and `offsets(i)` has `(d, c)`.

  A non-keyed unit with an output is *closed* at every live `TReturn`: `hi <= d + c` for a reading at the return,
  by a test of V4.5 with `hi` for `n`. (So a completed call wrote every slot of `[lo, hi)`: the premise of V4.10
  and of V8.10.)
  (Sound by dominance. A written slot stays written for the rest of the call, so a reading can only be lost by
  `d` changing, and the value a point sees for `d` is the one its last definition gave. For a `Fill` reading the
  last definition of `done` is the last entry into `b`, where the edge test held. For a store `S` and a point `Q`
  it dominates: `def(d)` strictly dominates `S`, so some path from the entry reaches `def(d)` without `S`; if `S`
  had not run between the last `def(d)` and `Q`, that path and the rest of the run would reach `Q` without `S`.
  So `S` ran with the `d` that `Q` sees, its reading held then, and it wrote slot `d + c`.)
- **V8.7 records.** At a live point of a reached function, `unit_record` occurs only in a keyed unit, in `U` itself,
  with operand 0 = `rec` and four more operands `(e, t, l, h)`; every path from the entry to a live `TReturn` passes
  exactly one: a forward pass carries 0 or 1 per block, 0 at the entry; a `unit_record` needs 0 and leaves 1; the live
  incoming edges of a block agree, else rejected; a live `TReturn` needs 1 (a record in a loop fails at the loop's
  header). `e` is `hi`. In a unit with an output, `def(t)` is `wrapping_sub(x, lo)` or `OArith{Sub, x, lo}` where `lo
  <= x` and `x <= hi` are in Facts and `x <= d + c` holds for a reading `(d, c)` of `out` at the record by a test of
  V4.3. (So `0 <= t`, `lo + t <= hi` and slots `[lo, lo + t)` are written.) Chain units (no output): `t`, `l`, `h` are
  any `Int`; a wrong sum is a wrong result.

### 8.5 The join

The join is the code after a site that turns its output into a list: nothing for a scalar output of a non-keyed
unit (V4.10), `region_filled` for a word output of one, and for a keyed unit a scan over the records that packs the
kept items with `region_gather`, closed by V4's `take` (scalar) or by `region_adopt` (word). Two things tie these
instructions to their site. Neither is claimed in the witness; the checker computes both.

**Bound site.** `B(point)` is a site of the function, or none. It is none at the entry of block 0; `r` after
`r = OParallel{..}`; none after an `OCall`, an `OCallClosure`, and an `OBuiltin` whose row is not `level_a` and
that is not a record reader, `region_gather`, `region_filled` or `region_adopt`; every other instruction keeps it.
At the entry of another block it is the site that all live incoming edges agree on, else none: the greatest fixed
point of one forward pass.
(When `B(P) = r`, every path to `P` ran the instruction `r`, and since its last run this thread executed nothing
that runs a region or leaves the function (§8.1). So at `P` the record table holds the records of that run, the
value `r` is its result, and no code outside the function, and no alias writer, has run since.)

**Site of a list.** For a value `u` that is open (V4.2) or gathering (V8.9), `site(u)` is a site, none, or
conflict:

- `def(u)` is `unfilled_list` or `reserved_texts`: the live site that has `u` as `args[1]`, none when there is
  none (V8.5 allows one at most);
- `def(u)` is `OSetIndex`, `OSetItemFields` or `region_gather` on `u'`: `site(u')`;
- `u` is a block parameter with a `Fill`: what `site` gives for its arguments on all live incoming edges when
  they agree, else conflict; the greatest fixed point, so a parameter that a loop feeds with itself takes the
  site of what enters the loop.

(Why `site(u) = r` and `B(P) = r` name one object. The object `u` names came from one run of an allocation,
through instructions that write in place and through edges, and the rule makes that allocation `a =
def(args[1])` of `r`. `a` dominates `r` and `r` dominates `P`, so the last run of `r` came after the last run of
`a` and took its result. An object of an earlier run of `a` could still be named after the later run only by a
`Fill` parameter of a block that dominates `a` (every instruction result derived from `a` is defined again before
its next use); such a block is entered before `a` ever ran, when no value with site `r` exists to feed it. So at
`P` the value `u` is the object the unit calls of `r`'s last run had as `out`.)

- **V8.8 record reads.** `region_start(s)`, `region_end(s)`, `region_total(s)`, `region_low(s)` and
  `region_high(s)` are accepted at a point when one of:
  - `B(point)` is a site `r` whose unit is keyed, the fact `s < r` is in Facts(point), and the refined interval of
    `s` there has a low end `>= 0`. The read is then *of site* `r`;
  - the refined interval of `s` at the point is empty: the point is not reached (safe-ir-rules §6.2). This is
    what a struck site leaves: pass 25 replaces a site it cannot keep by `OInt 0` and the join stays, with
    `s < z`, `def(z)` = `OInt 0`.

  `region_start(s)` is new: the end of record `s - 1`, or 0 for `s = 0`. Result ranges: `region_start`,
  `region_end` in `[0, LEN_HI]`. The templates test nothing. (`0 <= s < m` and the table holds the `m` records of
  `r`'s last run: the read is inside the table and returns a field of a record of this site.)
- **V8.9 reserved lists.** Let `u0 = reserved_texts(c)`. It is *ordinary*, an empty list with room as in stage 5,
  unless one of its uses is an `OParallel` argument, operand 0 of `region_filled`, `region_gather` or
  `region_adopt`, or an edge argument for a parameter that has a `Fill`. Then it is *reserved*: its list type is
  that of a word output (V8.5).
  The *gathering* values are: a reserved value; a block parameter with a `Fill` whose list type is that of a
  word output, every argument for it on a live incoming edge being gathering; the result of `region_gather` on a
  gathering value. (The item type tells a gathering parameter from an open one.) A gathering value has the fill
  state of V4.2: count `c` and done `(none, 0)` for a reserved value, the `Fill`'s for a parameter under V4.3 with
  "gathering" for "open", V4.11's for a gather result. It claims that the object has room for `count` words, that
  its length word is 0, and that every slot of `[0, d + c)` holds a word a unit call of `site(u)` stored. V4.10
  gives it no reading. Its only uses are:
  - `args[1]` of its site (a reserved value, V8.5);
  - operand 0 of `region_filled` (a reserved value, V8.10), of `region_gather` (V8.11), of `region_adopt` (V8.12);
  - an edge argument for a parameter that has a `Fill`;
  - `ODrop`. (The length word is 0, so the drop frees the object and releases no item: right for words without
    a count, a leak for values a non-keyed unit moved in.)

  No `OSetIndex`, `len`, `take` or any other use. The scalar output of a keyed site is not gathering: it is an
  open value of V4 with nothing added but V8.11.
- **V8.10 `region_filled(u0, k)`.** `u0` is a reserved value, and one of: `site(u0)` is a non-keyed site `r` and `k`
  is `r`, the same value id; `site(u0)` is none and `def(k)` is `OInt 0`. The result is an ordinary list of `k`
  items. (The completed calls cover `[0, r)` (§8.1), each wrote every slot of its range (V8.F), each slot by a
  `unit_move` that gave it an owned value (V8.6); `0 <= r <= n` and the object has room for `n` (V8.5). `r`
  dominates the instruction, so it is the result of the last run of the site, which ran on this object. Without a
  site nothing was stored, and 0 is the length the object had.)
- **V8.11 `g = region_gather(u, from, to, cnt)`.** `u` is open or gathering; `def(from)` is `region_start(s)` and
  `def(cnt)` is `region_total(s)` with the same value id `s`; V4.11's test `to <= d + c` holds for a reading of
  `u`; and one of:
  - `site(u)` is a keyed site `r`, `B(point) = r`, and both reads are of site `r` (V8.8);
  - the refined interval of `s` at the gather is empty.

  `g` has the count and the site of `u` and V4.11's readings; it is gathering when `u` is and open when `u` is.
  The template tests `0 <= cnt`, `to <=u from` and `from + cnt <=u capacity` and aborts otherwise (§16 step 4; as
  built, §16.4, by three compares that imply these).
  (Both reads ran after the last run of `r`, by the argument of V8.F, and nothing changed the table since. Record
  `s` of that run is one completed call whose range starts at `from` (§8.1) and which stored `cnt` items in slots
  `[from, from + cnt)` of its `out`, with `0 <= cnt` and `from + cnt <= n` (V8.7); `out` is this object. Whatever
  wrote the object since, a store V4.4 allows on a scalar list or an earlier gather, put an item of the same kind
  into a slot, so those slots still hold items the units stored. `to <=u from` with `0 <= from` is `0 <= to <=
  from`: the destination `[to, to + cnt)` lies inside the object and the ascending copy reads no slot it has
  written. With `[0, to)` from V4.11's test, the reading `(x, 0)` of V4.11 holds and its add does not wrap. Of
  the three tests only `to <=u from` is one no rule proves: the scan keeps "kept so far is at most the next
  record's start", which the facts cannot carry. The other two follow from §8.1 and V8.7 and are kept as a guard
  on the runtime's records.)
- **V8.12 `region_adopt(u, k)`.** `u` is gathering; `k <= d + c` holds for a reading of `u` by a test of V4.5 with
  `k` for `n`; and one of:
  - `site(u)` is a keyed site `r`, `B(point) = r`, and every heap argument of `r` but `args[1]` is usable (V5.3) and
    not holed at the point (`args[1]` is the list itself; the edge into the scan consumed it);
  - `site(u)` is none.

  A conflict or a non-keyed site is rejected. The template tests `k <=u capacity`, which is also `0 <= k`, and
  aborts otherwise. The result is an ordinary list of `k` items. (Slots `[0, d + c)` hold words the unit calls of
  `r` stored, each static or reached from an argument of the site through slots (V8.6). `B = r`: no call and no
  alias writer ran since the site, so only this function's own instructions could have cut such a word loose; a
  write consumes its base, a take leaves a hole, a drop takes the credit. A source argument that is still usable and
  whole therefore still holds every one of those objects, and `region_adopt` gives each of the first `k` slots
  its count and stores the length. With no site: V8.11 accepts a gather on this chain of values only at a point
  that is not reached, so no gather ran, every reading is 0 when the adopt runs, `k <= 0`, and the test leaves
  `k = 0`: an empty list.)

`region_filled` and `region_adopt` on any other value, and `region_gather` on a value that is neither open nor
gathering, are rejected.

The four outputs, side by side:

| Output | `args[1]` | Store in the unit | After the site |
|---|---|---|---|
| scalar, non-keyed | `unfilled_list` | `unit_store` | open; V4.10 reads `(r, 0)`, on V8.F and §8.1 |
| word, non-keyed | `reserved_texts` | `unit_move` | `region_filled(u0, r)`, V8.10 |
| scalar, keyed | `unfilled_list` | `unit_store` | open; scan with `region_gather` (V8.11); then V4's stores and `take` |
| word, keyed | `reserved_texts` | `unit_store` of a root-lent value | gathering; scan with `region_gather` (V8.11); `region_adopt` (V8.12) |

### 8.6 Comparators on worker threads

The general parallel sort runs its comparator on worker threads. It is no `OParallel`: the template picks it.

- **V8.13 worker sorts.** A value in `witness.sorts` is the result of a live `sort_by(xs, c)` with `def(c)` =
  `OClosure{target: T}`; reach(T) meets V8.2 and is level A by the instruction list of V8.3; every heap parameter
  of `T` is caller-lent. (As for a level-A unit: the comparator's code allocates nothing and changes no count,
  and the sort driver lends it items, V1.9 and §12 item 4. Until stage 6 the code generator asks `parallel.zt`
  for this on its own, through the query G1 broke.)

A rejected entry is dropped and that sort runs on the calling thread (§10). The total-order mode calls no comparator
at all. It is picked for `sort` on `List[Int]` and `List[Str]`, and for a `sort_by` whose comparator `sort_keys.zt`
reduces to a list of keys; the code generator then emits a routine from the keys and never calls the closure (read in
`sort_mode` of `parallel.zt` and `keyed_sort` of `codegen.zt`; the routine is §12 item 4). What was not read is open
point Q3.

## 9. The stage 5 premises, one by one

| safe-ir-rules §13 item 6 | Settled by |
|---|---|
| 1. counts and use after consumption; Lemma L's premise | V5 |
| 2. a view is used only while its list is neither consumed nor written | §6.7, last bullet |
| 3. in-place writes; `push_at`'s list; the targets of `poke`, `swap_item`, `put_*`, `put_range` | V6.2, V6.5, V6.6 (`task_slots`), §7.4; finding G2 for the missing writability test (`web_read` stands with it until it is read) |
| 4. `OParallel` units and remainder R1 | V8.1 to V8.13; R1 is empty after stage 6 |
| 5. coverage of `kept` and `released` | V5.K |
| 6a. V4.6, V4.8: the counted push list is unique | V6.5 |
| 6b. V4.10: the units wrote `[0, r)` | V8.F with §8.1; the output is `args[1]` of that one site (V8.5) |
| 6c. V4.11's six obligations (`0 <= n`, `0 <= from`, `0 <= to`, `from + n <= count`, `to + n <= count`, slots `[from, from + n)` written) | All under V8.11, which binds the two record reads to the site of the list. `0 <= n`, `from + n <= count`, written: V8.7 and V8.F with §8.1 (the first two also tested by the template, as a guard). `0 <= from`: §8.1 through V8.8. `0 <= to`, `to + n <= count`: the template test `to <=u from` with the ones before |
| 6d. results of `region_filled`, `region_adopt`, `region_gather` fully written | `region_filled`: V8.10. `region_adopt`: V8.12. `region_gather`: its result is never ordinary; open or gathering under V8.11, rejected on any other value |

## 10. Degrading

Composes with safe-ir-rules §11 as stage 5 built it (modes, a rebuild through the lowering passes, the
constant-time stop).

| Rejected | What comes back |
|---|---|
| `WriteUnique` (V6.2) | `WriteTested`: the test is emitted. No rebuild |
| an `unshares` entry (V6.4) | the entry is dropped; claims that leaned on it are tested again: a `WriteUnique` falls to `WriteTested`, a V6.5 or V8.5 claim that needed the value unique (`push_at`'s list, a site's output) joins `needs_rebuild` |
| a `sorts` entry (V8.13) | the entry is dropped: that sort runs on the calling thread. No rebuild |
| V5 (any clause, `lent` and `borrowed_params` included), V6.0, V6.5, V6.6, V8 (any clause), E-facts used by a V3 claim inside a unit | no test exists to restore: these join `needs_rebuild`. The whole program is built again through the lowering passes only and checked again, under the constant-time stop; a rejection of that second build is the internal error |
| a leak (V5.L) | counted; a rejection only in strict mode |

The lowering pipeline still runs `insert_rc`, and it contains no `OParallel`, no `push_at` and no take hoisted
across a loop, so the second build is checked by V5 and by V6 with every write tested. That it passes is the first
thing stage 6 measures (§15). Per-function rebuild, as memory-safety §5.4 words it ("a function that fails V5 or V6
is rebuilt from its form before the optimizing passes"), is not possible after inlining and whole-program passes:
the unit of rebuild is the program, as stage 5 decided for V1, V2 and V4. This note replaces that sentence (§17
item 3). Considered and not taken: replacing a rejected `OParallel` by `OInt 0` inside the checker (the checker
would edit instructions), and a third build path "optimized, parallel off" (no measured need).

## 11. Fixtures and mutants

As safe-ir-rules §12: `Func` values built in unit tests of `safe_ir.zt`, one per clause, rejected with exactly that
rule id, each with an accepted twin that differs in one place.

- V5.0: a `borrowed_params` entry that is no parameter of block 0 (twin: a scalar parameter of a comparator target
  listed there); a block-0 parameter in `lent`; an `OSelect` of two lists.
- V5.1: accepted only: the result of `ascii_char` passed to an owned block parameter that is returned, with a counted
  value on the other edge.
- V5.2: a drop of a value consumed by a call before it; a second drop; a drop of a caller-lent parameter without
  an `ODup`; a value passed twice to an owning call with one credit; `ODup` of a consumed fresh value.
- V5.3: a field read of a struct after its drop; a projection used after its lender was passed to an owning call;
  a projection passed to the same call that consumes its lender; a view used after its list was pushed to.
- V5.K: a kept field listed twice; a field both kept and released; a heap field in neither list; a kept value that
  is a field of another struct; a kept value that was taken from, and so un-shared, before.
- V5.4: a take from a base with two credits (`ODup(b)`, take, put-back, `ODrop(b)`, then a use of the put-back's
  result); a take from a caller-lent base after an `ODup`, with a read of the base after the put-back; a read through
  an `unwrap_or` result over the base after the take; a second take of the same field; a read of the taken field while
  it is out; an `ODup` of a holed base; a drop of a base with an item hole; a put-back at another index; an `OTake`
  put back at an equal index held in another value id; a return with a hole open; a join with a hole on one edge only;
  an `OTake` of an item that was read before a `swap_item` on a list of its type (`t` in `stale`); a drop of a base
  with a field hole while a put-back of that slot stands later in the take's block, behind an `exit` (twin: the same
  drop with the take in the block before). Accepted twins of their own: a take from a projection that holds the credit
  of an outer take (a nested update); a drop of a base with a field hole on the edge of an early return.
- V5.5: a closure whose target borrows, passed to `OCallClosure`.
- V5.6: a `lent` parameter fed by a fresh value; a `lent` parameter dropped; an owned parameter fed by a
  projection without an `ODup`; a loop whose latch passes a value it also dropped.
- V5.7: a return of a caller-lent parameter without an `ODup`; of a projection of one.
- V5.8: `x = xs[i]; old = swap_item(xs, i, v); drop old; use x`; the same with the read through a second list value of
  the same type; with the `swap_item` inside a callee; with `ODup(x)` before the swap and `ODrop(x)` before the use;
  with `x` fed to a lent block parameter that is read after the swap; with `x` lent without a credit to the callee
  that swaps; with `x` held without a credit across a builtin that calls the runtime program; with the only
  `swap_item` on that list type in the runtime program. Twins: `ODup(x)` before the swap and the use before its drop;
  `is_some(xs[i])` with no credit and no call between.
- V5.L: a fresh value never consumed (strict only); the same in `main` (accepted).
- V6: `WriteUnique` on a write to a call result; after an `ODup`; after a lend to a position whose callee dups the
  parameter; through an identity alias (`to_str`) that the callee dups; at a join with one edge not unique; on an
  `OConcat`; a write to a list after it was the default of an `unwrap_or` (G7's shape); an `unshares` entry on a
  caller-lent value that the target reads; on a value with two credits; on a value the jump passes twice; on a value
  the jump does not pass; `push_at` on a list that was duplicated; `poke` on the result of `task_slots`; that result
  passed to a call (V6.6); a write to a list after `slot_put` stored it; after it was the error operand of an `ok_or`
  (G9's shape); after it was the fallback of an `unboxed`; after `share_object`; after it was an operand of a builtin
  with a heap result whose row states no `retains`.
- V8: a unit also called by `OCall`; a unit whose callee prints; a unit that makes a closure of a function that prints
  (G1's shape); a unit whose callee calls a closure it was passed; a unit that reads a function value out of a field;
  a level-B unit whose callee calls `swap_item`, or `slot_take` (twins: a level-B unit that makes a closure and calls
  it, or hands it to `sort_by`; one whose callee calls a pure builtin of the runtime program; one whose callee holds a
  site of its own); a unit without the level-B flag whose callee holds a site; a level-A unit with an `OList`; with
  `ODup` of a non-static value; a level-B unit without its flag; with a function-typed parameter; a unit that drops a
  parameter; a unit that reads `len(out)`; an output that is not `unfilled_list(args[0])`; a store one above the
  proven index; one below `lo`; a `unit_store` of a fresh heap value; a map unit that returns with one slot unwritten;
  a latch that steps the index by two after one store; a record whose end is not `hi`; whose total is one above the
  written amount; a path with no record; with two; a record in a loop; `region_gather` whose `from` reads another
  record than its count; `region_adopt` above the done amount; `region_adopt` after the source list was dropped;
  `region_filled` with a value that is not the site's result. The store kind (V8.6): `unit_store` of a root-lent value
  into the word output of a non-keyed unit; `unit_move` in a keyed unit. The output (V8.5): one allocation as
  `args[1]` of two sites; an open list as a source argument of a site; a `reserved_texts` output for `List[Int]`.
  Record reads (V8.8): a read with a call between it and the site; after a sort; after a second site; after a
  non-keyed site; with `s < r` not in Facts; with an `s` that may be negative; at a join where one edge comes from no
  site. The gather (V8.11): a scan of list A after the site of list B (two sites over lists of one count); a call
  between the two record reads and the gather; a list parameter whose `Fill` meets two sites. Reserved lists (V8.9,
  V8.10, V8.12): `OSetIndex` and `len` on a gathering list; `region_filled` on the output of a keyed site;
  `region_filled(u0, k)` with no site and `k` not the constant 0; `region_adopt` on the output of a non-keyed site;
  `region_adopt` after a call; after a take from a site argument. Accepted twin of its own: a struck site, `OInt 0` in
  place of the `OParallel`, with its whole join left in (the scan, `region_filled(u0, 0)`, `region_adopt`). E-facts
  and O7, O8: a claim that needs `hi <= len(q)` for a parameter whose site passes another count; O7 with a step
  interval `[0, 2]`; O8 with the premise turned around. Accepted twins: the five unit shapes of §16 step 3; a list-map
  site whose count is a constant equal to the known length of its source. Worker sorts (V8.13): a `sorts` entry whose
  comparator allocates; whose comparator's callee prints; on a `sort_by` whose comparator is a block parameter.

Mutant classes for stage 6's bar and stage 11's `--ir-mutant`, each of which the named rule must reject or a suite
must catch:

| Class | Rule | Mutants (§16.6) |
|---|---|---|
| move an `ODrop` before a use of the value or of a projection of it (the early drop of the stage bar) | V5.3, V5.2 | `rc_drop_early`, `v5_3_drop_1` |
| remove an `ODup` | V5.2 at the later consume | `rc_dup_before_consume_removed`, `rc_edge_dup_removed`, `rc_entry_dup_removed`, `v5_2_drop_*` |
| add an `ODrop` | V5.2 | `rc_mode_*` (a consumed operand read as borrowed gets a drop of its own) |
| remove an `ODrop` | V5.L, strict only | `rc_edge_drop_removed`, `rc_dead_result_drop_removed`, `v5_l_drop_1` |
| add or remove a `lent` entry; add a position to `borrowed_params` | V5.6, V5.2 | `rc_lent_witness_dropped`, `rc_mode_call_flipped`, `v5_0_drop_*`, `v5_6_drop_*` |
| duplicate a `kept` entry; move one to `released`; delete a `released` entry | V5.K | `v5_k_drop_*` |
| change the index of a put-back; delete a put-back | V5.4 | `rc_take_*_widened`, `rc_later_put_back_*_widened`, `v5_4_drop_*` |
| delete a take | V5.2 at the put-back, which then consumes a value without a credit | `v5_2_drop_*` |
| add an `ODup` of a base before its take; put an `unwrap_or` over a list before an in-place write to it; add a `sorts` entry | V5.4, V6.2, V8.13 | `writes_sorts_all`, `gen_sorts_all_general`, `v5_4_drop_*`, `v8_13_drop_1` |
| set a `WriteTested` write to `WriteUnique`; add an `unshares` entry | V6.2, V6.4 | `writes_*` but `writes_sorts_all` and the four equivalents of §16.6, `gen_*`, `wasm_*`, `v6_*_drop_*`, `hand_join_unique_not_met`, `hand_clean_strike_*`, `hand_reserve_not_fresh_unique` |
| add a `print` to a unit's callee; wrap a unit's callee in a closure call; clear or set `level_b_units` | V8.2, V8.3 | `v8_2_drop_1`, `v8_3_drop_*`, `hand_v8_2_*` |
| move a `unit_store` index by one; drop a `unit_store`; change a record's end or total; swap `region_start(s)` for a constant | V8.6, V8.F, V8.7, V8.11 | `pipe_*`, `v8_6_drop_*`, `v8_f_drop_*`, `v8_7_drop_*`, `v8_11_drop_*`, `hand_bound_*` |
| swap `unit_move` and `unit_store`; put a call between a site and its scan, or between the scan and `region_adopt`; make a scan read with the index of another loop; drop the site and keep `region_filled(u0, k)` | V8.6, V8.8, V8.11, V8.12, V8.10 | `v8_8_drop_1`, `v8_9_drop_*`, `v8_10_drop_1`, `v8_12_drop_*`, `hand_v8_8_sign_unchecked`, `hand_v8_10_any_count_without_site`, `hand_v8_12_keyed_unchecked`, `hand_edge_verdict_source_claims_ignored` |

Mutants of the checker, one per clause, as in stage 5 (drop the clause, skip one incoming edge, test borrows
before the consumptions, `min` to `max` at the join, drop one strike rule of the clean summary). Mutants of the
producers: `rc.zt` (each mode flipped, the dup-before-consume removed, an edge drop removed, a put-back search
widened), `decide_writes` (each kill removed), `pipelines.zt` (a unit loop bound moved, a record field swapped),
run in strict mode over the fixed set; each is rejected or changes no binary.

As built (§16.6): `tools/mutants/ownership.jsonl` 101 checker mutants, 101 killed; `ownership_producers.jsonl`
41/45, 4 equivalent; `ownership_wasm.jsonl` 4/4. In no class row: the V5 join and its order (`hand_join_*`,
`hand_borrows_before_consumes`), V5.5 and V5.7 (`v5_5_drop_*`, `v5_7_drop_1`), and V8.1, V8.4, V8.5 (`v8_1_drop_*`,
`v8_4_drop_*`, `v8_5_drop_*`).

## 12. Outside the rules

1. **Templates**: what each row of §4 and §5 says the machine code does with counts: that a fresh-unique row returns
   an object with count 1; that a `tested` write clones a shared object and that the clone holds counts of its slots;
   the take, put-back and `ODropKeeping` templates as V5.4 and V5.K describe them, with the two facts the second
   review added: a field take leaves null exactly when no put-back of the slot follows as text in its block, and a
   put-back leaves out its store only along a chain of `WriteUnique` writes from the taken item; that a count
   instruction never frees a static object (it may write the header word); the tests §16 step 4 adds. Tested by the
   row fixtures under `--guard-heap`, `--no-opt`, the x86-64 oracle.
2. **The table** itself (memory-safety §8 item 3).
3. **The region runtime** (§8.1) and the thread runtime: SHARED marks, the share, gather and clear walks, the
   arena, adoption, who may write a SHARED header, that workers are joined before the site returns. Assembly,
   tested by the D2 stress loops, `tests/net` and `--guard-heap`.
4. **Code not made from IR**: drop routines, clone routines, thunks and box stubs (they must agree with V5.5 on who
   owns a closure's arguments), the sort drivers (they lend items to comparators, V1.9; they run a comparator on
   workers only where the template was told to, V8.13; inside a region the parallel driver is refused the pool, Q3),
   and the keyed sort routine: `sort_keys.zt` evaluates the comparator symbolically to a list of keys and the code
   generator emits the comparison from the keys, so that routine must order as the closure would.
5. **Remainder R6, record moves.** `shared_root`, `shared_wait_step` and `shared_wait_take` return what a slot of
   a task or waiter record holds, without a count and without clearing the slot; `shared_set_root`,
   `shared_wait_keep`, `shared_wait_reply` store over the slot without releasing it. The record is an `Int` in the
   IR, so no value names the slot and V5 cannot pair them. They are accepted by name and counted in the report
   (`remainder R6 <n>`); only `expand_tasks` emits them, in pairs inside one step function. Closing it would need
   the record to be a typed value; not proposed here.
6. **wasm null** (finding F9 of safe-ir-rules): address 0 is ordinary memory on wasm, and its count routines do not
   test for null. `OTake` always nulls there, so a wrong read of a hole is silent on wasm and a fault on native.
   V5.4 rejects that read on both.
7. **Text kind marks.** `len` of a `Str` (a level-A row) and three other rows may store a kind bit into the header
   of a text that is neither static nor SHARED, from a worker thread on a pre-region text in a level-A region. By
   reading it is benign: no thread changes that header's count during a level-A region and every writer ORs the
   same bit. Nothing tests it; a stress fixture is ordered (§16 step 5).
8. **Results, not memory**: what another holder reads after a `bytes` or scalar `alias` write, made by this thread or
   by a worker of a level-B region, or after a write to a static text or list (G2); a wrong sum from a chain unit's
   record; which unit's item a slot holds after a race that V8.6 rules out anyway.

## 13. Findings and open points

- **G1 (wrong output; reproduced 2026-12-15 on a build of 2f502975; fixed on main the same day, 722def4c).**
  `pure_funcs` follows only `OCall`. A lambda handed to a builtin is an `OClosure` operand, so an outer callback that
  reaches `print` through an inner lambda counts as pure and runs in a parallel region. `range(0, 2000).map(fn(x) {
  [x, x + 1].map(fn(y) { shout(y) }).sum() })` with `shout` printing: 1,093 to 1,795 lines of 4,001 under
  `--parallel-always`; the default build at 400,000 items printed 790,161 of 800,001 lines in one of two runs with
  `ZONTAN_CPUS=4`. Effects stronger than `io` would run on worker threads. Fix: `parallel.zt`'s `direct_callees`
  follows `OClosure` targets and `OParallel` units, as the code generator's own does. A compiler change on a branch of
  its own, not part of this note. V8.2 closes it for good.
- **G2.** `put_le64`, `put_be64`, `put_le16` and `put_range` have no writability test: a static text, or one
  SHARED with another thread, is written in place. In bounds, so results only; but it differs from every other
  byte writer. Proposed for stage 3's follow-up, not for stage 6. A level-B worker can reach these four through
  an effect-free std function and write bytes of a text older than the region, so the same test also decides
  whether a parallel result can depend on timing.
- **G3.** The record moves of §12 item 5.
- **G4.** The code generator keeps a value unique across every call and across a `retains` builtin operand
  (`swap_item`'s third operand), and marks a forwarded `OIndex` result unique when the stored item was. Each is an
  assumption no rule covers today. §16 step 1 moves them behind the annotation with V6 as the judge; the builds
  whose bytes change name the sites, and each is then a real aliasing bug or an equivalent difference.
- **G5.** Passes 26 to 29 run after pass 25 classified the units; nothing re-checks level A. V8.3 does, on the
  final IR.
- **G6 (by reading; no live bug found).** The record readers have no test on the index, and the record table
  keeps what the thread's last region left. A scan that ran after any other region (a call, a sort, a second site
  between the site and the scan) would read records that are not its own: a wild read past the table for a large
  index, and in a filter a gather of slots its units never wrote, which `region_adopt` would then count as
  pointers. The three join emitters put the scan right after its site with nothing between, so no build of main
  does this, and nothing checks it. V8.8, V8.11 and V8.12 do, statically, through the bound site. Two sites over
  lists of one count share the count's value id, so a template test of the index against that count would not
  tell them apart; that is why the rule is static.
- **G7 (live on main, wrong output and a use after free; found by the review, reproduced 2026-12-15 on a build of
  1e686751, optimized and `--no-opt`).** `unwrap_or(o, d)` may return `d` itself. `insert_rc` duplicates the result,
  the code generator's unique set drops only the duplicated id, and a later `OSetIndex` on `d` goes in place under the
  result: after `let y = o.unwrap_or(d); d[1] = ..`, `y[1]` reads the new item, and an item of `y` read before the
  write is freed by it. `to_str` on `Str` is the other identity alias. V6.1 strikes the operands at the builtin. Fix:
  a compiler change on a branch of its own (`alias-write`), not part of this note; merged 2026-12-17, 64664b57.
- **G8 (by reading; no live bug found).** The take templates and the un-share routine store a clone back into the
  value they were given. What `insert_rc` emits is right, but nothing checked it, and the first draft of V5.4 and
  V6.4 accepted three shapes that are not: a second credit across a take, a caller-lent base read again after its
  put-back, an `unshares` entry on a value that is used after the jump. Both rules now ask for exactly one credit
  and put the value in `stale`.
- **G9 (wrong output; found by the second review, reproduced 2026-12-17 on a build of main 722def4c, optimized and
  `--no-opt`; fixed on main the same day for `ok_or`, 64664b57).** `ok_or(o, e)` stores `e` in the payload of the
  `Result` it makes, with a count, and `insert_rc` does not consume `e`. The code generator's unique set kept `e`, so
  a later `OSetIndex` on `e` went in place under the `Err(e)`: after `let r = o.ok_or(e); e[2] = "second"`, the arm
  `Err(items) => print(items[2])` prints `second` where `c` is right. `unboxed(box, otherwise)` is the same class by
  reading: it may return `otherwise` itself with a new count. This is G7 one step further: the second name is a slot
  of the result, or the result with a count of its own. V6.1 strikes both operands through `retains` (§5). Fix: the
  error operand of `ok_or` leaves the code generators' unique set (`ir.result_may_hold`, merged with the fix of G7).
  Still open, for a branch of its own and not part of this note: `unboxed`, the heap operands of the builtins that
  call the runtime program, and `share_object`.
- **Q1 (open, for the builder).** How a closure whose target has borrowed parameters is called: `rc.zt` sets them
  for some closure targets and `tasks.zt` for step functions. V5.5 states the rule the sorts need; the builder
  reads the thunk and the step-function call before fixing the clause, and reports if a second caller kind exists.
- **Q2 (settled 2026-12-17).** A unit's reach may hold a site. The second review found one in today's final IR (§14),
  so the ban rejected real IR. The region runtime was then read: a site reached while a region is open runs none and
  returns 0 (§8.1). V8.2 admits it and V8.3 keeps such a reach out of level A.
- **Q3 (open, for the builder).** The worker side of the general sort driver in `rt.zt`. The modes were read:
  sequential, general and total order, and only the general one calls a comparator (§8.6). What a sort does when it
  starts inside a region (V8.2 lets a level-B callback sort) was read at the driver's entry only: it asks for the pool
  through the same take as a site, is refused, and returns without touching the list, and the caller that was read
  then sorts on the calling thread (`rt.zt:7275-7276` and `6708-6710`); the second caller (`rt.zt:7045`) was not read.
  The driver is read before V8.13 is built; a mode found to run IR code on a worker joins `sorts`.
- **The review (2026-12-15; one separate agent, model tier top; it read code and ran nothing).** It found the first
  drafts of V5.4, V6.4, V5.8 and V8.2 unsound (G8; a `stale` set that skipped reads with a credit, lent block
  parameters and the operands of the call that swaps; a `pure` column that let `swap_item` and the slot builtins
  into units), found G7, found four real shapes that the rules rejected (the drop of a holed base, §14; an adopt
  that asked for its own output to be usable; a constant count at a list-map site; a closure call inside a pure
  callback), and eleven gaps of wording or numbering. All are worked in. The clauses written after it (V5.4,
  V5.8, V6.1, V6.4, V6.6, V8.2, V8.13) have not been reviewed.
- **The read-back (2026-12-16, by the author, before a second review).** Three changes of substance. V5.K gives no
  credit to a stale value: without that, a base dropped while a field is out could get a credit back and be put back
  to, and the slot that V5.4 calls null would hold a stale word. `retains: yes` for `slot_put`, the boxes, the task
  closures and every operand handed to a runtime function (§5): the first table had none of them, so a list stayed
  unique after it was stored in a slot. V6.6 orders a change of the one reader of `task_slots`, because the degrade
  target keeps that reader as a call. Q3 is narrowed by a reading of the sort modes, and V8.2 no longer says that
  `parallel.zt` asks the same question.
- **The second review (2026-12-16 and 17; one separate agent, model tier top, read-only; it ran three IR dumps).** It
  read the whole note against the code. Unsound, three: `retains` stopped at the result, so `ok_or` and `unboxed` kept
  their operand unique (G9, live on main that day); the drop of a holed base trusted a slot to be null that both
  templates leave alone when a put-back stands later in the block, even a dead one (V5.4); the builtins that call the
  runtime program counted as running no code, and `W` was per program although slot lists cross (V5.8). Real IR
  rejected, three: a site in a unit's reach (V8.2, Q2); a consumed static value (V5.1); the scalar entries of
  `borrowed_params` that `insert_rc` writes for comparator targets (V5.0). Wrong facts: the put-back that emits no
  store (V5.4), an enum `OMake` of constants called fresh-unique (§4), count instructions on static objects called
  no-ops (§12 item 1), `share_object` leaving its operand unique (§5), the sentence of V8.2 about `parallel.zt`. Gaps:
  §10 had no row for V6.6 and a wrong remark on `unshares`; the meet of V5.6 read two ways; three fixtures; the keyed
  sort routine in §12 item 4; the thread of `task_spawn`'s operand. All are worked in. Four things go beyond what the
  review asked and are the author's: the value `runs_code: runtime` (the review asked for `other` on every
  runtime-call row, which V8.2 would then bar from every unit, the text routines included); `retains` read as `yes` by
  default for a heap operand of a builtin with a heap result (§5), so that the class of G7 and G9 cannot come back
  with a new row; the nulled mark on a hole, in place of a scan at the drop; every all-scalar enum `OMake` as fresh,
  not only the constant ones. It examined, and found no problem in: §6.2, §6.3, the stale clause of V5.K, the rest of
  V5.4, root-lent in V5.6, V5.8 inside one program, V6.1 but for G9, V6.3, V6.4, V6.6, the `retains` rows of the
  read-back, the `pure` column, the function-value argument of V8.2, V8.13 and §8.6. It did not check: `--no-opt`
  final IR, the contents of `borrowed_params`, the worker side of the sort driver, the users of `share_object`, V8.5
  to V8.12. What it added has had no review.

## 14. Measurements

The optimized final IR of the compiler itself (`bin/zontan ir compiler/zontan.zt --passes 30`, parallel off; by P3
this is not exactly what a build compiles): 7,699 functions; 10,369 `ODup`; 50,411 `ODrop`; 3,027 `ODropKeeping`;
878 `OTake`; 22,595 `OTakeField`; 23,537 `OSetField`; 3,875 `OSetIndex`; 13 `OSetItemFields`; 50 `OCopyItem`; 8,918
`OConcat`; 168 `OClosure`; 123 `OCallClosure`; 17,827 `OCall`; no `OParallel`; 99 distinct builtin names (`push`
15,374, `push_at` 664, `push_fields` 404, `reserve` 618, `take` 350, `drop` 85, `unwrap_or` 48, `to_str` 4,078,
`unfilled_list` 338).

- 876 of 878 `OTake` and 22,111 of 22,595 `OTakeField` are put back in the same block; 2 `OTake` (the hoisted row
  of `word_summaries`) and 484 `OTakeField` cross a block end, which is why holes are part of the edge state.
  Of the 484, 344 have a path on which the base is dropped while the field is out: a plain `ODrop`, as V5.4
  allows, never an `ODropKeeping`, never with an item hole. Besides that and the put-back, the only use of a base
  while a field is out is a read of another field: no second take, no edge argument.
- Alias-written types: the compiler's own program reaches no `swap_item`, so its `W` is empty. The final IR of
  `tests/tls/cert_file.zt` has 9 `swap_item` and 2 `OIndex` reads on a list that a swap or a slot builtin of the
  same function names: both hold no credit and are the operand of `is_some` in the same block. (Read off the dump
  by value, not by type: an `OIndex` on a list of such a type in a function without a swap is not counted.)
- 7,520 borrowed parameters over 4,577 functions; none is the operand of `ODup`, `ODrop` or a take, none is
  returned, 8 are edge arguments. So on this program every caller-lent position is clean but for what the alias
  builtins and the callees' callees add; the summary of §7.3 is expected to be cheap.

- `task_slots`: `zontan ir --runtime` prints the runtime program without the task roots, so the one reader was not
  seen in a dump. A probe of the same shape (a helper holding the search loop, called once, on a list that another
  call returns) keeps the call up to `--passes 7` and has it inlined from `--passes 8` on, that is by pass 7, which
  the runtime program runs (its list is 7 and 9 to 17). With the loop written in the calling function, the list is
  used by `index` only, before any pass.
- A site in a unit's reach: a probe whose mapped callback calls a function that sums a `map` of its own, dumped with
  `--passes 30 --parallel-always`, has the unit `map_sum_unit` calling `main.lambda1`, which calls `weight`, which
  calls a second `map_sum` that holds a `parallel` site (Q2, V8.2).
- A consumed static value: the final IR of `tests/tls/cert_file.zt` has, in `printable`, `v10 = ascii_char(v0); jump
  b4(v10)` into an owned parameter that is returned (seen by the second review; V5.1).

Not measured: anything else about V8 (the self-build has no unit); the cost of the fixed point; how many writes stay
`WriteUnique` under V6; how many level-B units hold a closure call or a sort in their reach (V8.2). They are the first
measurements of §16.

## 15. Bars

- Zero strict rejections over the stage 5 measurement set: the 10,497 builds, the native self-build in report
  mode, the strict golden (1,239), and the D2 suites with parallel on; R1 reads 0 in every report and R6 is
  reported.
- The lowering-only build passes V5 and V6 on the same set (the degrade target is sound).
- §16 step 1 changes no binary, except at the sites finding G4 names, each explained.
- Mutants: every class of §11 rejected or caught; the stage bar "mutants of `rc.zt` that drop early are rejected"
  is the first row.
- Build time: stage 6's share at most **1.03x** of the self-build on the Ubuntu host, peak within +2%. The shared
  bar is +10% for stages 5, 6 and 7 against the self-build before stage 5; stage 7 took 1.011x and stage 5's own
  bar is 1.05x (its measured number is re-read when it merges; memory-safety §5.5.1 planned about 1.027x for stage
  6). If missed: profile first; then the entry states become claims that `insert_rc` writes and the checker tests
  in one pass, in place of the fixed point of §6.5.
- D2's bars are measured again after §16 steps 3 and 4 (the unit shapes and the join tests change code in every
  parallel filter); a miss goes to the user with its cause.

## 16. Compiler work this note orders

In this order, each a step with its own verify, after stage 5 merges (the checker extends `safe_ir.zt`):

1. **`decide_writes` and the annotation.** `writes`, `unshares`, `lent` and `sorts` in the witness; both code
   generators obey, lose their unique sets and the `unique` import, and no longer ask `parallel.zt` which comparators
   may run on workers. `decide_writes` strikes the operands of an alias row and of a `retains: yes` entry, as the
   fixes of G7 and G9 do (a row that the merged fixes do not strike yet changes bytes, and is named as the sites of G4
   are). The put-back's choice to leave out its store reads `writes` (V5.4). Bar: byte-identical binaries against a
   base that has those two fixes (G4 excepted). No rule yet.
2. **The table columns** of §5 in `safe_builtins.zt`, and `rc.zt`, `parallel.zt` and the forwarding lists reading
   them. Bar: byte-identical.
3. **Unit shapes** in `pipelines.zt` so that V8 accepts them: the filter unit carries its store index `w` (from
   `lo`, stepped by `wrapping_add(w, select(keep, 1, 0))`) and records `wrapping_sub(w, lo)`; the scan reads
   `region_start(s)` in the same block as its `region_gather` (the carried end stays for the resume index); the
   five shapes (list map, range map, packed filter, chain ending in `len`, chain ending in `sum`) are the accepted
   twins of §11. `decide_checks` writes the `opens` of V8.F (the unit fills), the `opens` of the scan's header
   and exit blocks for their gathering parameters (V8.9), and the order claims the shapes need (for the filter
   unit's header: `lo <= w`, `w <= index`, `w <= hi`; for the map unit's exit block: `hi <= index`; for the body
   of every scan: `s < r`, with `ranges[s]` starting at 0, which is also what makes a struck site's scan body a
   point that is not reached). No pass may put a call or a builtin that is not level A between a site and the end
   of its join.
4. **Templates at the join**: the new reader `region_start`; the three tests of `region_gather` (`0 <= cnt`,
   `to <=u from`, `from + cnt <=u capacity`); `k <=u capacity` in `region_filled` and `region_adopt`. Each runs
   once per record or per region. The readers get no test on the record index: V8.8 is static (finding G6). Two
   of these tests carry a rule: `to <=u from` (V8.11) and, in `region_adopt`, `0 <= k` (V8.12). The others follow
   from §8.1 and the rules and are kept as a guard on the runtime's records.
5. **The rules**: V5, V6, V8, E1 to E3, O7 to O9 in `safe_ir.zt`; the fixtures; `needs_rebuild` extended; the stress
   fixture of §12 item 7; the report's `leaked` and `R6` counts; `finished_problem` in `lib/runtime.zt` searches the
   task table in its own body (V6.6).
6. **Measurements and mutants** (§15), then the as-built section in memory-safety §5.4. Done 2026-12-18 (§16.6).

The fixes of G1, of G7 and of G9 for `ok_or` are merged (64664b57). The rest of G9's class (`unboxed`, the operands
handed to the runtime program, `share_object`) does not wait for any of this.

### 16.1 Step 1: what the reading of the code generators settled (2026-12-17)

Read on main 83d3b337 before the first edit. The code generators' unique set is not only `unique.zt`: each one keeps
a set of its own inside a block, and the two sets differ. These are the builder's decisions; none adds a rule.

- **Two transfer functions, as today.** Across blocks, `decide_writes` runs `unique.zt`'s fixed point (its sources:
  the results of `OSetIndex`, `OSetItemFields`, `OSetField`, `OCopyItem`, the base of a take, an `unshares` entry).
  Inside a block it runs the code generators' richer set, from the block's entry set: in addition the results of
  `OMake` (not when `ir.static_enum_words` gives words), `OTuple`, `OList`, `OConstList` (not a static list,
  `ir.static_constant_lists`), and on the native target only the results of `push_at` and `reserve` (the wasm
  templates do not mark them; whether wasm's `reserve` returns a shared list as it is was not read, so the table
  stays per target: `decide_writes(program, native, user)`). The cross-block sources are a subset of the in-block
  ones, so an entry set never claims what the block's own walk would not.
- **One strike function for both walks**: `ODup` (also of a static list: such a value is never in the set), the
  operands of `ir.result_may_hold` (the merged fixes of G7 and G9), the `retains: yes` entries of §5 including its
  default (a heap operand of a builtin with a heap result, but `swap_item`'s operand 0; every heap operand of a
  builtin lowered to a runtime-program call, `ir.runtime_routines` and the builtins renamed to them), and the borrow
  operands of `OCall` and `OParallel` at positions that are not clean (V6.3, a fixed point over the program inside
  `decide_writes`; an identity alias handed to `OCallClosure` or captured by `OClosure` strikes its position, Q1).
  The strikes run whether or not the code generator later skips the instruction as pure with an unused result.
- **G4.** A forwarded `OIndex` is no source: the native set marked its result unique when the stored item was, and
  that test reads the register allocation (`fg.forwarded`), which no pass before the code generator can see. The
  calls and the defaulted `retains` rows are the other G4 sites.
- **`unshares[b]` lists only what the template un-shares**: `unique.zt`'s list for `b` less the values already in
  the in-block set at the end of `b` (the code generators skipped those, `make_unique` returning early). The
  register allocator's `jump_keeps_scratch` and `regalloc_check`'s early-free test read this list. Where every entry
  of a block was already unique, the jump no longer counts as one that calls code: an allocation difference, named
  with the builds.
- **Readers.** `OSetField`, `OSetIndex`, `OSetItemFields`: test iff not `WriteUnique` (native `set_index` after a take
  of the same slot does not read the entry, as today). The takes: no un-share test iff `WriteUnique` (an
  already-unique base). Native `in_place` (from a `WriteUnique` `OSetField`) and `maybe_moved` (a take that was not
  `WriteUnique`) are derived from `writes`, so the put-back's choice (V5.4) reads the table.
- **`sorts`**: the `sort_by` results that `parallel.sort_mode` with `sort_comparators` gives `SORT_GENERAL`. The code
  generator's mode becomes: keyed comparator, total; listed, general; else sequential. Its `has_parallel_sites`
  reads `sorts`; `zontan.zt`'s `has_parallel_site`, which picks the runtime before the tables exist, keeps asking
  `parallel.zt` (it is no code generator, and gives the same answer by construction).
- **`lent`**: `insert_rc` writes the parameters of blocks other than 0 that `borrowed_values` marks borrowed, after
  its block splits. The passes after it (`settle_parallel_sites`, 26 to 29, `decide_checks`) neither add nor renumber
  block parameters; `decide_checks` copies the field as it copies `view_params`.
- **Module.** `unique.zt` becomes `writes.zt` (module `writes`, `pub fn decide_writes`), called after `decide_checks`
  on the user and the runtime program at both of its call sites in `zontan.zt`.
- **Verify by variants.** V1: the tables with today's decisions (old allocator list, the forwarded-`OIndex` source
  computed in the code generator, no new strike) must be byte-identical to 83d3b337. Then one class at a time, each
  variant against the one before (`zt-byte-identity` takes two compilers): forwarded `OIndex`, the allocator list,
  the `retains` strikes, the clean positions. Each class's builds are listed here with the sites.

**As built (2026-12-17).** Counts are of the 5,817 builds of `zt-byte-identity` with goldens (three targets, opt,
no-opt, `--parallel-always`, wasm, web, engine, 200 fuzz programs); 80 are refused by both sides in every run.

| Variant | Against | Identical | Different | Sites | Verdict |
|---|---|---|---|---|---|
| V1: the tables, today's decisions | 83d3b337 | 5,737 | 0 | none | the tables carry exactly the old decisions |
| V2: forwarded `OIndex` is no source | V1 | 5,716 | 21 (7 programs x 3 targets) | `tests/native`: opt `main` of `forwarding`, `updates`, `rc_sharing`; `rows` `cubes`; `step20` `bump_first`; no-opt `forwarding` `bump_twice`, `updates` `shift_all`. Each a field write to an item read back from a slot right after it was stored there, from the register | G4 as named above: the template now tests the count where the set trusted the register; no aliasing bug (the item had count 1 and the slot was its only holder), the cost is one test and a stub per such write |
| V3: the allocator reads `unshares` | V2 | 4,216 | 1,521 | register allocation only. Functions that differ on macOS arm64: `runtime.sort_words` (338 builds), `sha512_reference`, `sha256_reference`, `sha1_reference`, `md5_reference` (74 each), `main` (60), `read_code_lengths`, `code_lengths` (8), `compile`, `byte_set_words` (5), and 10 others once or twice (`advance` of `nbody` no-opt: two registers swapped, three moves added) | the jump whose entries were all already unique no longer counts as calling code; no change of meaning. Most builds differ because the runtime's `sort_words` and the std hash references sit in many of them |
| V4: the `retains` strikes | V3 | 5,674 | 63 | fuzz programs only (opt 110, 144, 182, 188; no-opt 7, 25, 35, 36, 95, 127, 135, 144, 166, 182, 188; three targets, and their share-only builds), `main` only. Traced: fuzz 110, `map(xs, f)` strikes `xs` by the heap-result default; `xs` then enters a loop whose `set_index` is tested. The others were not traced one by one | cautious default rows, no aliasing bug found: `map` keeps no count of its list. The rows `ir.result_may_hold` already held (`ok_or`, `unboxed`, `command`, `slot_put`, `keep_boxed`, `swap_item`) were struck before V4 |
| V5: clean positions | V4 | 5,737 | 0 | none | every lend in the corpus is to a clean position; self-build 9.22 to 9.26 s (macOS arm64, three runs each) |

Built as: one strike function `struck` in `writes.zt` for both walks (`ODup`, the kept fields of `ODropKeeping`, the
alias rows `unwrap_or` and `to_str` on `Str`, the `retains` entries, and the borrow operands of `OCall` and
`OParallel` at positions that are not clean). The in-block walk now strikes the kept fields of `ODropKeeping` as the
cross-block walk did; V4's count includes it. The stated `retains` rows are written out in `writes.zt` next to
`ir.result_may_hold`, which `rc.zt` still reads; step 2 moves both to the table of `safe_builtins.zt`. The other
runtime-call builtins of `zontan.zt` (its `OptionalRoot` rows) are not in
`ir.runtime_routines`; nearly all have heap results, so the default strikes their heap operands, and step 2 names
them in the table. `codegen.zt` keeps no unique set and no `writes` import; `grep unique compiler/codegen.zt` finds
only `writes_unique` and a local name.

### 16.2 Step 2: what the reading of the readers settled (2026-12-17)

Read on `memsafe-s6` 1a528847 before the first edit. None of these adds a rule.

- **Encoding.** The columns are extras of the existing rows, after the `|` of the last field: `consume=P,..`,
  `writes=P:KIND` (repeatable), `retains=P,..`, `result=fresh-unique`, `result=static`, `alias=P,..` (the result may
  be the operand itself), `part=P,..` (the result may be a part of the operand), `pure`, `level_a`,
  `runs=operands|runtime|other`, `lent=P`. A row without them is the default row of §5. `unwrap_or`'s `alias(0, 1)`
  is `alias=1; part=0`: the template returns operand 1 or the payload of operand 0. V6.1 strikes both kinds; `rc.zt`
  reads only `alias`, as `ir.result_may_be` did.
- **Lookup.** The table is parsed once per program into `IrProgram.builtin_table` (rows by name), set where `lower.zt`
  builds the program and in the bare program of the tests. Every reader has the program; parsing per query costs
  seconds of self-build. Rows of one name and arity agree on every column but `alias` and `part`, which are read from
  the first row whose operands fit, `Str` there meaning a text and not `Bytes`; `to_str` gets a `Str` row before its
  `T` row. A test holds the agreement.
- **Readers, as built in this step.** `rc.zt`: `builtin_consumes` reads `consume` (the borrow of `push`'s item on an
  inline list stays in `inst_modes`, which knows the inline lists); `is_projection` reads `alias`; the `ascii_char`
  exemption reads `result=static`; the operands that `insert_rc` counts as consumed because the template keeps them
  (`ir.result_may_hold`) read `alias` and the stated `retains`. `writes.zt`: the strikes read `alias`, `part`, the
  stated `retains` (a row that states `retains` replaces the default, as `swap_item`'s list operand needs),
  `runs=runtime` (all heap operands) and the default. `parallel.zt`: `level_a_op` reads `level_a`; `deep_equal` and
  `deep_not_equal` get rows, since `parallel.zt` sees them before `legalize.zt` rewrites them. `codegen.zt`: an
  instruction clobbers remembered stores when a `writes` entry is `bytes` or `alias`. `ir.result_may_be`,
  `ir.result_may_hold`, `runtime_routines` as a strike source, `level_a_builtins`, `builtin_consumes`' list,
  `stores_second_operand`, `keeps_first_operand`, `alias_operands`, `writes_builder` and `writes_buffer` go;
  `runtime_routines` stays as the list of what `zontan.zt` roots and the templates call.
- **Not read yet.** `effect`, `runs` other than `runtime`, and `lent` are data for the checker (V8.2, V8.13, V1.9,
  step 5). Only the `level_a` rows say `pure` in this step: the transcription of the other `pure` rows from
  `stdlib.zt` is §17 item 7, and `effectful` is the safe default meanwhile. `parallel.pure_funcs` keeps reading the
  functions' `uses`. The in-block sources of `decide_writes` (`push_at` and `reserve` on the native target) stay a
  choice of the code generators (§16.1), not a reading of `result=fresh-unique`, which more rows carry. The
  `OptionalRoot` builtins of `zontan.zt` outside `runtime_routines` get `runs=runtime` in §17 item 7's review.
- **Where the readers and the table differ today**, each a variant measured against the step 1 head like §16.1's:
  `insert_rc` gains `share_object`, `task_spawn`, `connection_task` and `unit_store` as keeping their operand (the
  stated `retains` rows `ir.result_may_hold` did not list; the `shared_*` rows already consume theirs); `bytes_set`
  leaves the clobber list (its `writes` is `tested` on a `Bytes` operand it consumes, and no list item lives in a
  `Bytes` buffer). Everything else must be byte-identical.

**As built (2026-12-17).** Counts are of the same 5,817 builds as §16.1; 80 are refused by both sides in every run.

| Variant | Against | Identical | Different | Sites | Verdict |
|---|---|---|---|---|---|
| W1 (e8d91df2): the columns and all the readers above | V5 | 5,584 | 153 | the first function that differs is `filter_each_unit` or `filter_each` in every program: either the item got an inc after its load and a dec after the store (fuzz programs, `sort_structs`, `archives`, `child_pipes`, `closures`), or the unit lost its borrowed source parameter and `settle_parallel_sites` made the site sequential (the three filters of `std.flags`' `parse`) | one cause, a fault of W1: `insert_rc` counted `unit_store`'s stated `retains` as a kept operand. Program output did not change; the cost was a count pair per item, or a filter that no longer ran on workers |
| W1a (a408e079): no kept operand from a level A row | V5 | 5,737 | 0 | none | the bar of this step is met |

- **Correction to the list above: `unit_store` does not join the kept operands of `insert_rc`.** The kept rule is for
  a template that keeps the word together with a count: the parameter must then be owned. The word `unit_store`
  writes is root-lent and has no count yet (V8.6); `region_adopt` adds the counts of the whole region (V8.12). A
  level A row cannot take a count, so whatever it retains is such a word, and `rc.retained_past_regions` gives
  nothing for it. `decide_writes` still strikes the operand: the slot is a second holder. A test in `rc.zt` holds
  both sides (`unit_store` leaves its parameter borrowed, `keep_boxed` does not).
- **The other named differences change no build**: `share_object`, `task_spawn` and `connection_task` now kept by
  `insert_rc`; `bytes_set` off the code generator's clobber list.
- **A third forwarding list.** `cse.zt`'s `is_clobber` had its own copy of the names, which the list above did not
  name; it reads `safe_builtins.writes_memory` too. Against the table, both old lists lacked `sys_terminal` (writes
  operand 2) and `web_read` (operand 0), which write bytes: a load kept across either call could have been stale. No
  build of the corpus had such a load, so this closes a gap and changes no bytes.
- **`command` states `retains=1`**, which §5 does not list: `ir.result_may_hold` held it (the command keeps its
  argument list), and leaving it out would reopen the live bug fixed with G9.
- **Lookup by arity.** `ownership_row(table, name, arity)` falls back to the default row; `decide_writes` filters
  every stated `retains` position by heap type.
- **Cost.** Self-build on macOS arm64, three runs each: V5 9.40, 9.54, 9.60 s; W1a 9.43, 9.59, 9.50 s. The parsed
  table has no measurable cost.

### 16.3 Step 3: what the reading of `pipelines.zt` settled (2026-12-17)

Read on `memsafe-s6` 20156b96 before the first edit, with the final IR of one program holding the shapes (`zontan ir
--witness --parallel-always`: a list map, a range map, a packed filter over `Int`, a filter over `Str`, a map to
`Str`, a chain ending in `len`, one ending in `sum`). None of these adds a rule.

- **Only the filter changes.** What each shape needs of §8 and what its final IR has today:

  | Shape | Unit | Join |
  |---|---|---|
  | list map, scalar or word | stores at the loop index `i`, from `max(lo, 0)`, up to `min(hi, len)`: V8.6 and V8.F hold through O5, O8, E2 and E3. No change | scalar: none; word: `region_filled(u0, r)`. No change |
  | range map | stores at `i`, from `lo` to `hi`: the exit edge gives `hi <= i`. No change | none |
  | filter, scalar or word | stores at `wrapping_add(lo, kept)`, `kept` counted from 0: no fact reaches that index, so V8.6 and V8.F fail. **Changes** | the gather's `from` is the end carried from the record before, a block parameter: V8.11 fails. **Changes** |
  | chain ending in `len` or `sum` | no output; one record on every path, its end is `hi` (the `sum` unit's two ways meet in the recording block). No change | reads records at `s < r` with `s >= 0`, also after the overflow exits. No gather. No change |

- **The filter unit.** The second loop value becomes the store index `w`: from `lo`, stored at directly, stepped by
  `wrapping_add(w, select(keep, 1, 0))`; the record's total is `wrapping_sub(w, lo)`. The facts are then inductive at
  the loop header: `lo <= w` (O9 at the entry, O7 at the latch), `w <= i` (O5 at the entry; at the latch `w <= i <
  i + 1` and O7), `w <= hi` (E1 at the entry; `i < hi` in the body and O7). The fill `{out, hi, done: w}` steps by
  the third test of V4.3. The body loses the add before the store.
- **Two loops, not one.** The loop-splitting pass leaves every list unit as two loops, the second entered with both
  loop values of the first. So the claims stand at two headers, and the edge between them passes `w` for `w`. The
  shape survives the passes after `fuse_pipelines`; inlining puts the callback's body inside the loop.
- **The scan.** `from` is `region_start(s)`, read in the block of the gather; the carried end stays, because the
  resumed loop starts at it.
- **`region_start` comes with this step, not with step 4**, since the scan reads it. Its value is the end of record
  `s - 1`, or 0 for `s = 0`: it is no field of a record, so it does not join `parallel.region_records()` (whose
  positions are the field offsets) and gets a template of its own, a test of `s` against 0 and one load. It needs a row
  in `safe_builtins.zt` (as `region_end`, range `0..LEN_HI`), the range in `bounds.zt`, and its name among the
  builtins `codegen.zt` lowers; x86-64 translates the arm64 template. No optimizing pass names the record readers, so
  none treats them as pure, merges or moves them; that must hold for `region_start` too. Step 4 keeps the tests of
  `region_gather`, `region_filled` and `region_adopt`.
- **The claims move to step 5.** The list above lets `decide_checks` write the unit fills, the fills of gathering
  lists and the new orders in this step. The checker of stage 5 rejects all three: V4.2 wants the list of a `Fill` to
  be a parameter of its block (`out` is one of block 0), V4.3 wants the argument open (a `reserved_texts` list is
  not), and O2 has no O7 to O9 nor E1 to E3. Written now, every strict build of a parallel filter or map would fail
  and every other one would be rebuilt without the optimizing passes. Stage 5 had the same order: the rule first, its
  producer after. So step 5 adds the rules, then the producer, and this step writes no claim.
- **What the producer will owe** (for step 5): `decide.zt` follows `unfilled_list` only, so it needs the reserved
  lists of V8.9, and must leave an ordinary `reserved_texts` alone (the sequential `map` to texts pushes into one);
  `out` as the list of a fill; and the three orders at both headers, as candidates struck until they are inductive,
  as `fill_claims` does. `bounds.at_most_bounds` learns from branches only and cannot find them.

**Verify.** Against W1a: only builds that hold a parallel filter may change, on the three native targets; every wasm,
web and engine build and every build without the optimizing passes must be identical. The differing functions must be
`filter_each_unit`, the scan of `filter_each` (or the function it was inlined in), and nothing else, named per class
as in §16.1. Then the golden with `--parallel-always`, strict mode, and the Ubuntu verify. The time of the parallel
filters is measured once, after step 4 (§15).

**As built (2026-12-17).** The two shapes are as above; no rule of §8 and no row other than `region_start`'s changed.

- `filter_unit_func` carries the store index from `lo`, stores at it and records `wrapping_sub(w, lo)`; both loops
  of the final IR enter and pass `w` as the second bullet says. `filter_join` gathers from `region_start(s)`; the
  carried end stays. Two unit tests in `pipelines.zt` hold the shape, for an `Int` and a `Str` list.
- `region_start` is a template of its own in `codegen.zt`: 0 without a pool or for `s = 0`, else the first field of
  record `s - 1`. The scan's witness gains its range, `0..LEN_HI`. No claim is written.
- Byte identity W1a against this step, 5,817 builds: 5,185 identical, 80 refused by both, 552 different. Every build
  without the optimizing passes and every wasm, web and engine build is identical; the 552 are 181 optimized and 3
  `--parallel-always` builds on each of the three native targets.
- On both arm64 targets the differing functions are `filter_each_unit` and `filter_each` and nothing else. On x86-64
  755 more names differ, in two classes that are not this step's code: padding before loop heads, which moves with every
  address, and the register map, which `x64_translate.choose_homes` picks from the use counts of the whole program
  (35 programs change map). With the map fixed in both compilers, those 35 programs differ in the same two
  functions only, padding aside.
- One golden changed, `witness_forms_ir`: two `region_start` lines and renumbered values.
- `tools/mutants/region.jsonl` has three new mutants: `region_start` reading its own record, the unit recording its
  store index, the unit storing from 0. They and `filter_gather_off_by_one` are killed by the stress check (macOS).

### 16.4 Step 4: what the reading of the join templates settled (2026-12-17)

Read on `memsafe-s6` a7f46520 before the first edit. None of these adds a rule.

- **How a failed test aborts.** With the trap the runtime's own internal tests use (`trap_if_shared`,
  `trap_if_negative`: `brk`, which is `ud2` on x86-64). A failed test means a wrong record or a wrong compiler, never
  a wrong program, so there is no message, no source position and no resumption: the process dies of a signal before
  the template writes.
- **`region_gather`.** The tests are `to <=u from`, `from <=u capacity` and `cnt <=u capacity - from`, in this order,
  before the copy and also when nothing is to be copied. They are three compares, as ordered, and imply the three of
  item 4. `0 <= cnt` and `from + cnt <=u capacity` as two tests let a negative `from` through when the sum wraps
  (`from = -1`, `cnt = 1`); no rule relies on the template for `0 <= from`, but the guard on the records should not
  have that hole.
- **`region_filled` and `region_adopt`.** One test, `k <=u capacity`. In `region_adopt` it stands before the counts
  are added, which would already walk `k` slots.
- **The capacity** is in words, read from the size class in the header, as `push` reads it. It is the room of the
  block, at or above the `n` the list was asked for: the tests keep every access inside the object, they do not test
  against `n`.
- **The fixtures** are mutants of the three templates that spoil an operand between its load and the tests
  (`tools/mutants/join_traps.jsonl`), with -1 and with the first value past the limit. The test check fails only when
  the program dies of the trap, so "killed" means that the template refused the operand, and a wrong result or a
  fault of the memory system counts as survived. Bad operands passed by `pipelines.zt` do not do: the checker of
  stage 5 rejects most of them (V4.4) and the program is built again without the optimizing passes, so the template
  never runs.

**Verify.** Against step 3: only optimized and `--parallel-always` native builds that hold a parallel filter or a
parallel map to a word list may change; the differing functions are those that hold one of the three templates. Then
the golden, the time of the parallel filters against the compiler before step 3 (§15), and the Ubuntu verify.

**As built (2026-12-17).** The tests are as above; no rule of §8 and no row changed.

- `trap_above` (one compare, one trap) serves all five tests; `region_filled` and `region_adopt` share
  `trap_above_capacity`. The compiler builds itself to a fixed point.
- The nine mutants of `join_traps.jsonl` are killed by the trap on macOS arm64 and, built on the Mac and run natively,
  on Linux x86-64. With the trap taken out of `trap_above` none dies of it; on x86-64 six then fault, two exit 0
  and one exits 1.
- Byte identity step 3 against this step, 5,817 builds: 4,909 identical, 80 refused by both, 828 different, all of
  them optimized or `--parallel-always` native builds, the same 276 on each of the three targets. On both arm64
  targets the differing functions are `filter_each` and `map_each` and nothing else. On x86-64 the functions were not
  compared one by one (§16.3 says what moves there).
- macOS golden 1,285 passed, 0 failed. Ubuntu verify ok at 64a4ae9d (native and noopt golden 886, wasm golden 518,
  fuzz 1 to 5 with 0 mismatched, stage2 == stage3).
- **Time of steps 3 and 4 together** (§15), a408e079 against this step, linux-arm64 in Docker on the Mac, best of
  21 or 31 runs, five batches in both orders, mean of the ratios; peaks equal on every row:

  | Program | `ZONTAN_CPUS=1` | `ZONTAN_CPUS=4` |
  |---|---|---|
  | stats (filter, maps) | 1.004x | 0.998x |
  | sort_structs | 1.002x | 1.006x |
  | ledger | 0.994x | 1.001x |
  | report (one batch) | 0.999x | 0.990x |

  Single batches range from 0.95x to 1.04x, so the table shows no cost above the noise and cannot show one below
  about 1%. Stats runs 1.7x faster at 4 CPUs than at 1 (bar 1.5x). `pipeline` has the same binary as before step 3.
  No other goal-4 program changed its binary, so D2's other rows were not measured again.

### 16.5 Step 5: what the reading of the checker settled (2026-12-17)

Read on `memsafe-s6` a624261b before the first edit: `safe_ir.zt` (entry, degrading, the V1 and V2 passes), the
ownership columns, `static_constant_lists`, and for Q1 the closure thunks and `tasks.zt`. Three cuts, each with its
fixtures and a commit: V5, then V6, then V8 with E1 to E3, O7 to O9 and the producer.

- **A pass of its own.** The ownership rules run in `settled`, after `check_view` and only when it found nothing: a
  round that drops a claim is checked again first, and a round that asks for a rebuild does not need them. The stage 5
  fixtures keep calling `check_view`, so none of them has to balance its counts.
- **The state** holds only what differs from the class: the values with at least one credit, the open holes, the stale
  values. An edge keeps an entry when the block that defines the value strictly dominates the target. The target's own
  parameters, and values a loop defines again, therefore never carry anything round the loop. Problems are kept per
  block and replaced at every visit; the last visit of a block saw its stable entry state, so this is the last pass
  of §6.5 without running it.
- **Correction to §4: `OTag` borrows.** The table lists `OTag` among the rows without a heap operand. It reads the
  header of an enum value, so a tag read after the drop would be a use after free that no rule sees. The operand must
  be usable (V5.3).
- **Correction to V5.4 and V5.6: a hole does not name the taken value.** The meet compared `t` too, and that rejected 20
  joins of the compiler's own final IR: one arm passes on the value it took, the other a value it made from it, and
  both leave the same slot of the same base open. The slot is what Invariant C leaves out of its sum; the count that
  moved out of it is a credit of `t`, which the state carries by itself, and no clause reads `t` from the hole. So a
  hole is the base, the slot (or the index value) and the nulled mark, and the meet compares those three.
- **A base has at most one hole**, because a holed base cannot be taken from again (V5.4).
- **`W` (V5.8)** is built from every function of the two programs, live and reached or not: a superset, so it can only
  reject more. Types are paired by what they print as.
- **V5.K for an enum** is tested where V2.2 knows the variant; the stale clause and the credits are in the V5 pass.
- **Q1, settled.** A closure with borrowed parameters is called in one way only, by the sorts: `rc.zt` borrows
  the parameters of a comparator only when every use of the closure is operand 1 of `sort_by`, and the thunk a closure call reaches gives its target owned
  arguments. `tasks.zt` borrows every parameter of its step and seed functions, but those are no closure targets: the
  templates of `shared_enter` and `shared_discard` call them by function id. So V5.5 stands as written, and needs one
  more clause for the function ids, which the note did not have:
- **V5.5, function ids.** For a function-id operand with the shape `enter`, the heap parameter that receives operand
  `k` is in the function's `borrowed_params` exactly when the row does not consume operand `k`. A function that
  nothing in the IR calls but the machine code around it (`main`, the tests, the hooks, the web entries, the roots)
  has no heap parameter in `borrowed_params`. (Without this, a step function that owns its parameter would release the
  caller's count.)
- **Rule ids of the fixtures.** The drop of a `lent` parameter is listed under V5.6; it is the consume of a value
  without a credit and is rejected as V5.2. A return with an open hole is V5.4.
- **`exit_drops` (pass 27) and `ODropKeeping`.** The pass removed a drop that keeps fields like a plain drop, but the
  kept fields take their count from it (`drop_keeping` folds `dup f; drop v` into it). With the drop gone, a kept
  field is consumed later without a credit (V5.2, 142 places in `main`: an `Err` made from a field of a value that
  `main` drops on its way out). The pass now puts one `ODup` per kept field in place of the drop, the inverse of
  `drop_keeping`: the container leaks at exit as before, and each kept field holds the count it was promised. This
  changes `main` in the builds where such a drop sits on a straight path to the exit.
- **V5.4, another item while an item is out.** A take of row `i` hoisted over an inner loop leaves the hole open
  while the loop reads row `i - 1`. `OIndex { b, y }` is allowed while `b` has its item at `x` out when Facts at that
  point give `y < x` or `x < y` (strict, the `derives` of the order claims); its result is then not covered by the
  hole, so it is usable as a projection of `b`. Sound because another index is another slot: Invariant C leaves only
  slot `x` out of the sum, and slot `y` still holds its count. Two SSA values in a strict order at the definition of
  the result keep it wherever the result is used, since every use is dominated by that definition. Nothing else
  changes: the same index value, or one Facts cannot place, is still a V5.4 rejection.
- **V5.4, the length while an item is out.** `len` of the base is allowed too (tests/native/rows.zt reads `t.len()`
  inside the loop that writes row `i`): it reads the length word of the list header, which a take never changes.
  Any other builtin on the base, `list_capacity` included, is still a V5.4 rejection.
- **V5 as built.** Strict probe over every program with a `main` in tests/tls, tests/native and bench/perf, default,
  `--no-opt` and `--parallel-always`: 1,219 built, 0 V5 lines (the 17 refused are the bench/perf/x509 and rsa size
  files, which import a module that does not exist). Strict self-build: 0 rejected, 0 leaked, bytes equal to the
  default build; stage2 == stage3. `safe_ir.zt` 176 tests. Golden on macOS 1,286 passed. Byte identity against
  step 4: 5,382 of 5,817 equal, 355 different, and on macOS arm64 every difference is in `main` (118 builds, the
  `exit_drops` change). Ubuntu verify ok.
- **The index of an item hole keeps its name across an edge** while that name still reaches the target (the block
  that defines it strictly dominates the target). Before, the slot was renamed to the parameter it was passed to,
  and a counter that started at the slot's value took over the hole; the put-back with the original index was then
  rejected. A slot that does not reach the target is still renamed to the parameter it is passed as.
- **V6, the state.** `unique` is a fourth set of `Counts`. It crosses an edge as the credits do (the defining block
  strictly dominates the target); an owned parameter of the target enters when the edge's argument is unique at the
  end of the source, after that block's `unshares`. The meet is the intersection and the first arrival is taken as
  is, so a loop header's parameter stays unique only when every back edge keeps it (the greatest fixed point
  `writes.zt` computes). Block 0's parameters and every lent parameter are never in it.
- **V6, sources and strikes as built.** Sources: `OMake` (not of an enum whose fields are all scalar), `OTuple`,
  `OList`, an `OConstList` that is not static, the three set rows, `OCopyItem`, a builtin row with
  `result=fresh-unique`, the base of a take after it, an `unshares` entry at the end of its block. Leaving: `ODup`,
  the kept fields of `ODropKeeping`, every consumed operand, the `alias` and `part` operands of a builtin, its retained
  operands (a `runs=runtime` row: every heap operand; a stated `retains`; else every heap operand when the result is
  heap and the row has no alias), an `OCall` argument at a lent position that is not clean, and an `OParallel` heap
  argument at a unit position that is not clean. An owned unit position counts as not clean, which is stricter than
  `writes.zt` (it strikes lent positions only); no claim of the probe needed the difference.
- **V6.3 in the checker.** `clean_positions` in `safe_ir.zt` computes the summary itself, by position, over the
  program the round checks: identity aliases as §7.3 says, and a position is struck by an `ODup` of an alias, an
  `OCall` or `OParallel` that passes an alias to a position that is not lent or not clean, an `OCallClosure` or
  `OClosure` that is given one, or a builtin that retains one. It is the same rule as `writes.zt`'s, written twice on
  purpose: the producer is untrusted.
- **V6 claims and degrading.** V6.0 keys are the `write_key` of the five instructions in any block. A V6.0 or V6.2
  rejection sets `writes[key]` back to `WriteTested`, a V6.4 rejection removes the entry from `unshares[b]`, and the
  round runs again; V6.5 and V6.6 ask for a rebuild. V6.5 skips the `unit_*` and `region_*` rows, which V8 checks.
- **V6.6 and the runtime.** `finished_problem` holds the search now (`task_index` is gone), so the task table is used
  by `OIndex`, `len` and the count instructions only, with or without the passes. The rule reads every live use of a
  `task_slots` result; a use by a terminator is rejected too.
- **V6 as built.** Strict probe (default, `--no-opt`, `--parallel-always`): 1,221 built, 0 V lines (the 15 refused are
  the five bench/perf/x509 and rsa size files, three ways each). Strict self-build: 0 rejected. `safe_ir.zt` 191
  tests, the §11 V6 list except `ok_or` and `unboxed` as whole programs (no `Result` or function value in the
  fixture types: `retained` is tested on their rows directly). Byte identity against V5: 3,505 of 5,817 equal, 2,232 different, and every difference is
  in the runtime: `finished_problem` is 12 bytes shorter in 359 builds and the runtime functions after it move; no
  function of a user program differs. Golden on macOS 1,286 passed. Ubuntu verify ok.
- **V8, the program rules.** `unit_program_rules` runs after the per-function passes. V8.1: a unit is rejected when an
  entry list names it (`main`, tests, hooks, web entries, `called_from_outside`, the hosts) or when anything but an
  `OParallel` names it: an `OCall`, an `OClosure` of it, or a function-id operand of a builtin row (`fn_operands`, the
  defining `OInt`). V8.2: every function of the unit's reach is pure (`first_impure`), where a builtin is pure when its
  row says `pure` or `level_a`. V8.3: a unit that `ProgramView.level_b_units` does not mark must have a level-A reach;
  a level-B unit is rejected in a `guard_heap` build and when a block-0 parameter has a type the share walk cannot
  walk. V8.13: each `witness.sorts` value is the result of a live `sort_by` whose comparator is an `OClosure` of a
  function with a pure, level-A reach and caller-lent heap parameters; a failing sort is struck by `drop_claim` and
  the round runs again, as the V6 claims are; every other V8 rejection asks for a rebuild. Only live instructions are read: `Checker.lives` keeps, per function and
  block, how many instructions the shape found live.
- **V8.2, the join builtins of a site.** `region_start`, `region_end`, `region_total`, `region_low`, `region_high`,
  `region_gather`, `region_filled` and `region_adopt` (`is_join_builtin`) are not barred in a unit's reach. §8 V8.2
  already admits a site in the reach (§8.1, Q2); V8.3 still keeps such a reach out of level A, and a fixture
  (`site_in_reach`) shows both. Before, the strict self-build had 17 V8.2 lines on `region_filled` and `region_end`.
  Removing the exemption fails that fixture.
- **The pure column** is set by name: every value builtin whose template and runtime body only read their operands
  and make new values. 223 rows (193 names) carry it. Added while building V8: `str_slot_order` and `int_slot_order`
  (their runtime bodies make new lists and sort them with a local `sort_words`; the self-build had a V8.2 on
  `int_slot_order` in `bounds_without`), and `pad_problem` and `to_fixed_problem` (they make a message text from their
  operands). The last two show a hole between the passes: the parallel pass sees the surface builtins `pad_left`,
  `pad_right` and `to_fixed`, which are pure, and `closures.zt` lowers them later into helpers that call the problem
  builtins; the strict probe had 18 V8.2 lines from them (flags tests, bench/perf/report, burst, resources). A test in
  `safe_builtins.zt` now keeps every `runs=runtime` row pure. Also `unreachable` and `fail`: their code is the
  abort terminator's (a message, then `abort_with_site`), and §8.1 already covers a unit call that aborts. Without
  them, byte identity against V6 showed 63 builds per target (60 generated fuzz programs, `regex_log`,
  `abort_in_comparator`, `web_page_leak`) whose loops had lost their parallel sites, because `pure_funcs` now asks the
  table and std code uses `unreachable` as an assertion (regex `search`, among others). They stay out of level A (the
  message is a heap text), so such a unit has to be level B. `sort` and `sort_by` are not `pure` in the table either,
  though §8.2 names a sort inside a callback as allowed: a callback that sorts no longer runs on workers. The column
  is in the §17 item 7 review, which is still owed; these seven rows and `sort`/`sort_by` are named there.
  The seventh is `bytes_set`, the same hole between the passes: `pure_funcs` (pass 1) sees the surface index write
  `b[i] = x` on a `Bytes`, which counts as pure as the one on a list does, and `lower_bytes` (pass 2) turns it into
  `bytes_set`. Its only write is `tested` on operand 0, which it consumes, as for `push`, `concat`, `take` and `drop`,
  which were `pure` already; no `stdlib.zt` declaration names it, so the transcription by name had missed it. One
  generated fuzz program (`fuzz_4_196`, a unit callback that writes one byte of a copied `Bytes`) failed V8.2 on it
  in a strict build. A test in `safe_builtins.zt` keeps every row whose writes are all `tested` on consumed operands
  `pure`. The other builtins the later passes emit were read for the same hole: `keys` lowers to `sort` only when a
  key type has no slot order, which happens in runtime programs alone; the others (`region_*`, `shared_*`, `task_*`,
  `take_map_value*`, `poke`, `keep_boxed`) come from surface forms the parallel pass already finds impure or from
  passes after the check.
- **A site is an `OParallel` in a reached function** (§8). `site_holders` is the reach from `escaping_entries`
  through every `OCall`, `OClosure`, function-id operand (`named_functions`) and `OParallel` unit, read at every point
  of the IR; `unit_table` counts only the sites in those functions, and an `OParallel` makes its target escape only
  when that target is a unit. `unit_claims`, the producer, still writes claims for every site. Before, every
  `OParallel` was a site and named its target as escaping: a pipeline in a branch that folding removed left its
  `map_each` holder with no caller, and `propagate_list_lengths` had made its count a constant, so no length claim
  reached the unit's entry and V8.F failed. Strict builds of 50 of 1,000 generated fuzz programs failed that way, and
  the same cause made default builds fall back to the plain build (the byte-identity class with no region code). The
  reach is read over every point, so a dead point of a reached function still names its callee: stricter than §8's
  "live `OParallel`", and accepted, as V1.15 keeps function operands as `OInt` and the reach over-approximates the
  calls that can run. A test holds an `OParallel` in a function no entry reaches as no site; dropping the holder
  filter, or letting every `OParallel` name its target as escaping, fails it.
- **`parallel.pure_funcs` asks the table.** A function is pure for the parallel pass only when each of its builtins
  is (`builtins_pure`): the row is `pure` or `level_a`, is not `runs=other`, and does not alias into a list of heap
  items. The pass therefore refuses the loops V8.2 would reject, instead of making a unit the checker degrades.
- **The producer, units.** `safe_ir.unit_claims`, called by `decide_checks` on native user programs, writes the
  claims of each agreed unit: candidate orders `lo <= p`, `p <= hi` and `p <= q` for the integer parameters of every
  loop header, in every block the header dominates, and the unit fill of `out`. It then runs the checker's own order
  rules and strikes every candidate that fails O1 or O2, until none fails, and retries the unit fills ranked with the
  store index first until V8.F holds. The checker trusts none of it: the claims are checked as any other. The map
  unit needs `lo <= i` at both headers, which the §16.3 list leaves out; `unit_claims` writes it. A fixture shows the
  map and filter units pass with only their branch orders (`unclaimed`) after `unit_claims`.
- **The producer, gathering lists.** `Scene.gathering` (decide.zt) holds the `reserved_texts` results that reach,
  backwards through block parameters (`gathered_values`, a fixed point over the edges), an `OParallel` argument or
  operand 0 of `region_filled`, `region_gather` or `region_adopt`. `walk_block` opens them as it opens an unfilled
  list, so `fill_claims` writes the scan header's fill (`opens b1: v count n done d`). This is needed because the
  parallel pass can strike a site to `OInt 0` and leave its whole join in (the self-build's `filter_each` over
  `List[SumElement]`, among others): the reserved list then reaches the join only through b1's parameter, and the
  checker's `reserved_values` marks it reserved because the edge goes to a parameter with a fill.
- **V8 fixtures as built** (`safe_ir.zt`, after the V8.13 test): the text filter (`text_filter_caller`,
  `text_unit`) accepted, and its struck-site twin accepted; `len` of the gathering list (V8.9); a call before a record
  read (V8.8); a call between the record reads and the gather (V8.11); a call before the adopt (V8.12); V8.5 for a
  reserved `List[Int]` and for one output of two sites; in the ownership pass, a unit source that is not lent (V8.4),
  a dup of the output at the site (V8.5), the source dropped before `region_adopt` (V8.12); a site in a unit's reach
  (V8.2, V8.3). decide.zt: the text filter's fill, with the site and struck. Not written from the §11 V8 list: a unit
  that drops a parameter (a drop is not level A, so V8.3 shows first; "source not lent" stands for the V8.4 case).
  This entry first named nine more as not written; step 6 wrote six of them, and the other three existed already
  (§16.6).
- **§12 item 7, the stress fixture.** `tests/parallel/text_kinds.zt`: level A `len` over four fresh texts from 64
  items, level B `slice` and `index_of` (`text_is_ascii`, `seek_char`) from 32, 600 and 200 rounds, checked against
  the texts made again after the region. 0 wrong in the default build, `--parallel-always` and `--no-opt`; the IR
  shows three parallel sites. It runs in about 0.01 s, as the regions are small. That the kind bit is unset at region
  start was not checked: no tool reads it.
- **V8 as built.** Byte identity against V6 (cd9cd5c1) over 5,826 builds: 5,593 identical, 80 refused by both, 153
  different, which are 51 programs on each of the three native targets, all from `pure_funcs` asking the table. 48 (47
  generated fuzz programs and `web_page_leak`) call `el`, `attr` or `flag` of std.web in a pipeline callback; these
  reach `report_refusal`, which writes to stderr with `sys_write` and declares no `uses`. V6 made that site and
  `settle_parallel_sites` struck it, leaving `region_filled(out, 0)` and a dead unit; V8 makes none, and both run the
  loop on the calling thread. The rest of those bytes follow from it: function-id constants one lower, and in four
  programs `from_hex_slowly` gets its ASCII loop version, since `char_views` counts every function holding an
  `OParallel` as a text writer. 3 generated programs hash in a callback: `crypto_kernels` caches its bits in the
  thread's context, which is thread state by §5, and `byte_data` is class U, so the loop V6 ran on workers runs on the
  calling thread; named for the §17 item 7 review. Strict probe: 1,221 builds accepted, 15 refused (the five x509 and
  rsa size programs in three modes), as V6; no V line. V8.1 refused one generated fuzz program, `fuzz_3_63`, until
  site holders took the facts' reach (2ba72c37); fuzz seed 3 found it, the probe did not. Mac fuzz, seeds 1-5 of 200
  programs: 0 mismatched in each. `safe_ir.zt` 205 tests, `safe_builtins.zt` 9, `parallel.zt` 3. Golden on macOS: 1,287
  passed. Ubuntu verify (x86-64, 26.04.1) of 2ba72c37 ok: golden 888 native, 888 `--no-opt`, 519 wasm, fuzz 0
  mismatched.
  **Strict self-build time: met, 1.019x to 1.027x on macOS, 1.016x on the Ubuntu host.** Bar 1.03x (§15). 2ba72c37 measured 1.11x (v6c 10.13 s,
  11.24 s, three runs each); a profile put about two thirds of the added time in `refined_span` (`search`,
  `links_of`) called from `unit_claims`, which proposes the candidate orders in every block a header dominates (up to
  360 in one function of the compiler), runs the order rules, strikes the failures and runs again, 3 to 6 rounds a
  function. Of 1,408 `p <= q` candidates in the compiler's own units 1,091 survive, so cutting candidates would change
  the output. The speedup changes no output byte instead: `unreached` of an edge end is computed once per edge, not
  once per failing claim, and once per distinct value; a `LinkMemo` keeps the links of each node at one point, for the
  plain and the nested view, and is shared by the `derives` and `unreached` searches of one edge (before, every start
  value walked the same nodes again and ran their nested `derives` again); `claimed_unit` keeps each edge's verdicts
  and reruns an edge only when the claims of its block or of its source block changed, the only order input of those
  searches; `unit_fill_edge_rules` asks `unreached` last; `site_holders` reads the IR once and the function-id table
  holds only the `OInt` constants, built once for `site_holders` and V8.1. Five interleaved runs on macOS arm64 against
  v6c: wall 10.45 s against 10.26 s (1.019x median, 1.029x best), user 1.021x, instructions retired 156.5 G against
  152.4 G (1.027x); peak 777 MB against 766 MB (+1.5%). The compiler it builds is byte-equal to the one 2ba72c37
  builds; byte identity against v6c gives the same 153 different builds as 2ba72c37. On the Ubuntu x86-64 host (.242,
  i5-10400), five interleaved strict self-builds of the 25262b6d tree, each compiler built from the seed: wall 41.86 s
  against 41.22 s (1.016x median), user 1.015x, peak 1,757,768 KB against 1,746,796 KB (+0.6%).

  **Merge review (2026-12-18, one reviewer on the whole branch diff).** Three findings, fixed in bc36b585: removing a
  dead block in the native generator re-indexed `orders` and `opens` but not `unshares`, so an unshare could move to
  the wrong jump; wasm `reserve` handed back its operand while its row says fresh-unique (it now un-shares a shared
  operand, golden `reserve_shared`); a heap operand of a builtin that runs another function (`runs=other`, such as
  `shared_enter`) stayed unique although the entered function may dup it (it is now retained, in the checker and the
  producer; the self-build is byte-equal). The 14 safe_ir mutants the branch left stale point at the new code again.
  Still owed by step 6: mutants of V5, V6, V8, `writes.zt`, the strikes of `decide_writes` and the generators' table
  reads, and the fixtures named above as not written (done, §16.6).

### 16.6 Step 6: mutants and the owed fixtures (2026-12-18)

Three specs for `tools/mutants.zt`, run on branch `memsafe-s6-mutants`; each runs the unmutated copy first and stops
if a check fails there.

- **`tools/mutants/ownership.jsonl`, the checker: 101 mutants, 101 killed.** One per rejection clause of V5, V6 and
  V8 (77, the clause's `wrong` call removed), and 24 by hand: the meet skips an incoming edge, `min` for `max` at the
  join, the stale set and the unique set not met, borrows tested after the consumptions, each strike rule of the clean
  summary dropped (seven), the V8.2 reach (an effectful builtin, a function value, a function parameter, the root
  only), an edge's verdicts kept though its source block's claims changed, `reserve` not fresh-unique, V8.12 on a
  keyed site, V8.10 with any count and no site, the sign of `s` in V8.8, and three on the bound of a record read.
  Checks: `safe_ir.zt`'s unit tests (each mutant has a fixture of §11 that fails), with a time limit.
- **`tools/mutants/ownership_producers.jsonl`, the producers and the generators' reads: 45 mutants, 41 killed, 4 equivalent (§16.6).** `rc.zt` (18:
  the early drop of the stage bar, each mode flipped, the dup before a consume, an edge drop, an edge dup, a dead
  result's drop, the entry dup, each put-back search widened, the `lent` witness dropped), `writes.zt` (16: a dup
  keeping a value unique, the meet, the `unshares` list, the tested-once rule, each strike and each `retained`
  clause, the fresh sources, `sorts`), `pipelines.zt` (4: the unit loop bound, the filter and map records, the
  filter's store index) and the native generator's reads of `writes`, `unshares` and `sorts` (7). Checks: the
  compiler builds; the unit tests of `rc.zt`, `writes.zt` and `pipelines.zt`; `tools/mutants/regalloc_cases.sh`
  over `tests/native` and the self-build in strict mode (opt, `--no-opt`, wasm), where any `safe-ir:` rejection
  kills; the outputs of those programs.
- **`tools/mutants/ownership_wasm.jsonl`, the wasm generator's reads: 4 mutants, 4 killed.** The unshare at a jump, the write that
  assumes unique, the take and the field take without their unshare. Checks: the compiler builds, it builds itself
  `--target wasm`, that is translated to native, and golden runs with it (`ZONTAN` the translated compiler,
  `ZONTAN_ENGINE` the native one, as `tools/verify.sh` does). The first form of this spec set `GOLDEN_TARGET=wasm`,
  which `tests/golden.sh` overwrites from what `$ZONTAN` builds, so it ran native golden.

The fixtures the mutants and §16.5 owed (`safe_ir.zt`, 228 tests): `text_filter_caller` takes a change, and gives
record reads after a sort (V8.12 before V8.8, in the checker's order), after a second site and after a non-keyed site
(V8.8, the non-keyed site's loop bound is its result so only the keyed test rejects), at a join with one edge from no
site (V8.11), and of an `s` that may be negative (only V8.8); `filled_without_site(k)`: `k = 0` accepted, `k = 1`
only V8.10; a non-keyed word unit with `unit_move` (`word_map_caller`, level B): `region_filled` accepted,
`region_adopt` only V8.12; `claimed_map_orders`: a claim struck at the header in round 1 is struck in the body in
round 2 (`edge_verdicts` keyed by the source block's claims); `owner_target_rules`: `reserve` is unique on native
and wasm, also from a shared operand. Three of §16.5's "not written" list existed since 7ce00b3c: the list-map site
with a constant count is the E3 test `map_caller(OInt(3), 3)`, the O7 step interval [0, 2] is the V8.7/O7 test's
`form.step_hi = 2` (O2 follows), and O8 with its premise turned around is the V8.F test's `form.entry_min` (O2).
`rc.zt` gained one test (below).

Survivors and equivalents:

- **`rc_later_put_back_preds_widened` survived the first run.** It lets a field read be taken when the put-back
  block is also reached by a path that never read the field. That is memory-safe in both generators: a field take
  whose put-back is in a later block stores null, and the put-back releases the old field after a null test
  (`field_takes`, both generators), so the other path releases the intact field and the taking path skips the null.
  The case set (`tests/native` in strict mode, opt, `--no-opt` and wasm, and the self-build) was neither rejected nor
  changed in output by it. A unit test in
  `rc.zt` now builds it (`field_taken_before_join`): taken when the put-back block is reached only through the read,
  not taken when another path joins first; the mutant fails it.
- **Seven `writes.zt` mutants survived the first run; three lacked a case with the shape.** A unit test of
  `writes.zt` now builds each, and the mutant fails it (applied by hand): `writes_retained_runs` (a list handed to
  `shared_enter`, which runs other code), `writes_retained_retains` (a list handed to `slot_put`, whose row retains
  it) and `writes_struck_parallel` (a list lent to a unit that dups it). V6 rejects each of these claims: the
  fixtures "a list lent to a function that another thread may run", "a write after slot_put" and the V6.3 test of a
  unit position.
- **The other four are equivalent: no write claim and no `unshares` entry can change.**
  `writes_tested_once_dropped`: a write's key is its result, or the taken value of a take, and V1.2 gives each
  value one definition, so no key is seen twice and the `tested` set never holds the key it is asked about.
  `writes_struck_drop_keeping`: a kept value is defined by `OField` or `OVariantField` (V5.K); the only source of
  `writes.zt` that adds such a value is a take with it as base, which puts it in `stale`, and V5.K rejects a stale
  kept value, so no kept value is in the set at the drop. `writes_fresh_static_list`: a list in
  `static_constant_lists` is used only as an `OIndex` base and by `len`, `ODup` and `ODrop`: it is no write's base
  and no edge's argument, the only places the set is read. `writes_fresh_static_enum`: `static_enum_words` answers
  only for enums, V1 types the base of `OSetField` and `OTakeField` as a struct or a tuple and that of the other
  writes as a list, and an edge keeps the type, so the value is never written.
- **`gen_sorts_all_general` survived: no case had the shape.** The native generator reads the mode only when the
  program has a parallel site, and the gated pool takes a sort from 4,096 items. `tests/native/sort_printing_comparator.zt`
  now has a total-order `sort` (the site) and a `sort_by` of 5,000 items whose comparator prints when it compares 0:
  on the calling thread 13 lines; under the mutant the comparator runs on workers and none of its lines reach the
  output (three runs of three). The output is the same on wasm, with `--no-opt`, `--parallel-always` and
  `--guard-heap`.
- **Equivalent, left out of the checker spec:** `impure_builtin`'s `runs_other` and
  `writes_alias_into_heap_items` clauses (no row that is `pure` or `level_a` has `runs=other` or a `writes=k:alias`
  entry, so the effectful clause always fires first: `connection_task`, `serve`, `shared_discard`, `shared_enter`,
  `shared_sleep`, `spawn`, `task_spawn`, `poke` and `swap_item` were read, none is pure); V8.5 "output stored as an
  index or item" (V1's types forbid it); V8.5 "the site passes no output" (the unit-side V8.5 fails first); V5.4 "a
  take from the inline list" (V1.9 first). `unreached_either_side` is recorded as equivalent in memory-safety §5.3.2
  (stage 5 step 12).
- **`region_gather` was read for its registers** (`codegen.zt`): it loads its operands into x0-x3 in sequence, which
  is safe because it is not in `scratch_free_builtins`, so `scratch_clobbers` marks every scratch register
  (x0-x8) clobbered at that point and `scratch_kept` never homes an operand there (spans include the use point);
  x11-x13 are not allocatable.
- **The runner's time limit kills `zontan test`, not the test program it runs.** `hand_bound_conflict_kept` makes
  `safe_ir.zt`'s tests loop; it counted as killed by the time limit, and the test program ran on at full CPU until
  it was stopped by hand.

## 17. For approval

1. **The contract.** The rules of §6 to §8 with their ids, on top of safe-ir-rules, define "safe final IR" for
   ownership. A future pass must produce IR they accept, or extend this note and the checker together.
2. **The witness gains `lent`, `writes`, `unshares`, `sorts`** (§3); the code generators keep no uniqueness analysis
   and no purity query of their own; the checker computes by itself the count state, by a fixed point per function,
   and per program the clean positions, the alias-written list types and the unit summaries.
3. **Degrading** (§10): a rejected uniqueness claim costs a test; any other rejection of this note rebuilds the
   whole program without the optimizing passes. This replaces the per-function rebuild of memory-safety §5.4.
4. **Leaks** (§6.6): a rejection in strict mode outside `main`, counted elsewhere. Alternative: report only, in
   every mode; then the mutant class "remove an `ODrop`" has no killer in the checker and rests on the memory
   benches.
5. **The table is the one source for `rc.zt`, `parallel.zt`, `decide_writes`, the forwarding lists and the checker;
   the templates do not read it** (§5). This narrows memory-safety §5.4's sentence. A heap operand of a builtin with a
   heap result reads as `retains: yes` until its row says otherwise.
6. **V8 by local rules, a bound site, and tests at the join** (§8): the unit shapes change so that facts inside
   the unit prove its stores and its record; the scan pairs its operands through `region_start`; the checker ties
   every record read, gather and adopt to the site whose region the thread ran last, so nothing that can run a
   region or write through an alias may stand between a site and the end of its join; and the join builtins test
   the two things no rule proves (`to <=u from`, `0 <= k`) plus cheap guards on the runtime's records. The
   alternative, keeping today's shapes and trusting them by name as stage 5 does (R1), leaves a wrong pass able
   to make a list with unwritten or foreign slots.
7. **The ownership columns are reviewed before they are trusted**, as safe-ir-rules §16 item 7 did for class T: every
   row's `modes`, `writes`, `retains`, `result`, `effect` and `level_a` is read against both templates and against
   `stdlib.zt`'s `uses` clauses in a review of its own. The rows marked (R) in §5 were read for this note; the others
   come from research readings that did not re-check themselves and did not read `lib/runtime.zt` bodies, the kernels,
   `rt.clone`, the un-share and SHARED count paths, or `list_reserve_items`. The same review reads the sort drivers
   (Q3), `web_read`'s template, the users of `share_object`, and, for every heap operand that reads as `retains: yes`
   by default, whether the template stores or returns it (the class of G7 and G9).
8. **Remainder R6** (§12 item 5) and the text kind marks (§12 item 7) stay trusted, named and counted.
9. **G1, G7 and G9 are fixed now**, each on a branch of its own (G1 merged 2026-12-15; G7 and the `ok_or` case of G9
   merged 2026-12-17, 64664b57; the rest of G9's class, `unboxed`, the operands handed to the runtime program and
   `share_object`, is open).
10. **What the review changed** (§13, last entry). Six rules the first draft did not have: a take and an `unshares`
    entry need exactly one credit and leave the value `stale` (V5.4, V6.4); a read of a list of an alias-written type
    is lent to no call without a credit (V5.8); an operand of an alias builtin is not unique after it (V6.1); the
    result of `task_slots` reaches no writer (V6.6); a unit may call a closure that its own reach made (V8.2); a
    comparator runs on workers only behind a `sorts` claim (V8.13). The read-back added a clause to V5.K and the
    `retains` rows of §5 (§13). A second review then read all of it (§13, last entry) and changed six things:
    `retains` covers the result and its slots, with rows for `ok_or`, `unboxed` and `share_object` and a cautious
    default (§5); a holed base is dropped only when its holes are nulled (V5.4); both programs feed the alias-written
    types, and a builtin that calls the runtime program counts as a call there (V5.8, `runs_code: runtime`); a unit's
    reach may hold a site (V8.2, Q2 settled); a static value is consumed without a credit (V5.1); scalar entries of
    `borrowed_params` are ignored (V5.0). Every clause has now been reviewed once; what the second review added has
    had no review.

## Sources read and not opened

Read: this repository at main 2f502975 (`compiler/rc.zt`, `unique.zt`, `parallel.zt`, the templates listed at the top
in `codegen.zt` and `rt.zt`, `docs/notes/memory-safety.md` §5.4, §7, §8), `safe-ir-rules.md` and `safe_builtins.zt` on
branch `memsafe-s5` at f631c5ec, and three research readings of this repository made for this note on 2026-12-15
(native builtin templates; `wasm_codegen.zt` and `wasm_rt.zt`; `pipelines.zt`, `regions.zt` and the parallel
templates). Measurements were made here with `bin/zontan`. For the review's findings, on 2026-12-16: the ranges it
named in `codegen.zt`, `rc.zt` and `wasm_codegen.zt`, and `parallel.zt` at 722def4c. For the read-back, the same day
and tree: `pure_funcs`, `sort_mode` and `comparator_mode` in `parallel.zt`, the head of `sort_keys.zt`, `keyed_sort`
in `codegen.zt`, `prepare_runtime` and the pass list in `zontan.zt`, and the `retains` facts of the first research
reading. For the second review's findings, on 2026-12-17 at 722def4c: `new_pool`, `emit_take` and `emit_run` in
`regions.zt`; `parallel_site_code`, `take_field_code`, `set_index_code` and the `OMake` template in `codegen.zt`;
`static_enum_words` in `ir.zt`; `inc_rc`, `dec_rc`, the entry of the sort driver and one of its callers in `rt.zt`;
`pure_funcs` and `level_a_op` in `parallel.zt`; the assignment of `borrowed_params` to closure targets in `rc.zt`. The
other ranges the review named (the templates of `ok_or` and `unboxed`, the wasm field take, `lib/runtime.zt`,
`lib/std/tls.zt`, `compiler/slots.zt`) are taken from its report.

Not opened: any compiler, runtime or checker source outside this repository, in any language, and any copy of one
on disk. The count discipline checked here is the one `rc.zt` already implements; the rules were derived from its
output and from the templates.
