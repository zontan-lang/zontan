# Memory safety: what must be trusted, and how to shrink it

Status: design, 2026-11-25 (branch `memsafe`, main at 4103c76). No compiler or runtime change is made here. §9 and
§10.4 list the decisions that are expensive to reverse and wait for the user's approval. One hole was found while writing the
note (S1, §3); its fix is stage 1.

The question: can a design make Zontan's memory safety absolute? In the strict sense, no: the hardware, the kernel
and whatever checks the program must be trusted. The useful form of the question is how small that trusted part can
be made, and what it costs against goal 4. Today a program is memory-safe if about 80,000 lines of compiler, runtime
and std are correct. The design below brings that to about 20,000 lines on arm64 (23,000 with the x86-64
translator), none of which reasons about the program being compiled: a checker of about 2,000 lines, the code
generator's fixed templates, and the assembly runtime. Everything that reasons (the type checker, lowering, the
30 passes, the analyses that remove checks, reference-count insertion, the 32,000 lines of std) stops being
trusted.

## Decisions at a glance

| Question | Decision |
|---|---|
| Is absolute safety reachable | No. The reachable goal: memory safety of every program depends only on the kernel, the seed lineage, an independent checker of the final IR, the code generator's per-operation templates and the assembly runtime (§8) |
| Main idea | Safety becomes a property of the final IR that a small checker decides, as a bytecode verifier does. It is not translation validation: the checker never compares the IR with the source, so the frontend and every pass leave the trusted base at once |
| Std | `std.native` keeps no primitive whose memory behaviour depends on an argument value. Std bodies use the checked operations user code uses and get the same check removal; the `object_at` family becomes typed slots (§5.1) |
| Check removal | Decided in one pass that writes a witness next to each access; the code generator obeys the annotation and analyses nothing. The checker verifies each witness (§5.3) |
| A rejected witness | In a user build the check stays (slower, never unsafe) and a function whose reference counts do not verify is rebuilt without the optimizing passes; in the project's own suites any rejection is a failure. A build stops only when the unoptimized form is rejected too |
| Reference counts | The checker verifies ownership on the IR after `insert_rc`: no use after the last drop, no drop of a borrowed value, in-place writes only on values proven or tested unique (§5.4) |
| Backend | Register allocation gets a validator; encoders get vectors from an independent assembler; the rest of the backend and the assembly runtime stay trusted and are tested with a guard-page heap (§5.5, §5.2) |
| Containment (SFI, wasm engine) | Rejected as the mechanism: it costs every program run time and gives no safety inside the program's heap. The kernel sandbox stays the bound on what a remaining bug can reach (§6) |
| Hardware tagging | Not now. No MTE on the development machine or in its containers, costs differ by core from single digits to several times; the design keeps pointer bits 56-59 free so it can be added (§6) |
| Formal proofs | No proof assistant now. The checker's arithmetic rules are verified exhaustively at a small integer width; revisit with publication (§6) |
| Run-time cost | Cumulative after stage 8 (§8.1): programs 0.855x geomean of the compiler before stage 1, self-build 1.089x, peak +26%. Stage bars: geomean <= 1.01x, no program over 1.02x, binaries <= +1%; the checker and the validators cost build time only (<= +10%) |
| Object layout, SPEC | No layout change. One SPEC sentence: running out of stack aborts (§3) |
| Weak points against Rust after stage 8 | Backend: an operation matrix over five runs and guard-heap fuzzing on a runner. Seed lineage: every seed refresh is a chain point rebuilt from the seed before it (`bootstrap/chain.sh`); the first listed seeds are trusted as they are. Checker: IR mutation fuzzing and a second checker written blind, test-only. x86-64: the user's Ubuntu x86-64 machine (§10) |

## 1. Where the claim rests today

User code cannot break memory safety by construction: no pointers, no `unsafe`, no FFI, every index, slice and
overflow checked (SPEC §3, §6). The claim is true only if these parts are correct (lines on main 4103c76):

| Part | Lines | Classes it can cause |
|---|---|---|
| Frontend: lexer, parser, `check`, `declare`, `body`, `types`, `exhaustive` | 8,115 | type confusion (an ill-typed program accepted), forged handles (H3) |
| `lower.zt` | 1,973 | type confusion, out of bounds (`for b in bytes` emits `raw_byte_at`) |
| Passes 0-23 and 26-29 (35 files) | 13,288 | out of bounds (six passes emit unchecked primitives, native-audit §3), type confusion (`known_variants` threads a tag test; `OVariantField` is loaded with no tag test), use after free (the passes that turn copies into in-place updates) |
| `insert_rc` and borrow inference (`rc.zt`) | 1,232 | use after free, double free |
| Facts read by the code generator (`bounds.zt`, `unique.zt`) | 1,445 | out of bounds (a check removed wrongly), use after free (a uniqueness test skipped wrongly) |
| Code generator, register allocator, arm64 encoder, layout | 8,975 | every class |
| x86-64 translator, encoder, decoder | 3,695 | every class, x86-64 only |
| ELF and Mach-O writers | 766 | every class |
| Assembly runtime (`rt.zt`, `threads.zt`): allocator, counts, share / adopt / claim walks, thread start, syscalls | 6,314 | every class, data races |
| Hash and AEAD kernels | 1,435 | out of bounds |
| `lib/runtime.zt`, `lib/runtime_math.zt` | 8,155 | out of bounds, type confusion, races, through 128 `std.native` primitives |
| `lib/std/*.zt` | 24,454 | the same |
| wasm backend (4,172) and wasm engine (3,891) | 8,063 | wasm only; the engine confines a module to its 8 GB reservation |

How checks are removed matters for the design. The final IR still holds `OIndex`, `OSetIndex`, `OTake` and checked
`OArith`; the code generator asks `bounds.zt` at each one (`index_checks_check`, `ranges_unchecked`) and omits the
check when the analysis says so. The removal is visible nowhere. The same holds for uniqueness (`unique.zt` lets the
code generator skip the `header << 8 == 256` test). Measured with `zontan ir --branches` (the kept checks) against
the final IR (2026-11-25):

| | Index, set, take sites | Check kept | Check removed |
|---|---|---|---|
| Self-build (`compiler/zontan.zt`) | 14,347 | 11,265 (79%) | 3,082 (21%) |
| The 39 programs of `bench/perf` | 3,623 | 2,476 (68%) | 1,147 (32%) |

So 4,229 accesses in these programs are safe because 1,445 lines of analysis are right, and nothing re-checks them.

## 2. Where the bugs have been

Every memory-safety hole found so far, by the part it sat in:

| Hole | Part | Found by |
|---|---|---|
| c9e94db: `"".split("ab")`, `scan_byte` compared unsigned and read past the buffer (silent on Linux) | std body + assembly routine | fuzzer, on macOS only |
| H3: a forged `Task[T]` made the result decoder read out of bounds | frontend rule missing | audit |
| F1, F6: item counts wrapped the allocation size | assembly runtime, `pipelines.zt` | audit |
| F2: `raw_byte_slice(entry, 0, -1)` | std body | audit |
| F3: the policy graph shared by threads without SHARED: counts raced, live objects freed | std body (`object_at`) | audit |
| F4: `execve_arrays` moved `sp` without a bound | code generator routine | audit |
| F5: invalid UTF-8 from `args()` / `getenv()` walked the decoders out of the text | std bodies | audit |
| S1 (this note): a large frame steps over the stack guard | code generator | reading for this note |

None came from a pass removing a check wrongly. Five of the eight sat where Zontan code or assembly uses an unchecked
primitive with a value nobody checked, one was a missing frontend rule, two are in the code generator's stack
handling. Only c9e94db was found by the test suites, and only because macOS faulted where Linux read silently.
This orders the stages: the stack and the std boundary first, a test-time detector that does not depend on luck
second, the IR checker third. The checker covers the class that has produced no known bug, but that class is also
the one the current tests are worst at seeing: a wrongly removed check changes nothing until an input goes out of
range.

## 3. Finding S1: the depth limit does not bound the stack

SPEC §6 aborts at more than 10,000 nested calls. A frame holds one 8-byte slot per SSA value
(`codegen.zt` `prologue`: `frame_bytes(out + saves + value_types.len())`), the prologue moves `sp` by the whole frame
with no probe, and the guard above the context block is 64 KB (d1-threads §3.1). Nothing bounds a frame, so 10,000
frames need not fit the 1 GB mapping, and a frame larger than 64 KB can step over the guard into the context block
(allocator state, file table, task table) or below the mapping.

Probe (macOS arm64, main 4103c76): `zontan run tests/stack/big_frame.zt > probe.zt` (then under
`docs/notes/memory-safety/probes/`), a recursive
function with 5,000 chained `let`s. Its frame is 241,040 bytes (`sub sp, sp, x17` with x17 = 0x3ad90), so the
mapping is used up near depth 4,450: depth 3,000 prints its result, depths 6,000, 9,999 and 10,001 exit 138 (SIGBUS),
optimized and `--no-opt`, where SPEC promises either a result or the abort. The run dies on the guard because this
probe's stores are dense; a frame with a 64 KB run of slots that are never stored (values that stay in registers)
would place its callee-save area inside the context block with no fault. That variant was not built. The writer of
a program controls both the frame size and the depth, so this is a hole in the claim as capabilities.md §1 states it.

Fix (stage 1):

- The depth check alone is enough when 10,001 frames of the largest size fit: frames up to 96 KB need nothing more,
  and every function agents write is far below that (the largest frame in the self-build is to be recorded by the
  stage).
- A function with a larger frame tests `sp - frame` against the mapping's limit in its prologue and aborts with
  `stack overflow` and the usual trace. One compare and branch, only in such functions.
- SPEC §6: "more than 10,000 nested calls, or a call chain that needs more stack than a task has". This turns a
  crash into an abort, which the evolution rule allows (direction §6.4).
- The same bound for the routines that move `sp` by a computed amount (`execve_arrays` got its own in c14b57c; the
  stage greps for every `sub_imm_any(.., SP, ..)` and `sub sp` with a register operand).

### 3.1 As built (stage 1)

The plan above is unsound in a mixed chain: frames up to 96 KB checked nothing, so after big frames had used the
stack down to the limit, one more 96 KB frame could step over the 64 KB guard. What was built instead:

- **Unchecked frames are small.** A function, closure thunk or parallel unit entry whose frame plus the pushed
  FP/LR pair is at most `UNCHECKED_FRAME_BYTES` (16 KB) gets no new code. Such a frame is below the guard, so the
  worst it can do is fault on the guard (fail-stop), never pass it. Memory safety rests on this inequality alone.
- **Checked frames reserve for the calls still allowed.** A larger frame tests, before pushing anything, that the
  room below `sp` (its low 30 bits, the stack mapping being 1 GB aligned) is at least
  `(12,288 - x28) * 48 KB + frame + 16 + context block + guard + 1 MB`, where `12,288 - x28` is the number of
  nested calls the depth counter still allows. So the depth counter keeps bounding the small frames that follow a
  big one: each counted call gets `STACK_PER_CALL_BYTES` (48 KB), enough for one unchecked frame (16 KB) plus a
  closure thunk, a transparent pipeline function, the runtime's program functions (largest 4.6 KB,
  `runtime.shortest`) and the assembly routines between two counted calls. If that estimate ever falls short, the
  run faults on the guard instead of aborting; it cannot go past it. 10,001 x 48 KB + 1 MB = 492.6 MB of the
  1 GB - 1 MB - 64 KB mapping (Darwin threads lose one more 16 KB page).
- **The abort.** On failure the prologue jumps to `rt.frame_overflow` with the function's own FP/LR and a fallback
  site (`file:1:1` of the function's module, created only when a check is emitted). The routine walks the frame
  records to the innermost marked return site and aborts there with "stack overflow: deep calls with large frames
  need more stack than a task has" and the usual trace; in a task the report is the task's `Err`.
- **Computed `sp` moves.** Grepped: `execve_arrays` is bounded (c14b57c); the restores of a saved `sp` (rt.zt,
  regions.zt, threads.zt) move up, not down. Region units load the caller's depth into `x28`, workers start at
  the base depth on their own task stacks, so the room invariant holds there too.
- **The wasm engine.** Translated functions run on the host's 1 GB stack and the engine accepts up to 1,000,000
  locals per function, so a hand-built module with a recursive function of large frame stepped over the guard
  (engine case `deep_frame`, 30,000 live locals: SIGBUS 138). Translated frames over 16 KB now check
  `room >= frame + 16 + context block + guard + 1 MB` and trap with `wasm trap: call stack exhausted in <function>`
  (exit 134). No per-call reservation there: the engine never sees the module's depth parameter, and the frames
  after a big one are either small (fault on the guard at worst) or checked themselves. Modules our backend emits
  bound their own depth as before. `--target wasm` has no `std.task`, so the probe ran without its task lines
  through the engine: depth 6,000 prints its result (the wasm backend keeps few of the 5,000 values live).

Numbers (macOS arm64):

| | |
|---|---|
| Probe frame | 241,040 bytes; aborts above depth 3,021 (was SIGBUS from about 4,450), 3,000 prints, opt and `--no-opt` |
| Largest frames of the self-build | 194,912 (`std_bodies`), 83,696 (`builtin_code`), 65,936 (`runtime_source.into`); about 35 functions over 16 KB |
| Largest frame of the 18 benches | 10,480 (`nbody` `advance`): no bench function gets a check |
| Code | about a dozen instructions in each checked prologue; one 27-instruction routine and one string in the runtime |

Tests: golden job `stack_room` (tests/stack/big_frame.zt generates the probe; it prints `main fits`, `task fits`,
the first line of the task's report at depth 6,000, then aborts on main at depth 6,000; the elided call count is
normalized because it depends on the frame size) on linux-* and macos-*; engine case `deep_frame`. Mutations:
`needs_stack_check` returning false makes `stack_room` fail with exit 138; removing the engine check makes
`deep_frame` fail with 138 instead of the trap.

Verification: Linux arm64 `verify: ok` (golden, wasm golden, fuzz 5x200 with 0 mismatches). macOS `verify --mac: ok`
(golden 161 s, wasm golden 332 passed). x86-64: the `stack_room` probe built with `--target linux-x86-64`, optimized and
`--no-opt`, matches tests/stack/expected in the amd64 container (exit 1, stdout and stderr identical). A/B against
main over 16 benches: every ratio within 0.96x to 1.03x (tokenize 1.027x is noise; no bench function has a frame over
16 KB), so the 1.00x bar holds.

Known and left as a fail-stop: the generated walks (drop, share, claim, `==`, `hash`, `to_str`) recurse on the depth
of the data. Their frames are far below the guard size, so a structure nested millions deep ends in a fault on the
guard, never past it. Not probed. Turning that kill into an abort needs a signal handler on an alternate stack; it
belongs with the safepoint work (D1b), not here.

## 4. The directions, evaluated

| Direction | Closes | Still trusted afterwards | Run time | Build time, size | Effort |
|---|---|---|---|---|---|
| 1. Total primitives, typed slots | every hole of §2 in std bodies; std becomes as safe as user code | the primitive routines, the compiler | the audit's first step (4 primitives made total) measured 1.009x geomean; the rest is to be measured, bar 1.01x | about +1% size | 4 parts, 705 audited call sites to revisit |
| 2. Checker on the final IR | wrong check removal, wrong reference counts, wrong variant threading, ill-typed IR: the frontend, `lower`, all passes, `bounds.zt`, `rc.zt` leave the trusted base | the checker, the backend, the assembly runtime | none | checker time, bar +10% | 3 stages; needs check removal moved out of the code generator |
| 3. Validator on machine code | register allocation (cheap: equations over the allocation, about 300 lines); a full validator would cover selection and encoding too | the validator | none | small for the allocator; a full one needs an arm64 and an x86-64 semantics, several thousand lines | allocator: one stage; full: rejected for now |
| 4. Containment (SFI, wasm engine) | a memory bug cannot leave the sandbox | everything, inside the sandbox | SFI masks every access (commonly 5-20%); the engine path runs wasm32 code without inline strings, threads, `Bytes` or sockets | none | large |
| 5. Hardware tagging | adjacent overflow and use after free, with probability 14/15 per event, in every part including assembly | the hardware | AmpereOne: mostly single digits, up to 1.43x; Pixel 8/9 big cores: 1.8-6.6x on SPEC INT 2006 (arXiv 2511.17773, 2601.11786) | none | allocator and count paths; cannot be measured on this machine |
| 6. Formal proofs | the proved piece | the proof assistant, the statement | none | a second toolchain | large per piece |

Directions 1 and 2 are complementary and neither is enough alone. Direction 1 without 2 leaves 15,965 lines of passes
and analyses trusted. Direction 2 without 1 checks IR that still calls primitives whose safety depends on values the
checker cannot see. Together they give one rule: **the only unchecked memory accesses in any final IR, user or std,
are those whose witness the checker verified**.

## 5. The design

### 5.1 Std: no primitive depends on an argument value

Today the audit's contract table (native-audit §2) has about twenty rows with a precondition on a value. After
this stage it has none. The syscall intrinsics added by [os-primitives](os-primitives.md) stages 1 to 5 (signals,
child pipes, udp, raw terminal, offset I/O and locks) were built total from the start and are not part of this
stage's work: they check their buffer bounds themselves or take no address (their rows and mutation runs are in
[native-audit](native-audit.md)). So was the SMC intrinsic of `std.smc` (`sys_smc_call`, [smc-charge](smc-charge.md)
stage 1, 2026-12-18): it tests both records with the routines of group C (80 bytes, the reply writable) and refuses
with -22 before the shim; the shim's IOKit calls read and write only those two records, and no pointer the system
returns becomes a value. Each family goes one of three ways:

- **Becomes the checked operation.** `raw_byte_at` (147 call sites) becomes `byte_at`; `poke` (87) becomes
  `set_index`; `str_from_bytes`, `put_le64`, `put_le16`, `put_be64`, `put_range` check their ranges. Std then pays exactly what
  user code pays, and the range analysis removes what it can prove. Where a hot loop keeps a check that costs, the
  answer is the one direction §3 already gives for user code: improve the analysis, which helps every program. The
  passes that emit `raw_byte_at` and `raw_byte_slice` for user code (native-audit §3) emit the checked form with a
  witness instead (§5.3).
- **Becomes a builder that cannot expose unwritten bytes.** `new_str(n)` + `put_str` + `set_byte_len` become a text
  builder whose length is the count of bytes put so far and whose `put` tests the capacity (one compare per piece,
  not per byte). `unfilled_list`, `reserved_texts` and `push_at` already have that shape for lists; the checker's
  rule for them is in §5.3.
- **Checks once per call.** Syscalls that take a buffer test `at + n` against the capacity; path arguments test the
  terminating NUL; kernels test `at` and `count` in their entry (per call, never per block); the GCM kernels' need
  for a 16-byte heap block becomes a test, not a caller's duty.

Three more rules of the same kind:

- **Typed slots replace `object_at`, `object_address`, `take_object`, `keep_object`** (21 call sites). The compiler
  holds one table of named context and process slots, each with one type and one sharing rule (per task, or process-
  wide and SHARED); `slot_get` and `slot_put` are generated per entry. F3 cannot be written against that table: a
  process-wide slot shares what is put into it.
- **A task record carries the identity of its result type**, tested at `wait`. Today only the frontend rule E0247
  keeps a `Task[T]` from being used at another `T`; after this the adopt and claim walks no longer depend on the
  frontend.
- **Every `Str` is valid UTF-8 at the boundary** (already so since 208693b); the stage adds the same test where
  bytes enter as text through `sys_read` paths that build a `Str`.

Bars: the 16 goal-4 programs A/B against main at geomean <= 1.01x and no program over 1.02x, binaries <= +1%, peaks
equal; the audit's verdict tables re-issued with every row "checked by the primitive" or "checked operation".

#### 5.1.1 Stage 3 part 1: plan (2026-12-05)

Counted on main afa8b351: the four primitives have 82 calls in `lib/` (the "21 call sites" above counted only the
slot tables). They fall in six groups, and each group gets its own total replacement:

| Group | Uses | Replacement |
|---|---|---|
| A. Named slot tables: policy (`runtime.zt` 7250-7296, process-wide), TLS root store (9699-9806, per task), open files (3245-3382, per task), web host, origin, page, entries (`wasm_host.zt` 378-384, `web.zt` 324-330, 1509-1558, 1717) | 17 | typed slots, below; `policy_table`, `tls_slots`, `web_slots`, `file_table` go with them |
| B. An object kept in a `List[Int]` word of another object: child io (`runtime.zt` 6602-6620), pending TLS record (9869-9920), TLS session (`tls.zt` 27-80) | 13 | a typed cell `List[Option[T]]` and `swap_item`; the session, whose type the runtime cannot name, in a box |
| C. `Bytes` read as `Str`: `compress.zt` 289, 1167, `tls_client.zt` 559, 601 | 8 | the existing `set_byte_len(Bytes, Int)`; `Bytes` overloads of `sys_read` and `sys_send` |
| D. Identity of two objects: `web.zt` 197, 767, 792, 954, 1001 | 14 | `same_object[T](a: T, b: T) -> Bool` |
| E. `lazy` erases its argument type: `web.zt` 165-174 | 4 | a box for `Held[A]`; `closure_code[A, R](f: fn(A) -> R) -> Int` for the view's code word |
| F. The wasm host boundary: texts handed to the host by address (`wasm_host.zt` 475, `web.zt` 651-889, `web_dom.zt` 51, 515-520), texts the host fills (`web.zt` 1721-1744) | 26 | an address may leave the module (`text_address(s: Str) -> Int`, total), it never comes back as an object: the test DOM and the inbound texts go through a per-task typed slot of texts and an index |

Primitives after part 1, each total:

- `slot_put[T](name: Str, value: T)`, `slot_get[T](name: Str) -> Option[T]`, `slot_take[T](name: Str) -> Option[T]`.
  `name` must be a constant naming an entry of the compiler's slot table (`compiler/slots.zt`: name, type as
  written, per task or process-wide, inherited by spawned tasks or not); the code generator compares `T` with the
  entry's type and stops the build on a difference. A process-wide `slot_put` shares the value first (F3 cannot be
  written); `slot_take` on a process-wide slot is a build error. A per-task slot is not copied into a spawned task
  unless the entry says inherited, and then it is shared on the copy.
- `swap_item[T](xs: List[T], at: Int, value: T) -> T`: bounds-checked, writes in place even when `xs` is aliased
  (the code generator lists it with `poke` among the writes), returns the old item with its count.
- `keep_boxed[T](value: T) -> fn() -> Unit` and `unboxed[T](box: fn() -> Unit) -> Option[T]`. The box is a closure
  whose only capture is the value and whose code is a stub generated once per `T` that returns `()`. The stub's
  address is the type identity of `T`: unique per type in one binary and unforgeable, because only `keep_boxed[T]`
  builds a closure with that code. `unboxed` compares the code word; calling a box does nothing. wasm: the stub's
  table index.
- The task record gets one word: the type identity of its result (the same stub address), written at `spawn`,
  compared at `wait`; a difference aborts ("task result type differs"), which checked code cannot reach.
- `same_object`, `closure_code`, `text_address`, `sys_read(Bytes)`, `sys_send(Bytes)`.

To check first: the TLS root table is copied word for word into a spawned task (`threads.zt` copy_inherited_state),
so a child sees the parent's store without a count; a child's `set_ca_certs("")` then drops it. Probe before the
change (parent sets roots, child clears them, parent connects); if it faults it is hole F7 and gets a fixture. The
open-files table holds uncounted addresses of `File`; a `File` dropped without `close` was still flushed at exit
under `--guard-heap` on macOS (probe 2026-12-05), so find what keeps it alive before typing the slot.

Checked first (2026-12-05): the TLS root store is not a hole. native-audit row 7637 already covers it: spawn marks
the store shared and the parent keeps a count for the child (`share_kept_store`, `keep_store_for_child`,
`TASK_KEPT_STORE`), and count operations by a task that does not own an object do nothing. Probes (parent clears
first, then child clears; three children) under `--guard-heap` on macOS: no fault. The open files: a dropped `File`
is closed by its drop hook (`file_dropped`, `shut_file`, `forget_file`), which removes its table entry, so the table
never held a dead address.

As built, group A (typed slots):

- `slot_full(name) -> Bool`, `slot_get[T](name) -> T`, `slot_take[T](name) -> T`, `slot_put[T](name, value: T)`.
  Not `Option`: an empty `slot_get` or `slot_take` and a full `slot_put` abort ("slot `name` is empty", "is full")
  at the call's site, and std tests `slot_full` first. That keeps the code generator free of `Option` layouts and
  drops. A slot of type `Int` is a plain word: no empty test, `slot_put` overwrites.
- `name` must be a text constant (the code generator finds the `OStr` that defines it). The shown type of `T` is
  compared with the entry's written type (`_` arguments match any instance, for `Hosted[_, _]`), and one slot holds
  one shown type per binary; either difference stops the build. `slot_take` of a process-wide or `Int` slot stops it.
- Per-task slots are one context block, `rt.slot_words`, one word each, before `hot_end`, so a spawned task starts
  with them zero; spawn copies only the inherited words (the two TLS root words). It replaces the TLS table and the
  64 KB open-files table of every task. Process-wide slots get one bss word each on first use; `slot_put` there
  shares the value before storing it. wasm: one data word per name.
- Open files: the per-task slot `open_files` holds `List[OpenFile]`, a record of the `File`'s state, buffer and path
  (never the `File` itself, or its drop hook would never run); `FILE_SLOT` is the index in that list. The limit of
  8,191 open files per task stays.
- The web host slot and the origin slot were both word 0 of the old web table; named slots end that collision.

As built, groups B-F and the task word (2026-12-06):

- B: no struct changes. `Child` lives in std.process and cannot name the runtime's `ChildIo`, so each cell list is a
  per-task slot of `List[Option[T]]` and the object's state word holds the index: `child_io` (index in `CHILD_IO`),
  `tls_pending` and `tls_sessions` (index plus one, 0 = nothing). A free cell (`None`) is reused before the list
  grows. std.tls names `Session` itself, so the session needs no box. The four new slots are per task and not
  inherited; the context block grows 32 bytes.
- `swap_item[T](xs, at, value) -> T` is bounds-checked, writes in place, counts the new item and returns the old one.
  It refuses `Float` and inline items (build error).
- C: compress uses `set_byte_len(Bytes, Int)`; tls_client uses `sys_read_bytes` and `sys_send_bytes`, new names
  because an overload is picked by its first argument; the code generators send them to `sys_read` and `sys_send`.
- D: `same_object[T](a, b) -> Bool`, a word compare; refuses `Float`.
- E: `keep_boxed[T](value) -> fn() -> Unit`, `box_holds[T](box, like: T) -> Bool` and `unboxed[T](box, otherwise: T)
  -> T` (not `Option`, which keeps `Option` layouts out of the code generator), `closure_code[A, R](f) -> Int`. One
  stub per type: a code word that returns `()`, a drop that releases the capture, a share body when tasks cross.
  wasm: two table keys, the capture at offset 24. `lazy` keeps a box of `Held[A]` and a `same` closure.
- F: `text_address(s) -> Int`. Texts go to the host by address when hosted, by index into the differ's held texts in
  the test DOM, which takes the text list and checks every index. Inbound host texts are pushed into the per-task
  slot `web_inbound` and come back by address, found and removed there; an unknown address is unreachable. The JS
  host protocol does not change.
- `object_address`, `object_at`, `keep_object` and `take_object` are deleted.
- The task word: `TASK_RESULT_TYPE` (offset 160 of the task block, 168 bytes). `spawn` passes the address of the box
  stub of the closure's result type in x3 and the spawn routine stores it; the hidden connection tasks of `serve`
  store 0 and are never taken. `wait` reads the record's word before the take and aborts "task result type
  differs" when it is not the stub of the type it takes. wasm refuses `std.task`, so it has no word. Mutation: a
  build that stores 1 at spawn aborts at the first `wait` of the probe (Int, Float, Unit, Str, struct, List,
  Result results; normal, `--no-opt` and `--guard-heap` pass).

Results (2026-12-06, tree 748692f8 against merge base afa8b351):

- Verify: Ubuntu x86-64 ok (golden 712/712 native and `--no-opt`, fuzz seeds 1-5, checks 643 s); Docker arm64 ok
  (golden 1010 `--no-opt`, wasm 452, checks 541 s); macOS `--mac` ok (golden 1018 native, 1009 `--no-opt`, wasm 452,
  checks 522 s). The wasm and native fixed points hold.
- A/B on 19 benches (5 runs, then 15 runs on the five outliers): geomean 1.003x, peaks equal (json 176 -> 177 MB).
  Over the 1.02x bar once: ledger 1.028x and 1.031x in two runs, but its binary is byte-identical under both
  compilers, so this is run noise, not code. json 1.046x (5 runs) fell to 1.017x (15 runs).
- Binary size (bar +1%): compiler 21,695,363 -> 21,729,731 bytes (+0.16%). Bench binaries, geomean 1.004x; MISSED for
  programs that open files or use sockets or TLS: file_offsets 1.106x, http_unix 1.049x, download 1.021x, https
  1.021x, fanout 1.010x, tls_conns 1.011x. Cause: the open-file list, the child cells and the TLS cells are typed
  slots with `List[Option[T]]` code instead of a raw table.
- Web page (bench/perf/web table, brotli): 34,686 -> 35,534 bytes (+848, +2.4%). Cause: typed slots, `keep_boxed`
  stubs and the text index in web.zt. The 27.6 KB bar was already missed before this stage.

#### 5.1.2 Stage 3 part 2: plan (2026-12-06)

Plan; step 0 is built ("As built, step 0" at the end of this section). Counted on main c370e882, in `lib/` (`compiler/stdlib.zt` is the std source
embedded by `tools/embed.zt` and is regenerated, not counted; `compiler/` calls none of these): `new_str` 131 calls
(107 outside tests), `put_str` 23, `set_byte_len` 16, `put_str_word` 12. `unfilled_list`, `reserved_texts` and
`push_at` are emitted by passes and already have the builder shape; part 2 leaves them to V4 (§5.3).

What is wrong today: `new_str(n)` returns a text of length n whose bytes were never written, so in every buffer
`byte_len` means the capacity and the count of written bytes lives beside it (`at`, `size`, `FILE_USED`). `put_str`,
`set_byte_len` and every read into a buffer then trust that arithmetic.

| Question | Decision |
|---|---|
| Type, layout, public name | No new type, no layout change, nothing public. A builder is a heap `Str` whose length word counts the bytes written; its capacity is the size class the header already holds (`capacity_bytes`), the pair `+` in place already uses |
| Constructors | `str_with_room(n)`: length 0, capacity >= n. `zeroed_str(n)`: length n, every byte 0. `new_str` is deleted |
| Who writes decides the form | A callee that writes a whole range per call (a text append, a read) appends to a room buffer and advances the length itself. A loop that writes words at offsets (`put_le64`, `put_range`, `b[i] = x`, kernels by offset) writes inside the length of a zeroed buffer, and its range check is part 3's |
| Growth | None inside a primitive. Std grows as today: a bigger room buffer, the old one appended |
| At capacity | `append_text` aborts at the call's site ("no room in the text", a std bug, as a full slot is). A read never aborts: no room returns `-ENOBUFS` without a system call, so a full buffer cannot look like end of input |
| Syscalls | Part 2 owns every syscall that advances a length (`sys_read`, `sys_read_bytes`, `sys_pread`, `sys_recvfrom`, `sys_getdents`, `sys_readlinkat`). Part 4 keeps the ones that only read a buffer or fill a fixed record, the path arguments and the kernels |
| UTF-8 | Stays a rule of the boundary, at no new cost: a text appended from whole texts is valid at every step, and a buffer a read filled is bytes until `valid_utf8` or `lossy_text` passes it (the tests exist; two inner exits to follow, below) |
| `Bytes` | One set of builtins on the erased object; std keeps `to_bytes(zeroed_str(n))`. Only `shorten` and the read get a `Bytes` name, as `set_byte_len` and `sys_read_bytes` have today. `compiler/` stays `Bytes`-free |
| wasm | The same builtins in `wasm_codegen.zt` with the same tests (`shared`, `capacity_bytes` of `wasm_rt.zt`); there the capacity test is the only defence, an access outside an object does not trap |
| Checker | No rule. A room buffer is a valid `Str` at every instant, so nothing like V4's "not read before the fill ends" is needed |
| Seeds | No refresh: `compiler/` calls none of these, so the committed seeds compile it unchanged |

Call sites by how the buffer is filled (`new_str` outside tests, 107):

| Group | `new_str` | Other calls | Replacement |
|---|---|---|---|
| A. Text assembled from texts: `runtime.zt` pad 1533, join 2109, copy 2679, exec blob 3432; the writers of `json.zt` and `csv.zt` | 9 | `put_str` 14, `set_byte_len` 3 | `str_with_room` + `append_text`; the `at` counters and the three `set_byte_len` go, the writers' `Writer.at` becomes `byte_len(buffer)` |
| B. Buffers a read fills, and their growth: `runtime.zt` files, streams, connections, datagrams, pipes, link targets, directory entries (19), `grown_to` 2439, child stream 6869, the `File` write buffer 3258; `tls_client.zt` 2065, `tls_record.zt` 247, `wasm_host.zt` (4) | 28 | `put_str` 9, `set_byte_len` 8 | `str_with_room` + `sys_read_more`, `room` where `byte_len` meant capacity; a refill is `shorten(buffer, 0)` first; the two moves of a tail to the front (5458, 10366) are the slice they already take, `shorten(buffer, 0)`, `append_text` |
| C. Fixed records the kernel or the host writes, and texts built from words: stat, sockaddr, pipe, wait status, termios, window, sandbox error, canonical path (18), `ipv4_sockaddr` and `peer_host` (2), `calendar.zt` 123, `web.zt` 1501 and 1722 | 23 | `put_str_word` 12, `set_byte_len` 3 | `zeroed_str`; `put_str_word` tests `at + 8 <= length`; `shorten` |
| D. Byte buffers of std modules, written by offset: `crypto.zt` 10, `compress.zt` 8, `tls_cipher.zt` 18, `tls_record.zt` 4, `tls_rsa.zt` 3, `tls_x25519.zt` 3, `tls_ec.zt` 1 (and 24 more in their tests) | 47 | `set_byte_len` 2 | `zeroed_str`; `shorten`. Their writers (`put_le64`, `put_le16`, `put_be64`, `put_range`, the kernels) are parts 3 and 4 and are not touched here |

Primitives after part 2, each total. "Writable" below means: a heap object (not inline), not static, and SHARED
only when this task owns it (`branch_unless_own`); the test reads the header word the capacity needs anyway.
`capacity_bytes` of a static object is -15 and today's `put_str` compares unsigned, so the test comes first.

- `str_with_room(n: Int) -> Str` and `zeroed_str(n: Int) -> Str`. Always a heap object, also for n <= 7 (a short
  heap text can already reach user code: std.json's `json_text` returns its buffer whatever the length; step 0's
  fixtures compare a short heap text with the inline one). n < 0 aborts like a size that
  cannot be allocated, before `n + 16` is computed. `zeroed_str` shares the zeroing loop of `new_list`; a large
  block that came fresh from `mmap` is not cleared again.
- `append_text(dst: Str, text: Str) -> Unit`: the fast path of today's `+` in place without the uniqueness test:
  `dst` writable and `length + byte_len(text) <= capacity`, else abort; copy; store the length. It writes in place
  when `dst` is aliased (a `File` and its `OpenFile` record hold the same buffer), listed among the writes with
  `poke` and `swap_item`. It clears the two text-kind bits of the header when one is set, since they describe the
  old content.
- `room(s: Str) -> Int`: capacity minus length, 0 when `s` is not writable.
- `shorten(s: Str, n: Int) -> Unit` and the `Bytes` twin: aborts unless `0 <= n <= length` and `s` is writable.
  The length word has no other writer left: `set_byte_len` is deleted.
- `sys_read_more(fd: Int, buffer: Str, count: Int) -> Int` and `sys_read_more_bytes`: the kernel writes at data +
  length, at most `min(count, room)` bytes, and a result > 0 is added to the length. `count < 0` or a buffer that is
  not writable returns `-EINVAL`, no room returns `-ENOBUFS`. `sys_pread` takes the same form (one call site).
- `sys_recvfrom`, `sys_getdents`, `sys_readlinkat` keep their signatures and fill the whole buffer: the bound
  becomes the capacity instead of the length word, the kernel writes from byte 0, and the length becomes the result.
- `put_str_word(dst, at, word)`: aborts unless `0 <= at` and `at + 8 <= length`.
- Deleted when the last call site is gone: `new_str`, `put_str`, `set_byte_len`, the `at` forms of `sys_read` and
  `sys_read_bytes`. New names, not new arities, so old and new forms coexist and every commit builds.

Why these hold without a checker rule: (1) the length of an object never exceeds its capacity and the capacity
never changes; (2) every byte below any length the object ever had was written, by the program, the kernel or the
zeroing loop; (3) a read stores the length after the kernel returns. So a `Str` or `Bytes` read whose index was
proven below a length taken earlier stays inside written bytes after a `shorten`: V3 (§5.3) needs no rule that a
write ends a length fact. Two tasks cannot both write one buffer, by the writable test.

Alternatives, and why not:

- **A `TextBuilder` type with `append` and `finish`.** `finish` would be the one place for a UTF-8 test and a
  half-built text could not be used as a `Str`. It costs a type in the frontend and a second way to do what `+`
  does, which [byte-search](byte-search.md) §5 rejected for user code; and the test at `finish` is a pass over every
  joined text for something appending whole texts already guarantees.
- **`+` alone, with `str_with_room` for the first size.** The purest form of "std pays what user code pays", and
  allowed at any site where it measures equal. Not the rule: `+` has value semantics, so the buffers held through a
  handle (`File`) cannot use it, and on a struct field it measured 1.01x to 1.13x behind std's own buffer
  (byte-search §1.3).
- **Zero every buffer.** One line in the code generator and no capacity rule. Rejected for groups A and B: a file
  read would clear the whole buffer before the kernel fills it, and each `File` would clear 64 KiB when opened.
- **Room buffers for group D too**, every writer extending the length. It adds a capacity load and a length store
  to each `put_le64` of an inner loop and gives the range analysis a fact it cannot remove; a zeroed buffer makes
  those writes ordinary range checks, which part 3 removes where it can prove them. The price is one clearing pass
  per buffer, measured in group D.
- **Retyping the runtime's byte buffers as `Bytes`**, so that only a validating conversion makes a `Str`. Right in
  the long run and blocked today: `lib/runtime.zt` is compiled for wasm, where `Bytes` is a build error. Trigger:
  wasm `Bytes`.

To check first, before group A:

- Does the owner of a `File` keep writing after a spawned task captured it? If the share walk marks `file.buffer`
  SHARED, the writable test must take the owner branch there; a probe (spawn with a captured `File`, then write
  from both sides) under `--guard-heap` settles it and becomes a fixture.
- Does `--guard-heap` end an object at its requested size or at its class size? A room buffer is written up to the
  class size; if the guard page follows the requested size, `str_with_room` asks the allocator for the class size
  under that flag.
- The exits where a read buffer becomes a text were checked on c370e882 and are tested (`read_file`, lines,
  connections, HTTP bodies and targets, child output, link targets, directory entries, arguments, environment),
  except two inner ones: `canonical_path` (7561) and the link target at 7821. Follow each to its users and add
  `valid_utf8` where a text can leave std.

Order of work, one commit each, std regenerated with `tools/embed.zt` in every commit that touches `lib/`:

| Step | Content | Verify point | Model |
|---|---|---|---|
| 0 | The new builtins in `codegen.zt` and `wasm_codegen.zt` beside the old ones, the gate and the capacity test in one shared runtime routine each; fixtures in a std-internal test file (every abort and every refused read, native and wasm); mutation run: each test removed alone fails a fixture, and `zeroed_str` over a block that was filled with 0xFF and freed reads back zeros | golden on macOS, Ubuntu x86-64 and Docker arm64, wasm; no call site changed, so bench binaries of programs that reach none of them are byte-identical | large high |
| 1 | Group A | Ubuntu verify; A/B on the goal-4 programs and on `json_std`, `csv`, `append_text`, `report`, `pipeline`; sizes of hello, `json`, `report` | large high |
| 2 | Group B | Ubuntu verify, `--mac`; A/B on `http`, `http_server`, `http_unix`, `download`, `https`, `file_offsets`, `child_lines`, `datagrams`, `copy`, `scoped_reads`; sizes of `file_offsets`, `http_unix`, `https`, `download` (the rows part 1 missed) | large high |
| 3 | Group C | Ubuntu verify; sizes again | large high |
| 4 | Group D | Ubuntu verify, `--mac`; the rows of `aead`, `deflate`, `hash`, `hmac`, `encode`, `rsa`, `https` against their own bars | large high |
| 5 | Delete the old builtins; native-audit §2 rows re-issued (`new_str`, `put_str`, `set_byte_len`, `put_str_word`, `sys_read`, `sys_pread`, `sys_recvfrom`, `sys_getdents`, `sys_readlinkat`) and the verdict rows that cite them; mutation table extended; results under this plan | full verify on the three hosts, fixed points | mid medium |

Bars: §5.1's (A/B against main geomean <= 1.01x, no program over 1.02x, binaries <= +1%, peaks equal), read after
every step and not only at the end. Size is the bar part 1 missed, so: a step that adds more than 1% to any measured
binary stops and moves its tests out of line into the shared routine before the next step starts. Group D has no
goal-4 program; its rows keep the bars they have in [goals](../goals.md), and a row that the clearing pass pushes
over its bar is recorded with its measured cost and goes to part 4, where the kernel that fills that buffer can
take the appending form of a read.

Open, for the user: none blocks the work. The three choices that would be a different plan if refused: no public
builder (std-private names only, so everything here is cheap to reverse); UTF-8 stays a boundary rule and is not
made a type rule until wasm has `Bytes`; group D pays a clearing pass instead of a second write rule.

The checks above, answered before step 0 (2026-12-06):

- A `File` captured by a spawned task: std already sends a write from a task that does not own the file state to
  `borrowed_file_write` (`file_write_result` tests `owned_here`), and the owner keeps writing its buffer;
  `tests/native/file_writers.zt` `shared_with_task` covers it. The writable test takes the owner branch either way.
  Step 0 adds the same case for a room buffer (below); `file_writers` runs under `--guard-heap` once group B
  converts the `File` buffer.
- `--guard-heap` ends an object at its class size (`guard_alloc_in_region` places it at block end minus the class
  bytes, the large path too; §5.2.1). `str_with_room` needs no change under the flag. Settled by reading.
- The two inner UTF-8 exits (`canonical_path`, `link_target`) feed only the macOS seatbelt profile and reach no user
  code. They still make a `Str` from kernel bytes, so `valid_utf8` goes in when they move (canonical path in group
  C, link target in group B); a failed test leaves the alias out of the profile, which denies.

As built, step 0 (2026-12-06):

- Builtins in `lib/native.zt`: `str_with_room`, `zeroed_str`, `append_text`, `room`, `shorten` (Str and Bytes),
  `sys_read_more`, `sys_read_more_bytes`. Native: one runtime routine each in `rt.zt`, emitted only when a program
  calls it, sharing `branch_unless_writable` (inline, static, then SHARED and not owned) and `forget_text_kind`.
  `append_text` and `shorten` return a flag and the call site branches to one static abort stub per site, so the
  refusal texts are "no room in the text" and "cannot shorten the text", for a full buffer and a buffer the task
  may not write alike. `str_with_room(n)` and `zeroed_str(n)` with n < 0 abort "out of memory: allocation too
  large", as any size that cannot be allocated. wasm: the same routines in `wasm_rt.zt` (writable = none of the
  three high header bits; no inline texts, no tasks there), aborts through `RAbort` with the same texts. The fresh
  `mmap` block is cleared again by `zeroed_str`; skipping it is measured in group D.
- `shorten` clears the text-kind bits and does not evict the char-offset table: an entry is read only while the
  header says wide, and a heap text gets that bit only from the count routine, which installs a fresh entry, or
  from `mark_text_kind`, which evicts first. `append_text` and the read do the same.
- An optimizer bug this step exposed: `char_views.zt` assumed a `Str` never changes. `view_chars` and the ASCII
  copy that turns `len(text)` into `byte_len` now stop when the text may change after the view: a text-writing
  builtin (`append_text`, `shorten`, `put_str`, `put_str_word`, `set_byte_len`, `poke`, the reads) on it, a call to
  a function that writes a text it did not make itself (fixpoint) with a non-scalar argument, a closure call whose
  targets include such a writer, or a parallel op. Bench and golden binaries are byte-identical to 3ba3aa47 (1,455
  of 1,473 on three targets; the other 18 fail to build on both sides: library shapes and test-only files).
- Fixtures: `tests/builders/std/builders.zt` (15 tests: both constructors, a freed block of nonzero bytes read back
  as zeros, a text with room taken back from the free list starts empty, appends of inline and heap pieces, short heap text equal to the inline one, room of static and inline
  texts, character counts and slices after appends, shortens and reads, refused reads that make no system call, a
  read capped by count and room, a full buffer refused rather than taken for end of input), run as
  `builders_std` in golden (also `--guard-heap`). Abort programs in `tests/builders/`: append past room (inline and
  heap piece), append to a static and an inline text, shorten past the length, below zero, a static text,
  `str_with_room(-1)`, `zeroed_str(-1)`; the same output on wasm. `task_owner_and_child` (native only): the owner
  appends before spawn, after spawn and after wait; the child's append to the captured buffer aborts inside the
  child, so `wait` returns `Err` with the trace and the process exits 0.
- Traces of the allocating builders: `str_with_room` and `zeroed_str` abort from the allocator, which has no site
  of its own, so their trace comes from the frame walk. Their call marks the inlined callers as its return site
  (native, as a call to a transparent function does) and sets `DEPTH` and the call site first (wasm, as `sort_by`
  does), so `str_with_room(-1)` in a std function prints `called from` the user's line the same in the default
  build, `--no-opt`, `--guard-heap` and wasm, also through two inlined levels. Seen first as a difference between
  the default and `--no-opt` golden passes on the Linux x86-64 verify; not a platform difference (macOS `--no-opt`
  printed the line too). Found on the way, pre-existing and not fixed here: other runtime routines that allocate a
  size the program chose abort the same way and lose the inlined callers in an optimized build, and every user
  frame on wasm: `range(0, n)` with n = 2^61 in a function called from `main` prints `called from` only with
  `--no-opt` (main 3ba3aa47, macOS). The OOM programs in `tests/native` all abort in `main`, so no golden case
  shows it.
- Mutation run (the `zt-mutants` harness, each change alone in a scratch copy, compiler rebuilt; checks: the
  abort programs native and `--guard-heap`, `zontan test std.builders` default, `--guard-heap`,
  `ZONTAN_CHECK_TEXT=1`):

| Mutant (native) | Change | Killed by |
|---|---|---|
| `writable_inline` | branch_unless_writable: inline test dropped | append_to_inline, std tests |
| `writable_static` | static test dropped | append_to_static, shorten_static, std tests |
| `writable_shared` | SHARED + owner test replaced by a jump | task_owner_and_child |
| `append_inline_end` | append_text: end check of an inline piece | append_past_room |
| `append_heap_end` | end check of a heap piece | append_heap_past_room |
| `append_word_past_room` | inline piece stored as a word past the room | --guard-heap: append_past_room, append_heap_past_room, std tests |
| `append_length` | length not stored after the copy | abort programs, task case, std tests (time out) |
| `append_forget_kind` | text-kind bits kept | std tests (slice after append), CHECK_TEXT |
| `room_writable` | room: writable test dropped | append_past_room, std tests |
| `shorten_bound` | shorten: n <= length test dropped | shorten_past_length, shorten_below_zero |
| `shorten_forget_kind` | text-kind bits kept | CHECK_TEXT only (a stale wide bit is slow, not wrong) |
| `read_negative_count` | read: count < 0 test dropped | std tests |
| `read_no_room` | no-room test dropped | std tests |
| `read_clamp` | min(count, room) replaced by count | --guard-heap std tests |
| `read_forget_kind` | text-kind bits kept | std tests (slice after a read of wide bytes) |
| `read_length` | length not advanced | std tests |
| `with_room_zero` | zeroed_str: clearing loop dropped | std tests (freed nonzero block) |
| `zeroed_length` | zeroed_str: length not stored | std tests |
| `with_room_length` | str_with_room: length 0 not stored | std tests (not under --guard-heap: fresh pages are zero) |
| `with_room_saturate` | negative size not saturated | with_room_negative, zeroed_negative |
| `refusal_branch` | codegen: branch to the abort stub dropped | every abort program |
| `inlined_callers` | codegen: no return site for the inlined callers after an allocating builder | with_room_negative, zeroed_negative |

All 22 killed; the unchanged tree passes every check. Two survivors of the first run became fixtures (`append_heap_past_room`, the slice after a read), a third (`shorten` evicting the char-offset table) was removed as dead code, a fourth became the negative-size programs.

Wasm (`compiler/wasm_rt.zt`, `compiler/wasm_codegen.zt`; checks: the abort programs built `--target wasm`, the
`std.builders` test image built for wasm):

| Mutant (wasm) | Change | Killed by |
|---|---|---|
| `append_writable` | append_text: writable test dropped | append_to_static, append_to_inline |
| `append_capacity` | capacity test dropped | abort programs and std tests (time out) |
| `append_length` | length not stored | abort programs and std tests (time out) |
| `room_writable` | room: writable test dropped | append_past_room, std tests |
| `shorten_writable` | shorten: writable test dropped | shorten_static |
| `shorten_bound` | n <= length test dropped | shorten_past_length, shorten_below_zero |
| `read_negative_count` | read: count < 0 test dropped | std tests |
| `read_writable` | writable test dropped | std tests |
| `read_no_room` | no-room test dropped | std tests |
| `read_clamp` | min(count, room) replaced by count | std tests |
| `read_length` | length not advanced | std tests |
| `with_room_zero` | zeroed_str: clearing dropped | std tests |
| `zeroed_length` | zeroed_str: length not stored | std tests |
| `with_room_length` | str_with_room: length 0 not stored | std test of a text taken back from the free list |
| `with_room_saturate` | negative size not saturated | with_room_negative, zeroed_negative |
| `refusal_branch` | codegen: branch to the abort stub dropped | every abort program |
| `builder_depth` | codegen: `DEPTH` not set before an allocating builder | with_room_negative, zeroed_negative |
| `builder_inlined_site` | codegen: no call site for the inlined callers | with_room_negative, zeroed_negative |

All 18 killed; the unchanged tree passes every check. `with_room_length` survived the first run: wasm memory starts
zero, and wasm `free` keeps the free-list link in word 8, the length word, so only a block freed onto a non-empty
list comes back with a nonzero length. The std test frees two texts of one class, then takes one back.

Verify point on the final tree: Ubuntu x86-64 golden 723/0 default and `--no-opt`, wasm 462/0, fuzz 5 x 200
0 mismatched; Docker arm64 golden 1,021/0 both passes, wasm 462/0, fuzz 0 mismatched; macOS golden 1,029/0,
`--no-opt` 1,020/0, wasm 462/0, wasm fixed point kept; byte-identity as above, 1,455 of 1,473.

As built, group A (2026-12-06):

- Moved onto `str_with_room` + `append_text`: runtime pad (1533), join, copy and the exec blob; the json and csv
  `Writer` is `{ buffer, capacity }` and `put` grows when `byte_len(buffer) + byte_len(text) > capacity` to
  `str_with_room(max(needed, 2 * capacity))`. `capacity` is the requested size, a lower bound of the real room;
  `append_text` checks again, so a stale lower bound only costs a grow, never safety. Calling `room` per put cost
  3.6-4.5% on json_std; the field brought it to 0.98-1.01.
- Call-site fast path in `codegen.zt` (`append_inline_piece_in_place`): when the destination is a heap text, the
  piece is inline, the header has no bit of `PLAIN_HEAP_TEXT_REFUSING_BITS` and `length + 8 <= capacity`, the piece
  is stored as one word and the length written without a call. Anything else takes the `append_text` routine.
  `str_with_room` stays a routine: the abort frame walk needs its frame record for the `called from` line (inlining
  it at the site was 1.009x faster and lost that line in the optimized and `--guard-heap` builds).
- Sizes against 6b17de44: 19 goal-4 programs +0.14% to +0.37% (json_std +880 B, others +304..+464 B); hello
  linux-arm64 147,984 -> 148,288 B (+0.21%), macOS 120,835 -> 120,915 B (+0.07%). Bar +1% met.
- A/B, Docker arm64, 19 programs: geomean 1.0060x (best of 7), 1.0023x (best of 15). Peaks equal.
- Missed: `report` 1.012-1.026x over nine best-of-15 runs (mean ~1.019; bar: none above 1.02, three runs above).
  Cause: the `padded` fill loop, 10-14% of `report`. Each fill character takes the call-site path (~25
  instructions) and the length goes through memory (`str [x0,#8]`, then the next iteration's `ldr [x0,#8]`), where
  `put_str` kept the position in a register (~18). Options: a primitive that writes n copies of a byte in one call,
  or keeping the length in a register across a loop of appends (codegen). Accepted by the user (2026-12-06): the
  cost is the check stage 3 buys, and the options revive an unchecked write path or grow every append site;
  revisit after step 5 with a primitive that writes n copies of a byte.
  Tried and dropped: space runs from a `List[Str]` constant (1.047-1.052x worse: a List constant is allocated at
  each use, and `Str ==` calls `rt.str_eq`). Worth knowing: List constants are not static objects yet.
- Mutation run: the 23 step-0 mutants plus five call-site mutants (`site_dst_inline`, `site_piece_inline`,
  `site_refusing_bits`, `site_capacity`, `site_length`). The first run left `append_forget_kind` alive: with the
  call-site path in front, nothing reached the routine's copy path with a text-kind bit set. New test "the
  character count follows an append of a long piece" (a heap piece after a counted text) kills it. All 28 killed.
- Verify on 2ff25f90 plus the test: Ubuntu golden 723/0 default and `--no-opt`, wasm 462/0, fixed point, fuzz 5
  seeds 0 mismatched; macOS `--mac` golden 1,029/0, `--no-opt` 1,020/0, wasm 462/0, stage2 == stage3.

As built, group B (2026-12-06):

- `runtime.zt`: reads ask for `WHOLE_ROOM` (`INT` max; the routine clamps to the room). `grown_to` is
  `str_with_room` + `append_text`. `read_opened`, `read_all`, `net_read_all`, `receive`, `drain_ready` and
  `read_child_stream` grow when `room(buffer) == 0` and read with `sys_read_more(.., WHOLE_ROOM)`; no
  `set_byte_len` is left in group B. Directory entries, `link_read_at` and `link_target` take `str_with_room` and
  the new `getdents`/`readlinkat`, and `link_target` returns `None` for a target that is not UTF-8. The DNS reply,
  `reaped_announced`, `failure_word` and the archive read result shorten and read more; the one `pread` site is
  `sys_pread_more`. The `File` write buffer is a room buffer: a write appends and mirrors `FILE_USED`, and
  `flush_buffer` writes the buffer whole, then shortens it to 0.
- Connections: `conn_chunk(conn, buffer, count)` reads more on a plain socket; over TLS it clamps to
  `min(count, room(buffer))`, appends, and keeps the rest pending. HTTP `Body`/`Incoming` keep `size` as a mirror
  of the length; capacity is `size + room`; compaction slices, shortens to 0 and appends, when `2 * from < size +
  room`; `body_text` lost its `set_byte_len`.
- Decision 1 of the plan held: file streams keep a `zeroed_str(READ_CHUNK)` buffer and the at-form read (written by
  offset). Moving the kept bytes to the front is `move_to_front(buffer, start, end)`: `put_str_word` of the
  little-endian word read below `end`, eight bytes at a time; writes stay inside `READ_CHUNK` (kept < 65,536, the
  write position a multiple of 8) and bytes past the new end are don't-care. The plan's `put_range` on the `Bytes`
  view does not build: the runtime program runs only `runtime_optimizing_passes`, never the `Bytes` passes, so
  `to_bytes(Str)` is never erased there and every program that reads keys failed to build. `runtime.zt` must not
  use `to_bytes` or any `Bytes` value.
- Child streams shorten on reset when not empty; the first buffer is made when there is no room and nothing kept.
- TLS: the `Receiver` buffer is a room buffer whose length is the end of received data, `RX_CAPACITY` its logical
  bound; it shortens when nothing is held and after a tail move. `tls_client` socket and wire reads drop their `at`
  (`sys_read_more_bytes`, `append_text`); the BoGo drain uses `str_with_room`, `shorten` and the read. A deviation
  from the plan's "only `shorten` and the read get a `Bytes` name": `append_text(dst: Bytes, text: Bytes)` is added
  in `lib/native.zt` (same inline encoding, dispatched by name).
- `wasm_host.zt`: `env_read`, `env_read_fd` and the read loop use `str_with_room` and read more. `env_getdents`
  halves its request (`room_at_most(len)`) until the capacity fits the guest's `len`, since the new `getdents`
  fills to capacity; none fits, `-EINVAL`. Open, pre-existing: on macOS the darwin-to-linux entry conversion can
  write past `len` (linux entries round to 8 bytes, darwin to 4).
- Fixtures in a new module `tests/builders/std/builders_syscalls.zt` (golden job `builders_syscalls_std`, native
  only: the wasm backend has no `sys_unlinkat` and the wasm golden runs the std modules through the wasm compiler):
  `pread_more`, `getdents`, `readlinkat` and `recvfrom` refuse static and inline buffers; a failed call leaves the
  length; `pread_more` appends and keeps the file offset; `getdents` and `readlinkat` replace the length; the text
  kind is forgotten after a fill. They are not in
  `builders.zt`: one more `import` line there shifts every expected abort line of `tests/builders`.
- `--guard-heap`: `tests/native/file_writers.zt` hits the guard cap through `large_writes` (200k texts) and
  `descriptors_are_reused` (5,000 files of 64 KiB); without those two, its output equals the plain run.
- Verify on the final code (e8f2ff7c): macOS `--mac` golden 1,030/0, `--no-opt` 1,021/0, wasm 462/0, fixed point
  kept; Ubuntu x86-64 golden 724/0 default and `--no-opt`, wasm 462/0, fixed point kept, fuzz seeds 1-5 0
  mismatched. Rounds 1-2 found the three causes above (`to_bytes` in the runtime, the shifted abort lines, the
  syscall fixtures in a wasm-built module).
- A/B against a78393f8, Docker arm64, 20 I/O cases (http, http_server, http_unix, download sized and chunked,
  https get/download/upload, file_offsets read/write/lock, child_lines lines/owned/first, datagrams udp_rtt/
  udp_send/udp_recv/unix_rtt, copy, scoped_reads): geomean 1.0083x (best of 7, 18 cases; file_read and
  scoped_reads re-run with fixed inputs: 0.979x, 0.888x). Peaks equal in every case. `http_server` and
  `http_unix` read 1.157x and 1.057x in the first run and 0.881x and 0.871x in a best-of-15 re-run: noise.
- Missed: `copy` 1.042x, 1.028x, 1.053x over three runs (bar: none above 1.02). Cause: each `file_write` of a
  line (~45 bytes) now goes through the `append_text` routine and its writable, capacity and kind checks where
  `put_str` wrote without them; the call-site fast path only takes inline pieces (7 bytes or less). About 2 ns
  per write on ~47 ns per line. Options: a call-site path for heap pieces into a buffer the function already
  proved writable, or keeping the `File` buffer's length in the state word only (no mirror). Accepted by the user
  (2026-12-06), for the reason given under group A; revisit after step 5 with the size cost of a call-site path
  for heap pieces.
- Sizes (linux-arm64, a78393f8 -> group B): http +0.27%, http_server +0.23%, http_unix +0.22%, download +0.07%,
  https +0.07%, file_offsets +0.05%, child_lines +0.15%, datagrams +0.17%, copy +0.11%, scoped_reads +0.11%.
  Bar +1% met.
- Mutation run: ten group B mutants (`fill_writable`, `fill_forget_kind`, `fill_refused_room`,
  `fill_site_refused`, `filled_length_store`, `filled_length_failed`, `filled_length_unfit`,
  `darwin_dents_small`, `pread_negative_offset`, `pread_offset_arg`): 8 killed. Two are equivalent on what a test
  can see. `darwin_dents_small` (no `capacity < 8` refusal before `getdirentries64`): the kernel refuses the
  negative byte count with `EINVAL` itself, and `str_with_room` gives no heap buffer whose capacity is below 8.
  `pread_offset_arg` (no `mov x3, offset` before `pread`): x3 still holds the argument on the first call; the
  move matters on the retry after `EINTR`, where a darwin call may have clobbered x3. Both kept. The 27 step 0
  and step 1 mutants re-run on this tree: all killed.

As built, group C (2026-12-07):

- `put_str_word(text, at, word)` is checked: the runtime routine refuses a text that is not writable, `at < 0` and
  `at + 8 > length` ("no word room in the text") and forgets the text kind; native `emit_put_str_word`, wasm
  `RPutStrWord`. A call-site fast path (`put_word_in_place` in `codegen.zt`) stores the word without a call when
  the destination is a heap text with no bit of `PLAIN_HEAP_TEXT_REFUSING_BITS`, `0 <= at` and `at + 8 <= length`;
  anything else takes the routine.
- Every group C `new_str` is a `zeroed_str` and every `set_byte_len` a `shorten`: stat buffers, socket addresses,
  pipe fds, child status words, the sandbox error slot, terminal settings and window size, `canonical_path`, the
  DNS question, the 16-byte text pair in `runtime.zt`; `format_rfc3339` in `calendar.zt`; the web text in
  `web.zt`. `canonical_path` returns `None` for a path that is not UTF-8 (`valid_utf8`), as `link_target` does.
  `runtime.zt`, `calendar.zt` and `web.zt` no longer import `new_str`, `put_str` or `set_byte_len`.
- The stdin stream buffer was a static context-area object, so the writable check refused the key reader's
  `move_to_front` (tests/terminal `print_keys` aborted on macOS). Three ways out were weighed:
  (a) a heap text made on first use, (b) a non-static header on the context-area object, (c) a write path only the
  key reader takes. (b) is unsafe: `load_owner`, the move and gather walks (`CLAIM_MARK_BIT`) and `free` read "not
  static" as "a heap object". (c) leaves step 5 stuck: step 5 deletes the at-form `sys_read`, and the stdin refill
  then needs `sys_read_more` into a writable buffer. Built (a): `stdin_buffer` is an 8-byte word in the hot context
  area, zeroed per task by `reset_child_context`; the first read makes `zeroed_str(BUFFER_SIZE)`, stores it and
  takes the unread bytes a task inherited from `stdin_inherited` (cold area, `BUFFER_SIZE`), which
  `copy_inherited_state` fills from the parent's heap buffer. The D1 rule "a task starts with a copy of the
  parent's unread buffered bytes" holds: fixture `tests/native/stream_stdin_tasks.zt` (the `stream_` prefix keeps it
  out of the wasm golden; wasm has no stdin stream object) gives the old compiler's output, also under `--no-opt`,
  `--guard-heap` and `--parallel-always`. The context area shrinks 901,168 -> 897,072 bytes (the rt fingerprint
  tests updated).
- Fixtures: five abort programs `tests/builders/word_*.zt` (into a static text, into an inline text, below zero,
  past the length, into the room of a text of length 0) and two std tests at the end of `builders.zt` ("a word is
  written inside the length, up to the last whole word"; "the character count follows a written word").
- Verify on 0058ee1d: macOS `--mac` golden 1,036/0, `--no-opt` 1,027/0, wasm 467/0, stage2 == stage3, wasm fixed
  point kept, tests/terminal ok; Ubuntu x86-64 golden 730/0 default and `--no-opt`, wasm 467/0, wasm fixed point
  kept, fuzz seeds 1-5 0 mismatched. On c3f4bd45, before the stdin change, fuzz seeds 2-5 had one mismatch each.
- Sizes (linux-arm64, 9dab7f2e -> group C, 55 bench/perf programs): time_format +0.31%, datagrams +0.18%, all
  others <= +0.03%; hello linux-arm64 148,440 -> 148,472 B, macOS 120,979 -> 121,011 B. Bar +1% met.
- A/B against 9dab7f2e, Docker arm64, 19 goal-4 programs, best of 7: geomean 0.9985x; peaks equal in every program.
  ledger 1.063x in that run, 0.986x and 1.005x in two best-of-15 re-runs: noise.
- Above the bar: `binary_trees` 1.043x, 1.031x, 1.036x (bar: none above 1.02). It uses nothing of group C. Cause:
  layout. `rt.zeroed_str` is now linked into every program that reads stdin (the buffer is made with it), which
  moves `rt.alloc` and `rt.free` by 164 bytes and changes their alignment within a 64-byte line. Shown by moving
  the layout with a one-time user function of 0-14 extra statements: over eight layouts new/old is 0.979x to
  1.027x, geomean 1.002x, and the old binary alone moves 3.5% between layouts. Not a cost of the checks.
  Accepted by the user (2026-12-07); a row in the goals Missed bars table.
- Information, not a step-3 bar: `format_rfc3339` alone (5,000,000 calls) 1.063x, 1.066x, 1.069x over three
  best-of-10 runs: five checked word writes and a zeroed 32-byte buffer per call. The goals row (format 0.81x Go)
  was not re-measured against Go.
- Mutation run: 13 native mutants (`word_writable`, `word_sign`, `word_bound`, `word_store`, `word_forget_kind`,
  `site_word_inline`, `site_word_sign`, `site_word_refusing_bits`, `site_word_bound`, `site_word_store`,
  `stdin_spawn_copy`, `stdin_taken_copy`, `stdin_buffer_kept`) and 4 wasm mutants (`word_writable`, `word_sign`,
  `word_bound`, `word_store`): all killed; the unchanged tree passes every check. `word_forget_kind` is killed by
  the std test "the character count follows a written word" (the fast path sends kind-marked texts to the routine).

As built, group D (2026-12-07):

- Call sites: 72 lines in `compress`, `crypto`, `tls_cipher`, `tls_record`, `tls_rsa`, `tls_x25519` and `tls_ec` move
  from `new_str` + `put_str` + `set_byte_len` to `zeroed_str` + `shorten`. No std module imports `new_str`, `put_str` or
  `set_byte_len` any more.
- Clear loop: `zero_data_words` in `compiler/rt.zt` clears 64 bytes per step with `stp xzr` x4 and a `tbz` tail for
  the last 32, 16 and 8 bytes; the old loop stored one word per iteration. The runtime grows by 12 instructions and 3
  labels (the rt fingerprint tests moved 4411 -> 4423 and 511 -> 514, 4498 -> 4510 and 523 -> 526). Fixture: a std
  test at the end of `builders.zt` clears every word count from 0 to 18 over a freed nonzero block.
- A group B leftover fixed here: `env_read_fd` in `lib/wasm_host.zt` called `str_with_room(len)`, and the native
  routine refuses room 0 with ENOBUFS before any system call, so a module's `read_fd(fd, ptr, 0)` got -105 instead of
  the OS answer. It now asks for room of at least 1 and keeps the count `len`. The mutant `read_no_room` had survived
  on group B and C for that reason; the std test "a refused read makes no system call" kills it now.
- A/B against a34c71a5, Docker arm64, best of 3 rounds, old loop -> new loop: encode hex 1.108x -> 1.023x, base64
  1.084x -> 0.99x, from_base64 1.063x -> 0.99x; AES-GCM 64 KiB seal 1.256x -> 1.061x, open 1.284x -> 1.071x;
  16 MiB seal 1.21x -> 1.132x, open 1.29x -> 1.124x; ChaCha 0.99-1.03x; hash, hmac, rsa 0.95-1.06x (noise).
  `random` inflate is 3.4-3.5x the merge base (0.195 -> 0.69 ms per 8 MiB; 6x with the old loop).
- AES-GCM 1 KiB is layout: the first A/B said seal 1.396x. A padding sweep (nine layouts, two sides, three rounds)
  gives old 379-405 ns and new 386-542 ns (one layout slow), medians 385 and 392 ns: seal about 1.02x, open about
  1.04x; 64 KiB over the layouts seal about 1.05x, open about 1.08x.
- Against Go (best of 5, `bench/perf/aead`, Go 1.26.5): macOS AES-GCM new/Go 1 KiB seal 0.84x, open 0.88x; 64 KiB
  0.88x, 0.93x; 16 MiB 0.92x, 0.96x (old 0.82-0.91x). Container: 1 KiB 0.80x, 0.78x; 64 KiB 0.84x, 0.90x; 16 MiB
  0.83x, 0.95x (old 0.75-0.85x). The bars of gap row 11 (0.92x and 0.98x macOS, 0.85x and 0.78x container) hold.
  ChaCha20-Poly1305 is 1.23-1.65x Go on both hosts and unchanged by the step (0.998-1.026x), the recorded gap of row 11.
- deflate against Go (container, best of 3): gunzip 0.46-0.55x on the text and binary files (random 0.71-0.75x), inside
  the decode bar 0.44-0.64x; gzip level 6 0.46-0.97x. Level 1 gzip 1.08-1.30x on text and 3.4x on random is the
  recorded separate fast path of Go ([deflate](deflate.md) §10), not a step 4 change.
- https on macOS (host mode, best of 5, two interleaved rounds, a34c71a5 -> group D): `get` 0.42 -> 0.41 s, 1 GiB
  download 0.96 -> 0.95 s, 1 GiB upload CPU 0.256 -> 0.260-0.276 s, peaks equal within 0.1 MB: inside the noise of
  the base against itself.
- Goal-4 A/B (19 programs, best of 7): geomean 1.0025x, peaks equal. `fannkuch` 1.023x and `binary_trees` 1.021x in
  that run; best of 15 gives 1.003x and 1.043x; a padding sweep of `binary_trees` over eight layouts gives 0.988-1.064x,
  median about 1.01x: layout, the same row group C accepted.
- Sizes (linux-arm64, 55 programs): at most +0.159% (deflate), hello +0%. Bar +1% met.
- Not built: skipping the clear of a block fresh from mmap (above `LARGE_CACHE_BYTES`, 64 MB). The encode hex row
  (256 MB in, 512 MB out) went 128 -> 131 ms, which bounds the gain to about 3 ms per 512 MB (2.3%).
- Mutation runs: step 4 spec 13/13 killed and the unchanged tree survives (the guard-heap check uses only `crypto` and
  `tls_record`: the `--guard-heap` tests of `compress`, `tls_cipher`, `tls_rsa`, `tls_x25519` and `tls_ec` hit the guard
  caps of 30,000 objects and 1,000,000 allocations, a limit of the check, not a bug); clear loop spec 5/5; step 0
  spec 22/22; step 3 native 13/13 and wasm 23/23 (19 of step 0 and 4 of step 3 after the `env_read_fd` fix).
- Verify on 0a02db91: macOS `--mac` golden 1,036/0, `--no-opt` 1,027/0, wasm 467/0, stage2 == stage3, wasm fixed point
  kept; Ubuntu x86-64 golden 730/0 default and `--no-opt`, wasm 467/0, wasm fixed point kept, fuzz seeds 1-5 0
  mismatched (seeds 2 and 5 one runaway each).
- Left for part 4: one clearing pass per buffer stays (the appending kernels remove it); AES-GCM bulk is 1.05-1.13x
  the merge base but still under Go.

As built, step 5 (2026-12-07):

- Deleted: the builtins `new_str`, `put_str` and `set_byte_len` (Str and Bytes) and the at-form reads `sys_read`,
  `sys_read_bytes` and `sys_pread`, from `lib/native.zt`, `compiler/codegen.zt` (`positioned_io_code` became
  `positioned_write_code`, the SYS_READ and SYS_PREAD64 imports went), `compiler/wasm_codegen.zt` and the writer lists in
  `cse.zt` and `char_views.zt`. `put_str_word`, `sys_recvfrom`, `sys_getdents` and `sys_readlinkat` stay: they are the
  checked forms since groups B and C.
- Runtime: file streams open with `str_with_room(READ_CHUNK)` and `sys_read_more(fd, buffer, READ_CHUNK)`; `refill_buffer`
  does `shorten(buffer, 0)` then `sys_read_more`; stdin keys do `shorten(buffer, kept)` then
  `sys_read_more(.., READ_CHUNK - kept)`; `move_to_front` is `raw_byte_slice` + `shorten(buffer, 0)` + `append_text`.
  The read count stays `READ_CHUNK`: `WHOLE_ROOM` reads up to the size-class capacity (131,056 B) and
  `tests/native/bytes_files` expects chunks of at most 64 KiB.
- Tests: `tests/tls/aead_mutants.sh` and `constant_time_bad.ir` use `zeroed_str`; the mutant pattern in
  `tests/http_oracle/run.sh` had been stale since group B and now matches the checked `raw_byte_slice` line. The
  hoist tests use `append_text`.
- Docs: the rows of [native-audit](native-audit.md) section 2 are re-issued (`str_with_room`/`zeroed_str`,
  `append_text`, `room`/`shorten`, `sys_read_more`/`sys_read_bytes`/`sys_pread_more`, `put_str_word`, `sys_recvfrom`,
  `sys_getdents`/`sys_readlinkat`; the `sys_pread` row is gone). Each verdict file under `native-audit/` got a
  "Re-issued 2026-12-07" paragraph under its title; its rows stay as snapshots and were not edited one by one.
- Verify on 27e8b257: macOS `--mac` golden 1,036/0, `--no-opt` 1,027/0, wasm 467/0, stage2 == stage3, wasm fixed point
  kept; Ubuntu x86-64 (second box, 12 cores) golden 730/0 default and `--no-opt`, wasm 467/0, wasm fixed point kept,
  fuzz seeds 1-5 0 mismatched (seeds 2 and 5 one runaway each).
- Mutation run (the `zt-mutants` harness cannot check `lib/runtime.zt` edits: `bytes_files` and `stream_files` write
  a fixed root and race across workers, and `tests/terminal/run.sh` can resolve the unmutated tree through the work
  symlinks; a script that edits the worktree, runs `tools/embed.zt`, then the five stream and bytes tests with the
  golden `native.in` and `tests/terminal/run.sh` was used instead): unchanged tree survives, 5/5 killed
  (`refill_keeps_old_bytes` by all six checks, `keys_keep_whole_buffer`, `move_drops_first_byte` and
  `move_keeps_old_head` by terminal, `open_reads_nothing` by `stream_files` and `bytes_files`). Step 2 spec (read
  path): 8 killed, `darwin_dents_small` and `pread_offset_arg` survive and are equivalent: nothing between
  `mov(offset, 3)` and `mov(3, offset)` writes x3, so the second move is redundant; without the `LT` branch a room
  under 8 bytes passes a negative count to `___getdirentries64`, which answers EINVAL and keeps the buffer, the same
  as the branch. No std test pins it: `sys_getdents` replaces the length, so the kernel gets the whole capacity of the
  buffer, not the room left after its length, and a Linux read into a buffer with 5 bytes of room still fills it (a
  test written that way failed on Linux x86-64 and passed on macOS).
- A/B against 47f2f413, Docker arm64, best of 7: tokenize 0.940x, stats 1.001x, group_by 1.024x, word_freq 0.957x,
  nbody 1.014x (no stream, noise); geomean 0.996x, peaks equal, outputs equal.
- Sizes (linux-arm64, five programs): +100 to +136 B each (about +0.08%), nbody +128 B too, so programs without
  streams are not byte-identical (shared runtime layout). Bar +1% met. The compiler binary is 83,200 B smaller.
- Open from group D: AES-GCM bulk is 1.05-1.13x the merge base but 0.78-0.96x Go; accept, or part 4 appending kernels.

#### 5.1.3 Stage 3 part 3: plan (2026-12-07)

Plan (2026-12-07), APPROVED by the user 2026-12-07; steps 0 to 7 built, part 3 closed ("As built, step 0" to "As built, step 7" at the end of this section); the build starts after desktop-s2b merges into main. Counted on main 65051015, in `lib/` (calls only; the
declarations in `lib/native.zt` and `compiler/stdlib.zt`, the embedded std, are not counted; `compiler/` calls none of
these as functions, so no seed refresh): `raw_byte_at` 221 (runtime 138, std.regex 37, std.sandbox 17, std.text 10,
std.calendar 8, std.unicode 6, `wasm_host` 5; declared for `Str` and `Bytes`), `poke` 84 (runtime 82, std.tls 2),
`str_from_bytes` 35 (runtime 20, sandbox 5, tls_client 3, tls_record 2, json 2, wasm_host 1, unicode 1, csv 1),
`put_le64` 59 (tls_cipher 44, compress 7, tls_x25519 4, tls_ec 4), `put_le16` 3 (compress), `put_be64` 7, `put_range` 32
(tls_cipher 15, compress 8, tls_record 7, tls_x25519 1, tls_keys 1). `raw_byte_slice` (110 calls) has clamped since
dee1ac2 and stays. Two compiler passes also emit the name: `lower.zt` 1963 (`for b in bytes`, under `at < length`) and
`closures.zt` 701 (`char_end_from_lead_byte`, after a `first < size` test); the second is missing from native-audit §3.

What is wrong today: these primitives trust an index or a range the caller computed. A wrong `at` reads or writes
outside the object and no test fails at the site. After part 2 every buffer's length is its count of written bytes, so
"inside the length" is now the right bound for all of them.

Measured before the plan (2026-12-07), probe compilers on scratch copies of 65051015, Docker arm64, `ZONTAN_CPUS=1`.
Probe `all`: `raw_byte_at` checked (`index_checks_check`, else `text_bounds_check`), `poke` checked (`index_checks_check`,
else `bounds_check`), `put_le64`/`put_be64`/`put_le16` an always-on unsigned test with no analysis (an upper bound of the
cost). Probe `reads`: `raw_byte_at` only. `put_range` and `str_from_bytes` were not probed (a test beside an existing
call).

- Speed, goal-4 set (19 programs), base vs `all`, best of 7: geomean ~1.000x, peaks equal, outputs equal. `json` 1.029x
  in that run; best of 15 it is 1.006x (`reads` 1.011x, peak 177 MB both): noise, under the bar. Others 0.963-1.012x.
- Speed, std rows, base vs `all` (best of 11): csv 1.008x, time_format 1.021x, code_points 1.027x, utf8_text 1.050x,
  regex validate 1.054x; other regex rows 1.001-1.011x, encode 0.915x, sha256 0.973x, md5 0.995x, hmac 0.991x. The
  `reads` probe alone gives time_format 1.024x, code_points 1.049x, utf8_text 1.070x, regex validate 1.033x: the reads
  carry every std miss (the runtime UTF-8 and char loops, std.unicode decode, regex matching, calendar parsing).
- Kernels, best of 5: chacha `all` 1.014x, `reads` 1.004x; aes `all` 1.003x, `reads` 0.998x. deflate speed not measured
  (its inputs come from `go run deflate.go pack`, absent in the container): step 6 measures it.
- Size, the bar that binds (+1%): hello linux-arm64 148,472 B base, `reads` 150,104 (+1.10%), `all` 151,224 (+1.85%).
  Goal-4 programs under `all` +1.47% to +2.25%, geomean +2.07% (~3.3 KB each, the runtime's print, number and stream
  paths). Std rows +1.26% to +2.21% (utf8_text 1.0221, code_points 1.0213, time_format 1.0200, aead 1.0188, encode
  1.0181, csv 1.0180, sha256 1.0154, regex 1.0133, hmac 1.0126). The deflate file's +20.2% is one 64 KiB step of
  `SEGMENT_ALIGN` (`compiler/elf.zt` 6, 62: 68,928 = 65,536 + 3,392); its code grew 2,228 instructions (+3.4%). macOS
  Mach-O rounds to 16 KiB (nbody looked +13.8%). Sizes are read as text bytes and file bytes.
- Per site (`objdump -d`): hello +28 checked reads, +516 instructions (~18 each); +60 checked pokes, +840 (~14 each);
  deflate 134 sites at ~16.6. Most of it is the per-site message stub (~10-11 instructions); the inline part is the
  length load, `cmp`, `b.hs`.

So speed is fine and size binds, and the plan starts with the size.

| Question | Decision |
|---|---|
| Reads | `raw_byte_at` becomes `byte_at` on `Str` (the prelude builtin, "byte_at_error" message) and `b[i]` on `Bytes`, in std and runtime: std pays what user code pays. The two passes emit `checked_byte_at` (the pass-internal form) and are proven by the same header test or `first < size`, so those binaries do not change (`zt-byte-identity`). `byte_at` is added to the pass lists that name `raw_byte_at` only: `cse.zt` 26, `fast_paths.zt` 142, `unroll.zt` 407 and 418 (without it CSE and literal folding are lost); `hoist.zt` 86 lists both; `bounds.zt` 698 `byte_read_range` already gives `byte_at` 0..255. `raw_byte_at` is deleted last |
| `poke` | Keeps its name and is checked against the length, in place through an alias, as `put_str_word` was in part 2 group C (same name, check added, no call site changes). Proven sites go through `index_checks_check` as `xs[i]` does. §5.1's "`poke` becomes `set_index`" is replaced: `xs[i] = v` has value semantics and copies a shared list, while the handle-state writes (streams, files, children, TLS, policy) write a state list through an alias. `swap_item` is rejected: it loads and stores the old item, one more load and store per site where size binds |
| `put_le64`, `put_be64`, `put_le16` | Keep their names; checked: `0 <= at` and `at + w <= length` (w = 8 or 2). Trap: one unsigned compare `at > length - w` is wrong when length < w (the difference is negative and passes everything); test `at <u length` then `at + w <=u length`, or test the sign of `length - w` first, with fixtures for length < w. Width-aware analysis: an access [at, at + w) is index `at + w - 1` for `index_checks_check`'s CheckOrdered, so a run of 8 writes from one base keeps one check |
| `put_range`, `str_from_bytes` | Checked inside their runtime routines (they are calls already). `put_range`: `0 <= n`, `0 <= at`, `at + n <= length(dst)`, `0 <= from`, `from + n <= length(src)`. `str_from_bytes`: `0 <= a <= b <= length(xs)`. Refusal as `append_text` does it: the routine returns a flag and the call site branches to its abort stub. No analysis |
| Refusal path | Compact, built first. Per checked site keep the inline compare and a short pad (move the site's trace into a register, branch to a tail shared per function and message builder). Index and length are in fixed registers at the compare (x10 and x15: `bounds_check` and `text_bounds_check` already load the length into x15; add a `mov` when the index is not in x10). The tail calls the same builder with the same values and aborts with the pad's trace, so every message and "called from" line is unchanged. It applies to every existing stub of this shape, so user-code checks shrink too. Native arm64 only (x86-64 is translated from it); wasm keeps its stubs |
| Analysis | In this order, size first: (a) a length fact for `zeroed_str(n)` in `bounds.zt` `measured_lengths` (~970; it knows `new_list` and `unfilled_list`, not `zeroed_str`); (b) width-aware CheckOrdered for the `put_*`; (c) handle-state pokes at constant indexes: find which sites hello links and whether the state list's constructor length (`new_list(STATE_WORDS)`) can reach the writers (V3's `known_length(n)` of §5.3 is the stage-4 form of that fact). Then speed: the loops of utf8_text, code_points, regex validate, time_format, attributed with `zt-perf` when their step lands |
| Stage 4 | Stays byte-identical: every check part 3 adds is removed by `index_checks_check` in codegen (what stage 4 moves into `decide_checks` and annotates) or lives inside a routine (nothing to annotate) |
| wasm | The same tests for `byte_at`, `str_from_bytes` and `poke` in `wasm_codegen.zt` (the only defence there). `Bytes` is a wasm build error, so the `put_*` are not reachable on wasm |
| Seeds, order | No seed refresh. The build starts after desktop-s2b merges into main (§7: stage 3 runs alone; it shares `lib/native.zt`, `lower.zt`, `codegen.zt`). New names coexist and old ones go last (part 2's rule), so every commit builds; `tools/embed.zt` in every commit that touches `lib/` |

Call sites by primitive:

| Group | Sites | Replacement |
|---|---|---|
| Reads: runtime 138, regex 37, sandbox 17, text 10, calendar 8, unicode 6, `wasm_host` 5 | 221 | `byte_at(s, i)` or `b[i]` |
| `poke` P1: handle state words at constant indexes written through an alias (streams 2540-2805 and 10334-10373, files 3252-3392, children 6606-6660, TLS 9856-9916, policy 8015 and 8076, `tls.zt` 28 and 113) | most of 84 | the same call, checked; analysis (c) removes what it can |
| `poke` P2: local number and text buffers from `new_list(n)` (int_text 186-194, repeated 203, bignum 215-648, float digits 373-403 and 1467-1478, escapes 1701-1717 and 2766-2789, int bytes 2716) | rest | the same call, checked; every site writes inside the length today |
| `put_le64` 59, `put_be64` 7, `put_le16` 3: runs of 8 writes at constant offsets from one base (tls_cipher 182-189, 220-227, 1076-1083, 1711-1718; tls_x25519 36-39; tls_ec 217-220) | 69 | the same call, checked; one check per run |
| `put_range` 32, `str_from_bytes` 35 | 67 | the same call, tested in the routine |

Why these hold: (1) after part 2 a buffer's length never exceeds its capacity and every byte below it was written, so
"inside the length" is a complete bound for a read, a write or a range; (2) a check on `byte_at` and `b[i]` is the check
user code already has, so std needs no private form; (3) every refusal reports through the same builder and trace as
before, so no message changes; (4) a proof that an index is below a length taken earlier stays valid across a `shorten`
for the reason part 2 gave.

Alternatives, and why not:

- **Keep `raw_byte_at` as the std-only unchecked read.** The speed misses are small but its contract is "the caller
  proved it", and nothing makes the caller prove it; the point of stage 3 is that no primitive depends on that.
- **`poke` becomes `set_index`.** Value semantics copy a shared list; the handle-state writes need the alias.
- **`poke` through `swap_item`.** One more load and store per site, where size binds.
- **One unsigned compare for the `put_*`.** Wrong when length < w; two tests, or a signed test first.
- **Check without a compact refusal path.** Measured: +1.85% hello, +2.07% goal-4; over the bar before any analysis.
- **Checks in a pass only.** The pass would have to see every std write; the routine tests and the codegen checks
  already cover the same sites without a new pass.

To check first (step 0 and 1): the `lower.zt` 1963 and `closures.zt` 701 binaries stay byte-identical with
`checked_byte_at`; the shared tail keeps the "called from" lines on a site inside an inlined function; x10 and x15 are
free at every compare the shape appears in; `put_le64` with length < 8 aborts, and with `at` = length - 8 does not.

Order of work, one commit each, std regenerated with `tools/embed.zt` in every commit that touches `lib/`:

| Step | Content | Verify point | Model |
|---|---|---|---|
| 0 | Compact refusal path for every message stub of the index/length shape; fixtures: every existing out-of-bounds abort golden unchanged; sizes of hello, goal-4, std rows (expect smaller) | golden macOS, Ubuntu x86-64, Docker arm64, wasm unchanged; A/B goal-4 | large high |
| 1 | `byte_at` in the pass lists (cse, fast_paths, unroll); `lower.zt` and `closures.zt` emit `checked_byte_at`; analysis (a) and (b); fixtures for the new facts (an access one past a `zeroed_str` length or past a put run's end still aborts) | Ubuntu verify; passes' binaries byte-identical (`zt-byte-identity`) | large high |
| 2 | Runtime reads: 138 `raw_byte_at` to `byte_at` | Ubuntu verify, `--mac`; A/B goal-4, utf8_text, json_std; sizes; hello | large high |
| 3 | Std module reads: regex, sandbox, text, calendar, unicode, `wasm_host` (`Bytes` forms to `b[i]`) | Ubuntu verify; A/B code_points, utf8_text, regex rows, time_format, csv; sizes | large high |
| 4 | `poke` checked (codegen and wasm); analysis (c) if hello or a goal-4 binary misses | Ubuntu, `--mac`; A/B goal-4; sizes | large high |
| 5 | `str_from_bytes` and `put_range` checked in their routines | Ubuntu verify; A/B json_std, csv, https, aead; sizes | large high |
| 6 | `put_le64`, `put_be64`, `put_le16` checked, width-aware proof in use | Ubuntu, `--mac`; rows aead, deflate (packed inputs from `deflate.go pack`), hash, hmac, rsa, https, encode against their goals bars | large high |
| 7 | Delete `raw_byte_at` (native.zt, codegen, wasm_codegen, pass lists); native-audit §2 rows re-issued (`raw_byte_at` gone; `poke`, `str_from_bytes`, `put_le64`, `put_be64`, `put_le16`, `put_range` "checked") and §3 rows re-issued with the closures row added; mutation table; results under this plan | full verify on three hosts, fixed points | mid medium |

The checked codegen of `poke` and `put_*` lands in steps 4 and 6 together with their sites; no call site changes there.

Bars: §5.1's after every step (A/B geomean <= 1.01x, no program over 1.02x, binaries <= +1%, peaks equal), size read as
text bytes and file bytes (a 64 KiB ELF or 16 KiB Mach-O step is layout, reported, not a miss). A step over +1% text
stops and makes its refusal path smaller or its proofs stronger before the next. Crypto and compress rows keep their
[goals](../goals.md) bars. A miss analysis cannot remove is recorded with its cost for the user, as parts 1 and 2 did.
Estimate after step 0: ~7-9 instructions per read site instead of ~18, ~5 per poke site instead of ~14, so hello about
+0.9% for reads and pokes before analysis.

Mutation: the compiler-side changes (step 0's tail registers and trace; the new checks: compare dropped, signed for
unsigned, `0 <= at` dropped, width off by one, routine tests in `put_range` and `str_from_words`; analysis facts off by
one) use `tools/mutants.zt` (it replaced `zt-mutants`) with abort fixtures in a std-internal test module run through
`ZONTAN_STD_DIR`, as part 2's `tests/builders/std/builders.zt`. The `lib/` renames carry no check of their own and need
no mutants. A `lib/runtime.zt` behaviour edit, if any, copies the runtime files into each scratch directory and points
`ZONTAN_RUNTIME_DIR` at the copy, as `python3 tools/math_mutants.py --emit` does.

Open, for the user: none blocks. The choices that would be a different plan if refused: `poke` keeps its name and is
not `set_index`; the compact refusal path changes every binary (smaller) though no message changes; the deflate and
`put_*` rows are measured only at step 6.

As built, step 0 (2026-12-07):

- `compiler/codegen.zt`: each checked site keeps its compare and a short pad (`refusal_pad`: index to x10 and length
  to x15 where needed, the site in x16, the caller chain in x17 when inlined); the tail (`emit_refusal_tail`) is shared
  per function per message builder and "has callers", calls the same builder and aborts with the pad's trace, so no
  message changes. Converted: `bounds_check`, `text_bounds_check`, `byte_at_with_setup_code`, `ordered_check`.
- New fixtures `tests/native/abort_refusal_tails.zt` (the tail key includes "has callers") and
  `bytes_abort_index_setup.zt` (a hoisted `bytes_at` whose length lives in a home).
- Sizes: text smaller in all 30 programs, geomean 0.9873x; hello 77,448 -> 76,876 B (-0.74%), json 0.972x, hmac
  0.975x, deflate 0.976x. ELF file sizes unchanged (64 KiB steps).
- A/B goal-4 (19 programs, `ZONTAN_CPUS=1`): geomean ~1.000x, 0.979x (tokenize) to 1.021x (fannkuch), one run; peaks
  equal. fannkuch re-run alone,
  best of 25: 0.997x, so no program is over the 1.02x bar.
- Mutants 11/11 killed, the unmutated copy clean.
- Verify: macOS (golden 1070/0, no-opt 1061/0, wasm 472/0, real key cases), Docker arm64 (1061/0 twice, wasm 472/0,
  fuzz seeds 1-5 no mismatch), Ubuntu x86-64 (762/0 twice, wasm 472/0, fuzz no mismatch; third-party check skipped).
- Review (separate agent): no correctness problem. SP is 16 bytes lower while the builder and the abort run; the stack
  guard slack was not checked.

As built, step 1 (2026-12-07):

- `byte_at` and `checked_byte_at` are in the pass lists (`cse.zt`, `fast_paths.zt`, `unroll.zt`); `lower.zt` (a `for`
  over `Str` or `Bytes`) and `closures.zt` (the text slice's lead-byte read) emit `checked_byte_at`. `bounds.zt` learns
  the length of a `zeroed_str(n)` and of a text or `Bytes` literal.
- The "binaries stay byte-identical" bar of this plan could not hold: a proven `checked_byte_at` gets the 0..255 range
  and its own register choice, so its code is never the bytes `raw_byte_at` gave. It was replaced by a probe: a copy of
  the compiler whose pass sites emit `probe_byte_at`, which stops the compiler when the site is not proven. Probe and
  worktree binaries byte-identical in 1472 of 1497 builds (3 targets); the other 25 are non-programs that fail to build
  on both sides (`capabilities-*`, `lib-*`, `ir-ir_consts`). Every pass site is proven; no check is emitted.
- Base (step 0) vs step 1, 42 programs on 3 targets: 90 of 126 byte-identical; arm64 text equal or smaller everywhere
  (literal lengths remove checks: -48 B in report, tokenize, word_freq, -608 B in s32-service and s44-download);
  x86-64 +13 B bytecode, +4 B s04-tree-copy, +2 B s06-sort-by-extension, the rest smaller. The x86 growth is layout:
  `x64_translate.zt` `choose_homes` picks the global home registers from whole-program use counts, so a changed
  register use elsewhere swaps rbx and rsi for the whole binary (seen in `rt.exit`: same code, registers swapped).
- The closures site was not proven at first: `first >= 0` gives the analysis no fact. It tests `first > -1` now, and
  bounds accepts a lower limit of -1 (`non_negative_here`) wherever it asked for a non-negative range.
- A bug the plan did not foresee: `fast_paths.zt` moved a callee's instructions into the caller without the call site
  in their `inlined_at`, so a `byte_at` abort inside a fast path lost its "called from" line. Moved instructions now
  carry the call site (a transparent callee: the call site's own callers, as codegen's untracked call does); the helper
  that adds callers moved from `inline.zt` to `ir.zt` (`op_called_from`). Fixtures `fast_path_byte_guard_abort` and
  `fast_path_byte_arm_abort`. `op_called_from` still gives no callers to `OSetItemFields` and `OParallel` (as the old
  helper did; fast paths never move them).
- The width-aware proof for `put_le64`, `put_be64`, `put_le16` (`index_checks_check_span`) is in, with unit tests, and
  unwired until step 6. A run is one put and the next put of the same width into a buffer of the same length root
  from the same base, at the same or a later offset, with only instructions between that cannot abort (shifts only by
  a constant 0..63), a start proven non-negative and the later position already computed at the check; so the ordered
  check reports the same site as the source order. Two rules for step 6: `CheckOrdered { later }` names the later
  put's start, so its test must be `later + width <= length` in the two-compare form, not the index test
  `later < length` (that would pass a word 7 bytes past the end); and `covered` grows on each call, so codegen calls
  `index_checks_check_span` once per put and emits what it returns. The plan's fixture "one past a put run's end still
  aborts" moves to step 6 (puts have no check before it).
- The shapes the plan counted do not form such pairs yet: `tls_cipher` xor groups compute a checked `dst_at + 8`
  between puts, `tls_x25519` writes `zeroed_str(32)` at constant offsets (each proven or checked alone), the chacha run
  is broken by an `le64` read. So step 6's "one check per run" estimate does not hold; step 6 measures the real count
  and decides whether codegen should compute a later position from the base.
- Fixtures: `zeroed_text_past_size` (`builders.zt`), `bytes_zeroed_past_size` (new native-only module
  `builders_bytes.zt`, golden job `builders_bytes_std`; `bytes_*` builders cases skip wasm, which has no `Bytes`): a
  walk `i < n + 1` over `zeroed_str(n)` keeps its check and aborts one past the size.
- wasm has no index analysis: `checked_byte_at` always emits its bounds test (`wasm_codegen.zt` ~1731), so a one-char
  slice probe grew 16,238 -> 16,275 B. Accepted.
- Mutants 14 of 16 killed, the unmutated copy clean. `slice_first_test_minus_two` is equivalent: `seek_char` returns
  -1 (sent on before) or -2 (`> -2` still sends it to the bad block), so only the proof is lost, which only the probe
  sees. `transparent_callers_empty` survives: no fast-path callee is transparent today.
- Sizes (30 programs, linux-arm64): 1.0000 text and file. A/B goal-4 (`ZONTAN_CPUS=1`): all <= 1.014x (json_std
  1.028x in a best of 7 with its binary byte-identical: noise; best of 15 1.014x); peaks equal.
- Verify on c532d2dd: Docker arm64 (golden 1068/0, no-opt 1068/0, wasm 475/0, fuzz seeds 1-5 no mismatch, stage2 ==
  stage3); Ubuntu x86-64 (no-opt 767/0, wasm 475/0, fuzz no mismatch; golden 766/1: `signals_storm` `--trim-always`
  exit 139). That crash is older than this step: step 0 and step 1 build a byte-identical `signals_storm`, and a build
  from main 937442af crashes too (1 of 100 on the same host; 2 of 60 for this step). Open, outside this plan. macOS
  verify not run.
- Review (separate agents, two rounds): round 1 found the wasm `Bytes` fixtures, weak fixture bounds, transparent
  callers, span API gaps (later position defined after the check, start sign, shifts, width 0) and literal `Bytes`
  loops; all fixed. Round 2: no soundness hole in the wired code; the two step 6 rules above.

As built, step 2 (2026-12-07):

- `lib/runtime.zt`: 153 `raw_byte_at` calls on 139 lines became `byte_at` (the plan counted 138 on 65051015; the
  desktop stages added the rest). Std re-embedded. No message changes: a runtime read past the end aborts with
  `byte_at`'s message and the runtime line, as user code does.
- The conversion alone grew hello's text +1.62%, over the +1% bar: the inline length of a `Str` is a 5-instruction
  load. Two levers brought it to +0.85% (76,876 -> 77,532 B): `bounds.zt` knows the length of `zeroed_str(constant)`
  (the stat record reads in `status_at` are proven), and codegen extracts a byte with `and #0xff` (`low_byte`) where
  it shifted `lsl`/`lsr #56`, one instruction per byte read (x86-64 translates it as a LogicImm AND). The next lever,
  for steps 3-4, is `ubfx` for the inline length; it needs a UBFM decode in `x64_decode.zt`.
- The constant length of `zeroed_str(n)` holds while the object is not shortened; a read after `shorten` to a smaller
  length stays inside the capacity, so it is memory-safe (the same rule as the old `measured_lengths`, accepted above).
- `first_invalid_utf8` paid for its per-byte check (utf8_text 1.087x: the length reload and `cmp` on every
  `byte_at(s, i) < 128`). Rewritten as `if step > 0 { i += step; continue }; return i`: the strict fact `step > 0`
  proves `i >= 0`, and `i < end` with `end = byte_len(s)` after inlining into `valid_utf8`, so the check is gone.
  `utf8_step` stays checked (its `end` is a parameter): 26-32% of utf8_text's time.
- Sizes (30 programs, linux-arm64, against step 1): text geomean 1.0062, file 1.0075; largest fannkuch 1.0091 (file),
  regex 1.0002.
- A/B (Docker arm64, `ZONTAN_CPUS=1`): goal-4 19 programs 0.983x-1.011x on the plain conversion, except bytecode 1.045x
  and spectral_norm 1.021x, which re-run alone best of 15 gave 0.998x and 0.995x (noise). After the
  `first_invalid_utf8` rewrite: utf8_text 0.902x, json_std 0.997x (best of 15). Peaks equal.
- Mutants: `zeroed_constant_length_plus_one`, `low_byte_seven_bits`, `low_byte_nine_bits` killed;
  `zeroed_any_size_constant` survived the suites and is killed by a new bounds unit test ("a constant offset into a
  zeroed_str of unknown size is proven by the size test, not refused"). Hand mutants on `first_invalid_utf8`
  (`step > 2`, `continue` dropped): both killed by `tests/native` `bytes_utf8_scan` and `bytes_values` (the std.text
  tests do not reach `to_text`).
- A bug the checked reads exposed (review): a TLS write that timed out returned the timeout code from `write_data`
  without keeping it in `s.transient` (the read path does), so `failure_of` gave "" and the runtime's `tls_failure`
  read byte 0 of "". `raw_byte_at` read past the end and returned `NetOther`; `byte_at` aborted the program. Fixed in
  both places: `write_data` keeps the timeout in `s.transient`, and `tls_failure` returns `NetOther(endpoint)` for an
  empty code before reading it. A write timeout is now `Timeout(endpoint)`. `tests/tls/connect.zt` writes 256 MiB to
  the fixture's echo site without reading, with a 200 ms timeout. Hand mutants: dropping the `transient` line gives
  `NetOther` (killed), dropping both aborts with `byte_at(0) is out of bounds` (killed); dropping only the empty-code
  guard survives, since no path reaches `tls_failure` with "" once `write_data` keeps the code.
- Verify on the final tree: Docker arm64 (golden 1068/0, no-opt 1068/0, wasm 475/0, fuzz seeds 1-5 no mismatch, stage2
  == stage3); Ubuntu x86-64 (767/0 twice, wasm 475/0, fuzz no mismatch; third-party check skipped); both include the
  TLS fixture job. macOS (`--mac`, run later): golden 1077/0, no-opt 1068/0, wasm 475/0, except `desktop_real`, which
  outside key events disturbed during the run (not code); re-run it with the keyboard idle.
- Review (separate agents, large tier, two rounds): round 1 found the TLS abort above; the `zeroed_str` constant length,
  `low_byte` (4 sites, x86-64 AND) and `first_invalid_utf8` sound; the runtime rename changes no other behaviour
  (manifest scans now abort cleanly on malformed input); wasm `zeroed_str` with a huge constant not checked. Round 2
  (the TLS fix): no blocking issue, every `tls_failure` caller checked, no stale `transient` reaches a later read. Open,
  older than this branch: after a write timeout `sealed_batch` has already advanced the write sequence and
  `wire_send` may have sent part of the record, so the next `write` returns Ok and its data never arrives (the peer
  waits for the rest of the record, or fails its AEAD check). The fix is a TLS behaviour decision (mark the write side
  broken after a timeout, so later writes return the timeout and `close` skips close_notify), outside this plan. Until
  then `close` after the stalled write waits the 5 s close_notify send limit, which the connect test pays.

As built, step 3 (2026-12-07):

- Std module reads: 107 `raw_byte_at` and 2 `raw_byte_slice` calls became `byte_at`, `b[i]` or `byte_slice` in
  regex (41), sandbox (18), text (13), `wasm_host` (11 + 1), calendar (9), desktop (8) and unicode (7 + 1). Std
  re-embedded. No `raw_byte_at` is left in `lib/` outside `native.zt`.
- Size lever: regex text grew +1.35% on arm64 with the plain conversion. `rt.zt` `inline_len` now takes the inline
  length of a `Str` with one `ubfx #56, #3` where it used `lsl #5; lsr #61` (`arm64.zt` `ubfx`). The x86-64 backend
  decodes UBFM with imms >= immr that is not an `lsl`/`lsr` form as `BitField` (`x64_decode.zt`) and emits shr + and
  (`x64_translate.zt` `emit_bit_field`; the mask is `ushr(-1, 64 - width)`, since `shl(1, 63) - 1` overflowed at width
  63, found by the new unit test). rd counts three times in `gpr_operands`, the weight the lsl + lsr pair had for home
  registers.
- Speed lever, regex DFA loops: the A/B of the plain conversion gave `linear` rows 1.13-1.45x, words 1.03-1.04x,
  split 1.022x, validate 1.032x. `forward_end` had a check on its loop read (the index's lower limit unknown): it
  tests `at_start <= -1` and `next <= -1` now, so the index is >= 0 on every loop edge. `reverse_start` tests
  `at <= 0` (the fail edge gives `0 < at`) and returns -1 for `end >= n + 1` (`search` already treats a start below 0
  as unreachable; an interpolated unreachable message there doubled the function). Both guards are dead for every
  caller today (`search` passes `0 <= pos <= n`). The loop reads are proven; the one entry read `byte_at(text, end)`
  of `reverse_start` stays checked (once per match). Golden job `regex_loop_checks` (`tests/native/regex_loop_reads.zt`)
  pins the `byte_at` checks left: `forward_end` 0, `reverse_start` 1 (the tree before this lever gives 1 and 2).
- Negative literals: the `-1` of those guards lowered to `neg 1`; CSE shared it with `last = -1`, so it lived across
  the loop and spilled `n` and the class table. `lower.zt` lowers a minus applied to a non-negative integer literal to
  one constant (`negates_to_plain_literal`); `-9223372036854775808` is its own token with a negative magnitude, so
  `- -9223372036854775808` keeps the neg and aborts at run time (fixture `abort_negate_int_min_literal`). Spills back
  to the base's.
- Sizes (30 programs, against step 2): linux-arm64 text geomean 0.9869, every program smaller except regex 0.9990;
  file 1.0003 (code_points +0.20%, time_format +0.18%, regex +0.46%, the rest equal). linux-x86-64 text geomean 0.9968;
  regex +1.89%, time_format +0.28%, code_points +0.09%, the rest smaller (x86 text is information: the bar is read on
  arm64, and regex's x86 growth is the checks' compare pairs translated).
- A/B (Docker arm64, `ZONTAN_CPUS=1`, best of 15, against step 2): goal-4 19 programs 0.977x-1.012x except bytecode
  1.042x; utf8_text 0.993x, code_points 1.012x. Peaks equal. bytecode's `run` differs from step 2 only by three
  `lsl + lsr` pairs that became one `ubfx` each (fewer instructions, dispatch loop otherwise identical) and starts
  0x30 bytes earlier: a padding sweep over eight layouts (extra prints in `main` before `run`, three rounds) gives
  0.988x-1.020x, geomean 1.002x: layout. code_points 1.045x in an earlier run was noise: the program's own per-pass
  times were 0.949x (ascii), 1.000x (latin), 1.003x (mixed), interleaved hyperfine rounds min 0.992x.
- A/B of the regex and std rows (`zt_ab_args`, 11 runs): time_format 0.999x, csv 1.000x, filter rows 0.989-1.020x,
  words 1.005x, captures 0.931x, replace 0.975x, split 0.998x, validate 1.010x, linear10 1.128x, linear20 1.012x,
  linear40 1.033x. The linear rows run 2-10 ms; `forward_end`'s loop is the same instructions as the base's (diffed)
  and perf shows only `forward_end`; an earlier build with the same loop gave 0.927x and 0.969x: layout.
- Self-build (macOS, five interleaved runs): instructions 0.9964x; time min 7.66 -> 7.78 s, median 7.92 -> 7.88 s.
- Tried and dropped for code_points (all measured worse or equal): a nested `if > -1 &&` (lost the ASCII fast path,
  2.27x), `byte_index <= -1` (lowered to `neg 1` before the negative-literal change), a `second <= 0` guard (folded
  away by `fold_known_facts`), fast paths accepting `ONeg` (1.049x). Follow-up, not built: `bounds.zt` keeps only
  strict facts, so a failed `x < 0` (that is `x >= 0`) gives no lower limit; `facts.zt` has non-strict facts that
  bounds does not use.
- Mutants (`zt-mutants`, spec `memsafe_s3p3_step3.py`): 9 of 10 killed, the unmutated copy clean (by the checks that
  count). Killed: negative-literal guard dropped (fixture), `ubfx` imms + 1 (arm64 and decode tests), inline length 2
  bits, decode width - 1 and lsb + 1 (decode tests), translator mask one bit short, shift dropped, shift + 1 (new
  translator test). `>= 0` to `> 0` in the negative-literal guard is equivalent (`-0` is 0).
- Review (separate agent, large tier): no soundness hole; every converted read is guarded or in range for every input
  valid before; the proof-only guards are dead; std embed byte-identical. Acted on: translator tests for the
  `lsb == 0` and wide-mask paths (which found the width-63 overflow), the `regex_loop_checks` job, the rename. Open,
  older than this branch: `[- -9223372036854775808]` in a list literal stops the compiler with an overflow in
  `lower.zt` `literal_word` (List constants, c7a08f1b); the fix is to return `None` there for a negated `INT_MIN`.
  Merge note: main's `lib/std/desktop.zt` (61c8f44e) rewrote `record_word` and still reads with `raw_byte_at` at
  three places; the merge must convert those too, or step 7 breaks.
- Verify on the final tree: Docker arm64 (golden 1073/0, no-opt 1073/0, wasm 477/0, fuzz seeds 1-5 no mismatch,
  stage2 == stage3); Ubuntu x86-64 (770/0 twice, wasm 477/0, fuzz no mismatch; third-party check skipped). macOS
  `--mac` verify not run.

As built, step 4 (2026-12-08):

- `poke` is checked. Native (`codegen.zt` `poke_code`): `checked_index`, as `xs[i]` (proven, single or ordered); a
  constant index stores with an immediate offset (`str_off`, far offsets through x16) and is not put in a register
  (`immediate_operand` folds it as for `OIndex`; a check re-materialises it with `mov_imm`). wasm
  (`wasm_codegen.zt` `builtin`): `bounds(...)` before the store, always, as for `swap_item`. No call site changed.
- Analysis: `bounds.zt` `with_constant_lists` gives `new_list(c)` and `unfilled_list(c)` with a constant argument a
  known length (it knew only `zeroed_str`). This proves most local-buffer pokes and many `xs[i]` reads on such lists;
  it is what pays for the step. Analysis (c) of the plan (handle-state pokes at constant indexes) was not needed and
  is not built: hello's growth came only from `int_text`, `shortest` and `show_str`.
- `lib/runtime.zt` `int_text`: `while true` became `while at > 1`, so both digit pokes are proven (`int_text` is
  inlined into about 15 abort-message routines; without this hello text was +1.85%). Same output for every `Int`.
- Fixtures `tests/builders/poke_walk_past`, `poke_one_past_constant`, `poke_below_zero`; std tests in
  `tests/builders/std/builders.zt` (through an alias, constant indexes 4093-4095 on both sides of the short store
  offset, proven and checked). Same output native, `--no-opt`, wasm and wasm `--no-opt`. `bounds.zt` unit test for
  the constant `new_list`/`unfilled_list` length.
- Sizes (30 programs, against step 3): linux-arm64 text geomean 0.9791, every program 0.970-0.993 (hello 0.9718,
  regex 0.9929); file +0.07% to +0.55% (the site records of the new checks). linux-x86-64 text geomean 0.9889 (hello
  0.9870), file +0.04% to +0.38%. The constant-index fold alone: text 0.9995.
- A/B (Docker arm64, `ZONTAN_CPUS=1`, best of 15, against step 3, measured before the fold, which only removes a
  `mov`): goal-4 19 programs geomean 1.002x, max json_std 1.018x, grid 1.013x, sort_structs 1.012x; peaks equal.
- Mutants (`zt-mutants`, spec `memsafe_s3p3_step4.py`): 5 of 5 killed, the unmutated copy clean: native poke
  unchecked, wasm poke unchecked, signed bounds compare, known length + 1, negative constant index accepted. (The
  harness did not substitute `WORK` in golden-case commands, so the wasm cases failed on every copy; fixed.)
- Review (separate agents, large tier, twice): no soundness or correctness bug. Acted on: the constant-index fold, the far
  path tests. CheckOrdered with a `poke` first is likely unreachable today (a parameter index gives no lower limit);
  the fold is traced correct on that path but not exercised. Open, older than this branch, for the user:
  `new_list(-1)` and `new_list(-2)` corrupt the native heap (`rt.zt` `emit_new_list` stores n as the length and
  clears with a negative count; `words_to_bytes` refuses only n <= -3), exit 139; only std code can call it; the fix
  is to refuse n < 0 in `new_list` native and wasm.
- Verify on the final tree: Docker arm64 (golden 1076/0, no-opt 1076/0, wasm 480/0, fuzz seeds 1-5 no mismatch,
  stage2 == stage3); macOS `--mac` (golden 1085/0, no-opt 1076/0, wasm 480/0, stage2 == stage3, desktop_real ok).
  Ubuntu x86-64 not run (both hosts unreachable on 2026-12-08); instead the x86-64 golden fallback in Docker
  (`zt-x64-golden`): 1490 pass, 7 fail, the same 7 fail on main 5131116b (child_pipes killed by the time limit, and
  kernel_mac_desktop and shared_policy built without their `--session` or policy flags: the fallback script, not
  this step); fuzz seed 1, 100 cases, no mismatch.

As built, step 5 (2026-12-08):

- `new_list` refuses a negative count (its own commit before this step, from step 4's open item): `words_to_bytes`
  (native) and `count_to_bytes` (wasm) test the count itself before adding the header words, so `new_list(-1)` and
  `new_list(-2)` stop with "out of memory: allocation too large" instead of making an object whose length word is
  negative. The same wrap was reachable from user code: `range(INT_MIN, INT_MAX).map(f)` segfaulted in `--no-opt`
  builds (`tests/native/range_map_span_wrap`). `new_list` marks its inlined callers, so the refusal keeps its "called
  from" line in optimized builds.
- `str_from_bytes` is checked in `rt.zt` `str_from_words`: two unsigned tests before the routine sets up a frame, `end
  >u length` and `start >u end`, return 0 (a negative start or end is a huge unsigned value and fails the same tests).
  The call site (`codegen.zt` `builtin_code`) branches on 0 to a static refusal stub "range outside the list"
  (`static_refusal`, shared with `builder_refusal`) and marks its inlined callers. wasm: `wasm_rt.zt` `str_from_words`
  makes the same two tests and `wasm_codegen.zt` sets the depth global and aborts.
- `put_range` is a lazy builder routine (`rt.zt` `emit_put_range`, emitted only in binaries that call it, like the
  other builders) instead of an inline copy: an inline destination has length 0, an inline source is boxed; four
  unsigned tests `count <= length(dst)`, `at <= length(dst) - count`, `count <= length(src)`, `from <= length(src) -
  count`; a count of 0 copies nothing. It returns the builder flag and the call site branches to "range outside the
  bytes" as `append_text` does. `Bytes` is a wasm build error, so there is no wasm form.
- Fixtures (`tests/builders`): `str_from_bytes_past_end`, `_start_after_end`, `_negative_start` (same output native,
  `--no-opt`, wasm and wasm `--no-opt`) and eight `bytes_put_range_*` (`past_end`, `negative_at`, `negative_count`,
  `negative_from`, `source_past_end`, `into_short`, `count_past_dst`, `count_past_source`), through std-internal
  functions in `tests/builders/std/builders_bytes.zt`; in-module tests std.builders 24/0 and std.builders_bytes 3/0,
  default and `--no-opt`. The two lines added at the top of `builders_bytes.zt` moved `bytes_zeroed_past_size`'s abort
  line (21 to 23); its expected stderr is updated.
- Sizes (30 programs, against step 4): every linux-arm64 program grows by at least 652 text bytes (163 instructions;
  19 of 30 by exactly 652, hello included; programs that also call `put_range` or more `str_from_bytes` sites up to
  1,116, hmac): text geomean 1.0065, max bytecode 1.0095, hello 1.0088; file +0.13% to +0.49%. linux-x86-64 text
  geomean 1.0038. In hello, `cbz x0` goes from 10 to 35: 25 `str_from_bytes` call sites, most from `int_text` inlined
  into the abort-message routines (the `cbz` and its refusal stub, about 6 instructions each by reading, not counted),
  plus 7 in `str_from_words`. Under the +1% bar but close to it; the lever if a later step needs room is a proof of
  `int_text`'s constant range (`str_from_bytes(digits, at, 20)` with `digits = new_list(20)`) or one refusal stub per
  function for these sites.
- A/B (Docker arm64, `ZONTAN_CPUS=1`, against step 4, so the `new_list` commit included): goal-4 19 programs, best of
  15, geomean 1.002x (1.003x with the csv and deflate std rows), two rows over 1.02x on the first run, report 1.022x
  and std csv 1.028x; re-run best of 30 (twice): report 1.016x and 1.009x, json_std 1.006x and 0.990x, sort_structs
  1.003x and 1.002x, csv (best of 15) 0.993x and 1.005x: json_std, sort_structs and csv are noise; report stays above
  1.0 in all three runs (1.022x, 1.016x, 1.009x), so a cost of about 1% there may be real (under the 1.02x bar).
  chacha (17 MB random input) 0.999x. On the first run aes and chacha (8 MB input) both failed under hyperfine, aes
  again on the second run (cause not examined; chacha ran on the second); aes measured from its own timings instead,
  interleaved, min of 5: 1 KiB seal 1.003x, open 1.006x; 64 KiB 1.011x, 1.014x; 16 MiB 1.006x, 0.984x. deflate
  `measure` on a 2.6 MB text with packed inputs 0.992x. Peaks equal where logged (the 19 goal-4 rows and chacha; not
  logged for csv, deflate, aes). https not measured (needs the TLS fixture server): aead reaches the `put_range` calls
  in `tls_cipher.zt`, not the seven in `tls_record.zt` nor those in `tls_keys` and `tls_x25519`, so those stay
  unmeasured.
- Mutants (`zt-mutants`, spec `memsafe_s3p3_step5.py`): 19 of 19 killed, the unmutated copy clean.
- Review (separate agent, top tier): no bug. Notes: an inline destination is refused for `at = 3, count = 0` where the
  rule allows it (no std caller); no fixture for the inlined-callers trace of a `str_from_bytes` refusal; a signed
  source-count test and dropping the `count == 0` skip are equivalent mutants. Open, older than this step, for the
  user: `put_range` does not test that the destination is writable (a static or shared `Bytes` takes an in-range
  write; `branch_unless_writable` exists), and `str_from_words`' inline path does not mask words to 0..255 (a word
  over 255 spills into the next byte or the tag byte: wrong text, no access outside the object). Only std imports
  `std.native`.
- Verify (both this step and the `new_list` commit): Docker arm64 golden 1090/1, no-opt 1090/1, wasm 486/0, fuzz seeds
  1-5 no mismatch, wasm fixed point; macOS `--mac` golden 1099/1, no-opt 1090/1, wasm 486/0, stage2 == stage3. The one
  golden failure on both hosts was `bytes_zeroed_past_size`'s moved line, fixed above and re-run by hand (default and
  `--no-opt`, stderr equal to expected); std.builders 24/0 and std.builders_bytes 3/0 re-run by hand on the final
  tree, default and `--no-opt`. desktop_real failed on outside key presses during the run (typed letters in the
  loopback text), not this step. Ubuntu x86-64 not run (both hosts unreachable on 2026-12-08); x86-64 golden fallback
  in Docker: 1494 pass, 7 fail, the same 7 as on step 4 and on main 5131116b (child_pipes timeout in the fallback's
  container; kernel_mac_desktop and shared_policy built without their `--session` or policy flags: the fallback
  script, not this step); fuzz seed 1, 100 cases, no mismatch.

As built, step 6 (2026-12-08):

- `put_le64`, `put_be64`, `put_le16` are checked (`codegen.zt` `put_code`, `checked_span`, `span_past_end`); no call
  site changed. A single check is `orr bytes, at` then `cmp #0; b.lt` (a negative `at`, or an inline `Bytes`, whose word
  is negative), then `at > length - w` as a signed compare: `at` is known non-negative there, so a length below `w`
  (a negative difference) refuses. A proven put of width 8 emits no check; a proven `put_le16` keeps the inline test,
  because an inline `Bytes` holds up to 7 bytes. Ordered pairs (`CheckOrdered`) test `later + w <= length` and share
  `StubOrderedSpan`, which retests the first put to report it when it is the one outside. `Bytes` is a wasm build
  error, so there is no wasm form.
- Analysis: `bounds.zt` `later_span` joins a later put whose position is the first position plus a non-negative constant
  (guarded against passing `INT_MAX`), and `byte_len` is in `cannot_abort`, so a length read does not break a run (of puts, and also of ordered index checks, which use the same test). The join
  is step 1's open decision on computing a later position from the base; which of the shapes step 1 named (`tls_cipher`
  xor groups, `tls_x25519`, the chacha run) now pair was not examined.
- Refusals go through the shared tails with `put_word_error` / `put_half_error` (`lib/runtime.zt`, optional roots):
  the message `bytes_int_problem` gives for a `put`, or "put cannot write into an inline Bytes".
- Fixtures `tests/builders/bytes_put_*` through std-internal functions (`builders_bytes.zt`, `builders_put.zt`,
  `builders_far.zt`), and `bounds.zt` unit tests for the join, its two guards and the `byte_len` run. No `byte_len`
  program fixture: its output is the same with or without the pairing.
- Checks left in the code, counted on an earlier codegen shape and not recounted: aead 24, https 48, deflate 17 word and 3
  half. The plan's "one check per run" was already withdrawn at step 1.
- Sizes (against step 5): of the 30-program set, linux-arm64 text grows only in aead (1.0070, file 1.0052) and deflate
  (1.0053, file 1.0019), geomean 1.0004; https 1.0020 and tls_handshake 1.0022, measured apart. linux-x86-64 text
  aead 1.0079, deflate 1.0079, https 1.0030, tls_handshake 1.0031, the rest 1.0000; the https file there is 1.0262, one
  64 KiB segment step. The rsa row was not measured (`rsa_ops.zt` builds only from a std dir); its only put is
  `put_be64` in `tls_rsa.zt` `octets_of`, once per output word, so its cost is argued negligible, not measured.
- A/B (Docker arm64, `ZONTAN_CPUS=1`, against step 5): first run, two rows over 1.02x, chacha 16 MiB open 1.029x and
  deflate `measure` 1.023x, the rest of aes and chacha 0.983x-1.017x. Re-run (15 rounds min, deflate best of 21, on the
  tree with the final codegen): aes 0.990x-1.005x, chacha 1.006x-1.013x (16 MiB open 1.013x), deflate 0.984x: all under
  the bar. Speed of hash, hmac, encode, rsa and https was not measured, no row was compared with its
  [goals](../goals.md) bar (these runs are against step 5 only), and peak memory was not recorded.
- Mutants (`zt-mutants`, spec `memsafe_s3p3_step6.py`): 14 of 15 killed, the unmutated copy clean. The survivor,
  `joined_offset_plus_one` (the covered end of a joined run one byte too long, an unsound proof), is killed by the
  fixture added for it, `bytes_put_chain_third_past`, checked by hand and not by a re-run of the harness.
- Review (separate agent, top tier, two rounds): round 1 found a compiler crash, not an unsoundness: `tbnz` reaches only
  32 KB, short of the refusal stubs at the end of a long function; it is `cmp` + `b.lt` now (fixture
  `bytes_put_far_from_end`). Also acted on: `byte_len` in `cannot_abort`, `at` loaded once, 19 new fixtures (that one included).
  Round 2: no memory-safety bug, messages and sites right; its test gaps are closed.
- Open: no put tests that the buffer is writable, so an in-range put into a static literal or a shared `Bytes` writes
  in place, checked or proven (the same gap as `put_range`; only std imports `std.native`). `covered` assumes no builtin shortens a `Bytes`
  in place and the old value is put into again; the review found none (its search was not exhaustive). `b.cond` reaches
  1 MB, so a function with more code than that still fails to build, as with every other bounds check.
- Verify on the final tree: macOS `--mac` (golden 1131/0, no-opt 1122/0, wasm 486/0, stage2 == stage3, desktop_real
  ok); Docker arm64 (golden 1122/0, no-opt 1122/0, wasm 486/0, fuzz seeds 1-5 no mismatch, stage2 == stage3); Ubuntu
  x86-64 (818/0 twice, wasm 486/0, fuzz no mismatch; third-party check skipped).

As built, step 7 (2026-12-08):

- Main (82bf1f7e) merged into the branch first: its `lib/std/desktop.zt` `record_unit` and a test read with
  `raw_byte_at` at three places; they read with `byte_at` now (`record_word` takes `str_word`, as main wrote it).
- Deleted: both `raw_byte_at` declarations (`Str`, `Bytes`) from `lib/native.zt`, its arms in `codegen.zt` and
  `wasm_codegen.zt`, and its name in the pass lists of `cse.zt`, `fast_paths.zt`, `hoist.zt` and `unroll.zt`. The
  literal-read fold test in `unroll.zt` reads with `checked_byte_at`; `tests/builders/std/builders.zt` reads with
  `byte_at`; the regex mutant script dropped its `raw_byte_at` substitution. No `raw_byte_at` is left in `compiler/`,
  `lib/` or `tests/`; the seeds still name it and build `compiler/` (no seed refresh).
- Docs: [native-audit](native-audit.md) §2 re-issued (the `raw_byte_at` row gone; `poke`, `str_from_bytes`, `put_le64`,
  `put_be64`, `put_le16`, `put_range` checked, writability not tested), §3 re-issued (`lower.zt` and `char_views.zt`
  emit `checked_byte_at`; the pipelines row cites the F1 fix; a closures row for the text slice), §7 has the part 3
  mutation table, and each verdict file under `native-audit/` has a "Re-issued 2026-12-08" paragraph. `docs/unicode.md`,
  `docs/regex.md` name `byte_at` where they named `raw_byte_at` as the current read, `std-boundary.md` names
  `raw_byte_slice` (std.unicode's remaining unchecked-looking primitive, total since dee1ac2), and `str-index.md`
  names `checked_byte_at` for the slice's lead-byte read.
- Review (separate agent, top tier): the merge, the deletion and the §2 rows hold. It found a speed regression older than
  this step: since step 3 turned std.text's `Bytes` reads into `b[i]`, which lowers to `bytes_at`, the literal-read fold
  of `unroll.zt` (C3 of [byte-search](byte-search.md)) no longer folded `b","` in a `Bytes` `byte_index_of` loop, and
  step 7 removed the last name that did. `is_indexed_byte_read` names `bytes_at` now; the unit test reads an `OBytes`
  with `checked_byte_at` and with `bytes_at` (a hand mutant that drops the name fails it), and a probe loop calling
  `byte_index_of(b, b",", at, b.len())` has `int 44` after 30 passes again. `fast_paths.zt` `is_plain` does not name
  `bytes_at` either; the review found no std function that loses a fast path, so it is unchanged. Also acted on: six
  doc corrections (mutation table rows 1 and 2, the closures row's form and its fourth path, the `Bytes` sentence of
  §2, the re-issue paragraph's wording, `str-index.md`).
- Verify before the review fix (2803a3d3 + docs): Docker arm64 (golden 1122/0, no-opt 1122/0, wasm 486/0, fuzz seeds
  1-5 no mismatch, stage2 == stage3, wasm fixed point); Ubuntu x86-64 (818/0 twice, wasm 486/0, fuzz no mismatch, stage2
  == stage3; third-party check skipped); macOS `--mac` (golden 1131/0, no-opt 1122/0, wasm 486/0, stage2 == stage3,
  desktop_real ok).
- Verify on the final tree (with the review fix): Docker arm64 (golden 1122/0, no-opt 1122/0, wasm 486/0, fuzz seeds
  1-5 no mismatch, stage2 == stage3, wasm fixed point); Ubuntu x86-64 (818/0 twice, wasm 486/0, fuzz no mismatch,
  stage2 == stage3; third-party check skipped); macOS `--mac` (golden 1131/0, no-opt 1122/0, wasm 486/0, stage2 ==
  stage3, desktop_real ok). Seeds not refreshed: the old seeds build `compiler/`.
- Not measured: sizes and A/B. Only std-internal code named `raw_byte_at` and none did after step 3, so the step
  changes no binary but those with a `Bytes` literal read that now folds again; not confirmed with `zt-byte-identity`.
- Part 3 is closed. Open items, older than this step and left for the user: no writer (`poke`, the `put_*`,
  `put_range`) tests that its buffer is writable; `str_from_words`' inline path does not mask items to 0..255; the
  `b.cond` reach of 1 MB; the step 6 rows not measured (hash, hmac, encode, rsa, https, goals bars, peaks).

#### 5.1.4 Stage 3 part 4: plan (2026-12-11)

Plan (2026-12-11), APPROVED by the user 2026-12-11 as proposed (the three open points below: appending forms for the GCM, hex and base64 kernels that fill a whole fresh buffer; the writable test for primitives that write a whole buffer per call; group F in part 4, first). Counted on main 93303367, in `lib/` (calls only; the declarations
in `lib/native.zt`, the embedded std in `compiler/stdlib.zt` and `*_test.zt` files are not counted). Part 4 covers
every `std.native` primitive that still has a precondition on a value after part 3, plus those found while counting
them (group F). Dropped as total already: `sys_read_more`, `sys_read_more_bytes`, `sys_pread_more`, `sys_pwrite`,
`sys_ftruncate`, `sys_fsync`, `sys_file_lock`, `sys_fstat`, `sys_terminal`, `terminal_keep`, `sys_recvfrom`,
`sys_sendto`, `sys_getdents`, the buffer of `sys_readlinkat` (its path is in group A), `desktop_next`, `desktop_text`,
`desktop_status`, `desktop_window`, `desktop_page`, the signal and child-table words, `archive_*` and `tls_*_hook` (Zontan
functions behind the name, no memory access of their own).

What is wrong today, by group:

- **A. Path arguments**, 15 primitives, 54 calls: `sys_access` 6, `sys_mkdir` 3, `sys_unlink` 6, `sys_rmdir` 3,
  `sys_openat` 18, `sys_stat_at` 2, `sys_readlinkat` 2, `sys_mkdirat` 3, `sys_unlinkat` 3, `sys_renameat` 1 and
  `sys_symlinkat` 2 (two paths each), `sys_fchmodat` 1, `sys_utimensat` 1, `sys_openat2` 1 and `sys_sandbox_init` 2 (its
  profile text). `data_pointer` (`codegen.zt` 6336) boxes an inline text and adds 16; nothing tests the terminating NUL,
  and the kernel (libc on macOS) reads to the first zero byte, so a heap text without one is read past its length. The
  runtime's `c_path` (`runtime.zt` 2824, 47 uses) appends the NUL and `has_nul` refuses an interior one, but
  `wasm_host.zt` `env_access`, `env_mkdir`, `env_unlink`, `env_rmdir` (272-284) pass a guest text as it came. An inline
  text cannot overrun: `box_inline` stores its 7-byte payload in an 8-byte word whose last byte is zero. `sys_open` (4
  calls) is not a pointer pass: `rt.open_path` (`rt.zt` 7376) copies `byte_len` bytes into the 4,096-byte context buffer
  `path_buf` and writes the NUL itself, with no length test; it is listed under F.
- **B. Buffers the kernel reads.** `sys_write` 7 (`codegen.zt` 7619), `sys_send` 2 and `sys_send_bytes` 1
  (`net_syscall_code` 6373): kernel reads `count` bytes at data + `at`, no test. `sys_connect` 6, `sys_bind` 3,
  `sys_setsockopt` 2, `sys_landlock_create_ruleset` 1: a `length` or `size` argument the kernel trusts (the runtime
  passes `byte_len` of the same text; `tls_record.zt` 1337-1338 pass the constants 16 and 4). `sys_seccomp_filter` 1:
  reads 8 * `count` bytes (the runtime passes `program.len()`). Fixed records read: `sys_futimens` 1 and
  `sys_utimensat` 1 (32 bytes), `sys_openat2` 1 (24), `sys_landlock_add_rule` 2 (12 for a path rule, `PATH_RULE_BYTES`
  in `sandbox.zt` 25; 16 for a port rule). Commands that turn a value into an address: `sys_fcntl` and `sys_prctl` pass
  the command through (`codegen.zt` 6684-6714, 6812), and `fcntl` `F_GETLK`/`F_SETLK` (and `F_GETPATH` on macOS) or
  `prctl` `PR_GET_NAME` make the kernel read or write at the value; `sys_setsockopt`'s level and name likewise
  (`SO_ATTACH_FILTER` reads through a pointer inside the value). native-audit §2 lists `sys_fcntl` as "no memory".
- **C. Records the kernel writes.** `sys_pipe` 1 (8 bytes), `sys_wait4` 3 (4), `sys_stat_at` 2 (`statx` or `stat`,
  callers pass 256), `sys_fcntl_path` 1 (1,024, macOS), the `sys_sandbox_init` error slot 2 (8), `sys_accept` 2 and
  `sys_getsockname` 3, `sys_poll` 9 (8 bytes per entry, read and written; `sys_poll("", 0, ms)` is the sleep).
  `address_slot` (6349), used by accept and getsockname, dereferences the argument with no inline test (an inline text
  is a tagged value, not an address) and stores the `socklen_t` at data + 0 with no length >= 8 test; `recvfrom_address` (6484) has both tests. No record
  primitive tests its size or that the buffer is writable (`branch_unless_buffer_holds` 5807, the `sys_fstat` form,
  tests heap and size but not writable).
- **D. Kernels.** `hex_encode` 3, `hex_decode` 4, `base64_encode` 2, `base64_decode` 2, `equal_constant_time` 3,
  `sys_getrandom` 1, `md5`/`sha1`/`sha256`/`sha512` `_blocks` and `_final` 1 each, `gcm_kernel_seal` 3,
  `gcm_kernel_open` 5, and `gcm_kernel_check` 4 (`tls_cipher.zt` 2059-2355, for the kernel tests; `check_kernel` in
  `gcm_kernels.zt` 680 reads 16 bytes of `a` and writes 16 or more of `out` untested). Several arguments reach the
  kernels unboxed, so an inline text there is a tagged value read as an address: hash `out` and `state` (`codegen.zt`
  8240 boxes only `data`), the GCM key, nonce and dst and open's `src` (`gcm_kernels.zt` 132-140), hex and base64 `out`
  (`codegen.zt` 8141-8144). Their contracts are in
  [native-audit/std-crypto-json-sandbox.md](native-audit/std-crypto-json-sandbox.md) (kernel table): no output size
  test anywhere, `hex_decode` reads one byte past an odd-length text, `base64_decode` trusts its `end` argument, the
  hash `_blocks` loop is do-while (count 0 runs 2^64 times), `equal_constant_time` reads `len(a)` bytes of `b`,
  `sys_getrandom` trusts `at` and `n`. The GCM entry (`gcm_kernels.zt` `aead_kernel` 309) adds `src_at` and `dst_at`
  untested, takes the AES-128 path for any key length but 32, reads the 12-byte nonce untested, and writes the tag at
  dst + len (seal) or reads it at src + len (open). The rows of
  [native-audit/std-tls-crypto.md](native-audit/std-tls-crypto.md) 35-41 still name `gcm_aes_*` and `expand_key_asm`,
  which no longer exist.
- **E. `ascii_char`**, 15 calls (runtime 10; desktop, unicode, calendar, `wasm_host`, `tls_record` 1 each). wasm reads
  the static table at 24 * b with no test (`wasm_codegen.zt` 2066): a memory read outside the table. Native ORs the
  byte into `INLINE_CHAR_TAG` (`codegen.zt` 7902): a byte of 128 or more, or a negative one, makes a text that is not
  UTF-8 (`inline_len` reads 3 bits, so the length stays <= 7 and no read leaves the payload): a breach of §5.1's
  UTF-8 rule, not of memory.
- **F. Found while counting.**
  - The wasm engine host. `wasm_text(at, count)`, `wasm_put(at, text, count)`, `wasm_put_byte(at, b)` and
    `wasm_trace(at, depth)` (`codegen.zt` 8166; `wasm_native.zt` `emit_copies` 2081 and `emit_trace` 2130) add `at` to
    the memory base with no test against the memory's size; `wasm_put` copies `count` bytes of `text` without comparing
    `count` to its length; `wasm_text` allocates `count + 16` before anything tests `count`. Only the `PROT_NONE`
    reservation (8 GiB + 64 KiB) protects, and only while `at + count` stays inside it. `module_str` (`wasm_host.zt`
    419) and `env_web_apply` (471) take a 64-bit length word from guest memory, so a guest module can make the host
    read or write outside the reservation. `wasm_trace` writes min(frames, `depth`) words at `at`. `wasm_call` reads 7
    words of its list (its only caller pads to 7). The engine binds imports by field name only (`wasm_native.zt`
    1627-1630, `wasm_load.zt` 369-381), so a guest can declare `env.write` with i64 parameters and pass any 64-bit
    value: no host function may assume 32-bit arguments.
  - `sys_open` (`env_open`, `wasm_host.zt` 135, with the guest's `len`; also 229, 238 and `runtime.zt` 2326, which
    tests `PATH_LIMIT` first): `rt.open_path` copies `len` bytes into the 4,096-byte `path_buf` of the task context with
    no length test, so a guest path of 5,000 bytes overwrites the context.
  - `arg_text(i)` (`rt.zt` `emit_arg_text` 7358) loads argv_base + 16 + 8 * i with no bound. A guest reaches it through
    `env_arg_len` and `env_arg_copy` (`wasm_host.zt` 125-131) with any index: past `argc` it reads the host's
    environment strings (around the run policy), then auxv words as addresses. `std/desktop.zt` 417 uses
    `arg_text(-1)` (argv[0]). native-audit §2 has no row for it.
  - `sys_exec` (`rt.zt` `rt_emit_exec`) and `sys_spawn` (`codegen.zt` `spawn_code`, `execve_arrays`): the argument
    pointers go into a stack array of about 8 * (`count` + 2) bytes (spawn: `argc` + max(`envc`, 0) + 3 words), then the
    blob is walked for `count` NUL-ended strings with no end bound. A negative `argc` wraps the size; a large count moves
    the stack pointer past the 64 KiB guard (`GUARD_BYTES`), so the pointer writes land in whatever mapping lies below;
    a blob with fewer NULs than `count` is read past its end. `env_exec` (`wasm_host.zt` 159) takes blob and count from
    the guest; the runtime callers build the blob themselves (`runtime.zt` 3441-3458, NULs refused) but do not bound
    the count of arguments.
  - `desktop_replace` (`desktop.zt` 2379): copies the units text (boxed at 2601-2602) into the 8,192-byte pending
    action list with no room test (`desktop_press` has one). Its caller caps one call at 2,040 units.
  - The wasm form of `sys_write` (`wasm_codegen.zt` 1910-1913) passes text + 16 + at and count with no test.
  - `web_read`: the JS host (`web_host.js` 354) writes `answer.length` bytes at text + 16 with no room test. Only the
    wasm heap can be hit.

Measured before the plan: nothing. The costs below are instruction counts read from the code; step 0 measures them,
on arm64 and x86-64 (the translator spills some registers, so per-site sizes may differ there). `data_pointer` is 12 to
14 instructions per argument today (`box_inline` 11 to 13, 1 add). The same work as a shared routine per box slot
(box, test, return the data pointer or -1) is 3 to 4 per site: move, `bl`, `tbnz`, move. So paths should get smaller.
Buffer and record tests as routines are 3 to 5 per site; kernel entry tests are inside the kernels, once per binary.
That is under part 3's checked read (7 to 9 per site), and there are tens of sites, not hundreds.

| Question | Decision |
|---|---|
| Refusal | Syscalls give -EINVAL (-22) before the system call, as `sys_pwrite` and `sys_fstat` do: they have an error channel and std maps it. Kernels abort with a message, as `put_range` does (part 3 step 5): their callers are std code that sized the buffer, so a bad range is a bug to report, not an outcome to handle. The engine host traps (exit 134, `TRAP_EXIT`) with a message that names the host function: the bad value came from the guest |
| Form | Tests out of line, one shared routine per shape, called once per call. Size binds (parts 1 to 3), and a system call or a kernel dwarfs a `bl`. Shapes: `path_pointer` (box into slot a or b; length >= 1 and the last byte 0; data pointer or -1); `span_pointer` (the four tests of `positioned_write_code`: 0 <= at, 0 <= count, count <= length, at <= length - count; data + at or -1); `record_room` (heap and writable as `branch_unless_writable` means it, length >= size, the text-kind bits cleared as `room_to_fill` does, because the kernel writes arbitrary bytes; data pointer or -1). Every range test anywhere in this part uses the subtraction form (count <= size, then at <= size - count), never a sum, so no value overflows: a sum like at + count or dst_at + len + 16 wraps for values near 2^63 and passes. Each routine's clobber set is written down at step 0 and checked against every call site's live registers (`sys_write` keeps fd in x9, `branch_unless_writable` clobbers x10 and x11, spawn keeps x3-x7, x9, x10, x14 and x15 live) |
| A paths | Every path argument goes through `path_pointer`; two-path calls use slots a and b. Interior NULs stay the runtime's rule (`has_nul`): the primitive tests only what memory needs. `wasm_host` appends the NUL to a guest path (its `c_path`, as the runtime does) before the call, so guest programs keep working and the primitive refuses a text without one |
| B reads | `sys_write`, `sys_send`, `sys_send_bytes` through `span_pointer`. The `length` arguments of connect, bind, setsockopt and the `size` of landlock_create_ruleset are dropped: the primitive passes `byte_len` of the text. seccomp_filter drops `count` and passes `byte_len / 8`, refusing more than 65,535 entries (`sock_fprog.len` is 16 bits) and a length that is not a multiple of 8. Fixed records the kernel reads (futimens and utimensat 32, openat2 24, landlock_add_rule 12 for a path rule and 16 for a port rule, any other kind refused): length >= size; writability is not needed. `sys_fcntl`, `sys_prctl` and setsockopt's level and name accept only the commands std uses (`F_SETFD`, `F_GETFL`, `F_SETFL`, dup-above: `runtime.zt` 3763, 5880-5885, 6242; `PR_SET_NO_NEW_PRIVS` 7390; the setsockopt pairs std passes), else -EINVAL |
| C writes | `record_room` with the record's size: pipe 8, wait4 4, stat_at 256 on both systems (what `sys_fstat` tests), fcntl_path 1,024, the sandbox_init error slot 8, accept and getsockname 8 (then the `recvfrom_address` setup), poll 8 * count with 0 <= count <= length >> 3. Poll with count 0 skips the room test and passes a null address, so `sys_poll("", 0, ms)` (an inline text) still sleeps; poll's test runs before `idle_poll` (`codegen.zt` 6840), which reads the entries too |
| D kernels | Entry tests, once per call. Each argument that is an object is tested for `INLINE_BIT` first and refused when inline, before any length word is read (the kernels box only some arguments). "Output size" is the length of `out`: after part 2 every caller passes `zeroed_str(n)`, whose length is n, and the kernel tests that `out` is writable. hex_encode: out >= 2 * len(data). hex_decode: even length, out >= len / 2. base64_encode: url is 0 or 1, out >= the encoded size. base64_decode: 0 <= end <= len(text), end % 4 != 1, out >= decoded_size(end). equal_constant_time: unequal lengths answer false without reading (every caller compares lengths first or passes two 16-byte tags, so no result changes; lengths are public). getrandom writes, so it takes the writable test and the text-kind clear with the span test (a writing span, not `span_pointer`'s read form), and count <= 256. Hash `_blocks`: count >= 1, 0 <= at <= len(data) tested before the shift, count <= (len(data) - at) >> 6 (>> 7 for sha512), state and out >= S. Hash `_final`: state and out >= S. GCM: key length 16 or 32, nonce length 12, 0 <= src_at, 0 <= len, len + 16 <= length(src) - src_at for open (len for seal), len + 16 <= length(dst) - dst_at for seal (len for open), each with len tested first, dst writable. `gcm_kernel_check`: the lengths of `a` and `out` it reads and writes |
| E `ascii_char` | `b <u 128`, else abort ("ascii_char outside 0..127"), native and wasm, through part 3's compact refusal path: on wasm it keeps the table read inside the table, on native it keeps §5.1's UTF-8 rule. A constant argument folds the test away; an argument the bounds analysis places in 0..127 keeps no test, as a checked read does |
| F engine | One host test, `guest_span(at, count)`: 0 <= count <= size, 0 <= at <= size - count, size = pages << 16 (the engine's page count, the bss word `emit_grow` updates), else trap. `wasm_text` tests before the allocation; `wasm_put` also tests count <= length(text); `wasm_put_byte` is a span of 1; `wasm_trace` tests 0 <= depth <= (size - at) >> 3 after 0 <= at <= size; `wasm_call` traps unless the list has at least 7 items. The translator also refuses an import whose type differs from its host function's signature, so host functions see the values their signature says |
| F open, args | `rt.open_path` keeps its copy and tests 0 <= len < 4,096 (the `path_buf` size) first, else -EINVAL; `sys_open` stays out of `path_pointer` (its callers pass no NUL). `arg_text(i)` answers "" unless -1 <= i < `arg_count` (-1 is argv[0], as `std/desktop.zt` 417 uses) |
| F exec, spawn | `count` and `argc` >= 0, `envc` >= -1 (-1 inherits the environment), else -EINVAL. One pass over the blob before anything is written: it ends in a NUL when it is not empty and holds at least as many NULs as the strings walked (spawn: 2 + argc + max(envc, 0), for dir and path before the arguments, `runtime.zt` 6465), else -EINVAL. The pointer array moves from the stack to a heap block (one allocation per spawn or exec, freed when the parent resumes or the exec fails); the allocation saves the live argument registers as `flush_keeping_arguments` does. exec's refusal comes before `flush_open_files` and `terminal_restore` (`rt.zt` 8424-8431), so a refused exec leaves the program's state as it was |
| F desktop, web | `desktop_replace` answers false (refused) unless end + align(header + length) <= 8,192, the test `desktop_press` makes. `web_read`: `web_host.js` writes nothing unless `answer.length` <= the text's length word |
| Stage 4 | Stays byte-identical: every test lives in a routine or a kernel entry (nothing to annotate), except `ascii_char`'s, which is removed by the same analysis as a checked read and annotated with it |
| wasm | The A to D primitives are a wasm build error or have their own wasm forms (part 2 group D), except `sys_write`, whose wasm form gets the same four span tests (trap on failure); wasm also gets the `ascii_char` test and the `web_read` test. The engine host (F) is native code |
| Seeds, order | No seed refresh, provided `compiler/` reaches none of the primitives whose arguments change (connect, bind, setsockopt, landlock_create_ruleset, seccomp_filter): checked at step 0. A kept name that gains a test needs no coexisting copy; `tools/embed.zt` in every commit that touches `lib/` |

Call sites by group:

| Group | Sites | Change at the call site |
|---|---|---|
| A paths | 54 | none in the runtime (it passes `c_path`); `wasm_host` appends the NUL to guest paths (4 sites) |
| B reads | `sys_write` 7, `sys_send` 2, `sys_send_bytes` 1, length-taking 13, fixed records 5, fcntl and prctl commands | the length, size and count arguments go (13 sites) |
| C writes | 23 | none: every caller already passes `zeroed_str` of the right size |
| D kernels | 31, and `gcm_kernel_check` 4 | none (appending forms, if approved, change the GCM, hex and base64 callers) |
| E `ascii_char` | 15 | none |
| F | engine host 24, `sys_open` 4, `arg_text`, exec 3, spawn 1, desktop 1, web 1 | `module_str` and `env_web_apply` need no change: the primitive traps |

Why these hold: (1) a primitive that tests its own arguments holds for every caller, present and future, including a
hostile wasm guest; (2) after part 2 a text's length counts written bytes and never exceeds its capacity, so "inside
the length" bounds a kernel read and "length >= size" bounds a record write; (3) a NUL as the last byte inside the
length bounds what the kernel reads for a path, and the runtime's `has_nul` keeps the meaning; (4) every refusal uses an
error channel the caller already has (-EINVAL, the abort path, the engine trap), so no message changes for a correct
program.

Alternatives, and why not:

- **Inline tests at each site**, the `sys_fstat` form: 5 to 9 instructions per site against 3 to 4, at the same speed
  next to a system call. Size binds.
- **Keep the length arguments and test `length <= byte_len`.** One more compare for a parameter that can only be
  `byte_len`; dropping it removes the precondition instead of testing it.
- **Keep the stack array for exec and spawn, bounded** (-E2BIG above about `STACK_PER_CALL_BYTES` / 8, some 6,000
  pointers). No allocation, but it refuses argument lists Linux accepts (2 MiB of strings); the heap block has no such
  limit and costs one allocation next to a fork and an exec.
- **`ascii_char` masks its argument to 0..127.** Hides the bug the test reports.
- **Bound the engine through the reservation** (every host function masks at and count to 32 bits). Holds only while
  every present and future host function masks; one test in the primitive covers them all.
- **Kernels return a refusal code.** Every caller would have to test a code for a case that is a bug.

To check first (step 0): `compiler/` reaches none of the primitives whose arguments change; the engine's page count is
current at every host call; every `ascii_char` caller passes 0..127 (`runtime.zt` 2041, 10429-10433 and 10502 take key
bytes); the stack size of a task (the reach of the exec and spawn finding); where `web_host.js` finds a text's length
word; every `sys_fcntl`, `sys_prctl` and `sys_setsockopt` command std passes (the allow-lists); which wasm guests
(tests, the wasm runtime) declare imports with types other than the host signatures.

Review (separate agent, large tier; top tier was unavailable), worked in above: `sys_open` copies into `path_buf` with no
length test (moved from A to F); `arg_text`, `sys_fcntl`, `sys_prctl` and setsockopt's level and name were missing;
the spawn NUL count was one short; the Landlock rule sizes were swapped; sum-form tests overflow near 2^63 and the
engine does not check import types; kernel arguments can be inline; `sys_poll("", 0, ms)` would have been refused;
the wasm `sys_write` was missing; `gcm_kernel_check` was left out; clobber sets, the exec refusal order, the step 1
A/B rows, boundary fixtures and the arm64-only kernel runs; smaller corrections (`desktop_replace` already boxes,
`box_inline`'s size, the group D count, group E on native is UTF-8, not memory).

Order of work, one commit each, std regenerated with `tools/embed.zt` in every commit that touches `lib/`. The engine
host (F) goes first because a guest module can reach it:

| Step | Content | Verify point | Model |
|---|---|---|---|
| 0 | Base numbers on 93303367: sizes (text and file bytes) of hello, the goal-4 set and the std rows aead, encode, hash, hmac, https, http, copy, scoped_reads, child_lines; AES-GCM bulk rows. The routines `path_pointer`, `span_pointer`, `record_room` and `guest_span`; a std-internal test module run through `ZONTAN_STD_DIR`, as `tests/builders/std/builders.zt`, that calls each primitive with each bad argument (filled in per step); the list above | golden macOS, Ubuntu x86-64, Docker arm64, wasm; no call changed, so binaries that reach none of them are byte-identical | large high |
| 1 | Group F: engine host tests and import types, `sys_open`'s copy, `arg_text`, exec and spawn (blob test, heap array), `desktop_replace`, `web_read`; hostile-guest fixtures (a 64-bit length word behind `module_str`, a span past the memory, at = 2^63 - 1 with count 1, depth = 2^61, a 5,000-byte path, an argument index past argc, negative and oversized counts to `env_exec`, a spawn blob with exactly 1 + argc + envc NULs) | Ubuntu verify, `--mac` (with `desktop_real` only after the user's yes and the hands-off warning), the wasm engine suites; A/B child_lines and the process rows (spawn and exec change here); sizes of engine binaries and the goal-4 set | large high |
| 2 | Group A | Ubuntu verify, `--mac` (libc path calls); sizes (expect smaller); A/B goal-4, copy, scoped_reads | large high |
| 3 | Group B, the argument removals included | Ubuntu verify, `--mac`; A/B http, http_server, http_unix, https, download, copy; sizes | large high |
| 4 | Group C | Ubuntu verify, `--mac`; A/B child_lines, http_server (accept, poll); sizes | large high |
| 5 | Group D, with the appending forms if approved; fixtures with inline arguments and with dst_at = len = 2^63 - 1 | Ubuntu verify (hex, base64, getrandom; the hash and GCM kernels abort on x86-64, `codegen.zt` 8232 and 8246, so their fixtures and mutants run on arm64 only: Docker and `--mac`); rows aead, encode, hash, hmac, rsa, https against their goals bars; sizes | large high |
| 6 | Group E | Ubuntu verify, wasm; sizes; `zt-byte-identity` on programs that pass `ascii_char` only constants | large high |
| 7 | Native-audit §2 rows re-issued (A to F "checked"; new rows for `arg_text`, `sys_open`'s copy and the fcntl and prctl commands; the `sys_fcntl` "no memory" entry corrected; and stale text: `new_list` and `reserved_texts` still state `n >= 0` though aba58564 made them abort, the `sys_terminal` and `sys_fstat` rows name `new_str` where callers use `zeroed_str`, the `object_*` row of primitives part 1 deleted); verdict files re-issued (std-tls-crypto 35-41 for `gcm_kernel_*`); the mutation table in native-audit §7; results under this plan | full verify on the three hosts, fixed points | mid medium |

Bars: §5.1's after every step (A/B geomean <= 1.01x, no program over 1.02x, binaries <= +1%, peaks equal), size read as
text bytes and file bytes (a 64 KiB ELF or 16 KiB Mach-O step is layout, reported, not a miss). A step over +1% text
stops and makes its sites smaller before the next. Crypto rows keep their [goals](../goals.md) bars. A miss nothing
can remove is recorded with its cost for the user, as parts 1 to 3 did.

Mutation: one spec per step under `tools/mutants/` run by `tools/mutants.zt`. Each new test weakened alone must fail a
fixture of the step's test module: a compare dropped, signed for unsigned, a size off by one, the NUL byte read one
off, the writable test dropped, the text-kind clear dropped, the page shift off by one, the blob's NUL count compare
off by one, the heap array one word short, each kernel entry test dropped, a subtraction-form test turned back into a
sum. Mutants catch a weakened test, not a wrong specification (a size swapped, a count off by one in the plan itself),
so each step's fixtures also pin the boundary values: the exact record sizes on both systems, the exact NUL count, the
overflow values of step 1 and step 5, an inline argument to every kernel. The unchanged tree survives. A
`lib/runtime.zt` or `lib/wasm_host.zt` behaviour edit copies the runtime files into each scratch directory and points
`ZONTAN_RUNTIME_DIR` at the copy, as part 3 did.

Open, for the user:

1. AES-GCM bulk is 1.05-1.13x the merge base (0.78-0.96x Go) because part 2 left one clearing pass per output buffer.
   Proposed: step 5 gives the kernels whose output is a whole fresh buffer (`gcm_open`, `seal_raw`, `seal_framed`,
   hex and base64 encode) an appending form (write at the length, raise it; the caller passes `str_with_room`), since
   the entry test is written anyway; `seal_in_place` and `seal_into` keep the offset form. If the measure does not
   close the gap, accept it and record the cost. Closed at step 5: built as proposed, AES-GCM bulk 0.93-0.99x the
   merge base ("As built, step 5").
2. Writable test, open since part 3: proposed for every primitive that writes a whole buffer per call (group C, the
   kernels); the per-item writers (`poke`, `put_le64`, `put_be64`, `put_le16`, `put_range`) stay untested and the row
   says so, for stage 5 (V4 typestate) to settle.
3. Group F (engine host and its import types, `sys_open`'s copy, `arg_text`, exec, spawn, desktop, web) is outside
   §5.1's list. Proposed: in part 4, first.

As built, step 0, first half (2026-12-11): base numbers and the "To check first" list. The routines and the test
module are the second half.

- Base sizes on 93303367 (`zt-sizes`, text bytes and file bytes; `rsa` is not one file, measured with its step):

  | Program | arm64 text | arm64 file | x86-64 text | x86-64 file |
  |---|---|---|---|---|
  | hello | 74,888 | 150,552 | 162,339 | 216,232 |
  | aead | 148,764 | 240,008 | 300,071 | 371,376 |
  | encode | 94,944 | 153,784 | 201,135 | 285,000 |
  | hash | 173,552 | 235,504 | 353,200 | 431,496 |
  | hmac | 161,632 | 232,832 | 330,864 | 428,824 |
  | https | 1,050,948 | 1,581,032 | 2,118,448 | 2,629,160 |
  | http | 235,756 | 306,744 | 468,333 | 569,032 |
  | copy | 105,220 | 156,528 | 215,919 | 287,728 |
  | scoped_reads | 85,588 | 152,088 | 181,293 | 217,752 |
  | child_lines | 129,328 | 161,304 | 276,316 | 358,040 |

  Goal-4 set, arm64 text: nbody 84,708, binary_trees 83,788, fannkuch 95,512, spectral_norm 97,816, word_freq
  111,416, interp 88,248, tokenize 101,008, sort_structs 107,040, grid 86,864, json 143,444, json_std 170,592, ledger
  134,652, report 139,184, pipeline 101,724, group_by 109,396, stats 101,588, calls 83,688, bytecode 88,308, parser
  90,404. Each step compares against a build by the base compiler, so these are for scale.
- AES-GCM bulk on 93303367 (`bench/perf/aead/run.sh`, macOS, `ZONTAN_CPUS=1`), Zontan / Go: 1 KiB seal 354 / 720 ns,
  open 264 / 363 ns; 64 KiB seal 10,598 / 17,001 ns, open 16,890 / 15,316 ns; 16 MiB seal 2.16 / 3.80 ms, open 2.34 /
  3.71 ms. One run with a load average of 15 to 18 from other processes, so step 5 measures base and new interleaved
  rather than against these.
- `compiler/` calls none of `sys_connect`, `sys_bind`, `sys_setsockopt`, `sys_landlock_create_ruleset` and
  `sys_seccomp_filter` (only test strings name them), and imports no std module that does: no seed refresh for step 3.
- The engine's page count is current at every host call: the bss word at +8 is written only by the start
  (`wasm_native.zt` ~1925, the module's initial pages) and by `emit_grow` after its `mprotect` succeeded;
  `wasm_spawn_test` clones with `SIGCHLD` only (a fork, its own memory).
- Every `ascii_char` caller passes 0..127: `chars_list` tests `b < 128`; `ascii_key` is reached only for a first byte
  below 128 (`decode_key` sends 27 and 128 and above elsewhere) and maps 0 and 28..31 to 64..95, 1..26 to 97..122,
  the rest is 32..126; `escape_key` passes 32..126; `encode` in `std.unicode` is reached from `from_code_point`,
  which refuses negative codes; `calendar` passes `+` or `-`; `desktop` tests `first < 0x80` on a 16-bit unit;
  `tls_record` tests 32..126; the rest pass 0.
- Reach of the exec and spawn finding: a task's context is 1 GiB (`CONTEXT_SPAN`): the 1 MiB context block
  (`path_buf` and the buffers) at the bottom, the 64 KiB guard above it, the stack above that. An array of more pointers
  than the stack left below the stack pointer, divided by 8, starts in the guard (a fault); more than that plus 8,192
  starts in the task's own context block; more than about 2^27 leaves the task's span.
- `web_host.js` reads a text's length from the 32-bit word at address + 8 (`readStr`, `wordView`); the `web_read` test
  reads the same word.
- Commands std passes, for the allow-lists of step 3. `sys_fcntl`: `F_SETFD` 2 with `FD_CLOEXEC` (`runtime.zt` 3763,
  7304), `F_GETFL` 3, `F_SETFL` 4 (5880-5885), dup-above 1030 on Linux and 67 on macOS (6242). `sys_prctl`:
  `PR_SET_NO_NEW_PRIVS` 38 (7390). `sys_setsockopt` (level, name, value bytes): Linux (1, 20) and (1, 21) with a
  16-byte timeval, (1, 2) and (6, 1) with 4 bytes; macOS (65535, 4102) and (65535, 4101) with 16 bytes, (65535, 4),
  (65535, 4130), (65535, 4097) and (6, 1) with 4 bytes; `tls_record.zt` 1338 passes (6, 1). All but the timevals and
  the `F_GETFL`/`F_SETFL` flag words are constants at the call.
- Guest import types: the only module translated by the engine that declares `env` imports are the ones
  `wasm_rt.zt` `new_codegen` builds (all `i32` parameters but `sleep`'s `i64`; `clock` and `entropy` answer `i64`;
  the web imports all `i32`) and `wasm_engine_cases.zt` (`exit` (i32), the same type). `wasm_load.zt`
  `opcode_sample_module` declares `write` with `i64` parameters but is only loaded, never translated. So the type test
  of step 1 can take `wasm_rt.zt`'s declarations as the table (one list both sides read) and refuses no module built
  today.
- Routine conventions, for the second half (registers chosen so each routine fits its first call sites):
  `path_pointer_a` / `path_pointer_b` take the text in x15 and return the data pointer or -1 there, boxing into slot a
  or b; they clobber x9, x10. `span_pointer` takes text x1, at x2, count x3 and returns data + at or -1 in x1; it
  clobbers x9, x10 and keeps x0, x2-x5, so `sys_write` loads its arguments into x0-x3 (today x9-x12) and `sys_send`
  keeps its x0-x4 layout. `record_room` takes the buffer in x15 and the size in x14, returns the data pointer or -1 in
  x15, clobbers x9-x11 (`branch_unless_writable`); a size is unsigned, so poll tests its count range before it
  multiplies. `guest_span` (engine, `wasm_native.zt`) takes at x9 and count x10 and the trap message in x1/x2 (the
  primitive's name), clobbers x11, x12, traps through `emit_trap`.

As built, step 0, second half (2026-12-11): the routines and the test module, with no caller yet.

- `compiler/rt.zt`: `path_pointer_a`, `path_pointer_b`, `span_pointer` and `record_room` join `builder_routine_names`,
  so each is emitted only when a call site asks `kernel_label` for it; registers are the constants `PATH_REG` (x15),
  `SPAN_TEXT_REG`/`SPAN_AT_REG`/`SPAN_COUNT_REG` (x1-x3), `RECORD_REG` (x15) and `RECORD_SIZE_REG` (x14), and a
  refusal answers `REFUSED_POINTER` (-1), which a call site tests with one `tbnz` on bit 63 (a data pointer is a
  positive address). `path_pointer`: `box_inline` into its slot, length 0 refused, the byte at data + length - 1 must
  be 0; 9 instructions after the box, clobbers x9, x10. `span_pointer`: boxes into slot a; count <=u length, then
  at <=u length - count: the unsigned compares refuse a negative `at` or `count` too, so it needs no sign tests;
  clobbers x9, x10. `record_room`: `branch_unless_writable` (clobbers x10, x11 on a shared text), length >=u size,
  `forget_text_kind`, data pointer; clobbers x9-x11.
- `compiler/wasm_native.zt`: `emit_guest_span(asm, label, bss, trap)` beside `emit_copies`: size = the bss word at +8
  shifted left 16, count <=u size, at <=u size - count, else a branch to the engine's trap with the caller's message
  in x1/x2; clobbers x11, x12. Not yet called: step 1 adds its label to `EngineLabels` with its first host function.
- `tests/builders/std/builders_arguments.zt` (golden job `builders_arguments_std`, native targets only): one test,
  a NUL-ended path reaching `sys_access`; each later step adds its bad-argument cases.
- Verify: `zt-byte-identity` with the golden programs against 93303367, 1,484 of 1,509 builds byte-identical on
  macos-arm64, linux-arm64 and linux-x86-64; the other 25 fail to build on both sides (libraries, test-only files,
  desktop programs on Linux), their logs differing only in the checkout path. Ubuntu x86-64: golden 821 and
  `--no-opt` 821 passed, wasm golden 484, fuzz seeds 1-5 no mismatch. Docker arm64: golden 1,157 and `--no-opt`
  1,157, wasm golden 484, fuzz seeds 1-5 no mismatch. macOS: golden 1,167, `--no-opt` 1,157, wasm 484,
  `desktop_real` passed. No size or speed row changes: no program reaches the new routines.

As built, step 1 (2026-12-11): group F, the engine host functions and the process, open and argument builders.

- Typed guest: the loader validates operand types, so a guest i32 reaches a host function zero-extended; 64-bit guest
  values arrive only from memory words. A span sum `at + count` therefore cannot wrap, and a huge count is refused by
  the first test.
- Plan correction, row "F open, args": `arg_text` covers argv[0..], the NULL slot and envp up to its NULL (the slot
  index is checked against argc, then the walk stops at the NULL); `getenv` and `startup_environment` walk envp
  through it, once per call (O(n^2) over all entries, not measurable on the `run` rows). `open_path` refuses a path of
  `PATH_BUFFER` bytes or more with EINVAL. Exec and spawn take the heap pointer array and test the blob; the two
  `tbnz` tests on a negative count and argc were deleted from rt.zt and codegen.zt because the unsigned HI compare
  after them already refuses negatives (equivalent mutants).
- Engine: host span tests and import type checks; new case `host_trace_far` (trace at 2 pages, words 1: exit 134 and
  "wasm_trace reaches outside the guest memory"). `wasm_sys_write` is left to step 3 with group B.
- Tests: `builders_arguments` grows to 8 (spawn refused at a bad argc, `sys_exec("", blob(["a","b"]), 2)` fails
  after it builds the pointer block and is not -22); 11 engine host cases (`tools/mutants/engine_cases.sh`).
- Mutation: `tools/mutants/memsafe_step1.jsonl`, 20 of 23 killed. Expected survivors: `span_sum_form` (cannot wrap, see
  above), `copy_in_length_dropped` (the count of `wasm_put` is always the host's own), `put_byte_span_dropped`
  (guest-reachable only on macOS through `env_getdents`; Linux uses `wasm_put`, so one shared expected stderr cannot
  pin both). By reasoning also a survivor, not in the spec: the `wasm_call` length test (`call_export` pads to 7).
- Verify: the rt fingerprint goldens ("routines keep their fingerprint", "abort keeps its fingerprint") were updated
  for the new `arg_text` and `open_path` code (+22 words). Docker arm64: golden 1,168, `--no-opt` 1,168, wasm 484, fuzz
  seeds 1-5 no mismatch. macOS: golden 1,178, `--no-opt` 1,168, wasm 484, `desktop_real` passed. Ubuntu x86-64: wasm
  484, `--no-opt` 821, fuzz 1-5 no mismatch; golden 820 of 821, `signals_storm` exited 139 once; 0 of 1,100 runs
  failed on that program (300 serial, 800 at 18 parallel) with the base or the new compiler, so it is the known
  `signals_storm` flake of the x86-64 note, not this step.
- Size: `zt-sizes` against 93303367 on linux-arm64, 30 programs: text geomean 1.0008x (hello 74,888 -> 74,976 B), file
  size unchanged. Speed: macOS native, best of 7, new/old `child_lines first 300` 1.016x, `child_lines lines 2000000`
  1.009x, `run_loop` 1.006x, `spawn_heap` 1.028x (5 ms runs, noise); not run under Docker.

As built, step 2 (2026-12-11): group A, the path arguments.

- `compiler/codegen.zt`: every path argument of the 15 primitives goes through `path_argument` (routine
  `path_pointer_a`) or `second_path_argument` (`path_pointer_b`): move to x15, `bl`, `tbnz` on bit 63, move back, 4
  instructions per argument against 12 to 14 for `data_pointer`; a refusal jumps to `answer_refused` (-22, 2
  instructions per call), placed before `fd_enter`, so a refused `sys_openat` or `sys_openat2` takes no descriptor
  slot. Slot b holds the path wherever slot a already holds another argument of the call (`sys_stat_at`'s buffer,
  `sys_openat2`'s how record, `sys_sandbox_init`'s error slot) and the second path of `sys_renameat` and
  `sys_symlinkat`. `sys_readlinkat` refuses through its `room_to_fill` label.
- Plan correction, row "A paths": `wasm_host` needs no change. A guest built by Zontan passes the NUL already: the
  runtime calls `sys_access(c_path(path), ...)` and the wasm form passes the whole text (`text_span`), NUL included,
  to `env.access`. The host's `c_path`, tried first, was an equivalent mutant (`tests/native/fs_env.zt` through the
  engine passed with and without it) and was removed; a hand-written guest that passes no NUL gets -22.
- Tests: `builders_arguments` grows to 13: every path primitive refuses "", an inline and a heap text without a final
  NUL, and a NUL one byte before the end; texts whose last byte is the NUL reach the system call (inline, heap, and
  an interior NUL, which stays the runtime's `has_nul` rule); `sys_openat2` (Linux) and `sys_sandbox_init` (macOS,
  error slot left zero) refuse; two inline paths of one call keep their own boxes (`symlinkat`, `renameat` in the
  working directory). `builders` and `builders_syscalls` now unlink their scratch file with a NUL-ended path (they
  passed none, so the cleanup now refused). The base compiler fails 6 of the 13.
- Mutation: `tools/mutants/memsafe_step2.jsonl`, 8 of 8 killed (empty path accepted, NUL read one before and one
  past, NUL test dropped, refusal ignored at the call site, both paths in slot a, refusal answering 0, the sandbox
  profile through `data_pointer`).
- Size: `zt-sizes` against 93303367 on linux-arm64, 30 programs: text +140 B on each (hello 74,888 -> 75,028; step 1
  was 74,976, so +52 B for this step: the routine is emitted once and most programs have few path sites), text geomean
  1.0013x, file geomean 1.0002x.
- Verify: Ubuntu x86-64 (with the host `c_path` still in, an equivalent change, see above): golden 821, `--no-opt`
  821, wasm 484, fuzz seeds 1-5 no mismatch.
- Speed: `zt-ab-batch` (Docker arm64, `ZONTAN_CPUS=1`) goal-4 set against 93303367: 0.975x to 1.013x, peaks equal; a
  first run showed nbody 1.027x and json 1.022x, the rerun with 15 runs 0.999x and 1.000x (noise: neither reaches a
  path primitive in its loop).
- Speed, programs that take paths: copy 0.982x and scoped_reads 0.960x against 93303367 (Docker arm64,
  `ZONTAN_CPUS=1`, best of 15, `zt_ab_args`).
- Verify: `--mac` ok (bootstrap, golden, `--no-opt`, wasm, desktop_real 193 s, all PASS).

As built, step 3 (2026-12-11): group B, the buffers the kernel reads.

- `compiler/codegen.zt`: `sys_write`, `sys_send` and `sys_send_bytes` go through `span_argument` (routine
  `span_pointer`, `tbnz` on bit 63, refusal -22 through `answer_refused`). connect, bind, setsockopt and
  landlock_create_ruleset take their length from the text (`sized_text_argument`); the 13 call sites in `lib/` drop the
  argument. `seccomp_filter` passes `byte_len / 8`: a length that is not a multiple of 8 is refused (`tst`), and so is
  a count of 65,536 entries or more, by `cmp_imm_lsl12(1, 16)` and `b.hs`. Fixed records go through `record_argument`
  (length >=u size, no writability test): futimens and utimensat 32 bytes, openat2 24, landlock_add_rule 12 (path rule)
  and 16 (port rule), any other rule kind refused.
- Allow-lists, inline at each call site, 6 to 26 instructions: `fcntl_command_test` (`F_SETFD` to `F_SETFL` by one
  range compare, plus dup-above: 1030 Linux, 67 macOS), `sys_prctl` option 38 only, `socket_option_test` (socket
  level 1 Linux / 65535 macOS with the names [20, 21, 2] / [4102, 4101, 4, 4130, 4097], else (6, 1), else -22).
  `compare_with` loads a constant of 4,096 or more into x9 before the compare.
- Plan corrections: the wasm form of `sys_write` answers -22 without the host call, as the native form does (the
  plan row said trap): count <=u length, then at <=u length - count. The value size of setsockopt is not tested: the
  primitive passes `byte_len` and the kernel checks optlen against the option, so memory needs only the (level, name)
  pair. The value argument of `sys_fcntl` is not tested either: it is a number for all four commands. Native-audit's
  "no memory" entry for `sys_fcntl` is corrected at step 7.
- Found by the x86-64 translator: the first form of the seccomp bound, `cmp_imm(1, 65535)`, overflowed the 12-bit
  immediate and emitted the unallocated word 0xF3FFFC3F. arm64 on macOS never runs `seccomp_filter`; the translator
  refused the word ("unsupported arm64 word 4093639743"), so every `--sandbox` build failed on Ubuntu (55 golden
  failures). `cmp_imm` still has no range assert; one there would catch this class at build time (not done).
- Tests: `builders_arguments` grows to 24: `sys_send_bytes` spans, fcntl commands, prctl options, setsockopt pairs,
  bind with 15 and 16 bytes and setsockopt with 3 and 4 bytes reaching the kernel's own EINVAL, seccomp with a valid
  one-entry allow-all filter (9 and 15 bytes refused, 65,537 entries refused, 8 bytes accepted). The send cases pass
  `MSG_NOSIGNAL` (16,384) on Linux: an unconnected stream socket raised SIGPIPE in the test process. `builders` +1
  (`sys_write` spans on fd 1), run native and through the wasm engine.
- Mutation: `tools/mutants/memsafe_step3.jsonl`, 43 mutants. macOS 29 killed, Linux x86-64 40 killed; the union kills
  42. The survivor, `seccomp_bound_one_past`, is equivalent: 65,536 entries reach the kernel as a 16-bit length of 0,
  which it refuses with the same -22 and reads nothing. Linux-only code (Landlock rules, seccomp, prctl,
  `span_count_signed`) dies only on Linux; `setsockopt_darwin_name_changed` and
  `compare_with_wide_constant_as_immediate` die only on macOS (Linux passes no constant of 4,096 or more).
- Size: `zt-sizes` against 93303367, linux-arm64, 30 programs: text geomean 1.0017x (hello 74,888 -> 75,072 B), file
  1.0005x. Net and file rows: linux-arm64 text geomean 1.0013x (http 1.0015, http_server 1.0018, http_unix 1.0021,
  https 1.0002, download 1.0002, copy 1.0004, scoped_reads 1.0028), linux-x86-64 1.0015x (largest scoped_reads 1.0032).
- Speed: Docker arm64, best of 7, against 93303367, 11 I/O cases (http, http_server, http_unix, download sized and
  chunked, https get, download and upload, file_write, udp_send, copy): geomean 0.998x, peaks equal. Two cases over
  1.02x re-run: copy 1.004x (best of 15); https_upload 1.061x and 1.101x at 100 MB (a 23 ms run, the TLS handshake
  and startup dominate), 0.998x at 1 GB best of 15 (206.2 against 206.7 ms): noise, a send adds a few instructions
  per 64 KiB write.
- Verify: Ubuntu x86-64 on the final tree: golden 821, `--no-opt` 821, wasm 484, fuzz seeds 1-5 no mismatch (the
  stage2 of the same compiler/ and lib/ kept its fixed point). `--mac` ok (bootstrap, golden 1,178, `--no-opt` 1,168,
  wasm 484, desktop_real 189 s).

As built, step 4 (2026-12-11): group C, the records the kernel writes.

- `compiler/codegen.zt`: `written_record_argument(fg, reg, size, refused)` sets x14 and calls `record_room_argument`
  (mov x15, `bl record_room`, `tbnz` bit 63, mov back; clobbers x9-x11, x14, x15). Sites: pipe (8 bytes, before
  `fd_enter` in `owned_pipe_code`), wait4 (4), `stat_at_arguments` (256, refusal goes to beneath's `unfit`), seatbelt
  (fcntl_path 1,024 and the sandbox_init slot 8, one `refused` for both), accept and getsockname through
  `address_slot` (record on x2, then the length word is length - 8 as before; both answer -22 when refused), poll
  through `poll_entries_argument`. `task_syscall_code` has one `refused` label and `answer_refused` for every name
  but `sys_kill`.
- Plan correction: poll's count bound is `count >>u 60 == 0` then `length >=u 8 * count`, equal to the plan's
  `0 <= count <= length >> 3`; count 0 passes a null pointer with no room test, other counts take `record_room` on
  `count << 3` bytes. The test runs before `idle_poll`.
- Tests: `builders_arguments` 24 -> 32 (macOS 32/32, Ubuntu x86-64 32/32). The step 3 compiler fails all 7 new
  primitive tests. sandbox_init needed a "short slot left unwritten" check: libsandbox answers -22 on a bad profile
  and prints "sandbox initialization failed: syntax error" on stderr, harmless. macOS poll counts one fd listed twice
  as 1 and gives POLLNVAL for /dev/null, so the test polls the write ends of two pipes.
- Mutation: `tools/mutants/memsafe_step4.jsonl`, 19 mutants. macOS 19 killed, Linux x86-64 16 (the survivors
  `sandbox_slot_size_short`, `fcntl_path_size_short`, `seatbelt_untested` are macOS-only code); the union kills 19.
  Dropped as equivalent: count 0 keeping the boxed address (nfds 0, the kernel reads nothing).
- Size: `zt-sizes` against 93303367, linux-arm64, 30 programs: text geomean 1.0024x (hello 74,888 -> 75,148 B, a
  constant 260 B), file 1.0007x. linux-x86-64 net and file rows: text geomean 1.0025x (largest child_lines 1.0049),
  file 1.0003x.
- Speed: Docker arm64, best of 7, against 93303367, http, http_server, http_unix, child_lines, child_owned,
  child_first: peaks equal. Outliers re-run: http_unix 1.307x at 7 runs, 0.729x at 15; http_server 1.096x, 1.124x,
  then 0.950x and 0.898x at 21 runs twice: noise, a record_room call adds a few instructions per accept or poll.
- Verify: Ubuntu x86-64: golden 821, `--no-opt` 821, wasm 484, fuzz seeds 1-5 no mismatch. `--mac` ok (bootstrap, golden
  1,178, `--no-opt` 1,168, wasm 484, desktop_real 185 s).

As built, step 5 (2026-12-12): group D, the kernels, with the appending forms (open point 1).

- `compiler/rt.zt`: one entry routine per kernel shape, emitted beside the builder routines (`kernel_entry_names`):
  `hex_encode_entry`, `hex_decode_entry`, `base64_encode_entry`, `base64_decode_entry`, `hash_blocks_entry`,
  `hash_final_entry`, `gcm_seal_entry`, `gcm_open_entry`, `gcm_seal_append_entry`, `gcm_open_append_entry`,
  `gcm_check_entry`. Each reads the kernel's own argument registers, answers in x9 (0 accepted, else refused) and
  clobbers x9 and x12-x15 only; the call site (`kernel_entry_check` in `codegen.zt`) is `bl` and `cbnz x9` to a
  static refusal "<kernel>: arguments outside their buffers" with the call site's trace, then the kernel as before.
  Shared pieces: `writable_holding` (writable, length >= size, text kind cleared), `heap_holding` (not inline,
  length >= size, for buffers the kernel only reads), `span_with_tag` (0 <= at <= length, then the 16-byte tag
  room when the side carries a tag, then len <= the rest, all unsigned, so a negative at or len is refused), and
  `gcm_key_size` (not inline, length 16 or 32). The hash entries take the state size (16, 20, 32, 64) in x14 and the
  block shift (6, 7 for sha512) in x15 from the call site; `_blocks` adds count >= 1, at <= length(data) before the
  shift and count <= (length - at) >> shift.
- GCM nonce: the entry tests length >= 12, not == 12, because `aes_gcm_open_framed` (`std/tls_cipher.zt` 1347) passes
  the whole sealed buffer as the nonce and the kernel reads its first 12 bytes. Every other caller passes 12.
- `equal_constant_time` answers false for unequal lengths without reading (lengths are public; every caller compares
  lengths first or passes two 16-byte tags). `sys_getrandom` goes through `span_room` (the writing form of
  `span_pointer`: writable, 0 <= at, count <= length, at <= length - count, text kind cleared) after count <= 256;
  a refusal answers -22.
- Appending forms (open point 1): `appended_room(object, size, at)` tests writable and size <= capacity - length
  (`capacity_from_header`, unsigned), loads the old length into `at`, raises the length by size and clears the text
  kind; `appended_text` also moves x0 to the old end. hex and base64 encode now append (base64 size by `udiv`:
  padded (n + 2) / 3 * 4, url (4n + 2) / 3). `gcm_kernel_seal_append` and `gcm_kernel_open_append` (`lib/native.zt`,
  7 arguments, no dst_at) run the same key, nonce and src tests as the offset form, then `appended_room` on dst with
  len + 16 (seal) or len (open), and pass the old length as dst_at to the same asm kernel (`gcm_written_kernel`). The
  length is raised before the kernel runs; open raises it also when the tag fails (the caller drops the buffer).
  std: `crypto` hex, base64, base64_url; `tls_cipher` and `tls_x25519` `hex_of`; `gcm_open`; `aes_gcm_seal_raw` and
  `aes_gcm_seal_framed` through `aes_gcm_sealed_after(prefix, ...)` (kernels: `str_with_room`, `append_text` of the
  prefix, append seal; reference path: `zeroed_str` and the offset form). `seal_in_place` and `seal_into` keep the
  offset form. `cse.zt` lists the two new writing builtins. `tests/tls/constant_time.zt` knows the append kernels as
  reviewed with a public result; the aead goldens change only in their function list.
- Tests: `tests/builders/std/builders_kernels.zt`, 10 tests (also run with `ZONTAN_CHECK_TEXT=1`): character counts
  and text kinds after kernel writes; the exact boundary each kernel accepts (last whole hash block, exact rooms of
  the appending forms behind what the text holds, a nonce longer than 12); getrandom; equal_constant_time.
  45 abort fixtures `tests/builders/kernel_*.zt` (inline arguments, short, static and negative cases, dst_at and len
  at 2^63 - 1, the append forms without room); `tools/mutants/kernel_cases.sh` runs them and skips the hash and GCM
  ones on Linux x86-64, where those kernels abort.
- Mutation: `tools/mutants/memsafe_step5.jsonl`. The first spec (40 mutants, before the appending forms): macOS 40
  killed; Ubuntu x86-64 19 killed, the 21 survivors all hash or GCM (their tests do not run there); the union kills
  40. The final spec (50 mutants, 11 for the appending forms): macOS 50 killed. Dropped as unreachable or equivalent:
  the base64 url flag bound (url 2 cannot be written in Zontan), base64_decode end compared signed (the shift makes the
  size huge, still refused), hash count compared signed (both sides non-negative), span_room count compared signed
  (getrandom's 256 bound refuses first), `appended_room` compared signed (capacity - length is never negative, and
  size is 2 * len, the base64 size or a len that `span_with_tag` bounded by the source length).
- Speed, AES-GCM (`bench/perf/aead`, macOS, `ZONTAN_CPUS=1`, 10 interleaved rounds, best, against 93303367): the entry
  tests alone cost nothing measurable (new/base 1 KiB seal 1.007, open 1.013; 64 KiB 1.005, 1.000; 16 MiB 0.995,
  0.996). With the appending forms: 1 KiB seal 0.987, open 0.940; 64 KiB 0.945, 0.933; 16 MiB 0.941, 0.937, so part
  2's 1.05-1.13x gap is closed. Against Go 1.26 on the same runs Zontan is 0.83-0.89x (1 KiB 298 / 361 ns seal,
  141 / 174 ns open; 64 KiB 7,079 / 8,432, 6,656 / 7,762 ns; 16 MiB 1.82 / 2.15, 1.70 / 1.90 ms). A new seal opens
  with the base build and with Go.
- Speed, encode (256 MB, `ZONTAN_CPUS=1`): Docker arm64, 12 interleaved rounds, best: hex 106 -> 96 ms (0.91x),
  base64 93 -> 88 ms (0.95x), from_hex and from_base64 equal. macOS, 15 rounds: hex 79 -> 72 ms, base64 77 -> 69 ms,
  but from_hex 95 -> 102 and from_base64 85 -> 90 ms in the same process. Decoding a file-read text is equal (from_hex
  93-97 ms, from_base64 83-85 ms on both builds), so the macOS decode rows depend on the memory the encode left: a
  `str_with_room` text is first touched by the kernel, a `zeroed_str` one by the clearing pass. Both stay inside the
  goals bar (1.2x Go).
- Speed, other rows (best of 7, Docker arm64, against 93303367): md5, sha1, sha256, sha512 of 256 MB, with reading,
  and of 64 bytes 1.000-1.012x; hmac_sha256 of 256 MB 1.000x, of 64 bytes 0.996x. RSA verify (`std.tls_rsa` bench,
  macOS, best of 5): 2048 PKCS#1 15 us, PSS 16 us, 4096 57 us on both. https on macOS (host mode, two rounds of 5,
  best): `get` wall 1.004x, CPU 1.001x; 1 GiB download wall 1.021x, CPU 0.950x; upload 0.987x; TLS 1.2 download
  0.993x, CPU 0.966x; upload 1.002x; peaks +16 KB (one more page of code).
- Size: `zt-sizes` against 93303367, linux-arm64, 30 programs: text geomean 1.0033x (hello 74,888 -> 75,168 B), file
  1.0012x; the kernel users grow most: encode 1.0115x, aead 1.0073x, hmac 1.0063x, hash 1.0059x text.
- Verify: Docker arm64: golden 1,214, `--no-opt` 1,214, wasm 484, fuzz seeds 1-5 no mismatch. `--mac` ok
  (bootstrap, golden 1,224, `--no-opt` 1,214, wasm 484, desktop_real 192 s). Ubuntu x86-64 not run: the host was
  unreachable on 2026-12-12; the hex, base64 and getrandom paths run there at the next verify (before the part 4
  merge), and the hash and GCM kernels abort on x86-64 as before.

As built, step 6 (2026-12-12): group E, `ascii_char`.

- `compiler/codegen.zt` `refuse_outside_ascii`: unless `index_checks_below(fg.checks, value, ASCII_HI + 1)` proves the
  byte in 0..127, `note_branch("codegen", "ascii_char", [value])`, a static refusal "ascii_char outside 0..127", and
  `cmp_imm(x9, 127)` + `b.hi` (unsigned, so negatives refuse). The stub is four instructions, the size of a part 3
  refusal pad, so no shared tail was added. `compiler/wasm_codegen.zt` has the same proof, then `value > 127`
  (`I64_GT_U`) and the begin_if/abort form of `slot_abort`, before the table read.
- `compiler/bounds.zt` `index_checks_below(checks, value, limit)`: true when the range is inside 0..limit-1, or the
  range is >= 0 and the block's learned facts hold value < c for a constant c <= limit. Ranges alone are not enough:
  ranges are not refined by branches, so `runtime.chars_list` (`if b < 128 { ascii_char(b) }`, present in every
  binary) kept its test and no binary stayed byte-identical (0 of 1,509). With the learned fact, hello is identical.
- No pass treats `ascii_char` as pure or hoistable. `char_views` (`classify_ascii_bytes`) rewrites the character
  classifiers to take the byte and drops an `ascii_char` left unused, so an out-of-range byte reaching only those
  classifiers answers false instead of aborting; no memory is touched (review of 2026-12-12).
- Tests: tests/builders fixtures `ascii_char_128`, `_negative`, `_large`, `_byte_below_129`, `_below_128_negative`,
  `_list_below_128_negative`, `_list_masked_below_129_byte_128`, each exit 1 with "ascii_char outside 0..127" and the
  called-from line, the same on native and wasm; std.builders 28/28, also through the wasm compiler.
- Mutation (`tools/mutants/memsafe_step6.jsonl`, 14 mutants, macOS): 12 killed on the first run; `below_low_dropped`
  and `below_fact_limit_loose` survived because the fixtures folded to constants or had a byte range already inside
  0..128. The two `_list_` fixtures take the byte from a list (range unknown, and `band(x, 255)` for range 0..255 with
  a `< 129` fact); both mutants were then built by hand and killed by them. The full spec was not re-run.
- Byte identity (`zt-byte-identity`, golden set) against step 5: 1,423 of 1,509 identical. The 86 that differ (29
  programs x 3 targets) keep a test in user or std code the analysis cannot place (byte decoding in tokenize, json,
  regex, calendar, s38-keys). linux-arm64 size +48 B most programs (0.02-0.04%), +96 B regex, time_format, s13
  (<= 0.06%), s38-keys +240 B (0.106%), web_gate +192 B (0.0105%).
- A/B, Docker arm64, one core, 15 runs, 19 benches against step 5: geomean 0.998x, word_freq 0.969x, tokenize 0.999x,
  json 1.009x, report 1.019x (noise: identical-binary rows sort_structs 1.013x, ledger 1.012x), peaks equal.
- Verify: Docker arm64 ok (fuzz seeds 1-5, 0 mismatched), `--mac` ok (desktop_real 192 s), Ubuntu x86-64 ok (fuzz 1-5,
  0 mismatched; it ran before the two `_list_` fixtures were added). This covers steps 5 and 6 and the `--branches`
  golden jobs: no expected file changed.
- For stage 4: the drop comes from `index_checks_below` (ranges plus learned facts), which `decide_checks` must
  annotate (safe-ir-rules row decided 2026-12-11).

As built, step 7 (2026-12-12): the native audit re-issued, docs only.

- `docs/notes/native-audit.md` §2: groups A, B, C, F and now D and E are "checked", each row naming its routine
  (rt.zt, codegen.zt, wasm_native.zt, wasm_codegen.zt) and its fixture or test module; new rows for `arg_text`,
  `sys_open`'s copy and the fcntl, prctl and setsockopt allow-lists; corrected rows: `sys_fcntl`, `new_list` and
  `reserved_texts` (abort on n < 0), `sys_terminal` and `sys_fstat` (`zeroed_str`); the `object_*` row deleted.
- Verdict files: `std-tls-crypto.md` re-issued for `gcm_kernel_seal`, `_open`, `_check` and the two `_append` forms
  (`gcm_open` is the only caller of `gcm_kernel_open_append` in lib/std); the notice of parts 1 to 4 added to the
  other five verdict files; no deleted name remains in them as a live contract.
- §7 mutation table: steps 0 to 6 (step 1 20 of 23, step 2 8 of 8, step 3 42 of 43 over both systems, step 4 19 of
  19, step 5 50 of 50 on macOS, step 6 12 of 14 first run, the other 2 killed by hand-built runs).


### 5.2 A guard-page heap for the test suites

`zontan build --guard-heap`, test-only like `--rc-check`. Each object of 16 bytes or more is placed so that it ends
at a page boundary followed by a `PROT_NONE` page, and a freed object's pages are protected and never reused. An
overflow of one byte past an object, and any use after free, becomes a fault at the instruction that did it, on any
hardware, in every part of the trusted base including assembly. It is what MTE does with probability 14/15, done
with probability 1 for the runs that matter: golden, the fuzzer (a fourth run beside `run`, `--no-opt` and
`--parallel-always`), the std suites and the vector suites. It would have made c9e94db fail on Linux and F3 fail at
the first racing free.

Cost: test runs only. A page per object limits it to programs with modest heaps; the stage sets a cap above which a
suite falls back to the normal heap and says so. Reads before an object's start are not caught (objects are
end-aligned); a second pass with start-aligned objects is the lever if a bug of that shape appears.

#### 5.2.1 As built (stage 2)

`build`, `run` and `test` accept `--guard-heap` (not in the usage line, like `--parallel-always`); with
`--target wasm` it is a usage error. The flag reaches the assembler as `Asm.guard_heap`, and `rt.alloc_class` then
calls `guard_alloc` instead of the paged allocator:

- **Small classes** (below `LARGE_CLASS`) are carved from 64 MB regions made by `map_region`, so the owner word and
  the region list stay as they are and `load_owner`, `adopt_regions` and `discard_record` work unchanged. Each object
  takes its class size rounded up to a 64 KB block (valid for 4K, 16K and 64K kernel pages), sits at the block's end,
  and the next 64 KB is mapped `PROT_NONE` with `mmap(MAP_FIXED)`.
- **Large classes** get their own mapping: a 64 KB prefix block (owner word, large-list links), the object, a
  `PROT_NONE` block.
- **Free** maps the object's blocks `PROT_NONE` and never reuses them, so freed memory goes back to the kernel. On
  Linux a freed block merges with the `PROT_NONE` blocks beside it into one mapping; macOS keeps one VM entry per
  block (4,000 objects allocated and freed hold 8,002 entries, counted with `mach_vm_region`).
  `remap_unique_large` takes its copy path; `HEAP_FRESH` is never set, so clones copy every word (slower, same
  results).
- **Cap**: two process-wide bss counters (`ldaxr`/`stlxr`, shared by threads): 30,000 guarded objects and 1,000,000
  guarded allocations. Alloc adds one to each; above either cap it prints `guard heap full: over 30,000 guarded
  objects, 1,000,000 guarded allocations or a refused mapping; run without --guard-heap` and exits 1. Free subtracts
  one from the object count only where the kernel merges freed mappings (Linux), so on macOS the object count is every
  allocation the process made. Linux stays under `vm.max_map_count` 65,530 at two mappings per live object (29,000
  live strings pass, 31,000 stop at the cap, on arm64 and x86-64; 100,000 strings made and dropped pass). macOS is
  bounded at about 60,000 VM entries and 30,000 live pages of 16 KB. A refused `mmap` takes the same exit. Golden and
  the fuzzer detect the text and keep the normal-heap result; a `zontan test` suite counts as a fallback only when
  every failed test printed the line (each test runs in its own process, so the others still ran guarded).
- Why the allocation cap: a freed block is never reused (128 KB of address space per object) and Linux keeps the page
  tables of ranges remapped `PROT_NONE`, about 256 B per allocation at 4 KB pages. `std.tls_x509` with golden's
  vectors made about 30M allocations, reached VmPTE 7.4 GB (RSS 300 MB, 205k maps) and the kernel OOM killer ended
  two tests with signal 9 after about 270 s. With the cap the same suite takes 14 s, peak VmPTE 251 MB, 24 passed and
  3 stop at the cap. Churn fixtures (`guard-heap/capfx`): 300k allocations pass, 2M stop, on Linux arm64 and x86-64;
  a capped run takes 2.2 s and 7.7 MB.
- Why a cap of its own: the first golden run with guard reruns (the macOS and Docker verifies at once) ended in a
  WindowServer watchdog timeout and a forced reboot. The spin report shows a 1.2 GB guarded test process and swap
  files being created. macOS itself handled 500,000 entries (250,000 guarded allocations, each freed) at a flat
  5 us per allocation and a fast exit, so the likely cause is memory, one 16 KB page per live object in the compiler
  suites times the parallel jobs, more than the entry count; inferred, not reproduced.
- With the flag off the code is unchanged: the full-heap handler's labels and strings exist only in guard mode.
  56 programs (the perf benches, tests/parallel, the two `find_past_end` cases) build byte-identical to the
  compiler before this stage on macOS arm64, Linux arm64 and Linux x86-64, so normal builds cost nothing (A/B 1.00x
  without timing) and the rt fingerprints stay as they were.

The catch is per class, not per byte: an object ends where its class ends, and code may use the whole class
capacity, so a read that stays inside the rounding of its class (strings round to 8 bytes) is not seen.

Wiring:

- tests/golden.sh: every native case (`case_in`: benches, ir, native, net, parallel) that passed runs again with
  `run --guard-heap` against the same expected files; every `zontan test` job except the compiler suites (std
  suites with their vectors, task suites) runs again with `test --guard-heap` and must pass. The compiler suites
  too: of 32 suites 29 pass guarded in under 6 s each, and 3 (`check`, `wasm_engine_cases`, `zontan`; 4 tests) stop at
  the cap and keep their normal result. The noopt pass sets `GOLDEN_GUARD_HEAP=0`, since it runs the same optimized
  `zontan test` builds as the native pass. Not covered: the capability `.cmd`
  cases, the TLS interop run and the wasm targets.
- tools/fuzz.sh: a `guard` side beside `opt`, `plain` and `always`, compared with `plain`; a full guard heap drops
  the side and the seed's summary counts it.

Bars, Linux arm64 (Docker, `python:3.12-alpine`), each fix reverted in a scratch copy of the tree, each fixture built
with and without the flag:

| Reverted fix | Fixture | Normal heap | `--guard-heap` |
|---|---|---|---|
| c9e94db: `scan_byte` HI/HS, its later clamp removed | tests/native/find_past_end, bytes_find_past_end | SIGSEGV | SIGSEGV |
| F2: `entry_name` slices to -1, `raw_byte_slice` clamp removed | probes/env_noeq via `execve` with envp `FOO` | SIGSEGV | SIGSEGV |
| F3: `share_object(policy)` removed | tests/capabilities/policy_tasks, 3 runs | SIGSEGV 3/3 | SIGSEGV 3/3 |
| F5: `valid_text` removed, clamps kept | tests/capabilities/invalid_utf8 | wrong text, exit 0 | wrong text, exit 0 |
| F5 with the scan and slice clamps also removed | same | child SIGSEGV | child SIGSEGV |
| Mutant: `scan_byte` word loop runs while `i <= end` (one word past) | `overread.zt`: `contains("q")` on slices of 1 to 399 bytes | silent, right output | SIGSEGV 3/3 |

Every reverted hole fails under the flag, and every one already failed without it: the reverts leave unbounded
reads (an end of -1 read as unsigned, a length of -1) that leave the mapping either way; c9e94db's own message records
that the fixtures segfaulted on Linux. The F5 revert with the clamps kept reads nothing out of bounds: the clamps
added after F5 keep the decoders inside the text, and what is left is wrong text, which no heap layout can catch.
The mutant row is the case the heap exists for: an off-by-one-word read that the normal heap serves from the next
object in silence. It also faults on macOS arm64 (SIGBUS 138) and Linux x86-64 (SIGSEGV), where the unmodified
fixtures print the expected output under the flag.

Suites, Docker verify at 7c1f1d1 (Linux arm64): verify ok; bootstrap 33 s; native golden 694/0; noopt golden 694/0;
wasm golden 332/0; phase golden 158 s (stage 1 baseline 143 s); fuzz 5x200 0 mismatched; Docker full at 325f6ca: verify ok; native golden 694/0; noopt golden 694/0; wasm golden 332/0; phase golden 177 s; fuzz 5x200 0 mismatched; checks 503 s; bootstrap skipped (compiler unchanged). Docker `--quick` at 1a875bf: verify ok; native golden 694/0, 82 s; fuzz seed 1 100 compared, 0 mismatched; bootstrap skipped (compiler unchanged). macOS verify (arm64, ZT_JOBS=3): verify ok; native golden 693/0; noopt golden 693/0; wasm golden 332/0; phase golden 194 s; checks 208 s.

### 5.3 A checker of the final IR: shape, variants, bounds

A new module `compiler/safe_ir.zt` runs after the last pass, on the program and on the runtime program
(`prepare_runtime`), in every build including `--no-opt` and both wasm paths. It imports `ir` and `types` only, never
`bounds`, `rc` or `unique`, and it is written in its own session from the rules below (the clean-room rule of
sources.md applied inside the compiler).

It decides that a final IR is safe. The rules, per obligation:

- **V1 shape.** Every operand has the type its operation needs, every edge passes its target's parameter types,
  every `OField` and `OMake` index is inside its ADT, every call matches its callee. A pass that builds ill-typed IR
  is caught here, and so is a frontend that accepted an ill-typed program, since the IR it leads to must still type.
- **V2 variants.** `OVariantField { variant }` is dominated by a test of that value's tag for that variant, or the
  ADT has one variant.
- **V3 bounds.** Each access carries `checked` or a witness. A witness is the fact the analysis used, in a form that
  is checked locally:
  - `same(access)`: an earlier access of the same list root and the same index value dominates this one;
  - `literal(n)`: a constant index below a literal or constant list's length;
  - `below(chain)`: `index >= 0` and a chain `index <= ... < len(root)` whose links are each a dominating branch
    edge, a `min`, an offset by a constant with its no-overflow range, or a step `i + c`;
  - `ranges`: the claimed interval of each value used in the chain. The checker does not run the fixpoint; it tests
    that the claimed intervals are inductive (each instruction's interval follows from its operands', each block
    parameter's interval contains every incoming argument's). No widening, no landmarks.
  - `known_length(n)`: the callee-side fact that a parameter's list has length n, checked at every call site.
- **V4 fills.** A list from `unfilled_list(n)` has its slots written by `push_at` at indexes whose witness is a
  V3 chain below n, and is not passed, returned, stored or read at a slot before the loop that fills it ends on its
  count; `reserved_texts` and counted pushes test `at < capacity` by the same chain.
- **V7 arithmetic.** An `OArith` marked unchecked has claimed intervals that exclude overflow. V3's chains rest on
  this, which is why it is in the memory checker and not left as a question of results.

A throwaway version with three rules (`same`, `literal`, and "a dominating `i < len(xs)` with `i` a counter that
starts at a non-negative constant and only grows"), run over the same IR as §1's table, re-derives 2,085 of the
3,082 removed checks of the self-build (68%) and 589 of the 1,147 of the benches (51%) with no witness at all. The
rest are offsets (`i - 1`), `min` limits from the safe-limit split, lengths known across calls and lists reached
through `take`. That is why the checker verifies witnesses instead of re-deriving alone: re-derivation would keep
about a third to a half of today's removed checks.

What changes in the compiler to make this possible:

- A last pass, `decide_checks`, runs today's analyses and writes the annotation: `checked` or a witness on each
  access and arithmetic operation. The IR types gain that field.
- The code generator emits a check unless the annotation says proven. It no longer imports `bounds`. This step is a
  pure refactor: binaries stay byte-identical, which is its bar.
- A witness the checker rejects is replaced by `checked` in user builds. In `ZONTAN_SAFE_IR=strict` (set by verify,
  golden, the fuzzer and the benches) a rejection fails the run and prints the function, the access and the link
  that did not hold.

Tests: negative fixtures (one hand-built unsafe IR per rule, each must be rejected); mutation adequacy both ways, as
in port-limits §5: seeded mutants of `bounds.zt` and of the six emitting passes must be rejected by the checker or
caught by golden, and mutants of the checker must be caught by its fixtures. The interval rules are written over a
width parameter and verified exhaustively at 5 bits against brute-force enumeration (every operation, every pair of
intervals), which is the cheap stand-in for a proof of the part where interval analyses usually go wrong.

Bars: zero rejections in strict mode on the self-build, golden, the benches and 1,000 fuzz programs; self-build time
<= 1.10x; binaries identical to the stage before (the checker changes no code); mutation: no surviving mutant that
removes a needed check.

#### 5.3.1 Stage 4: plan (2026-12-11)

Plan (2026-12-11), reviewed, APPROVED by the user 2026-12-11 with the three points at its end as proposed. Docs only,
written beside stage 3 part 4. Counted on main 94571bec, which does not hold part 4 yet; step 0 repeats the counts on
the tree with stage 3 complete, and the bar is byte-identity against that tree. It refines the three "what changes in
the compiler" items of §5.3 with [safe-ir-rules](safe-ir-rules.md) §2, §3 and §16 items 5 and 6: the annotation is the
`Witness` tables on `Func`, keyed by value id.

Stage 4 in one sentence: a new last step `decide_checks` runs the analyses the code generators run today and stores
their answers in the witness; the code generators then read the witness and nothing else; no binary changes.

What decides a check today (`grep -n 'index_checks_check\|ranges_unchecked\|ranges_non_negative\|ranges_within\|
bounds_ordered\|new_index_checks\|index_checks_enter\|index_checks_learn' compiler/codegen.zt compiler/wasm_codegen.zt`
and `grep -n '^import bounds\|^import lengths' compiler/*.zt`):

| Decision | `codegen.zt` | `wasm_codegen.zt` |
|---|---|---|
| analysis state | `new_index_checks` once per generated function (`gen_func`), `index_checks_enter` per block and `index_checks_learn` after each instruction (`block_code`) | the same three, in its `gen_func` and `block_code` |
| length test of a list access | `index_checks_check` in `checked_index`, reached from `view_code` and `load_index` (`OIndex`), the `OSetIndex` arm of `inst_code`, `set_item_fields_code`, `poke_code` | `index_checks_check` in `checked_index`, reached from `value_code` (`OIndex`), `set_index`, `set_inline_item`, `set_item_fields` |
| length test of a byte read | `index_checks_check` with no look-ahead in `checked_byte_at_code` and `byte_at_with_setup_code` (`byte_at`, `checked_byte_at`, `bytes_at` with 2 and 4 operands) | none: always tested |
| span test of `put_le64`, `put_be64`, `put_le16` | `index_checks_check_span` in `checked_span` | none: always tested |
| overflow and zero tests | `ranges_unchecked` in `int_arith` and in the `ONeg` arm of `inst_code` | `ranges_unchecked` in `unchecked` |
| value-range tests (safe-ir-rules §8.4) | `ranges_within` in `bytes_set_code`, `literal_of_bytes` (`bytes_from_list`), `fits_int_bytes` (the `int_bytes` family) | none |
| value-range test of `ascii_char` (part 4, step 0) | `index_checks_below` in `refuse_outside_ascii`: the range, or `lo >= 0` and an order fact of the walk against a constant (step 0 below) | the same, in its `refuse_outside_ascii` |
| C1, division by a power of two as a shift or a mask | `ranges_non_negative` in `int_arith` and `divide_by_constant` | none |
| C2, a remembered item kept across a store | `bounds_ordered` in `keep_other_slots` | none |
| C3, result register written last | `ranges_unchecked` in `writes_result_last`, handed to `regalloc.allocate` as a closure | none |
| known lengths across calls | `known_list_lengths`, a wrapper of `lengths.solve`; the runtime program gets an empty map per function (`runtime_unknown`) | imports `known_list_lengths` from `codegen` |

That is 13 reading sites in `codegen.zt` and 2 in `wasm_codegen.zt`, beside the three state calls in each and one use of
`lengths.solve` reached by each, behind 14 names imported from `bounds` (7 in wasm) and `Len`, `solve` from `lengths`.
`wasm_rt.zt` holds the wasm side's map (`Codegen.known_lengths`, the `user_lengths` parameter of `new_codegen`). Three
of the imported names decide nothing: `int_constants` (the `OInt` definitions of a function), `put_width` (a builtin
name to its width) and the type `IntRanges`. The other importers of `bounds` are passes and stay as they are:
`select.zt` (pass 16) and `safe_limit.zt` (pass 22). `regalloc.zt`, `lower.zt`, `pipelines.zt`, `closures.zt`,
`compare_trees.zt`, `rt.zt` and `stdlib.zt` name "bounds" in identifiers and messages only. Tests a generator emits with
no question asked (`bounds_check` in `swap_item_code` and on the wide path of a character view, `text_bounds_check` in
`bytes_set_code`) get no annotation: they are `CheckKept` by having no entry.

Facts found while counting, each of which shapes a decision below:

1. **The decision is a walk with state, reset at every block.** `IndexChecks` holds `facts` (the block's entry facts
   plus one fact per constant step passed), `checked` (the (root, index) pairs already asked) and `covered` (the spans
   already asked). `index_checks_check` writes `checked` on every call, whatever it answers, so an answer depends on
   which instructions asked before it. A replay gives the same answers when it visits the instructions of a block in
   order and asks for the same instructions; the state is reset at block entry, so the order of the blocks does not
   matter (native emits them in index order, wasm from a queue over a structured tree). Read for this plan and again by
   the review: every instruction of the table above asks from its template, reached by operation or builtin name alone,
   with no condition in front of it; no question is asked in a prologue, on an edge, in a terminator or in a stub; the
   instructions `block_code` does not emit in place (a value `flags_code` fuses into its user: a comparison, `is_alpha`,
   `is_digit`, `OAddOverflows`, also when it feeds an `OSelect`; a fused increment, which is a `wrapping_add`; the
   `band` of a bit test) are never an access or a tested arithmetic operation; `list_only` failing is a build error.
2. **One exception: a forwarded read asks nothing.** An `OIndex` whose (list, index) is in `fg.stored` copies a register
   and does not call `index_checks_check`, and `stored` depends on register homes, which `decide_checks` cannot see. It
   does not matter: the remembered entry was made in the same block by an `OIndex` or `OSetIndex` on the same root and
   the same index value, that access asked, and `stored` and `checked` are both emptied at block entry
   (`keep_other_slots` re-keys an entry onto the store's result, whose root is the base's). So the pair is in `checked`,
   a replayed question answers "proven" and changes no state. One hole: in a block no path reaches from block 0, a block
   parameter keeps no root, the store's result is then its own root, and the replayed question on (result, index) is a
   first question. Step 0 counts such blocks in final IR (expected none: the passes drop them).
3. **Texts, lists and spans do not meet.** `implied` reads only pairs of the same root, a text and a list never share a
   root, and spans live in `covered`. The list answers are therefore the same whether or not the byte reads and the
   `put_*` builtins ask, which lets one `decide_checks` serve both targets with a flag. `poke` is not one of them: it is
   a list access, which asks on native (`poke_code` goes through `checked_index` and writes `checked`) and not on wasm
   (its test is unconditional), so in a block that holds a `poke` the list entries after it differ between the two
   targets, each equal to its own generator's. `poke` has 85 call sites in `lib/`, the runtime among them.
4. **The generators analyse only referenced functions.** Self-build, user program: 5,755 of 8,148 functions are
   referenced and hold 946,378 of 1,005,190 values (94%); runtime program: 89 of 136, 7,844 of 9,093 values. Two
   exceptions: under `--branches` the native generator emits every function (`referenced[f] || reporting` in
   `assembled`), and a test it emits is a line of the report; wasm picks its functions by a queue from start, the tests
   and the web exports, which is not `referenced_funcs`.
5. **Sizes.** Self-build, final IR, user program: 101,297 blocks, 631,479 instructions; the entry facts of
   `strict_bounds` total 63,928 pairs, at most 9 in one block (runtime program: 1,710 pairs, at most 12). The cap
   `LEARNED_PAIRS_LIMIT` (4,096 pairs, after which `index_checks_learn` adds nothing) is reached by no block.
6. **A value the range analysis never reached has no range** (`None` in `IntRanges.ranges`), and every reader treats
   that as "no" (`ranges_within` answers false). The witness has no such state: "full range when not claimed" answers
   the same "no" to the same readers. `unchecked` is false for those values, so they get no `CheckFree`. One reader does
   not ask: `fits_int_bytes` answers true at width 8 before it reads a range.
7. **`CheckOrdered` carries the site of the later access**, for the second abort message. `CheckTestedAs{later}` carries
   the later index only.
8. **`zontan ir` reaches the final IR of a build only with `--branches`.** The default output and `--passes N` stop
   before `decide_checks` and stay as they are. Golden jobs that read `--branches` output: the eight `constant_time_*`
   jobs, `safe_limit_checks`, `regex_loop_checks` and `const_tables`. Three of them read fields 1 to 4 of a line with
   `awk`; `tests/tls/constant_time.zt` takes every `v<n>` on the right side of a line as a use, so a suffix such as `;
   below v12 of v3` would taint through the limit.
9. **Part 4 adds one decision.** Its plan (§5.1.4 on branch `memsafe-s3p4`, the "Stage 4" row) keeps every new test in a
   routine or a kernel entry, with nothing to annotate, except `ascii_char` (group E, step 6, not built on 2026-12-11):
   `b <u 128`, dropped on native and wasm when the range analysis places the operand in 0..127. safe-ir-rules has no row
   for it and V1.14 allows no builtin entry on wasm.
10. **Base cost.** Self-build on the Mac (M4 Pro, other sessions running, load average 3): 7.6 s, peak 593 MB
    (`/usr/bin/time -l <stage2> build compiler/zontan.zt`, twice). `Func` is built by a struct literal in about 38
    places (`grep -n 'Func {' compiler/*.zt` without function headers and without `KeyFunc`, `HostFunc`, `WasmFunc`).

Counts 4 and 5 come from a copy of the compiler with one counting function over `strict_bounds` and `referenced_funcs`,
switched by an environment variable; its stage 2 and stage 3 were byte-identical.

Decisions:

| Question | Decision |
|---|---|
| Types | As safe-ir-rules §3.1, in `ir.zt`: `Check`, `Order`, `Fill`, `Tally`, `Witness`, and `Func.witness`. `IntRange` and `int_constants` move from `bounds.zt` to `ir.zt`, `put_width` to `bytes.zt` (import cycles checked at step 1). `no_witness()` is the empty witness; every `Func` literal names it. Two readers in `ir.zt`, `check_of(func, value)` and `claimed_range(func, value)`, give `CheckKept` and the full range past the end of a table |
| Producer | A new module `compiler/decide.zt`: `decide_checks(program, builtin_entries, cross_function_lengths)`. Per function it builds `new_index_checks` and replays fact 1's walk, asking for exactly the instructions of the table above, the forwarded reads included (fact 2). `builtin_entries` is false on the two wasm paths (V1.14): there the replay does not ask for the byte reads, the `put_*` builtins or `poke` (no state change, no entry) and writes nothing for the value-range builtins; by fact 3 the list entries change only after a `poke`, where each target gets its own generator's answers. `cross_function_lengths` is false for the runtime program (today's `runtime_unknown`, P4) |
| Which functions | All of them (P2), not only the referenced ones: about 6% more values analysed than today (fact 4). If the time bar misses, functions no generator can emit keep the empty witness, which is valid and costs nothing; the checker still types them. That fallback never applies in `print_branches` (fact 4), and its set is one both generators stay inside: `ir.entry_funcs`, the runtime roots, the web exports and every function named by an `OCall`, `OClosure` or `OParallel` |
| Tables stage 4 writes | `checks`, `ranges`, `orders`, `roots`, `lengths`, `result_lengths`: each is something an analysis computes today (`IntRanges.ranges` and `unchecked`, the entry list of `strict_bounds`, `length_roots`, `with_constant_lists` over `lengths.solve`, and `solve`'s result summaries, `summaries.results`, which it must now return; pass 9, `propagate_list_lengths`, is its second caller). Two of them are narrowed to what the contract allows, which no generator reads: `roots[v]` is `length_roots[v]` when `v` is a list or a `Str` and `v` itself otherwise (`length_roots` also merges `Int` block parameters; safe-ir-rules §6.3), and `lengths[v]` is written only for a length of 0 or more (`with_constant_lists` records `new_list(c)` for a negative constant too; L2). `orders[b]` is the whole entry set of block `b`, every pair strict, because C2 below must see what it sees today |
| Tables stage 4 leaves empty | `opens`, `tallies`, `rooms` (safe-ir-rules §16 item 5 gives them to stage 5: no analysis computes them and nothing reads them before the checker) and `view_params` (only the checker reads it) |
| Forms | The final ones, with their operands, so that the `ir` output changes once. `bounds.zt`'s provers return the reason instead of a `Bool`, and `checked` and `covered` remember the result id of the access that made each entry; an entry keeps its first maker (`index_checks_check` inserts before it tests `first_check` today, so a plain overwrite would name the asker itself). A prover returns the reason of the first disjunct that holds, in today's order: for an index, not the first question, then a known length, then below a length, then implied; for a span, proven before implied. Not the first question on (root, index): `CheckCovered{by}` that first access, which for a forwarded read may be an earlier access than the one it copies from (safe-ir-rules V3.C accepts both). `proven_in_bounds` and `span_proven`, by a known length (constant index, index range, or a constant upper limit): `CheckKnown`; by a limit that measures the list (`below_length`, with or without an offset): `CheckBelow{limit, of}`, `of` being the measured list of the same root. `implied` and `span_implied`: `CheckCovered{by}` the access that recorded the larger index or the span. `later_index` and `later_span`: `CheckTestedAs{later}`, and the later access then gets `CheckCovered{by}` this one. `unchecked`: `CheckFree`. The three value-range sites: `CheckFree` on the builtin's result, and always for the `int_bytes` family at width 8 (fact 6; §8.4's range for that row is every `Int`); `literal_of_bytes` and `fits_int_bytes` move to `decide.zt` whole. `bounds.IndexCheck` goes; the generators' three-way answer is read off the form (kept, tested-as, anything else) |
| The later site (fact 7) | The generator finds it by kind, not by entry: the first instruction after this one in the block that is a list access (`OIndex`, `OSetIndex`, `OSetItemFields`) when this is a list access, or a `put_*` builtin when this is a span; its start operand is `later`, asserted. `later_index` and `later_span` stop at any other instruction that can abort, so that is the instruction they chose. The later access's own entry does not serve: a later `put_*` proven on its own is `CheckKnown` or `CheckBelow`, not `CheckCovered{by: this}` (span answers try proven first), and stage 5 may degrade it. Which abort is shown is a question of results (safe-ir-rules §13 item 9); golden's ordered-abort fixtures hold it |
| Forwarded read | Its entry is `CheckCovered` by fact 2 and the generator does what it does today. With a kept entry it emits the test and may still copy the register (safe-ir-rules C2). That path is new code: nothing reaches it until stage 5 rejects a claim, so a mutant must (below) |
| C1 | `claimed_range(func, lhs).lo >= 0`, the same question `ranges_non_negative` asks of `IntRanges.ranges` (fact 6) |
| C2 | The order closure leaves `bounds.zt` for a small module `compiler/order_facts.zt` (imports `ir`, and `ast` for `BinaryOp`): the `Bounds` set, `bounds_with`, `bounds_holds`, `bounds_ordered`, the two limit lists, `step_order` and the 4,096 cap, moved as they are. `bounds.zt` and `codegen.zt` both import it. `block_code` seeds it from `witness.orders[block]` and learns each instruction's step, as `index_checks_enter` and `index_checks_learn` do today; `keep_other_slots` asks it before the current instruction is learned, as today. The answers are today's by construction. Stage 5 replaces this import by `safe_ir.ordered` (safe-ir-rules §3.1) under its own byte-identity bar and deletes the module if `bounds.zt` no longer needs it apart |
| C3 | `check_of(func, result) == CheckFree`. Equal to `ranges_unchecked` because `decide_checks` writes `CheckFree` on an `OArith` or `ONeg` exactly when `unchecked` is set. A constant divisor of 2 or more in code the analysis never reached keeps `CheckKept`; its template has no test either way |
| Call sites | Four in `zontan.zt`, and `zontan ir --witness` as the fifth, each for the user program and then the runtime program, after `order_blocks` on the runtime program where the path has it (P1 holds today: nothing runs between `order_blocks` and the generator): `native_binary` before `codegen.build`; `wasm_binary` before `build_module` (the web page ends there); `engine_image` before `build_engine`; `print_branches` before `branch_report`. `--no-opt` goes through the same sites |
| `zontan ir` | Suffixes of safe-ir-rules §3.3 on `--branches` output, and `zontan ir --witness <file>`: the final IR of a native build for the target, with suffixes and the tables after each function, no branch lines. `tests/tls/constant_time.zt` cuts a line at ` ; ` before it reads uses (fact 8). The eleven golden jobs are run and whatever expected file changes is re-issued in that one step; by fact 8 it may be none |
| Seeds | No refresh: the change uses no syntax the seeds lack |

Stage 4 or stage 5, for the work safe-ir-rules §16 items 5 and 6 list:

| Item | Stage | Why |
|---|---|---|
| the generators read the witness for C1 to C3 | 4 | moves a decision, changes no binary |
| `safe_ir.ordered` as the one order query | 5 | it is part of the checker; stage 4 keeps today's closure in `order_facts.zt` |
| `order_blocks` before `decide_checks` | 4 | already true on every path |
| `view_params` from `split_inline_items` | 5 | only the checker reads it |
| the runtime roots list and the engine hosts list handed to the checker | 5 | they are arguments of `safe_ir.check` |
| the V4 tables | 5 | §16 item 5 |
| the fix of F7; pass 12 starting no chain on an `unfilled_list` | 5, as steps of their own before its byte-identity base | both change binaries, so neither fits under "binaries identical to the stage before", of stage 4 or of stage 5 |

Alternatives, and why not:

- **The generators keep asking `bounds` and `decide_checks` only records.** Two fact sources that can drift, and the
  checker of stage 5 would verify a table the generator does not obey.
- **Entries without operands in stage 4 (`proven` only), the forms in stage 5.** The `ir` output and its consumers would
  change twice, against §9 item 2, and stage 5 would start by rewriting the producer.
- **A table for C2's answers.** A new field in an approved contract, for one reader, when `orders` and the steps of the
  block already hold the facts.
- **C2 stays on `bounds` until stage 5.** The generator would keep the whole `IndexChecks` state alive to feed one
  question, and stage 4's bar (no import of `bounds`) would wait for stage 5.
- **`decide_checks` per function, just before that function is generated.** Less memory held, but safe-ir-rules §2 runs
  the checker on the whole program before any code is generated, and stage 4 should have the shape stage 5 needs.
- **Writing the V4 tables now.** No reader and no test until the checker exists.

Order of work, one commit each:

| Step | Content | Verify point | Model |
|---|---|---|---|
| 0 | On main with stage 3 complete: this plan's counts again; part 4's diff of `codegen.zt` and `wasm_codegen.zt` read for any test decided from a range or an order outside `ascii_char`; over golden and the benches, the blocks that reach the 4,096 cap, the entry pairs that name a value outside the scope O1 allows and the blocks of final IR no path reaches from block 0 (expected none of each; if a block is unreachable, the forwarded-read assert of step 3 skips it and the generator's kept path serves it); the byte-identity runner extended to the set of the first bar (below); the base compiler for byte-identity kept under a fixed path; self-build time and peak on the Mac and on the Ubuntu host | the extended runner on the base compiler against itself: no difference; no compiler code | mid medium |
| 1 | Types and moves: `ir.zt` gains the witness types and readers, `Func.witness`, `no_witness()`; `IntRange`, `int_constants`, `put_width` move; every `Func` literal | fixed point; byte-identity; Ubuntu verify | large high |
| 2 | Reasons: the provers of `bounds.zt` return `ir.Check`, `checked` and `covered` remember the access that first made an entry, `index_checks_check` and `index_checks_check_span` take the access's result id; `order_facts.zt` split out; `lengths.solve` returns result lengths. The generators still ask `bounds` and read the form. The unit tests of `bounds.zt` are restated on forms | byte-identity; Ubuntu verify | large high |
| 3 | `decide.zt` and the call sites. The generators still decide for themselves and compare every answer with the witness entry (the shadow compare, below). `zontan ir` suffixes and `--witness`; `constant_time.zt`; a new golden case `witness_forms` that prints `zontan ir --witness` for four small programs (an ordered pair, a covered access, below with an offset, a length known through a call), its expected file read by hand against safe-ir-rules §7; the golden `ir` re-issue, once, here | byte-identity; Ubuntu verify, Docker arm64, `--mac`, golden wasm: the shadow compare runs in every build of every suite and of the fuzzer; self-build time and peak, reported only (the analyses run twice in this step) | large high |
| 4 | The generators obey: `FuncGen.checks`, the shadow compare and the imports of `bounds` and `lengths` leave `codegen.zt` and `wasm_codegen.zt`, and the length maps leave `wasm_rt.zt`; C1, C3 and the value-range sites read entries; C2 asks `order_facts`; the kept path of a forwarded read. A golden line fails when either file imports `bounds` or `lengths` | byte-identity; Ubuntu verify, Docker arm64, `--mac`, golden wasm; the mutation run; the time bar | large high |
| 5 | Note: as built with numbers; §7 row 4; the amendments of safe-ir-rules that were approved | docs | mid medium |

The shadow compare of step 3, since byte-identity sees only the class of an entry (kept, tested-as, other), C1's lower
bound and C2's orders, and nothing reads the rest before stage 5:

- every question of the table at the top: the generator's own answer against the entry's class, the three value-range
  sites, C1 and C3 included; C2 asked of `order_facts` seeded from `witness.orders` against today's `bounds_ordered` at
  `keep_other_slots`; an internal error names the function, the value and both answers;
- on every tested-as answer, the later-site search against the site `bounds` returned;
- a forwarded read has an entry other than kept;
- per function, the number of entries other than kept equals the generator's proven answers plus its forwarded reads (an
  entry on an instruction no generator reads fails here; V1.14);
- cheap asserts on operands: `CheckCovered.by` is the result of an earlier access of the same block on a value of the
  same root, `CheckTestedAs.later` is the start operand of a later access of the block.

Bars:

- **Byte-identical binaries**, the compiler before step 1 against the compiler after each step, both built from stage 3
  complete. Today's `zt-byte-identity` builds each program once per native target and nothing else, and
  `tests/wasm_build` holds only cases that must fail to build, so step 0 extends the runner to this set: with
  `ZT_BI_GOLDEN=1` (hello, the goal-4 bench set, `bench/shapes`, `tests/{ir,native,net,parallel,capabilities,leak}`) on
  the three native targets, optimized and `--no-opt`; `tests/parallel` with `--parallel-always`; `--target wasm` for
  `compiler/zontan.zt` and the programs of `tests/ir` and `tests/native` that wasm accepts; the pages of `tests/web`
  under `--target web`; one engine image; 200 fuzzer programs built by both compilers. The compiler's own binary changes
  (its source does); its fixed point (stage 2 equals stage 3) holds.
- **Self-build time <= 1.02x and the peak reported**, on the Ubuntu host, step 4 against step 0 (step 3 runs the
  analyses twice and is reported only). Expected near zero in time: the analyses run once per function as today, in
  another place, on 6% more values. The peak grows by the tables held for the whole program instead of one function at a
  time: four tables per value over 1.0 million values, estimated 30 to 60 MB on 593 MB. This bar is stage 4's own: the
  shared +10% of stages 5 to 7 is measured against the build before stage 5, so it would not see what stage 4 adds.
- **The import lists**: after step 4 neither generator imports `bounds` or `lengths`.
- **No seed refresh**, unless the old seeds cannot compile `compiler/`.
- Golden `ir` fixtures re-issued at most once, in step 3.

Mutation: one spec `tools/mutants/decide.jsonl`, run by `tools/mutants.zt` after step 4. A mutant is killed by a byte
difference from the unmutated compiler on a fixed set of programs (a case script that builds with both and compares) or
by a failing golden case; a survivor is a finding and goes into the note.

| Class | Must be killed by |
|---|---|
| `decide_checks` or a prover drops an entry (writes kept): each form, `CheckFree`, each value-range site | bytes |
| it adds an entry on a kept access or a kept `OArith`; it swaps `later` for the access's own index | an abort fixture of golden (the test is gone), or bytes |
| it drops one pair of `orders`; `order_facts` forgets a step | bytes (a forwarded item is reloaded); the program that shows it is named at step 3 |
| it writes a known length one too large (a class change: an access becomes proven) | an abort fixture |
| it writes an operand or a table nothing reads before stage 5: `by`, `limit`, `of`, a root of another list, a result length, a range above its lower bound | the `witness_forms` case of step 3 or a step 3 assert kept as a test of `decide.zt`; a survivor here is expected to be closed by stage 5's checker and is listed for it |
| the replay asks for `poke`, a byte read or a `put_*` with `builtin_entries` false | wasm bytes |
| the later-site search takes an access of the wrong kind or skips the first | an ordered-abort fixture (the second message), one with two `put_*` where the later is proven on its own |
| a generator treats `CheckTestedAs` as proven, reads the entry of the operand instead of the result, or skips the test on a forwarded read with a kept entry (forced by a second mutation of `decide_checks`) | an abort fixture |
| C1 reads the refined bound of another value; C3 answers true for a kept `OArith` | bytes, or a wrong result in golden |

Risks:

- **The replay asks in another order than a generator** (fact 1 was read, not run). Step 3's shadow compare runs it on
  every function of every suite before step 4 removes the old path.
- **Fact 2 fails for some shape.** The shadow compare asserts it per forwarded read.
- **Today's order facts are not the closure safe-ir-rules §6.1 defines**, in three places: the cap of fact 5;
  `step_order` learns a step only with the constant on the right, while O4 also takes `c + x`; O5 gives `m <= a` for
  every `min` and `max` in scope, while today a `min` is read only at a branch. Stage 4 keeps today's closure, so
  nothing changes; `safe_ir.ordered` can answer yes where `order_facts` answers no, so stage 5's byte-identity for C2 is
  its own measurement, and step 0's cap count settles only the first of the three.
- **Part 4 moves under the plan.** Step 0 reads its diff; `ascii_char` is the known case (open point 1).
- **Memory.** If the peak grows past the estimate, the tables are cut to their claimed prefix (a list shorter than its
  index space reads as "not claimed") before anything else is tried.
- **Stage 5 rejects a form stage 4 wrote.** Not knowable before the checker exists. The producer is then fixed in stage
  5 (safe-ir-rules §1), and an `ir` fixture that shows the form is re-issued there and named.
- **Gated parallelism and the web fold** produce IR that `zontan ir` does not print. They are covered through builds:
  `tests/parallel` with `--parallel-always` and the web page are in the byte-identity set.

Left for stage 5, found here and not changed: `lengths.solve` meets over every `OCall` of every function, referenced or
not, lists only, and an argument whose length is not yet set meets as the identity, so a parameter of a function with no
caller, or a value derived from one, can be claimed `n` while an `OCall` passes an unclaimed argument, which L7 rejects
(L5 the same at a block parameter); with 2,393 unreferenced functions this is one of stage 5's first measurements
(measured in stage 5 step 6: 46 lines, settled by the reached form of safe-ir-rules §6);
`CheckTestedAs` names no site, and the rule above for finding it belongs in safe-ir-rules §3.1; the three differences
between `order_facts` and §6.1 (risks); the two items of §16 item 6 that change binaries need steps of their own outside
stage 5's byte-identity bar.

Review (separate agent, top tier, read-only, 2026-12-11), worked in above: the later-site search failed for spans (a later
`put_*` proven on its own is not `CheckCovered`), now a search by kind, with the precedence of reasons stated; `poke`
asks on native and not on wasm, so the flag stops the question, not only the entry; the byte-identity runner did not
build `--no-opt`, `--parallel-always`, wasm, a web page or an engine image, and `tests/wasm_build` has no module, so
step 0 extends it; most of what stage 4 writes had no reader and no test, so the shadow compare is spelled out, with
operand asserts and the `witness_forms` case, and the mutation table says which mutants only stage 5 can kill; `roots`
and `lengths` narrowed to the contract; `--branches` emits every function and wasm has its own function set, so the
fallback set is restated; `int_bytes` at width 8 decides without a range; the time bar moved to step 4; unreachable
blocks in fact 2; the order risk reworded (O4, O5); counts corrected (13 sites, 38 literals, four call sites plus
`--witness`), `order_facts` imports `ast`, `wasm_rt.zt` named. Confirmed by reading: facts 1 and 3 apart from the above,
fact 2 apart from unreachable blocks, the form mapping against §7, C1 and C3, the split, no import cycle for the moves,
wasm `poke` always tested, O1's scope by argument. Not checked by the review: the measured numbers, part 4's diff,
`constant_time.zt` and the `awk` readers of fact 8, whether `new_index_checks` can fail on an unreferenced function
outside the eleven `--branches` programs (`incoming` reads `edge.args[index]` with no length guard; step 3's verify runs
it on every function of every suite).

Decided by the user (2026-12-11), each as proposed:

1. **`ascii_char` in safe-ir-rules** (an approved contract, so it needed a yes): a row in §3.1 and §8.4, `CheckFree`
   when the refined interval of the operand is inside 0..127, on native and on wasm, and V1.14 names it as the one
   builtin that may carry an entry on wasm. On wasm the test guards a table read, so the entry is a memory claim there
   and the interval rule covers it. The amendment is written into safe-ir-rules at step 5, and `decide_checks` writes
   the entry with `builtin_entries` false too. Not taken: the wasm test always stays and only native gets the row,
   which would change the wasm binaries part 4 produced.
2. **The split** of the table "Stage 4 or stage 5" above: F7's fix and the pass 12 change are steps of their own with
   their own bars, and C2 goes through `order_facts.zt` until stage 5.
3. **Stage 4's own time bar**, 1.02x on the self-build, since the shared +10% does not measure it.

Step 0 (2026-12-12), on main 923f14ac (stage 3 complete), branch `memsafe-s4`, no compiler change:

- **Sites.** The grep at the top of this section, with `index_checks_below` added: 14 reading sites in `codegen.zt`
  and 3 in `wasm_codegen.zt`, 15 names imported from `bounds` (8 in wasm), `Len` and `solve` from `lengths` as before.
  The added site is part 4's `ascii_char`, the row "value-range test of `ascii_char`" in the table.
- **Part 4's diff** of `codegen.zt`, `wasm_codegen.zt` and `bounds.zt` (94571bec..923f14ac, d096102d to 61ab53b8):
  one test decided from a range or an order, `ascii_char`; every other new test is unconditional (the wasm `sys_write`
  span test among them) or sits in a routine or a kernel entry. The rule as built is wider than fact 9:
  `index_checks_below(checks, b, 128)` drops the test when `ranges_within(b, 0, 127)`, or when the range of `b` has
  `lo >= 0` and the walk's current facts (block entry facts and the steps learned so far) hold `b < u` with `u` an
  `OInt` constant `<= 128`. That is the refined interval of safe-ir-rules §6.2 inside 0..127, which point 1 approved,
  so it needs no new decision. It does read the walk's order state at the instruction: `decide_checks` asks it in the
  replay at its position, as it asks the list questions (it writes no state), on both targets (`builtin_entries` false
  too, point 1). On native a dropped test is not a `--branches` line, a kept one is (`note_branch` "ascii_char").
- **Facts 4 and 5 again**, self-build, user program: 5,813 of 8,215 functions referenced, holding 961,695 of 1,020,696
  values (94%); runtime program 89 of 136 functions, 7,844 of 9,093 values. Final IR, user program: 101,724 blocks,
  639,529 instructions, entry pairs of `strict_bounds` 63,867, at most 9 in a block; runtime program 1,749 blocks,
  1,710 pairs, at most 12.
- **Over golden and the benches**: golden on the Ubuntu host with the counting compiler (`ZONTAN=<it> sh
  tests/golden.sh`: 839 passed, 0 failed; 1,602 native builds, 12 `--branches`, 4 wasm, each counted for the user and
  the runtime program), and on the Mac every program of `tests/*` (not `errors`), `bench/perf`, `bench/shapes` and
  `bench/tasks` built native, with `--test` and with `--target wasm` (1,028 builds that succeeded). Entry pairs naming a
  value outside O1's scope: 0. Blocks of final IR no path reaches from block 0: 0, so fact 2's hole does not occur
  today; step 3's assert still skips such a block. Blocks that reach `LEARNED_PAIRS_LIMIT`: not none as expected, but
  2 programs, one block each: `tests/native/nesting_floor.zt` (native and wasm) and one program a golden job builds (7
  functions, 112,221 values; the counter does not name it). The most entry pairs at one block: 16. Stage 4 keeps the cap
  in `order_facts.zt`, so no binary changes; it is the first closure difference of the risks, now measured: there
  `safe_ir.ordered` (stage 5) can answer yes where today's closure stopped.
- **The counter** is a scratch copy of the compiler (not in the repo): `count_line` in `bounds.zt` runs `strict_bounds`
  per function, replays `index_checks_learn` per block for the cap, and uses `dominance` for O1's scope and for
  reachability; `zontan.zt` calls it before each generator (native, wasm, engine, `--branches`) when `ZT_COUNT=<file>`
  is set. It built the compiler byte-identical to the base and passed golden.
- **Byte-identity runner** (a local script, `zt-byte-identity/run.sh`), extended to the first bar's set (with
  `ZT_BI_GOLDEN=1`): either side a repo or a compiler binary, sources from `ZT_BI_SOURCES`; optimized and `--no-opt` on
  the three native targets over hello, the goal-4 bench set, `bench/shapes`, `tests/{ir,native,net,parallel,
  capabilities,leak,builders}` (builders with their `ZONTAN_STD_DIR`) and 200 fuzzer programs (`tools/fuzz.zt`, seed
  1); `tests/parallel` with `--parallel-always` on the three targets; `--target wasm` for `compiler/zontan.zt`,
  `tests/ir` and `tests/native`; `tests/web` under `--target web` (`.js` and `.wasm`); one engine image (the module of
  `bench/perf/nbody`, built once, on the three targets). A build both sides refuse with the same message is counted
  apart. Base against itself: 5,255 of 5,325 builds identical, 70 refused by both, 0 different (5 min 12 s on the Mac,
  6 jobs). Against a compiler with one constant changed in `wasm_codegen.zt` (`MAX_BYTE` 254): 12 different, all
  `--target wasm`.
- **Base compiler**: `~/.cache/zontan-native/s4-base/zontan` on the Mac (stage 2 of 923f14ac, fixed point, sha256
  5cf2cea3...a48161), `~/zt/s4-base/s2` on the Ubuntu host (sha256 72dbbe2f...b78338). The bar of each step:
  `ZT_BI_GOLDEN=1 ZT_BI_SOURCES=<worktree> sh zt-byte-identity/run.sh
  ~/.cache/zontan-native/s4-base/zontan <worktree>`.
- **Self-build** (`<stage 2> build compiler/zontan.zt`): Mac 8.07 and 8.02 s, peak 602 MB (other sessions running,
  load 5.7); Ubuntu host 19.97, 19.99 and 19.97 s, peak 1,509,720 to 1,510,408 KB. Step 4's 1.02x bar is against 19.97 s
  on the Ubuntu host.

Step 1 (2026-12-12), types and moves:

- `ir.zt` holds `Check`, `Order`, `Fill`, `Tally`, `Witness` as safe-ir-rules §3.1, `Func.witness`, `no_witness()`,
  `check_of` and `claimed_range` (a unit test reads past the end of both tables), and `IntRange` and `int_constants`
  from `bounds.zt`; `put_width` is in `bytes.zt`. No import cycle: `bounds` now imports `bytes`, which imports neither
  `bounds` nor anything that does. The 38 `Func` literals name `no_witness()`; none outside `compiler/`.
- Fixed point on the Mac (stage 2 == stage 3, built from the base). Byte-identity: 5,255 of 5,325 identical, 70 refused
  by both, 0 different. Ubuntu verify: noopt golden 840/0, wasm fixed point, wasm golden 491/0, fuzz seeds 1-5 0
  mismatched; native golden 839/1, the one failure `tests/net/signals_storm.zt` built `--trim-always`, exit 139 with no
  output. That build is byte-identical from the base compiler, and the base build segfaults 7 of 200 runs on the
  Ubuntu host (10 at once): the x86-64 crash recorded before this stage, not this step.

Step 2 (2026-12-12), reasons:

- `compiler/order_facts.zt` holds `Bounds`, `Less`, the pair keys, `no_bounds`, `bounds_less`, the new `bounds_add`
  (one pair) and `learn_step` (the walk's step with the 4,096 cap), `bounds_union`, `bounds_intersection`,
  `bounds_holds`, `bounds_ordered`, `bounds_with`, the limit lists, `transitive`, `across` and `step_order`. More moved
  than this plan lists (union, intersection, transitive, across): each reads `Bounds.less`, which the private-fields
  note makes private to its module. `codegen.zt` imports `bounds_ordered` from `order_facts`.
- `index_checks_check` and `index_checks_check_span` take the asking access's result id and return
  `Answer { check: ir.Check, later_site }`; `IndexCheck` is gone. `checked` maps a pair to the access that first made
  it, `Covered` carries `by`. Forms in today's order: a repeated question is `CheckCovered` by the first asker; a
  constant index, a range or a constant limit on a known length is `CheckKnown`; a limit that is a measured length is
  `CheckBelow { limit, of }` (`of` the first measured list of the same root); an implied smaller index or a span inside
  a covered one is `CheckCovered`; an ordered pair is `CheckTestedAs { later }`; else `CheckKept`. The generators
  test on `CheckKept` and `CheckTestedAs` (`needs_test`), as before on single and ordered.
- `lengths.solve` returns `Solved { values, results }`, `results[f]` one length per return slot.
- The 27 unit tests of `bounds.zt` assert the exact form, `CheckCovered` naming the asker by id; the forms were derived
  from the provers before the run and all held on the first run.
- Fixed point on the Mac. Byte-identity: 5,255 of 5,325 identical, 70 refused by both, 0 different. Ubuntu verify:
  native golden 840/0, noopt golden 840/0, wasm fixed point, wasm golden 491/0, fuzz seeds 1-5 0 mismatched.

Step 3 (2026-12-13), the producer and the shadow compare:

- `compiler/decide.zt`: `decide_checks(program, builtin_entries, cross_function_lengths)` replays fact 1's walk over
  every function (`new_index_checks`, then per block `index_checks_enter`, per instruction the question of the table
  and `index_checks_learn`) and writes `checks` (at the instruction's first result), `ranges` (`None` as the full
  range), `orders` (the entry set of `strict_bounds`, sorted, every pair strict; `order_facts.bounds_pairs` is new),
  `roots` (lists and `Str` only), `lengths` (0 or more) and `result_lengths`; the four V4 tables stay empty. Questions:
  the three list accesses, `OArith` and `ONeg` on `Int`, `ascii_char` on both targets, and with `builtin_entries` also
  `poke`, the byte reads, the `put_*` spans, `bytes_set`, `bytes_from_list` and the `int_bytes` family without a
  bytes operand. `literal_of_bytes` and `fits_int_bytes` are copies of codegen's until step 4 removes those.
- Call sites in `zontan.zt`, user program `cross_function_lengths` true, runtime program false: `native_binary`,
  `engine_image` and `print_branches` with `builtin_entries` true, `wasm_binary` with false.
- The shadow compare, in both generators, as the list above: each question compares its own answer with the entry,
  exact form and operands (`Check` equality); a tested-as answer also compares `decide.later_access` (by kind) with
  the later index and the site `bounds` returned; a forwarded read requires an entry other than kept; C1
  (`claimed_range(lhs).lo >= 0` at both `ranges_non_negative` reads), C2 (`order_facts` seeded from `orders[block]`
  and stepped by `learn_step`, against `bounds_ordered` in `keep_other_slots`) and C3 (every `OArith` not on floats:
  `unchecked` against `CheckFree`) on native; at the end of each generated function `decide.operand_problems` (`by` an
  earlier access of the same root in the block, `later` the start of a later access) and `unread_entries` (an entry
  other than kept that no question read). A failure is a build error `internal error: shadow compare in <function>:`
  with up to five problems. Shown to work by a mutant (decide writes kept for every value-range and arithmetic
  entry): the first program built fails with `v13: generator free, witness kept; v13: result written last differs`.
- Found by the shadow compare over byte-identity, the Mac `--branches` runs (every function emitted) and the suites
  below: nothing. None of the expected risk spots (an instruction no generator emits, a builtin caught earlier in
  native's chain, `ONeg` on `Float2`, the `x < x` corner) occurred.
- `zontan ir`: suffixes of safe-ir-rules §3.3 from `ir.check_text` on every printed instruction whose entry is not
  kept (so only `--branches` output changes); `zontan ir --witness <file>`: the user program after the passes and
  `decide_checks` as a native build sees it, each function followed by its non-empty tables (`ranges` only where
  claimed, `orders bN`, `roots` where not itself, `lengths`, `result lengths`, then `opens`, `tallies`, `rooms`,
  `views`). `check_of` and `claimed_range` also answer kept and the full range for a negative id.
- `tests/tls/constant_time.zt` cuts a line at ` ; ` before it reads uses. The `awk` readers of `--branches` output
  (`safe_limit_checks`, `regex_loop_checks`, `const_tables`) read only `fn` and `branch` lines, and `const_tables`
  reads its `const_list` lines from `--passes 30`, so none changed; no golden expected file was re-issued.
- Golden case `witness_forms` (`tests/native/witness_forms.zt`, also a native case): `zontan ir --witness` of five
  functions, expected file read against §7: `ordered_pair` (remainder loop: `tested_as v8` on `xs[i]`, `covered v11`
  on `xs[i + 2]`, V3.O and V3.C; main loop after the safe-limit split: both `below v33 of v0` with `v33 = len - 2`,
  V3.B with offsets 0 and 2); `covered_access` (`set_index` and the forwarded read both `covered v4`, `roots v7 -> v0`);
  `below_with_offset` (`below v6 of v0` on `xs[i + 1]`, `v6 = len - 1`); `known_through_call` (`known` on `items[2]`,
  `lengths: v2 = 3` from `three_items`' `result lengths: 3`; `three_items` is recursive so it is not inlined).
- Verify: unit `bounds.zt` 27 and `ir.zt` 2 passed; fixed point on the Mac; byte-identity 5,262 of 5,332 identical (7
  builds of `witness_forms` added), 70 refused by both, 0 different; Ubuntu verify native golden 842/0, noopt 842/0, wasm fixed point, wasm golden
  492/0, fuzz seeds 1-5 0 mismatched (`signals_storm --trim-always` passed this run); Docker arm64 native 1,224/0, noopt
  1,224/0, wasm golden 492/0, fuzz 1-5 0 mismatched; `--mac` native 1,234/0, noopt 1,224/0, wasm golden 492/0.
- Self-build on the Mac, reported only (the analyses run twice in this step; load 4 to 6): base 7.97 and 7.57 s, peak
  607 MB; step 3 8.11 and 8.19 s, peak 661 MB. The 54 MB is the program-wide tables, inside the plan's estimate of 30
  to 60 MB; step 4's bar is measured on the Ubuntu host.

Step 4 (2026-12-13), the generators read the witness:

- `codegen.zt` and `wasm_codegen.zt` decide from the entries only: `is_free` for every proven question, C1 through
  `claimed_non_negative` (`claimed_range(value).lo >= 0`), C2 through `order_facts` seeded by `entry_facts` from
  `orders[block]` and stepped by `learn_step`, C3 through `writes_result_last(func, inst)` (`check_of(result) ==
  CheckFree`), the later site through `later_site`; `checked_index`, `checked_span` and the byte reads ask
  `check_of(fg.func, asking_access(fg))` (native) or `current_result(fg)` (wasm). A forwarded read tests when its entry
  needs a test (`if needs_test(check_of(result)) { bounds_check }`, then `forward_item`); the unmutated tree never
  writes such an entry. `FuncGen.checks`, the shadow compare, `known_list_lengths` and the codegen copies of
  `literal_of_bytes` and `fits_int_bytes` are gone; `wasm_rt.zt` lost `known_lengths`; `needs_test` moved to `ir.zt`;
  `decide.zt` lost `unread_entries` (only the shadow compare read it), and its copies are private now.
- Neither generator imports `bounds` or `lengths`; golden job `generator_imports` fails if one does.
- `decide.zt` keeps three of step 3's asserts as unit tests of `operand_problems` and `later_access`: an index before
  its successor (tested as the successor, the successor and a repeat covered by it, `len + 1` free), a cover by no
  earlier access and a later index no access starts, the later-site search by kind.
- Verify: unit `bounds.zt` 27, `ir.zt` 2, `decide.zt` 3 passed; fixed point on the Mac; byte-identity 5,262 of 5,332
  identical, 70 refused by both, 0 different; Ubuntu verify native golden 844/0, noopt 844/0, wasm fixed point, wasm
  golden 493/0, fuzz seeds 1-5 0 mismatched (2 runaways, seeds 2 and 5), `signals_storm --trim-always` passed; with
  the case `order_step_forward` (below) `--quick` native golden 845/0, fuzz seed 1 0 mismatched. Docker arm64 native
  1,228/0, noopt 1,228/0, wasm golden 494/0, fuzz 1-5 0 mismatched; `--mac` native 1,238/0, noopt 1,228/0, wasm golden
  494/0.
- Time bar on the Ubuntu host, three self-builds of each interleaved, host idle: step 4 20.18 to 20.23 s, step 0 20.03
  to 20.05 s (1.008x; the bar was 1.02x of 19.97 s, 20.37 s); peak 1,558,388 to 1,558,980 KB against 1,504,380 to
  1,504,740 KB, +54 MB, inside the estimate of 30 to 60 MB. On the Mac (one run): 7.98 s, peak 652 MB
  (step 3 661 MB, base 607 MB).

Mutation run, `tools/mutants/decide.jsonl` (32 mutants, the table above) on step 4's stage 2: 31 killed, 1
equivalent. Killers by the first check that failed: the `witness_forms` case 10, the unit tests of `decide.zt` 11
(`c3_always_last` and both forwarded mutants among them: the mutated compiler miscompiles itself or the edit shows in
a unit test), an abort fixture 3 (`native_index_asks_index` by `abort_shift_bounds`, `c1_next_value` by `abort_ushr`,
`native_tested_as_untested` by `abort_ordered_second`), bytes 7 (`drop_neg_free` and `wasm_index_asks_index` by
`witness_forms` on wasm, `drop_ascii_free` by `abort_flags_spec_twice` on wasm, `wasm_tested_as_untested` by
`abort_ordered_second` on wasm, `drop_int_bytes_free` by the self-build, `drop_byte_value_free` by `bytes_set`,
`drop_bytes_literal_free` by `bytes_values`, `native_facts_frozen` by `order_step_forward`, the last three native).
Two deviations from the plan's spec: no `bytes_put` cases on wasm (`std.builders_bytes` is native-only, golden skips
`wasm:bytes_*`); and `bytes` builds three native programs beside the self-build and the wasm set, because the first run
left four survivors:

- `drop_byte_value_free`, `drop_bytes_literal_free`: native-only entries (wasm writes no builtin entries) that the
  self-build does not reach; 18 fixtures show the first, 2 the second, and `bytes_set.zt` and `bytes_values.zt` now
  kill them.
- `native_facts_frozen` (`order_facts` forgets every step): no fixture and not the self-build showed it. New case
  `tests/native/order_step_forward.zt` (read `ys[i]`, write `ys[i + 1]`, read `ys[i]` again: the in-block order
  `i < i + 1` keeps the stored item) kills it.
- `builtin_entries_always` (the replay writes `poke`, byte-read and `put_*` entries on wasm too): the run called it
  equivalent, since `wasm_codegen` reads none of those entries. The branch review showed it is not: a replayed `poke`
  also changes the walk's state, so a later list access gets `covered` while wasm's `poke` tests only its own index,
  a wasm read past the end. No fixture's wasm build changed; a unit test of `decide.zt` (a `poke` covers no later
  access without builtin entries) now kills it.

The forwarded read's gate, run alone in `tools/mutants/decide_forwarded.jsonl` (checks `compiler`, `aborts`, `bytes`
only, since the unit tests and `witness_forms` kill everything first): `forwarded_covered_kept` (covered list reads
written kept) and `forwarded_covered_kept_untested` (the same, and the forwarded read never tests) are both killed by
`witness_forms` on wasm, that is through accesses that are not forwarded (wasm forwards nothing); `forwarded_untested`
(the gate alone) survives, as expected, since the unmutated tree writes no entry that needs a test on a forwarded read.
The gate itself is reached by programs: built by hand, the first mutant's compiler and the second's give different
native binaries for 14 of the 309 programs of `tests/native` (among them `forwarding`, `slot_forwarding`,
`witness_forms`, `order_step_forward`). No check can tell the two apart, because each compares with the unmutated
compiler and the decide edit alone already differs, and no run can, because a covered read is in bounds; the rule that
a forwarded read's entry is not kept is stage 5's to check.

Stage 4 closed (step 5, 2026-12-13). As built it is the plan above with these differences: `ascii_char` is one more
reading site and, as approved, the one builtin entry on wasm; `order_facts.zt` took more of `bounds.zt` than listed
(step 2); the mutation run has the two deviations above. The bars are met: binaries byte-identical, self-build 1.008x,
neither generator imports `bounds` or `lengths`, no seed refresh, no golden `ir` fixture re-issued. The amendments are
in [safe-ir-rules](safe-ir-rules.md) §3.1, §4.1 and §8.4. What only stage 5's checker can hold: the replay writes no
builtin entry on wasm other than `ascii_char`'s (V1.14), and a forwarded read's entry is not kept. Two more
differences from the plan, found by the branch review: the generators do not assert that the later site starts at
`later`, and `zontan ir --witness` prints the user program only.

#### 5.3.2 Stage 5: plan (2026-12-13)

Plan (2026-12-13), APPROVED by the user 2026-12-13 with its three points (below, "For the user's yes"); reviewed before that by one read-only review agent (top tier), findings worked in. Steps 0 to 13 built, stage 5 closed 2026-12-16 ("Step 0 results" to "Step 13 results, part 2" and "Stage 5 closed" below). Docs only, branch `memsafe-s5` from main edc5cb05 (stage 4
merged). It turns [safe-ir-rules](safe-ir-rules.md) (approved 2026-12-09, amended at stage 4 step 5) into an order of
work. The rules are the contract; this plan decides how they are built, in what order, and what is measured, and
names the three places where it needs the contract amended.

Stage 5 in one sentence: a new module `compiler/safe_ir.zt` checks, in every build, the two final programs and the
witness `decide_checks` wrote against the rules; in a user build a rejected claim costs its test and a rejected shape
costs a rebuild without the optimizing passes, and in strict mode, which our suites set, any rejection fails the
build; no binary changes, apart from the two fixes the rule set orders first.

Counts on edc5cb05, self-build, final IR of the user program as `zontan ir --witness compiler/zontan.zt` prints it.
`zontan ir` defaults to no parallelism (`PARALLEL_OFF`) and a build to gated parallelism (`PARALLEL_GATED`); that is
why stage 4's counts, from the build path, were larger (8,215 functions). The gated IR can be counted only from a
build (P3); `--parallel-always` is the upper bound and is given beside the default where it differs:

- 7,531 functions (8,277 with `--parallel-always`), 96,343 blocks (102,592), about 619,000 instructions (691,000),
  996,624 value ids (1,021,794); 0 edges into block 0 in both. `OParallel` 0 (484); `region_gather` 0 (158),
  `unit_store` 0 (725). The runtime program is not printed by `zontan ir` and comes on top in every build.
- Entries other than kept: `free` 11,156, `below` 4,107, `covered` 1,093, `known` 668, `tested_as` 0. Order claims
  on 34,219 blocks.
- Builtins: 83,501 sites, 99 names (108 name and arity pairs). Of the V4 shapes: `unfilled_list` 316, `push_at` 648,
  `reserve` 602, `list_capacity` 602, `push_fields` 404, `reserved_texts` 371; `wrapping_add` 994, `wrapping_sub`
  1,298, `min` 513, `max` 107; byte reads 239 (`byte_at` 236, `bytes_at` 3), `byte_data` 1; `poke` 0.
- Entry lists: `stdlib.runtime_roots()` has 247 names (the rule set said about 135), `ir.tls_hooks()` 7,
  `ir.web_entry_names()` 5. V1.16 needs one signature row for each.
- Builtin rows (a local script, `zt-builtin-rows/rows.py`, the §10 classes before any review): 522 names, 459 T, 7
  C, 5 U, 10 R1, 32 R2, 7 R3, 2 R4.
- The class T review (§16 item 7) ran 2026-12-13 as nine read-only agents, one per template family, in the
  `memsafe-s5-prep` thread; its write-up, `safe-ir-rules/class-t-review.md`, is not on main yet and the agents' verdicts
  are unverified except for the rows checked by hand. The verdicts after the hand check of every non-T row and a 1-in-10 independent re-read of the T and not-in-IR rows
  (50 of 50 agree), as the write-up counts them (ea607b1f): T holds 360, not in final IR 67, T since part 4 39, U 33,
  should be C 1. `set_timeout` and `close` are T (the `Conn` form; the others are renamed in `lower.zt`). The 39 rows
  that move from a remainder to T had no second read (step 0 gave them one: 38 hold, `desktop_replace` does not). Three
  holes it led to are fixed on main: wasm `write_bytes` (e2441619), the engine's initial pages and memarg offsets (N1,
  ea4e5339), the engine's wrapped store address (edc5cb05).
- Self-build time on the Ubuntu host at stage 4 step 4: 20.18 to 20.23 s, peak 1,558 MB. The shared bar of §7 (+10%
  for stages 5 to 7) is measured from the build before stage 5.

Facts found while counting, each of which shapes a decision below:

1. **Part 4 emptied most remainders.** R2 (kernels and syscall buffers) and R3 (`arg_text`, the desktop and wasm-host
   rows, F1 to F4) were "accepted by name until stage 3 part 4 makes them total"; the review finds them total now
   except `hex_encode`, `base64_encode`, `sys_fstat`, `sys_terminal` and `sys_recvfrom`. R4 keeps `char_at` on wasm;
   `ascii_char` is class C since stage 4. R1 (D2's region builtins) is unchanged.
2. **The review's non-T rows fall in four kinds**: a test the template could make at build time (`word_rotr`,
   `funnel_shr`); a writable target nobody tests, which is V6 for the list writers (§13 item 6 already names `poke`,
   `swap_item`, `put_*`, `put_range`) and an unfinished part 4 template test for the `sys_*` buffer writers; a wrong
   signature in the row; and a precondition on an operand's value or provenance that no rule of
   the note can state and only a template change can test. The table "Rows the class T review found not total" below
   gives each row its kind.
3. **`word_code` takes its amount on trust** (codegen.zt `word_code`): a constant amount is ORed into the instruction
   word unmasked (`ror_w`, `extr` in arm64.zt), and an amount that is not a constant is read as 0. The one emitter,
   `words.zt`, makes constants 1..31 (`word_rotr`) and 1..63 (`funnel_shr`); `word_rotr` has no site in the
   self-build, `funnel_shr` 20.
4. **`view_params` has one producer**: `split_inline_items`, called by `rc.zt` inside pass 25, which is a lowering
   pass; so every path, `--no-opt` included, has the list, and the pipeline carries it to the witness there.
5. **No `CheckTestedAs` occurs in the self-build** (0 entries; 2 ordered pairs and 21 spans over thirteen benches,
   §15). V3.O and the later-site search are reached by the benches and by golden's ordered-abort fixtures only.
6. **Stage 4 left three minor items for stage 5** (its review): a forwarded read treats `CheckTestedAs` like
   `CheckKept`, so it would test its own index and not `later` (codegen.zt, the forwarded `OIndex`); `entry_facts`
   seeds `order_facts` with every claim as strict, ignoring `Order.strict`; an instruction with no result is keyed -1
   in `decide.zt`, in `asking_access` (codegen.zt) and in wasm's `current_result`, but 0 at one place in `codegen.zt`
   (around line 4113), where `check_of` would read v0's entry. None is reached today (no forwarded read gets that entry, every claim stage 4
   writes is strict, no result-less instruction carries an entry); each becomes reachable once the checker drops claims
   or `decide_checks` writes weaker forms. Stage 4's close-out names two more: "a forwarded read's entry is not kept"
   and "the generators do not assert that the later site starts at `later`". The first is a property of the replay,
   not a rule: C2 (rules §3.1) allows a kept entry on a forwarded read, which then emits its test, so the checker has
   nothing to reject there. The second is a generator assert (step 7).
7. **The runtime program does not pass through pass 25**: `prepare_runtime` calls `insert_rc` directly (zontan.zt,
   around line 608), and `decide_checks` writes `view_params: []` over whatever the pipeline carried (decide.zt:81).

Decisions:

| Question | Decision |
|---|---|
| Modules | `compiler/safe_ir.zt`, the checker: driver, modes and report, V1, liveness, dominators, V2, the facts of §6, V7, V3, V4, and `ordered` (C2). `compiler/safe_builtins.zt`, data only: the builtin rows of §10 and the entry rows of V1.16. One module for the rules, because field privacy is per module and the rules share their per-function state. Both import only `ir`, `types`, `safe_builtins` and `lib/`; a golden job, like `generator_imports`, fails when either imports anything else. Estimate: 2,500 lines of checker, about 600 rows, 2,000 lines of unit tests |
| Who writes the checker | The steps that write `safe_ir.zt` work from safe-ir-rules, `ir.zt`, `types.zt`, `lib/`, the code generators and the passes that emit IR (the note's head). They do not open `bounds.zt`, `lengths.zt`, `order_facts.zt`, `decide.zt`, `unique.zt` or `rc.zt`: the checker must not repeat the producer's mistakes by reading them. The wiring of `view_params` and the V4 producer are steps of their own, which may read anything |
| Interface | `safe_ir.check(program, runtime, roots, hosts, target, mode)` returns the two programs with every rejected claim dropped or set to `CheckKept` (§11), the report lines, and two rebuild flags, one per program (user, runtime). `zontan.zt` calls it at the four call sites of stage 4, right after `decide_checks`, and hands its programs to the generator unchanged (P1); the fifth site, `zontan ir --witness`, prints the report under the witness. On a rebuild flag in user mode it runs that program's path again with the lowering passes only (for the runtime, `prepare_runtime` with an empty optimizing list, §11), recomputes what depends on it (`engine_image`'s `hosts`, the roots) and checks both again; a rejection there is an internal error. `ordered(func, block, position, a, b)` answers C2 |
| Modes | End state, from step 10 on (steps 4 to 9 run the checker only when the variable is set, and change nothing it returns into the build): `ZONTAN_SAFE_IR` unset: user mode (degrade, §11). `strict`: the first rejection fails the build, exit 1, the one line of §11. `report`: print every rejection and the summary line, and build as user mode does (degraded, rebuilt where needed). Any other value is a usage error. Strict is set by `tools/verify.sh`, `tests/golden.sh`, `tools/fuzz.zt`, the bench runners and, for its strict pass, the byte-identity runner. A remainder is counted, never rejected |
| Order inside `check` | V1 over every function of both programs first (every later rule reads types and assumes them), then per function liveness, dominators, V2, the claims of §6 (in user mode dropped and tested again until nothing drops), V7, V3, V4 |
| Intervals | Every transfer function and every refinement takes the width `W` as an argument. An exact bound is computed with operations that detect overflow, into `Below`, `At(n)` or `Above` the range of `W`, so `W = 64` and `W = 5` run the same code and nothing in the checker can overflow |
| The 5-bit check | A unit test of `safe_ir.zt`. It tabulates each operation once at `W = 5` (32 x 32 operand pairs) and tests every pair of non-empty intervals (528 intervals, 278,784 pairs per operation) against the minimum and maximum of the table over the rectangle, as §8.3 allows when brute force is too slow; brute force per pair would be about 10^9 steps per operation. Also O3 and O4 and the refinement of §6.2, as §8.3 lists |
| Facts(point) | A reachability search per query over the accepted claims of the block, the O4 steps before the point and O5 for the `min` and `max` values available there; no cap (the 4,096 pairs of `order_facts` are not a rule). Accepted claims are kept per block for the queries of that block |
| Builtin table | One row per name and arity that may occur in a final IR: the body-less declarations of §10's files and of `lib/wasm_host.zt`, the names passes make, `builtin_version`'s renames. Classes from `class-t-review.md`, with the treatments of the table below. A declared name that no final IR can hold (lowered before the generators) gets a row with no target, so V1.13 rejects it where it appears. The two-way test of §10 is a golden job, both directions: every body-less declaration and pass-made name has a row, and every name either code generator dispatches on has a row (read from the dispatch of `codegen.zt` and `wasm_codegen.zt`). It is a Zontan tool, `tools/builtin_rows.zt` (the reading `rows.py` does, ported, since repository tools are written in Zontan), against the table the checker prints from a test entry; `rows.py` is then retired. Each range row has a fixture that runs the builtin on boundary operands (§10). The order test keeps the root, hook and web-entry rows equal in names and order to `stdlib.runtime_roots()`, `ir.tls_hooks()` and `ir.web_entry_names()`; it lives in a test of `zontan.zt`, since `safe_builtins.zt` may not import `stdlib`. One more test prepares the runtime with every root wanted and runs V1.16 over it, so a root row that no suite program needs is still checked |
| `word_rotr`, `funnel_shr` | The template refuses, as an internal build error, an amount that is not an `OInt` inside 1..31 or 1..63. Today's programs build the same bytes; the rows stay class T, because the template now tests the precondition unconditionally. The refusal has no degrade path; only `words.zt` emits these and no user source reaches them, so that is accepted. Not taken: a row property "operand 2 is an `OInt` in 1..31", which would degrade but is a new rule form |
| Wiring | `view_params` written inside `insert_rc` from the list `split_inline_items` returns, so the runtime program, which calls `insert_rc` directly (fact 7), has it too; `decide_checks` keeps the field instead of writing `[]`. `runtime.roots` and the engine's `hosts` list into `check`. A step of its own (3b), before the checker exists. `zontan ir --witness` prints `views` already |
| F7 | Probe first (a map whose value is a struct of 16 fields, an entry removed, the hole read, native and `--guard-heap`). If it reads past `rt.undef`: a layout helper `ir.undef_words(program, runtime)`, the largest field count of a struct or tuple in either program's `value_types` plus one, at least 16, sizes the zero object in both generators, and the `OUndef` row of §4.2 becomes rule-free (the size is a layout helper fact, §13 item 5). If the probe shows no such read, the row stays and the step adds the probe as a fixture only |
| Pass 12 | `forward_list_elements` starts no chain on a list whose root is an `unfilled_list` result (§15, §16 item 6), so the unrolled fill keeps its stores in place |
| V4 producer | `decide_checks` writes `opens`, `tallies` and `rooms` from the final IR, as it writes the other tables: open values forward from each `unfilled_list` through stores and block parameters; for each open block parameter the count and the done parameter that make V4.3 hold on every incoming edge, tried among the block's parameters and constants; rooms from `reserve` and `list_capacity` through `push_at` and block parameters; tallies from `wrapping_sub(len(v), base)` through `push_at` and block parameters; and the three parallel and close
shapes of §9.1: the resume after `OParallel` (V4.10), `region_gather` on an open list (V4.11), and the `take` that
closes an open list. Untrusted, changes no binary. Not taken: the passes record the claims when they emit the shapes, because 25 passes later the value ids are not the same |
| Stage 4's minors (fact 6) | The forwarded read tests `later` on a `CheckTestedAs` entry (step 7); `entry_facts` disappears when C2 asks `ordered`, which reads `Order.strict` (step 11); one helper in `ir.zt` gives the key of a result-less instruction, -1, every producer and generator uses it (the 0 in `codegen.zt` goes), and V1.14 rejects an entry on a result-less instruction (helper step 3b, rule step 4); the generators assert that the later-site search starts at the entry's `later` (step 7) |
| C2 | A step of its own after strict mode: the generator asks `safe_ir.ordered` and `order_facts.zt` is deleted unless `bounds.zt` still needs it apart. `ordered` can answer yes where `order_facts` answered no (the cap, `c + x` steps, `min` and `max` in scope: §5.3.1 risks), so its bar is its own: every byte difference is traced to one of those three and the programs that differ are no slower |
| Candidate forms | A form §15 names as a candidate is added, note and checker together with its soundness argument, when the measurement finds the case in IR; §15 is approved text and orders exactly that. Any other new form, and any weakened rule, goes to the user first |
| Seeds | No refresh, unless the old seeds cannot compile `compiler/` |

Rows the class T review found not total (agent verdicts; the s5-prep thread checks the owed rows by hand and writes
them up; a verdict that changes there changes its row here):

| Rows | What is missing | Stage 5 | Reach (step 0, by reading unless said) |
|---|---|---|---|
| `word_rotr`, `funnel_shr` (native) | the amount's range (fact 3) | template refusal at build time, byte-identical; T | only `words.zt`, constant amounts |
| `swap_item`, `web_read` | bounds are tested; whether the target is writable (static, shared) is not | T for stage 5; writability owed to V6 (§13 item 6 names `swap_item` already; `web_read` added) | `std.native` only |
| `put_range` | as above, and it does not clear the text kind (`forget_text_kind`), so a target marked ASCII keeps the mark over non-ASCII bytes | T for stage 5, writability to V6 (§13 item 6 names it), if step 0 shows every reader of the kind bits (rt.zt around 2071, 2075, 6072; codegen.zt around 2384, 7965) stays inside the length whatever the mark says, written into §13 item 9 as value damage; otherwise R5, with the clear in its fix | `std.native` only; kind-bit argument holds (safe-ir-rules §13 item 9) |
| `task_slots` (F5) | no target of its own: its result is a static list over the live task table, and `poke` or `swap_item` on it rewrites the table | T for stage 5; §13 item 6 says V6 treats the result of `task_slots` as never writable | `std.native` only |
| `sys_fstat`, `sys_terminal`, `sys_recvfrom` | buffer size tested, writability not: the open point "the writable test for primitives that write a whole buffer per call" of part 4's approved plan (§5.1.4), not finished; `sys_fstat` and `sys_terminal` also leave the text kind | stay R2, counted; fixed by the template test (`branch_unless_writable`, and the kind clear) on a branch of their own, like R5's rows; no amendment | `std.native` only |
| `set_timeout`, `close` on `UdpSocket` | the template always takes the `Conn` form; lowering renames the other forms (`lower.zt`) | T; the row has the `Conn` signature only; each renamed name has its own row | user calls, renamed before code generation |
| `ascii_char` | class C | done at stage 4 (§3.1, §8.4, V1.14) | - |
| `char_at` on wasm | an empty chars list sends a byte into a 128-entry table | R4, as before | R4, as before |
| `desktop_replace` (added at step 0; native desktop) | an odd byte length of `units` leaves the action list's next entry 8 bytes short, and stale bytes are read as actions (class-t-review.md §7) | R5 | `std.desktop` only, always two bytes per unit; no user path |
| `seek_char_from` (native, user program) | no inline test, an unbounded backward walk; made only by slice lowering after `seek_char` found a heap offset | R5 | any user slice of a heap non-ASCII text (`closures.zt` slice helper); the start operand is what `seek_char` returned, not a user number |
| `hex_encode`, `base64_encode` | `out` and `data` the same object: the kernel re-reads the raised length and writes past capacity | R5; the s5-prep thread checks the gcm `_append` forms for the same alias | std only (`std.crypto` `hex`, `base64`, `base64_url`; `hex_of` in `tls_cipher.zt`, `tls_x25519.zt`), each on an `out` it has just allocated; a user file cannot import `std.native` (E0204, probed). No alias from user source |
| the 14 `shared_*` protocol builtins (native, user program) | an `Int` operand used as a record or waiter address; only `expand_tasks` makes them, user source cannot (E0247, E0224) | R5, owed to stage 6; `shared_enter`, `shared_discard`, `shared_sleep` keep their V1.15 rows | `expand_tasks` only, from user `Shared[S]` calls; the operands are compiler-made |
| `task_take`, `task_report` (native) | no `TASK_STATE` test before `discard_record` | R5 | `Task` `wait` and `serve_reap`, after `task_join` returned; a second `wait` on one task aborts in `task_join` (probed, seed compiler, optimized and `--no-opt`) |
| `wasm_call`, `wasm_invoke`, `wasm_spawn_test` (host program) | list items of 2^32 or more reach `i32` export parameters unmasked, and the guest adds 64 bits | R5 | `wasm_call`: one caller, `call_export`, masks every item with `low_32`; `wasm_invoke`: one caller, both operands constant; `wasm_spawn_test`: the guest's `spawn_test` import, typed `i32`. So a hostile module reaches no operand above 2^32 through these three unless a guest `i32` register is dirty (not probed); what it does reach is N2 |
| `web_apply` (web) | a text slot's item read as an address inside wasm memory | R5 | `std.web`'s differ only; a page's data sets the text, not the address |

R5 is a new remainder, "found by the class T review": typed by V1.13 (and V1.15 where its row has one), accepted by
name only in the program and target the table gives it (as R1 is "user program on native only"), counted in every
report beside R1 to R4. None of its rows blocks the checker, since none is trusted as T. Each leaves R5 by a template
fix on a branch of its own from main, with its own verify and review and the user's yes, as `write_bytes`, N1 and the
wrapped store did; a fix changes binaries, so none fits inside stage 5's byte-identity bar. Order of those fixes, by
reach (step 0 writes one reach line per row: who can make the call, from what source):

1. `hex_encode` and `base64_encode`: step 0 probed whether user source can make `out` and `data` the same object. It
   cannot (reach column above), so there is no live hole and nothing to fix before step 1.
2. The three `wasm_*` calls, with N2 (export arity unchecked, class T review §3.5, by reading): a hostile guest module
   reaches them.
3. `task_take` and `task_report`, `seek_char_from`, `web_apply`, `desktop_replace`, each after its reach line.
4. The `shared_*` rows with stage 6.

What did block stage 5 was the review itself: `class-t-review.md` is on main (2640be42) with its spot-checks done.

Step 0 results (2026-12-13, tree a6ee11ef, `compiler/` and `lib/` as at 275d408e):

- **Base of the time bars**, Ubuntu host idle, five builds each: self-build 20.16 to 20.20 s (median 20.19), peak
  1,551 MB; hello-world build 0.21 to 0.22 s, peak 45 MB, output 216,360 bytes. Stage 5's share (1.05x) is at most
  21.20 s. The base binary is `~/zt/s5-time/base` on that host, for the interleaved runs of step 13.
- **Counts** since edc5cb05 (the F8 fix changed `pipelines.zt` and `regions.zt`): 7,533 functions, 96,490 blocks,
  about 620,000 instructions, 996,829 value ids, 83,572 builtin sites of 99 names; entries `free` 11,157, `below`
  4,107, `covered` 1,096, `known` 668. The `--parallel-always` column was not counted again.
- **F7** was probed by the prep thread: no field of the hole is read on any target, so step 1 is the probe as a
  fixture. F8 is fixed on main, so step 6 measures the `OParallel` row against the fix. F9 changes no row.

Step 4 results (2026-12-14, tree 382c1d73, macOS host):

- **Builds**: the byte-identity set without its own fuzz programs (880 programs: perf, shapes, golden dirs `ir`,
  `native`, `net`, `parallel`, `capabilities`, `leak`, `builders`, the libraries) plus 1,000 fuzz programs
  (`tools/fuzz.zt` seed 1), each on macos-arm64, linux-arm64 and linux-x86-64 with and without `--no-opt`, plus
  `--parallel-always`, wasm, web pages and engine images: 10,497 builds in report mode, 78 refused by the generators
  as in byte-identity, 10,414 summary lines (opt 5,008, `--no-opt` 5,008, `--parallel-always` 63, wasm 323, web 9,
  engine 3).
- **Rejections**: first run (42aa4b0a) 11,163: V1.12 10,374 (the lead count, checker), V1.16 549 (the form of §15,
  45 of the fuzz programs, optimized only), V1.4 239 (219 `OBytes` on wasm, stale; the other 20 the undef of the F7
  fixture), V1.13 1
  (`task_slots` on wasm). Settled in a8ebc643 (checker, no binary change) and 382c1d73 (F7, the one generator fix, with
  its difference list; `s5-base` moved). Second run (382c1d73): **0** rejected in every build.
- **Kept and proven**, summed over the 10,414 summaries (user and runtime program of each build): opt 2,809,226 kept,
  4,159,535 proven; `--no-opt` 2,307,238 and 3,171,308; `--parallel-always` 17,832 and 32,856; wasm 81,107 and
  123,292; web 2,982 and 5,002; engine 990 and 1,800. Remainder, same sums: R1 107,166 (opt), 1,143
  (`--parallel-always`); R2 276 opt, 276 `--no-opt`; R4 74 (wasm); R5 129,801 opt, 103,803 `--no-opt`, 1,062
  `--parallel-always`, 27 web, 6 engine; R3 0. The self-build: native 18,311 kept, 21,100 proven, R1 2,590, R5 5;
  wasm 17,782 and 17,835, R4 6; 0 rejected. Counts per name are step 13's.
- **Golden in strict mode** (`ZONTAN_SAFE_IR=strict`, native on the macOS host): 1,239 jobs pass, 0 fail; this holds
  the self-build and the dirs the set misses (`tls`, `desktop`, `modules`, `test`, `wasm_build`, `web`) and the
  programs of `bench/perf` and `bench/tasks`. Golden's `--no-opt` compiler and wasm runs are not in strict mode yet
  (step 10 sets the variable in verify).
- **§15's V1 items**, as measured: no edge into block 0 (V1.5, 0 rejected in either run); the `--no-opt` IR passes V1
  on every target; no `TBranch` on a non-`Bool` (V1.5) and no view through `OSelect` (V1.9); no instruction between
  an `OIndex` and its `OTake`: 882 in the self-build, 6,211 over 1,673 programs of the set and the fuzz programs
  (`zontan ir --witness`, optimized native), 0 in the runtime program, each directly after its `OIndex`; V1.16's
  members of `called_from_outside` need the form of §15 (added) and nothing else; both wasm paths (wasm builds and
  engine images) and the gated-parallel IR pass V1; no V1.7 rejection, so the `never` set of §15 does not come back.
  The web fold is V2.1 (step 5).

Step 5 results (2026-12-14, tree 2144cc7e, macOS host):

- **V2** (safe-ir-rules §5) in `safe_ir.zt`: tag sets per value, T1 to T5, pairs, facts dropped at each definition,
  V2.1 and V2.2 (one variant, and each released field a field of that variant); it runs on a function V1 accepted.
  The fixtures of §12 for V2, the else chain of a match, contradicting tests, a select and the closed enums: 46 unit
  tests pass. Byte-identity against `s5-base`: 5619 of 5697 identical, 78 refused by both, 0 different.
- **Measurement**, the 10,497 builds of step 4 in report mode: first run (07ddad05) 75 rejections, V2.1 66 and V2.2
  9, all in the 9 web builds: the web fold of §15. Settled by the checker (2144cc7e, no binary change): closed enums
  (safe-ir-rules §5), whose sets are the variants the program makes, computed from the final IR and the builtin rows.
  Second run: **0** rejected in every build. Golden in strict mode on the macOS host: 1,239 pass, 0 fail. Ubuntu
  verify of 2144cc7e: ok (native and `--no-opt` golden 853, wasm 500, fuzz seeds 1 to 5 0 mismatched).
- **§15's V2 items**, as measured: no `OVariantField` is guarded only by `is_some`, `is_ok`, `is_none` or `is_err`
  (no rejection outside the web fold), so T3 does not read builtins. The six forms, each counted on the self-build
  (6,377 `variant_field` sites in `zontan ir`, 0 rejected) as the V2 rejections that appear when that form alone is
  taken out of the checker: several comparisons on one value 196, a shared leaf 40, a block parameter 27 V2.1 and 7
  V2.2, tag equality 227 and 3, contradicting tests 117, a `make` on every edge 27 and 7 (the same sites as the block
  parameter: every such parameter in the self-build has makes on its edges). Each form is needed; §15's counts (505,
  16, 2, 194, 143, 37) were of another tree and another way of counting, by the guard rather than by removal.

Step 6 results (2026-12-14, tree a87623ea, macOS host):

- **§6 and V7** in `safe_ir.zt` (06d3900c): orders O1 to O6, intervals I1 to I3 with the transfers of §8.2 over a
  width, roots R1 to R4, lengths L1 to L9 with L7 after every function, V7 on `CheckFree` arithmetic and the §8.4
  builtins; reached functions (3fa16147, §6); the 5-bit check of §8.3 (42e90128); 23 fixtures of §12 Facts and V7,
  each with its rule id and an accepted twin (a87623ea): 65 unit tests pass. One producer change, 9b11ea20:
  `decide_checks` writes non-strict orders too (O3, from the false edge of a `<`), and `codegen.zt` `entry_facts`
  reads only the strict ones, since it turns an order into a "values differ" fact. Byte-identity of each against
  `s5-base`: 5619 of 5697 identical, 78 refused by both, 0 different; `s5-base` moved to 9b11ea20.
- **Measurement**, the 10,497 builds of step 4 in report mode: first run (06d3900c) 6,058 rejection lines, I2 6,012
  (the `OParallel` row, below), L7 24 and L5 22 (functions no call reaches, below). Second run (a87623ea): **0**
  rejected in every build. Kept, proven and the remainders are step 4's in every column but wasm: 81,523 kept and
  123,722 proven, the difference being the compiler's own wasm build, whose source is this step's.
- **The 5-bit check**: the 65 unit tests, the check included, run in 0.44 s on macOS and in 2.7 to 3.0 s on the
  Ubuntu host (three runs of a cross-built test binary, the host busy with another job at load 37): under the minute
  of the bar. It proves the transfers and the refinement over W; the result ranges of builtin rows and of
  `OParallel` are template facts, which it does not cover.
- **Functions no call reaches** (§5.3.1 "Left for stage 5"): summed over the builds, 203,720 functions are not
  reached, 83,074 of them with a length claim; none in a `--no-opt` build. Their claims gave the 46 L5 and L7 lines
  of the first run; probes on main cd7f5fb6 found wrong length claims only there (copies left after inlining, units
  whose `parallel` site was dropped), and every live copy keeps its check and aborts correctly. Settled by the
  reached form of §6 (claims of an unreached function are accepted, its calls do not count for L7).
- **A value after an instruction that never completes**: needed, one user site and four of the runtime program; its
  sibling, a point not reached, 5,905 user lines in 2,835 builds; counts in safe-ir-rules §15.
- **The `OParallel` row against F8**: both rows true since the F8 fix; the 6,012 I2 lines were the producer's gap
  (no `limit <= count` order), 0 after 9b11ea20; the row of §8.2 is unchanged (safe-ir-rules §15).
- **Golden in strict mode** on the macOS host: 1,239 pass, 0 fail, after two fixes found by the first run (1,237
  pass): the expected `witness_forms_ir` gains the non-strict orders of 9b11ea20 (read against §6.1 O3: each is the
  false edge of a `<`), and the fixtures build `OArith` through `ir.arithmetic`, as `comparison` does, so `safe_ir.zt`
  keeps its three imports (`builtin_rows` job). **Self-build in strict mode**, macOS, three runs of each interleaved,
  same sources: 47dc6044 8.58 to 8.69 s, this tree 8.93 to 9.06 s, 1.033x by the medians (bar 1.05x). Without
  `ZONTAN_SAFE_IR` the checker does not run.
- **Ubuntu verify** of this tree: ok (native and `--no-opt` golden 853, wasm 500, fuzz seeds 1 to 5 0 mismatched).
- **For step 10**: `record_call_lengths` runs inside the fact rules, which are skipped for a function that already
  has a rejection, so a callee's parameter claim is not compared with that caller's arguments. Strict mode rejects the
  program anyway; degrade mode must check such callees again, or record the calls outside the fact rules.

Step 7 results (2026-12-14, tree 2476fb67, macOS host):

- **V3** (safe-ir-rules §7: V3.K, V3.N, V3.B, V3.C, V3.O, V3.H) and `ordered` in `safe_ir.zt`; 14 V3 fixtures of
  §12 and an `ordered` test: 79 unit tests pass. V3.T has no annotation (V1 requires the `OIndex` shape); V3.W is the
  builtin rows of V1.14. The forwarded read goes through `checked_index`, so a `CheckTestedAs` entry tests `later`;
  both generators fail with an internal error when the later-site search does not start at the entry's `later`.
  Byte-identity against `s5-base`: 5619 of 5697 identical, 78 refused by both, 0 different.
- **Fixture readings**: "width 8 and slack 7" is the limit `n - 6` (room for 7 bytes) rejected and `n - 7` accepted;
  the twin of the "c - x" fixture differs in operand order and constant (`255 - i` against `i - 0`).
- **Measurement**, the 10,497 builds of step 4 in report mode: **0** rejected in every build, V3, V3.H and V1.3
  included, so no pass or producer changed. Kept, proven and the remainders are step 4's in every column but wasm:
  81,587 kept and 123,767 proven, the compiler's own wasm build having this step's source.
- **Accepted accesses by form**, counted by a checker that also reports each acceptance, summed over the same builds:
  V3.B 1,178,837, V3.N 767,456, V3.C 281,508, V3.O 823 (user programs only); the V3.H shape, checked beside the
  form, 5,071. The self-build (native): V3.B 5,358, V3.C 1,090, V3.N 725, V3.O 0, V3.H 1.
- **Golden in strict mode** on the macOS host: 1,239 pass, 0 fail. **Self-build in strict mode**, three runs of each
  interleaved, same sources: 9ea55a4b 8.97 to 9.11 s, this tree 9.02 to 9.31 s, 1.017x by the medians (bar 1.05x).
- **Ubuntu verify** of this tree: ok (native and `--no-opt` golden 853, wasm 500, fuzz seeds 1 to 5 0 mismatched).
- **Clean room**: a search printed about 30 lines of `decide.zt` (`later_access`, `access_of`, the head of
  `operand_problems`) to the builder of the checker. The V3 code was written from §7 before that and matches its
  table; no other forbidden file was opened.
- **For step 11**: `ordered` builds its function's facts again on every call, with no builtin counted as never
  returning (more liveness, so it only says no more often); a per-function form may be wanted.

Step 8 results (2026-12-14, tree 3cae0426, macOS host):

- **V4** (safe-ir-rules §9.1, §9.2: V4.1 to V4.11) in `safe_ir.zt`, run with the fact rules: a rejection in a function
  no call reaches is dropped. 14 V4 fixtures (every §12 V4 fixture and twins: filled map, packed filter, unrolled
  map, parallel map for V4.10, parallel packed filter for V4.11, counted push for V4.6 to V4.8, V4.9 on wasm): 93 unit
  tests pass. Byte-identity against `s5-base`: 5619 of 5697 identical, 78 refused by both, 0 different.
- **V4 is skipped** for a function that already has a rejection (for step 10, degrading).
- **Measurement**, the 10,497 builds of step 4 in report mode, with a checker that also lists each live
  `unfilled_list` and `push_at` site: 3,628 builds have a site, 3,621 have a V4 rejection. `push_at`: 37,173 sites,
  all rejected V4.8 (no room claim). `unfilled_list`: 17,709 sites, 17,681 rejected V4.4 (no fill claim), 28
  accepted. No V4.1, V4.3 or V4.11 line. The counts are of user programs.
- **The 28 accepted sites** need no claim: each is the unrolled map (filled through `set_index`) or a list of constant
  length 0. In the default native build a map of 3 items over `three` is the parallel form, not the unrolled one
  (`zontan ir` without flags shows it unrolled).
- **Golden** on the macOS host, without strict mode (strict rejects until step 9): 1,239 pass, 0 fail.
- **Ubuntu verify** of this tree: ok (native and `--no-opt` golden 853, wasm 500, fuzz seeds 1 to 5 0 mismatched).

Step 9 results (2026-12-14, trees 68de0654 and this commit, macOS host):

- **The V4 producer** in `decide.zt` (safe-ir-rules §16 item 5): `fill_witness`, called from `witness_of`, writes
  `opens`, `rooms` and `tallies`, only for a function with an `unfilled_list` or a `push_at`. Opens: candidate fills
  for each list parameter, chosen in reverse postorder from forward edges (counts: the arriving count, then `Int`
  parameters; dones: `Int` parameters, then the lowest constant), then every edge checked and the failing candidates
  dropped until none fails, a greatest fixed point. Rooms from `reserve` with `list_capacity`, from `push_at` and
  through block parameters; tallies direct, through `push_at` (the `+ 1` of the base, an edge argument preferred) and
  through block parameters. A constant done 0 is a true weak claim, written where nothing better holds. 7 producer
  tests (filled map, packed filter, unrolled map, parallel map, parallel packed filter, counted loop, counted loop of
  step 2); 11 decide tests pass.
- **First measurement**, the 10,497 builds in report mode, producer only: 10 V4 lines in 6 builds, all `V4.4:
  take(..)` in `filter_each` on `--target wasm` (before the producer: 37,173 V4.8 and 17,681 V4.4 lines). None in a
  native build, default or `--parallel-always`.
- **The unrolled packed filter** (safe-ir-rules §9.1, §15): the 10 lines are a filter over a list of constant length
  where the site has no parallel unit. Pass 12 cannot change (the byte-identity bar) and no claim helps (one block, no
  parameter), so the note and the checker gained the form, in two parts where §15 had named one: a store that advances
  no reading gives the reading `(i, 1)` when `i <= d + c` holds at the store (V4.2), and `take(u, k)` also passes by
  the third test of V4.3 (V4.5). Soundness rests on the store's own access check and on the `take` template's clamp
  to `[0, len]`, read in `codegen.zt` and `wasm_codegen.zt`. One fixture with its twin (3 items, steps in `[0, 1]`,
  accepted; steps in `[0, 2]`, V4.4); each of two checker mutants (no stepped test; no store reading) fails the
  accepted twin. 94 unit tests pass.
- **Second measurement**, same builds, with the form and again on the final tree (after the producer fix below): 0
  rejection lines, 0 summaries with a rejection, 10,414 summaries as before; 78 builds fail on both sides as before.
- **Golden `witness_forms`** gains `doubled` and `evens` (a map and a filter over a list of unknown length),
  `three_mapped` (a map over a 3-item literal), `thirds_of_four` (the unrolled packed filter) and `squares` (a counted
  push loop); the fill helpers `map_each` and `filter_each` (and `range_map`) join the name filter of `tests/golden.sh`
  and `tools/mutants/decide_cases.sh`, and a second `zontan ir --witness --parallel-always` run is appended for the
  parallel map and the parallel packed filter. Read by hand against §9.1 and §9.2. Report builds of the program: 0
  rejected on native default, `--parallel-always`, `--no-opt` and wasm.
- **A producer gap the measurement missed.** The first strict golden failed 5 jobs: V4.8 in `useful` and
  `specialize` (`exhaustive.zt`), `site_table` (`zontan.zt`) and `plan_square`, all in builds of compiler modules
  (`zontan test compiler/*.zt`, `tests/errors`). The set of 10,497 builds holds the compiler only for wasm, where
  `push_at` needs no claim (V4.9), so no native build of these functions was measured. Cause: `direct_tallies` took a
  range count over the built list after the loop, `wrapping_sub(len(v), 0)`, as the direct tally of the loop head's
  list parameter `v`, so the edge tally was never chosen and the `at` of the push was no `wrapping_add` of the claim.
  Fix: a direct tally is written only for a value defined by an instruction (the `reserve` result), never for a block
  parameter, whose tally comes from its edges; one producer test (12 decide tests pass), which fails without the fix.
  The native self-build in report mode, default and `--parallel-always`: 0 rejected.
- **Byte-identity** against `s5-base` (`ZT_BI_GOLDEN=1`), final tree: 5619 of 5697 identical, 78 refused by both, 0 different (the same before the producer fix).
- **Golden** on the macOS host: 1,239 pass, 0 fail; strict (`ZONTAN_SAFE_IR=strict`): 1,239 pass, 0 fail, no safe-ir line (the first time strict passes; before the fix, 1,234 and 5).
- **Ubuntu verify** of the final tree: ok (native and `--no-opt` golden 853, wasm 500, fuzz seeds 1 to 5 0 mismatched).

Step 10 results (2026-12-15, tree f3cffa23, macOS host):

- **Rebase.** `memsafe-s5` was rebased onto main 2f502975 (stage 7 and its mutation follow-up) before the step's code;
  the conflicts were both sides adding code (golden job lists, `inst_code`, `native_binary`). Step 9 is now 3267c9aa,
  and `s5-base` moved there (the old base is kept beside it). main already sets `ZONTAN_SAFE_IR=strict` in
  `tests/golden.sh`, `tools/verify.sh`, `tools/fuzz.sh` and the bench runners, so strict needed no new edit.
- **The degrade, as built** (safe-ir-rules §11). Unset `ZONTAN_SAFE_IR` is user mode. `check` settles each program:
  strict checks once; user and report modes drop the rejected claim and check again until nothing is rejected. A
  rejected V7 or V3 entry (not V3.H) becomes kept; an I rejection widens the interval to the full range; R makes the
  value its own root; L8 drops the result length, other L rules the length; O1 and O2 drop the order at the position
  the rejection names (`Rejection.claim`). V1, V2, V3.H and V4 ask for the rebuild. A round whose rejection lines equal
  the previous round's counts as a rebuild, so a drop that removes nothing cannot hang the compiler (a hand mutation
  showed it would). 6 degrade unit tests on `Func` values (100 in `safe_ir.zt`); each of two hand mutations of
  `drop_claim` fails one.
- **The rebuild path.** `BuildPath` (native, wasm, engine image) and `safe_prepared` give every call site one loop: on
  a rebuild flag the program is prepared again through the lowering passes only, and the runtime through
  `prepare_runtime` with an empty optimizing list; the rebuilt program is checked again, and a rejection there, or a
  rebuild asked of a program already plain, is an internal error. Web rebuilds from the program before the
  unmade-variant fold. The build prints `note: the optimizer's output failed the safety check (<rule> in <name>);
  built without optimization`. `ZONTAN_SAFE_IR_REBUILD=all` forces both rebuilds, without the note, for tests; any
  other value is a usage error. Golden job `safe_ir_rebuild` (`tests/native/rebuild_sum.zt`): one forced case per call
  site (native, wasm, engine image, web); each output is right, each binary differs from the unforced build, and the
  forced native and web builds equal forced `--no-opt`.
- **Byte-identity** against `s5-base` (`ZT_BI_GOLDEN=1`), user mode (`ZONTAN_SAFE_IR` unset): 5647 of 5725 identical,
  78 refused by both, 0 different. Strict (`ZONTAN_SAFE_IR=strict`): 5647 of 5725 identical, 78 refused by both, 0
  different, no `safe-ir:` or note line in any build log.
- **Forced golden** (`ZONTAN_SAFE_IR_REBUILD=all`, strict): 1,247 pass, 11 fail; no `safe-ir:` line and no internal
  error, so the plain user programs and the plain runtime pass V1 to V7 with zero rejections. The 11 read optimizer
  output, which the variable replaces with the plain build: `safe_ir_rebuild` (forced against unforced, the same under
  the variable), `witness_forms_ir` (IR text), `safe_limit_checks` (`lcs` has 11 bounds branches plain, 20
  optimized), and the eight `constant_time_*` jobs (they read `zontan ir --branches` of `std.tls_*`). Four of those
  eight differ only by more `ok` lines (functions the optimizer inlines: x25519, x25519_x64, aead, aead_x64).
- **Finding: a degraded build loses the constant-time promise.** In the other four, the plain IR fails
  `tests/tls/constant_time.zt`, where the optimized IR passes: `std.tls_ec` `complete_add` and `complete_dbl` (a
  secret reaches `take`, 77 lines: field reads of tuples the optimizer replaces by scalars), `std.tls_keys`
  `words32` and `words32_le` (a secret passed to the runtime `int_bytes_problem`, a check the optimizer removes),
  `std.tls_rsa` and `rsa_x64` (checked arithmetic and signed comparison on full-width words in 8 functions, made
  wrapping or removed by range facts). The results are the same; the timing is not. The promise of the crypto modules
  is a promise about optimized code, and the rebuild prepares the whole program plain. No build in the measurements
  degrades (0 rejected over the byte-identity set, golden and the self-build), and a degraded build says so, but a
  TLS program that degrades would run with secret-dependent branches. Settled before the merge as a step of its own
  (10b): in user mode, a rebuild of a program that reaches a function `constant_time.zt` checks stops the build
  with the rejection, as strict mode does, instead of building plain; a golden case forces it.
- **Ubuntu verify** of f3cffa23: ok (native and `--no-opt` golden 868, wasm golden 506, wasm fixed point seed-native ==
  stage2, fuzz seeds 1 to 5 0 mismatched).
- **Docker arm64**: ok (native and `--no-opt` golden 1,259, wasm golden 506, wasm fixed point seed-native == stage2, fuzz seeds 1 to 5 0 mismatched). **`--mac`**: ok (native golden strict 1,269, `--no-opt` 1,259, wasm golden 506, wasm fixed point, the desktop runs).


Step 10b results (2026-12-15, macOS host):

- **The rule** (safe-ir-rules §11, "The constant-time stop"). Before a build is built again (the user program or the
  runtime, asked by a rejection or by `ZONTAN_SAFE_IR_REBUILD=all`), `safe_prepared` looks at the program as lowered,
  before any optimizing pass. If a function there comes from a module whose functions `tests/tls/constant_time.zt`
  checks (`std.tls_ec`, `std.tls_ec_curves`, `std.tls_cipher`, `std.tls_keys`, `std.tls_rsa`, `std.tls_x25519`,
  `std.tls_f25519`), the build stops in every mode with exit code 1. It prints the rejection line that asked for the
  rebuild (unless report mode already printed it), then `safe-ir: not built: a build without optimization would break
  the constant-time promise of <module> (<function>)`. A function belongs to the module when its source file is that
  module's std body, so a writer's file of the same name does not count, and only reached functions count. The
  runtime rebuild is in the rule because `constant_time.zt` passes secrets to four reviewed runtime functions. A
  `--no-opt` build does not stop: it was plain from the start and carries no promise. Only the rebuild path runs the
  look, so a build that is not built again costs nothing.
- **Golden job `constant_time_stop`** (fixtures `tests/native/crypto_constant_time_seal.zt`, AES-GCM through `std.crypto`,
  and `tests/native/crypto_constant_time_hash.zt`, `sha256` only). It holds `constant_time_modules` in `zontan.zt` equal to
  the `lib/std/tls_*.zt` files `constant_time.zt` reads (an empty list fails). It also checks that, under
  `ZONTAN_SAFE_IR_REBUILD=all` in user mode and in strict mode, the seal program stops with the line above and leaves
  no binary, while the hash program and the seal program with `--no-opt` build and print the right output.
  `safe_ir_rebuild` passes unchanged, and so do the 17 `zontan.zt` unit tests. The stop path printing a real rejection
  line has no test: no program degrades, and a forced rebuild has no rejection.
- **Forced golden changes.** Under `ZONTAN_SAFE_IR_REBUILD=all`, the `constant_time_*` jobs now stop at
  `zontan ir --branches`, before `constant_time.zt` runs, and so do their other runs on `std.tls_*`. `zontan ir --passes 0`
  still prints the lowered IR of a TLS module. The branch report of the plain build, used for the step 10 finding,
  can no longer be printed for these modules.
- **Byte-identity** against `s5-base` (`ZT_BI_GOLDEN=1`, user mode): 5,659 of 5,739 identical, 80 refused by both, 0
  different. The 14 added builds are the two new fixtures. The 2 added refusals are their wasm builds: std.crypto is
  not supported on wasm. The fixtures carry the `crypto_` prefix for that reason: the wasm target skips `crypto*`
  in `tests/native`, and `engine_skipped` now skips `crypto_*`, which equals its old list of the four crypto fixtures.
  The byte-identity run built them under their first names, `constant_time_*`; only the module name changed after it.
- **Ubuntu verify**: ok. Native and `--no-opt` golden 871, wasm golden 506, wasm fixed point seed-native == stage2,
  fuzz seeds 1 to 5 with 0 mismatched. The first run failed the two fixtures on wasm, before the rename.

Step 11 results (2026-12-15, macOS host):

- **The change** (decision C2). Store-to-load forwarding in `codegen.zt` keeps a remembered item across an
  `OSetIndex` on the same list when `safe_ir.ordered_at` answers yes for the two indexes, at the `OSetIndex`'s position
  (its own step not yet counted, as before). `safe_ir.order_view` is built once per function that holds an `OIndex`;
  `ordered(func, ...)` is the same query on a view built for one call. Gone from `codegen.zt`: `entry_facts`, the
  `FuncGen.facts` field (written at every instruction, read nowhere) and the `order_facts` import.
- **`order_facts.zt` stays.** `bounds.zt` builds the `orders` claims with its closure (`transitive`, `across`,
  `learn_step`, the 4,096 cap) and `decide.zt` reads `bounds_pairs`; neither use is a code generator decision.
- **Byte-identity** against `s5-base` (`ZT_BI_GOLDEN=1`, user mode): 5,659 of 5,739 identical, 80 refused by both, 0
  different. None of the three causes of decision C2 (the cap, `c + x` steps, `min` and `max`) shows in the set, so
  there is no program to A/B.
- **Reach.** The set does not test the yes answer: a probe compiler whose `ordered_at` always answers no also builds
  the self-build and every `bench/perf` program byte for byte. Forwarding keeps only an item in a home that is not a
  scratch register, and an `OSetIndex` drops the scratch-homed ones, so the stored value must live across a later
  call with no call between the store and the read. A probe with such values (`ys[i] = v`, `ys[i + 1] = w`, then
  `spin(ys[i])` with `v` used after the call; and the same under `if i < j` with `ys[j]`) builds differently with the
  always-no compiler and byte for byte the same with the step 10b compiler, for each function alone: the O4 step and
  the witness order both answer yes where `order_facts` did. It is not a fixture: the output does not show the
  difference. An always-no `ordered` fails the `ordered` asserts of the `safe_ir.zt` unit tests, which hold yes
  cases for a claimed order and for a step; an always-yes one is in step 12's table.
- **Compile time.** Self-build, step 10b compiler and step 11 compiler alternated 6 times: 9.48 to 9.62 s and 9.48
  to 9.66 s, same output binary; step 11 costs nothing measurable. Both are about 1.05x the `s5-base` compiler (9.1 to
  9.3 s, load 5 to 6), which comes from steps 10 and 10b; step 13's time bar measures it under its own conditions.
- **Ubuntu verify**: ok. Bootstrap stage2 == stage3, native and `--no-opt` golden 871, wasm golden 506, wasm fixed
  point seed-native == stage2, fuzz seeds 1 to 5 with 0 mismatched.


Step 12 results (2026-12-15, macOS host for the checker half, Ubuntu host for the producer half):

- **Checker mutation**: `tools/mutants/safe_ir.jsonl`, 192 mutants: 116 drops (one per reject site of `safe_ir.zt`),
  75 hand mutants (comparisons, branch edges, skipped incoming edges, slack and width, interval transfers, the driver,
  rows) and `driver_strict_passes`. 191 killed, 188 by `safe_ir_unit` and 3 by `safe_builtins_unit`. 148 `safe_ir`
  unit tests and 4 `safe_builtins` tests.
- **The one survivor, `unreached_either_side`, is equivalent.** `refined_span` is the claim met with the bounds of the
  order closure built on the claims. An empty high side y needs a lower link l, and then refined(l) meets y's claim or
  a later upper claim and is empty too, with l the low side of its order; or it needs an upper link, and then y is the
  low side of that order. An empty claim gives an empty bound. So every empty high side implies an empty low side in
  the same point, and testing either side is testing both.
- **Fixtures the drops asked for.** 60 drops survived the first run. Some tests used `only(...)` and another site of
  the same rule fired; for others no test reached the site: dead instructions after an exit, results of unreached
  functions, entry rows past their tables, rows with a function operand past the operands. New helpers
  `rejected_once`, `facts_once` and `view_once` assert the exact list. Three sites are reached only with fabricated
  rows (`with_fn_operands`, `with_free_form`): V1.15's operand past the operands, a `SignatureShape` that is not
  `PFn`, and V7's "drops no value test". `covered_le_for_lt` accepts only safe programs but goes past V3.C's written
  `a < e`, so a test pins it to the rule. `covered_other_kind` and `tested_later_not_int` show only beside another
  rejection (R1, O1); the exact list pins them. The V2 join mutants needed the `Some` edge first in reverse post
  order; the else edge comes first, so the tests use `!=`.
- **The driver.** `fails_build` moved from `zontan.zt` into `safe_ir.zt` (mutant `driver_strict_passes`), and
  `ir.bare_program` builds a program for the tests; driver tests go through `check()` in strict and user mode and
  through a runtime program. Byte-identity of this compiler change against `s5-base` (`ZT_BI_GOLDEN=1`): 5,659 of
  5,739 identical, 80 refused by both, 0 different. Ubuntu verify ok: bootstrap stage2 == stage3, native and
  `--no-opt` golden 871, wasm golden 506, wasm fixed point, fuzz seeds 1 to 5 with 0 mismatched.
- **Producer mutation**: `tools/mutants/producers.jsonl`, 61 mutants: stage 4's producer mutants ported, the operand
  mutants, `bounds.zt` provers, `pipelines.zt`, `counted_push.zt`, `compare_trees.zt` and the V4 producer. The case
  script (`regalloc_cases.sh` with `ZT_CASE_REJECTION=safe-ir:`) builds the fixed set in strict mode, optimized and
  `--no-opt`, with every `tests/native` program and the compiler for wasm (`ZT_CASE_WASM=1`). First run (Ubuntu host,
  80 minutes): 41 rejected in strict mode, 5 killed by `decide_unit`, 2 by `bounds_unit`, 2 by `forms`, 5 by `bytes`,
  2 by wrong output, 1 stillborn, 3 survived. `decide.jsonl`'s codegen mutants are left out: the checker reads IR
  claims only. `decide.jsonl` itself is stale (four of its old texts moved), a stage 4 record, not fixed.
- **The two wrong outputs are no checker gap.** `later_search_index_as_span` and `later_search_skips_one` change
  `decide.zt`'s `later_access`, which only picks the abort site for codegen's `CheckTestedAs`. With either mutant
  codegen's `later_site` stops the build loudly (`unreachable: a tested_as entry in main b2 names v39, and the
  later-site search does not start there`, on `abort_ordered_first`, optimized and `--no-opt`). The case script
  counts a failed build as a wrong output, because its stop pattern matches only `unreachable: .*safe-ir:`.
- **Killed only by a unit, forms or bytes job** (each weakens a claim, the safe direction: a test the checker would
  accept anyway): `drop_known`, `drop_below` (forms), `drop_covered`, `drop_arith_free`, `forwarded_covered_kept`
  (`decide_unit`), `drop_ascii_free`, `drop_byte_value_free`, `drop_neg_free`, `drop_bytes_literal_free`,
  `drop_int_bytes_free` (bytes). Two `decide_unit` kills make a V4 claim wrong rather than weaker:
  `v4_constant_done_one_more` and `v4_tally_any_step`. The fixed set holds no program where the wrong claim appears:
  in user mode neither rebuilds a program.
- **`bounds_unit` only**: `prover_call_cannot_abort` counts an `OCall` as cannot-abort in `cannot_abort`, which
  `later_index` uses to pair a check with a later one across the call. That is effect order, not a memory claim, and
  the checker does not read it. Fixture `tests/native/abort_call_between_reads.zt`: under the mutant its `--no-opt`
  build loses the line printed before the abort; optimized, the call is inlined and the print stops the pairing.
  `prover_non_negative_from_minus_two` is a wrong memory claim the fixed set never reached. Fixture
  `tests/native/abort_above_minus_two.zt`: under the mutant strict mode rejects its optimized build
  (`V3.N: a known entry: v7 in -1..2, outside 0..2`).
- **The three survivors.** `prover_span_one_more` (`span_proof`'s constant position `known - reach`) and
  `prover_below_limit_inclusive` (`index_checks_below` over `0..limit`) live in provers whose only callers are the
  `put_*` builtins and `ascii_char`, std.native names that only std bodies reach (`check.zt`), so no user program
  reaches their constant and edge cases. The fixtures are `bounds.zt` unit tests: "a value is below a limit only when
  its largest value is one less than the limit", and an assert in "a put at a constant offset" (a put of width 8 at
  offset 8 keeps its check). `v4_room_through_any_push` gives a `push_at` the room of its limit when its list has no
  such room. `counted_push.zt` emits a `push_at` only on the list whose reserve its limit reads, so no compiled
  program holds the mismatch; the fixture is a `decide.zt` unit test, "a push_at keeps a room only when its list has
  that room", on fabricated IR.
- **The stillborn mutant** `compare_tree_one_variant_wide` named `OpLe`; the operator is `OpLtEq`. Spec fixed.
- **Rerun of the six** against the new fixtures (Ubuntu host): all killed. `prover_span_one_more` and
  `prover_below_limit_inclusive` by `bounds_unit` (28 passed, 1 failed), `v4_room_through_any_push` by `decide_unit`
  (12 passed, 1 failed), `prover_non_negative_from_minus_two` rejected in strict mode by `abort_above_minus_two`
  (optimized and wasm), `prover_call_cannot_abort` by the wrong output of `abort_call_between_reads` under `--no-opt`,
  and `compare_tree_one_variant_wide` rejected in strict mode by the self-build, native and wasm (`V2.1: variant 2
  read from v24, which may be variant 3`). So of the 61, no producer mutant survives; the ones that make a memory
  claim wrong are rejected in strict mode or reached only by a unit job, as listed above.
- **User mode** (`tools/mutants/producers_user.jsonl`, the 7 V4 mutants): every program prints the right output.
  Rebuilt with the note line of §11: `v4_rooms_unchecked` (9 programs), `v4_fills_unchecked` (6),
  `v4_direct_tally_swapped` (most of the set), `v4_tallies_unchecked` (9). For `v4_rooms_unchecked`,
  `v4_direct_tally_swapped` and `v4_tallies_unchecked`, the optimized builds of `crypto` and
  `crypto_constant_time_seal` stop with step 10b's constant-time line, a loud stop. No rebuild for
  `v4_constant_done_one_more`, `v4_room_through_any_push` and `v4_tally_any_step`: no wrong claim on the set.
- **Script limits, not fixed**: the failed-build count above, and `build_wasm` in `regalloc_cases.sh` marks a
  crashed wasm build that no rejection stopped as ok.
- **Ubuntu verify** with the new fixtures: ok. Bootstrap stage2 == stage3, native and `--no-opt` golden 873 (871 and
  the two fixtures), wasm golden 508, wasm fixed point seed-native == stage2, fuzz seeds 1 to 5 with 0 mismatched.

Step 13 results, part 1 (2026-12-15, Ubuntu host, tree f631c5ec):

- **Time bar: missed.** Same sources for every compiler (`compiler/` and `lib/` as at 275d408e, step 0's), six
  configurations rotated per round: step 0's base, main 2f502975 (this branch's base, stage 7 included) and f631c5ec,
  each in user and strict mode, each built on that host by bootstrap (stage2 == stage3). Rounds 1 to 3 ran on an idle
  host (load at most 1.06, the last two runs of round 3 at 1.4 and 1.6); from round 4 another session's verify loaded
  the host to 4, then 40, and those rounds are dropped. Self-build, seconds: base 20.20 to 20.64 (median 20.25 over its
  five clean runs; it has no checker, so its modes are one), main 20.29 to 20.38 (user median 20.30, strict 20.31),
  f631c5ec 21.58 to 21.62 in user mode (median 21.59) and 21.60 to 21.69 in strict mode (median 21.60). Stage 5's
  share, f631c5ec against main: **1.064x in both modes** (bar 1.05x, 21.32 s against this run's main); against step
  0's base (20.19 s, bar 21.20 s) 1.069x, stage 7's 1.011x included. The slowest main run is 1.2 s below the fastest
  f631c5ec run.
- **Peak**: base 1,550 MB, main 1,552 MB, f631c5ec 1,572 to 1,574 MB (+21 MB, +1.4%). Every self-build wrote 37,152,208
  bytes.
- **Hello-world**: 0.21 to 0.23 s for every compiler (f631c5ec 0.22 to 0.23, main 0.21 to 0.22, base 0.21); peak
  44.1 MB base, 45.0 MB main, 46.9 MB f631c5ec; output 216,360 bytes for all.
- **By name in the report.** The summary line of report mode now ends `; by name <name> <count>, ...` (safe-ir-rules
  §11), for the per-name remainder counts this step records; a unit test pins it. Byte-identity of that compiler
  against `s5-base` (`ZT_BI_GOLDEN=1`): 5,673 of 5,753 identical, 80 refused by both, 0 different.
- **safe-ir-rules amended** as row 13 orders: R5 in §1, §10 (the remainder table as built: R2 three `sys_*` rows,
  R3 none, R4 `char_at` on wasm, R5 24 rows), §11 (the summary line), §13 (items 5, 6, 7 and a new item 10), §14 (F7's
  status, F11) and §16 item 4; `OUndef` (§4.2) as F7's fix built it; §15's first measurements written as measured. The
  forms the steps added were already in the note with their soundness arguments (V1.16, closed enums, reached
  functions, empty intervals, the unrolled packed filter).
- **Remainder by name**, report mode over the byte-identity set and 1,000 fuzz programs (10,553 builds, 80 refused by
  the generators as before, 10,468 summaries, **0 rejected**), summed over the user and runtime program of each build;
  columns opt, `--no-opt`, `--parallel-always`, wasm, web, engine. R1: `unit_store` 35,724, 0, 252; `unit_move`
  15,780, 0, 297; `region_end`, `region_total`, `unit_record` 10,350, 0, 102 each; `region_filled` 7,893, 0, 150;
  `region_gather` 4,782, 0, 30; `region_high`, `region_low` 4,533, 0, 45 each; `region_adopt` 2,961, 0, 18. R2:
  `sys_recvfrom` 213, 213; `sys_fstat` 54, 54; `sys_terminal` 9, 9. R4: `char_at` 74 (wasm). R5: `shared_set_root`
  20,877, 16,482, 60; `shared_enter` 17,316, 16,482, 129; `shared_unlock` 12,513, 11,985, 117; `shared_root` 11,766,
  9,090, 48; `shared_lock` 9,618, 9,090, 117; `shared_wait_step` 7,467, 5,112; `shared_wait_keep` 6,858, 5,112;
  `shared_wait_take` 5,790, 5,790; `shared_discard` 5,190, 4,824, 12; `task_report` and `task_take` 6,084, 2,883, 273
  each; `shared_pass` 3,864, 3,903; `shared_deliver` 4,410, 2,322; `shared_sleep` 2,895, 2,895; `base64_encode` 3,255,
  1,392; `hex_encode` 2,808, 1,053; `seek_char_from` 1,908, 1,908, 27; `shared_wait_reply` 1,080, 573;
  `shared_made_here` 30, 30, 6; `web_apply` 27 (web); `wasm_invoke`, `wasm_spawn_test` 3 each (engine). No site of
  `desktop_replace` or `wasm_call` (no desktop program and no `call_export` in the set). Per-name table:
  `~/.cache/zontan-native/measure-s5-step13/by_name.txt`.
- **Self-build** in report mode (macOS): 19,633 kept, 22,704 proven, R1 2,894 (`unit_store` 858, `unit_move` 756,
  `region_filled` 383, `region_end`, `region_total`, `unit_record` 204 each, `region_gather` 178, `region_adopt` 91,
  `region_high`, `region_low` 8 each), R5 5 (`seek_char_from`); the compiler for wasm R4 6 (`char_at`). The plan's
  bar line "the self-build alone holds no `region_*` ... site" is wrong for `region_*`: the compiler's gated parallel
  maps make R1 sites; no `shared_*`, `task_*`, `sys_*` or `wasm_*` site, as the line says. Golden's own dirs that the
  set misses (`tls`, `desktop`, `modules`, `test`, `wasm_build`, `web`) are not in these counts.
- Open for the user: the time bar (the plan's measures if it misses: profile first, then cached refined intervals per
  block, the per-block order closure kept; skipping functions is not open, P2), then the note as built and §7 row 5.
  **Decided 2026-12-15 (path A): tune the checker before the merge**, until stage 5's share is at most 1.05x.

Step 13 results, part 2 (2026-12-16, the tuning: macOS host for the changes, Ubuntu host for the bar):

- **The tuning** (`safe_ir.zt`, `bounds.zt`), each change giving the same answers, so no new form and no amendment of
  safe-ir-rules. `derives` stops its search once the goal is reached with the strictness asked (the best only grows);
  `links_of` walks a block's orders and its edge facts without joining them; struct field types and the type
  problems of non-generic ADTs are cached per ADT. `order_rules` first asks whether the claim is stated in the source
  block's orders or edge facts with enough strictness, and only then searches: an instrumented build counted 380,856
  claim edges in the self-build (user and runtime program), 375,521 of them stated (98.6%), about 7.8 orders and 4.2
  claims per source block. Each arrival's end point and edge arguments are built once per block, with claims still
  the outer loop, so the rejections come in the same order. `at_most_bounds` and `tag_fixpoint` visit a block only
  when its entry, or an arrival's exit, changed since the last visit (the skipped visits were no-ops). The checker
  filters its rows once for the target and for user or runtime program, prefilters the names that can never return,
  and caches the payload types of non-generic enums. Tried and dropped: a per-block order index in the fact view (it
  cost as much as it saved). The plan's cached refined intervals were not needed.
- **Instructions retired** on the macOS host (self-build of the 275d408e sources, three rounds; the Mac's wall time is
  noisy under other load), against main 2f502975: f631c5ec 1.1056x, the first tuning 1.0839x, the final tree 1.0622x.
- **Time bar: met.** Ubuntu host, same sources and method as part 1 (main 2f502975, f631c5ec and the tuned tree, each
  bootstrapped on that host with stage2 == stage3, in user and strict mode, rotated per round, a round started only at
  load below 1.0): four rounds, every run at load at most 1.14, none dropped. Self-build, seconds: main 20.24 to
  20.32 (median 20.255 in both modes), f631c5ec median 21.595 user and 21.57 strict, the tuned tree 21.10 to 21.15
  (median 21.115 user, 21.135 strict). Stage 5's share: **1.042x user, 1.043x strict** (bar 1.05x; f631c5ec 1.066x in
  this run). Against step 0's base (20.19 s, bar 21.20 s): 1.046x and 1.047x, stage 7's 1.011x included.
- **Peak**: main 1,553 MB, the tuned tree 1,572.6 to 1,573.5 MB (+20 MB, +1.3%), f631c5ec 1,574 MB. **Hello-world**:
  tuned 0.22 to 0.23 s, main 0.21 to 0.22 s, f631c5ec 0.22 to 0.23 s; peak 46.6 to 46.9 MB tuned, 46.5 to 47.1 MB
  main; every hello-world binary prints the same.
- **Byte-identity** of the tuned tree against `s5-base` (`ZT_BI_GOLDEN=1`): 5,673 of 5,753 identical, 80 refused by
  both, 0 different. Unit tests: `safe_ir` 149, `bounds` 29, `decide` 13, `safe_builtins` 4, all pass.

Stage 5 closed (step 13, 2026-12-16). As built it is the plan above with these differences: the checker needed the
forms its steps added to safe-ir-rules, each with its soundness argument (V1.16's `called_from_outside`, closed enums,
reached functions, empty intervals, the unrolled packed filter); three producer changes: F7's fix (step 4, the one
change to binaries, with its difference list), the non-strict orders (step 6) and the V4 producer (step 9); the
constant-time stop of step 10b, which the plan did not have; C2 asks `safe_ir.ordered_at` but `order_facts.zt` stays,
for `bounds.zt` and `decide.zt`; and the time bar needed the tuning of part 2. The bars:

- **Zero rejections in strict mode**: met. The self-build, golden (native, `--no-opt` and wasm on the Ubuntu host,
  Docker arm64 and `--mac`, step 10 on), `bench/perf`, `bench/shapes`, `bench/tasks`, 1,000 fuzz programs and the
  byte-identity set: 0 rejected after steps 4 to 9 settled what the first runs found (V1.12, V1.16, the web fold,
  I2 on `OParallel`, unreached functions, `filter_each` on wasm, `direct_tallies`).
- **Byte-identical binaries**: met, 0 different at every step against `s5-base`; at the end 5,673 of 5,753 builds
  identical, 80 refused by both. `s5-base` moved for F7 (step 4), the non-strict orders (step 6) and the rebase
  onto 2f502975 (step 10).
- **Self-build time**: met after the tuning, 1.042x user and 1.043x strict (1.064x before); peak +20 MB;
  hello-world 0.22 to 0.23 s against 0.21 to 0.22 s.
- **Fixtures**: met; 149 `safe_ir` unit tests (155 after the merge review, 2026-12-17), each §12 clause rejected with exactly its rule id and an accepted twin;
  the 5-bit check in 0.44 s on macOS and 2.7 to 3.0 s on the Ubuntu host.
- **Mutation**: met. Checker 192 mutants, 191 killed, the survivor `unreached_either_side` equivalent (step 12);
  after the merge review (2026-12-17): 210 mutants, 208 killed, the two survivors equivalent (below); producers 61,
  none survives after the fixtures step 12 added, and the one added in the merge review, `at_most_skip_never_wakes`, is killed; the 7 V4 mutants in user mode give right output.
- **Imports**: met, `safe_ir.zt` imports `types`, `ir` and `safe_builtins`; `safe_builtins.zt` only `types`.
- **No seed refresh**: met, `bootstrap/` unchanged since 2f502975.

Merge review fixes (2026-12-17; one review agent, top tier, on the branch rebased onto main 35327178). Six findings:

1. An enum-typed `OUndef` was unbounded: its width is now 1 + the payload count of the widest variant, in
   `ir.widest_undef` and in the checker's own count (safe-ir-rules §4.2, row `OUndef`); fixtures `Brim` (14 payload
   fields, accepted) and `Over` (15, rejected, accepted when sized).
2. Four checker mutants pointed at code the step 13 tuning had changed: re-pointed under the same names; 18 new checker
   mutants for the tuned code and the enum bound, one producer mutant for `at_most_bounds`' skip. Run: 208 of 210
   checker mutants killed. Five survivors got a unit test each (`states` with either end unchecked, the goal search
   stopping at a plain link, `usable_rows` ignoring the program, a parameterless ADT left unchecked or its failure
   forgotten); two are equivalent: `unreached_either_side` (step 12) and `plain_fields_of_generic` (`plain_fields[id]`
   is read only after `adt_known` with no type arguments, so only for an ADT with no parameters). The producer mutant
   `at_most_skip_never_wakes` is killed on macOS (its `rejected` check: strict mode rejects tests/native programs,
   `abort_above_minus_two` the first, under all three builds).
3. `ir --branches` went through `safe_prepared` and lost the allocation checks (`ZONTAN_REGALLOC_DEGRADE`, strict
   allocation): set again; golden `regex_loop_checks` pins the refusal of a bad value.
4. The `later_site` stop is the one internal error on accepted IR: recorded in safe-ir-rules §11.
5. A rebuild asked by a repeated rejection named the first rejection, not the asking one: `safe_ir.rebuild_cause`.
6. Class C holds the one-operand encoders `le16` to `be64`, not the reads (sentence fixed); the unused `entries` list
   of `check_entries` and `Checker.named` deleted.

Byte-identity: the fixes change no binary (5,737 of 5,817 builds identical, 80 refused by both, 0 different, before
against after the fixes). The rebased branch against main 35327178 differs in 22 builds (4 `map_wide_value_hole`, F7;
`ir-try_lambdas` on the three native targets and wasm; 14 more wasm builds, the compiler among them); the old merge
base 2f502975 against the branch before the rebase differs in the same 22 names, so they are the stage's own
differences (`s5-base` moved for F7 and the non-strict orders), none from the rebase or from main's 9 new commits.

Left for later stages: the R5 rows (`shared_*` with stage 6, the others each as a hole fix of its own), V5, V6 and
the operand table (stage 6), and the step 12 script limits (the failed-build count, `build_wasm`'s crashed builds).

Alternatives, and why not:

- **Fix the R5 rows inside stage 5.** Each changes binaries, against the bar, and each is a hole fix that deserves its
  own probe, verify and review.
- **One module per obligation.** The rules share the per-function state (types, liveness, dominators, claims), and
  field privacy is per module.
- **An IR reader for the fixtures.** Rejected by §12.
- **Brute force for the 5-bit check.** About 10^9 steps per operation; the table is the same property in seconds.
- **Strict everywhere, no user mode.** §11 is approved: a user build degrades and never contains rejected code.
- **The checker searches the V4 facts itself.** §16 item 5 decided a producer: claims are tested, not searched.
- **R2's three `sys_*` rows into V6.** §10's T means the template tests the precondition; these are part 4's
  approved, unfinished template test, and as T they would drop out of every count.
- **F7 fixed by not emitting the hole.** `maps.zt` would build a zero value of the item type for every removed entry:
  more code, and every program with a map changes.

Order of work, one commit each; every step that changes `compiler/` ends with a fixed point:

| Step | Content | Verify point | Model |
|---|---|---|---|
| 0 | Preconditions: `class-t-review.md` merged with its spot-checks, and a second, independent read of its 39 rows that move from a remainder to T; the F7 probe, unless the s5-prep thread ran it; the `hex_encode`/`base64_encode` alias probe; one reach line per R5 row; the kind-bit argument for `put_range` (non-T table); this plan's counts again if main moved; the self-build and a hello-world build time and peak of the tree before step 1 on the Ubuntu host (the base of the shared bar and of stage 5's share) | no compiler code | mid medium |
| 1 | F7, as decided above, with the probe as a fixture | byte-identity against main: differences only in programs with a product of 16 or more fields, listed; Ubuntu verify | large high |
| 2 | Pass 12 | byte-identity: differences only where an unrolled fill began a chain, listed; A/B of those programs no slower; Ubuntu verify. Then the stage's base compiler is kept under a fixed path (`s5-base`) | large high |
| 3 | `safe_builtins.zt`: builtin rows, classes, entry rows; the `word_code` refusal; `tools/builtin_rows.zt` and its golden job; the order test of the entry rows | byte-identity against `s5-base`: none different; Ubuntu verify | large high |
| 3b | The wiring (decision "Wiring"): `view_params` in `insert_rc`, kept by `decide_checks`; the result-less key helper in `ir.zt`, used by `decide.zt` and both generators; roots and hosts handed to the call sites. May read anything; writes no checker code | byte-identity against `s5-base`: none different; Ubuntu verify | large high |
| 4 | `safe_ir.zt`: driver, modes, report, V1 (V1.1 to V1.18, V1.14 on every entry, and on no result-less instruction), liveness, dominators; the V1 fixtures of §12; the call sites run the checker only when `ZONTAN_SAFE_IR` is set. Then the measurement: report mode over the byte-identity set, golden, the benches and 1,000 fuzz programs, for the V1 items of §15 (the `--no-opt` IR first, edges into block 0, instructions between an `OIndex` and its `OTake`, branch conditions, views through `OSelect`, `called_from_outside`, both wasm paths, gated parallelism, the engine image, the web fold). Each rejection settled by §1's three ways; a pass fix is a commit of its own with its difference list, and `s5-base` moves after it | byte-identity: none different; unit fixtures; Ubuntu verify; the report counts in the note | large high |
| 5 | V2 and its fixtures; measured: guards by `is_some`, `is_ok`, `is_none`, `is_err`, the web fold, the six forms of §5 | as step 4 | large high |
| 6 | §6 (orders, intervals, roots, known lengths, measures), V7, the transfer functions over `W`, the 5-bit check; fixtures; measured: the length claims of functions no call reaches (§5.3.1 "Left for stage 5"), a value after an instruction that never completes, the `OParallel` row against F8 | as step 4; the 5-bit check under a minute on the Ubuntu host | large high |
| 7 | V3 (every form of §7, V3.T, V3.H, V3.W) and `ordered`; fixtures; the forwarded read tests `later` on a `CheckTestedAs` entry; both generators assert, as an internal error, that the later-site search starts at the entry's `later` | as step 4 | large high |
| 8 | V4 (§9.1, §9.2, V4.10 and V4.11 included) from the note only, and its fixtures with the five accepted shapes; measured: every `unfilled_list` and `push_at` site rejected for want of claims, which is what step 9 must close | as step 4 | large high |
| 9 | The V4 producer in `decide.zt`; `witness_forms` gains the five fill shapes and a counted push; measured: zero V4 rejections on the default and the `--parallel-always` IR, the unrolled packed filter (§15) | as step 4 | large high |
| 10 | Modes on: user mode by default with its degrade and rebuild paths, strict set by verify, golden, the fuzzer, the benches; the degrade of each kind of claim tested on `Func` values; the rebuild path measured: golden passes on a runtime prepared with an empty optimizing list and on user programs built with the lowering passes only, and both pass V1, V2 and V4 in strict mode; one rebuild case per call site (native, wasm, engine image, web) | zero rejections in strict mode (bars); byte-identity in user mode and in strict mode: none different; Ubuntu verify, Docker arm64, `--mac`, golden wasm | large high |
| 10b | The constant-time stop (step 10 results): in user mode a rebuild of a program that reaches a function `tests/tls/constant_time.zt` checks stops the build with the rejection, as strict mode does; a golden case forces it | byte-identity against `s5-base`: none different; Ubuntu verify | large high |
| 11 | C2 through `ordered`; `entry_facts` and, if possible, `order_facts.zt` deleted | its own byte-identity measurement (decision C2); A/B of the programs that differ; Ubuntu verify | large high |
| 12 | Mutation, both ways (below) | the mutation runs; survivors closed or listed | large high |
| 13 | Time bar, peak, hello-world build time; the note as built with numbers; §7 row 5; the amendments of safe-ir-rules (R5 in §1, §10, §11, §13, §14 and §16 item 4; `OUndef` if F7 changed it; §13 item 6; every form added; §15's measured items) | docs; the time bar | mid medium |

Bars:

- **Zero rejections in strict mode** on the self-build, golden (native, `--no-opt`, wasm, on the Ubuntu host, Docker
  arm64 and `--mac`), `bench/perf`, `bench/shapes`, `bench/tasks`, 1,000 fuzz programs (seeds 1 to 5) and the
  byte-identity set (which holds `--parallel-always`, wasm, web pages and an engine image).
- **Byte-identical binaries**: each step after step 2 against `s5-base`, in user mode, except step 11 (its own
  measurement) and the pass fixes the measurements order (each with its own list, `s5-base` rebuilt after it).
- **Self-build time**: stage 5's share at most 1.05x on the Ubuntu host, step 13 against step 0, so that stages 6 and
  7 keep the other half of the shared +10%; peak and a hello-world build time reported (the runtime program is checked
  in every build, P4). In strict and in user mode alike (the checker runs in both).
- **Fixtures**: every clause of §12, each rejected with exactly its rule id, each with an accepted twin that differs in
  one place; the 5-bit check under a minute.
- **Mutation**: no checker mutant survives (a survivor is a missing fixture, then added); no producer mutant that
  removes a needed test survives strict mode and golden.
- **Imports**: `safe_ir.zt` and `safe_builtins.zt` import only `ir`, `types`, `safe_builtins` and `lib/`.
- **No seed refresh.**
- The report's remainder counts, per name, over the whole strict set (self-build, golden, the engine image, the web
  pages, `--parallel-always`) recorded in the note (R1, R2, R4, R5): the meter of what stage 6 and the remainder fixes
  owe. The self-build alone holds no `region_*`, `shared_*`, `task_*`, `sys_*` or `wasm_*` site in its default IR.

Mutation:

| Spec | Mutants | Must be killed by |
|---|---|---|
| `tools/mutants/safe_ir.jsonl` | one per clause of the checker: drop the clause, swap `<` and `<=`, swap the edges of a branch, skip one incoming edge, off by one in the slack and width arithmetic, a wrong row class, a dropped entry row (§12); and the driver: `check` returns the unfiltered programs, strict mode does not fail, the runtime program is skipped, `ordered` always answers yes | a unit fixture |
| `tools/mutants/producers.jsonl` | `decide.zt` (stage 4's `decide.jsonl` again, and the operand mutants it could not kill: `by`, `limit`, `of`, a root, a result length, a range above its low end), `bounds.zt` provers that claim one more case, `pipelines.zt` (a fill index moved, a latch step of 2), `counted_push.zt` (a limit from another list), `compare_trees.zt` (a tree one variant too wide), the V4 producer | a rejection in strict mode over a fixed set of programs (a case script); the run records per mutant whether the checker rejected it, and a mutant killed only by a failing golden case is listed as a checker gap and explained |
| one case of `producers.jsonl` in user mode | a V4 claim made wrong | the build prints the note line of §11, rebuilds, and the program's output is right |

Risks:

- **The rules have never run on IR** (§15: "No rule of this note was run by a program"). The first report may hold
  many rejections. Steps 4 to 9 measure before strict mode is on, and settle each by §1's three ways; candidate forms
  of §15 are added when found, anything else goes to the user first. The stage grows by the pass fixes found; each is
  a commit of its own with a byte difference list, A/B and verify.
- **A fix that narrows a claim** brings a test back: a byte difference and a cost. It is listed, measured by A/B, and
  preferred only after "the pass is wrong" and "a better witness" are ruled out (§1).
- **Time.** About a million values and 96,000 to 103,000 blocks of the user program, plus the runtime program, in one
  second on the Ubuntu host. If the share is missed, the
  measures in order: profile, cache refined intervals per block, keep the per-block order closure; skipping functions is
  not open (P2).
- **The class T review is not written up.** Step 3 waits for it. A verdict that turns out wrong after the table is
  built is a row change and a fixture.
- **The 247 root rows are transcribed by hand.** A row that is too strict shows as a rejection in strict mode; one that
  is too loose is a trusted template fact (§13 item 4). The order test catches a missing or moved name, not a wrong
  signature; one fixture per kind of root signature.
- **The rebuild path is reached by no suite in strict mode.** The user-mode mutant of the mutation table reaches it.
- **Stage 7 runs beside**, in its own worktree, and touches `regalloc.zt` and possibly `zontan.zt`'s call sites; the
  later of the two rebases.
- **`ordered` answers more than `order_facts`.** Step 11 measures it apart, after strict mode.

For the user's yes:

1. **Remainder R5** for the rows of the table above that stage 5 does not fix, accepted by name in its program and
   target and counted, each fixed later on its own branch from main, in the order above; `web_read` added to §13 item
   6 (V6) and `task_slots`' result named there as never writable; the three `sys_*` rows stay R2. This amends
   safe-ir-rules §1 (the claim waits on R5, as on F9), §10 (R5 beside R1 to R4; the `shared_*` rows keep V1.15),
   §11 (the summary line names R5), §13 (an owner item for R5; item 6), §14 (the new findings) and §16 item 4, which
   approved R1 to R4 only.
2. **F7's fix**, if the probe shows the read: the zero object sized from the programs, and the `OUndef` row of §4.2
   made rule-free. Not taken: stop emitting the hole in `maps.zt`.
3. **Stage 5's own time bar**, 1.05x of the shared 1.10x.

### 5.4 The checker, part 2: ownership

The rule set is its own note, [safe-ir-ownership](safe-ir-ownership.md) (approved 2026-12-17): the
rules V5, V6 and V8 with their ids, the ownership columns of the builtin table, how a rejection degrades, and the
compiler work the stage needs. Where it differs from the summary below (the unit of rebuild is the program, not the
function; the templates do not read the table), the note says so in its §17.

After `insert_rc` the IR is explicit about counts (`ODup`, `ODrop`, `ODropKeeping`, `OTake`, `OTakeField`,
`borrowed_params`), so ownership can be checked like a linear type system, per function:

- **V5 counts.** Each heap value is owned or borrowed at each point. An owned value is consumed exactly once on
  every path (a drop, a consuming operand, a return, an edge argument); a borrowed value is never dropped and is not
  used after the owner it came from was consumed; a projection (`OField`, `OIndex`) is borrowed from its base until
  a `ODup` makes it owned. Leaks are not unsafe and are reported in strict mode only (`skip_drops_before_exit`
  leaks on purpose).
- **V6 uniqueness.** An in-place write happens on a value that is unique by a fact the checker can replay (it is
  the result of an operation that returns a fresh or unshared object and has not been duplicated since) or behind
  the run-time test. `unique.zt`'s facts become annotations like the bounds witnesses.
- **V8 parallel units (with D2).** A unit function reaches no effectful builtin and no closure call, recomputed over
  the IR call graph instead of read from `Func.effects`; inside a unit no count is written on an object that existed
  before the region (level A: no count at all).

The consuming or borrowing behaviour of each builtin operand comes from one table that `rc.zt`, the code generator
and the checker all read. The table is trusted (§8) and each row is tested by a fixture under `--guard-heap`.

A function that fails V5 or V6 is rebuilt from its form before the optimizing passes (the lowering passes and
`insert_rc` only); if that fails too the build stops with an internal error that names the function. Strict mode
fails on the first rejection.

What the checker does not cover: the thread runtime's own discipline (who writes a SHARED header, adoption, the
claim walk, D2's arena mode). Those are assembly, tested by `tests/net`, the D2 stress loops and `--guard-heap`.

**As built (2026-12-18), stage 6.** V5, V6 and V8 with E1 to E3 and O7 to O9 are in `safe_ir.zt` (228 tests), the
ownership columns in `safe_builtins.zt`, the producers in `rc.zt`, `writes.zt`, `pipelines.zt` and `decide.zt`;
safe-ir-ownership §16.1 to §16.6 record each step. Differences from the summary above: a rejection rebuilds the whole
program without the optimizing passes (not one function), the templates do not read the table, and the uniqueness
facts are `writes` and `unshares` claims in the witness that both generators obey (`unique.zt` is gone). Bars:
strict probe over every program with a `main` in tests/tls, tests/native and bench/perf (default, `--no-opt`,
`--parallel-always`): 1,221 accepted, no V line; strict self-build 0 rejected, 0 leaked; byte identity against
step 1's base explained build by build; strict self-build 1.016x on the Ubuntu host (bar 1.03x), peak +0.6%.
Mutants (§16.6 of the note): checker 101 of 101 killed; producers and the native generator's reads 41/45, 4 equivalent,
the early drop of the stage bar (`rc_drop_early`) among the killed; the wasm generator's reads 4/4. Not
measured again under these rules: the 10,497-build report set of stage 5 as a whole (its programs are covered by the
probe, golden, fuzz and byte identity, where a rejection would show as a rebuilt, different binary). Owed: the review
of the ownership columns (safe-ir-ownership §17 item 7) before they are trusted.

### 5.5 Backend

- **Register allocation validator** (always on): from the allocation and the moves it inserted, check by dataflow
  that every use reads the location holding its value and that no value live across a call sits in a clobbered
  register. Both seeded mutations of port-limits §5 in `regalloc.zt` were of this shape.
- **Encoder vectors** (test time): every encoder function in `arm64.zt` against `llvm-mc`, as `x64.zt` is already
  tested against GNU `as`.
- Selection, the per-operation templates, the x86-64 translator and the object writers stay trusted. Their
  defences stay differential: `--no-opt`, the x86-64 oracle, golden, and now `--guard-heap`.
- Opportunistic: a runtime routine written in assembly that the compiler can now match from Zontan source moves to
  `lib/runtime.zt`, where the checker covers it. No stage; each move must hold the bench bars.

#### 5.5.1 Stage 7: plan (2026-12-13)

Plan (2026-12-13), APPROVED by the user 2026-12-13 with its three points (below, "For the user's yes"); reviewed before that by
one read-only review agent (top tier), findings worked in. Docs only, branch
`memsafe-s7` from main edc5cb05, rebased at step 0 onto main cd7f5fb6 (the fact 11 fix), which is the base of
the stage from then on ("Step 0" below), in a worktree of its own beside stage 5 as §7 allows. It turns the first two items
of §5.5 into an order of work, with the target record that [x64-architecture](x64-architecture.md) §6 and §9 X1 ask
of this stage.

Stage 7 in one sentence: a new module `compiler/regalloc_check.zt` checks, in every native build and for every
function of both programs, the homes `regalloc.zt` chose and the moves codegen will emit, against a target record the
allocator reads too; in a user build a rejected function is allocated again in frame slots only, and in strict mode,
which our suites set, any rejection fails the build; every encoder of `arm64.zt` is tested against vectors that
`llvm-mc` makes in a pinned image; no binary changes.

**As built (2026-12-14), branch `memsafe-s7`; steps 0 to 7 below, the plan under them kept as approved.**

- `compiler/regalloc_check.zt` (1,088 lines with its 17 fixture tests; estimate 600 and 400) checks rules A1-A9 and
  block reachability in every native build; `Machine` and `MovePlan` are in `regalloc.zt`.
- Rejected at build time: both port-limits mutations stop the strict self-build with a `regalloc:` line (A4, A3).
  Zero rejections of the unmutated compiler.
- Cost on the Ubuntu host: self-build 1.011x in user mode and 1.010x in strict mode (bar 1.02x), peak +0.9%.
- Binaries byte-identical to `s7-base` in user mode: 5,623 of 5,704 builds, 78 refused by both, 3 different
  (`struct_layout` `--no-opt`).
- Encoders: 239 rows, 9,296 word, 59 emit and 174 fixup cases against llvm 21.1.2; 240 of 240 pass, no wrong word.
- Mutation: 42 mutants, each killed as the table says.
- Different from the plan: codegen drops unreachable blocks before generating (user's choice at step 3); the strict
  variable is set by `tools/fuzz.sh`, not `fuzz.zt`; the vector cases are far more than the estimate of 2,000.
- Found on the way and fixed on main: fact 11 (cd7f5fb6) and a hoisted non-constant shift past its guard
  (ab69b12d).

Counts on edc5cb05, self-build, from a stats probe through `zontan ir compiler/zontan.zt --branches` (the reporting
mode generates every function; `PARALLEL_OFF`):

- User program: 7,531 functions, 96,343 blocks, 619,067 instructions, 998,830 values; 347,654 values with a register
  home, 193,036 with a frame slot; distinct registers per function 7.6 on average, 18 at most; slot words up to
  11,290 (the 13 functions with more than 64 places are single-block table builders, apart from two with 73 and 172
  blocks and at most 206 places); 113,246 edges, 14,789 of them with moves (13%), at most 16 moves on one edge; 26,733
  call points. Runtime program: 132 functions, 1,669 blocks, 4,931 instructions, 2,012 edges, 309 with moves.
- The sum over functions of blocks x (places + 18) is 3.49 M: with a dense index of a function's places, the state of
  every block fits in that many words.
- Self-build on the Ubuntu host: 20.20 s in each of 3 runs, peak 1,558,816 KB (`/usr/bin/time %M`). A compiler that
  runs `allocate` twice per function (the second result used, the same bytes out) takes 22.00 to 22.02 s, so
  **allocation costs 1.81 s, 9.0% of the self-build**. Hello world builds in 0.21 s and about 56 MB with either. Stage
  5's step 0 has not run, so this is the base of the shared bar of §7 until it does.
- `arm64.zt`: 1,769 lines, 268 functions. 195 word encoders return one instruction word; 10 emitters build words
  inline (`mov_imm` with movz, movn and movk, `b`, `bl`, `b_cond`, `cbz`, `cbnz`, `adr_code`, `adr_data`, `ldr_d_data`,
  `float_imm8`), with fixups resolved by `fixup_bits` (332: Branch26, Branch19, Branch14, AdrpCode, AddLoCode,
  AdrpData, AddLoData, LoadLoData); the rest are helpers (labels, layout, data, field packers such as `rd_rn`,
  `pair`, `scaled_offset`, `lane_imm5`). Its tests "encodings match clang" (1513, 210 cases), "logical immediates
  match clang" (782, 17) and "wasm engine encodings match clang" (1484, 9) reach 168 of the 195 encoders, 144 of them
  with one case; 27 have none: `adds_imm`, `subs_imm`, `add`, `add_lsr`, `add_uxtw`, `sub`, `cmp_imm_lsl12`, `cmp`,
  `mul`, `crc32x`, `crc32b`, `lsrv`, `and`, `orr`, `eor`, `mov`, `csinc`, `ldr`, `str`, `stp`, `ldp`, `blr`, `clz`,
  `rev`, `ret`, `svc`, `brk`.

**Step 0 (2026-12-13), on main cd7f5fb6.** The base of the stage from here on; it supersedes the counts and times
above where they differ.

- Fact 11 probed first: a live hole on main under `--no-opt`, fixed on its own branch and merged into main cd7f5fb6
  before the rest of step 0 (fact 11 below).
- Counts again with the same stats probe (places of a function: its distinct registers plus its slot words). User
  program: 7,536 functions, 96,500 blocks, 619,432 instructions, 999,067 values; 347,879 values with a register home,
  193,122 with a frame slot; distinct registers per function 7.61 on average, 18 at most; slot words up to 11,290;
  16 functions with more than 64 places, 14 of them single-block, the other two with 73 blocks (68 places) and 172
  blocks (200 places); 113,400 edges, 14,789 with moves (13.0%), at most 16 on one edge; 26,743 call points; the sum
  of blocks x (places + 18) 3.49 M. Runtime program unchanged: 132 functions, 1,669 blocks, 4,931 instructions,
  2,012 edges, 309 with moves. Every count is within 0.2% of edc5cb05's, so no decision moves. The 13 functions and
  206 places of the list above came from a probe this one did not reproduce exactly; the sum it bounds agrees.
- `s7-base`: `~/.cache/zontan-native/s7-base/zontan`, the Mac's stage 2 of cd7f5fb6 (`bin/zontan`'s build), the
  commit in `commit` beside it. The branch changes no compiler code before step 1, so it is also the worktree's
  compiler.
- Time base on the Ubuntu host, idle, under verify's `host` lock, 5 runs each, a stage 2 built there from the seed:
  self-build 20.24 to 20.27 s (median 20.24), peak 1,559,956 to 1,560,800 KB, fixed point held; hello world 0.21 to
  0.22 s, 56,056 to 56,440 KB, 216,360 bytes. Stage 7's bar: at most 20.64 s (1.02x), peak at most 1,591,278 KB
  (+2% of the median 1,560,076). Stage 5's step 0 measured main bd8dec75, before the fix (20.19 s, 1,551 MB); each
  stage's share is taken against its own base, and the shared +10% of §7 against whichever base the last merge names.
- Byte-identity set (X1's bar): `zt-byte-identity` listed 22 of the 89 `.zt` files under `bench/perf` (those named
  in `run.py`'s sizes, one directory deep). With `ZT_BI_GOLDEN=1` it now lists every file under `bench/perf`,
  nested ones included, except the 12 probes in `rsa/` and `x509/`: they are std overlays built only through the
  recipes of [s6-rsa-bigint](s6-rsa-bigint.md) and [s8-x509](s8-x509.md) (their module names differ from their file
  names, or they import such an overlay), so no compiler builds them as programs. 77 `bench/perf` programs on the
  three native targets, optimized and `--no-opt`; `desktop/keys` and `desktop/keys_stamp` are refused on Linux by
  both sides (`std.desktop` runs on macOS). `s7-base` against itself over the whole set: 5,619 of 5,697 builds
  byte-identical, 78 refused by both, none different, so the builds are deterministic and the set is ready for
  step 1.

**Step 1 (2026-12-13), X1.** `Machine` and `arm64_machine()` in `regalloc.zt`, held by `Codegen`; `allocate`,
`scratch_kept`, `candidates`, `argument_registers`, `is_scratch`, `is_callee_saved` and `passing_register` read it, the
scratch mask is folded from `free_general`, and the twelve register constants are gone. Five ABI tests (disjoint
allocatable lists, AAPCS64 callee-saved only, no x16-x18 or x28-x31/sp, passing lists exactly x0-x7 and d0-d7, the
mask). Against `s7-base`: 5,619 of 5,697 builds byte-identical, 78 refused by both, none different. Ubuntu verify:
fixed point held, `--no-opt` 849/0, wasm 497/0, fuzz 5 x 200 no mismatch; native 848/1, the one the known
`--trim-always` x86-64 crash of `signals_storm` (docs/goals.md "Known flakes"), whose binary is byte-identical to
`s7-base`'s.

**Step 2 (2026-12-13), the move plan.** `Place`, `Move` and `MovePlan` in `regalloc.zt`, with `sequence_moves`, the
pure sequencer (`CYCLE_TEMP` x9, the old choice order: the first move whose destination no other move reads, else the
first move's destination goes to x9). Codegen's `Move` of `Loc`s, `ready_move` and `parallel_move` are gone:
`gen_func` builds the plan from the allocation before `FuncGen` (`move_plan`: `entry_moves`, `edge_moves` per block in
`term_edges` order, `return_moves`; `place_of` gives a slot by its word), and `emit_moves` maps each place to a `Loc`
(`place_loc`) for `move_loc`. The prologue reads `plan.entry`, `term_code` takes the block and reads
`plan.edges[block]` (a `TBranch` tests an edge's plan for emptiness where it called `edge_moves`) and
`plan.returns[block]`, and `inline_test` passes the tested block, so it reads that block's entries. `passing_register`
is now `passing_place` mapped to a `Loc`; the stack-passed parameters and results (index 8 and up) stay outside the
plan. Two sequencer tests (a swap through x9 with a self-move dropped; a chain read before it is overwritten).
Against `s7-base`: 5,619 of 5,697 builds byte-identical, 78 refused by both, none different. Ubuntu verify:
fixed point held, native 849/0, `--no-opt` 849/0, wasm 497/0, fuzz 5 x 200 no mismatch.

**Step 3 (2026-12-13), the validator.** `compiler/regalloc_check.zt` (module `regalloc_check`) imports only `types
(Ty)`, `ir` and from `regalloc` the record's names (`Home`, `Allocation`, `Machine`, `Place`, `Move`, `MovePlan`,
`NO_SLOT`, `arm64_machine`), and names no register: its fixtures take registers from `arm64_machine()`'s lists. The
golden job `regalloc_imports` holds both (it fails on a wider import or a `HomeX(`/`HomeD(`/`PlaceX(`/`PlaceD(`
followed by a digit; checked on three plants). API: `check_allocation(func, allocation, plan, saves, machine, rules,
folded) -> Option[Rejection]`; `Rules` (`calls_code`, `writes_result_last`, `needs_home`, `keeps_scratch`,
`unshared_before_jump`) are the closures `allocate` gets, built once in `gen_func` and handed to both; `Folded`
(`silent(block, at)`, `flags_only(block, at)`, `read_instead`, `forwarded[block]`: instruction index to item value)
is what codegen folds; `Rejection { block, value, rule, reason }`, rules `A1`-`A9` and `reach`. A rejection fails the
build with `regalloc: <user|runtime> f<index> <name> b<block> v<value> <rule>: <reason>` (no modes yet; fact 10's
wrapper still words it, step 4's business). Model:

- Places: a dense index per function over the registers that homes, the passing places of parameters and returns or
  plan moves name, then every slot word (`slot_base + word`; a `Float2` slot is 3 places).
- **x9 (`CYCLE_TEMP`) is not in the record.** A place the plan names that is in no list of `Machine` is a move
  temporary: tracked, and cleared after each move sequence. The record stays the allocator's view; the sequencer's
  temporary is the plan's.
- Held codes besides a value: never written, predecessors disagree, cleared by a call (a read reports A6), by an
  operation that does not keep scratch, by a jump that makes lists unique, a move temporary.
- Order: reach, A9 over the IR, A1, A2, plan places in range (A1), then the dataflow in reverse postorder with a dirty
  flag per block (an acyclic function takes one pass). Entry: parameter i in the passing place of its class, the
  entry moves, parameters past the passing list written, A7 for all.
- Per instruction, unless `silent`: reads are the operands through `read_instead`, plus the forwarded item; A4 on
  operands, reads and written results against the early set (a call: free and passing general, passing float;
  otherwise, unless it keeps scratch, free general); A5 on operands against results unless one result and
  `writes_result_last`, or the base of `OSetField`/`OSetIndex`/`OSetItemFields`; A3 on reads that need a home; a call
  then clears the early set, the free floats and saved floats that hold a `Float2`; results are written unless
  `flags_only`. Terminator: the `unshared_before_jump` lists are read, then A4 on them and the terminator's uses
  against free general, then cleared; `TReturn` replays the return moves, A8; each edge replays its moves, A7, writes
  the target's parameters and meets into it.

Codegen, byte-identical: the forwarded reads of fact 11 are a pure function `forwarded_items` (per block, the old
`track_stored` update over every instruction, folded ones too, with `bounds_ordered` on the facts before
`learn_step`), and `inst_code` reads `fg.forwarded[block]` at the instruction's index; `track_stored`,
`forget_stored_items`, `keep_other_slots` and `fg.stored` are gone. `Folded` comes from `folded_insts`: `flags_only`
is the fused compare of the block (precomputed once per block) or `feeds_select`; `silent` is a fused increment, a
bit-test `and`, or a pure instruction with an unused result, when not `flags_only`, as `block_code` and `inst_code`
skip them; `read_instead` maps bit-test results to the tested value and fused increments to their base.

**Unreachable blocks (user's choice, 2026-12-13).** `reach` fired in one function of the whole set: the generated
`equal` of an empty struct (`struct_layout.zt`, `Empty {} == Empty {}`) under `--no-opt`, where `equal_func`'s
`no` block has no predecessor and no pass runs after legalize. Of the plan's two ways the user chose a pass: codegen's
`assembled` runs `func_without_dead_blocks` on every function of both programs, in both modes; a function whose
blocks all reach is returned as it is (so optimized builds keep their bytes), otherwise `lower.remove_unreachable`
drops the dead blocks and the block-indexed witness rows (`orders`, `opens`) follow. `reach` stays an internal error.

Measurements: zero rejections over the byte-identity set; against `s7-base` 5,616 of 5,697 builds byte-identical,
78 refused by both, 3 different: `struct_layout` `--no-opt` on the three targets, the dead block gone (same sizes,
code after it moved), golden output unchanged. Ubuntu verify before the pass: `--no-opt` 850/1 (`struct_layout`'s `reach`), the rest
clean. With the pass: Ubuntu fixed point held, native 851/0, `--no-opt` 851/0, wasm 498/0; Docker arm64 and `--mac`
native 1,238/0, `--no-opt` 1,238/0, wasm 498/0; fuzz 5 x 200 no mismatch on each (1 or 2 runaways, as before). bench/shapes
builds with zero rejections (the three `lib-*` shapes clone outside libraries and were not built); bench/tasks run in
golden. Self-build on the Ubuntu host, 5 alternating runs against `s7-base`: 21.14 to 21.18 s against 20.24 to
20.36 s, **1.043x**, over stage 7's 1.02x (20.64 s); peak 1,568,536 to 1,569,096 KB, +1.1% (bar +2%). A `perf`
profile of the self-build (arm64 container) puts `check_allocation` at 3.3% (its dataflow 2.5%, `step` 1.8%, spread
over state copies, `in_places`, the `Rules` closures) and `forwarded_items` at 1.0%, which partly replaces
`track_stored`'s old cost. Step 5 takes the time bar with decision "Time"'s fallbacks.

**Step 4 (2026-12-14), modes.** `IrProgram` gains `strict_checks` and `degrade_all` (both constructors false);
zontan.zt's `set_allocation_checks` sets them in `native_binary`, `engine_image` (after `apply_passes`) and
`print_branches`: `ZONTAN_SAFE_IR=strict` (the constants `SAFE_IR_VARIABLE` and `SAFE_IR_STRICT` carry stage 5's
names, so the rebase keeps one reading; stage 5's `report` and its refusal of other values come with it) and
`ZONTAN_REGALLOC_DEGRADE=all`, any other value refused with a usage error. Codegen reads both from the user program
for both programs (`cg.programs[USER]`), so `Codegen` gains no field. `gen_func` builds the homes through
`chosen_allocation`: `homed_with` makes saves, move plan, forwarded reads and folds for an allocation; the normal
allocation is checked first; in strict mode any rejection is the build's error, `regalloc: <user|runtime> f<index>
<name> b<block> v<value> <rule>: <reason>`, printed as it is (`native_problem` keeps fact 10's wording for every
other error); in user mode A9 and `reach` (`allocation_at_fault` false) are internal errors, and A1-A8 send the
function to `regalloc.frame_slots_only`: every value with a first point, in value order, in frame slot words of its
own (a `Float2` three), all homes `HomeSlot`, then the plan and the validator again, a second rejection an internal
error (in strict mode the build's error). `degrade_all` skips the normal allocation. The strict variable is exported
by tools/verify.sh, tests/golden.sh and tools/fuzz.sh (tools/fuzz.zt only generates programs; fuzz.sh builds them)
and set in bench/perf/run.py, inside.py and limits/run.py; bootstrap/bootstrap.sh is left alone (a user's script),
and verify's Docker bootstrap so runs in user mode, which byte identity covers. Golden job `regalloc_degrade` builds
five native programs with the degrade forced and compares their output with the expected files: `regalloc` (calls,
floats, a three-value and a float edge cycle), `float_pairs` (`Float2`), `step20` (nine parameters across both
classes), `nesting_floor` (single functions of thousands of values, frames past 16,384 bytes) and the new fixture
`stack_parameters` (ten `Int` and ten `Float` parameters, a tail call that rotates them). No golden program had more
than eight parameters of one class, hence the fixture.

Measurements: byte identity in user mode against `s7-base`, 5,623 of 5,704 identical, 78 refused by both, 3 different,
the same `struct_layout` `--no-opt` builds as step 3 (the new fixture adds seven builds). Ubuntu verify: fixed point,
native 857/0, `--no-opt` 857/0, wasm 499/0, fuzz 5 x 200 no mismatch. Degrade path, forced once: on the Mac, strict
mode, the degraded compiler is a fixed point (its own builds equal) and builds the normal compiler byte-identical to
the normal compiler's own build; a temporary mutant (`scratch_mask` without x1) fails the strict self-build with
`regalloc: user f0 main b0 v0 A4: its home is a place a call writes at any time` and, in user mode, degrades the
rejected functions into a compiler that again builds the normal compiler byte-identical.
On the Ubuntu host, the whole verify with `ZONTAN_REGALLOC_DEGRADE=all` in strict mode (private oracle): stage2 ==
stage3, native 857/0, `--no-opt` 857/0, wasm 499/0, fuzz 5 x 200 no mismatch (the same aborts and one runaway as the
normal run); golden took 819 s against 617 s and fuzz 690 s against 504 s, the degraded code at work. No rejection
of a slot allocation anywhere.

**Step 5 (2026-12-14), time.** Step 3 left the self-build at 1.043x. A profile (Docker arm64 `zt-perf`, `perf record
-e cpu-clock:u --call-graph fp` of the self-build; base 62,744 samples, step 4 65,602 = 1.046x) put the excess almost
all in `gen_func`: the validator 3.32%, `calls_code` 1.59% against the base's 0.82%. `calls_code` rebuilt
`inline_builtins()` (about 100 names joined with `+`) on every call, and the validator called it twice per
instruction. The changes, none of which changes any output:
- `calls_code`, `keeps_scratch`, `writes_result_last` and `clobbers_stored` take the builtin names as sets
  (`Map[Str, Bool]`) from `Codegen.builtin_names`, built once in `new_codegen`, not as lists rebuilt on every call
  and searched one name at a time; the allocator gains from this as well.
- `stored_after` returns at once when nothing is stored and the instruction neither loads nor stores an item;
  `forwarded_items` skips a block with no `OIndex` (nothing can be forwarded there); `folded_insts` works out
  `flags_only` and `silent` for each instruction ahead of time.
- The validator works out each instruction's effect (calls code, keeps scratch, clobbers scratch) and each value's
  `needs_home` up front. A4 tests masks over the register places (`scratch_mask`, `call_early_mask`) and is skipped
  for an instruction that keeps scratch. `overlap` uses interval arithmetic, the register lists of
  `homes_in_record` and `saves_cover` are masks, `writes_result_last` is asked only on an overlap, and
  `actual_reads` and the second A4 pass are skipped when no fold changes the reads.

Measurements, Ubuntu host idle (just booted, checked with `top`), verify's `host` lock, 5 runs each, base, user and
strict in turn: base 20.23 to 20.31 s (median 20.25, step 0's 20.24 again). User mode median 20.46 s = **1.011x**,
strict 20.45 s = **1.010x** (bar 20.64 s). Peak 1,573,652 KB (+0.9%, bar 1,591,278). Hello world 0.21 to 0.22 s,
about 45 MB, 216,360 bytes in all three. Fixed point held for base and step 5, and strict output equals user output
byte for byte. The run before the name sets landed was over the bar (user 20.64 s = 1.020x, strict 20.66 s = 1.021x),
so they are what makes the share. The last profile before the name sets: validator 1.76% (dataflow 0.98%, effects
table 0.29%, `places_of` 0.18%); `homed_with`'s extras `folded_insts` 0.22% and `forwarded_items` 0.52% (the base's
`track_stored` took 1.03%). Source grew by about 1,460 lines of 146k (~1%); test fixtures do not reach the binary.
Byte identity against `s7-base`: 5,623 of 5,704, 78 refused by both, the same 3 `struct_layout` `--no-opt`.
Ubuntu verify: stage2 == stage3, `--no-opt` 857/0, wasm 499/0, fuzz 5 x 200 no mismatch; native 856/1, the one
`signals_storm` segfault (139) of the known x86-64 flake, its binary byte-identical to `s7-base`'s build (in the
byte-identity set). Docker arm64 and `--mac` verify ok: fixed point, native 1,245/0, `--no-opt` 1,245/0, wasm 499/0,
fuzz 5 x 200 no mismatch.

**Step 6 (2026-12-14), encoder vectors.** `tools/arm64_vectors/forms.txt` has 239 rows over 220 functions (213
`word`, 12 `emit`, 11 `fixup`, 3 `exhaustive`; a function with several forms, such as `ld1_16b` or `ins_lane`, has a
row per form) and 48 `helpers:` names, 268 in all, every `fn` of `arm64.zt`. `bin/zontan run
tools/arm64_vectors.zt` (about 8 s on the Mac with the image pulled) builds 9,296 word cases, 59 emit cases and 174
fixup cases, more than decision "Encoder vectors"'s "about 2,000" because every condition, every lane and all 256
float immediates are word cases and `and_imm` takes all 5,334 logical immediates; it feeds the whole run to
`docker run -i --rm <image> sh -s` on stdin (Colima mounts no scratch directory), with the llvm tools on the path
from `/usr/lib/llvm21/bin` (alpine's `llvm21` package does not link them into `/usr/bin`). llvm 21.1.2 accepted every
template on the first run. The relax check runs every time: the same adrp and add pair to a target 0x100 bytes on,
linked without `--no-relax`, must come back as `nop` and `adr`; it does, so `--no-relax` is what keeps the page
fixups as written. Every fixup case starts with a `nop` and links at `text - 4`, so the instruction under test sits
at index 1: a branch to the word before it is label index 0, since index -1 is `UNBOUND`. The generated
`compiler/arm64_vectors.zt` (18,143 lines, 240 tests: one per row and the header test) passes 240 of 240, optimized
and `--no-opt`; `zontan test` takes 1.6 s on the Mac (the first run after a build is about 20 s, macOS scanning the
new binary). No vector found a wrong word: no live bug. A changed expected word fails its row's test (checked by
hand). `--check` regenerates and compares. Golden job `arm64_vectors_table` (no Docker): `zontan test
tools/arm64_vectors.zt` (the generator's own 5 tests), every `fn` of `arm64.zt` a row or helper, every row and helper
a function of `arm64.zt`, every row a `test "<fn> line <n>"` in the generated module; deleting the `bl` row makes it
fail on both counts. Ubuntu verify ok: stage2 == stage3, native 860/0, `--no-opt` 860/0 (step 5's
857, plus the vectors module, the table job and main's `guarded_shift_in_loop` fixture), wasm 501/0, fuzz 5 x 200
no mismatch.

**Step 7 (2026-12-14), mutation.** Four specs, 42 mutants, run with `tools/mutants.zt` against the branch compiler;
every mutant is killed the way the table says and no survivor is left open.

- `regalloc_check.jsonl` (Mac, `zontan test regalloc_check.zt` in `compiler/`): 18 of 18 killed by a unit fixture,
  A1-A9 each dropped and the nine dataflow mutants. Most fail one fixture; the replayed move (`dst := dst`) fails 15
  of 17, A3 dropped fails 7, the empty early-write set 3.
- `arm64.jsonl` (Mac, `zontan test arm64_vectors.zt`): 8 of 8 killed, from 1 failing row (the inverted condition,
  sf dropped) to 14 (the shifted imm12 field).
- `regalloc.jsonl` with `regalloc_cases.sh` (Ubuntu host, `--jobs 2`, `ZT_CASE_JOBS=8`, about 8 minutes): 15 of 15
  killed. The 14 allocator and codegen mutants are each rejected in strict mode over the fixed set (`zontan test
  std.crypto`, every `tests/native` program, the strict self-build; 317 cases), and none gives a wrong output
  without a rejection over this set. That is weaker than "no validator gap": the review below found one the set
  could not show. Twelve are rejected by nearly the whole set, `self` included. A crossing
  Float given `free_float` is rejected by 32 cases, the float programs and `self` (A6). Two are rejected by one
  fixture each: a crossing Float2 given `saved_float` by
  `float_pairs` (`A6: its home holds nothing: a call cleared it`) and `touches_moves` ignored by `float_pool` (`A4`).
  The equivalents the plan foresaw are there (moves at returns and point 0, `writes_result_last`) but each of these
  two mutants is also rejected where it is not equivalent, so none survives. `liveness` one round is rejected
  (`A3: its home holds what its predecessors disagree on`) before any output goes wrong. Facts per mutant (rejected
  cases, wrong cases, first `regalloc:` line) go to `<work>.facts.tsv` beside the work directory, which the runner
  removes.
- The degrade slot mutant (unused parameters get no slot) survived the first run: none of the five
  `regalloc_degrade` programs had a register parameter that is never read, optimized or `--no-opt`, so golden's job
  could not catch it either. `stack_parameters.zt` gained `depth_skipping_first`, recursive so it is not inlined,
  whose first parameter is never read (output line `5`); the mutant now stops the build at `slot_of`'s internal
  error (`a frame slot for value 0, which lives nowhere in depth_skipping_first`), optimized and `--no-opt`, and the
  unmutated compiler prints the same output degraded or not, on macOS, wasm and the Ubuntu host.
- `regalloc_user.jsonl`: `free_home` without the pool test in user mode survives with the right output (`std.crypto`,
  `regalloc`, `stack_parameters`), which is the pass: the same mutant's strict rejections above show that every
  function it touches was degraded.

Bar "Rejected at build time" met: both port-limits mutations list `self`; their strict self-builds stop at
`regalloc: user f0 main b0 v0 A4: its home is a place a call writes at any time` (`scratch_clobbers` without x1) and
`regalloc: user f1 run_command b0 v0 A3: its home holds nothing: an operation that does not keep scratch cleared it`
(`free_home` without the pool test).

**Review before the merge (2026-12-14, large tier; top tier was out of quota).** One hole, fixed in the branch: A2 checked
only that `saves` cover the callee-saved homes, not that they hold nothing else. A save of a passing register (codegen
filtering with `|| home == HomeX(0)`, or a wrong `is_callee_saved`) was accepted, and its reload after the return
moves put the first argument back into x0: `add3` printed 5 for 8 under `--no-opt`, strict and user mode alike. A2 now
also rejects a save outside `saved_general` and `saved_float`; unit test, mutants `saves_hold_return_register`
(rejected strict as `A2`, user mode degraded and right) and `a2_extra_save_dropped`. Open, not holes:

- The method showed less than the step 7 list reads: a rejected mutant never had its outputs checked, user mode ran
  for one mutant over three programs, and the fixed set built only optimized (the A2 hole showed only under
  `--no-opt`). Fixed on branch `memsafe-s7-mutants` (2026-12-14, Ubuntu host): `regalloc_cases.sh` runs the fixed
  set optimized and `--no-opt` (std.crypto, every `tests/native` program, the self-build; degrade programs both
  ways), fixtures naming a fixed `/tmp` path run one at a time under a lock (opt and `--no-opt` raced on `fs_env`),
  and `regalloc_user.jsonl` holds every `regalloc.jsonl` mutant over the whole set (golden job
  `regalloc_user_spec`). User mode tells a wrong output apart from a build stopped by a second rejection
  (`unreachable: the frame-slot allocation is rejected too`), which keeps the promise loudly. Results:
  `regalloc_check.jsonl` 19 of 19 killed; `regalloc.jsonl` 17 of 17, each rejected strict with no wrong output
  (the fact-11 mutant `forwarded_kept_after_scratch_clobber` only by `forward_after_clobber` and `slot_forwarding`
  under `--no-opt`, the degrade slot mutant by `regalloc_degrade`); `regalloc_user.jsonl` 17 of 17 keep the
  promise: 14 right output everywhere, 3 that break the move plan itself (`sequencer_picks_blocked_move`,
  `edge_moves_drop_last_argument`, `entry_plan_skips_last_register_parameter`) right where they build and stopped
  by the second rejection elsewhere, the degraded allocation going through the same plan. No validator gap.
- The ABI tests now keep codegen's template temporaries x9-x17 and d0-d2 out of every home list (`d2` in
  `free_float` fails that test; before, only A4 at calls caught it).
- Trusted by both sides, so one shared bug fools both: the Rules callbacks (`calls_code`, `keeps_scratch`,
  `writes_result_last`, `needs_home`, `unshared_before_jump`); `Folded` from codegen's own `folded_insts`
  (a value wrongly marked silent is caught as A3, an instruction marked silent that writes is not); the memory half
  of forwarding (the list slot still holds v); `op_operands` and `term_uses`; the emitter's own temporaries
  (x10 slot moves, x16/x17 far loads, prologue, epilogue, call sequences); runtime routines' register use.
- Reads that are not IR operands besides fact 11's: `CheckTestedAs { later }` (`use_x(.., later, 14)`) and
  StubCloneStruct's deferred put; safe because each value has a later checked IR use. A5 compares a result's home
  against IR operands, not against `read_instead` or forwarded reads; no live case.
- `arm64_vectors_table` cannot catch a hand edit that changes an expected word and the encoder together
  (regeneration needs Docker); `regalloc_imports` is a pattern: spaces are caught now, a named constant is not.

Facts found while counting, each of which shapes a decision below:

1. **The allocator inserts no moves.** `regalloc.zt` (709 lines) is a linear scan over SSA that gives each value one
   home for its whole life: `HomeX`, `HomeD`, or `HomeSlot` with slot words from `stack_slots` by first and last
   points (a `Float2` slot is 3 words). Every move is made by codegen while it emits: the prologue (passing
   registers into the parameters' homes through `parallel_move`, then `load_into` for parameters 8 and up from
   FP+16+8i; codegen.zt 3426-3453), the edges (`edge_moves` 3616, `edge_code` 3630; a `TJump` into an `only_tests`
   block, 3658, moves and then emits the tested block's terminator inline through `inline_test`; `TBranch`,
   3664-3686, calls `edge_moves` to choose its layout) and the returns (3689-3700: `store_from` for index 8 and up,
   `parallel_move` into the passing registers, `transfer_saves(false)`). `parallel_move` (2923) sequences while it
   emits, with x9 as the cycle temp; `move_loc` (2890) moves slot to slot through x10 and has no 128-bit form. So the
   moves the validator must see exist today only as emitted instructions (decision "Move plan").
2. **Calls move their arguments one by one** (`call_func` 5192, one `move_loc` per argument). That is safe only
   because no operand of a call sits in x0-x8 or d0-d7: a call writes those at any time during the instruction (the
   early-write rule), and the allocator gives no value that touches a call a home there. The validator checks the
   rule (A4), not the sequence.
3. **Folded values are read where codegen reads them, not where the IR says.** Fused compares, `feeds_select`
   values and the carries of `carries_left_in_flags` (codegen.zt 1443) set flags only; `flags_code` reads their
   operands at their own position. A `bit_test_ands` result is not computed; its consumer reads the `band`'s operand
   later. A `select_increments` result is not computed either; the `OSelect` template reads the increment's base at
   the select. `block_code` skips both folded instructions (3484-3489), so they write nothing: a result that took
   the dying base's home (`wrapping_add` is `writes_result_last`, 1069) is valid. A small constant used only as an
   immediate has use count 0; `use_x` materialises it in a scratch register (2708-2715). "Needs no home" means
   `needs_home` is false, and such a value still gets `HomeSlot` and a slot, because `first_points` is taken before
   the `needs_home` filter (regalloc.zt 108-114, 163); codegen writes some of these slots (an unused parameter in the
   prologue, 3445; an unused block parameter in `edge_moves`, 3621; an unused result, 2743 and 5223). A validator
   that took the IR at its word would reject every fold (decision "Validator", reads).
4. **No `Float2` crosses a block or a call.** Only `slp.zt` makes them, inside one block (`rewrite` over one block's
   view), so none is a block or function parameter or an edge argument today. A planned move of a `Float2` would lose
   its upper half (the moves are 64 bits wide), and a call keeps only the low 64 bits of d8-d15 (AAPCS64), which is
   why the allocator sends a `Float2` that crosses a call to a slot (`candidates` 500). A9 checks both.
5. **The pool and the clobber sets are constants**, `regalloc.zt` 13-24: X_POOL 19-27, X_SCRATCH 0-8 (pool order
   x1..x8 then x0, `scratch_kept`), X_ARGUMENTS 8, EVERY_SCRATCH 511, D callee-saved 8-15, D caller-saved 16-31, D
   arguments 3-7. Their order is load-bearing for byte identity (`candidates`: scratch, then x19-x27; a Float that
   crosses a call d8-d15; a Float2 that crosses a call none; otherwise d16-d31, then d3-d7 unless the span touches a
   move point, then d8-d15). Move points are call points, return points and point 0. `scratch_kept` and `touches`
   are inclusive (a write at any time during the instruction), `crosses` is strict (after the operands are read,
   before the results are written). `free_home` takes the argument-register hint only if the pool holds it (the
   port-limits mutation removes that test); `hints_of` lets an `OSetField`, `OSetIndex` or `OSetItemFields` result
   take the dying base's home, and a result an operand's home only when `writes_result_last`. `passing_register`
   (codegen.zt 1951) puts parameter i < 8 in d<i> if it is a Float and in x<i> otherwise: the index is the position
   in both classes.
6. **`liveness` is shared**: `regalloc.liveness` is imported by `unique.zt` too. The validator needs no liveness (it
   tracks what each place holds, not what is live), so it imports none.
7. **The engine's guest allocator is another one**: `wasm_homes.zt` (500 lines) gives the wasm engine's guest locals
   their homes (`HomeConst`, through, zeroed) for `wasm_native.zt`. §5.5 does not name it, and this plan leaves it
   out (For the user's yes, 3).
8. **`llvm-mc` leaves PC-relative fields open.** In `alpine:3.23` (3.23.8, digest
   sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2) with `llvm21` and `lld21` (LLVM 21.1.2,
   binaries in `/usr/lib/llvm21/bin`, `ld.lld` on PATH), `llvm-mc -triple=aarch64 -mattr=+crc,+aes,+sha2,+sha3,+dit
   -show-encoding` gives the word of every form tried that is not PC-relative (add, msr dit, sha512h, crc32x, fmov d
   #-0.5, a logical immediate) and leaves a PC-relative fixup as `A` placeholders. `-filetype=obj` resolves b, cbz and
   tbnz to local labels; adrp and `:lo12:` stay relocations until `ld.lld -Ttext=0x400000` resolves them (checked with
   `llvm-objdump`). Alpine drops old package revisions, so the pin is the image digest and the llvm major, and the
   generated file prints `llvm-mc --version`. `llvm-mc` is a cross assembler, so any host's Docker can generate. The
   verify image (plain `alpine`, tools/verify.sh:223) is not touched: vectors are generated once and committed.
9. **Golden picks up test modules by itself**: it runs `zontan test` on every `compiler/*.zt` with a `^test ` line
   (tests/golden.sh:806), so a test-only module under `compiler/` runs in every verify without being in the
   self-build. `arm64.zt` makes 241 of its 268 functions `pub`; `and_imm_of`, which today's logical-immediate test
   uses, is private, so a test module reaches the logical immediates through `logical_immediate` and `and_imm`.
10. **A backend error is reworded on its way out**: `zontan.zt` prints an `Err` of `build` as "native backend does not
    support ... yet" at 390 (`print_branches`) and 1662 (`native_binary`); `engine_image` prints it as it is (1798).
11. **One home read is not an IR operand.** An `OIndex` whose (list, index) pair is in `fg.stored` (codegen.zt
    4235-4240) is emitted as `forward_item` (4520), a move from the home of the item stored or loaded earlier. That
    item is no operand of the `OIndex`, so neither the allocator's liveness nor a rule on operands sees the read.
    `track_stored` (3511-3545) protects it: it empties the map on `calls_code`, a dup-like operation or a memory
    write, and drops an entry when a result takes the item's home. It does not empty the map on an operation that
    does not keep scratch and is none of those (`keeps_scratch` 856-882 answers false for most heap operations), so
    an item that died in x1-x8 and was overwritten by such a template could be forwarded. Not probed: it may be a
    live hole (step 0).
    **Probed 2026-12-13 at step 0 (main a6ee11ef): a LIVE HOLE.** `probes/f11_forward_clobber.zt`
    ([memory-safety/probes](memory-safety/probes/)): an `Int` item loaded by `OIndex`, last used by an `arith`
    (so the allocator may give it x1-x8), then `concat` or `push` (neither keeps scratch nor clears `fg.stored`),
    then the same `xs[i]`. With `--no-opt` the second read is forwarded from the clobbered register on macOS, Docker
    arm64 and x86-64: `joined` and `pushed` print other values than their `want`, `pushed` a value shaped like a
    heap address. The optimized build and wasm print the right values: CSE merges the second read in every shape
    tried, and the wasm generator does not forward. `made` (struct: `alloc_class`'s fast path leaves x1-x8) and
    `literal` do not clobber the item's register in practice; `stored` (an `OSetIndex` item) reads right. Heap
    items were not seen forwarded wrong (a `dup` clears the map). The allocator's rule (`scratch_clobbers`: an
    instruction that does not keep scratch writes all of x0-x8) is the rule `track_stored` must follow; the fix goes
    to its own branch from main.
    **Fixed 2026-12-13, merged into local main cd7f5fb6** (branch fix-forward-clobber, 93c43a99 + 8317a21a):
    `track_stored` drops every entry whose item lives in a scratch register (`regalloc.is_scratch`, x0-x8) when
    `!keeps_scratch(inst)`. The review found one more live shape on main: an `OIndex` item forwarded across an
    `OSetIndex` at another index of the same list (`keep_other_slots` re-inserts the entry; the store template does
    not keep scratch), `--no-opt` printed a heap address. Fixture `tests/native/forward_after_clobber` (concat, push,
    that `OSetIndex` shape, two items forwarded at once). Byte identity (`ZT_BI_GOLDEN=1`): every optimized build
    the same; 12 `--no-opt` builds differ (forward_after_clobber, slot_forwarding, s42-archives, archive_paths, on
    each native target). Verified on the Ubuntu host, Docker arm64 and `--mac`; one top tier review, no finding. For
    step 3 the forwarded reads that the validator recomputes are the ones `track_stored` keeps after this rule.
12. **The record's name.** `ir.zt:20` has `pub enum Target` already, imported by codegen.zt:6, so the record is
    `Machine`. Strictness and the forced degrade are read from the user program for both programs, as
    `asm.guard_heap = user.guard_heap` is (codegen.zt 1503): the runtime program is another `IrProgram`.

Decisions:

| Question | Decision |
|---|---|
| Modules | `compiler/regalloc_check.zt` (module `regalloc_check`), the validator: estimate 600 lines and 400 of unit fixtures. It imports `ir`, `types`, `lib/`, and from `regalloc` only the types and the record (`Home`, `Allocation`, `Machine`, `Place`, `Move`, `MovePlan`, `NO_SLOT`, `arm64_machine`), never `liveness`, `allocate` or `is_callee_saved`, so that it shares none of the allocator's reasoning. A golden job `regalloc_imports`, like `generator_imports` (tests/golden.sh 455), fails on any other import and on a register literal (`(HomeX\|HomeD\|PlaceX\|PlaceD)\([0-9]`) anywhere in the module, fixtures included: fixtures name registers through the record |
| Target record (X1) | `pub struct Machine` in `regalloc.zt`, ordered lists: `free_general` [x1..x8, x0] (allocatable; written at any time by a call and by an operation that does not keep scratch), `saved_general` [x19..x27], `free_float` [d16..d31] (written by a call after its operands are read), `argument_float` [d3..d7] (allocatable away from move points; written by a call at any time), `saved_float` [d8..d15] (a call keeps their low 64 bits), `passing_general` [x0..x7], `passing_float` [d0..d7]. `arm64_machine()` is the only value; the scratch mask is derived from `free_general`. `allocate` takes the record, `is_callee_saved` and codegen's `passing_register` read it; byte-identical. A unit test of ABI facts kills a record mutant that would fool the allocator and the validator together: the five allocatable lists pairwise disjoint, the saved lists AAPCS64 callee-saved registers only, no x16-x18, x28-x31 or sp in any list, the passing lists exactly x0-x7 and d0-d7 |
| Move plan | `pub enum Place { PlaceX(Int), PlaceD(Int), PlaceSlot(Int) }` (a slot by its word), `Move { dst, src }` in places (codegen's `Move` of `Loc`s, 260, goes) and `MovePlan { entry, edges, returns }` (edges per block per edge index, returns per block) in `regalloc.zt`. Codegen computes the plan after `allocate` and before `prologue`: `edge_moves` in places, and `parallel_move` split into a pure sequencer (x9 as the cycle temp, the same choice order) and an emitter that maps a place to a `Loc`. The plan holds the moves in emission order, temp moves included, so the validator replays exactly what is emitted. `edge_code`, `term_code`, `inline_test` (which reads the tested block's entries), the prologue and the return read the plan. Byte-identical. Calls are not in the plan: their argument moves, their results moved one by one from the passing registers (5220-5225) and `shared_enter_code`'s moves (7316-7325) belong to templates and are covered by A4 (fact 2). The thunk and unit-entry adapters (2006-2010, 5051-5054) use `passing_register` outside `gen_func`; they stay trusted and must stay byte-identical at step 1 |
| Validator | `check_allocation(func, allocation, plan, saves, machine, the five callbacks, folded)` returns the first rejection (block, value, rule, reason) or none. `folded` is what codegen computes already: the flag-only values, `bit_test_ands`, `select_increments`, and the forwarded reads of fact 11, which become a pure function of the block and the homes computed before emission (the same decisions as `track_stored`, byte-identical); a forwarded `OIndex` reads the item's home (A3). Forward dataflow over the contents of places: the state of a block holds, for each place of a dense per-function index (the homes' places, the passing registers, every place a plan move names), the value it holds or a negative code for why it holds none (never written, cleared by a call, by an operation, by a jump, predecessors disagree). Meet is agreement; an unvisited predecessor is ignored; blocks in reverse postorder until nothing changes; a block the dataflow never reaches is a rejection. Entry: parameter i < 8 in the passing register of its class at index i, then the plan's entry moves, then parameters 8 and up written into their homes. Per instruction: reads (the operands; a folded value's read is a read of what its consumer reads instead: a `select_increments` result reads the base at the select, a `bit_test_ands` result the `band`'s operand at the consumer; a flag-only compare reads its operands at its own position; a value whose `needs_home` is false is skipped for reads only, and its writes, by moves and as a result, are modelled), then early writes, then late writes, then results; a folded instruction defines nothing. Terminator: the jump's `make_unique` of each list in `unshared_before_jump[block]` (block_code 3494; the callback hands the validator the list, not a Bool) reads that list's home and, when the list is not empty, clears `free_general`; then its uses, then each edge's moves replayed from the block's end state, its parameters checked and defined, the result met into the target. Rules A1-A9 below. A slot's width comes from the validator's own table (`Float2` 3 words). A9 and the reachability of blocks do not depend on the allocation and are checked first (decision "Modes") |
| Where | In `gen_func` (codegen.zt 2552) after the plan, before `prologue`, in every native build: both programs, every native target (the x86-64 program is the translation of the validated arm64 allocation), the engine image's host program and `zontan ir --branches`. Not wasm or web: their generators allocate nothing |
| Modes | `ZONTAN_SAFE_IR=strict` (stage 5's variable; whichever stage merges first adds the reading) is stored as `IrProgram.strict_checks`, set beside the other environment flags in `native_binary` (zontan.zt 1651-1653), after `apply_passes` in `engine_image` (around 1769) and in `print_branches` (375). Strict: the build fails with `regalloc: <user\|runtime> f<index> <name> b<block> v<value> <rule>: <reason>`, which zontan.zt 390 and 1662 print as it is, without the wrapper of fact 10. User mode, the default: a function rejected by A1-A8 is allocated again with every value that has a first point (every parameter and every result, the values `stack_slots` gives a slot today) in frame slot words of its own (no sharing, no registers), and the plan and the validator run again; a second rejection is an internal error. That allocation is valid for homes whatever liveness says; the template temporaries (x9-x15, d0-d2) are outside the record and are covered by test (decision "Forced degrade"). The degrade grows frames: one over 16,384 bytes gains the prologue's stack test, one over 2,048 bytes is charged under a memory limit (codegen.zt 756-762, rt.zt 22, 166), so a degraded program can abort on depth or be refused memory where the normal build runs (For the user's yes, 1). A9 and an unreachable block are no allocation's fault: in both modes they are internal errors, which step 3 measures at zero; if unreachable blocks occur, step 3 brings the choice (a pass removes them, or the validator skips them and counts them) to the user. Silent, no note line: a line needs `build`'s result changed at stage 5's call sites, and our suites run strict. No report mode. Strict is set where stage 5 sets it: tools/verify.sh, tests/golden.sh, tools/fuzz.zt, the bench runners. Byte identity is measured in user mode: a degrade would show as a difference, so the same run proves zero rejections |
| Forced degrade | A test-only variable, `ZONTAN_REGALLOC_DEGRADE=all` (`IrProgram.degrade_all`), sends every function of both programs down the degrade path as if rejected. An all-slots function is a configuration no suite has run, and template temporaries are where such configurations break ([x64-architecture](x64-architecture.md) §10: a spilled select operand overwrote the cached items address, found only when the pool was cut). So step 4 runs, once, the whole golden suite, the self-build fixed point and the 1,000 fuzz programs with it, in strict mode (the slot allocation must pass the validator); then a golden job `regalloc_degrade` keeps a fixed set of golden native programs (a call-heavy one, floats, an edge cycle, more than 8 parameters, a large frame) built with it in every verify, output compared with the expected files |
| Encoder vectors | A table `tools/arm64_vectors/forms.txt` (one row per encoder or emitter: name, operand classes, syntax template; and a `helpers:` list), a generator `tools/arm64_vectors.zt` that runs the pinned image through `std.process` (`-show-encoding` for plain words, `-filetype=obj` and `llvm-objdump` for branches, `ld.lld -Ttext --no-relax` for page fixups, so that the linker does not rewrite a near adrp and add pair; step 6 checks that it would), and its output committed as the test module `compiler/arm64_vectors.zt` (generated; its header names the image digest, the llvm major, the full version and the command). Cases: a base case with every operand at a distinct middle value (so swapped fields show), then each operand alone at each value of its class (registers 0, 1, 15, 28, 30, and 31 as zr or sp by class; immediates at both ends of their encodable range and one step in; scaled offsets per scale; every condition; shifts 0, 1 and the largest; every lane), then one case with every operand at its largest; about 2,000 cases. Exhaustive: all 5,334 64-bit logical immediates, which the generator enumerates by its own formula (element size, run length, rotation), through `logical_immediate` and `and_imm`, and all 256 `float_imm8` values both ways; `mov_imm` values chosen to reach each of its choices; each fixup kind at the ends of its range through `resolve` with a chosen `Layout`, the far targets as absolute symbols (`--defsym`) rather than labels in a section, so no object is hundreds of megabytes. Emitters used outside `gen_func` and reachable only through `resolve` are a row class of their own. A golden job `arm64_vectors_table`, two-way and without Docker: every function of `arm64.zt` is a row or a helper, and every row names a function. The file is regenerated only by the tool, and a regenerated file that differs is explained in its commit. Today's hand-made "match clang" tests stay. The x86-64 generator stays where it is, outside the repository |
| Touch points against stage 5 | `regalloc.zt`; codegen.zt `gen_func` 2552-2577, `Move` 260, 1951, 2890-2945, the prologue 3426-3453, 3616-3700 (edges, `term_code`), `inline_test` 3717, `track_stored` 3511 (the forwarded reads as a pure function); ir.zt two `IrProgram` fields and their two constructors (lower.zt:252, inline.zt:522); zontan.zt 375, 390, beside 1651 and 1662, around 1769; new files; the golden job list (tests/golden.sh 815, where stage 5 adds jobs too: a trivial conflict); the strict variable in the scripts (stage 5 step 10 sets the same). Whichever branch merges second rebases |
| Time | Stage 7's own share at most **1.02x** of the self-build on the Ubuntu host (expected about 1.01x from the dense estimate); peak within +2%; hello world reported. 1.05 x 1.02 = 1.071 leaves stage 6 about 1.027x of the shared 1.10x. If missed: profile; skip the meet's iteration in functions without a loop; clear by the record's lists as dense index ranges. No function is skipped |
| Seeds | No refresh, unless the old seeds cannot compile `compiler/` |

The rules, each a rejection with its id:

- **A1** Every home is in the record's lists for its value's class (general: `free_general`, `saved_general`;
  float: `free_float`, `argument_float`, `saved_float`), and every slot lies inside `slot_words` with its width.
- **A2** Codegen's `saves` cover every home in a saved list and hold no home outside the saved lists (the validator computes that set from the record):
  a missing one leaves a callee-saved register clobbered, an extra one is reloaded at the return and overwrites a
  returned value (review finding before the merge; mutant `saves_hold_return_register`).
- **A3** A read finds its value in every place of the value's home.
- **A4** No operand, result or terminator use is in a place its instruction writes early: an operation that does not
  keep scratch writes `free_general`; a call writes `free_general` and `passing_float`; a clearing jump writes
  `free_general`.
- **A5** A place of a result's home overlaps a place of an operand's home only if the instruction has one result
  and `writes_result_last` holds, or the operand is the in-place base of `OSetField`, `OSetIndex` or
  `OSetItemFields` (a `Float2` slot is 3 places).
- **A6** After a call, the places of `free_float`, `passing_float` and `free_general` are cleared, and so is a
  `saved_float` place that holds a `Float2`; a later read of a cleared value reports A6 with the call.
- **A7** After the plan's entry moves and the loads of parameters 8 and up, and after an edge's moves, every
  parameter's home holds its argument.
- **A8** After the return moves, the passing register of each returned value's class at its index (below 8) holds it.
- **A9** (checked on the IR, before allocation) No plan move carries a `Float2`, and no `Float2` is a parameter, an edge argument, or an operand or result
  of an instruction that calls code.

Alternatives, and why not:

- **The validator inside `regalloc.zt`, or reading its `liveness`.** It would share the allocator's reasoning: a
  liveness bug would fool both. The import job holds the line.
- **Recording the moves as they are emitted.** The check would come after the function's code is in the assembler,
  so a degrade would have to roll back labels, fixups, data and stubs. The plan is one refactor with byte identity
  as its bar.
- **The validator derives the moves itself** from homes and edge arguments. Then codegen's sequencer and its temp
  go unchecked, and the mutant "the sequencer picks a move whose destination is still a source" survives.
- **Failing a user build on a rejection.** It hands an agent a failure it cannot fix (§9 item 3); the slot
  allocation is valid for homes whatever the analysis says. A9 and an unreachable block stay build errors, since no
  allocation repairs them.
- **Rebuilding the function without the optimizing passes**, as stage 5 does for its rules. The IR is not what was
  rejected; allocating the same IR again in slots is the smaller change.
- **A report mode, or a note line in user mode.** Both need `build`'s result changed at stage 5's call sites, and the
  suites run strict; it can come with stage 5's report mode later.
- **Expected words written by hand**, as today. No independent oracle per field, and 27 encoders have no case.
- **`llvm-mc` at verify time.** Every verify image would need llvm and a pin; generated and committed, the vectors
  keep verify unchanged and offline.
- **The generator in Python**, like the x86-64 one. Repository tools are written in Zontan, and `std.process` runs
  Docker.
- **Validating `wasm_homes.zt` too.** Another allocator with another shape (guest locals, constants, zeroing); it
  needs a validator of its own (For the user's yes, 3).
- **A full machine-code validator.** §6.

Order of work, one commit each; every step that changes `compiler/` ends with a fixed point:

| Step | Content | Verify point | Model |
|---|---|---|---|
| 0 | Preconditions: the probe of fact 11 (an item forwarded after it died in x1-x8 and a template that does not keep scratch ran between; native, `--no-opt`, the three targets): if it reads a wrong value it is a live hole on main: stop, tell the user, fix it on its own branch from main before step 1; the counts again if main moved; the `s7-base` compiler from the branch point at `~/.cache/zontan-native/s7-base/zontan`; the base self-build time and peak and a hello-world build on the Ubuntu host, or stage 5's step 0 numbers if it has run; check that the byte-identity set (`zt-byte-identity`, `ZT_BI_GOLDEN=1`) holds every `bench/perf` program on the three native targets (X1's bar), and extend its list if not | no compiler code | mid medium |
| 1 | X1: the record; `allocate`, `is_callee_saved` and `passing_register` read it; the ABI test | byte-identity against `s7-base`: none different; Ubuntu verify | large high |
| 2 | The move plan: `Place`, `Move`, `MovePlan`, the pure sequencer and the emitter; every move site of fact 1 reads the plan | as step 1 | large high |
| 3 | The forwarded reads as a pure function (fact 11) and the `unshared_before_jump` list handed over; `regalloc_check.zt`: the dataflow and A1-A9, called from `gen_func`; any rejection fails the build (no modes yet). Fixtures: each rule rejected with exactly its id, each with an accepted twin that differs in one place, and one per fold of fact 3 and fact 11. The golden job `regalloc_imports` | zero rejections over the byte-identity set; golden on the Ubuntu host, Docker arm64 and `--mac`; the benches; 1,000 fuzz programs; byte-identity: none different | large high |
| 4 | Modes: `strict_checks`, the user-mode degrade, the `regalloc:` line through zontan.zt 390 and 1662, `ZONTAN_REGALLOC_DEGRADE` and the golden job `regalloc_degrade`; strict set in the scripts | byte-identity in user mode: none different; once with the degrade forced: the whole golden suite, the self-build fixed point, 1,000 fuzz programs; `regalloc_degrade` passes; Ubuntu verify | large high |
| 5 | Time and peak against step 0, hello world; the fallbacks of decision "Time" if the share is missed | the time bar | mid medium |
| 6 | Encoder vectors: `forms.txt`, `tools/arm64_vectors.zt`, the generated `compiler/arm64_vectors.zt`, the golden job `arm64_vectors_table`. A mismatch on a form codegen emits is a live bug: stop, tell the user, fix it on its own branch from main | every vector passes; the table job passes; Ubuntu verify | large high |
| 7 | Mutation, below | every mutant killed as the table says; survivors closed or listed | large high |
| 8 | Docs: this plan as built, with numbers; §7 row 7; port-limits §5 (the two regalloc rows caught at build time); x64-architecture §9 X1 done; §8 item 4's wording; Sources | docs | mid medium |

Bars:

- **Rejected at build time** (§7 row 7): each of the two port-limits mutations, in its record form (`scratch_clobbers`
  without x1, `free_home` without the pool test), makes the self-build fail in strict mode with a `regalloc:` line.
- **Zero rejections in strict mode** on the self-build, golden (native and `--no-opt`, on the Ubuntu host, Docker
  arm64 and `--mac`), `bench/perf`, `bench/shapes`, `bench/tasks`, 1,000 fuzz programs (seeds 1 to 5) and the
  byte-identity set (which holds `--parallel-always` and an engine image).
- **Byte-identical binaries**: every step against `s7-base`, in user mode; X1's bar (every `bench/perf` program on
  the three native targets) is part of it.
- **No register literal in the validator** (X1's bar) and its imports, both by `regalloc_imports`.
- **Self-build time**: stage 7's share at most 1.02x on the Ubuntu host, step 5 against step 0, in strict and in user
  mode alike; peak within +2%; a hello-world build reported. The shared +10% of §7 is measured by whichever of stages
  5, 6 and 7 merges last.
- **Fixtures**: every rule A1-A9 rejected with exactly its id, each with an accepted twin; one per fold.
- **Degrade**: with every function degraded, golden, the self-build fixed point and 1,000 fuzz programs pass once in
  strict mode (step 4); `regalloc_degrade` in every verify.
- **Vectors**: every encoder and emitter of `arm64.zt` has generated cases and all pass; every function is a row or a
  named helper; all 5,334 logical immediates, all 256 `float_imm8` values, each fixup kind at the ends of its range.
- **Mutation**: as the table below says.
- **No seed refresh.**

Mutation:

| Spec | Mutants | Must be killed by |
|---|---|---|
| `tools/mutants/regalloc_check.jsonl` | each rule A1-A9 dropped; a call clears nothing; the early-write set empty; the meet keeps the first predecessor; no iteration; a move replayed as dst := dst; the edge check before the moves; arrival read from index + 1; the saves check skipped; a `Float2` kept in a `saved_float` place across a call | a unit fixture |
| `tools/mutants/regalloc.jsonl` with `regalloc_cases.sh` | the two port-limits mutations in their record form (`scratch_clobbers`' mask without x1, `free_home` without the pool test); `conflicts` ignores a touching point; `dying_home` shares a home with an operand that does not die; `scratch_kept` skips the last point; a crossing Float given `free_float`; a crossing Float2 given `saved_float`; `touches_moves` ignored (rejected only where a call's operand or result lands in `argument_float`: at returns and at point 0 the moves are parallel, so survivors there are equivalent and listed); `stack_slots` `>=` made `>` (equivalent where the instruction is `writes_result_last`); `liveness` one round only; codegen: the sequencer picks a move whose destination is still a source, `saves` misses the last callee-saved home, `edge_moves` drops the last argument, the entry plan skips the last register parameter | a rejection in strict mode over a fixed set (a call-heavy program, the golden native programs, the self-build). The run records per mutant whether the validator rejected it; a mutant killed only by a failing golden case is a validator gap, explained |
| one case of `regalloc.jsonl` in user mode | `free_home` without the pool test | the program builds degraded and prints the right output |
| one more case of `regalloc.jsonl` | the slot allocation of the degrade skips unused parameters | `regalloc_degrade` (the build stops at `slot_of`'s internal error or the validator rejects) |
| `tools/mutants/arm64.jsonl` | a field shifted; rd and rn swapped; a wrong scale; an inverted condition; sf dropped; the logical immediate's N bit dropped; a branch off by one word; the adrp page off by one | `zontan test compiler/arm64_vectors.zt` |

Risks:

- **The record states template behaviour anew.** Which registers an operation, a call or a jump writes, and when, is
  written down for the first time. A mismatch with the allocator shows as a rejection at step 3 and is settled by
  reading the template's code; a real allocator bug goes to the user and onto its own branch from main.
- **Shared and trusted**: `op_operands`, `term_edges`, `term_uses`, the five callbacks and the folded sets are read by
  both the allocator and the validator; so are the template temporaries outside the record (x9-x15, d0-d2), which no
  rule models. An operand they miss is invisible to both. Named in the as-built text with
  §8.
- **The plan refactor can move bytes.** Byte identity at step 2 catches it.
- **Folded reads modelled wrongly** give false rejections; one fixture per fold, and step 3's measurement.
- **A block the dataflow never reaches** is a rejection. If the final IR holds unreachable blocks they show at step 3
  and are settled there (stage 5's V1 may say the same).
- **Time.** About a million values per self-build through one more forward analysis. The fallbacks are in decision
  "Time".
- **A vector finds a live encoder bug.** Step 6 stops for the user.
- **Fact 11 is a live hole.** Step 0 stops for the user; the fix goes to its own branch from main, and stage 7 then
  checks the forwarded reads like any other.
- **Package revisions move inside llvm21.** The digest pins the image; the header records the version, and a
  regeneration that differs is explained.
- **Merging with stage 5**: the touch points above; the later branch rebases.

For the user's yes:

1. **The user-mode degrade to frame slots**, silent, and `ZONTAN_SAFE_IR=strict` widened to cover the validator. A
   degraded function has a larger frame, so under a memory limit or near the stack bound it can abort where the
   normal build would run; A9 and an unreachable block are build errors in both modes.
2. **Stage 7's own time share**, 1.02x of the shared 1.10x.
3. **The engine's allocator, `wasm_homes.zt`, stays out of stage 7 and trusted**, and §8 item 4 says so; it says
   today "Tested, with register allocation validated".

Sources: no allocator or allocation-checker source was opened and no paper was read; the dataflow is the textbook
forward analysis of what each location holds. Black boxes: `llvm-mc`, `llvm-objdump` and `ld.lld` 21.1.2 in
`alpine:3.23` (probes 2026-12-13).

#### 5.5.2 Stage 10 part A, as built (2026-12-15)

Part A is the operation matrix without a compiler change: `tools/matrix/generate.zt` writes the programs and
`tools/matrix/run.sh <zontan> <dir>` runs them; golden job `op_matrix` runs it on every non-wasm golden target (skipped
in the `--no-opt` golden pass, `GOLDEN_GUARD_HEAP=0`, since the matrix runs its own legs). Part B (the codegen
(operation, operand form) counter, the coverage bar "every pair a template has", the seeded template mutations) is a
compiler change and waits for stage 5's merge.

- **Programs.** 163: 161 cases (125 base cases, and 36 of them again as `<form>_slot` with 40 live `Int` and 32 live `Float` values
  around the body) and two baselines (`baseline__plain`, `baseline__slot`: the same preamble with no body). Every
  program reads the same input (13, -5, 4, `INT_MAX`, 0, `"hi"`, a 31-byte string), so no operand is a constant the
  optimizer can fold unless the case wants one. The expected output (stdout, then `exit N`) is a literal written into
  the generator by hand, so it is an oracle independent of the code generator; abort cases expect `exit 1`.
- **Legs.** `run` (opt), `run --no-opt`, `run --guard-heap` ("guard heap full" skips the leg, tallied), the wasm
  engine (`build --target wasm`, then `run`; "wasm backend does not support" skips the leg with its message, an
  engine that does not run on the host skips all wasm legs), and with `ZT_MATRIX_X64=tools/oracle_x64.sh` the x86-64
  oracle on an arm64 host. Each leg's stdout and exit must equal the expected file, and its stderr must equal opt's.
  On the Ubuntu host native is already x86-64, so the arm64 templates are reached there only through the translator.
- **Reach.** A case covers its operation only when `zontan ir <case> --passes 30` (the final IR, as built) holds more
  lines of the operation's mnemonic than the IR of its baseline. Every case is measured on every run; an unreached
  case fails the run like a mismatch. This counts operations, not operand forms: whether a `_slot` case's operands
  really sit in frame slots is not measured, part B's counter measures it.
- **First run.** Every leg agreed with every literal (0 mismatches); 30 cases did not reach their operation, all of
  them the optimizer's doing, not a wrong value: stores into literal lists forwarded and dropped, closures and
  `Option`/struct values scalarized, tail-recursive helpers turned into loops and inlined, `abs` now a std function,
  ops with no result (`take`, `drop .. keeping`, `inlined`) not matched by a `= op` pattern. They were reshaped:
  lists from the input, values stored into a list that escapes, closures held in a list, non-tail recursion. Every
  case now reaches its operation.
- **Time.** 16 s on the Mac (`ZT_JOBS=6`); the golden cost on the Ubuntu host is in the verify record below.

The 41 `Op` variants of `compiler/ir.zt`:

| Operation | Forms (cases) |
|---|---|
| `OArith` | Int `+`: register, immediate, wide constant, negative constant, overflow, immediate overflow, known range; `-`: register, immediate, constant left side, overflow; `*`: register, power of two, shift-add constants, other constants, overflow, negative overflow; `/`: register, power of two, power of two non-negative, one, magic, magic non-negative, zero, `MIN / -1`, `-1`; `%`: register, magic, power of two, zero, `MIN % -1`; Float `+ - * /`: register, constant; slot forms |
| `ONeg` | Int, Int overflow, Float; slot forms |
| `ONot` | register |
| `OCompare` | Int register, immediate, wide constant, bit test; Bool; Float; `Str` equality inline, heap, mixed, order, heap order; slot forms |
| `OBool` | Bool constant as a list item |
| `OStr` | inline literal, heap literal |
| `OConcat` | inline + constant, heap + heap, inline growing to heap, append loop, empty left side, heap onto inline; slot forms |
| `OMake` | struct with a heap field, variant with fields, static variant, `Option` |
| `OTag` | variant |
| `OField` | struct |
| `OSetField` | unique, shared; slot form |
| `OTakeField` | list field |
| `ODup` | shared text |
| `OList` | scalars, length 0, length 1, text items, inline items; slot form |
| `OConstList` | Int constants |
| `OIndex` | scalar, text, inline item view, past end, negative; slot forms |
| `OSetIndex` | unique, shared, text, past end, inline item, store read back; slot form |
| `OSetItemFields` | one field; slot form |
| `OCopyItem` | copy before the change |
| `OTake` | row of a grid |
| `OBuiltin` | `push` at length 0, through every growth boundary up to 40, shared, text items, inline items; list `concat`; bit operations, shift out of range, wrapping, min/max, float rounding, `Option`/`Result`, text; `sum` |
| `OAddOverflows` | fused `sum`, its overflow |
| `OCall` | recursive, ten arguments, Float arguments, struct result, std `abs` overflow; slot forms |
| `OClosure` | no capture, one capture, many captures; slot form |
| `OCallClosure` | list of functions; slot form |
| `OInlined` | small function |
| `OShow` | failed `requires` |
| `OSelect` | Int, increment, Float (a filtered Float `sum`, `pipelines.zt` `keep_or`); slot forms |
| `OPack`, `OPairSum` | Float dot product over a two-Float struct; `OPack` also from a two-Float item store |
| `OUndef` | scalarized `None` carried by a loop |
| `OTuple` | a `Map` updated in a loop that escapes (`maps.zt`) |
| `OInt`, `OFloat`, `OUnit`, `OVariantField`, `ODrop`, `ODropKeeping` | in every program through the shared preamble (`read_lines` matches `read_line()`, whose `Some` arm drops the option keeping its payload); no case of their own: five shapes tried for a second `drop .. keeping` did not add one |
| `OLane` | no generator: the pairing pass emitted only `OPack` and `OPairSum` for the shapes tried |
| `OBytes` | no generator: `Bytes` is not in the matrix |
| `OParallel` | no generator: emitted only under `--parallel-always` or a `program.parallel` build, and `zontan ir` dumps with parallel off, so the reach measurement cannot see it; the fuzzer's `--parallel-always` leg covers it |

Skips: no `--guard-heap` leg was skipped for a full guard heap; no case was refused by the wasm backend. The float pair
cases build for wasm because a wasm build stops at pass 28 (`WASM_PASS_COUNT`, `zontan.zt`), before
`pair_float_operations`; `wasm_codegen.zt` would reject `OPack`, `OLane`, `OPairSum` and `OParallel`. The wasm leg
runs them unpaired.

## 6. Rejected, or kept for a trigger

- **Containment as the mechanism.** SFI adds work to every memory access of every program, against goal 4, and
  protects only what is outside the sandbox. Running programs through the wasm engine gives up inline strings,
  threads, `Bytes` and sockets (wasm is frozen) for the same partial result. What containment does well, bounding
  what a compromised process reaches, the kernel layer already does under every policy (sandbox.md). The web
  frontend is contained by the browser.
- **Making the policy state read-only in the process.** A bug that gives control of the instruction pointer makes
  system calls directly, so only the kernel layer binds; the gain against data-only corruption does not justify a
  second allocator region with its own rules.
- **A full machine-code validator.** It needs an executable semantics of the arm64 and x86-64 subsets and a relation
  per IR operation; the register allocator's validator takes the part with the best return.
- **Hardware tagging now.** The M4 Pro and its Linux VM have no MTE; Apple's EMTE needs A19 or M5 and is offered
  through Xcode's Enhanced Security around Apple's allocators (whether a program with its own allocator and no
  libmalloc can tag its pages was not verified); AmpereOne has MTE but one cloud did not expose it in March 2026.
  Cost is core-specific (§4). Trigger: a host with MTE that the project can measure on. Kept possible: heap pointers
  use no bit above 47, and the one tagged word, the inline `Str`, sets bit 63 on a value that is not a pointer; the
  stage must strip the tag where the allocator derives a page or region address from an object address.
- **CHERI.** No hardware the project can run on.
- **A proof assistant.** A second toolchain against goal 2's spirit, and a proof binds a model of the compiler, not
  the Zontan code that runs. The exhaustive small-width check of §5.3 covers the arithmetic. Revisit when the
  repository is public and outside reviewers exist.

## 7. Stages

| Stage | Content | Bars | Model |
|---|---|---|---|
| 1 | S1: frame bound, prologue test for large frames, computed `sp` moves, SPEC §6 sentence, fixture from the probe | the probe aborts with a trace at every depth, opt and `--no-opt`, three targets; A/B 1.00x (no code changes in functions below the bound) | large high |
| 2 | `--guard-heap`, wired into golden, the fuzzer and the std suites | the reverted fixes of c9e94db, F2, F3 and F5 each fail under it on Linux arm64; suites green | large high |
| 3 | Total primitives (§5.1) in four parts: typed slots and the task type identity; builders; checked reads and writes with analysis work where a bar misses; syscall buffers and kernels | §5.1 | large high |
| 4 | `decide_checks` and the annotation; the code generator obeys. Done 2026-12-13 (§5.3.1, as built); left to stage 5: V1.14 on wasm and the forwarded read's entry | binaries byte-identical to stage 3: met, 5,262 of 5,332 builds identical, 70 refused by both; self-build 1.008x (own bar 1.02x), peak +54 MB | large high |
| 5 | `safe_ir.zt` V1-V4, V7, strict mode, fixtures, mutation adequacy, the 5-bit check. Plan in §5.3.2 (2026-12-13, approved). Done 2026-12-16 (§5.3.2, "Stage 5 closed"); left to later stages: the R5 rows, V5, V6 | §5.3, §5.3.2. Met: 0 rejected in strict mode, binaries byte-identical (5,673 of 5,753, 80 refused by both), self-build 1.042x user and 1.043x strict after tuning (own bar 1.05x), peak +20 MB, checker mutants 208 of 210 killed (two equivalent; after the merge review, 2026-12-17), no producer mutant survives | top high for the rule set (it defines what "safe IR" means), large high to build |
| 6 | V5, V6, the operand table; V8 once D2 is on main. Rule set: [safe-ir-ownership](safe-ir-ownership.md) (approved 2026-12-17). Done 2026-12-18 (§5.4, as built); owed: the column review of that note's §17 item 7 | zero rejections in strict mode; mutants of `rc.zt` that drop early are rejected; the note's §15. Met: 0 rejected in the strict probe and self-build, `rc_drop_early` rejected, mutants checker 101/101, producers 41/45, 4 equivalent, wasm 4/4; self-build 1.016x (bar 1.03x) | top high for the rule set, large high to build |
| 7 | Register allocation validator, arm64 encoder vectors; plan §5.5.1 (2026-12-13) | the two regalloc mutations of port-limits §5 rejected at build time; build time within the +10% total, stage 7's share 1.02x. Done 2026-12-14 (§5.5.1, as built): both rejected, self-build 1.011x, peak +0.9%, binaries unchanged but 3 `struct_layout` `--no-opt` builds | large high |
| 8 | Numbers, capabilities.md §1 restated with §8 below, native-audit tables re-issued. Done 2026-12-19 (§8, §8.1): counts redone on b84eded6, capabilities §1, direction, x64-architecture W1, native-audit §2 and §3 re-issued; numbers in §8.1 | run time geomean 0.855x of the compiler before stage 1 (one program 1.077x, two at 1.03x), binary text +18%, self-build of one fixed source 1.089x, peak +26% | mid medium |
| 9 | W2 (§10): the seed chain: bridge patches, `bootstrap/chain.sh`, points file, the replay in verify, the refresh rule in bootstrap/README.md | the replay of a refresh reaches the tree's linux-arm64 stage2 byte for byte, and its `--target macos` and `linux-x86-64` builds equal the committed seeds when bootstrap reports them current; the replay under 1 minute | large high |
| 10 | W1: operation matrix generator, template coverage counter, five runs per program | every (operation, operand form) pair a template distinguishes is reached; the seeded template mutations are caught; suites green | large high |
| 11 | W3: `--ir-mutant`, mutation driver | zero checker holes; every rule V1-V7 rejects at least one mutant class | large high |
| 12 | W3: second checker, test-only, its own session | zero disagreements in strict mode on verify and on every mutant of stage 11 | large high |
| 13 | W4: x86-64 on real hardware, the user's machine (§10.2) | bootstrap and fixed point, x64 golden, the S1 probe and the guard-heap suites green on real x86-64, met 2026-12-14; one fuzz hour clean, met 2026-12-17 after the V2.1 fix (§10.2) | mid medium |
| 14 | W5: definite failures rejected at build time (E0306), plan §10.3.1 (2026-12-19), CLOSED UNBUILT 2026-12-19 by the user's decision | §10.3.1 | large high |

Stages 1 and 2 are independent of the rest and of each other. Stage 3 touches `lib/` and the code generator's
builtins widely, so it runs alone on main like the goal-4 gaps. D2 (branch `d2s1r`) should merge before stage 4
changes the IR types. Stage 9 depends on nothing and can run now; stage 10 needs stage 2; stage 11 needs stage 5
(its ownership mutants stage 6); stage 12 needs stage 11; stage 14 needs stage 4.

Three of these run beside the chain, approved by the user as an exception to the one-compiler-branch rule
of [direction](../direction.md) §7 item 5 (the first two on 2026-12-08, the third on 2026-12-14):

- The rule set of stage 5 is written now as a design note, `safe-ir-rules.md`, with no compiler change, beside
  desktop stage 3 and memory-safety stage 3 part 4. Stage 5 is then built from that note in a session of its own.
- Stage 7 starts in a worktree of its own once stage 4 is merged, so that it does not rebase over stage 4's change of
  the IR types and the code generator, and runs beside stages 5 and 6. The validator is a new module that reads the
  allocation; the target record it needs in `regalloc.zt` keeps every binary byte-identical
  ([x64-architecture](x64-architecture.md) §9 X1), and the encoder vectors run at test time only. So stage 5's
  byte-identical bar and the A/B and size bars of the stages are not disturbed.
- Stage 10 part A (the operation matrix generator, its runner and golden job `op_matrix`, §5.5.2) runs beside stage 5
  with no change under `compiler/`, `lib/` or `bootstrap/`, asked for by the user 2026-12-15; part B (the code
  generator's counter, the coverage bar, the seeded template mutations) is a compiler change and starts after stage
  5 merges.
- Stage 14 and stage 10 part B run beside each other and beside the merge of stage 11, each in a worktree of its
  own from main, approved by the user 2026-12-19. Stage 14 touches the checker's reporting and reads `decide_checks`'
  facts, part B the code generator's templates under a test-only counter; both keep normal builds byte-identical.
  Whichever merges second rebases over the first. Stage 8 is documents and measurements only and runs beside any of
  them.
- The rule set of stage 6 is written as a design note, `safe-ir-ownership.md`, with no compiler change, beside the
  build of stage 5. Stage 6 is then built from that note in a session of its own, after stage 5 merges.
- The build-time bar (+10% total, the "Decisions at a glance" row) is shared by stages 5, 6 and 7: whichever of the
  three merges last measures the self-build against the one before stage 5. A miss goes to the user with its cause.

## 8. What stays trusted after stage 8

Stated plainly, so the claim in capabilities.md §1 can be rewritten against it. Counts are `wc -l` of the files
named, on main b84eded6 (2026-12-19); the design counts they replace (estimates, and the lines of 4103c76 and
82c40218) are in the last column.

| # | Part | What the count includes | Lines | Design count |
|---|---|---|---|---|
| 1 | Hardware, kernel, on macOS libSystem's syscall, pthread and sandbox entry points | not lines | | |
| 2 | Seed lineage | `bootstrap/` seeds, tied by `bootstrap/chain.sh` (stage 9) | | |
| 3 | The checker | `safe_ir.zt` 11,062 (V1-V7, the facts of §6, strict and report modes, the reports) and `safe_builtins.zt` 1,629 (the operand table: builtin rows and entry rows) | 12,691 | estimate 2,000 |
| 3 | Definitions the checker reads | `ir.zt` 1,123 and `types.zt` 600: the IR and type definitions it imports, with their helper functions | 1,723 | not counted |
| 4 | Register allocation validator | `regalloc_check.zt` | 1,107 | estimate about 300 |
| 4 | Code generator | `codegen.zt`, `regalloc.zt`, `arm64.zt`, `layout.zt` (templates, register allocator, arm64 encoder) | 12,259 | 8,975 |
| 4 | Object writers | `elf.zt`, `macho.zt` | 1,071 | 766 |
| 4 | x86-64 | `x64.zt`, `x64_translate.zt`, `x64_decode.zt` | 4,973 | 3,695 |
| 5 | Runtime | `rt.zt`, `threads.zt`, `regions.zt` (allocator, count paths, walks, thread start and join, D2's region code) | 12,984 | 6,314 |
| 5 | Kernels | `hash_kernels.zt`, `gcm_kernels.zt` | 1,169 | 1,435 |
| 5 | Feature shims | `signals.zt`, `children.zt`, `terminal.zt`, `desktop.zt`: assembly emitted only into a program that uses the feature (signals, child processes, terminal, `std.desktop`) | 3,334 | not in the design |
| 6 | Capabilities, beyond memory safety | the effect checker and the policy code in `lib/runtime.zt` | not counted | unchanged |

Not in the list: the 35,326 lines that leave the base (was 26,053): the frontend (`lexer`, `parser`, `check`,
`declare`, `body`, `exhaustive`, `ast`: 9,071), `lower.zt` and every pass, including `bounds.zt`, `rc.zt`,
`decide.zt` and `writes.zt`, which write the witnesses the checker verifies (26,255, with `ir.zt` taken out); and
std, 54,157 (was 32,609): `lib/runtime.zt` and `lib/runtime_math.zt` 11,320 and `lib/std/*.zt` 42,837. The wasm
backend and engine (9,039 lines) are outside the native claim; the engine confines a module to its reservation, as in
§1. Not counted at all: the driver `zontan.zt` and the small utility modules, `stdlib.zt` (the std source embedded
as text), and the test-only modules (`arm64_vectors.zt` 18,143, `error_fixtures.zt`, `wasm_engine_cases.zt`).

Sums. The trusted native part on arm64 is 46,338 lines (checker and definitions 14,414, validator 1,107, code
generator and writers 13,330, runtime and kernels 14,153, feature shims 3,334), 51,311 with the x86-64 translator.
The design said about 20,000 and 23,000. The checker is six times its estimate because it carries the whole rule set
(V1-V7) and the reports; the runtime and the code generator grew with the features merged since (tasks, child
processes, terminals, signals, regions, `std.desktop`), none of them part of the claim's design. What the claim no
longer rests on is the reasoning part: today's 155,842 lines (101,685 of compiler without the embedded std copy and
the test modules, 54,157 of std) have 51,311 on the trusted side, none of which reasons about the program being
compiled except the checker, which decides a property of the final IR and never compares it with the source.

Where each item is tested, on main: the arm64 encoder against `llvm-mc` vectors and the register allocation by the
validator (stage 7); the code generator's operations by the operation matrix generator and its golden job `op_matrix`
(stage 10 part A); the runtime and kernels under `--guard-heap` (stage 2), on real x86-64 hardware since stage 13; the
checker by mutants of its rules (208 of 210 killed, two equivalent, stage 5; `rc.zt` ownership 101 of 101, stage 6)
and by the 5-bit exhaustive check; the seed lineage by the chain replay in verify (stage 9). Not on main and so not
claimed: the coverage counter and seeded template mutations (stage 10 part B), the IR mutation driver (stage 11, merged
after this count, 0 holes in its runs), the second checker (stage 12) and the warnings of stage 14.

Not covered by any stage: side channels, resource exhaustion, the fail-stop of §3's walks.

### 8.1 Numbers after stage 8

Measured 2026-12-19. Old is 82c40218, the compiler before stage 1 (merge 86c15118 of 2026-11-26). New is main aa8fa72f
(stage 11 merged). Each side built by its own `bin/zontan`, the same bench sources (`bench/perf/`) built by both, on
the same machine, one heavy job at a time. The old compiler is 1,314 commits behind: every figure below is the
whole distance, memory safety and everything else that landed since (threads, the compile-speed and assembly work,
std growth). It cannot be split per stage here; the per-stage bars are in the §7 rows, each measured against the stage
before it.

| What | Result |
|---|---|
| Run time, linux-arm64 in Docker, best of 7, 19 goal-4 programs | geomean new/old 0.855x; 11 programs between 0.95x and 1.03x, 7 faster by 17% to 53% (sort_structs 0.47x, bytecode 0.55x, stats 0.58x, report 0.68x, pipeline 0.74x, group_by 0.82x, parser 0.83x), 1 slower: grid 1.077x. Over 1.02x: binary_trees 1.030x, fannkuch 1.026x, grid 1.077x. Peaks equal except json 193 to 177 MB and parser 65 to 52 MB |
| Run time, linux-x86-64 on the Ubuntu box .140 (the .242 box was unreachable), best of 7, 10 programs | 0.954x binary_trees, 0.833x fannkuch, 0.298x nbody, 0.999x interp, 0.968x tokenize, 1.005x grid, 0.938x json, 1.019x ledger, 0.818x calls, 0.820x parser; none over 1.02x |
| Binary size, linux-arm64, 21 programs both compilers build | text geomean 1.185x, file 1.104x; hello text 64,896 to 75,168 B, file 81,264 to 150,680 B (the runtime grew since the old compiler); ledger, report and hmac files +45% to +47% (they link std modules that did not exist as one block before) |
| Self-build time, one fixed source (the old tree's `compiler/zontan.zt`) built by each compiler, 3 runs | 5.37 s to 5.85 s, 1.089x; peak 385.6 MB to 485.2 MB, +26% |
| Self-build of each compiler's own tree | 5.5 s to 9.6 s, peak 386 MB to 788 MB: the compiler grew with the checks, and this is not a measure of the bar |

Bars against them. Run time: the geomean bar (<= 1.01x per stage) holds many times over in total, but the bar on single
programs does not hold in total for grid (1.077x on arm64, 1.005x on x86-64) and binary_trees and fannkuch (1.03x on
arm64 only); the figure cannot say which stage cost it, and each stage's own record (§7) shows the bar met against its
predecessor. Size: the +1% per stage bar cannot be judged from a total; text +18% over 12 stages of runtime and std
growth is the number to track forward. Build time: 1.089x for the whole of stages 1-11 on one source is under the +10%
total of the "Decisions at a glance" row; the peak of +26% has no bar and is stated here so the next stage can set one.
Not measured: wasm and macOS binaries, and the programs of `bench/perf/run.py` outside goal 4 that the old compiler cannot
build (code_points, time_format, aead, csv, deflate, regex rows, which did not exist then).

## 9. Expensive to reverse: for approval

1. **Safety is defined on the final IR and checked in every build.** A documented rule set (§5.3, §5.4) becomes a
   contract every future pass must satisfy; a pass whose reasoning the witness forms cannot express must extend the
   forms and the checker together.
2. **Check removal leaves the code generator.** `decide_checks` writes annotations, the IR types change, and
   `zontan ir` output changes with them (golden `ir` fixtures are re-issued once).
3. **A rejected witness degrades instead of failing the build** (kept check, or the function rebuilt without the
   optimizing passes), with strict mode in the project's suites. The alternative, a build error, hands an agent a
   failure it cannot fix.
4. **`std.native` loses every value-dependent primitive and the `object_at` family**; std bodies are rewritten onto
   checked operations, builders and typed slots. About 700 call sites change.
5. **SPEC §6 gains the stack sentence** (§3), and the task record gains a type identity word.
6. **Not done**: SFI or wasm containment, hardware tagging, a proof assistant, a full machine-code validator. Each
   has its trigger in §6.

Decisions (2026-11-25): items 1, 2, 3 and 6 approved. Item 4 waits (decided per stage when it starts). Item 5: the stack
sentence is approved and in SPEC.md; the task record type identity word waits.
Decisions (2026-12-05): item 4 is approved for stage 3, and the task record type identity word of item 5 is
approved; stage 3 part 1 (typed slots and the task type identity) starts on branch `memsafe-s3`.

No object layout changes. No SPEC semantics change beyond item 5.

## 10. Weak points against Rust after stage 8, and how each is closed

After stage 8 four parts of the claim rest on less scrutiny than Rust's do. A fifth difference, rejection at compile
time, comes last because it is smaller than it looks.

| Weak point | Rust's answer | Zontan's answer | Stages |
|---|---|---|---|
| W1 the backend: templates, encoder and writers (13,330 lines) and the assembly runtime and kernels (14,153), tested by this project only | LLVM: many users, generators such as Csmith and YARPGen, Alive2 on its optimizations | an operation matrix run five ways; fuzzing under the guard heap on a runner; the register allocation validator; routines moved into checked source | 2, 7, 10, 13 |
| W2 one seed lineage | mrustc and gccrs rebuild rustc | a chain in which every seed refresh is rebuilt from the seed before it and compared byte for byte; no second implementation rebuilds the first listed seeds | 9 |
| W3 the checker is new code nobody else has read | a borrow checker read by many, still with open soundness bugs | IR mutation fuzzing; a second checker written blind from the rules, test-only; the 5-bit exhaustive check | 5, 11, 12 |
| W4 x86-64 has never run on real hardware | tier 1 targets tested on real hardware in CI | the user's Ubuntu x86-64 machine | 13 |

### 10.1 W2: the seed chain

Every commit that changes a seed is a point in `bootstrap/chain/points.txt`. `bootstrap/chain.sh` builds a point's
`compiler/` with the previous point's compiler in Docker linux/arm64, requires the fixed point (stage2 == stage3)
and the listed stage2 hash, and compares the `--target macos-arm64` and `--target linux-x86-64` builds with the
committed seeds (about 30 s). The list starts at the seeds of release 0.1.0.

What the chain catches: a seed refresh whose behaviour is in no committed source (an uncommitted tree, a change
planted at that refresh). What it leaves: the first listed seeds are trusted as they are, so a miscompile older than
them that reproduces itself stays; and a bug in the source reproduces along every chain, which is W1's and W3's job.
Verify's wasm fixed point (§10.2) is the one check that runs the compiler through a second code generator.

### 10.2 Decisions

W1, the backend:

- **Operation matrix (stage 10).** A generator written in Zontan emits one small program per final-IR operation and
  operand form the templates distinguish: a constant, a value in a register, a value in a frame slot (forced by
  register pressure), an inline and a heap `Str`, a shared and an unshared object, a list at length 0, 1 and at a
  growth boundary. Each program runs native, `--no-opt`, through the wasm engine where the wasm subset allows, through
  the x86-64 oracle, and under `--guard-heap`; all must agree and none may fault. A test-only counter in the code
  generator reports the (operation, operand form) pairs a run reached; the bar is every pair a template has. Seeded
  template mutations (an operand read from the wrong slot, a heap `Str` taken for an inline one) must be caught.
  Golden reaches the templates only through whole programs; the matrix reaches each one directly.
- **Fuzzing under the guard heap** is stage 2's fourth run. On real x86-64 (stage 13) the fuzzer also runs for one
  hour with fresh seeds; the Mac keeps its seed-1 wasm engine leg.
- **Register allocation validator and arm64 encoder vectors**: stage 7 as planned. `llvm-mc` is not on the Mac; the
  vectors are made in the Docker image (Alpine's `llvm` package, version pinned), at test time only.
- **Assembly into source**: §5.5's opportunistic moves, no stage. Each move takes a routine out of W1's 14,153 lines of runtime and kernels.
- Not adopted: a machine-code validator (§6); a second program generator (the fuzzer is one).

W2, the seed lineage:

- **The chain, kept (stage 9).** `bootstrap/chain/points.txt` lists the points (commit, bridge kind, expected
  linux-arm64 stage2 hash); `bootstrap/chain/<commit>.patch` holds a hand-written bridge, a small diff that removes
  the uses of an item the commit introduces. `bootstrap/chain.sh` replays the newest point from the previous point's
  compiler in Docker linux/arm64.
- **Refresh rule.** A seed refresh appends a point. Verify runs `chain.sh` when `bootstrap/` changed after the last
  point. A change that adds an item to the compiler and uses it in the compiler at once records its bridge patch in
  the same change, so the chain never depends on an uncommitted tree.
- **Diverse execution through an outside wasm engine: not adopted.** Verify's wasm fixed point already runs the
  compiler through a second code generator (the wasm backend and the engine), and the result must rebuild the wasm
  compiler byte for byte. An outside engine (Node, wasmtime) would also take our engine out of the comparison, but
  it needs the Node host file back as an oracle. Trigger: a wasm fixed point mismatch the engine leg cannot explain, or publication.

W3, the checker:

- **IR mutation fuzzing (stage 11).** A test-only `--ir-mutant <n>` applies the n-th mutation of a fixed enumeration
  to the final IR after the last pass: drop a witness link, shift a claimed interval by one, swap an access's index
  with another value in scope, remove an `ODup`, move an `ODrop` before a use, change an `OVariantField`'s variant,
  remove a tag test. A driver written in Zontan builds golden programs and fuzz cases with each mutant, checker on
  and checker off, and runs the checker-off build under `--guard-heap`. A mutant the checker accepts while the run
  faults, or changes output with an access that lost its check, is a checker hole: the bar is zero. A mutant the
  checker rejects although it runs clean is recorded; the checker may be conservative. Each rule V1-V7 must reject at
  least one mutant class.
- **A second checker, test-only (stage 12).** Written in its own session from §5.3, §5.4 and the witness format
  alone, importing `ir` and `types` only, with dominance computed by a different algorithm (iterative dataflow, not
  the idom tree) and intervals checked by evaluation at the 5-bit width where the first checker reasons symbolically.
  Verify and the mutation driver run both in strict mode; a disagreement fails. It does not ship: a build pays for one
  checker. Cost: about 2,000 lines and verify time.
- The negative fixtures of stage 5 run on the built compiler in every verify, so a checker that the seed lineage
  miscompiled into accepting a fixture fails there. That answers §8 item 2's "a seed that miscompiles the checker"
  for every rule a fixture exercises.
- Outside review comes with publication, a user decision still open.

W4, x86-64:

- **The user's Ubuntu x86-64 machine (stage 13), approved 2026-12-14**, in place of the CI provider of 2026-11-26.
  One fuzz hour with fresh seeds, started by hand, replaces the nightly job: no recurring job runs on the machine.
  Each seed is 200 cases of `tools/fuzz.sh`, which already runs every case under `--guard-heap` as well.

W4, measured 2026-12-14 on main 2f502975 (13th Gen Intel Core i5-13500, Ubuntu, `tools/verify.sh --host`, ok):

- Bootstrap from the native Linux x86-64 seed, stage2 == stage3, 113 s; wasm fixed point kept.
- `tests/golden.sh` on the host: 861 passed, 0 failed, default and `--no-opt`; wasm golden 501/0.
- S1 probe (`tests/stack/big_frame.zt`), also run by hand: default and `--no-opt` exit 1 with the expected output and
  the stack overflow trace.
- Guard-heap reruns (default pass only): green, with fallbacks to the normal-heap result where the guard heap was
  full, in 20 programs and in 28 tests over 15 suite runs (compiler, std and `bench/tasks` suites). Those are not
  covered by the guard heap.
- Verify's fuzz, seeds 1 to 5, 200 cases each: 0 mismatched, 1 runaway (seed 2).
- Skipped: the third-party check (the copied tree is not a git checkout).

The fuzz hour, run 2026-12-17 on main 83d3b337 (Intel Core i5-10400, Ubuntu; `tools/verify.sh --host` ok on the same
tree first), was not clean: 25 seeds 1797485635-1797485659, 5000 cases, 4994 compared, 6 mismatched in seeds
1797485637, 1797485638 (two), 1797485639, 1797485646 and 1797485652. All six are one class: under
`ZONTAN_SAFE_IR=strict` the safe-IR checker rejects the optimized IR with V2.1 (a variant read from a value that may
be another variant), where `--no-opt` builds. macOS arm64 rejects the same six; without strict mode the compiler
rebuilds without optimization and stdout equals the `--no-opt` run. The checker was wrong, not the optimizer: two forms of
a scalarized tag (a tag equal to an Int word, then the word tested against a constant; a branch on a comparison of two
constants). Fixed in a7b7a31d (tag words and T6, safe-ir-rules §5, §12, §14 F12, §15).

The hour rerun on the fixed checker (same code as a7b7a31d), x86-64 on real hardware, 60 minutes of fuzz in four
chunks, fresh seeds, 200 cases per seed, 31 seeds, 0 mismatched, 0 invalid. The user approved chunks on 2026-12-17: the
cases are independent per seed, so a continuous run adds no coverage:

- 30 min, Intel Core i5-10400: seeds 1797494300-1797494312 (13).
- 10 min, i5-10400: seeds 1797495300-1797495303 (4).
- 10 min, i5-10400: seeds 1797496300-1797496304 (5).
- 10 min, the user's other Ubuntu machine (20 cores): seeds 1797497300-1797497308 (9).

The six failing seeds of the first hour replay clean (1797485637, 38, 39 on x86-64; 46 and 52 on macOS arm64). Extra,
not counted for W4: macOS arm64, 30 min, 43 seeds from 1797994300, 0 mismatched. Limit: the hour is not one run on one
fixed tree; the first hour failed on the old checker, and the 60 minutes above ran on the fixed one.

#### 10.2.1 Stage 11: plan (2026-12-18), APPROVED 2026-12-18

The W3 bullet above, made concrete. Built on main f6578619 (stages 5 and 6 merged).

**The flags.** `zontan build <file> --ir-mutant <n>`, `--ir-mutant-unchecked <n>` and `--ir-mutant list`, not in the
usage line, like `--guard-heap`. Native targets only (`--target wasm` is a usage error); `run` and `test` do not take
them. `--ir-mutant <n>` requires `ZONTAN_SAFE_IR=strict` and is a usage error without it: in the other modes a
rejection rebuilds without optimization, and the same `n` would then name a site of another IR. `--ir-mutant-unchecked
<n>` is the checker-off build: `check` is not called and the mutated IR goes to the code generator as it is.
`list` prints the enumeration and writes no binary. A build that applies mutant `n` prints one line to stderr,
`ir-mutant: <n> <region> <class> f<func> <name> b<block> v<value>: <what changed>`; `n` past the end is an error that
names the count. Without the flags nothing changes: the hook is a `None` match, and the byte-identity probe of stages
4-6 must show every probed binary identical to main.

**The hook.** In `safe_prepared`, after `prepared` returns (every pass, `decide_checks` and `decide_writes` have run on
the program and on the runtime program) and before `check`: the final IR the checker sees and the code generator
builds. One new module, `compiler/ir_mutants.zt`, importing `ir`, `types` and `safe_builtins` (for the `access` rows of
builtins), never `safe_ir`, `bounds`, `rc` or `unique`: it mutates by the IR's shape, not by what the analyses or the
checker think.

**The enumeration.** A flat list, fixed for a given compiler, source and flag set (target, `--no-opt`,
`--parallel-always`): region-major, then class, then function index, block, instruction position, then the choice
inside a site. Regions: `own` (functions whose module is one of the program's own files), `std` (the other functions
of the user program), `runtime` (the runtime program). `list` prints one line per region and class,
`ir-mutant: <region> <class> <first> <count>`, so the driver samples by class without decoding sites. The numbers
move when the compiler changes; logs keep the description line, not only `n`.

Classes, each with the rule that must reject it. "Proven" means an access or operation whose check entry is not
`CheckKept` or `CheckTestedAs`, so the code generator emits no test for it.

| Class | Mutation | Rejected by | Unsafe when accepted |
|---|---|---|---|
| `drop_order` | remove one `Order` from `witness.orders[b]` | V3 (a chain link with no fact) | no: code unchanged |
| `shift_range` | a non-full `witness.ranges[v]` moved up by one, and (second site) down by one; an end at the Int limit stays | I (not inductive), V3, V7 | when a check rests on it |
| `forge_check` | a `CheckKept` or `CheckTestedAs` entry on an access or `OArith` becomes `CheckFree` | V1.14, V3, V7 | yes: the test is gone |
| `swap_index` | the index operand of a proven `OIndex`, `OSetIndex`, `OTake`, `OSetItemFields`, or of a builtin with an `access` row, `push_at`, `unit_store` or `unit_move`, replaced by the nearest other `Int` value defined earlier in the block, else a block parameter | V3, V4 (`push_at`), V8.6 (unit stores) | yes, when the new value leaves the bound |
| `swap_count` | the count of `unfilled_list(n)` or `reserved_texts(c)` replaced as in `swap_index` | V4 | yes: slots past the end or never filled |
| `drop_dup` | remove one `ODup` | V5.2 | yes, unless the value is static |
| `early_drop` | move an `ODrop(v)` to just before the last earlier use of `v` in its block | V5.2, V5.3 | yes, unless `v` holds another credit |
| `other_variant` | `OVariantField { variant }` becomes the next variant of its ADT | V1.4 (no such field), V2.1 | yes |
| `drop_tag_test` | a `TBranch` on a comparison of an `OTag` becomes a `TJump` along an edge whose target block reads a variant of the tested value | V2.1 | yes, for every value of the other variant |
| `forge_unique` | a `WriteTested` entry becomes `WriteUnique` | V6.2 | yes, when the list is shared |

V1 is reached through `other_variant` onto a variant with fewer fields (`Some` to `None`), V5 through `drop_dup` and
`early_drop`, V6 through `forge_unique`, V7 through `forge_check` and `shift_range` on arithmetic, V8 through
`swap_index` on unit stores (built from tests/parallel with `--parallel-always`). The I, L, O and R rejections are the
witness parts of V3 and V7 and count for those rules.

**The driver**, `tools/ir_mutants.zt`, in Zontan, reusing `tools/mutants.zt`'s conventions (`--work` must not exist,
`--log`, `--only`). Programs: tests/native and tests/parallel with golden's stdin and arguments, and the cases of
`tools/fuzz.zt` for seeds 1-5, 200 each. Per program:

1. Baseline: build with `--guard-heap`, run with the case's stdin and arguments, 10 s limit. A full guard heap or a
   runaway drops the program and is counted.
2. `--ir-mutant list`; per region and class, up to `--per-class` mutants (default 4) spread evenly over the range;
   `std` and `runtime` only for every 20th program (those functions are the same in every program).
3. Per mutant: build with `ZONTAN_SAFE_IR=strict --ir-mutant <n> --guard-heap`. Exit 1 with a `safe-ir:` line is a
   rejection (its rule recorded); exit 0 is acceptance, and that binary is the checker-off build too, since strict
   mode changes no accepted IR. On a rejection, build again with `--ir-mutant-unchecked <n> --guard-heap`. Run the
   binary as in step 1 and compare exit code, stdout and stderr with the baseline.

Outcomes:

| Checker | Unchecked run | Outcome |
|---|---|---|
| rejects | faults (signal) | needed |
| rejects | same as baseline | conservative, recorded |
| rejects | differs, no fault | needed (the mutation changed what runs) |
| accepts | faults | **hole** |
| accepts | same | equivalent, recorded |
| accepts | differs or runs away | triage: a hole when a proven access, a variant read or a count is what changed it; a safe change otherwise (a `swap_index` onto another value inside the bound, a `drop_tag_test` onto a side that the input never reaches wrongly). Each one is named in the as-built part |
| either | the build fails after the checker (code generator, `regalloc_check`) | invalid, recorded; after an acceptance it is a V1 gap to look at |

A fault is an exit by signal or a guard-heap trap; a run that stops on one of its remaining checks (`index out of
range`, overflow) differs without faulting. The log is one JSON line per mutant (program, n, description, checker
verdict and rule, run outcome); the summary prints a class by rule table and the outcome counts.

**Tests.** `ir_mutants.zt` carries unit tests: each class on a hand-built function gives the expected IR and the
expected site count, `n` past the end is an error, and the enumeration is the same twice. The driver's outcome table
is a pure function with a test per row.

**Where it runs.** The full run on Ubuntu .140 (x86-64, 20 cores), and a smaller one (tests/native only) on macOS
arm64. Not in verify: verify time is held to its budget, and the stage 5 negative fixtures already guard each rule in
every verify. Stage 12's second checker joins the same driver.

**Bars.** Zero holes; every rule V1-V8 rejects at least one mutant class; every triage line explained; builds without
the flags byte-identical to main.

#### 10.2.2 Stage 11: as built (2026-12-19)

Branch `memsafe-s11`. Logs of the runs below: `~/.cache/zontan-native/ir-mutants-s11/` on the Mac (`mac`, `tri`,
`ubuntu`, `kept`, each a `.jsonl` log and the driver's `.out` summary).

**Runs.**

| Host | Sets | Programs | Dropped | Mutants | needed | conservative | equivalent | triage | invalid | guard_full | hole |
|---|---|---|---|---|---|---|---|---|---|---|---|
| macOS arm64, jobs 4 | tests/native | 328 | 13 | 6,269 | 912 | 4,318 | 999 | 36 | 2 | 2 | **0** |
| Ubuntu .140 x86-64, jobs 16, ~75 min | native, parallel, fuzz seeds 1-5 x 200 | 1,351 | 15 | 45,794 | 6,029 | 34,323 | 5,293 | 122 | 15 | 12 | **0** |

Dropped programs: on the Mac 13, all "baseline fills the guard heap" (the macOS guard heap holds 30,000 objects); on
Ubuntu 14 of those and one baseline that runs away.

**Class by rule** (Ubuntu; the Mac's table has the same shape on fewer mutants). A rule's count is its rejections of
that class; I, L and O are the witness parts of V3 and V7.

| Class | Mutants | Rejected by | Outcomes |
|---|---|---|---|
| `drop_order` | 5,596 | O2 3,321, I2 105, V3 77, V7 12, I3 7, V8 3, V4 1 | conservative 3,526, equivalent 2,070 |
| `shift_range` | 5,810 | I2 5,023, I3 226, V3 42, O2 1 | conservative 5,292, equivalent 518 |
| `forge_check` | 5,372 | V1 2,832, V7 2,033 | conservative 4,813, equivalent 507, needed 51, guard_full 1 |
| `swap_index` | 5,029 | V3 4,219, V4 335, V8 49, V1 22, V5 5 | conservative 2,742, needed 1,873, equivalent 287, triage 112, invalid 15 |
| `swap_count` | 138 | V4 12, L2 6, V3 6 | equivalent 104, conservative 13, needed 11, triage 10 |
| `drop_dup` | 4,990 | V5 4,934, V6 2 | conservative 3,699, needed 1,237, equivalent 54 |
| `early_drop` | 5,537 | V5 5,471 | conservative 4,199, needed 1,272, equivalent 66 |
| `other_variant` | 4,496 | V1 3,789, V2 526 | conservative 4,315, equivalent 181 |
| `drop_tag_test` | 4,453 | V2 4,159, O2 275 | conservative 2,917, needed 1,506, equivalent 19, guard_full 11 |
| `forge_unique` | 4,373 | V6 2,886 | conservative 2,807, equivalent 1,487, needed 79 |

Every rule V1-V8 rejects at least one class on both hosts: V1 (`forge_check`, `other_variant`, `swap_index`), V2
(`drop_tag_test`, `other_variant`), V3, V4 (`swap_index` on `push_at`, `swap_count`), V5 (`drop_dup`, `early_drop`), V6
(`forge_unique`), V7 (`forge_check`, `drop_order`), V8 (`swap_index` on unit stores, `drop_order`).

**Triage, every line resolved.**

- `swap_index`, 36 on the Mac and 112 on Ubuntu, all accepted mutants that run differently without a fault. Each was
  built again as its kept twin (below): the twin runs exactly as the mutant in all 148, so the swapped index stays inside
  the bound and only the value read changes: **safe_change**. The 112 Ubuntu mutants were rebuilt on the Mac with
  `--mutants` (Ubuntu was unreachable): 111 of them in 17 s, each description the same as in the Ubuntu log; the last,
  in `fuzz2/fuzz_2_82`, is a program whose baseline fills the macOS guard heap, and was built and run by hand without
  `--guard-heap` (mutant and twin give the same output, which differs from the baseline).
- `swap_count`, 10 on Ubuntu, all in std `map_each` and all on `reserved_texts`, not `unfilled_list`: the mapped type
  holds a `Str`, so the list is built by `push` and the count is only the capacity reserved first. The swap puts a
  captured `Int` in its place. Every run stopped with `out of memory: allocation too large`: in these cases the capture
  was negative (`fuzz4/fuzz_4_68`: the third input line, -14). The same binary fed -1 and -2 stops the same way, and
  fed 0, 1, 5 and 100 runs exactly as the baseline (`push` grows past a small capacity, a larger one is never read): a
  safe change. On `unfilled_list` the same swap is rejected (V3.B: the loop's count is no length of the list, checked on
  hand-made `map` programs with a captured count of -14, 0, 1, `len - 1` and `len + 2`). So the table row's "unsafe when
  accepted" holds for `unfilled_list` only.

**Invalid**, all 17 (2 on the Mac, 15 on Ubuntu): a `swap_index` rejected by V3.C whose checker-off build stops in the
code generator's own consistency check (`codegen.zt`: a `tested_as` entry names a value from which the later-site search
does not start), because the swapped index is not the one the entry was decided for. The generator refuses that IR;
nothing runs, and no build that the checker accepted was invalid.

**Deviations from §10.2.1.**

1. Every build of the driver, the baseline included, runs with `ZONTAN_SAFE_IR=strict`, so baseline and mutants come
   from the same pipeline.
2. Outcome `guard_full`: a mutant whose run fills the guard heap is neither a fault nor a difference, and is counted
   apart.
3. A baseline whose two runs differ is dropped ("unstable"), next to the full guard heap and the runaway.
4. Driver options `--sets native,parallel,fuzz`, `--fuzz-seeds N` and `--fuzz-count N` choose the programs;
   `--mutants <file>` takes `set/name n` lines and builds only those mutants of those programs, with no listing and no
   sampling (the triage rerun above: minutes instead of the 75-minute sweep).
5. A program's stdin comes from a file, through `sh -c 'input=$1; shift; exec "$@" < "$input"'`, not `cmd.stdin`: see
   the std.process bug below.
6. A new flag `--ir-mutant-kept <n>`, like the other two not in the usage line: the `swap_index` mutant `n` with its
   access's check set to `CheckKept`, built without the checker. The driver builds this twin for every accepted
   `swap_index` (after the review, below; before it only for one that runs differently): a twin that runs otherwise
   than the mutant is a hole; one that runs the same makes a `triage` mutant the new outcome `safe_change` and leaves
   an `equivalent` one `equivalent`; a twin that runs away leaves the mutant `triage`. Twins of faulting rejected mutants (`abort_implied_bounds` 112, `abort_guarded_mul_low` 237) stop
   on "index ... is out of bounds" where the mutants exit 138 and 139, so the twin catches an out-of-bound swap.
7. A `swap_count` description names its builtin: `reserved_texts count v5 -> v1`.

**Found on the way: a std.process bug**, also on main a03f1dfa, fixed later in 055b8fe9 (branch sigpipe-thread). `run` with `cmd.stdin` from several
tasks at once can die of SIGPIPE (exit 141): the SIGPIPE ignore around the stdin write is process-wide, and one task
restores it while another still writes. Repro: 4 tasks, each 50 `run(/usr/bin/true)` with 70,000 bytes of stdin: 141
in 3 of 3 runs; one task: no failure. The fix blocks the signal per thread (Linux `rt_sigprocmask` and a
`rt_sigtimedwait` drain) and sets `F_SETNOSIGPIPE` on the pipe on macOS; the repro is `tests/net/process_stdin_tasks`
(141 in 5 of 5 before on Mac, arm64 Linux and x86-64, exit 0 in 5 of 5 after).

**Merge review** (top tier), no serious finding; fixed in the driver:

- An `equivalent` accepted `swap_index` had no proof that the index stayed in bound: a read past the length that the
  guard heap does not trap and whose value does not change the output looks the same. Every accepted `swap_index` now
  gets its kept twin. Rerun with `--mutants` on the Mac (logs `eq-ubuntu`, `eq-mac`): of Ubuntu's 287, 284 ran, each
  description the same as in the Ubuntu log; 242 twins run as the mutant and 42 cannot be built, because the access was
  never proven and so keeps its check in the mutant itself, where an out-of-bound index would have stopped the run; the
  other 3 (`parallel/level_b_rounds` 821 and 824, `parallel/text_kinds` 1963) are dropped on the Mac (the baseline
  fills its guard heap) and are of that unproven kind too (the twin build says so, built for linux-x86-64 with
  `--guard-heap`). Of the Mac's 67: 57 twins the same, 10 unproven. All stay `equivalent`: no hole.
- The driver exits 0 only when mutants ran and none is `hole` or `triage` (it ignored triage and an empty run).
- `--mutants` refuses a line that is not `set/name n` with `n >= 0`, and a program not in the chosen sets.
- A mutant whose run cannot start is `invalid`, not `differs`.
- The driver refuses to start with `ZONTAN_SAFE_IR_REBUILD` set: a forced rebuild applies the mutant number again to
  the unoptimized IR, another site than its twin's.

Left as is: outputs are compared as `Str`, so two outputs that differ only in invalid UTF-8 bytes at the same places
compare equal (none of these baselines prints such bytes); a mutant that dies of the baseline's own signal with its
output is `equivalent` (no baseline in the logs dies of a signal and has such a mutant).

**Bars.** Zero holes on both hosts; every rule V1-V8 rejects a class; all 158 triage lines resolved as safe changes;
all 354 `equivalent` accepted `swap_index` kept as such by a twin or an unproven access; byte identity against main
59b703a5 (golden sources, three native targets, `--no-opt`, `--parallel-always`, wasm, web, engine, 200 fuzz cases):
5,845 of 5,926 builds the same, 81 refused by both, **0 different**.

### 10.3 Rejection at compile time

Smaller than it looks. Rust also checks indexes, division and (in debug builds) overflow at run time; what it rejects
at compile time is aliasing and lifetimes, which Zontan's value semantics give no way to write. Where Rust rejects a
failure that is certain (its `unconditional_panic` and `arithmetic_overflow` lints, deny by default, for constant
operands), Zontan's range analysis knows more: it proves when an index or an operation fails on every path that
reaches it.

Stage 14: `zontan check` and `build` report those as warnings, from the facts `decide_checks` gathers (stage 4): an
index whose interval lies wholly outside `[0, len)`, an arithmetic operation whose interval lies wholly outside Int,
a division by a value that is always zero. No SPEC line: a warning changes no program's meaning. Making it an error
would reject programs that never reach the line, and waits for a measurement on the eval tasks. Bars: zero warnings
on golden, the benches, the self-build and the eval reference solutions; one fixture per kind; check time +5% at
most. The plan of §10.3.1 made them errors of `build`, `run` and `test` instead (the language has no warnings); the stage was closed unbuilt on 2026-12-19 after the measurement found no real hit.

#### 10.3.1 Stage 14: plan (2026-12-19)

Status: CLOSED UNBUILT on 2026-12-19 by the user's decision (item 1 of "For the user's yes": do not build the stage). The measurement is the result: 0 real hits in 561 agent programs, all 24 hits deliberate. Items 2 to 5 were not decided, because they depend on a build. The stage reopens on a measured miss, and this section stays as its build order.

Plan (2026-12-19), written for the user's yes; revised the same day after its one review (below). Docs only, branch
`memsafe-s14` from main b84eded6, beside stage 11's merge, stage 10 part B and stage 8 (§7). It settles the question
§10.3 left open, a warning or an error, measures what §10.3 asked to measure, and orders the work.

Stage 14 in one sentence: a new gate, `compiler/definite.zt`, reads the range facts of `bounds.zt` on each function
of the user's lowered program before any pass, and `build`, `run` and `test` reject an index, an `Int` operation or a
division that the facts show fails every time it runs (E0306, SPEC §6); `check` and every binary stay as they are.

**The first question: a warning, an error or a field.** §10.3 said warnings. The language has none:
[direction](../direction.md)'s fourth review (2026-11-30) rejected one for E0252 because "an agent reads errors, and a
dead arm is a wrong program or a wrong belief about it". A line that aborts every time it runs is the same kind of
thing. Three answers were weighed:

- (a) An error only where the failing operation runs on every path from the function's entry. Those are the lines
  that the first test or run calling the function reaches, and the abort there already names the line and the values.
  The line worth a compile-time error is the one no test reaches, an edge-case branch such as
  `if i > xs.len() { return xs[i] }`, and it is never on every path. Rejected: it keeps the cost and drops the value.
- (b) An error for every site the facts prove, in every function the build reaches. **Chosen, if the stage is
  built.** §10.3's objection, that an error "would reject programs that never reach the line", is met by three rules
  (decisions 2 and 4): the proof never uses a value a caller passes nor a module constant's, a line behind a branch
  the facts decide the other way is not reported, and neither is one whose own facts contradict each other. What is
  left is a line that aborts whenever it runs, or a line that never runs because of a condition the scan cannot
  decide (a call, a value from elsewhere) and would abort if it did: `let at = -1`, then
  `if wanted(at) { xs[at] }`. The second kind is a correct program that E0306 rejects; no corpus has one.
- (c) A field in `check --json`, the exit code unchanged. It is a warning under another name: direction's rule stands
  against it, the eval harness shows the agent no such field, and `check` would have to lower the program to compute
  it (cost below). Rejected. direction.md needs no change: (b) applies its rule.

**What the rule buys.** [direction](../direction.md) §6.4 keeps a rule the writer has to know only when it buys a
guarantee for the machine or the runner. E0306 buys neither: the binary is the same and the abort is already safe.
It buys the writer an earlier report of a line that aborts, and the measurement below found no such line that was
not written to abort: 0 in 561 agent programs, and all 24 hits elsewhere (7 in golden, 17 in the fuzzer) are
deliberate. An abort is also a result a program may want: `wait(spawn(..))` gives it as an `Err` (tests/net/tasks.zt)
and `zontan test` counts it as one failed test and runs the rest. Against that stand the costs listed under "For the
user's yes", item 1. So the first question for the user is whether to build the stage at all; this plan is the build
order if the answer is yes.

**Measured (2026-12-19, prototypes outside the tree, compiler of this branch).** The prototype (about 170 lines in
`bounds.zt`, a 160-line scan module, a hook in `check` behind an environment variable) lowers each file that checks
clean twice, with `lower_program` and with `lower_tests`, and runs decision 4's test on every function outside std.
An agent program is scanned from its `main` or, for a module task, from the task's hidden tests staged beside it as
the eval harness stages them.

| Corpus | Files | Checked clean and scanned | Sites reported |
|---|---|---|---|
| Distinct agent programs of `bench/results` (the code of every attempt): 453 from `main`, 108 from their task's tests | 561 | 561 | 0 |
| `bench/tasks` references and tests, staged under their module names as golden does | 78 | 73 | 0 |
| Every other tracked `.zt` of the repository outside `tests/errors` and `bench/results`: benches, `compiler/zontan.zt` (the self-build's program), `lib/std` and its tests, tools, tests | 1,134 | 920 | 7, in 5 files, all deliberate aborts |
| Fuzz seeds 1-5, 200 cases each (`tools/fuzz.zt`) | 1,000 | 1,000 | 17, in 17 cases, all literal out-of-range indexes the generator writes on purpose (`ins[(-14)]`, `[44][4]`) |

Files that do not check alone (a module that imports a sibling, a module name the file name does not match) were not
scanned, and std's own modules are never scanned (decision 3). The 7 repository sites:
`tests/ir/abort_overflow.zt:5`, `tests/native/abort_negate_int_min_literal.zt:11`, `tests/net/tasks.zt:77`
(`[1, 2][5]` in a spawned function), `tests/parallel/filters.zt:61` (`[0][1]`, to abort inside a filter) and
`tests/test/runtime.zt:130, 178, 256` (tests that the runtime aborts). 95 of the 96 `tests/native/abort_*` programs
are not reported. Not measured: how many of the 17 fuzz sites run, and the outside repositories of
`tools/verify/outside.sh`.

False classes found and cut, each measured before and after:

- The first prototype read each value's interval without its block's facts: an index on a `Map` (`m[-1] = 10` is an
  `OSetIndex` until `lower_maps`, pass 5; one golden file), and the body of a loop that cannot run (42 of its 59 fuzz
  sites: `let mut i = 3`, then `while i < xs.len() { xs[i] ... }` over a list literal of two items).
- The second (the one the first version of this plan described) cut an interval only by the strict order facts of
  the block, which `bounds.zt` learns from `<` and `>` on the edge where they hold and from `<=` and `>=` on the
  other edge. The review wrote twelve guarded lines that never run, in one program that prints its answers and exits
  0: an early return (`let at = -1`, `if at < 0 { return 0 }`, `xs[at]`), `if n != 0 { 10 / n }` and
  `match n { 0 => 0, _ => 10 / n }` with `n` zero, a guard on a module constant (`if SHARDS > 0 { key % SHARDS }`,
  `if DAYS.len() > 3 { DAYS[3] }`), `>=` and `==` on a known length, a list pattern longer than the list (two forms;
  SPEC says a pattern never aborts), `if DEBUG { xs[5] }`, `!(at < xs.len())`, `a > 1 && k != 0`, and a line after
  `unreachable(..)`. That prototype reported 11 of the 12. With decision 4's branch rule it reports none, and the
  same 7 and 17 sites as before on the corpora.

Cost: the first scan took 74 ms of the 9.3 s self-build (about 0.8%) and about 0.2 ms on a task program, on the
lowered program `build` already has; the branch rule adds a second walk of each function and was not timed. In
`check` it would first need the lowering: `zontan ir --passes 0` takes 4.3 ms against `check`'s 3.5 ms on
`020-log-stats`, and 0.65 s against 0.43 s on the compiler (both printing the IR). §10.3's "+5% check time" cannot
hold if `check` reports; it holds trivially if `check` does not.

Facts (checked 2026-12-19 on main b84eded6; the review read each cited line again):

1. `check` builds no IR: `check_command` (zontan.zt:145) calls `check_source` (check.zt:81). `decide_checks` runs
   only from `native_prepared` (zontan.zt:1764) and `wasm_prepared` (1915), on the IR after the passes, which differ
   by target (30 native, 28 wasm) and with `--no-opt` (the lowering passes 2, 3, 5, 6 and 25 only).
2. The user's program is lowered at four places, each before the target split: `compiled` (zontan.zt:1497,
   `lower_program` or `lower_desktop_program`), `compiled_page` (1519, `lower_web_program`), `test_image` (1942) and
   `test_file` (2170), both `lower_tests`. `lower_roots` at 627 and 1987 lowers the runtime and the wasm host. The
   only target inputs of lowering (`hosted`, `desktop_native`, lower.zt:1673) are reachable through `std.native`,
   which only std's embedded bodies may import (check.zt:348); `--parallel-always`, `--trim-always` and
   `--guard-heap` act after lowering.
3. Gates already read the lowered program: `wasm_allowed`, `desktop_allowed` and `page_allowed` hand `GateReport`s
   to `gate_passed` (zontan.zt:1611), which prints them as human text, also under `test --json`. E0304
   (`web_gate.zt:63`) is the model: sites outside `<std>/` only, one diagnostic per span, grouped by the site's
   module.
4. Every operation the scan reads carries a `site: Site { module_index, at, inlined_at }` (ir.zt:15). `inlined_at`
   is written only by `inline.zt` and `fast_paths.zt`, in pass 7. A site's module is the function's own except
   inside a module constant's initializer, which `const_value` (lower.zt:1183) lowers again at every use under the
   constant's module: each use is a fresh value, and a guard on one use says nothing about the next. Operations that
   lowering makes up have `blank_site()` (ir.zt:186, span 0..0).
5. `bounds.zt`'s `IndexChecks` holds, per function, one interval per `Int` value (`int_ranges`; refined per block
   only inside the private `range_at`), the block's strict order facts (`index_checks_enter`, `index_checks_learn`),
   constants, measured lengths (the `len` of a list) and known lengths (list, `Str` and `Bytes` literals, `new_list`
   of a constant: `with_constant_lists`). `raw_arith` gives an operation's interval before clamping.
6. Before the passes `unreachable(..)` and `fail(..)` are builtins in the middle of a block (`end_blocks_at_fail` is
   pass 11), `&&` and `||` are a branch whose join block takes the answer as a parameter, and lowering has already
   dropped the blocks no edge reaches (lower.zt:616). `OSetItemFields` and `bytes_at` do not exist yet
   (`inline_items.zt`; `lower_bytes`, pass 2): `xs[i].f = v` is an `OIndex`, an `OSetField` and an `OSetIndex`.
7. E0300-E0305 are taken; E0306 is free. E0302-E0305 are reported by `build`, `run` and `test`, never by `check`;
   they are target and policy gates, so E0306 would be the first rule of SPEC's language sections that `check` does
   not enforce.
8. The eval harness reads `zontan test --json` with `json.loads` (bench/harness.py:321): a gate's human text there
   is graded `crash`, the text shown to the agent; a `diagnostics` document is shown as "the hidden tests do not
   type-check against your module" (322).

Decisions:

1. **E0306, an error of `build`, `run` and `test`; `check` does not report it**, like E0302-E0305, which also need
   what `check` does not compute. The agent meets it before anything runs: the eval runs `zontan test --json` right
   after `check`, and `run` reports it first. SPEC §6 gets one sentence after its list of aborts: "When the compiler
   proves from the literals and lengths of one function's body that one of these aborts happens every time an
   operation runs (an index out of bounds, an `Int` overflow, a division or `%` by zero), `build`, `run` and `test`
   reject the program (E0306); `check` does not report it." §10's line on `check` ("parse and type-check") stays
   true.
2. **Facts from the lowered program, before any pass, one function at a time.** Nothing is inlined there (fact 4), and
   the IR is the same for every target and with or without `--no-opt` (fact 2), so the reports are too; each is a
   property of the function's own body. `IndexChecks` is built with an empty map of known lengths, as `decide_checks`
   builds it for the runtime program, without `lengths.solve`, whose cross-function lengths would make a callee's
   report depend on its callers. A caller's constant is never read: `pick(xs, 7)` with `fn pick(xs, i) { xs[i] }`
   builds, and aborts at run time as today. **A module constant's value is never read either**: it is configuration,
   and its guard may sit in another function (`if SHARDS > 0 { shard(key) }` beside
   `fn shard(key) { key % SHARDS }`). Lowering records the values it makes inside `const_value` in a field of `Func`
   that no pass reads, and the scan gives them no interval and no known length (not prototyped; the measured sites
   can only shrink, and none of the 7 golden sites reads a constant).
3. **Which functions**: every function of the lowered program whose module is not under `<std>/`: the user's
   modules, the libraries they import, their lambdas. Reports are grouped and filtered by the site's module (fact 4).
   Generic copies are reported once per span; blank sites never. A function no root reaches is not lowered and not
   reported; one that only tests reach is reported by `test` and not by `run`. A site in a library rejects every
   program that reaches it, and that program's writer cannot edit it: bar 1 holds the libraries the project knows
   at zero.
4. **The test.** A value's cut interval is its constant, or the known length when it is the measured length of a
   list that has one, or else its interval from `int_ranges`, cut by every strict upper and lower limit among the
   block's facts whose own interval is known the same way. When the cut leaves nothing, the line cannot run and
   nothing is reported.
   - Which lines can run: a branch is followed only on its decided side when the cut intervals decide its condition:
     one of the six `Int` comparisons, a `Bool` constant, a `!` of either, or a block parameter whose every incoming
     value decides the same way (`&&`, `||`). A block no followed path reaches from the entry is not scanned, nor is
     what follows `unreachable(..)` or `fail(..)` in a block. This is by value, so it holds for two copies of the
     same literal and for a list pattern's length test.
   - Index (`OIndex`, `OSetIndex` on a `List` or `Bytes`; `byte_at`): the cut index is wholly negative; or wholly at
     or past the list's known length; or it is the list's measured length (`xs[xs.len()]`); or a measured length of
     the list is a strict lower limit of it. Nothing is reported when a measured length of the same list cuts to
     nothing. A `Map` key is never an index.
   - `Int` arithmetic (`OArith` `+ - * / %` on `Int`, `ONeg`): the interval of the cut operands, before clamping,
     lies wholly above or wholly below `Int` (this takes `INT_MIN / -1`).
   - Division or `%` by zero: the cut divisor is exactly 0.
   - Left out: `slice`, shifts, `abs`, `sum`, `to_int` of a `Float`, `split` with an empty separator. The scan takes
     any of them when a measured miss asks.
   - What the test cannot see, and so reports: a line kept from running by a call or by a value from another
     function, when its failing operands are literals of its own function (answer (b) above).
5. **Every site is reported, in source order**, also one behind an earlier site on the same path: each is a wrong
   line, and the agent fixes them in one round.
6. **The diagnostic** points at the operation's span, says what the facts know and cites §6; no `fix`, since only
   the writer knows what was meant. For instance: "the index is at least 5 and the list has 3 items, so this aborts
   every time it runs (§6)"; "the index is the list's own length; its last item is at `len() - 1`"; "the index is
   always negative"; "`+` overflows `Int` for every value it gets (left 9223372036854775807, right 1)"; "the divisor
   is always 0". Each ends with the way out for a line meant to abort: "to abort on purpose, call `unreachable`".
   The words are settled at step 2 with the fixtures.
7. **Reporting**: one `GateReport` per module through `gate_passed`, which gains the command's `--json`: under
   `test --json` it prints `render_json` of the root module when it has reports, else of the first module that has,
   so the eval grades the program as failing its check, with the diagnostic, not as a crash (fact 8); the human form
   prints every module. E0303-E0305 under `test --json` change the same way. `bench/harness.py` shows a
   `diagnostics` document of `test` under its own codes, not as a type error of the hidden tests.
8. **A probe, test-only**: `ZONTAN_DEFINITE=probe` reports nothing and instead puts, right after each reported
   operation of the lowered program, an `unreachable("E0306 probe: <file>:<line>:<col> ran without failing")`. A run
   that prints it found a false report. It is a switch under which a rejected program builds, which direction §6.4
   forbids for a language rule ("no per-build switch restores old behaviour"); it is kept out of SPEC, `zontan doc`
   and the usage line, as stage 11's `--ir-mutant` flags are, and it is on the list for the user's yes.
9. **Golden's deliberate aborts** (the 7 sites in 5 files) stay as written and their jobs run under the probe, so
   both builds still run the constant form and `- -9223372036854775808` stays a tested source form; their expected
   files do not change. Passing the operand through a parameter instead was rejected: with `--no-opt` nothing
   inlines it back, and the negated literal would become another test.
10. **The fuzzer**: a case whose first two builds are rejected with E0306 is tallied `rejected`, decided before the
    wasm and oracle sides (as `unsupported` is at fuzz.sh:117), and then every side (optimized, `--no-opt`,
    `--parallel-always`, `--guard-heap`, wasm) is built under the probe and compared as today, so the optimizer's
    handling of a constant failing index stays fuzzed; a probe line in any output fails the case. An oracle compiler without E0306 runs the
    case as it is. The generator stays as it is, so recorded seeds replay the same cases.

Rejected:

- A warning, a field in `check --json`, reports only on every path from the entry: above.
- **Reporting in `check` too.** The lowering it needs costs a quarter to a half of `check` (above), and a module with
  no `main` and no tests has no roots to lower, so `check` could still not give the build's verdict.
- **Facts from the IR after the passes**, as `decide_checks` reads them. Inlining copies a caller's constant into
  the callee: a line would be rejected by one build and accepted with `--no-opt` or on wasm, and every optimizer
  change would move what is accepted.
- **Cross-function lengths** (`lengths.solve`): a callee's report would change when a caller is added.
- **Reading module constants**: a constant changed in one place would turn a guarded line elsewhere into an error.
- **Only the first site of a path** (by dominance): one agent round per site, and the later sites are wrong lines too.
- **A `fix`**: none is mechanical.
- **Changing the fuzz generator** to hide its literal indexes: every recorded seed would replay other cases.
- **Rewriting golden's deliberate aborts**: decision 9.

Fixtures (`tests/native`, golden's native and `--no-opt` runs; the diagnostics on stdout, exit 1):

- `definite_index.zt`: `xs[5]` and `xs[-1]` on a list literal of three items, `xs[3] = 0`, `b[5]` on a `Bytes`
  literal, `byte_at("ab", 2)`.
- `definite_length.zt`: `xs[xs.len()]` on a parameter, `if i > xs.len() { xs[i] }`.
- `definite_overflow.zt`: `MAX + 1` with a local `let`, `x += 1000` near the top of `Int`, `INT_MIN / -1`, `-low`
  for the least `Int`.
- `definite_division.zt`: `/` and `%` by a `let` zero and by `3 - 3`.
- `definite_modules.zt` with `definite_modules/part.zt`: a site in an imported module, one in a lambda, one in a
  generic function called at two types (reported once); the human form prints both modules.
- `definite_none.zt` builds, and aborts at its last line with the usual run-time message: `while i < xs.len()` and
  `for j in range(5, xs.len())` over a two-item literal, `m[-1] = 10` on a `Map`, `if xs.len() > 10 { xs[4] }`,
  `if k < xs.len() { xs[k] }` with `k = 4`, the twelve guarded lines of the review, `LIMIT + 1`,
  `key % SHARDS` and `DAYS[3]` on module constants with no guard, a function holding `xs[5]` that nothing calls, and
  last `pick(xs, 7)`.
- `tests/test/definite.zt`: a module whose `main` is clean and one of whose tests holds a site: `run` prints its
  output, `test` and `test --json` print the E0306 diagnostic and run no test (jobs beside `test_human` and
  `test_json`). One existing E0304 case gains its `test --json` output.
- Golden job `definite_targets`: `definite_index.zt` built with `--target wasm`, `--target linux-x86-64`,
  `--no-opt` and `build --test`, and a page with one site built with `--target web`, print the same lines as the
  native build: the four lowering points of fact 2.
- Golden job `definite_probe`: each site of the reporting fixtures sits in a `test` block of
  `tests/test/definite_probe.zt`, one site per test, so `zontan test` under the probe runs every one: each test
  fails with its run-time abort and none with the probe line; `definite_none.zt` gives its normal output.

Bars:

1. Zero E0306 on `bench/perf`, the `bench/tasks` references and tests, the self-build, the repositories
   `tools/verify/outside.sh` builds, and the agent programs of `bench/results`, each built from `main` and tested
   with its task's tests (561 on 2026-12-19); in golden only the fixtures and the 7 deliberate sites.
2. One fixture per kind (four), the fixtures of modules, of tests and of what is not reported, the two jobs.
3. The same reports on native arm64, x86-64, wasm, web, with `--no-opt` and for `build --test` (job
   `definite_targets`).
4. Every program that builds before and after gives byte-identical binaries, since the gate only reads
   (`zt-byte-identity` set, three native targets); the new `Func` field of decision 2 changes none.
5. `check`: no change on its path. Build: the self-build at most 1.01x by instruction count (wall time cannot show
   1% of 9.3 s).
6. Fuzz seeds 1-5: exactly the 17 cases measured are rejected, named in a file the fuzz step compares against, so a
   change to `bounds.zt` that moves a report fails verify; the probe never fires; 0 mismatched.

Order of work, one commit each:

| Step | Content | Verify point | Model |
|---|---|---|---|
| 0 | Base: the compiler of the branch point built to `~/.cache/zontan-native/s14-base/zontan`; the base self-build instruction count; the byte-identity set | no code | mid medium |
| 1 | `lower.zt`: the constant values of decision 2 on `Func`. `bounds.zt`: `definite_failure`, the cut and the comparison decided by intervals (pub, read-only: nothing `decide_checks` calls changes); unit tests per kind, per empty cut and per comparison | `zontan test compiler/bounds.zt`; byte identity: none different | large high |
| 2 | `compiler/definite.zt`: the branch rule, the gate, its messages, the probe; wired at the four lowering points of fact 2; `gate_passed` takes `--json`; golden runs the 5 files of decision 9 under the probe | the fixtures by hand; quick verify | large high |
| 3 | Golden: the fixtures, the jobs `definite_targets` and `definite_probe`, the test jobs | golden on the Mac, default and `--no-opt` | large high |
| 4 | `tools/fuzz.sh`: the `rejected` tally, the probe sides, the list of rejected cases | seeds 1-5, bar 6 | mid medium |
| 5 | Measurement: bar 1 over the corpora with `zontan build` and `zontan test` (each agent program staged with its task's tests, as the measurement script of this step stages them), bar 4, bar 5 against step 0; `bench/harness.py` (decision 7) | bars 1, 4, 5; `bench/test_harness.py` | mid medium |
| 6 | Docs: SPEC §6, the tooling topic of `zontan doc` (lib docs, `compiler/stdlib.zt` regenerated with `tools/embed.zt`), this plan as built, §7 row 14, Sources | docs | mid medium |

Before the merge: one review of the branch diff (top tier) and the full verify, Ubuntu and `--mac` started together.

Risks:

- **A false report turns a correct program away.** It is the risk that matters. `bounds.zt`'s facts are used today
  only to drop checks, and the safe-IR checker re-checks every claim; here nothing re-checks a claim before a program
  is rejected. The review found no line that runs, succeeds and is reported; it found the dead lines above. Answers:
  decision 4's cut and branch rule, `definite_none.zt`, the probe on every site of the fixtures and on every case
  the fuzzer's gate rejects, the corpora at zero. The probe says nothing about a line that never runs; only the
  fixtures and the corpora speak for those.
- **What is accepted now depends on an analysis tuned for speed.** A sharper `int_ranges` or a new `builtin_range`
  row can reject a program that built before, which direction §6.4 counts as a SPEC change. Bar 6's list and the
  fixtures fail in verify when a report moves; a change to `bounds.zt` that moves one comes back with the corpus
  walk of step 5.
- **A stronger analysis rejects more programs.** SPEC ties E0306 to the literals and lengths of one function's body;
  widening it (constants, cross-function lengths, more operations) is a language change, measured on the corpora
  and brought for a yes.
- **Merging**: stage 11 adds flags to `zontan.zt` and part B a counter to `codegen.zt`; stage 14 touches `zontan.zt`
  at the four lowering points and `gate_passed`, `lower.zt` at `const_value`, adds to `bounds.zt`, and changes no
  code generator file. The later branch rebases.

Review (2026-12-19, one agent, read-only, clean room): it confirmed facts 1-3 and 5-8, every cited line, the table
against the prototype's output, the target independence of lowering, and that no line that runs and succeeds is
reported. Changed after it: decision 4's branch rule (its twelve guarded lines, run through the prototype: 11 false
reports before, none after); the agent corpus measured again from the tasks' tests (131 of the 561 programs have no
`main` and had been lowered from no root); module constants left unread (decision 2); the paragraph on what the rule
buys and items 1 and 5 below; golden's sites kept under the probe, not rewritten (decision 9); the fuzzer compares
every side under the probe and pins its rejected cases (decision 10, bar 6); fixtures for modules, tests, `--json`
and the four lowering points; the probe's fixtures run every site; bar 1 names the outside repositories and drops
std; bar 5 counts instructions; facts 4 and 6; step 2 no longer leaves golden failing.

For the user's yes:

1. **Build the stage, as an error, or close it unbuilt.** If built: `build`, `run` and `test` report every proved
   site in every reached function, SPEC §6 says so, and `check` does not report it (the first language rule it does
   not enforce). What it costs: a line meant to abort on a literal needs `unreachable` or a parameter; `zontan test`
   on a module with one site runs no test, where today one test fails and the rest are counted; a site in a library
   rejects every program that reaches it; a correct program whose dead line the scan cannot see as dead is rejected
   (decision 4); published programs with such lines stop building. What it found: nothing that was not deliberate,
   in 561 agent programs and the repository. Loosening it later, so that such programs build again, is a SPEC change
   too. Closing it unbuilt keeps this section as the record and reopens on a measured miss.
2. **The proof reads one function's body, before optimization**: the same reports on every target and with
   `--no-opt`; a caller's values and module constants never count. A widening later rejects more programs and comes
   back with its measurement.
3. **§10.3's bars change**: "check time +5%" becomes "check unchanged, build at most 1.01x by instruction count";
   "zero warnings on golden" becomes "zero E0306 outside the new fixtures and golden's 7 deliberate-abort sites,
   which run under the probe".
4. **`zontan test --json` prints the gates' errors (E0303-E0306) as JSON**, as it prints `check`'s.
5. **The probe switch** (`ZONTAN_DEFINITE=probe`, undocumented, test-only): the one way a program with an E0306
   site still builds; golden and the fuzzer need it to show a report is true.

Sources: no lint, analyzer or compiler source of another project was opened, by the plan or by its review; Rust's
`unconditional_panic` and `arithmetic_overflow` stay names only (§10.3). The prototypes took this repository's
`bounds.zt` and `web_gate.zt` as their models.

### 10.4 For approval

1. **The seed chain becomes part of the trust story.** Bridge patches live in `bootstrap/chain/`. Approved
   2026-11-25.
2. **The seed refresh rule** of §10.2: every refresh appends a chain point that verify replays. Approved 2026-11-25,
   done in stage 9.
3. **The x86-64 runner** (stage 13) sends the repository to a CI provider, unless the user names a machine. Approved 2026-11-26: a CI provider, no named machine. Changed 2026-12-14: the user's Ubuntu machine, no CI provider.
4. **No outside wasm engine as an oracle** until its trigger. Approved 2026-11-26.

## Sources read and not opened

Read: this repository (SPEC, compiler, runtime and std at the commits each "As built" part names, and the notes it
links). Papers named in §4 row 5 for the hardware tagging costs: arXiv 2511.17773 and 2601.11786; §6 also names
Apple's Enhanced Security and says whether a program with its own allocator can tag its pages "was not verified". Used
as black boxes: `llvm-mc`, clang and GNU `as` as encoder oracles (§5.5, §10.2; commit 0e9ab099), `objdump -d` on built
binaries (§5.1.3), Go 1.26.5 as the AES-GCM speed baseline (§5.1.2 group D). Named as prior art with no record of what
was read of each: bytecode verifiers, SFI, MTE, CHERI, Rust (borrow checker, the `unconditional_panic` and
`arithmetic_overflow` lints), LLVM, Csmith, YARPGen, Alive2, mrustc, gccrs (§10, §10.3), and Node and wasmtime as
outside wasm engines (§10.2, not adopted). No record of any implementation code of another project opened. No record
of what was not opened. Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote
the note kept no reading list.

Stage 7 (2026-12-13 and 14, §5.5.1): no allocator or allocation-checker source opened and no paper read; `llvm-mc`,
`llvm-objdump` and `ld.lld` 21.1.2 used as black boxes.

Stage 14 plan (2026-12-19, §10.3.1): no lint, analyzer or compiler source of another project opened; the prototype
read only this repository.
