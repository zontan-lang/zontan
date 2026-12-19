# `Str` by character index: `len` and `slice` that do not rescan

Status: APPROVED 2026-12-02 (branch `str-index` from main fb01aa9): the user approved the three points of §9 as
written. Stage 1 (1a-1c) is merged into main 1bd8943. Stage 2's design (§5) on branch `str-index-2`: APPROVED
2026-12-02, the user approved the three points of §5.10 as written. Stage 2b missed the two-ended bar; stage 2c (the
user's choice: try the inline lever first) meets it (§7.5). Item 1 of the writer-burden analysis of 2026-12-01; outside the
release gates ([direction](../direction.md) §8).

Why: SPEC §11 tells the writer how to be fast on text ("loop over `s.chars()`: calling `s.slice(i, i + 1)` in a
loop is quadratic"). Every such sentence is a gap of the layers below. `s.len()` counts the characters on every
call and `s.slice(i, j)` walks from the first byte to character `i` on every call, so the two forms a writer
coming from any other language types first, `while i < s.len()` and `s.slice(i, i + 1)`, are quadratic.

## Decisions at a glance

Each point was decided for agents; the reason is in the section named.

| Question | Decision |
|---|---|
| Where the fix lives | The runtime, not a compiler hoist: 81 of 408 agent programs pass a `Str` and a position between functions, where no loop hoist reaches (§1.2, §2) |
| What a string remembers | Two bits in its header word: unknown, all ASCII, or not ASCII. No character count in the header, no wider header (§3) |
| Which word | The count word (offset 0), bits 54-55. SHARED moves to bit 53, STATIC to bit 52. Not the length word (§3.2) |
| What a missed code site costs | A copy instead of an in-place update, never a wrong answer or a read past the end: a marked string fails the existing uniqueness test (§3.3) |
| Who sets the bits | The first `len` or `slice` on an unmarked string (one scan at about 36 GB/s), the compiler for string constants, the share walk for strings a task will borrow (§4) |
| Non-ASCII text | Stage 2: a four-entry table per context block holding the character count and two cursors per long string, cleared where a region hands headers over. Stage 1 leaves it at today's cost (§5) |
| SPEC §11 sentence | Deleted only after stage 2 meets its bars, because until then one non-ASCII character in the input brings the quadratic cost back (§5, §7) |
| wasm | Untouched in stages 1-2: its runtime keeps scanning; same answers (§6) |
| Seeds | No refresh: the old seeds compile the new compiler (§6) |
| Bars | ASCII walks within 1.5x of the byte forms and linear; goal-4 time geomean <= 1.01x; peak memory equal (§7) |

## 1. What the measurements say

Apple M4 Pro, macOS arm64, load 1.4 to 2.7, compiler of main fb01aa9, probe `docs/notes/str-index/main.zt`
(`bin/zontan build main.zt -o probe && ./probe` from that folder). Two runs; where they differ the range is given.

### 1.1 The cost today

Each walk visits every character of one text once. "one-wide" is ASCII text with a single `é`; "all-wide" is
`é!` repeated.

| Walk | Text | 20,000 chars | 80,000 chars | Growth for 4x input |
|---|---|---|---|---|
| `while i < s.len()` | ASCII | 11.1 ms | 179-181 ms | 16x |
| | one-wide | 27.5 ms | 442-451 ms | 16x |
| | all-wide | 40.7 ms | 672-675 ms | 17x |
| `s.slice(i, i + 1)`, `n` read once | ASCII | 139 ms | 1.94-2.04 s | 14x |
| | one-wide | 131 ms | 2.06-2.34 s | 16-18x |
| | all-wide | 182 ms | 2.85 s | 16x |
| `Lexer { text, pos }` with `at_end` and `peek` helpers | ASCII | 150 ms | 1.86-2.23 s | 12-15x |
| | one-wide | 164 ms | 2.81-2.89 s | 17x |
| | all-wide | 206 ms | 3.56-3.64 s | 17x |
| `s.chars()` then `cs[i]` (the tuned form) | ASCII | 24 us | 83 us | 3.5x |
| | all-wide | 83 us | 338-351 us | 4.1x |
| `s.byte_slice(i, i + 1)` | ASCII | 51 us | 213-222 us | 4.2x |
| `while i < s.byte_len()` with `byte_at` | ASCII | 16 us | 79 us | 4.9x |

Where the time goes:

- `len` on a heap string calls `str_chars` (compiler/rt.zt `emit_str_chars`): it ORs all words to look for a high
  bit and, when it finds one, counts continuation bytes eight at a step. That is 2.25 us per call on 80 KB of ASCII
  (about 36 GB/s) and 8.4 us on 120 KB of all-wide text (about 14 GB/s). Fast per byte, but paid on every call.
- `slice(i, j)` pays three scans: `bounded_slice` (compiler/closures.zt) calls `len` for the bounds check, then
  `slice_chars` (lib/runtime.zt) walks `width_at` one character at a step from byte 0 to character `i`, then to `j`.
  About 24 us per call at 80,000 characters, 0.6 ns per character walked.
- Strings of at most 7 bytes live in the register word; their `len` is already three instructions. Nothing here
  changes for them.

The byte forms in the last two rows are the cost the character forms should reach on ASCII text: the work is the
same once the runtime knows that character `i` is byte `i`.

### 1.2 What agents write

`bench/results`, 408 distinct final Zontan programs:

| Shape | Programs |
|---|---|
| `chars()` | 309 |
| `x.slice(i, i + 1)` | 8 |
| A function taking `(s: Str, i: Int)` | 48 |
| A struct with a `Str` field and a position field | 33 |
| A struct with a `List[Str]` field and a position field | 11 |

Agents follow the SPEC sentence today: three in four programs call `chars()`. The two shapes that carry a `Str`
and a position across function calls appear in 81 programs. They are upper bounds for the forms this note is
about (some of these functions use `starts_with` or `byte_at`), but they show where the natural form would live
once the sentence is gone: in helpers such as `peek(lx)` and `at_end(lx)`, not in one loop.

## 2. Why not in the compiler

Two compiler-only fixes were considered:

- Hoist `s.len()` out of a loop that does not reassign `s`. It fixes the first row of §1.1 and nothing else.
- Extend `compiler/char_views.zt`: before a loop, build `chars_view(s)` once and turn `s.slice(a, b)` in the loop
  into `char_run`. It fixes the second row.

Neither reaches the third row. `at_end(lx)` and `peek(lx)` each see one call, not a loop; the string arrives in a
struct. The existing pass for `Parser { cs: text.chars(), pos: 0 }` already needs hidden struct fields and a
whole-program condition ([optimizations](../optimizations.md), "Char lists in struct fields") to cover one shape
of this, and it starts from a `chars()` call the writer still has to know about. A fix that lets the sentence go
has to make each single call cheap, whatever called it. That is a fact about the string, so the string has to
carry it.

## 3. What the string carries

### 3.1 Options

| Option | `len` | `slice` seek | Cost | Verdict |
|---|---|---|---|---|
| A. Character count as a third header word | constant, any text | constant on ASCII (count = bytes), linear otherwise | 8 bytes on every heap string; a 9-byte key goes from a 32-byte to a 48-byte slot; the data offset 16 changes at every string and `Bytes` site of three backends | Rejected: memory, and it does not help the seek on non-ASCII text |
| B. Flag bits in the length word (offset 8) | constant on ASCII | constant on ASCII | Free in memory. Every reader of a length must mask: `ldr(_, _, 8)` occurs 90 times in compiler/rt.zt and compiler/codegen.zt, shared by lists, `Str` and `Bytes`, plus the hand-written kernels. One missed mask reads a length of 2^62 | Rejected: a missed site is a read or write past the end |
| C. Flag bits in the count word (offset 0), inside the field the uniqueness test compares | constant on ASCII | constant on ASCII | Free in memory. The count field is shifted at about ten sites; two bit numbers move | Chosen (§3.2) |
| D. A side table keyed by the string's address, no header change | constant after the first call | cursor | Unsound alone: a freed string's address is reused, and nothing tells a stale entry from a fresh one | Rejected alone; used in stage 2 under the bits of C (§5) |
| E. A tag in the reference word | constant | constant | Every dereference of a `Str` must mask | Rejected |

A full character count in the header (A) buys constant `len` on non-ASCII text but not the seek, which is the
larger cost in every row of §1.1. Constant seek on non-ASCII text needs an index or a cursor beside the string
whichever header is chosen, and that structure can hold the count too. So the header only has to answer one
question, "is character `i` byte `i`?", and two bits are enough.

### 3.2 The layout

Today ([d1-threads](d1-threads.md) §3.3): `class << 56 | count`, bit 55 SHARED, bit 54 STATIC, bit 53 the claim
mark that the move and gather walks set for the length of one walk (`CLAIM_MARK_BIT`, compiler/codegen.zt), count
in bits 0-52. Uniqueness is `header << 8 == 256`; a count that reached zero is `header << 8 == 0`, or
`header << 9 == 0` in the two slow paths that ignore SHARED. `STATIC_RC` sets bits 53-55, so a static's count can
never reach zero.

Proposed (amended in stage 1a, when the claim mark was found):

```
63      56 55 54   53       52       51      50            0
+---------+------+--------+--------+-------+---------------+
|  class  | text | SHARED | STATIC | claim |     count     |
+---------+------+--------+--------+-------+---------------+
text: 00 unknown, 01 all ASCII, 10 not ASCII, 11 unused
```

- The zero test becomes `header << 10 == 0` (`release`, `release_via` in compiler/rt.zt): it ignores the text
  bits, so a marked string is freed as before. The two tests that also ignore SHARED (`emit_shared_release` in
  compiler/rt.zt, `release_owned` in compiler/threads.zt) go from `<< 9` to `<< 11`.
- The uniqueness test stays `header << 8 == 256`: it sees the text bits, so a marked string does not look unique.
  Its sites (`branch_if_shared`, the `SlowUnique` stub, `unshare`, three inline copies in compiler/codegen.zt) keep
  their code; `unshare` compares with the recomputed `UNIQUE_SHARED_SHIFTED`.
- `SHARED_BIT`, `STATIC_BIT` (defined in compiler/rt.zt, compiler/codegen.zt and compiler/threads.zt),
  `CLAIM_MARK_BIT`, `STATIC_RC`, `UNIQUE_SHARED_SHIFTED` and `CLEAR_SHARED` are recomputed; the sites that test
  the bits already name the constants. `STATIC_RC` becomes bits 51-53. The count keeps 51 bits.
- wasm keeps today's header and its own `STATIC_RC` (lib/web_host.js reads the high word of it) (§6).
- The text bits are meaningful only on `Str` objects. No other object ever has them set, because every allocation
  writes a whole fresh header word.
- A `Bytes` made from a `Str` without a copy keeps the bits. They stay true: see §3.3.

### 3.3 Why this placement fails safe

The bits state a fact about the bytes of the object. The fact goes stale only if the bytes change in place, and
every in-place change in the runtime and in generated code is already guarded by the uniqueness test (that is what
keeps a string with two holders correct). A marked string fails that test, so:

- Code that knows nothing about the bits copies a marked string before changing it. The copy has a fresh header,
  bits 00. Correct, one copy slower.
- Code taught about the bits (§4.3) recognises "unique apart from the text bits", updates or clears them, and
  changes the string in place as today.
- A missed zero-test site would leak a marked string instead of freeing it. These sites are few (the `release`
  helper and the drop paths around it, about ten shifts in compiler/rt.zt and compiler/codegen.zt to review), and
  stage 1 adds a test that counts allocations over a program that marks and drops strings.

So the worst outcome of a missed site is a lost in-place update or a leak, both visible to the performance and
memory suites, and never a wrong `len`, a split character or an access outside the object. Option B has the
opposite profile: appends would clear its bits for free, but a missed reader is a memory-safety bug.

## 4. Stage 1: ASCII text

### 4.1 Reading

- `len` on a heap string (compiler/codegen.zt, the `name == "len" && first_ty == TyStr` branch): load the header;
  if the text bits are 01, the answer is the byte length. Otherwise call `str_chars` as today.
- `str_chars` returns the count as today and, when it may write the header (§4.2), stores 01 or 10.
- `slice_chars`, `index_of_text`, `truncate` and `padded` (lib/runtime.zt) take the byte path when the string is
  ASCII: `slice(i, j)` becomes the bounds check plus `raw_byte_slice(s, i, j)`. `chars_view` already asks
  `s.len() == byte_len(s)` and gets cheaper with no edit.
- A string marked 10 costs what it costs today, minus the OR pass that looks for a high bit.

### 4.2 Writing

A header is written only by the thread that may write it today ([d1-threads](d1-threads.md) §3.3); no atomic
instruction is added.

| String | Who sets the bits |
|---|---|
| Constant | The compiler: `static_bytes` (compiler/rt.zt) knows the bytes and emits the header with 01 or 10 |
| Not SHARED | `str_chars`, on the first `len` or `slice`. Only the running thread can reach such an object |
| About to become SHARED | The share walk (`spawn`, and the walk at the start of a parallel pipeline) scans each unmarked `Str` it marks until the first byte >= 128 (`mark_text_kind`, compiler/rt.zt; no count) and sets 01 or 10. It runs on the owner before any borrower exists. Cost once per string: 16-18 us per MB of ASCII, the distance to the first non-ASCII byte otherwise (§7.2); later spawns stop at marked roots as today |
| Already SHARED | Never written. By the row above it is already decided |

The third row is what keeps a task that parses a captured text off today's cost: a borrower may not write the
header, so the fact must be there before the borrow starts. Invariant: every SHARED `Str` has text bits 01 or 10,
except under `ZONTAN_ALL_SHARED`, where strings are born SHARED and stay unmarked (correct, today's cost).

Level-A pipeline regions (d2-parallel §2.2) run no share walk, and `len` is a level-A builtin, so several pool
threads may call `str_chars` on the same unmarked captured string and each writes its header. No thread changes a
header during a level-A region (no counts, no allocation), so every writer reads the same word and stores the same
word with the same bit added: the race cannot produce a value that differs from the sequential one. Found in 1c; the
level-A row of tests/parallel/captured_text.zt runs it under `--parallel-always`.

### 4.3 Appends

`s = s + t` in a loop appends in place when `s` is unique ([optimizations](../optimizations.md), "Text
destinations", "Constant appends"). A loop such as

```
while line.len() < width {
    line = line + " "
}
```

marks `line` on the first `len`, and the append must not start copying. The append paths get a second chance
after a failed uniqueness test: if the header is unique apart from the text bits, the bits become 01 when the
string was 01 and the appended piece is ASCII (an inline piece is tested in its register word, a heap piece by
its own bits), and 00 otherwise; then the append proceeds in place. The fast path of an unmarked string is
unchanged: one compare, as today.

Other in-place string updates (`ascii_case` on a unique string, `put_str` into a string under construction, a
`Bytes` write after a zero-copy conversion) are taught only where a measurement shows a copy that matters; untaught
they copy once and continue on the unmarked copy.

### 4.4 Check mode

The environment variable `ZONTAN_CHECK_TEXT=1` at build time (read by compiler/zontan.zt, same pattern as `ZONTAN_ALL_SHARED`) makes every read of text bits 01 or 10 rescan the string and abort on a mismatch.
The golden, fuzz and std suites run once with it in stage 1's verify. It exists to catch a site that changes bytes
in place without passing the uniqueness test, which §3.3 says cannot exist; the variable is how that claim is tested.

## 5. Stage 2: non-ASCII text

After stage 1 an input with one non-ASCII character still takes the rows of §1.1 (§7.1: the one-wide `slice` walk
takes 1.94 s at 80,000 characters). That is worse for the writer than before stage 1 in one respect: tests on ASCII
data are fast and the first `é` in production is quadratic. Stage 2 closes it.

Written 2026-12-02 from the code of main 1bd8943 (stage 1 merged), for review before any code. The outline approved
with §9 is kept where the code bears it out; §5.8 lists what changed and why.

### 5.1 The table

- Each context block holds a text table: four entries of seven words, `{address, byte length, character count,
  cursor 1 character, cursor 1 byte, cursor 2 character, cursor 2 byte}`, 224 bytes, kept in least-recently-used
  order (entry 0 is the most recent). Address 0 marks an empty entry.
- Per context block, not per task: every thread that runs Zontan code has one (the main thread, each task, each
  pool worker, each `Shared` state, whose steps run on the state's own stack: [d1-threads](d1-threads.md) §3.1,
  [shared-state](shared-state.md) §6.1). A table is read and written only by code running on its own context, so
  no table is shared and no atomic instruction is added. A `Shared` state's steps run one at a time under its lock.
- It sits in the hot words below `hot_end` (compiler/rt.zt `new_rt`). `reset_child_context` (compiler/threads.zt)
  zeroes those words whenever a cached stack is handed to a new task, a pool worker or a `Shared` state, so a reused
  context block never carries a table into its next life. The main thread's block is a fresh mapping.
- Only heap strings marked 10 of at least 64 bytes get an entry. Below that a count is at most eight words and a
  seek at most 64 bytes, and leaving them out means a stream of short words cannot evict the long text a loop is
  walking. Inline strings (at most 7 bytes) never reach the table.

### 5.2 `len`: lookup and install

- `len` keeps its stage-1 code: bits 01 answer the byte length inline, anything else calls `str_chars`.
- `str_chars` on a string marked 10 of at least 64 bytes looks up `(address, byte length)`. A hit returns the
  count and moves the entry to the front. A miss counts as today, then installs: an entry with the same address is
  overwritten, otherwise the last entry is dropped; the new entry goes to the front with both cursors at `(0, 0)`.
- `str_chars` on an unmarked string that it finds not ASCII marks it 10 (where it may write the header, §4.2) and
  installs in the same step. A string it may not mark (an unmarked STATIC or SHARED string, which exists only under
  `ZONTAN_ALL_SHARED`) gets no entry, since an entry is read only under bits 10.
- The byte length is part of the key, not only a copy of the length word. One more compare makes every in-place
  growth a miss whatever path did it, and makes a stale entry need both the old address and the old length (§5.4).

### 5.3 `slice`: seeking

Two runtime routines, reached only from IR (no std.native builtin, so lib/native.zt and lib/runtime.zt are unchanged):

- `rt.seek_char(s, k)` returns the byte offset of character `k`, or -1 (`SEEK_UNKNOWN`: inline string, or wasm,
  §5.7) or -2 (`SEEK_PAST_END`: `k` is past the end).
  - Inline: -1. Bits 01: `k`, or -2 when `k` is past the byte length.
  - Unmarked heap string: `str_chars` counts it, marks it and installs it (§5.2), then the seek starts again on the
    marked string. A string sliced before any `len` is therefore counted once, not walked per slice.
  - Marked 10 and at least 64 bytes: look up (a miss counts and installs, as `len` does; if no entry can be made,
    walk from byte 0), move the entry to the front, then walk from the nearest of four anchors. The two cursors
    are tried first, nearer by character distance; then the start `(0, 0)` and the end `(count, byte length)`. Only
    the chosen cursor is tested for a character boundary (§5.4 item 4). A forward step adds the width of a lead
    byte (`eor` 255, `lsl` 56, `clz`, `csinc`); a backward step skips `10xxxxxx` bytes; a walk never reads past the
    byte length. The cursor nearer to `k` moves to `(k, byte)` only when the walk arrived; the other one stays.
  - Marked 10 and under 64 bytes: a walk from byte 0.
- `rt.seek_char_from(s, k, from_char, from_byte)` walks from a position the caller already holds, with no table.
  The end of a slice is sought from its start.
- Two cursors, not one. A single cursor serves a walk in one direction and a `slice(start, pos)` that cuts a token
  behind it. A loop that compares `s.slice(i, i + 1)` with `s.slice(n - 1 - i, n - i)` would drag a single cursor
  across the string on every step, about n^2/8 steps in all, and the SPEC sentence could not go. With two, each end
  keeps its own. Cost: two words per entry and one more compare per seek.
- `Str` slicing (compiler/closures.zt `bounded_text_slice`, which replaces `bounded_slice` for `Str`) makes no `len`
  call: it checks `0 <= start <= end`; an ASCII string checks `end <= byte length` and takes `raw_byte_slice`;
  otherwise `first = seek_char(s, start)`; -1 keeps the stage-1 path (`len` check, then `slice_chars`, which keeps
  its walk); a negative `first` or `last` aborts; when `end - start == 1` (stage 2c, §7.5), `first` must be below
  the byte length and `last` is `first` plus the width of the lead byte at `first`, read in IR (`checked_byte_at` since memory-safety part 3; `raw_byte_at` when built, then
  the two-bit field of the lead byte's top nibble in the constant 0xE5000000, plus one), with no second call; else
  `last = seek_char_from(s, end, start, first)`; then `raw_byte_slice(s, first, last)`. The abort branch calls `len` itself, so the message is the one before 2b:
  `slice(a, b) is out of bounds for a string of length N`.
- A slice therefore costs one lookup, its own length and the distance from the nearer cursor.

### 5.4 Why an entry is right when it is read

An entry is read only for a heap string marked 10 whose address and byte length both match. It describes that
string because:

1. The bytes of a string marked 10 never change in place (§3.3), and a live object never moves.
2. Bits 10 are written in three places. `str_chars` installs the entry from the count it has just made.
   `mark_text_kind` (the share walk, §4.2) evicts the running context's entry for that address when it marks 10;
   without this, a parent whose table still describes a dropped string at the same address would trust it once
   the walk marks the new one. The compiler marks constants, which are never freed, so their address never holds
   another string.
3. A stale entry therefore needs a string marked 10 by another context, met at an address where this context's
   table still describes an object that is gone. These are all the ways one context's objects reach another:

| Hand-over | Headers on arrival | Clear |
|---|---|---|
| `wait` | the move walk copies with `rt.clone` (fresh header, bits 00); a moved large block gets `class << 56 \| 1` (d1-threads §13) | none needed |
| `Shared` step | the copy-in and copy-out walks clone (`gen_copy_body`); static objects keep their address and are never freed | none needed |
| Level-A region | participants mark the coordinator's captured strings in place (§4.2) | every participant clears its table when it enters a region: a worker after its entry compare-and-swap, the coordinator before its first unit |
| Level-B join | objects made in units keep their headers; a large block a worker mapped can take the address of one the coordinator unmapped during the region | the coordinator clears again after `wait_for_workers`, on the normal and the stopped path |
| Cached context block | what its last owner left | zeroed by `reset_child_context` (§5.1) |

   Inside a region nothing else is handed over: a worker frees only what it made, into its own lists, and borrowed
   objects live until the join (d2-parallel §6.1, §15.4). So the code changes are three clears in
   compiler/regions.zt (`emit_worker`, `emit_run` twice) and the eviction in `mark_text_kind`. A later change that
   adds a hand-over, or lets a copy keep bits 10, must clear or evict at that point; the check mode (§5.6) is the
   test that it did.
4. If a clear is missed anyway: a walk never leaves `[0, byte length]`, and a cursor is used only when its byte is
   a character boundary (not `10xxxxxx`, or the end), else the walk starts from byte 0. A stale entry then gives a
   wrong `len` or a wrong slice, never a read outside the string or a split character. That is weaker than stage
   1's "never a wrong answer" (§3.3); it is why the clears get mutants (§5.6).

### 5.5 What it costs

- `len` on a long non-ASCII string: the header test, a length compare, two loads and two compares when the entry is
  first; otherwise a move to the front (at most three entries of seven words).
- A slice: one lookup, normally on entry 0, plus the distance walked (§5.3).
- A region: four stores on each participant, four more on the coordinator. A loop that runs a region on every step
  and indexes a long non-ASCII text between them pays one count per region, against a region's own cost of
  microseconds.
- Memory: 224 bytes per context block, inside the hot words `reset_child_context` already zeroes (14 more `stp`
  per spawn).
- ASCII and unmarked strings: no change to their paths. The stage-1 rows of §7 must stay where they are.

### 5.6 Check mode and tests

- `ZONTAN_CHECK_TEXT=1` (§4.4): every hit in `str_chars` recounts and compares; every `seek_char` walks from byte 0
  and compares; a mismatch traps (`brk`) as stage 1's contradicting bit does. The golden, std and fuzz suites run
  once under it, as in stage 1.
- tests/native/wide_text.zt: `len` and `slice` on one-wide and all-wide texts walked forward, backward, from both
  ends and at fixed random positions with known answers; five texts in turn; texts of 63 and 64 bytes; appends then
  `len`; strings of one byte length but different character counts built and dropped in a loop, so the allocator
  hands their addresses back (its free lists reuse the last freed slot of a class).
- tests/parallel/captured_text.zt gains non-ASCII rows: a captured text indexed by tasks and by level-A and level-B
  regions under `--parallel-always`, and a dropped string of the same byte length and another count at the address
  of the string a `spawn` or a region then captures.
- Mutants, each run under the check mode and expected to fail a test: no eviction in `mark_text_kind`, no clear on
  worker entry, no clear on coordinator entry, no clear at the join. Survivors are classified as in stage 1c.
- Mutant results (2b; wide_text and captured_text, plain and `--parallel-always`, three runs each, with and without
  the check mode):

| Mutant | Site | Result |
|---|---|---|
| no eviction in `mark_text_kind` | compiler/rt.zt `evict_text_entry` call | killed: tasks over same-size texts, wrong 200; trap in check mode |
| no clear on worker entry | compiler/regions.zt `emit_worker` | killed under `--parallel-always` (wrong 37-76); trap in check mode |
| no clear on coordinator entry | compiler/regions.zt `emit_run`, before `pool.claim` | killed under `--parallel-always`, wrong 1-3 in 3 of 3 runs |
| no clear at the join | compiler/regions.zt `emit_run`, after `wait_for_workers` | killed under `--parallel-always` by the reuse row below: wrong 28-30 of 60 in 3 of 3 runs; trap in check mode |
| no cursor boundary test | compiler/rt.zt `nearest_anchor` | survives, equivalent: a cursor sits off a boundary only after a missed clear, and the four mutants above show each clear is reached |

  The join clear needs a large block that a worker maps at the address the coordinator unmapped during the same
  region (§5.4 table). A first row (each unit drops one 1 MB text and keeps another) never reached it: each thread
  built its kept text right after dropping its own, so its own text took the freed address and the mark evicted the
  entry. The row that kills it (`regions_where_a_later_unit_reuses_a_dropped_megabyte`) runs two units per region:
  one makes a 1 MB text, counts it and drops it; the other spins about 1 ms, then makes a 1 MB text of the same byte
  length and another count, which the coordinator counts after the join. Texts are built by interpolation:
  `half + half` on a captured string takes its left operand, so the region was settled as not borrowing and ran
  sequentially.

### 5.7 Other backends, seeds

- x86-64: the new routines are arm64 code that compiler/x64_translate.zt translates, as stage 1's are; verified on
  the Ubuntu host.
- wasm: no table. `seek_char` compiles to the constant -1 (as `text_is_ascii` compiles to 0), so `slice_chars`
  keeps walking from byte 0, and `len` keeps scanning. Same answers.
- No seed refresh (§6). The runtime fingerprints move again.

### 5.8 Changes from the approved outline

- Two cursors instead of one (§5.3).
- The byte length is a key, not only a field (§5.2).
- No clear at `wait`. The outline assumed `wait` adopts a task's heap; since d1-threads §13 it copies the result
  into fresh headers and discards the heap, so nothing marked by the task arrives. The clears sit where the code
  does hand headers over: region entry and the join (§5.4). The outline's "start of each pipeline job" is the region
  entry: a worker claims many units per entry, and nothing hands it new headers between them.
- Per context block rather than per task (§5.1).
- Entries only for strings of at least 64 bytes (§5.1).
- `seek_char` is a runtime routine called from IR, not a std.native builtin, and answers -1 (unknown) and -2 (past
  the end) (§5.3). `slice_chars` is not rewritten as two seeks: the first build did that (two full seeks per slice,
  then the same in IR) and the two-ended row took 6-7x the `chars()` walk. The fixed cost of a non-ASCII
  `slice(5, 6)` measured 10 ns: `len` call 2, `byte_slice` 2.6, two seeks 5.4. Dropping the `len` call from the
  slice gave 9 ns; seeking the end from the start with `seek_char_from` gave 7 ns.
- An unmarked string is marked by its first seek (it is counted once) rather than walked from byte 0 on every slice.
- `str_chars` sets its count constants after the table lookup, so a hit skips them (`len` walk 184 -> about 170 us).

### 5.9 Known limits, measured in stage 2 (§7)

- More than four long non-ASCII strings indexed in turn: each comes back as a miss and costs one count (about
  14 GB/s, 8.4 us for 120 KB of all-wide text, §1.1).
- Random access costs the distance from the nearest anchor, walked a byte at a time. A word-at-a-time skip, as
  `str_chars` counts, is the lever if a row needs it.
- `while s.len() < n { s = s + "é" }`: the in-place append clears the bits (§4.3), so every `len` recounts, as
  today. Adding the piece's count to the entry inside the append's second chance is the lever.
- Runtime functions that count characters themselves (`char_count` under `pad_left`, `pad_right` and `truncate`;
  `chars_before` under `index_of`) do not use the table. Each is linear per call, the order of the work it does.
- Strings under 64 bytes take no entry: each `len` or `slice` on one scans at most 64 bytes.
- wasm: unchanged (§5.7).
- Writer-facing wording: none. These are cost limits in rare shapes, not meaning; SPEC and lib/doc stay as they
  are (decided at close-out 2026-12-02, small eval 15/15 with `chars()`).

### 5.10 For approval

1. The table of §5.1-5.3: four entries of seven words with two cursors, least recently used dropped first, one table
   per context block in the zeroed hot words, entries only for strings marked 10 of at least 64 bytes.
2. The clear rule of §5.4: clears at region entry and at the join, eviction in `mark_text_kind`, none at `wait` or a
   `Shared` step; and its failure profile (a missed clear gives a wrong answer, never a read outside the string).
3. The stage-2 rows of §7, with the two-ended row added because of item 1.

## 6. Other backends, seeds, pinned numbers

- x86-64 is translated from the arm64 routines and follows with no separate work; verified on the Ubuntu host.
- wasm has its own runtime (compiler/wasm_rt.zt) and its own zero and uniqueness tests; it imported `STATIC_RC`
  from compiler/rt.zt until stage 1a, which gives it a copy of today's value. It keeps scanning. `slice_chars` reaches the byte
  path through a builtin that answers "unknown" on wasm, so wasm does not pay a second scan per slice.
- No seed refresh: the header layout is in the code the compiler emits, not in its source language. The old seed
  builds the new compiler, and the fixed point is reached one round later.
- The runtime fingerprints (bss and code sizes pinned by the tests) are recomputed in stage 1.

## 7. Bars

Probe `docs/notes/str-index/main.zt`, 80,000 characters, macOS arm64 and Linux x86-64, best of five.

| Stage | Row | Today | Bar |
|---|---|---|---|
| 1 | ASCII `while i < s.len()` | 180 ms | <= 1.5x the `byte_len` walk (79 us today); 4x input costs <= 4.5x |
| 1 | ASCII `slice(i, i + 1)` | 1.94-2.04 s | <= 1.5x the `byte_slice` walk (213-222 us today); 4x input <= 4.5x |
| 1 | ASCII `Lexer` helpers | 1.86-2.23 s | <= 2x the `byte_slice` walk; 4x input <= 4.5x |
| 1 | `line.len()` then `line = line + " "` to 80,000 | not measured yet | linear: 4x input <= 4.5x |
| 1 | Non-ASCII rows | §1.1 | not slower than today |
| 1 | Goal-4 programs, time geomean | 1.00 | <= 1.01x, no program above 1.03x |
| 1 | Goal-4 programs, peak memory | 1.00 | equal |
| 1 | Self-build time | measured at the stage's start | <= 1.01x |
| 1 | `spawn` with a 1 MB captured text | measured at the stage's start | <= +50 us |
| 2 | one-wide and all-wide, all three walks | 0.28-3.15 s (§7.1) | <= 4x the `chars()` walk on the same text; 4x input <= 4.5x |
| 2 | all-wide two-ended walk (`slice(i, i + 1)` against `slice(n - 1 - i, n - i)`) | measured at the stage's start | <= 4x the `chars()` walk; 4x input <= 4.5x |
| 2 | Stage 1 rows | stage 1 results | unchanged |
| 2 | Five all-wide texts in turn; fixed random positions; non-ASCII append then `len`; 1,000 all-wide texts of 63 bytes | measured at the stage's start | reported, no bar (§5.9) |

Outputs: every program prints what it prints today (direction §6.4). The change is in cost only.

### 7.1 Stage 1b results (a022223, macOS arm64, 80,000 chars, best of five)

| Row | Result | Bar |
|---|---|---|
| ASCII `len` walk | 37 us (4x input: 4.1x) | <= 1.5x of 79 us: met |
| ASCII `slice(i, i + 1)` | 249 us vs `byte_slice` 212 us = 1.17x (4x: 4.0x) | <= 1.5x: met |
| ASCII `Lexer` helpers | 337 us (4x: 3.9x) | <= 2x = 424 us: met |
| `line.len()` then append, 20k / 80k | 64-73 us / 244-325 us | linear: met |
| Non-ASCII, one-wide: len / slice / lexer | 280 ms / 1.94 s / 2.33 s | not slower than today (442 ms / 2.06-2.34 s / 2.81-2.89 s): met |
| Non-ASCII, all-wide: len / slice / lexer | 420 ms / 2.70 s / 3.15 s | not slower than today (672 ms / 2.85 s / 3.56 s): met |
| Goal-4 programs (16, `ZONTAN_CPUS=1`, main 0456780 vs a022223) | time geomean 1.00x; largest group_by 1.012x (15 runs interleaved); json, tokenize, interp 0.99-1.00x | <= 1.01x, none above 1.03x: met |
| Goal-4 peak memory | equal in 15 of 16 (word_freq +16 KB) | equal: met |
| Self-build | 6.06 s vs 6.10 s = 1.006x | <= 1.01x: met |

Verify: golden 916/0 normal and under `ZONTAN_CHECK_TEXT=1`; `tools/leak_check.sh` ok; Docker arm64 verify ok (fuzz 5 seeds x 200,
0 mismatched); `--mac` verify ok (wasm golden 419/0); fuzz under the check mode seeds 11-13 x 200, 0 mismatched; Ubuntu
x86-64 (a second x86-64 host) native and no-opt golden 634/1, wasm 419/0, fuzz 5 seeds 0 mismatched; the one failure is
`tests/compress/sweep` (and the tls fixture build), which need Go 1.26 and the box has Go 1.18, so it is the host, not the change.
The spawn row is stage 1c's. `truncate` is not taught the bits (only its first `char_count` check gets faster).
In `bounded_slice` the ASCII branch sits before `slice_chars` (`text_is_ascii` then `raw_byte_slice`); keeping the
branch inside `slice_chars` measured 1.8x of `byte_slice`, outside 1.17x.

### 7.2 Stage 1c results (macOS arm64, best of 15 spawns, three runs)

| Row | Before 1c | 1c | Bar |
|---|---|---|---|
| `spawn` + `wait`, 1 MB fresh ASCII text captured | 13-16 us | 31-32 us (+16-18 us) | <= +50 us: met |
| Same, 1 MB text with a non-ASCII byte at 14 | 12-15 us | 14-15 us (+0) | <= +50 us: met |
| `spawn` with no capture | 9-13 us | 10-13 us | unchanged |
| tests/parallel/captured_text.zt (tasks and a level-B region index captured texts) | 29.2 s | 0.02 s | linear |

A first version called `str_chars` from the walk, which counts every character of a non-ASCII text: +75-80 us
for the second row, a miss. The walk only needs the two bits, so it got its own scan that stops at the first byte
>= 128 (`mark_text_kind`); the worst case, one non-ASCII byte at the end, costs the ASCII row.

Verify: golden 917/0 normal and under `ZONTAN_CHECK_TEXT=1` (in check mode the walk rescans marked strings too, so
`mark_text`'s contradiction trap covers it). On 5d17c5a: Docker arm64 verify ok (golden native and no-opt 918/0, wasm
419/0, fuzz 5 seeds x 200, 0 mismatched); `--mac` verify ok (native 927/0, no-opt 918/0, wasm 419/0); Ubuntu x86-64
on that host: native and no-opt golden 635/1, wasm 419/0, fuzz 5 seeds 0 mismatched; the one failure is
`tests/compress/sweep` plus the tls fixture build, which need Go 1.26 (the box has 1.18), as in 1b.

### 7.3 Stage 2a results (951ff6f, macOS arm64, probe best of three)

| Row | 20,000 chars | 80,000 chars | 4x input | `chars()` walk at 80,000 |
|---|---|---|---|---|
| one-wide `while i < s.len()` | 47 us | 207 us | 4.4x | 276 us |
| all-wide `while i < s.len()` | 46 us | 170 us | 3.7x | 369 us |

Both `len` rows meet the stage-2 bar (<= 4x the `chars()` walk; 4x input <= 4.5x). The `slice` and lexer rows are
unchanged (2b). ASCII rows unchanged (len 38 us, slice 289-301 us at 80,000). Verify: golden 919/0 under
`ZONTAN_CHECK_TEXT=1` on macOS; Docker arm64 ok; `--mac` ok; Ubuntu x86-64 on a second x86-64 host ok except
tests/compress/sweep and the TLS fixture, which need Go 1.26 (the box has 1.18; same as stage 1b). The table sits
inside the context padding: `context=970800` in the fingerprints is unchanged.

### 7.4 Stage 2b results (1ae19fc, macOS arm64, probe best of five)

| Row | 20,000 chars | 80,000 chars | 4x input | / `chars()` walk at 80,000 | Before 2b at 80,000 (1bd8943, one run) | Bar |
|---|---|---|---|---|---|---|
| one-wide `len` walk | 41 us | 184 us | 4.49x | 0.62x | 361 ms | met |
| one-wide `slice(i, i + 1)` | 163 us | 669 us | 4.10x | 2.27x | 2.25 s | met |
| one-wide `Lexer` helpers | 214 us | 851 us | 3.98x | 2.88x | 2.71 s | met |
| one-wide two-ended | 309 us | 1,198 us | 3.88x | 4.06x | 4.79 s | **missed** (4x input met) |
| all-wide `len` walk | 44 us | 174 us | 3.95x | 0.56x | 549 ms | met |
| all-wide `slice(i, i + 1)` | 167 us | 684 us | 4.10x | 2.20x | 2.80 s | met |
| all-wide `Lexer` helpers | 225 us | 900 us | 4.00x | 2.89x | 3.30 s | met |
| all-wide two-ended | 346 us | 1,341 us | 3.88x | 4.31x | 5.61 s | **missed** (4x input met) |

The `chars()` walk, best of five: one-wide 72 / 295 us, all-wide 80 / 311 us; single runs spread 295-377 us at
80,000, so the two-ended ratio is 3.6-4.3x run by run, and over 4x on the best-of rule the bar names.

Why the two-ended row misses: each step slices twice, and each slice is a `seek_char` and a `seek_char_from` call
that walks one character from a cursor, so the row costs about twice the one-ended `slice` row (2.2x the walk). The
same loop on ASCII text, with no seek, takes 475 us; the seeks add about 870 us over 320,000 calls, about 2.7 ns a
call (find the entry, pick the anchor, walk, store the cursor). Levers, not taken: one runtime call for both ends
when the slice is one character wide, or the front entry checked inline before the call. Neither is needed for
correctness, and the 4x-input rule holds, so the row stays linear.

Stage-1 rows unchanged: ASCII `len` walk 42 us (1bd8943 in the same session: 42 us), `slice` 300 us against
`byte_slice` 241 us = 1.24x, `Lexer` 355 us, `line.len()` then append 269 us, all at 80,000.

No-bar rows (§7 last row; probe `no_bar_rows`, sizes in characters of each text):

| Row | 20,000 | 80,000 | 1bd8943 at 20,000 / 80,000 |
|---|---|---|---|
| Five all-wide texts in turn, `slice(i, i + 1)` on each for every i | 0.94 s | 15.1 s | 0.81 s / 14.0 s |
| Fixed random positions (LCG), one-character slices, as many as characters | 74 ms | 1.22 s | 157 ms / 2.78 s |
| `while line.len() < width { line = line + "é" }` | 30 ms | 498 ms | 32 ms / 499 ms |
| 1,000 all-wide texts of 63 bytes, `slice(i, i + 1)` walk on each (42,000 slices) | 1.52 ms | 1.52 ms | 1.23-1.29 ms |

Five texts in turn and 63-byte texts are slower than before 2b (1.08x and about 1.2x). Five texts overflow the four
entries, so every slice misses: it counts the text again, then walks byte by byte from the nearer end, where the
old path counted and walked from the start once. A string under 64 bytes takes no entry, and each seek walks from
the start. Neither was profiled further; the word-at-a-time skip of §5.9 is the lever for both and for random
positions. The append row is quadratic as before (§5.9).

| Row | Result | Bar |
|---|---|---|
| Goal-4 programs (16, `ZONTAN_CPUS=1`, 1bd8943 vs 1ae19fc, best of 15, Docker arm64) | time geomean 0.998x; largest tokenize 1.024x, pipeline 1.014x | <= 1.01x, none above 1.03x: met |
| Goal-4 peak memory | equal in 16 of 16 | equal: met |
| Self-build (macOS, five interleaved rounds, best) | 6.16 s vs 6.21 s = 0.99x | <= 1.01x: met |

Check mode: golden 927/0 under `ZONTAN_CHECK_TEXT=1` (c5a5234); fuzz under check mode seeds 11-13 x 200, 0
mismatched. Verify: Docker arm64 ok (golden native and no-opt 928/0, wasm 424/0, fuzz 5
seeds x 200, 0 mismatched); `--mac` ok (native 937/0, no-opt 928/0, wasm 424/0); Ubuntu x86-64 on a second x86-64 host:
native and no-opt golden 640/1, wasm 424/0, fuzz 5 seeds 0 mismatched; the one failure is tests/compress/sweep plus
the TLS fixture build, which need Go 1.26 (the box has 1.18), as in stages 1b-2a.

### 7.5 Stage 2c: the one-character slice lever (macOS arm64, probe best of seven)

The user chose to try the inline lever of §7.4 before accepting the miss. A one-character slice reads its end from
the lead byte in IR instead of calling `seek_char_from` (§5.3). Probe runs interleaved with the 2b build in the same
session, with another session's eval jobs running (load about 4), 80,000 chars:

| Row | 2b (c2c20a5) | 2c | / `chars()` walk, 2b | / `chars()` walk, 2c | Bar |
|---|---|---|---|---|---|
| one-wide two-ended | 1,183 us | 1,092 us | 4.43x | 3.93x | met, close |
| all-wide two-ended | 1,300 us | 1,192 us | 4.14x | 3.73x | met |
| one-wide `slice(i, i + 1)` | 620 us | 617 us | 2.32x | 2.22x | met |
| all-wide `slice(i, i + 1)` | 621 us | 625 us | 1.98x | 1.95x | met |

The `chars()` walk was 267-278 us (one-wide) and 314-320 us (all-wide) best of seven. The gain is 8%, less than the
second call's share suggested: most of the remaining cost is the first call, `seek_char` (lookup, anchor, walk,
cursor store). The one-wide row is under 4x by 2%; a run where the `chars()` walk is fast can put a single
comparison over. The front-entry check inline before the call and the word-at-a-time skip of §5.9 remain the
levers if a later row needs more.

| Row | Result | Bar |
|---|---|---|
| Goal-4 programs (16, `ZONTAN_CPUS=1`, 1bd8943 vs 2c, best of 15, Docker arm64) | geomean 0.996x; json_std 1.040x and pipeline 1.025x in the batch, 1.001x / 1.000x and 1.001x / 0.998x in two reruns of best of 25 | <= 1.01x, none above 1.03x: met |
| Goal-4 peak memory | equal in 16 of 16 | equal: met |
| Self-build (macOS, five interleaved rounds, best) | 6.15 s vs 6.10 s = 1.008x | <= 1.01x: met |

Tests: tests/native/abort_text_slice_one_past_wide.zt (`slice(80, 81)` on an 80-character text of two- and
four-byte characters aborts with the usual message; dropping the `first < byte length` check makes it pass
silently, so it kills that mutant). The mixed text of tests/native/wide_text.zt (1-4 byte characters) covers the
width table; it matches under `ZONTAN_CHECK_TEXT=1`. Verify: `--mac` ok (native 939/0, no-opt 930/0, wasm
425/0); Ubuntu x86-64 on a second x86-64 host: native and no-opt golden 641/1, wasm 425/0, fuzz 5 seeds x 200, 0
mismatched; the one failure is tests/compress/sweep plus the TLS fixture build (Go 1.18 on the box), as before.

With 2c every stage-2 bar of §7 is met, so §9 point 3 no longer holds the SPEC sentence back: stage 3 may start.

## 8. Stages

| Stage | Work | Files | Verify | Model |
|---|---|---|---|---|
| 1a | Header layout: constants, zero tests to `<< 10`, review of every count-field shift; allocation-balance test for marked strings. No reader of the bits yet: outputs and timings unchanged | compiler/rt.zt, compiler/codegen.zt | Ubuntu verify, Docker, `--mac`; fingerprints recomputed | large high |
| 1b | `len` fast path, `str_chars` sets bits, constants premarked, runtime byte paths, append second chance, check mode | compiler/codegen.zt, compiler/rt.zt, lib/runtime.zt | as 1a plus the suites under the check mode; stage 1 bars except the spawn row. DONE a022223, results §7.1 | large high |
| 1c | Share walk marks strings; spawn bar; a task and a pipeline test that index a captured text | compiler/codegen.zt (`gen_share_body`; `gen_walk` knows the walked type), compiler/rt.zt (`mark_text_kind`), tests. The task-slot mark in compiler/threads.zt marks the TLS store, never a `Str`: untouched | as 1a. Results §7.2 | large high |
| 2a | Text table in the context block; `str_chars` lookup and install; eviction in `mark_text_kind`; the three clears; check mode on hits; tests/native/wide_text.zt (`len` rows) | compiler/rt.zt, compiler/regions.zt, tests | Ubuntu, Docker, `--mac`, suites under the check mode; the `len` rows of the stage-2 bars. DONE 951ff6f, results §7.3 | large high |
| 2b | `seek_char` with two cursors and the boundary test; `slice_chars` on it; wasm -1; check mode on seeks; captured_text rows; mutants; all stage-2 bars, goal-4 and self-build | compiler/rt.zt, compiler/codegen.zt, compiler/wasm_codegen.zt, lib/native.zt, lib/runtime.zt (then tools/embed.zt), tests, probe | as 2a. DONE (code e010993, tests c5a5234, probe 1ae19fc), results §7.4: two-ended row missed (4.06x / 4.31x) | large high |
| 2c | One-character slice: end from the lead byte in IR, no `seek_char_from` call | compiler/closures.zt, tests | `--mac`, Ubuntu; two-ended row, goal-4, self-build. DONE, results §7.5: two-ended 3.93x / 3.73x, met | large high |
| 3 | Delete the §11 sentence; `zontan doc` and agent-docs wording; an eval tier with the sentence gone, to see which form agents then write | SPEC.md, docs | eval run. DONE 5a33fd8: SPEC §11 sentence deleted (stdlib.zt regenerated by tools/embed.zt); no other doc carried the advice; Ubuntu verify ok (643/0, wasm 425/0, fuzz 0 mismatched); eval Small low, tasks 006, 012, 015, 5 runs each, 15/15 passed, 14/15 first attempt, agents still write `chars()` (39 mentions against 4 `slice(i, i + 1)`), results bench/results/run-str-index-3-small-low.jsonl | mid medium |

Each stage is a merge candidate on its own. Stage 1a alone changes nothing a program can observe, so it carries
the layout risk in isolation.

## 9. For approval

1. The header layout of §3.2: two text bits at 54-55 of the count word, SHARED to 53, STATIC to 52, and the rule
   that a marked string fails the uniqueness test. This is the part that is expensive to reverse: after it, the
   header documented in [d1-threads](d1-threads.md) §3.3 and [d2-parallel](d2-parallel.md) changes.
2. When to build it. The item is outside the release gates, and stage 1a edits the count paths that every gate-1
   thread also runs on. Proposed: after the gate-1 work now in flight is merged, not beside it.
3. The SPEC sentence stays until stage 2 meets its bars (§5), even though stage 1 already fixes ASCII text.

## 10. Read from the code

Checked at the start of stage 1a (2026-12-02, main 0456780 merged into `str-index`) by reading the code; the check
mode of §4.4 and the tests of 1b-1c are what test them.

- Every allocation path writes the whole header word: holds. `emit_alloc` (all paths, guard heap included, end at
  one `class << 56 | 1` store, plus SHARED under `all_shared`), `emit_clone` (allocates, copies from word 1),
  `remap_unique_large` and the adopt-large path in compiler/threads.zt (`class << 56 | 1`), statics and context
  boxes (`STATIC_RC`).
- Every in-place change of string bytes passes the uniqueness test first: not checked site by site. It matters
  only once bits are set (1b); 1b's check mode is the test.
- The count-field shifts, classified: zero tests `release`, `release_via` (`<< 8`), `emit_shared_release`,
  `release_owned` (`<< 9`, a name `LOW_COUNT_SHIFT` in compiler/threads.zt); uniqueness tests in rt.zt
  `branch_if_shared`, the `SlowUnique` stub, `unshare`, and compiler/codegen.zt list reserve and two more inline
  copies; inline-string shifts at rt.zt `inline_len` and codegen.zt `len`. Missed by the note: the claim mark at
  bit 53 (§3.2 amended).
- The share walks: `gen_share_body` in compiler/codegen.zt, generated per type by `gen_walk` for `spawn` and for
  level-B pipelines, plus one task-slot mark in compiler/threads.zt. A walk knows the type it walks, so it can tell
  a `Str` (§8 row 1c amended).
- The wasm header: its own tests, but it imported `STATIC_RC` (§6 amended).
- A `Str` not marked SHARED is reachable by the running thread only: holds by [d2-parallel](d2-parallel.md) §15.4
  (every participant borrows every SHARED object; inputs and captures are share-walked; objects born in a unit
  are not SHARED and stay with the unit until the join). Holds for level B only: level-A regions share nothing (§4.2
  amended in 1c). Tested by tests/parallel/captured_text.zt.

## Sources read and not opened

Read: this repository (its code, SPEC and measurements made here). The note names no source outside this repository.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
