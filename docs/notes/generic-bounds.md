# Generic bounds: a requirement follows the type parameter to the call

Status: APPROVED by the user 2026-12-05 (the seven items of §8); stage B1 is built (§11), B2 waits for `v0.3.0`. Branch
`language-notes` (from main 882846b6); the probes ran with the compiler of 882846b6 on macOS arm64, one of them also
on the Linux x86-64 host. [direction](../direction.md) §9 asks for this note as the last part of item 1 of the 0.3
amendment: a design, no implementation. §6 reports a hole the probes found: a program that passes `zontan check`
and ends in SIGSEGV.

The question: a type parameter has no bound. `a < b` on a `T` is refused, `Map[K, V]` with a parameter `K` is
refused, and so a generic container cannot be written outside the prelude. What should a bound look like?

## Decisions at a glance

| Question | Decision |
|---|---|
| Syntax | None. No bound is written |
| Rule | An operation that only some types have may be used on a value of a type parameter. The requirement becomes a fact of the function, and every call is checked with the type it passes, through any chain of generic calls |
| Which requirements | The ones the checker already has. First the three "every type except" kinds (compare and print, send to a task, hold in a `Shared`), which are a bug today (§6). Then order (`<`, `sort`, `min`, `max`) and map key |
| Generic types | A struct or enum may use its own parameter as a map key: `struct Set[T] { items: Map[T, Bool] }`. `Set[Float]` is then E0228 where it is written |
| Arithmetic on a parameter (`+`, `sum`) | Stays E0224: no use has been seen, and one compiler fact is decided before instances exist (§3) |
| An overloaded prelude function on a parameter (`x.len()`) | Stays E0240. This note adds no duck typing over names |
| Bounds a user defines (traits, interfaces, type classes) | Rejected: a function passed as an argument does it today (`sort_by(xs, less)`) |
| Declared bounds from a closed list (`[T: Ordered]`) | Not now. It stays additive, with a trigger (§5) |
| Finding | Three checker rules stop at a type parameter. One bypass crashes. Its fix is stage B1, recommended now as a change of its own |

## 1. What has to be explained

- **The limit.** The fourth review (2026-11-30) named "generics without bounds" as one of four limits for libraries.
  The toml pilot met it as T4 ([pilot-library](pilot-library.md) §13):
  `struct Ordered[K, V] { keys: List[K], values: Map[K, V] }` is E0228, so the library fixed its keys to `Str`.
- **No writer of a program has asked for a bound.** In the 539 recorded Zontan agent episodes the diagnostics E0224
  and E0228 appear 0 times (the most frequent are E0200 272, E0203 104, E0205 94). Their 549 distinct program texts
  hold 23 generic functions in 21 programs, and every one is a function that never returns
  (`fn die[T](message: Str, code: Int) -> T uses io, env`). None takes a value of `T`.
- **Nor has the repository, outside two modules.** Of its 210 generic functions, 122 are in `lib/std/web.zt` and 50
  in the prelude. The rest carry a result type (`fn problem[T](...) -> Result[T, Str]`) or are `std.task`. The toml
  library has one generic type and two functions, the postgres library one function (`transaction[T]`).
- **So the need is a library author's**: a container keyed or ordered by its parameter (a set, a counter, an ordered
  map, a priority queue, `group_by`). Nobody else has met the limit.

## 2. What the checker does today

Probes on 882846b6. "Direct" is the same operation written without a generic function.

| On a value of `T` | `zontan check` | Then |
|---|---|---|
| `a < b`, `xs.sort()`, `max(a, b)` | E0224, `found 'T'` | |
| `Map[K, V]` in a struct or a signature, `empty_map()` keyed by `T` | E0228, `the type parameter 'K' could be anything` | |
| `xs.sum()`, `x + x` | E0224 | |
| `a == b`, `"${x}"`, `xs.contains(x)` | ok | Called with a function: `zontan build` exits 2 with `native backend does not support '==' on fn(Int) -> Int (in 'same[fn(Int) -> Int]') yet`. No code, no position, no SPEC section |
| the same, called with a `Regex` | ok | Builds and runs: `true`, and the text is the compiled program (`Regex { pattern: "a+", code: [5, 0, 0, 1, 97, ...`). Direct: E0247 twice |
| `wait(spawn(work))` with `work: fn() -> T`, called with a function that returns a `File` | ok | **SIGSEGV, exit 139**: macOS arm64 optimized and `--no-opt`, three runs of three, and Linux x86-64. Direct: E0224 |
| `share(x)`, called with a `File` | ok | Builds and runs. Direct: E0224 |

How it comes about. `compiler/types.zt` has eight constraint kinds: any, numeric, ordered, key, addable, comparable,
sendable, plain. A builtin function gets the kind of each type parameter from the parameter's letter (`N`, `O`, `K`,
`S`; the step functions of `std.task` get plain), and a call checks it against the type argument. A user function's
parameters all get "any". When an operation inside a generic body puts a kind on a `T`:

- numeric, ordered, key and addable ask "is it one of these types", and `T` is none of them: refused;
- comparable, sendable and plain ask "does it hold a function or a handle", and `T` holds none: accepted, and
  nothing asks again when a call puts a real type in.

Bounds exist in the compiler, then. What is missing is carrying one through a user function.

## 3. The rule

1. A type parameter stands for any type.
2. When a requirement lands on a type that still mentions a parameter of the enclosing function after inference, it
   is neither refused nor accepted there. It becomes a **requirement of the function**: the kind, the type as written
   with the parameter in it, the operation and its position.
3. A call of a generic function substitutes its type arguments into each requirement of the callee. A result with no
   parameter in it is checked at the call, by the same test the direct form gets. A result that mentions a parameter
   of the caller becomes a requirement of the caller. Recursion is a fixed point: the sets only grow, and they are
   finite.
4. Naming a generic function as a value (`xs.map(show)`) is a call for this purpose.
5. A struct or enum may use its own parameter as the key of a `Map` field. The parameter then needs a key type
   wherever the type is written or inferred, and a function that writes `Set[T]` with its own `T` inherits the
   requirement.
6. Modules do not matter: the requirement of a `pub` function travels with its signature to the importer.

The kinds, in the order they are built:

| Kind | Operations | Accepts | Stage |
|---|---|---|---|
| comparable | `==`, `!=`, interpolation, `to_str`, `contains`; with the `File`, `Conn` and `Regex` checks that ride on it | every type without a function or one of those three in it | B1 |
| sendable | the result of `spawn` | no function, file, connection, listener, child, UDP socket or shared state | B1 |
| plain | `share` and what a step captures | sendable, and no stream or task | B1 |
| ordered | `<` `<=` `>` `>=`, `sort`, `min`, `max` | `Int`, `Float`, `Str`, `Bytes` | B2 |
| key | `Map[K, _]` and the map functions | `Int`, `Str`, `Bytes` | B2 |
| numeric, addable | `-` `*` `/`, `sum`, `+` | | not built: E0224 stays |

Why arithmetic stays out. No library or program has needed it; a literal has a type of its own, so `x * 2` makes `T`
an `Int` anyway; and the checker records which `sum` calls are over `Float` from the body's types, before any
instance exists (`float_sums` in `compiler/body.zt`), so a `sum` over `T` would need that fact per instance. It can
be added by the same mechanism when a use appears.

**The diagnostic** is at the call, keeps today's code, and names the operation and where it is:

```
main.zt:12:17: error[E0224]: `smaller` uses `<` on `T` (order.zt:6:10), which works on Int, Float, Str and Bytes, found `Point` (§4)
main.zt:23:16: error[E0224]: `in_task` passes `T` to `spawn` (run.zt:8:10), which works on types without functions, files, ... found `File` (§4)
```

Through a chain it names the function called at that line and the innermost operation, not every step between.

**What the rule buys** (direction §6.4, "What a rule must buy"). The writer learns nothing new: the natural body
compiles, and a wrong call is refused where it is written. The machine gets back three guarantees it has for direct
code and loses through a parameter today.

## 4. What breaks, loudly

Stage B1 turns into a diagnostic every program that passes a function, a handle or a `Regex` through a generic
function that compares, prints, spawns or shares it. Of those, the function cases do not build today, the `Regex`
case prints a compiler-internal value, the `spawn` case crashes and the `share` case runs. Hits among the recorded
agent programs: 0, since no generic function there takes a value of its parameter. Hits in the repository: counted
at B1, over its Zontan files, as was done for E0251 and E0252.

Stage B2 only makes more programs compile.

## 5. Alternatives

| Alternative | Why not |
|---|---|
| A. Declared bounds from a closed list: `fn smaller[T: Ordered]`, `struct Set[T: Key]` (Go's `comparable` and `cmp.Ordered`) | Syntax and at least five names in a SPEC every writer reads, for 0 measured uses by writers. `==`, text, `spawn` and `share` on a `T` compile today, so declaring those kinds breaks every such function, or leaves two mechanisms: declared for order, carried for equality. And B1 has to carry requirements to the call whatever is decided here; once that exists, a written bound adds a note for the reader of a signature and no guarantee for the machine or the runner |
| B. Bounds a user defines: traits, interfaces, type classes | A second way to dispatch beside "method syntax is sugar for a function", with rules for who may implement what. Operators cannot be overloaded (SPEC §5), so a user type could not join "ordered" anyway. What it gives is written today by passing a function |
| C. Meaning by the parameter's name, as the prelude does inside the compiler (`K` is a key) and as Elm's `comparable` does | A name with a silent meaning. Every existing `[K, V]` would change |
| D. Close the hole by refusing: `==`, text, `spawn` and `share` on a `T` become E0224 where they stand | The smallest change and sound. It breaks every generic function that compares or prints its parameter, and those are correct for almost every type. T4 stays |
| E. Carry the requirement to the call (C++ templates, Zig) | Chosen |

The costs of E, stated:

- The signature does not show the requirement. An importer learns it from the library's documentation or from the
  diagnostic.
- A change inside a body can narrow the types a function accepts. The break is loud, at the call, and libraries are
  copied into a program on purpose ([subdir-import](subdir-import.md)), so it arrives when the copy is refreshed.
- The error is far from the operation. The message carries both positions.

**Declared bounds stay additive.** `[T: Ordered]` is syntax no program has, and it can be added later as a check
that the body asks no more than the bound says. Trigger: a library author outside the project asks for it, or an
eval shows importers calling a generic library function with a type it cannot take and losing check rounds on it.

## 6. Finding: three rules stop at a type parameter

`compiler/types.zt`, `allows`: for comparable, sendable and plain the answer for a type parameter is yes, and no
call asks again (§2). On main 882846b6; the released 0.2.0 binaries were not probed. The crash:

```
fn in_task[T](work: fn() -> T) -> Result[T, Str] uses task {
    wait(spawn(work))
}

fn open_there() -> File uses fs {
    match create("/tmp/probe.txt") {
        Ok(file) => file,
        Err(_) => unreachable("create"),
    }
}

fn main() -> Result[Unit, Str] uses io, task, fs {
    let file = in_task(open_there)?
    print("back in main")
    Ok(())
}
```

`zontan check`: ok. Run: exit 139 before the line is printed. `wait(spawn(open_there))` written directly is E0224.
The rule on `spawn` exists because the runtime cannot move a file between task heaps; the generic function walks
around it. Golden, the fuzzer and the agent runs did not find it.

Not established: where the runtime faults; whether `share` of a `File` through a parameter, which ran in the probe,
is unsound under load; the wasm target.

The fix is stage B1. A smaller stopgap exists (alternative D for sendable and plain only: refuse `spawn` and `share`
of a type with a parameter in it), and it breaks correct generic helpers such as `in_task` called with an `Int`. It
is the fallback if B1 turns out larger than estimated.

## 7. SPEC text

In §4, after "Type arguments are always inferred", three lines:

> A type parameter stands for any type. An operation that only some types have (`==`, `"${x}"`, `<`, `sort`, a `Map`
> key, `spawn`) may be used on a value of a type parameter: each call is then checked with the type it passes, and
> the diagnostic at the call names the operation. A struct may use its own parameter as a map key
> (`struct Set[T] { items: Map[T, Bool] }`).

## 8. For approval

1. **No bound syntax.** A requirement follows the type parameter to the call (§3).
2. **The kinds**: comparable, sendable and plain first; then ordered and key. Numeric and addable stay E0224 on a
   parameter until a use appears.
3. **A struct or enum may use its own parameter as a map key.**
4. **Rejected**: bounds a user defines (B), meaning by parameter name (C). **Not now, with a trigger**: declared
   bounds from a closed list (A).
5. **The loud breaks of §4** are accepted: each is a program that crashes, fails to build without a diagnostic, or
   walks around a rule the direct form enforces.
6. **The finding of §6 is fixed as its own change: stage B1, recommended now**, before `v0.3.0`. Release 0.3 is the
   trusted base, and a checked program that ends in SIGSEGV is the opposite claim. The list of 0.3 is locked, so
   ordering B1 is the user's explicit exception, as the select fix of the x86-64 note was.
7. **Stage B2 is not part of 0.3.** Proposed after `v0.3.0`, beside stage P1 of [private-fields](private-fields.md):
   both are language items for libraries.

Expensive to reverse: item 1 only in one direction. Adding declared bounds later breaks nothing; removing the carried
requirement later would break every generic function that orders or keys by its parameter. Items 2 and 3 only add
programs.

Decision (2026-12-05): the seven items are approved, and stage B1 of item 6 is ordered now.

## 9. Stages

| Stage | Content | Bars | Model |
|---|---|---|---|
| B1 | Requirements of a function, collected per body and carried over calls to a fixed point, for comparable, sendable and plain and the `File`, `Conn` and `Regex` checks; the diagnostics of §3 | each probe of §2's last four rows is a `tests/errors` case reported by `zontan check` at the call; the generic helper called with plain data still builds to the same bytes; hits over the repository and the recorded agent programs counted and listed; golden and the fuzzer green on the three targets; self-build at most 1.01x | large high |
| B2 | Ordered and key follow the parameter; a type parameter as the key of a `Map` field; SPEC §4 and `zontan doc` | a `tests/native` case per kind and accepted type, optimized and `--no-opt`, on the three native targets and wasm; `Ordered[K, V]` of T4 compiles and a generic `Set[T]` with `Int`, `Str` and `Bytes` runs; a fuzz shape with a generic function that orders its parameter; self-build at most 1.01x | large high |
| B3 | Numeric and addable. Only on a recorded use | | |
| B4 | Declared bounds. Only on the trigger of §5 | | |

A missed bar is reported with its cause and decided by the user, as every stage bar is.

## 10. Not measured

- Whether lowering handles `<`, `sort` and the map functions inside an instance of a generic function. `==` on a
  parameter is lowered per instance today, so it is expected to; no build has tried, since the checker refuses the
  source. B2's first step.
- The compile-time cost of B2's part of the pass. B1's is measured in §11.
- Whether an importer calls a generic library function correctly without a bound in its signature. No library has
  such a function yet; the trigger of §5 watches for it.
- The crash of §6 on Linux arm64 and on wasm.

## 11. Stage B1, built

`compiler/fn_needs.zt` with `finish` in `compiler/body.zt`. A comparable, sendable or plain requirement, or a
`File`, `Conn` or `Regex` check of `==`, interpolation or `contains`, whose type still names a type parameter after
inference is kept as a requirement of the function. The requirements of a module's generic functions grow over their
calls to a fixed point; an imported module's are final, since imports have no cycles. Each call is then checked with
its type arguments, and the first unmet requirement is reported at the call, with the operation and its place:

```
main.zt:19:5: error[E0224]: `in_task` uses `spawn` on `T` (main.zt:8:10), which works on types without functions, files, ... found `File` (§4)
main.zt:11:5: error[E0247]: `shown` gets `Regex` for `T` (main.zt:7:8): a `Regex` has no text form; print the pattern you compiled it from (§9)
```

The place is left out when the operation is in an embedded std body. The pass runs only when E0253 reports nothing: a
growing cycle would make the fixed point endless.

Two things the note did not say, found while building it:

- `to_str` and `contains` written directly on a value that holds a function were accepted by `zontan check` and
  failed at `zontan build` with "native backend does not support". They now carry the comparable requirement of `==`
  and report E0224 at check.
- `contains` on a `File`, `Conn` or `Regex` passed check (the `Regex` case built and compared the compiled program);
  it is now E0247, like `==`.

Stream checks (`Lines`, `Chunks`) are not carried: a stream passed to a user function is already refused at that
call, so no generic body can receive one.

Bars, on macOS arm64 unless named:

| Bar | Result |
|---|---|
| each probe of §2's last four rows refused at the call by `zontan check` | met: ten `tests/errors` cases, seven through a generic function, three direct |
| the generic helper called with plain data builds to the same bytes | met: a program using `spawn`, `share`, `==`, interpolation, `contains` and `to_str` through `T` with `Int` and a struct is byte-identical under main and B1, for macOS arm64, Linux arm64 and Linux x86-64, and with `--no-opt` |
| hits over the repository and the recorded agent programs | the same under main and B1, so none new: E0224 in 1 of 1010 repository files (`docs/notes/native-audit/probes/stdtls_reuse.zt`), E0247 in 4 (`stdtls_forge_literal.zt` of the same folder; `lib/native.zt`, `lib/std/fs.zt`, `lib/std/io.zt` checked on their own); 0 of 549 agent programs for either |
| golden and the fuzzer green on the three targets | met: `tools/verify.sh` ok on Linux x86-64 (golden 711/0 optimized and `--no-opt`, wasm 451/0, fuzz seeds 1-5 0 mismatched), Linux arm64 (1009/0, 1009/0, 451/0, fuzz 0 mismatched) and macOS arm64 (1017/0, 1008/0, 451/0) |
| self-build at most 1.01x | met: instructions retired building `compiler/zontan.zt` with `ZONTAN_CPUS=1`, three rounds each, 108.18-108.24 billion on main and 108.22-108.31 billion on B1 (at most 1.001x). Wall time on a loaded machine moved by up to 1.5% either way between rounds of the same binary, so it does not separate the two |


## Sources read and not opened

Read: this repository (SPEC §4, compiler/types.zt and compiler/body.zt, the notes pilot-library, private-fields,
subdir-import, direction §6.4 and §9, 539 recorded agent episodes and their 549 program texts). The probes of §2 and §6
ran the compiler of this repository. Named as prior art in §5, with no record of what was read of each: Go's
`comparable` and `cmp.Ordered` (alternative A), Elm's `comparable` (alternative C), and C++ templates and Zig as the
languages that carry a requirement to the call (alternative E, the chosen one). No record of any implementation code of
another project opened.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
