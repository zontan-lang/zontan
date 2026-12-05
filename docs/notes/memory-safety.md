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
| Run-time cost | Stage bars: geomean <= 1.01x, no program over 1.02x, binaries <= +1%; the checker and the validators cost build time only (<= +10%) |
| Object layout, SPEC | No layout change. One SPEC sentence: running out of stack aborts (§3) |
| Weak points against Rust after stage 8 | Backend: an operation matrix over five runs and guard-heap fuzzing on a runner. Seed lineage: every seed refresh is a chain point rebuilt from the seed before it (`bootstrap/chain.sh`); the first listed seeds are trusted as they are. Checker: IR mutation fuzzing and a second checker written blind, test-only. x86-64: a runner, the user's decision (§10) |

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
[native-audit](native-audit.md)). Each family goes one of three ways:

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

### 5.4 The checker, part 2: ownership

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
| 4 | `decide_checks` and the annotation; the code generator obeys | binaries byte-identical to stage 3 | large high |
| 5 | `safe_ir.zt` V1-V4, V7, strict mode, fixtures, mutation adequacy, the 5-bit check | §5.3 | top high for the rule set (it defines what "safe IR" means), large high to build |
| 6 | V5, V6, the operand table; V8 once D2 is on main | zero rejections in strict mode; mutants of `rc.zt` that drop early are rejected | large high |
| 7 | Register allocation validator, arm64 encoder vectors | the two regalloc mutations of port-limits §5 rejected at build time; build time within the +10% total | large high |
| 8 | Numbers, capabilities.md §1 restated with §8 below, native-audit tables re-issued | | mid medium |
| 9 | W2 (§10): the seed chain: bridge patches, `bootstrap/chain.sh`, points file, the replay in verify, the refresh rule in bootstrap/README.md | the replay of a refresh reaches the tree's linux-arm64 stage2 byte for byte, and its `--target macos` and `linux-x86-64` builds equal the committed seeds when bootstrap reports them current; the replay under 1 minute | large high |
| 10 | W1: operation matrix generator, template coverage counter, five runs per program | every (operation, operand form) pair a template distinguishes is reached; the seeded template mutations are caught; suites green | large high |
| 11 | W3: `--ir-mutant`, mutation driver | zero checker holes; every rule V1-V7 rejects at least one mutant class | large high |
| 12 | W3: second checker, test-only, its own session | zero disagreements in strict mode on verify and on every mutant of stage 11 | large high |
| 13 | W4: x86-64 runner, once the user decides | bootstrap and fixed point, x64 golden, the S1 probe and the guard-heap suites green on real x86-64; the nightly fuzz hour clean | mid medium |
| 14 | W5: warnings for definite failures | §10.3 | large high |

Stages 1 and 2 are independent of the rest and of each other. Stage 3 touches `lib/` and the code generator's
builtins widely, so it runs alone on main like the goal-4 gaps. D2 (branch `d2s1r`) should merge before stage 4
changes the IR types. Stage 9 depends on nothing and can run now; stage 10 needs stage 2; stage 11 needs stage 5
(its ownership mutants stage 6); stage 12 needs stage 11; stage 14 needs stage 4.

## 8. What stays trusted after stage 8

Stated plainly, so the claim in capabilities.md §1 can be rewritten against it:

1. The hardware, the kernel, and on macOS libSystem's syscall, pthread and sandbox entry points.
2. The seed lineage. The checker is compiled by the compiler it checks; a seed that miscompiles the checker defeats
   it, and the fixed point proves only self-consistency. Stage 9 ties every later seed to the one before it
   (§10.1); the first listed seeds stay trusted as they are.
3. `safe_ir.zt` (estimate 2,000 lines) and the operand table. This is the part that replaces the frontend, `lower`,
   the passes, `bounds.zt`, `unique.zt` and `rc.zt` (26,053 lines) in the trusted base.
4. The code generator's templates per operation, the arm64 encoder, the object writers (about 9,700 lines), and for
   x86-64 the translator and its encoder (3,695). Tested, with register allocation validated.
5. The assembly runtime and the kernels (7,749 lines): allocator, count paths, walks, thread start and join, D2's
   region code. Tested, under `--guard-heap`.
6. For capabilities, beyond memory safety: the effect checker and the policy code in `lib/runtime.zt`. Out of this
   note's scope, unchanged.

Std (32,609 lines) is no longer in the list for memory safety.

Not covered by any stage: side channels, resource exhaustion, the fail-stop of §3's walks.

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

No object layout changes. No SPEC semantics change beyond item 5.

## 10. Weak points against Rust after stage 8, and how each is closed

After stage 8 four parts of the claim rest on less scrutiny than Rust's do. A fifth difference, rejection at compile
time, comes last because it is smaller than it looks.

| Weak point | Rust's answer | Zontan's answer | Stages |
|---|---|---|---|
| W1 the backend: templates, encoder and writers (about 9,700 lines) and the assembly runtime (7,749), tested by this project only | LLVM: many users, generators such as Csmith and YARPGen, Alive2 on its optimizations | an operation matrix run five ways; fuzzing under the guard heap on a runner; the register allocation validator; routines moved into checked source | 2, 7, 10, 13 |
| W2 one seed lineage | mrustc and gccrs rebuild rustc | a chain in which every seed refresh is rebuilt from the seed before it and compared byte for byte; no second implementation rebuilds the first listed seeds | 9 |
| W3 the checker is new code nobody else has read | a borrow checker read by many, still with open soundness bugs | IR mutation fuzzing; a second checker written blind from the rules, test-only; the 5-bit exhaustive check | 5, 11, 12 |
| W4 x86-64 has never run on real hardware | tier 1 targets tested on real hardware in CI | an x86-64 runner, the user's decision | 13 |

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
- **Fuzzing under the guard heap** is stage 2's fourth run. On the x86-64 runner (stage 13) the fuzzer also runs for
  an hour nightly; the Mac keeps its seed-1 wasm engine leg.
- **Register allocation validator and arm64 encoder vectors**: stage 7 as planned. `llvm-mc` is not on the Mac; the
  vectors are made in the Docker image (Alpine's `llvm` package, version pinned), at test time only.
- **Assembly into source**: §5.5's opportunistic moves, no stage. Each move takes a routine out of W1's 7,749 lines.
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

- **An x86-64 runner (stage 13), waiting for the user.** A GitHub Actions x86-64 Linux runner, manual and nightly:
  the Linux x86-64 seed's bootstrap and fixed point run natively, `zt-x64-golden` with no emulator, the S1 probe, the
  `--guard-heap` suites, and the fuzzer for an hour. Today x86-64 runs only under Rosetta, which Apple has
  deprecated. Sending the private repository to a CI provider is the user's call (direction.md §7 item 7); the same
  script runs on a machine the user provides or a rented VM.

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
most.

### 10.4 For approval

1. **The seed chain becomes part of the trust story.** Bridge patches live in `bootstrap/chain/`. Approved
   2026-11-25.
2. **The seed refresh rule** of §10.2: every refresh appends a chain point that verify replays. Approved 2026-11-25,
   done in stage 9.
3. **The x86-64 runner** (stage 13) sends the repository to a CI provider, unless the user names a machine. Approved 2026-11-26: a CI provider, no named machine.
4. **No outside wasm engine as an oracle** until its trigger. Approved 2026-11-26.
