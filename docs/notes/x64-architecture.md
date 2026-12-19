# x86-64: keep the translator, or select code from the IR

Status: APPROVED by the user 2026-12-05 (the seven items of §8). Nothing is built. Branch `x64-architecture-note`
(from main 00026700); the probes ran on main 049da22c in a throwaway worktree. [direction](../direction.md) §9 asks
for this decision before memory-safety stage 7. §8 is the approved list. §10 reports a latent code generator bug
the probes found; its fix was ordered the same day as a change of its own.

The question: the x86-64 backend translates the finished arm64 code ([x86_64](../x86_64.md) "Decision"). Over the 20
goal-4 programs Zontan takes 1.07x the best baseline on arm64 and 1.52x on x86-64. Should x86-64 keep the
translator, or select its code from the IR as arm64 does?

## Decisions at a glance

| Question | Decision |
|---|---|
| Architecture | Keep the translator. An x86-64 program stays the translation of the arm64 program; no second selector is started |
| Why not select from the IR now | Its gain is not measured: the figure 0.73 of today's time is a bound from arithmetic (§5). Its cost is measured: second templates for 220 functions (5,487 lines) inside the trusted base, and an x86-64 twin for 103 of the last 150 commits to `codegen.zt` |
| A full second backend (D) | Rejected: about 10,700 emitter sites of assembly runtime would be written twice (§2) |
| Memory-safety stage 7 | Not blocked by any option, because the same allocator runs under all of them. One requirement: the validator reads the pool, the argument registers and the clobber sets from a record of the target and holds no arm64 register number (§6) |
| `call`/`ret` in the translator (B1) | Rejected as probed: geomean 1.01, `calls` 1.21 slower. The variant that keeps the return address on the stack is not measured and not scheduled |
| The allocator's pool as a parameter of the target (B2) | Approved as a later speed stage: 0.94 over 12 programs, fannkuch and spectral_norm 0.80; `calls` 1.09 slower has to be explained first (§4.2) |
| A register map per function (B3) | Not built. Its upper bound is 0.82 on `calls` and 0.73 on spectral_norm, before the register moves it needs at every call boundary |
| Hybrid: user functions selected from the IR, runtime translated (C) | Closed until a pilot measures it: hot functions selected by hand. It opens for design only when the pilot reaches 0.80 and an x86-64 bar of 1.0 cannot be met without it (§9) |
| When | The target record with stage 7. B2 and the pilot after `v0.3.0`, when the x86-64 bars of 1.0 are written |
| Finding | `int_select_code` can overwrite the cached list items address in `x11`. Latent on main, live with a smaller pool. Its fix is ordered 2026-12-05 as a change of its own (§10) |

## 1. What has to be explained

- **The factor.** Per program, (Zontan / best on x86-64) / (Zontan / best on arm64) has a geomean of 1.40 over the 18
  programs with both figures ([gate5-causes](gate5-causes.md) §6): spectral_norm 1.92, binary_trees 1.81, nbody
  1.75, json 1.66, calls 1.58, grid 1.08.
- **It is not all the translator's.** The same baseline sources are compiled for each target by their own compilers,
  and the two tables come from two CPUs (M4 Pro, i5-13500). Nothing in this note separates the translator's share of
  the 1.40 from baselines that are relatively stronger on x86-64.
- **Static shape.** In functions compiled from the IR the translator emits 1.35 to 1.45 x86-64 instructions per arm64
  instruction, and 15% to 24% of the x86-64 instructions have an operand in a `fs:` slot (11 programs, §4.2).
- **The founding reasons** ([x86_64](../x86_64.md) "Decision"). Reason 1, a second lowering repeats every change of
  `codegen.zt`: now counted (§5). Reason 2, arm64 stays the single code generator for Linux and macOS: holds.
  Reason 3, no x86-64 host to measure tuning on: gone, there is a host now, and this note is the measurement it
  asked for.

## 2. What "select from the IR" can mean

The runtime is hand-written arm64 assembly outside the IR. Calls to an `arm64.zt` encoder per file, before the
tests (counted by name, so a few hits are false): `rt.zt` 6,632, `threads.zt` 1,356, `regions.zt` 890,
`wasm_native.zt` 713, `gcm_kernels.zt` 448, `hash_kernels.zt` 279, `terminal.zt` 255, `signals.zt` 107,
`children.zt` 80. That is about 10,700 sites of runtime assembly against 2,377 in `codegen.zt`. Selection from the
IR can cover only functions that have IR, so the options are:

- **A.** The translator as it is.
- **B.** The translator kept and improved: **B1** `call`/`ret` for return prediction; **B2** the allocator's pool
  (general and float) becomes a parameter of the target, so the allocation fits the x86-64 register count; **B3** a
  register map per function instead of one per program.
- **C.** A hybrid: user and std functions get x86-64 code selected from the IR by a second set of templates; the
  assembly runtime is still translated; a fixed register map is the ABI between the two.
- **D.** A full second backend, runtime included. Rejected by the count above.

## 3. Method

Probes, as in [gate5-causes](gate5-causes.md) §1: edits in a throwaway worktree that may be unsound or unfinished,
with every output compared with the unchanged compiler's. No probe is merged. The probe compilers and their diffs
live outside the repository and are removed once this note is decided; the tables below are the record.

| Probe | Edit |
|---|---|
| base | main 049da22c |
| p1 | translator: `bl L` becomes `call`, every `bl` target starts with `pop LR`, `blr x` goes through a stub `pop LR; jmp x`, `ret` becomes `push LR; ret`. LR, frames and the return-site table are unchanged |
| p2a, p2b, p2c | `regalloc.zt`: general pool cut from 18 registers (x19..x27, x0..x8) to 11 (x19..x23, x0..x5), 8 (x19..x22, x0..x3), 6 (x19..x21, x0..x2), plus the fix of §10 |
| pf | float pool cut from 29 registers to 12 |
| p2af, p1+p2a | p2a with pf; p1 with p2a |
| p3 | the translator's home weight goes only to the named hot functions of nbody, spectral_norm, fannkuch, bytecode, grid, calls and json: the upper bound of per-function homes for those programs |

Timing on x86-64: the Ubuntu host (i5-13500), one pinned core, `ZONTAN_CPUS=1`, best of 5, variants interleaved per
round, the verify lock held, 1-minute load 0.95 and 0.92 at the start of the two runs, no output differs. Timing on
arm64: native macOS builds on the M4 Pro, best of 5, load 2 to 4. No spread between runs was measured; read
differences under 3% as noise. p3 has to be read per program: a program whose hot functions are not in its list
loses its weight and gets slower.

## 4. Results

### 4.1 Fewer registers cost little on arm64

Ratio to base on arm64, the allocator's general pool cut:

| program | 11 | 8 | 6 |
|---|---|---|---|
| calls | 1.00 | 1.02 | 1.05 |
| binary_trees | 1.00 | 1.00 | 0.98 |
| json | 1.06 | 1.07 | 1.19 |
| interp | 1.00 | 1.00 | 1.04 |
| parser | 1.00 | 1.03 | 1.13 |
| bytecode | 1.11 | 1.15 | 1.37 |
| sort_structs | 1.01 | 1.00 | 1.01 |
| nbody | 1.00 | 1.01 | 1.00 |
| spectral_norm | 1.00 | 1.01 | 1.06 |
| fannkuch | 1.05 | 1.30 | 1.38 |
| grid | 1.02 | 1.03 | 1.21 |
| geomean | 1.02 | 1.05 | 1.12 |

A selector would lose about 2% to the register count with 11 registers and 5% with 8. So the register count is not
what the 1.40 is made of. The compiler itself grows 3.7% in instructions with 6 registers.

### 4.2 The pool through the translator (B2)

Ratio to base on x86-64 (base in ms):

| program | base | p1 | p2a (11) | p2b (8) | p2c (6) | p1+p2a | p3 |
|---|---|---|---|---|---|---|---|
| calls | 1839.5 | 1.210 | 1.094 | 1.105 | 0.989 | 1.075 | 0.819 |
| binary_trees | 193.8 | 1.064 | 0.947 | 0.960 | 0.910 | 1.006 | 1.037 |
| json | 796.0 | 1.018 | 0.978 | 0.958 | 0.974 | 0.996 | 1.024 |
| interp | 646.5 | 0.849 | 1.001 | 0.997 | 0.976 | 0.842 | 1.010 |
| parser | 1514.7 | 0.947 | 0.978 | 0.954 | 0.952 | 0.934 | 1.030 |
| bytecode | 1111.9 | 0.992 | 0.928 | 0.889 | 0.886 | 0.922 | 0.887 |
| sort_structs | 341.9 | 1.002 | 1.010 | 1.050 | 1.058 | 1.013 | 1.059 |
| fannkuch | 261.8 | 1.023 | 0.796 | 1.127 | 1.195 | 0.812 | 0.815 |
| grid | 422.0 | 0.996 | 0.941 | 0.844 | 0.827 | 0.925 | 1.055 |
| geomean | | 1.007 | 0.960 | 0.983 | 0.969 | 0.944 | 0.966 |

- The pool of 11 gives 4% in geomean: fannkuch 0.80, bytecode 0.93, grid 0.94, binary_trees 0.95.
- No size is best for every program: grid and bytecode want 6 to 8, fannkuch wants 11 (it pays the arm64 spill
  cost of §4.1 below that). Picking the best size per program would give 0.920, which no single pool reaches.
- `calls` is 1.09 and 1.10 slower with 11 and 8 and level with 6, while it costs nothing on arm64. The static count
  of register operands shows the depth counter `x28`, the frame pointer and the link register with a home in all
  four builds; the template temporaries `x12` and `x13` are outside the homes with 11 and 8, and `x13` has a home
  with 6. That fits the timings but is not shown to be the cause.
- Static shape, x86-64 instructions per arm64 instruction of the same build and share of x86-64 instructions with a
  `fs:` operand, ranges over 11 programs:

  | build | instructions | `fs:` share |
  |---|---|---|
  | base | 1.35-1.45 | 15.1-23.9% |
  | p2a | 1.29-1.41 | 8.4-15.3% |
  | p2b | 1.27-1.39 | 5.5-13.3% |
  | p2c | 1.25-1.31 | 4.0-9.6% |

  calls goes from 1.45 and 23.9% to 1.26 and 5.6%, fannkuch from 1.45 and 18.9% to 1.26 and 4.0%. With nearly every
  register in a home the expansion has a floor near 1.25: two-operand moves, flag repair, compare shapes. No choice
  of homes removes that part, and removing most of the slot operands bought 3% to 4% of time.
- What stays outside the 13 homes with 11 and 8: the template temporaries `x12`..`x15`, on some programs `x28` or
  `x29`, and `x3`/`x4` (4.0% to 8.9% of operands). The homes go to different registers per program, so a map fixed
  for all programs cannot hold the pool, the hot temporaries and `x28`..`x30` once the pool is above about 6. The
  weighted count per program stays; correctness never depends on which registers get homes.

### 4.3 Floats

| program | base ms | pf | p2af | p3 | p1 |
|---|---|---|---|---|---|
| nbody | 481.0 | 0.936 | 0.935 | 0.983 | 1.010 |
| spectral_norm | 567.7 | 1.000 | 0.799 | 0.729 | 1.000 |
| stats | 733.2 | 1.005 | 0.925 | 1.045 | 1.001 |
| geomean | | 0.980 | 0.884 | 0.908 | 1.004 |

nbody's user code uses 31 float registers and 30.1% of its float operands are outside the 15 xmm homes; with the
float pool of 12 it uses 14 and none is outside (0.94). spectral_norm uses 7 float registers, all in homes: its gain
comes from the general pool (0.80) and from hot-function homes (0.73).

### 4.4 `call`/`ret` (B1)

p1 is level in geomean (1.007): interp 0.85 and parser 0.95 are faster, calls 1.21 and binary_trees 1.06 slower.
The probe keeps LR, so every call adds a store and a reload of the return address on the stack. A win on recursion
needs the return address left on the x86-64 stack, which changes the frame shape and the trace walk; that variant
is not measured. The probe also has a hole that a real design would have to close: a signal that lands between the
`call` and the `pop` sees a stale LR and `rsp` off by 8.

### 4.5 Homes for the hot functions only (B3's upper bound)

p3 on the programs whose hot functions it names: calls 0.82, fannkuch 0.82, bytecode 0.89, spectral_norm 0.73,
nbody 0.98; json 1.02 and grid 1.06 do not gain. A real per-function map pays what p3 does not: the arm64 ABI
registers (`x0`..`x7`, `x19`..`x28`, frame pointer, link register) outnumber the 13 homes, so registers move between
homes and slots at every boundary between two maps.

### 4.6 What the translator-side options add up to

The best measured combination is 0.944 over the nine integer programs (p1+p2a) and 0.941 over the twelve with p2a
for the nine and p2af for the three float programs. Against a factor of 1.40 that leaves about 1.32. If 0.94 held
over the 20 programs, 1.52x would become about 1.43x. The largest gains on single programs are 0.80 (fannkuch,
spectral_norm).

## 5. What C would cost, and what it could give

- **Second templates.** 220 of the 428 functions of `codegen.zt` (5,487 of 8,009 lines) call an arm64 encoder
  directly, at 1,548 sites; 12 more (456 lines) only call `rt` helpers that emit inline arm64 into user functions
  (189 calls to 135 helpers). Each needs an x86-64 form.
- **Keeping in step.** Since the x86-64 backend landed (2196099f, 2026-11-19) 150 commits touched `codegen.zt`; 103
  of them change a line with an arm64 encoder call, and 29 of those 103 also touch `x64_*.zt`. Under C all 103 would
  need an x86-64 twin. Over `codegen.zt`, `rt.zt`, `regalloc.zt`, `threads.zt` and `regions.zt` together, 145 of 187
  commits needed no x86-64 work with the translator.
- **A boundary.** Selected functions call translated runtime routines and are called by them, so the arm64 ABI has
  to be met at each boundary with fewer registers than it names: some argument or callee-saved registers live in
  slots there.
- **Trusted base.** [memory-safety](memory-safety.md) §8 item 4 lists 13,330 lines (9,700 at design time) of templates, encoder and
  writers and, for x86-64, the translator, decoder and encoder (2,249 + 728 + 634 lines before the tests today). C
  adds the second templates and removes nothing, because the runtime still goes through the translator.
- **The gain is a bound.** A selector as good as arm64's would reach about arm64's ratio times the register cost of
  §4.1: 1.07x times 1.02 to 1.05, so 1.09x to 1.13x where x86-64 is at 1.52x, about 0.73 of today's time. That
  assumes all of the 1.40 is the translator's (§1 says this is not known) and that the second templates are as tuned
  as the first. No probe measures native selection of even one function.

## 6. The trusted base and stage 7

Stage 7 of [memory-safety](memory-safety.md) §7 builds the allocation validator of §5.5: by dataflow over the
allocation and its moves, every use reads the location that holds its value and no value live across a call sits in
a clobbered register.

- Under A, B1 and B3 the allocation is the arm64 one, unchanged. Under B2 it is the same allocator with another
  pool. Under C it is the same allocator again, feeding other templates. So the validator is needed, and is the
  same code, under every option: stage 7 does not wait for the choice between them.
- The one requirement this note puts on stage 7: the validator takes the pool (callee-saved and caller-saved,
  general and float), the argument registers and the clobber set of a call and of each operation from a record of
  the target, the same record the allocator reads. It holds no arm64 register number. Today these are constants at
  the top of `regalloc.zt`; they become that record, with arm64 as the only value, and every binary stays
  byte-identical.
- The translator stays trusted with differential defences, as memory-safety §5.5 says. Its register map is a
  renaming applied after the validated allocation, and B2 does not change that.
- B2 ends one property: today the x86-64 program is the translation of the very program the arm64 suites test.
  With its own pool, the x86-64 allocation is exercised only by suites that build for x86-64. Those run natively on
  the x86-64 host and in CI; in addition a test-only switch builds arm64 with the x86-64 pool, so the Mac and the
  arm64 container run golden and the fuzzer on that allocation too. The pool probe found §10 exactly this way.

## 7. The options side by side

| Option | Measured gain on x86-64 | To write | To keep in step | Trusted base | Verdict |
|---|---|---|---|---|---|
| A, translator as is | none | nothing | 29 of 103 emitting commits touch `x64_*.zt` | unchanged | the base of the recommendation |
| B1, `call`/`ret` | 1.007; interp 0.85, calls 1.21 | translator calls, stubs, the stop handler's window | nothing new | translator grows | rejected as probed |
| B2, pool per target | 0.960 (11 general), 0.941 with the float pool; fannkuch 0.80, spectral_norm 0.80, calls 1.09 | pool constants become a record; a test switch | nothing new | unchanged in size; x86-64 allocation tested by x86-64 builds and the switch | later speed stage |
| B3, map per function | upper bound 0.73-0.89 on four programs, before boundary moves | maps, boundary moves, the trace walk and the stop handler per map | nothing new | translator grows | not built |
| C, hybrid | none measured; bound 0.73 | second templates for 220 functions, 135 inline helpers, the boundary | a twin for 103 of 150 commits | grows by the second templates | closed until a pilot |
| D, second backend | none measured | C plus about 10,700 runtime sites | every runtime commit twice | doubles the assembly runtime | rejected |

## 8. For approval

1. **The translator stays the x86-64 architecture.** No selection from the IR is designed or built now.
2. **Stage 7 goes ahead** with the requirement of §6: pool, argument registers and clobber sets come from a record
   of the target; arm64 is the only value; binaries stay byte-identical.
3. **B1 is rejected as probed, B3 is not built, D is rejected.**
4. **B2 is a speed stage after `v0.3.0`** (stage X2 of §9), not part of the closed list of 0.3.
5. **C stays closed until the pilot of §9 (stage X3) is run**, and opens for a design note only when both hold: the
   pilot reaches 0.80 of the translated time on at least two of its three programs, and an x86-64 bar written for
   1.0 cannot be met with B2. Below that the cost of §5, paid on about two commits in three for as long as the
   backend lives, buys too little.
6. **The x86-64 bars of 1.0** ([direction](../direction.md) §9, "What 1.0 needs") are written after X2 and X3 have
   numbers, not before: until then nothing says what the translator can reach.
7. **The finding of §10** is fixed as its own change, ordered by the user. Recommended now, on its own: it is a
   bug, and it does not wait for B2.

Expensive to reverse: only item 5 if it is ever answered with yes. Items 1 to 4 and 6 keep every later option open.

Decision (2026-12-05): the seven items are approved, and the fix of item 7 is ordered now.

## 9. Stages

| Stage | Content | Bars | Model |
|---|---|---|---|
| X1 | Inside memory-safety stage 7: the target record in `regalloc.zt`, read by the allocator and the validator | every `bench/perf` program builds to the same bytes on the three native targets; no register number literal in the validator. Done 2026-12-14 ([memory-safety](memory-safety.md) §5.5.1): `Machine` in `regalloc.zt`, the bytes unchanged at step 1, golden job `regalloc_imports` holds the literal rule | large high |
| X2 | B2: an x86-64 value of the record (start from 11 general and 12 float registers), the test-only switch that builds arm64 with that pool. First step: explain `calls` (§4.2), and budget the hot template temporaries if they are the cause | x86-64 geomean over the 12 programs of §4 at most 0.96 and no program over 1.03; arm64 and macOS binaries byte-identical; golden and the fuzzer green on arm64 with the switch; x86-64 self-build at most 1.02 | large high |
| X3 | The pilot for C, outside the repository: `fib`, `tak` and `ack` of calls, the hot loops of fannkuch and of spectral_norm written by hand as x86-64 code a template selector could emit (the same checks, depth counter, frames and allocation with the x86-64 pool; memory operands and two-operand forms chosen per operation, nothing a template could not do), run in place of the translated functions | a table against the X2 build; item 5 of §8 reads it | top high |

X2 and X3 start after `v0.3.0` unless the user orders one earlier; neither blocks stage 7. A missed bar of X2 is
reported with its cause and decided by the user, as every stage bar is.

## 10. Finding: `int_select_code` can overwrite the cached items address

`int_select_code` in `codegen.zt` loads its second operand with `use_x(.., 11)`. When that value lives in a stack
slot this emits `ldr x11, [sp, #n]`. `keeps_items_address` lists `OSelect` among the operations that keep the
cached list items address, which lives in `x11` (`items_address`). A later index of the same list then uses the
overwritten `x11`.

- Seen with the pool cut to x19..x23: the tests of `compiler/bounds.zt` crash in `length_roots`
  (`ldr x11, [sp, #0xb0]; csel ..; str x19, [x11, x23, lsl #3]`) and the self-build exits with 139.
- A scan for the pattern finds 2 sites in that test image and none in the compiler built by main (4,094,503
  instructions). Two attempts to reproduce it with the unchanged pool failed. So it is latent on main: it needs a
  select whose second operand is spilled between two indexes of one list.
- Probe fix: `OSelect` leaves `keeps_items_address`; with it the three cut pools self-build and run. Its cost on
  main is not measured.

It is recorded here because B2 would make it live on x86-64. The fix touches the code generator, so the user orders
it.

- Fixed in 649c2cc0 (2026-12-05): the select loads into `x13` and keeps the cache; a `Str` compare, the only other
  listed operation that wrote `x11` (through `rt.str_cmp` and `rt.str_eq`), now forgets it. Both crashed on the
  unchanged pool; fixtures `index_after_spilled_select` and `index_after_str_compare`.

## 11. Not measured

- The translator's share of the 1.40 against the baselines' (§1).
- Native selection of any function (§5); that is stage X3.
- `call`/`ret` with the return address kept on the stack (§4.4).
- Why `calls` slows down with pools of 11 and 8 (§4.2).
- The run-to-run spread of the timings; one run per table.
- The 8 goal-4 programs outside the 12 of §4.

## Sources read and not opened

Read: this repository (its code, SPEC and measurements made here). The note names no source outside this repository.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
