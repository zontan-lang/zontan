# WebAssembly backend

`zontan build <file.zt> --target wasm -o out.wasm` writes `out.wasm` only. The host is the
Zontan engine: `zontan run out.wasm [args...]` translates the module for the machine and runs it
([wasm-engine](notes/wasm-engine.md)). The module is emitted by our own encoder: no LLVM, no wasm toolchain, same rule
as the arm64 backend. Purpose: a web UI target and a portable image; the engine is the test host. The web target
(`--target web`, `std.web`, the browser host) is designed in [web](notes/web.md).

## Decisions

1. **IR level.** The wasm backend takes the same pass pipeline as arm64 up to and including `insert_rc`
   (`prepare`), so dup/drop, maps, closure builtins, legalized composites, scalarized aggregates
   and the loop passes are shared. It skips the arm64-only steps: SLP (`pair_float_operations`, no `Float2` on
   wasm yet), block layout, register allocation, uniqueness facts, bounds facts and keyed sorts. The engine's JIT
   does register allocation; uniqueness and bounds are checked at run time.
2. **Control flow.** The SSA CFG is turned into structured `block`/`loop`/`if` with Ramsey's "Beyond Relooper"
   algorithm (dominator tree + reverse postorder; loop headers get `loop`, merge nodes get an enclosing `block`).
   It needs a reducible CFG; zontan lowers structured source, so every CFG is reducible. An irreducible CFG is
   reported as unsupported. Block parameters are wasm locals; an edge pushes its arguments and pops them into the
   target's parameters, which is a parallel copy for free.
3. **Values.** Every IR value is a wasm local: `Float` is `f64`, everything else is `i64` (Int, Bool, Unit and
   heap pointers). Pointers are byte addresses in one linear memory (wasm32), wrapped to `i32` at each access.
4. **Memory.** Same object layouts as arm64 (header word = size class << 56 | rc, len/tag at +8, data at +16;
   closures: code at +8, drop at +16, captures at +24), so `runtime.zt` compiles unchanged. Static strings and
   tables live in a data segment; the heap is the same size-class free lists plus a bump pointer that grows memory
   with `memory.grow`. Address 0 stays unused so a zero word is still "taken/empty".
5. **Runtime routines.** The asm routines of `rt.zt` (alloc, free, concat, push, range, map, read_line, print,
   abort, ...) are rewritten as wasm functions in `compiler/wasm_rt.zt`; everything written in `runtime.zt` is reused.
   Routines that call closures (`map`) are specialised per closure signature because `call_indirect` is typed.
6. **Host interface.** `env.write(fd, ptr, len)`, `env.read(ptr, cap) -> n`, `env.exit(code)`, `env.trace`, plus
   the syscall-shaped imports behind `std.native`'s `arg_count`/`arg_text` (`arg_count`, `arg_len`, `arg_copy`) and
   `sys_open`/`sys_read`/`sys_write`/`sys_close` (`open`, `read_fd`, `write_fd`, `close`, each returning `-errno` on
   failure), so `std.fs` and `std.env` reuse the same `runtime.zt` code as arm64. Program arguments are the
   engine's command line. Output is buffered in wasm exactly like arm64.
7. **Traces.** Wasm cannot walk its stack, so a tracked call stores its site id in a shadow trace array at the
   current depth before `depth += 1`. Abort renders the same trace as arm64's return-address walk.
8. **Integer overflow.** Add/sub use the sign-bit formulas; multiply takes a fast path when both operands fit in
   32 bits and checks by division otherwise.

## Tests

Verify's wasm golden job builds the compiler with `--target wasm`, translates it with the engine, requires the wasm
fixed point (that compiler rebuilds itself for wasm byte for byte) and runs `tests/golden.sh` with it, so every
golden program is built for wasm and its stdout, stderr and exit code are compared with the expected files
([wasm-engine](notes/wasm-engine.md)).
