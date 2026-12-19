# Wasm engine: running Zontan's wasm without Node

Status: decided 2026-11-24 (design only; the user asked that day to replace Node with Zontan wherever Zontan runs
wasm). The work lands in the stages of §8. Measurements in §2 were taken on main 98f02c7 (the S7 seeds) on the
user's Mac (Apple Silicon, 12 cores, load 6-7 from other sessions, `nice -n 10`), best of two runs.

## Decisions at a glance

| Question | Decision |
|---|---|
| Engine | Ahead-of-time translation of the module into arm64 inside the compiler's own native backend: the translated functions go into the same `Asm` as a small host program written in Zontan, and leave through the same ELF and Mach-O writers; x86-64 comes from the existing arm64 -> x86-64 translator. No interpreter, no JIT, no translation cache. |
| Code quality | Stage 1 emits single-pass code over a lazy value stack with fixed homes for locals (the most used ones in callee-saved registers, single-definition constants as immediates). Stage 5 gives locals linear-scan registers and fuses the patterns the backend emits. Bar: the self-build through the engine at most Node's time. |
| Host interface (Q1) | Zontan's own 23 `env` imports, unchanged. No WASI. |
| Memory bounds (Q2) | Guard pages: each instance reserves 8 GB `PROT_NONE`, `mprotect`s what the module has grown into, and emits no check. No signal handler: an access outside the memory kills the process with `SIGSEGV`/`SIGBUS`, and correct Zontan output never makes one. |
| Wasm seed (Q3) | The committed wasm seed and every Node fallback go. The wasm target stays (frozen) and is tested through the engine. A host without a native seed runs the static Linux seeds in a container, or gets a backend and a cross-built seed. |
| Scope (Q4) | Exactly what `compiler/wasm_encode.zt` can emit (88 opcodes, §4.2). Anything else is rejected with the opcode and function named. |
| Command line | `zontan run <file.wasm> [args...]` translates for the host and runs the result; `zontan build <file.wasm> [-o <out>] [--target linux-arm64\|linux-x86-64\|macos-arm64]` writes the native executable. `build --target wasm` writes only `<out>.wasm`. |
| Rejected | An interpreter; a Liftoff-style compiler without register homes; lifting wasm into Zontan's IR; WASI preview 1; explicit bounds checks; keeping Node for unsupported hosts; a translation cache. |

## 1. Where Node runs today

| Place | What runs | Replacement |
|---|---|---|
| `verify.sh --mac` (not `--quick`), job `golden wasm` | `ZONTAN="node <oracle>/seed.mjs"`: the compiler built by stage2 with `--target wasm` runs every golden job; its `run` and `test` build each program for wasm, and the host's `exec` starts another `node` on it | the stage2-built `seed.wasm` translated once (`stage2 build seed.wasm -o seed-native`), `ZONTAN=<seed-native>`; a wasm `exec` goes back to stage2 |
| `bin/zontan` on a host that is not macOS arm64, Linux arm64 or Linux x86-64 | `node bootstrap/zontan.mjs` builds stage1 and the compiler as wasm, then `node zontan.mjs` runs it | an error naming the supported hosts and §5.3's two ways |
| `bootstrap/bootstrap.sh` on such a host | `node bootstrap/zontan.mjs build compiler/zontan.zt -o stage1` | the same error |
| `zontan build --target wasm` | writes `<out>.wasm` and the Node launcher `<out>.mjs` (`lib/host.mjs`) | `<out>.wasm` only; `zontan run <out>.wasm` runs it |
| Outside the repository | the local `zt-cpuprof` recipe (`node --cpu-prof` on a wasm program); `NODE_OPTIONS` in `zt-x64-golden/run.sh` (set for a Node fallback that no longer runs there) | a translated program is native code: `zt-perf` and `zt-stacks` apply; the settings go |

A Zontan-written engine runs only where native Zontan already runs, so it can never replace the Node fallback on a
host without a native seed (§5.3 settles that case).

## 2. Measurements (2026-11-24)

Self-build: `compiler/zontan.zt` to linux-arm64, every output byte-identical to the native one.

| Configuration | Wall | CPU | Peak RSS |
|---|---|---|---|
| Native macOS seed | 5.10-5.32 s | 5.0-5.2 s | 391 MB |
| Node 26.10, the launcher's flags (TurboFan only, eager), `--v8-pool-size=1` as verify runs it | 9.56-9.68 s | 12.0-12.1 s | 1.97-2.00 GB |
| same, default compile pool (12 threads) | 7.75-7.76 s | 11.9-12.0 s | 2.06-2.07 GB |
| TurboFan with explicit bounds checks (`--wasm-enforce-bounds-checks`) | 10.85-11.02 s | 13.9-14.0 s | 1.97 GB |
| TurboFan without bounds checks (`--no-wasm-bounds-checks`) | 9.63-9.99 s | 12.2-12.5 s | 1.98 GB |
| Liftoff only (V8's single-pass baseline compiler, no tier-up) | 26.74-27.39 s | 26.6-27.3 s | 2.13-2.22 GB |

- V8 compiles the 14.5 MB seed in 2.65 s with TurboFan on one thread (peak 1.4 GB) and in 0.37-0.40 s with Liftoff.
  TurboFan code therefore runs the self-build in about 6.9 s (1.36x native), Liftoff code in about 26.5 s (3.8x
  TurboFan code).
- Explicit bounds checks cost +13-14% of the wall time, about +20% of the execution time; guard pages cost nothing
  measurable (the no-check run is within noise of the default).
- The linear memory ends the self-build at 717 MB. Node's 2 GB peak is mostly its compiler; the engine's peak should
  be the memory plus the code, about 0.8 GB.
- One golden job of the wasm golden (`run` of `tests/native/abort_add_imm.zt`, an 11 KB program) takes 5.3 s, of
  which about 5 s is Node compiling the seed again. The job has 324 cases and took 256-344 s in the last five
  `verify.sh --mac` runs (6 parallel jobs): about 14 CPU-minutes per run go into recompiling one unchanged module.

The seed module (`bootstrap/zontan.wasm` at 98f02c7, 14,545,349 bytes): code 10.9 MB, data 3.5 MB, 4,913 functions,
112 types (73 with several results), at most 21 parameters and 15 results (271 functions take more than 8
parameters, 133 return more than 8 values, 1,416 more than one), 10 mutable globals (8 `i64`, 2 `i32`), memory
841 pages minimum and no maximum, one table, exports `memory` and `start`. Its 5.05 M instructions: `local.get` 26%,
`i64.const` 13%, `i32.wrap_i64` 12.9% (before every memory access), `local.set` 9.3%, `i64.load` 7.0%,
`i64.store` 4.9%, `call` 3.4%, `if` 2.7%; `br_if` 231, `call_indirect` 138, `br_table` none. Locals per function:
median 28, maximum 24,305; block nesting up to 310 deep; the largest body is 497 KB. 91% of the locals that are
written are written once, and 35% are written once with a constant: the backend gives every IR value its own local
(docs/wasm.md, decision 3), so the module is SSA code with a stack encoding.

## 3. Options

| Option | Self-build estimate | Verdict |
|---|---|---|
| Interpreter in Zontan | 10-50x native: 1-4 min; a golden job 5-30 s instead of 5 s | rejected: slower than today's Node in the one place it would run |
| Single-pass compiler with locals in frame slots (Liftoff, Winch) | about Liftoff's 27 s (2.8x Node) | stage 1's starting point only |
| Single pass with allocated homes for locals (chosen) | 7-10 s after stage 5 | the module is SSA code: register homes for its locals plus a handful of peepholes recover most of what TurboFan gets, since the Zontan optimizer already ran |
| Lift wasm into Zontan's IR and run the native pipeline | best code | rejected: the IR is a value IR (reference counts, overflow-checked `Int`, no raw memory); raw loads and stores would need memory effects in 30 passes that change daily |
| wasm2c (Zig's zig1 route) | C compiler speed | rejected: needs a C compiler (goal 2) |

Where the host lives:

| Option | Verdict |
|---|---|
| (H1) A Zontan module (`lib/wasm_host.zt`) compiled by the normal pipeline into the same `Asm` as the translated functions | chosen: each import is a few lines over the `sys_*` intrinsics `runtime.zt` already uses on both OSes, startup and stack come from `rt_emit_start`, x86-64 and macOS come for free, and agents read and change Zontan, not assembly |
| (H2) Assembly routines like `compiler/rt.zt` | rejected: about 23 routines in assembly, with the fork, exec and directory code written again |
| A separate engine program | rejected: it would carry the whole backend anyway, and `zontan run x.wasm` is where an agent looks |

## 4. The design

### 4.1 Pipeline

`zontan run <file.wasm>` and `zontan build <file.wasm>`:

1. Read the module (a `Str`: `compiler/` stays free of `Bytes` while verify runs it as wasm) and decode it
   (`compiler/wasm_load.zt`): sections, function bodies into instruction arrays, the subset check and a type stack
   per function (§4.2). Errors name the function (from the `name` section) and the byte offset.
2. Check and lower the host program (§4.5) with the runtime, as for any program. The host's import functions are
   lowered as roots (`lower_roots`, the mechanism `runtime.zt` routines use), so the passes keep their ABI and
   codegen finds them by name.
3. `codegen.assembled` builds the host's `Asm`; the translator (`compiler/wasm_native.zt`) appends the module's
   functions, import thunks, export entries, tables and data, and binds the labels the host's intrinsics call.
4. The writers run as in `codegen.build`: Mach-O with shims, ELF, or ELF through `write_x64_executable`.
5. `run` then `exec`s the image with the remaining arguments (the same `sys_exec` path as `zontan run x.zt`).

No cache: verify translates the seed once with `build`, and every other module is small (§7 bars the cost).

### 4.2 Supported subset

Types `i32`, `i64`, `f64`; block types void or one value; function types with any number of parameters and results.
One memory (minimum pages, no maximum), one `funcref` table with one active element segment at offset 0, mutable
`i32`/`i64` globals with constant initialisers, function imports from `env` only, exports `memory`, `start`,
`run_test` and the five web exports (`web_text`, `web_event`, `web_frame`, `web_timer_done`, `web_response`), active data segments at constant offsets, custom sections `name`, `zontan.call_sites` and
`zontan.manifest`. Instructions:

- control: `unreachable block loop if else end br br_if return call call_indirect drop select`
- variables: `local.get local.set local.tee global.get global.set`
- memory: `i64.load f64.load i64.load8_u i64.store f64.store i64.store8 memory.grow memory.copy memory.fill`
- constants: `i32.const i64.const f64.const`
- `i32`: `eqz eq le_s ge_u add and or shl`
- `i64`: `eqz eq ne lt_s lt_u gt_s gt_u le_s le_u ge_s ge_u clz ctz popcnt add sub mul div_s rem_s and or xor shl
  shr_s shr_u rotl`
- `f64`: `eq ne lt gt le ge abs neg ceil floor trunc sqrt add sub mul div copysign`
- conversions: `i32.wrap_i64 i64.extend_i32_s i64.extend_i32_u i64.trunc_f64_s f64.convert_i64_s
  i64.reinterpret_f64 f64.reinterpret_i64`

The decoder's opcode table imports the 64 opcode constants of `compiler/wasm_encode.zt` (the other 24 opcodes are
literals inside its emitting functions), and a test builds a module through every constant and emitting function
there and translates it. Together with the golden job of §8 stage 1, a backend change that emits a new opcode fails
the engine's tests, not a user's run.

### 4.3 Code generation

Per function, a pre-pass over the decoded body records block structure, loop depth, each local's definitions and
uses, and whether the function calls. Homes come from it: a local written once with a constant has no home (every
`local.get` is that constant); stage 1 gives the most used other locals (loop-weighted static counts, like the
x86-64 translator's `choose_homes`) the free callee-saved registers `x19-x26` and `d8-d15` and the rest frame
slots; stage 5 replaces that with linear scan over the locals' live intervals (loop-extended, no splitting, so a
merge never needs moves), callee-saved registers for intervals that cross a call and caller-saved ones otherwise.
The emitter is the same in both: one forward pass over a value stack whose entries are a constant, a local not yet
read, a scratch register, a pending comparison (flags) or a spilled slot; an operation reads its operands where
they are (immediates fold into `add`/`sub`/logical/shift/compare forms), and a result followed by `local.set`
lands in that local's home directly.

| Part | Rule |
|---|---|
| Registers | `x27` holds the memory base in all translated code (callee-saved in Zontan's convention, so host calls keep it); `x28` is the Zontan call-depth register and is never touched; `x18` is never used; `x16`/`x17` are address and trap scratch; `x9-x15` and `d16-d31` hold value-stack entries. |
| Frames | `stp x29, x30` prologue and `x29` chain like Zontan functions, so `trace` (§4.5) walks them; locals' slots and spill slots below. |
| Calls | Zontan's layout: arguments and results by position in `x0-x7` / `d0-d7`, the rest in the outgoing area exactly as `codegen.zt` passes parameters and results past `REGISTER_ARGS`. Value-stack entries below the arguments are spilled first. |
| `call_indirect` | Index below the table size and type index equal (types are deduplicated by the encoder) or trap, then `blr`; the table is data words with code relocations (`code_relocs`), so x86-64 patches them. |
| Control flow | Labels per block; `if` tests the low 32 bits (`cbz w`) or branches on a pending comparison; an `if` with a result and a function's results go through fixed registers; locals keep one home per function, so `br` and `end` move nothing else. |
| Memory access | `add x16, x27, wA, uxtw` then `ldr`/`str` at the offset (or `ldr x, [x27, xA]` when the offset is 0 and the address is known zero-extended); `i64.load8_u` uses `ldrb`. No check. |
| `i32` values | Kept zero-extended in `x` registers; `i32.wrap_i64` is a `mov w, w` unless its consumer reads only the low 32 bits. |
| Arithmetic | `i64` operations wrap; `div_s` traps on a zero divisor and on `INT_MIN / -1`, `rem_s` traps on zero only and gives 0 for `INT_MIN % -1`; shifts and `rotl` take the count mod 64 (as `lslv`/`rorv` do); `popcnt` uses the sequence codegen already emits for Zontan's own popcount; `trunc_f64_s` traps on NaN and out-of-range values. |
| `memory.copy` / `fill` | Calls to emitted `memmove` / `memset` routines (overlap safe). |
| Traps | `unreachable` and the checks above branch to one routine per kind that writes `wasm trap: <kind> in <function>` to stderr and raises `SIGABRT`, so a trapping test child reads as a crash, as on Node (outside a test Node exits 1 with its stack trace; only a bug traps, so the difference never shows in a golden). |
| Stack | The module bounds recursion itself (a depth parameter checked against `MAX_DEPTH`, 10,000 nested calls, with Zontan's overflow abort), and the translated code runs on the host's 1 GB stack like native code. Stage 1 frames hold a slot for every local not in a register or constant, so they are larger than native frames: stage 1 reports the largest frame of the seed (the 24,305-local function) and passes the overflow goldens; stage 5's linear scan shares slots. |

Every instruction the translator emits must be an `arm64.zt` encoding that `x64_decode.zt` decodes; a new form is
added to both, with the translator's tests, in the stage that first needs it.

### 4.4 Memory

`wasm_instantiate` maps 8 GB `PROT_NONE` (`MAP_NORESERVE`), `mprotect`s the initial pages read-write, copies the
data segments, sets the globals (bss words) and stores the base and page count in bss. `memory.grow` checks the
page limit (65,536, the wasm32 maximum, since the modules declare none), `mprotect`s the next range and returns the
old count, or -1. The base never moves, so `x27` is loaded once per entry. Every address is
`base + zero-extended i32 + offset (< 2^32)`, below `base + 8 GB`, so no access leaves the reservation. `mmap`,
`munmap` and `mprotect` are in `rt.zt`'s syscall table, its libSystem table and the x86-64 number table already. A
test child (§4.5) unmaps the parent's reservation and instantiates afresh.

### 4.5 Host

`lib/wasm_host.zt`, embedded like `runtime.zt`, has a `main` (`wasm_instantiate()`, then `wasm_invoke` of `start`)
and one function per import. New intrinsics in `lib/native.zt`, lowered by `codegen.zt` to calls of labels the
translator binds: `wasm_instantiate()`, `wasm_invoke(export, argument)`, `wasm_text(at, len) -> Str` (copy out of
the memory), `wasm_put(at, text)` (copy in), `wasm_trace(at, depth) -> Int`, `wasm_spawn_test(index) -> Int`,
`wasm_wait_test() -> Int` and `wasm_call(export, args) -> Int` (call web export `export`, an index in
`web_export_names()`, with seven words loaded into `x0-x6` and the same bits into `d0-d6`; the engine `brk`s on an
export the module lacks).
Argument conventions, return values and errno numbers match `lib/host.mjs`, which the wasm runtime was written
against: `-errno` with Linux numbers on every OS (on macOS the host maps the native values, at least the four
`host.mjs` maps), path lengths with the trailing NUL where `host.mjs` strips it.

| Import | Host |
|---|---|
| `write(fd, ptr, len)`, `read(ptr, cap)` | `sys_write` until all is written; `sys_read` of fd 0, then `wasm_put` |
| `exit(code)` | `exit` of `std.env` |
| `arg_count`, `arg_len`, `arg_copy` | the program arguments without `argv[0]`, then a missing entry, then the environment, then a missing entry (the index scheme of `host.mjs`) |
| `open`, `read_fd`, `write_fd`, `close`, `fchmod` | `sys_open` (flags 0 = read, otherwise write), `sys_read`, `sys_write`, `sys_close`, `sys_fchmod` |
| `access`, `mkdir`, `unlink`, `rmdir` | the `sys_*` intrinsics of the same names |
| `getdents(fd, ptr, len)` | `sys_getdents`; on macOS the records are rewritten in the Linux `dirent64` layout the wasm runtime parses (name at 19) |
| `clock(id)`, `sleep(ms)`, `entropy()` | `now_nanos` for `CLOCK_REALTIME`, otherwise `monotonic_nanos` (`std.time`); `sleep_for_millis`; 8 bytes of `sys_getrandom` |
| `trace(ptr, depth)` | `wasm_trace`: walk the `x29` chain as `collect_return_sites` in `rt.zt` does, map each saved return address through a table the translator builds from `zontan.call_sites` in the format of the native return-site table (so the x86-64 translator relocates it the same way), skip unknown frames, write the outermost `depth` site ids innermost first, as `host.mjs` does |
| `exec(image, blob, count)` | a native image: `sys_exec`. A wasm image: write it to a private temporary directory, run `<engine> build <tmp>.wasm -o <tmp>` (`std.process`), read the result, remove the directory, `sys_exec` it. `<engine>` is `$ZONTAN_ENGINE`, else `zontan` on `PATH`, found at run time (§10: compiler code cannot read its own `argv[0]`, so the path cannot be embedded); `bin/zontan` and verify set `ZONTAN_ENGINE`, and an engine that cannot be started or fails makes `exec` return `-EIO` after a `wasm engine: ...` line on stderr |
| `spawn_test(index)`, `wait_test()` | intrinsics `wasm_spawn_test(index)` and `wasm_wait_test()`: a translator routine modelled on `rt_emit_spawn_test` (`pipe2`, `clone`, the child's `dup3` of the write end onto fd 100 and of stderr onto stdout, which is what `host.mjs` imitates in-process); the child unmaps the parent's reservation, instantiates afresh, invokes `run_test(index)` and exits 0; the parent returns the read end, which the runtime reads like any fd (`host.mjs` returns 100 and serves it from a buffer). `wasm_wait_test` is `rt_emit_wait_test`: the `wait4` status, `code << 8` or the signal, as `host.mjs` reports it |
| `web_*` (a module built `--target web`) | rooted only when the module imports `web_apply`. State is one `WebHost` record (reference DOM of `std.web_dom`, window listeners, requests, timers, clock, items, path) kept in `web_slots()[0]` and taken and put back around every export call. `web_apply` copies the patch list and its string operands out of the memory and runs `std.web_dom.apply`; `web_park` plays the event script of [web](web.md) §3.8 from stdin with the parser helpers `std.web` uses (events bubble along the DOM's parents, then window listeners; one `web_frame` per line or fired timer that wants one), prints what the native session prints with `write_fully`, and exits 0 (a bad line: `error: script line N: ...` on fd 2, exit 1); strings go into the module through `web_text(length)` and `wasm_put`; i32 arguments are masked to 32 bits |

The host has no policy: a policy for a wasm program stays a usage error ([capabilities](../capabilities.md) §6),
since the imports are unchecked on every host. If wasm is ever unfrozen, the checked `std.fs` wrappers can replace
the raw intrinsics here without changing the module side.

### 4.6 Targets

macOS arm64 and Linux arm64 in stage 1, Linux x86-64 in stage 3: the host's OS differences are those of the
native runtime, and the translated code contains no syscall. `zontan build x.wasm --target linux-x86-64` on the
Mac is a cross-translation like any cross-build.

### 4.7 Not built

WASI; general wasm (`br_table`, `f32`, SIMD, reference types, tail calls, threads, multiple memories); a JIT; a
translation cache; a fault handler (add one only if engine debugging needs it); a browser host. If wasm is unfrozen
for the web, a browser host is written then, against the `env` interface documented in
[wasm](../wasm.md) decision 6.

## 5. Questions settled

### 5.1 Host interface: Zontan's imports, not WASI preview 1

- Who runs Zontan wasm after this note: the engine, and nothing else (wasm is frozen, the web target has no host
  today, and the Node launcher goes). WASI's one benefit, third-party runtimes, has no user.
- WASI would not make the compiler module portable anyway: `run` needs `exec`, `test` needs a fresh instance per
  test, `build` needs `fchmod`, aborts need `trace`; none exists in WASI preview 1, so the module would still import
  Zontan functions that wasmtime or wasmer do not provide.
- Size: the 23 imports map one-to-one onto the `sys_*` intrinsics the native runtime uses (each host function is a
  few lines). WASI preview 1 has 46 functions; the 16 Zontan would need bring preopened-directory path resolution,
  iovecs, filestat structs, WASI errno numbering and rights flags into `wasm_codegen.zt` and `runtime.zt`, a rewrite
  of the frozen backend's whole system layer with every golden output to re-verify.
- Capabilities: WASI's preopens fit `--allow-read=<dir>`, but wasm policies are a usage error and stay one; §4.5
  shows where checks would go without WASI.

Revisit only if wasm programs are published for outside runtimes; that would be a second host flavour for programs,
never for the compiler.

### 5.2 Memory bounds: guard pages

Explicit checks cost V8 +13-14% wall (+20% execution) on the self-build, guard pages nothing (§2). For the engine,
guard pages are also the simpler code: one reservation and an `mprotect` per grow against a compare and branch on
every one of the ~600 K loads and stores in the seed, plus a size register or load. Zontan's wasm never relies on a
memory trap for its semantics (index checks, overflow and aborts are explicit code), so an out-of-range access means
an engine or backend bug, and a `SIGSEGV`/`SIGBUS` kill is the right loud failure. The reservation is virtual
(`MAP_NORESERVE`, like the 2 GB stack mapping the runtime already makes); a host that refuses 8 GB of address space
gets a clear error at instantiation.

### 5.3 The wasm seed's role: removed

- On macOS arm64, Linux arm64 and Linux x86-64 the native seeds are strictly better; the wasm seed only serves other
  hosts, where it needs Node, because the engine is native Zontan and cannot run where Zontan does not.
- There it buys little: the compiler emits only the targets it has, so a wasm-hosted compiler on, say, an Intel Mac
  or Windows can build Linux and macOS arm64 binaries it cannot run, and nothing tests that path.
- What a new host needs instead: with Docker (or any Linux VM), the static Linux seeds run as they are, on any OS.
  For a native toolchain on a new OS or ISA, a backend written on a supported host, then
  `zontan build compiler/zontan.zt --target <new>` cross-builds the seed (Go's model). The wasm seed helps neither.
- So `bootstrap/zontan.wasm` and `bootstrap/zontan.mjs` leave the repository (14.5 MB less in every seed refresh),
  `bin/zontan` and `bootstrap.sh` report an unsupported host instead of falling back, and `lib/host.mjs` goes.
  `bootstrap.sh` still builds `seed.wasm` with stage2, since verify runs it through the engine. Reversing this
  costs one `--target wasm` build and the old launcher from git history.

### 5.4 Scope: the subset

Our compiler is the only producer, and its encoder has a closed set of 88 opcodes (§4.2). General wasm would add
`br_table`, `f32`, the full integer set, SIMD, reference types and more for no user, and its validation rules. The
decoder still validates within the subset (operand types and stack heights through the type stack), because the
translator needs the types anyway and a malformed module must be an error, not wrong code.

## 6. What it costs to build

| Part | Size (estimate) | Risk and its guard |
|---|---|---|
| Decoder and subset validation (`compiler/wasm_load.zt`) | 600 lines | malformed or new input: unit tests on modules built with `wasm_encode.zt`; the opcode-table test of §4.2 |
| Translator (`compiler/wasm_native.zt`): emitter, calls, tables, traps, module assembly, trace table | 2,400 lines | a miscompile: the golden jobs of §7 (every `tests/native` case through the engine), the wasm fixed point, the fuzzer's wasm leg |
| Homes (`compiler/wasm_homes.zt`): 100 lines in stage 1, linear scan and peepholes in stage 5 | 700 lines | the same tests, plus outputs identical before and after stage 5 |
| Host (`lib/wasm_host.zt`) and intrinsics (`lib/native.zt`, `codegen.zt`) | 400 lines | ABI drift between codegen and translator: every import is exercised by the golden jobs on both OSes |
| CLI (`compiler/zontan.zt`) | 100 lines | `tests/wasm_build` and new usage goldens |
| x86-64 | encodings only | an unknown word is already a translator compile error; the x86-64 golden's wasm leg |
| Compiler cost | about 4,200 lines on the 92,000 of `compiler/*.zt` (4.6%) | §7 bars binary size and self-build time |

## 7. Bars

| Bar | Value | Baseline |
|---|---|---|
| Correctness | every golden job that runs on wasm today passes through the engine on macOS (compiler as wasm, `ZONTAN=<seed-native>`); the translated seed builds `compiler/zontan.zt` to the same bytes as stage2 (wasm fixed point); every `tests/native`, `tests/ir` and bench golden case, built with `--target wasm` by the native compiler, gives its expected output through the engine on macOS, Linux arm64 and Linux x86-64 | Node: 324 cases |
| `verify.sh --mac` wasm golden | <= 90 s after stage 2 | 256-344 s |
| Self-build through the engine (seed translated beforehand) | stage 2: recorded; stage 5: <= Node with `--v8-pool-size=1` measured in the same session; stretch <= Node's default pool | 9.56-9.68 s; 7.75 s |
| Peak RSS of that self-build | <= 1 GB | Node 2.0 GB, native 391 MB |
| Translating the seed | <= 5.3 s (2x V8's one-thread TurboFan compile), peak <= 1.5 GB | 2.65 s |
| `zontan run` overhead for a golden-sized program (host compile + translation) | <= 0.15 s | Node startup + compile about 0.3 s |
| Compiler binary and native self-build time | each <= +8% over the branch point | linux-arm64 compiler 13.07 MB at 2bbafae; macOS self-build 5.1-5.3 s |
| Node | absent from the repository, verify and the dependency inventory | [goals](../goals.md) goal 2 table |

## 8. Stages

One session per stage, each merged on its own. Every stage keeps `verify.sh`, `verify.sh --mac` and the x86-64
golden green and changes no output of a native program.

| Stage | Content | Files | Bar | Model |
|---|---|---|---|---|
| 1. Translator core | Decoder and subset validation; the single-pass emitter with stage-1 homes; calls, `call_indirect`, multi-value, traps, globals, data, memory reservation and grow; the host for every import except `exec`, `spawn_test` and `wait_test`; the intrinsics and the codegen hook; `zontan run <file.wasm>`, `zontan build <file.wasm>` for macos-arm64 and linux-arm64; golden job kind `wasm_engine` (native compiler builds a case with `--target wasm`, runs it through the engine, same expected files) for `tests/native`, `tests/ir` and the benches, minus the names the wasm golden already skips. | compiler/wasm_load.zt, compiler/wasm_native.zt, compiler/wasm_homes.zt (new), lib/wasm_host.zt (new), lib/native.zt, compiler/codegen.zt, compiler/zontan.zt, tools/embed.zt, compiler/stdlib.zt, tests/golden.sh, arm64.zt / x64_decode.zt only for new encodings | the `wasm_engine` jobs green in `verify.sh` (Linux arm64) and `verify.sh --mac`; unit tests for decoding, validation errors and each opcode's edge cases (`rem_s`, `div_s` traps, shift counts, `trunc` traps, `load8_u`, overlapping `memory.copy`); overhead per program <= 0.15 s | large high |
| 2. Compiler as wasm | `exec` (native and wasm images), `spawn_test`/`wait_test`, the engine path (§10); `verify.sh --mac` switches its wasm golden from Node to `seed-native` and adds the wasm fixed point; self-build time and peak recorded | lib/wasm_host.zt, compiler/wasm_native.zt, `tools/verify.sh` | the 324 wasm golden cases green through the engine; wasm fixed point; wasm golden <= 90 s; seed translation <= 5.3 s and <= 1.5 GB | large high |
| 3. Linux and x86-64 coverage | `zt-x64-golden` gains the wasm leg (cases built for wasm on the Mac, translated with `--target linux-x86-64`, run in the amd64 container); Docker `verify.sh` runs the wasm fixed point; `tools/fuzz.sh` gains a wasm leg (native against the engine, seed 1 only) | `zt-x64-golden/run.sh`, `tools/verify.sh`, tools/fuzz.sh, x64_translate.zt / x64_decode.zt for any missing form | all green; fuzz 200 cases with the wasm leg clean | large high |
| 4. Node removed | delete `lib/host.mjs`, `wasm_host()` in the embed, the `.mjs` write in `build --target wasm`, `bootstrap/zontan.wasm` and `.mjs`, the Node branches of `bin/zontan` and `bootstrap.sh` (unsupported host -> error), the `tools/third_party_files.txt` entry; `bootstrap.sh` keeps building `seed.wasm` but no longer compares a committed one; docs: [wasm](../wasm.md) (host = engine), `lib/doc/tooling.md`, bootstrap/README.md, [goals](../goals.md) goal 2 (Node row, the boundary sentence), [capabilities](../capabilities.md) wasm rows; `zt-cpuprof` retired in the scripts index, `NODE_OPTIONS` dropped from `zt-x64-golden/run.sh` | the files named | verify green on all three; `grep -rn node` finds no runtime use | mid medium |
| 5. Optimized homes | Linear scan over locals' live intervals; comparisons fused into branches and `select`s through the `extend`/`set`/`get`/`wrap` chain; address folding; results written straight into the next `local.set`'s home; dead constant stores skipped | compiler/wasm_homes.zt, compiler/wasm_native.zt | self-build <= Node `--v8-pool-size=1` in the same session, outputs identical; seed translation <= 5.3 s; every stage-1 bar still met | large high |
| 6. Numbers | final self-build (engine, Node from git history, native), golden times on both OSes, binary size and self-build cost against the branch point; [goals](../goals.md) and [direction](../direction.md) updated | docs/goals.md, docs/direction.md, this note | none (measurement) | mid low |

Order and overlap. Stages 1-3 run in order. After stage 3, stages 4 and 5 can run at the same time: stage 4 touches
scripts, bootstrap, docs and the `.mjs` lines of `compiler/zontan.zt` and the embed; stage 5 only the translator's
own modules. Stage 6 comes last. None of the stages touches the parts of `codegen.zt`, `rt.zt` or
`x64_translate.zt` that D1 and the goal-4 gaps change, beyond the intrinsic lowering of stage 1 and any new
encoding; a session that needs more coordinates through a note in this file.

## 9. Stage 1 as built (2026-11-25)

Commits ee20cfe (decoder), 1e81dba (translator, homes, host, CLI, golden), 8721a80, d3abe8c on branch `wasm-engine`.

What exists:

- `compiler/wasm_load.zt` (977 lines): decoder and subset validation with a type stack and the polymorphic rule
  after `br`/`return`/`unreachable`; errors read `wasm: <what> in <func> at offset <n>`; the name section is read
  first so errors and traps name functions.
- `compiler/wasm_homes.zt` (209 lines): stage-1 homes. Loop-weighted use counts (x8 per loop level, 4 levels) rank
  locals into `x19-x26` and `d8-d15`; the rest get a frame slot, or stay in the caller's frame for params >= 8. A
  local with one `local.set`/`local.tee` right after a matching constant, whose reads all lie in the same segment,
  becomes a constant; a non-param local with no set is the constant 0. Zero-init is skipped when every read follows
  the first set in its segment. A `local.tee` counts as a read at the next instruction (a tee-only local was folded
  to 0 before: the keyed-sort miscompile).
- `compiler/wasm_native.zt` (1,845 lines): single pass over a lazy value stack (constants, locals, registers,
  pending flags, spill slots at `spill_base + 8p`); block entry spills everything; block results in `x9`/`d16`;
  Zontan's call convention (arguments and results >= 8 at `[SP + 8i]`); `call_indirect` through a data table with
  code relocations; per-function trap stubs (`wasm trap: <kind> in <func>`, then SIGABRT, then `exit_group(134)`);
  instantiate (8 GB + 64 KB reservation, globals below the base), invoke, copy in/out, trace with a sorted
  return-site table; functions over 32 KB of wasm use long conditional branches.
- `lib/wasm_host.zt` (168 lines) with the 23 imports; `exec` of a wasm image, `spawn_test` and `wait_test` print
  `wasm engine: ... comes in stage 2` and exit 70; `getdents` rewrites macOS records into Linux `dirent64`.
- `compiler/codegen.zt` `build_engine` and the `wasm_*` intrinsics; `compiler/zontan.zt` sends a `.wasm` path in
  `run` and `build` to the engine; `--target linux-x86-64` is refused until stage 3, `--target wasm` and policy
  flags are refused.
- Golden job `wasm_engine` on macos-arm64 and linux-arm64: the 3 benches, `tests/ir`, `tests/native` minus
  `stream_*`, `bytes_*`, `file_*`, `crypto*`, `linux_*`, and seven modules generated by
  `compiler/wasm_engine_cases.zt` (`values`: 37 checks covering `rem_s` INT_MIN % -1, `div_s`, shift and rotate
  counts mod 64, `trunc`, `load8_u`, overlapping `memory.copy` both ways, 10 params, 10 results, tee-only locals, the
  keyed-sort patterns; one module per trap kind). On Linux busybox `sh` adds `Aborted (core dumped)` to a trapping
  command's stderr; the job drops that line.

Numbers (macOS arm64, M-series, quiet machine):

| Bar | Result |
|---|---|
| Golden | `verify.sh --mac` native 668 / noopt 668 / wasm 328, Docker `verify.sh` 669 / 669, x86-64 golden 688: all green (234 engine jobs per OS) |
| `zontan run` overhead | 0.05-0.06 s for `hello.wasm` and for `abort_add_imm` (11 KB module): met (<= 0.15 s) |
| Translating the seed (14.5 MB, 4,913 functions) | 1.19 s, peak 542 MB (stage-2 bar 5.3 s / 1.5 GB already met); was 48.5 s until d3abe8c: `r.bytes.slice(...)` on a `mut` struct's list field copied the whole module per call, a compiler cost worth a look on its own |
| Largest translated frame of the seed | 29,568 bytes (`builtin_code`); 10,000 such frames fit the 1 GB stack; the depth goldens (`depth_*`, `abort_*_overflow`) pass through the engine |
| Compiler size (linux-arm64) | 13,607,464 bytes vs 13,073,120 at main: +4.1%, met (<= +8%) |
| Native self-build (macOS) | 5.43 s vs 5.42 s for main's seed in the same session: met |

Open for stage 2: the translated seed prints its usage without arguments, but `check sb.zt` dies with
EXC_BAD_ACCESS in `wasm.drop` (called from `new_loader`): a list element read as `0xffffffffff` is used as an
address (`x20`, address `base + 0xffffffff`). Node runs the same seed fine, so this is a translator or host bug that
the golden cases do not reach.

## 10. Stage 2 as built (2026-11-25)

Commits 701877d (translator fix), 6279fe3 (host) on branch `wasm-engine`; `tools/verify.sh`
switched outside the repository.

The open crash of §9. A function with more than 8 results writes result `i >= 8` to the caller's outgoing area
`[fp + 16 + 8(i - 8)]`, the same slots where the callee's params `>= 8` live (`HomeParam`). `emit_return` wrote
result 8 over param 8 and then read param 8 back for result 10: the seed's `expect_line_end` returned Parser field 5
as field 7 (`qualified_variants`), which was later dropped as a list, hence `wasm.drop` on `0xffffffffff`.
`result_values` now copies every such param into its value-stack slot before the first stack result is stored.
Case `values` gained `rotate_stack_params` (11 params, 11 results rotated by 9, one `f64`; exits 38-48 on a wrong
slot; it failed with 48 before the fix).

What exists beyond §9:

- `exec` of a wasm image (`lib/wasm_host.zt`): a private directory `$TMPDIR/zontan-wasm-<random>` (mode 0700, 8
  attempts), the image written as `prog.wasm`, `<engine> build prog.wasm -o prog` through `std.process.run`, the
  result read back, both files and the directory removed, then `sys_exec` of the bytes as for a native image. Any
  failure prints `wasm engine: <what>` and returns `-EIO`. `sys_mkdir`, `sys_unlink` and `sys_rmdir` need
  NUL-terminated paths (`c_path`).
- Deviation from §4.5: there is no `wasm_engine_path()` intrinsic. Compiler code cannot import `std.native`, and
  `std.env.args()` drops `argv[0]`, so the translating compiler cannot embed its own path. The host resolves the
  engine at run time: `$ZONTAN_ENGINE`, else `zontan` on `PATH`. `bin/zontan` exports `ZONTAN_ENGINE` (its own
  native build) unless already set; verify sets it to `stage2`.
- `wasm_spawn_test(index)`: a translator routine modelled on `rt_emit_spawn_test`: `pipe2`, `clone(SIGCHLD)` (a fork), the child
  `dup3`s the write end onto fd 100 and stderr onto stdout, unmaps the parent's reservation, instantiates afresh,
  invokes `run_test(index)` and exits 0; the parent closes the write end and returns the read end.
  `wasm_wait_test()` is `rt_emit_wait_test`.
- `verify.sh --mac` sets `ENGINE=1` when the repository has `compiler/wasm_native.zt` (main keeps the Node path):
  `stage2 build seed.wasm -o seed-native`, the wasm fixed point (`seed-native build compiler/zontan.zt --target
  wasm` equals `seed.wasm`), then the wasm golden with `ZONTAN=seed-native`, `ZONTAN_ENGINE=stage2`.

Numbers (macOS arm64, load 3.5-4 of 12 cores from other sessions, best of two in one session):

| Bar | Result |
|---|---|
| Golden | `verify.sh --mac`: native 668 / noopt 668 / wasm 328 through the engine, fixed point `seed-native == stage2`; Docker `verify.sh` 669 / 669 and fuzz 5 x 200 clean; x86-64 golden 688: all green |
| `verify.sh --mac` wasm golden | 16 s (bar 90 s; Node 256-344 s); the fixed point adds 10 s |
| Translating the seed | 1.19 s, peak 518 MB (bar 5.3 s / 1.5 GB: met) |
| Self-build through the engine (`seed-native build compiler/zontan.zt --target linux-arm64`) | 11.56 s, peak 619 MB; Node `--v8-pool-size=1` 9.66 s, peak 1.99 GB; native 5.44 s, peak 404 MB; all three outputs byte-identical. Engine = 1.20x Node time (stage-5 bar), 0.31x Node peak (bar 1 GB: met) |
| `zontan run` overhead (`abort_add_imm`, 11 KB module) | 0.07-0.08 s (bar 0.15 s: met; 0.05-0.06 s in stage 1, the host now links `std.process`) |
| Compiler size (linux-arm64) | 13,614,424 bytes: +4.1% over 13,073,120 (bar +8%) |

Open for stage 3: `zontan build x.wasm --target linux-x86-64` is still refused; Docker `verify.sh` runs no wasm leg
yet (neither the fixed point nor the golden); the fuzzer has no engine leg.

## 11. Stage 3 as built (2026-11-25)

Commits 036f997 (x86-64 translation of modules), 595bdac + fe2c570 (fuzz) on branch `wasm-engine`;
`zt-x64-golden/{run,build_one}.sh` and `tools/verify.sh` changed outside
the repository.

The decoder gap. The stage-1 note said the arm64 encodings of 1510ac4 were already decoded by `x64_decode.zt`;
none were. They now decode to: `mov_w` and `lsl_w_imm(0)` -> `Widen{signed: false}`, `sxtw` ->
`Widen{signed: true}`, `cmp_w`/`cmp_w_imm` -> `CompareWord` (flag kind SUB), `lslv_w` -> `ShiftWordReg` (`shlx`,
no flags), `rorv` -> `RotateReg` (`shlx` by `-n`, `shrx` by `n`, `or`: no CL), `lsl_w_imm(n > 0)` ->
`ShiftWordImm`, `ldur`/`stur` -> 8-byte load and store, `frintz` -> `roundsd` with `ROUND_ZERO`. `x64.zt` gained
`mov32`, `movsxd`, `alu_imm32` and `shift_reg32` (VEX takes a W bit), each tested against clang's x86-64 assembler.
`build_engine` writes `write_x64_executable`, and `zontan build x.wasm --target linux-x86-64` is accepted.

What exists beyond §10:

- x86-64 golden: kinds `wasm` (benches, `tests/ir`), `wasm_native` (`tests/native` minus the `wasm_engine` skip
  list) and `wasm_case` (the seven generated modules), mode `engine`, only when the repository has
  `compiler/wasm_native.zt`. Cases are built `--target wasm` on the Mac, translated for linux-x86-64 and run in the
  amd64 container; busybox's `Aborted` line is dropped. Docker cannot mount `/private/tmp`, so the work directory
  lives under `$HOME`.
- Docker `verify.sh` gets `WASM=1 ENGINE=1` when the repository has `compiler/wasm_native.zt` and the run is not
  quick: the `ENGINE=1` block translates `seed.wasm` for linux-arm64, checks the wasm fixed point and runs the wasm
  golden through the engine, as `--mac` does.
- Fuzz. Every default case uses Bytes (28 of 30 in a smoke run) or `std.task`, which the wasm backend does not
  build, so a plain wasm leg compared nothing. `tools/fuzz.zt` takes a fourth argument `wasm`: no Bytes in the type
  pools or callees, the Bytes-only branches of `int_expr`, `bool_expr` and `str_expr` mapped to a neighbour, no
  task round trip, `uses io` only, no `std.task`/`std.crypto` imports. Default generation is byte-identical to
  before (seeds 1 and 4, 60 cases each). `tools/fuzz.sh` probes the engine first (`ZONTAN_FUZZ_WASM=0|1`
  overrides); when it runs wasm, seed 1 generates in wasm mode and each case is also built `--target wasm` and run
  through the engine; seeds 2-5 keep full Bytes coverage. A case the wasm backend refuses counts as wasm-unsupported;
  any other wasm build failure is a mismatch.

Numbers (macOS arm64; another session's verify ran at the same time, load 16-21):

| Bar | Result |
|---|---|
| Docker `verify.sh` | native 669 / noopt 669; wasm seed translated in 1 s; fixed point `seed-native == stage2` (11 s); wasm golden 328 through the engine (40 s); fuzz 5 x 200 clean, seed 1 with 200 compared on the engine (0 unsupported) |
| `verify.sh --mac` | native 668 / noopt 668; fixed point (10 s); wasm golden 328 (17 s) |
| x86-64 golden | 922 pass, 0 fail: 688 native + 234 engine jobs |
| `tools/fuzz.sh 1 200` on the Mac | 200 compared, 47 aborted, 0 mismatched; engine 200 compared, 0 unsupported; 2 min 7 s |
| Compiler size (linux-arm64) | 13,617,856 bytes: +4.2% over 13,073,120 (bar +8%) |

Open for stage 4: Node is still the wasm host on main's verify path and in `bin/zontan`, `bootstrap.sh` and the
committed `bootstrap/zontan.{wasm,mjs}`. Stage 5 starts from the stage-2 self-build numbers (engine 1.20x Node).

## 12. Stage 4 as built (2026-11-25)

Node is gone from the repository and from the verify scripts.

- Deleted: `lib/host.mjs`, `bootstrap/zontan.mjs`, `bootstrap/zontan.wasm` (14.5 MB less per seed refresh), `wasm_host()` in
  `tools/embed.zt` and `compiler/stdlib.zt`, the `.mjs` write and the now unused `with_extension` in `compiler/zontan.zt`.
  `build --target wasm` writes only `<out>.wasm`; `zontan run <out>.wasm` runs it.
- `bin/zontan` builds the native compiler on the three supported hosts; any other host prints an error and exits 1.
  `bootstrap.sh` does the same and no longer compares `seed.wasm` with a committed copy (it still builds it for verify).
- Docs: `docs/wasm.md`, `lib/doc/tooling.md`, `bootstrap/README.md`, `docs/goals.md` (policy sentence, Node row),
  `docs/capabilities.md`; `tools/third_party_files.txt` lost the two seed entries. Historical mentions in findings,
  optimizations, direction stay.
- Outside the repo: `verify.sh` has only the engine path for wasm (golden wasm through `seed-native` +
  `ZONTAN_ENGINE=stage2`; a missing `seed.wasm` fails); `NODE_OPTIONS` dropped from `zt-x64-golden`; `zt-cpuprof` retired.
- Results: Docker verify 670 native / 670 no-opt / 328 wasm golden, wasm fixed point, fuzz 5 x 200 clean (seed 1 engine leg
  200 compared); `--mac` 669 / 669 / 328 + fixed point; x86-64 golden 924 pass. Seeds refreshed in their own commit.

## 13. Stage 5 as built (2026-11-25)

Levers, each measured A/B interleaved with identical outputs (engine self-build of `compiler/zontan.zt`, linux-arm64):

| Commit | Lever | Result |
|---|---|---|
| 46a3b73 | linear scan over loop-extended live intervals | 12.05 -> 9.95 s (vs d7fb36c) |
| 714ab08 | results go into the next `local.set`'s home | 9.95 -> 9.61 s |
| e808713 | single-use pass-through locals | 9.61 -> 9.31 s |
| 2cefbdc | `move_bytes` 32-byte q-register loop (TEMP_D = v31), `fill_bytes` 16-byte `stp` loop | 9.68 -> 9.49 s |
| f56a8ac | wrapped addresses fold into `add x16, x27, wN, uxtw` | loads 9.13 -> 8.94 s, stores 8.78 -> 8.61 s |
| ebf771c | callee-saved saves and restores as `stp`/`ldp` pairs while offset <= 504 | 9.32 -> 9.12 s |

Rules of the fusions:

- `wide_addr`: a 32-bit wrap feeding the next load folds into the load's address add. `wide_store`: the address of the next
  store, found by a 12-instruction straight-line forward scan (`addresses_next_store`), is recorded as a stack position.
  The scan stops at an op that takes the wrapped value itself (`local.tee`, `i64.extend_i32_u`, a load): the unwrapped
  register would reach it: a tee stored 64 bits into an i32 local that a later load added in full (exit 71),
  `i64.extend_i32_u` passed them on (exit 72), a load added them in full (exit 73).
  The new `add_uxtw` encoder (0x8B204000) has an x86-64 form `AddWord` (mov32 + add, clobbers flags). The seed has 589,420
  folded address adds and 36,167 unfolded (i32 arithmetic addresses, already 32-bit).
- Through locals: a result is computed straight into the home of the `local.set` that consumes it; a local with a single
  use passes through without a home.
- Linear scan pools: callee-saved x19-x26 / d8-d15, caller-saved x8, x13-x15 / d24-d30, scratch x9-x12 / d16-d23.

Not done: comparisons fused beyond flag pass-through, dead constant stores (not measured as worth it), leaf parameters kept
in place.

Tests: `wasm_engine_cases.zt` `values` has 11 new functions (exits 50-70); mutations caught: no uxtw, copy high half, fill
pair, no `materialize_reads_of`. Three more (exits 71-73) came with the scan's stop at the wrapped value.

Numbers (macOS arm64, load 5.8-6.6 from other sessions, best of 3 in one session):

| Bar | Result |
|---|---|
| Golden | `verify.sh --mac` native 669 / noopt 669 / wasm 328 + fixed point; Docker 670 / 670 / 328 + fixed point, fuzz 5 x 200 clean; x86-64 golden 924 pass |
| Self-build through the engine | 9.09 s, peak 618 MB, output identical; Node `--v8-pool-size=1` 10.39-10.73 s same session: 0.86x Node (bar met); stretch 7.75 s (Node default pool) not met |
| Translating the seed | 1.24 s, peak 522 MB (bar 5.3 s / 1.5 GB: met) |
| Native self-build | 5.49 s, peak 352 MB (main 5.44 s) |
| `zontan run` overhead (`abort_add_imm`) | 0.08 s (bar 0.15 s: met) |
| Compiler size (linux-arm64) | 13,681,080 bytes: +4.65% over 13,073,120 (bar +8%: met) |
| Largest frame of the seed | 3,712 bytes in `builtin_code` (stage 1: 29,568) |

Remaining profile: memory latency in the runtime (`wasm.drop` 3%, `DupItems` 5%, Free/Alloc, rc loads after cache misses),
`move_bytes` 3.8% (mostly call/ret skid); no large redundant shape left.

Re-run on main after the merge (2026-11-25, macOS arm64, load about 6, best of 3 in one session): engine self-build 9.30 s, peak 619 MB, output identical to the native build; translating the seed 1.21 s, peak 525 MB; compiler size 13,689,096 bytes (+4.7% over 13,073,120, bar +8% met). The 0.2 s difference from the table above is within load noise; Node was not re-measured in this run.

## Sources read and not opened

Read: the WebAssembly binary format as the engine's input, and the repository's own `runtime.zt` and `host.mjs`. V8 appears as a measured comparison only. No record of any engine's or runtime's source opened; none is ported.
