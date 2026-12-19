# Checked Int arithmetic: `std.int`, an overflow as a value

Status: APPROVED by the user 2026-12-10 (the ten items of §8). Nothing is built. Branch `rust-features` (from main
c0815ae2); the probes ran with the compiler of c0815ae2 on macOS arm64. The user approved the direction on
2026-12-10 (`checked_add`, `checked_sub`, `checked_mul -> Option[Int]` in a new standard module, taken from Rust's
checked integer methods; no `saturating_*`); this note is the design. Reviewed once by a separate agent, which
re-ran the probes and re-counted. Its findings are worked in, the decisions that changed because of them are
marked in §8, and its own measurements are marked "review" where they are used.

The question: `Int` overflow aborts the program (SPEC §6), and nothing in the prelude or in std returns the
overflow as a value. A program that multiplies or adds numbers it read from outside therefore has an input that
ends it, and its writer has no short way to decide otherwise. What is the smallest addition that makes the abort
the writer's choice?

## Decisions at a glance

| Question | Decision |
|---|---|
| Where | A new standard module `std.int`. The prelude is closed ([direction](../direction.md) §6.4). It is an exception to direction §8's rule for new modules, asked for in §8 item 1 |
| Functions | `checked_add`, `checked_sub`, `checked_mul`, `checked_div`, `checked_rem`, each `(a: Int, b: Int) -> Option[Int]`, and `checked_neg(x: Int) -> Option[Int]` |
| The one rule | Every `Int` operator has its function. It returns `Some` of what the operator gives, and `None` exactly where the operator aborts: a result outside `Int`, or a zero divisor |
| Beyond the direction as first described | `checked_div`, `checked_rem` and `checked_neg`. With them the rule needs no list. The alternative is the three approved names and nothing else (§5) |
| Result type | `Option[Int]`. The program names its own error with `ok_or`, caps with `unwrap_or` |
| Effects, targets | No effect. Every target, wasm and web included |
| Left out | `checked_abs`, `saturating_*`, `overflowing_*`, `INT_MAX` and `INT_MIN` constants, `checked_sum`, anything for `Float`. Each has its reason and its trigger in §5 |
| How it is built | Plain Zontan in `lib/std/int.zt`: `wrapping_*` and sign tests, and for the product `mul_high`, which only std may import. Measured for that form: nothing allocated, about 2.2 to 2.7 times a plain operator. A form on the processor's overflow flag only on a trigger (stage C3) |
| How a writer learns it | One sentence at the abort rule of SPEC §6 and one row in §9. The checker's existing hint ("it is in `std.int`: import it", with a `fix`) covers a call without the import |
| `preview` to `stable` | One eval task whose inputs hold numbers that fit `Int` and whose product or sum does not, with the required behaviour written in the task; at least one passing program must import the module (stage C2) |
| What it is expected to buy | Programs that say what happens on such input. Not pass rate on the recorded tasks: their hidden tests hold no such input (§1) |
| When | Not in 0.3. After `v0.3.0`, beside the stages of [names-by-type](names-by-type.md) |

## 1. What has to be explained

Counts made for this note on 2026-12-10: the 545 Zontan episodes in `bench/results/*.jsonl` (281 of them recorded
their thinking), their 561 distinct program texts, and the 1,112 Zontan files of the repository outside
`tests/errors`. Program counts come from regular expressions over the text, not from the compiler, unless a line
says "read"; the probes built and ran programs. The scripts are named under "Sources".

- **A passed program aborts on input its task allows.** At least four tasks do arithmetic on numbers from the
  input and set no upper bound on them: 019 (`qty` is an integer of at least 1, `price` at least 0, revenue is
  the sum of `qty * price`), 021 (prints `price * stock` and a total), 034 (`qty` is one or more digits) and 044
  (`sum` multiplies integers by a scale). The final program of every passed episode, distinct texts only, was
  built and run on one such input:

  | Task | Programs | Abort on a product (9000000000000000000 times 3) | Abort on a sum (the value twice) |
  |---|---|---|---|
  | 019-orders-report | 73 | 72 | 73 |
  | 021-http-fetch (review, against a local server) | 54 | 54 | 54 |
  | 034-csv-rollup | 6 | 6 (`qty` 9000000000000000, `price` 9999.99) | 6 |
  | 044-tally | 6 | 6 | 6 |

  The abort is `main.zt:162:38: integer overflow: 9000000000000000000 * 3`, exit code 1 and nothing on stdout. In
  019 exit code 1 with the report on stdout means "a file was invalid", so a caller cannot tell the two apart by
  the code. In 021, 26 of the 54 programs had already written item lines when the sum aborted. The one program of
  019 that survived the product wrote the test by hand (`if price > 0 && qty > MAX_INT / price`) and reported
  the file as invalid; it aborts on the sum. On the same order the task's Python reference prints
  `27000000000000000000` and its Go reference prints `8553255926290448384` with exit code 0. So the abort is the
  better of the two ways to be wrong. Python's answer needs integers `Int` does not have and stays out of reach;
  what is missing is the way to refuse by choice. Tasks 007 and 027 have the same shape and were not probed.
- **The writers see it and leave it.** Of the 57 episodes of those four tasks that recorded thinking, 15 have a
  paragraph that names an overflow in arithmetic on input values (019: 11, 021: 2, 034: 1, 044: 1; read). 13
  decide not to handle it and 2 leave it open: "overflow in qty times price could abort the run. The spec says
  integer overflow aborts, so I'll leave this edge case alone", "something I'm leaning toward ignoring for now,
  and I'm weighing whether wrapping arithmetic would be worth it", "multiplying by the scale could overflow and
  abort, but I'll leave the arithmetic plain". One more, in 012, sets the same question aside for unary minus.
- **It costs no pass rate, because the tests avoid it.** No attempt of the 545 episodes got "integer overflow" in
  its test feedback. Twelve of the 44 task texts promise the case away: 006, 009, 010, 011, 012, 013, 014, 016,
  017, 018 and 028 ("numbers in the tests stay far from overflow") and 023 ("all arithmetic fits in a signed
  64-bit integer"). The benchmark was written around the gap, so the benchmark cannot show it.
- **Nobody writes the guard.** No agent program declares a checked function of its own (0 of 561), and one has
  the division test quoted above. The correct test for a product has four sign cases (`compiler/unroll.zt`); a
  writer who wants it must derive it.
- **`/` has a second abort.** `(-9223372036854775807 - 1) / -1` aborts with `integer overflow:
  -9223372036854775808 / -1`; the same operands under `%` give `0` (both probed, optimized and `--no-opt`; every
  target is held to it by `tests/native/floats.zt` and the guard in `compiler/x64_translate.zt`). 66 agent
  programs test for a zero divisor (006: 16, 012: 25, 014: 10, 028: 15) and none for `-1`. Their four tasks
  promise numbers far from overflow, so this shows that the case exists, not that writers miss it.
- **The repository wrote the functions three times.** `compiler/unroll.zt` declares `pub fn checked_add`,
  `checked_sub` and `checked_mul`, each `-> Option[Int]`, by comparison against the limits; `select.zt` (eight
  calls, seven of them followed by `?`), `version.zt` and `pushed.zt` import them. `compiler/const_ints.zt` has a
  second form for constant folding (`wrapping_*` and sign tests, a zero divisor and `INT_MIN / -1` for `/`, a
  zero divisor for `%`), and `compiler/bounds.zt` a third (`wide_add`, `wide_mul`).
- **What the bench row "saturating number parsers" is, and why this note does not answer it.**
  [bench/README](../../bench/README.md) ("Which rule costs the most?") counts 6 paragraphs in 5 of 40 episodes.
  Over all recorded thinking, 155 paragraphs hold the word "overflow"; read one by one in the review, about 80
  of them in 55 episodes are about a number text too long for `Int`, and about 40 of those, in 22 episodes, cap
  or saturate (015: 22, 019: 10, 023: 5, 043: 3) while the rest reject. None is about arithmetic on values. The
  programs: 39 have a digit loop (`v = v * 10 + d`; read); 23 of them cap the value at a limit of the task
  inside the loop (015: 19 programs, `if v < 100000 { .. }` or `min(.., LIMIT)`), 2 test the length first, and
  14 have no guard (006 and 012, whose tasks promise small numbers). 37 programs carry the largest `Int` as a
  literal (019: 30, 023: 5, 043: 2), every one written correctly, so that an all-digit `--top` or `--workers`
  value too long for `Int` means "very large"; 17 of them write `to_int(text).unwrap_or(9223372036854775807)`.
  For text, `to_int` returning `None` already is the checked form, and a cap at the task's limit is one
  comparison. A checked function makes neither shorter. This is why the note has no `saturating_*` (§5).
- **Writers do not reach for the names.** The records hold 121 check reports with a diagnostic (of 684 check
  calls, in 109 episodes). None has an unknown `checked_*`, `saturating_*` or `wrapping_*` name, and none an
  import of a standard module that does not exist. Writers read the SPEC, the SPEC says overflow aborts and
  offers nothing, and they stop there. So the functions will be found through the SPEC or not at all (§7).

Today, on c0815ae2:

```
a.checked_add(b)                                 error[E0200]: unknown function `checked_add` (§5)
import std.int (checked_add)                     error[E0204]: module `std.int` does not exist; the standard modules are ...
fn checked_add(a: Int, b: Int) -> Option[Int]    compiles: a program's own function
s.byte_index_of("a", 0) without its import       error[E0200]: unknown function `byte_index_of`; it is in `std.text`: import it (§9)
                                                 fix: insert `import std.text (byte_index_of)` after the module line
byte_index_of(s, "a", 0) without its import      the same with "unknown name"
```

**The cost.** A list of 1,000,000 `Int`, 300 passes, macOS arm64, `/usr/bin/time -l`, two runs each. Instructions
are equal between runs to the digits shown and include building the list once; the ratio is in cycles, which
moved by up to 10% between runs. Rows 1 to 4 were measured for this note and again in the review; the others in
the review only.

| Loop body | Instructions | Cycles against the plain loop |
|---|---|---|
| `total += x` | 2.44 billion | 1.0 |
| `total = checked_add(total, x)?`, by `wrapping_add` and a sign test | 5.74 billion | 2.4 to 2.7x |
| `total += x * 3` | 3.94 billion | 1.0 |
| the pair `checked_add(total, checked_mul(x, 3)?)?`, product checked by a division | 11.43 billion | 3.4 to 3.6x |
| the same pair with factors known only at run time (`item.qty * item.price`) | 12.09 billion | 3.2 to 3.7x |
| the same pair with a multiplier from `args()` | 10.84 billion | 4.2 to 4.6x |
| the pair, product checked by `mul_high`, `x * 3` | 8.74 billion | 2.2x |
| the pair, product checked by `mul_high`, `item.qty * item.price` | 9.69 billion | 2.2x |

- A checked add costs 11 instructions more per item than `+`; the pair costs 25 more with a division and 16
  more with `mul_high`.
- Nothing is allocated. The IR after the passes has the function inlined and no `make Option` left in the loop,
  and the largest resident set is the same in every row (9.6 MB).
- The form matters. One natural rewrite of the product's body (sending the `-1` cases through another checked
  function) left a call in the loop: 48 instructions more per item, 6.6x.
- The module boundary costs nothing: the review loaded the same text as `std.int` through `ZONTAN_STD_DIR` and
  counted the same 11.43 billion.
- `mul_high` is a builtin of `std.native` (`lib/native.zt`; arm64 and wasm code exist), which programs cannot
  import. It was not run on x86-64.

## 2. The rule

```
import std.int (checked_add, checked_mul)

fn line_total(item: Item) -> Result[Int, OrderError] {
    item.qty.checked_mul(item.price).ok_or(TooLarge(item.sku))
}

fn revenue(items: List[Item]) -> Result[Int, OrderError] {
    let mut total = 0
    for item in items {
        total = total.checked_add(line_total(item)?).ok_or(TooLarge("revenue"))?
    }
    Ok(total)
}
```

(Compiled and run on c0815ae2 with the two functions declared in the program: `Ok(300)`, `Err(TooLarge("pen"))`
for the order of §1, `Err(TooLarge("revenue"))` for the sum.)

1. `std.int` exports six functions. Each returns `Option[Int]`:

   | Function | `Some(..)` of | `None` when |
   |---|---|---|
   | `checked_add(a, b)` | `a + b` | the sum is outside `Int` |
   | `checked_sub(a, b)` | `a - b` | the difference is outside `Int` |
   | `checked_mul(a, b)` | `a * b` | the product is outside `Int` |
   | `checked_div(a, b)` | `a / b` | `b` is 0, or `a` is the smallest `Int` and `b` is `-1` |
   | `checked_rem(a, b)` | `a % b` | `b` is 0 |
   | `checked_neg(x)` | `-x` | `x` is the smallest `Int` |

2. One rule covers the table: every `Int` operator has its function, which returns `Some` of what the operator
   gives and `None` exactly where the operator aborts (SPEC §6). `checked_rem` of the smallest `Int` and `-1` is
   therefore `Some(0)`, because `%` gives `0` there. SPEC does not say so today; §7 writes it down.
3. `checked_div` has one `None` for two causes. A program that must tell a zero divisor from an overflow (an
   evaluator that prints "division by zero") tests `b == 0` first, as the 66 programs of §1 do.
4. The functions have no effect and never abort. They may stand in contracts, tests and tasks like any pure
   function.
5. They are ordinary imported names. Method syntax works as for every function (`qty.checked_mul(price)`), and
   a module that does not import a name does not see it.
6. A cap is `checked_mul(a, b).unwrap_or(limit)`, with the limit the program means.
7. A constant cannot call them (E0235 for every function call, unchanged); a constant that overflows is already
   a compile error.
8. The module is `preview` until the eval of stage C2 has run, as README says for every new module.

With these, a program can use every `Int` operator on values from outside with no input that aborts it, and
without deriving an overflow test. Four prelude functions keep an arithmetic abort of their own, and the note
adds nothing for them: `abs` (the smallest `Int`; test the sign and use `checked_neg`), `sum` of a list (a loop
with `checked_add`), `to_int` of a `Float` that is not a finite value in range, and a shift by an amount outside
`0..=63`. Aborts that are not arithmetic (an index, a `slice`, an `assert`) are not this note's subject.

**What the rule buys** ([direction](../direction.md) §6.4, "What a rule must buy"). Nothing here is a rule a
writer must know before writing: the operators behave as they did, and the functions are found at the sentence
that says an overflow aborts. For the runner it buys a property that can be read from the source: a module whose
arithmetic on input values goes through these functions has no operator that aborts on them. The evolution rule
holds in its first form: the change only makes more programs compile.

**Beside names-by-type.** A program may declare its own `checked_add` on `Int` today, and keeps compiling: the
name is not a prelude name. A clash exists only in a module that also imports the name: E0203 at the function
("`checked_add` is already declared in this module"), with no `fix`; renaming the function, or `as` on the
import, ends it (probed with `byte_index_of` of `std.text`). After stage N2 of [names-by-type](names-by-type.md)
a program may share the name on its own type (`fn checked_add(a: Money, b: Money) -> Option[Money]`) beside the
import, and not on `Int` (its §2.1 point 3). Nothing in this note depends on N2.

## 3. Diagnostics

No new code and no new text. The checker already says where a standard name lives, for a call and for method
syntax, with a `fix` that writes the import (`std_import_for` in `compiler/program.zt` reads every embedded
module's `pub` items; last probes of §1). Once the module exists this is what a writer who types
`qty.checked_mul(price)` from habit gets:

```
error[E0200]: unknown function `checked_mul`; it is in `std.int`: import it (§9)
  fix: insert `import std.int (checked_mul)` after the module line
error[E0204]: module `std.math` does not exist; the standard modules are `std.io`, ..., `std.int`, ... (§9)
```

The list of E0204 gains `std.int`. An import of one of the six names from a standard module that does not exist
(`import std.math (checked_add)`) gets the existing `fix` that writes the right module (review: probed with
`std.strings`). Hints for names std does not have (`saturating_mul`, `checked_abs`, `Int.MAX`) are left out: no
recorded check asked for one (§1). C2 counts them and adds a hint where a round was lost.

The abort text does not change and gains no pointer to the module: it is what a program prints to its user.

## 4. What does not change

- **The operators.** `+`, `-`, `*`, `/`, `%`, unary minus, `abs`, `sum` and `to_int` of a `Float` abort as SPEC
  §6 says, with the same text.
- **Programs that exist.** A module that does not import from `std.int` is compiled as before, to the same
  bytes. No name is taken from programs: a new module, not a prelude name. The one visible change outside the
  module is the list of modules inside E0204's text.
- **The closed prelude.** `wrapping_add`, `wrapping_sub` and `wrapping_mul` stay where they are; the test "the
  prelude is closed" is untouched.
- **`to_int(s)`.** It stays the checked form for text.
- **`compiler/`.** It keeps the functions of `unroll.zt`: the seeds do not know `std.int`, and seeds are
  refreshed only when they cannot compile `compiler/`.
- **The recorded tasks.** 019, 021, 034 and 044 keep their texts and hidden tests, so that their history stays
  comparable. The hole of §1 is measured by a new task (C2).

## 5. Alternatives

| Alternative | Why not |
|---|---|
| Prelude names | The prelude is closed (direction §6.4): a new prelude name breaks every program that declared it |
| A library outside std, which direction §8 asks for when outside code can write the functions | The functions exist to be named at SPEC §6's abort rule, and the SPEC can only point at what every program has. A library must be copied into each program's tree ([subdir-import](subdir-import.md)), which no writer will do for a case the tests do not ask about (§1). The measured form of the product needs `mul_high`, which outside code cannot import, and the flag form of C3 is compiler work. §8 item 1 asks for the exception |
| Only `checked_add`, `checked_sub`, `checked_mul`, as the direction was first described | The honest minimum, and the evidence of §1 is about `*` and `+` only. Against it: the writer must then know which operators have a function and derive the rest (`INT_MIN / -1`, the smallest `Int` under unary minus), which is the derivation the module exists to remove; a function is cheap to add later and expensive to remove, so the question is only when. Striking the other three leaves these whole |
| The five binary operators without `checked_neg` (the first draft) | Its reasons did not agree: `checked_neg` was out as "one value, no use seen" while `checked_div` adds one value and `checked_rem` none. "Every operator" is the rule without an exception |
| `checked_abs` | `abs` is a function, not an operator; its one failing value is reached by a sign test and `checked_neg`. No use seen. Trigger: C2 shows a check round on the name |
| `saturating_add`, `saturating_mul` | Where recorded programs saturate, they cap at a limit of the task or of `to_int` (§1), not at the `Int` limits by arithmetic. `checked_*(..).unwrap_or(limit)` is that, with the limit visible |
| `overflowing_*` (the wrapped value and a flag) | No tuples, and `wrapping_*` already gives the wrapped value |
| Constants `INT_MAX`, `INT_MIN` in `std.int` | Use exists: 37 agent programs write the largest `Int` and all write it correctly; eleven files of `compiler/`, `lib/runtime.zt` and three tests declare one or both, and write the smallest as `-9223372036854775807 - 1` (`-9223372036854775808` is a valid literal too). It is another question than the abort, no round was lost to it, and an import line is longer than the literal. Trigger: a recorded wrong literal, or check rounds on `Int.MAX` in C2 |
| `checked_sum(xs: List[Int]) -> Option[Int]` | A loop with `checked_add` says it (§2). It is stricter than `sum` will be: direction §6.5 decides that an Int `sum` aborts only when its total does not fit. 40 programs call `sum`, so the use may come. Trigger: C2 programs write the fold by hand |
| `Result[Int, IntError]` in place of `Option[Int]` | Every program has its own error type and would convert at once; `ok_or` names the error in one call, and `Option` also serves `unwrap_or` and `?` in a function that returns `Option`. `to_int(s)` returns `Option` for the same event. The price is point 3 of §2: one `None` for two causes in `checked_div` |
| A way to catch an abort (`try`, a checked block around plain operators) | New syntax in a frozen grammar, and aborts are unrecoverable by design (SPEC §6): a caught abort would let a program continue after a failed `assert` too |
| Operators that wrap (Go), or a build switch | Rejected in direction ("unchecked arithmetic" is given up): the Go reference of 019 prints a wrong revenue with exit code 0 (§1) |
| A wider or unbounded integer type | Another feature with a layout and a speed cost. Not asked |
| A check-time warning on arithmetic over input values | It would flag most operators of most programs. Zontan has no warnings |
| The product checked by a division, so that the module uses nothing of `std.native` | 3.2 to 4.6x the plain loop with run-time factors against 2.2x (§1) |
| The processor's overflow flag from the first stage (a builtin in both code generators and wasm) | Compiler work in three back ends for about 0.4 ns per call, before any program is known to spend time there. It is invisible to programs, so it can come later with no change to them (stage C3) |
| `std.math` or `std.num` as the module name | `sqrt`, `abs`, `min` and the other math names are prelude names, so `std.math` would promise what it cannot hold. `std.int` is named after the type and has room for later `Int` items |
| A checked `to_int(f: Float) -> Option[Int]` | Not asked, and no recorded program converts an input `Float`. Trigger: a task or library that does |
| Change 019's hidden tests to hold the order of §1 | The recorded history of the task would stop being comparable. A new task measures it |

## 6. What changes where

| Place | Change |
|---|---|
| `lib/std/int.zt` (new) | The six functions in Zontan: `wrapping_add`, `wrapping_sub` and sign tests; `wrapping_mul` and `mul_high` (imported from `std.native`) for the product; `checked_div` and `checked_rem` test the divisor and then use the operator. Its tests hold the grid of C1 with a second form written in the test, by comparison against the limits |
| `tools/embed.zt`, then `compiler/stdlib.zt` | `std_entry("int", ..)` and the doc topic; `stdlib.zt` is generated. std tests and doc programs are picked up from there (`tests/golden.sh`) |
| `compiler/check.zt` | `STD_MODULE_LIST` gains `std.int` |
| Expected outputs that print the module list | `tests/modules/expected/unknown_std_module.stdout`, `tests/modules/expected/std_directory.stdout`, `tests/capabilities/expected/std_native_subdir.stdout`, and the 16 cases of `tests/errors` whose E0204 text holds the list |
| `lib/doc/std.int.md` (new), `lib/doc/topics`, the module table of `lib/doc` | The reference: the table of §2 point 1, the rule, the `ok_or` and `unwrap_or` forms, what stays an abort |
| SPEC §6 and §9 | §7 |
| README, stability table | `std.int` under `preview`; under `stable` when C2 has run |
| `tests/native` | One case per function at its limits on the three native targets and wasm, with a table of expected results computed outside Zontan; abort cases for the operators exist already |
| `bench/tasks` (C2) | One new program task, with Python and Go references |
| Seeds | No refresh |

No pass, no builtin and no runtime routine is added in C1. No effect table and no other list of modules needs
the module (review).

## 7. SPEC text

§6, the abort bullet gains a last sentence:

> Where an overflow or a zero divisor must be a value instead, `std.int` has `checked_add`, `checked_sub`,
> `checked_mul`, `checked_div`, `checked_rem` and `checked_neg`, which return `None` there (§9).

§9, the bullet on `/` and `%` gains a sentence that writes down what every target does today:

> The smallest `Int` divided by `-1` aborts (overflow); its remainder by `-1` is `0`.

§9, a row in the table of standard modules:

> | `std.int` | `checked_add(a, b) -> Option[Int]`, `checked_sub`, `checked_mul`, `checked_div`, `checked_rem`, `checked_neg(x)`: `Some` of what the operator gives, `None` where it would abort (a result outside `Int`, a zero divisor) | none |

## 8. For approval

1. **A new standard module `std.int`**, `preview`, no effect, nothing added to the prelude. It is an exception to
   direction §8 ("std takes it only when code outside the repository cannot write it"): a program can write
   five of the six by hand. The reasons are in §5: the SPEC can only point at what every program has, and the
   product's measured form needs `mul_high`. Added after review: the draft did not name the rule.
2. **Six functions and one rule** (§2 points 1 and 2): every `Int` operator has a function, `None` exactly where
   the operator aborts. `checked_div`, `checked_rem` and `checked_neg` go beyond the three the direction named;
   the alternative is the three alone (§5). Changed after review: the draft had five and an exception.
3. **`Option[Int]`, not a `Result`**, with one `None` for both causes in `checked_div` (§2 point 3).
4. **Left out, each with a trigger** (§5): `checked_abs`, `saturating_*`, `overflowing_*`, the constants,
   `checked_sum`, anything for `Float`.
5. **Built in plain Zontan** (stage C1), the product on `mul_high`: nothing allocated, 2.2 to 2.7 times a plain
   operator in a loop that does nothing else. The form on the processor's flag (C3) waits for its trigger.
   Changed after review: the draft checked the product by a division.
6. **Found through the SPEC**: one sentence in §6, one row in §9, and the checker's existing import hint. No new
   diagnostic.
7. **SPEC §9 says that the smallest `Int` divided by `-1` aborts and that its remainder by `-1` is `0`.** Every
   target does this today; `checked_rem` rests on it.
8. **One new eval task makes the module `stable`** (C2), and only when at least one passing program imports it.
   Tasks 019, 021, 034 and 044 keep their texts and tests.
9. **`compiler/` keeps its own three functions** until seeds are refreshed for another reason.
10. **Stages C1 and C2 after `v0.3.0`**, C3 only on its trigger. Nothing in 0.3's locked list changes.

Expensive to reverse: the six names and the `None` rule, from the day the module is `stable`, because programs
import them; item 3, because the result type is part of every call; and item 7, which fixes `Some(0)` for
`checked_rem` of the smallest `Int` and `-1`. That is the one place where a Rust habit meets another value (there
it is `None`). Cheap to change later: items 4 and 5, since a function added or a faster body changes no program.

Decision (2026-12-10): the ten items are approved.

## 9. Stages

| Stage | Content | Bars | Model |
|---|---|---|---|
| C1 | `lib/std/int.zt`, the reference, SPEC §6 and §9, README `preview`, the E0204 list and its expected outputs | (1) for every pair from a fixed list of at least 40 values (0, ±1, ±2, ±3, the powers of two from 2^31 to 2^62 and their neighbours, 3037000499 and 3037000500, the two limits and their neighbours) each function agrees with a table computed outside Zontan with unbounded integers, and for 100,000 seeded random pairs with a second form written in the test; `Some(v)` implies that the operator gives `v`; (2) the three native targets and wasm, optimized and `--no-opt`; (3) the loops of §1 with the module's functions on arm64: no call and no `make Option` in the loop's IR after the passes, at most 12 instructions more per item for the add and 17 for the pair; x86-64 is measured and reported, and a ratio above 3x the plain loop there is a missed bar; (4) `zontan check --json` gives the same output as main for every Zontan file of the repository and every recorded agent program, apart from the module list in E0204's text; (5) every `bench/perf` program builds to the same bytes | mid medium |
| C2 | One program task (Python and Go references) whose valid inputs include numbers that fit `Int` with a product or a sum that does not, and whose text says what the program prints then; one agent eval on it, Zontan and Go, 3 runs on each of two model sizes | Zontan's pass rate not below Go's, and at least one passing Zontan program imports `std.int`; then README lists it as `stable`. If no program imports it, the module stays `preview` and the result goes to the user. Reported, not barred: programs with a hand-written test, programs that abort on a hidden case, check rounds on a name std does not have (`checked_abs`, `saturating_*`, `Int.MAX`), thinking tokens | mid medium |
| C3, on a trigger | The six functions on the processor's overflow flag, arm64 and x86-64; wasm keeps the Zontan form unless measured | trigger: a `bench/perf` program, an eval program or a library runs 2% or more faster in an A/B build whose checked calls are replaced by plain operators (on input that does not overflow), or misses a bar against a baseline because of them. Target, not yet measured: the loops of §1 at most 1.25x the plain loop on both processors. Bars: every program that does not import `std.int` builds to the same bytes; the grid of C1 | large high |

Each stage is reviewed by a separate agent and verified on the three hosts. A missed bar is reported with its
cause and decided by the user.

## 10. Not measured

- Whether writers use the functions once the SPEC names them. §1 shows that they see the risk and that the
  guard is not written today; it does not show that two more lines per operation are paid when the tests do
  not ask. C2 measures it, on a task whose tests do ask.
- x86-64 and wasm cost, and `mul_high` on x86-64 at all. The cost table is arm64 only; its cycle ratios come
  from runs of under a second on a machine that was not quiet.
- The module as it will be built. The review ran two texts of it as `std.int` through `ZONTAN_STD_DIR` (the
  division form and the `mul_high` form, five functions, without `checked_neg`): 43,681 pairs from 209 values
  per function agreed with Python's integers, optimized, `--no-opt` and on wasm. Those files were scratch and
  are not kept; C1 writes the module and its grid again.
- How often real input overflows. The probes of §1 ran one chosen input per case; they show that the input
  exists within each task's text, not that it occurs. The same task texts also allow numbers no `Int` holds.
- Thinking is recorded for 281 of the 545 episodes; the paragraph counts cover those only, and the classes of
  the "number text" paragraphs are one reader's and can move by a few.
- The counts from regular expressions (the literal, zero-divisor tests, `sum` callers) were read by sample, not
  checked by the compiler.
- That `known_variants.zt` is the pass that removes the `Option`. The IR shows that it is gone, not which pass
  did it.
- No compiler or std change was made for this note. Probes ran on macOS arm64 only.

## Sources read and not opened

Read: this repository (SPEC §6 and §9; direction §6.4, §6.5, §8 and §9; README's stability section; bench/README;
the task texts named in §1; `compiler/unroll.zt`, `const_ints.zt`, `bounds.zt`, the module list and guesses of
`check.zt`; `lib/std/unicode.zt` and its reference as the model of a small module; `tools/embed.zt`) and
`bench/results/*.jsonl`. The counts were made by `overflow2.py` to `overflow5.py`, the probes of §1 by
`probe019.py` and `probe_tasks.py`, kept outside the repository with the scripts of names-by-type; they are not
part of the tree. The probes built the recorded programs with the compiler of c0815ae2 and ran them on macOS
arm64; the two references of 019 ran with the machine's Python and Go. The reviewing agent wrote its own scripts
and loops; what this note takes from them is marked "review".
Rust is the model the user named: its `checked_*`, `saturating_*`, `wrapping_*` and `overflowing_*` integer
methods, and that the checked ones return an `Option`, are used from general knowledge of the language; no page
of its documentation was opened for this note. One difference is deliberate: there, the checked remainder of the
smallest integer by `-1` is `None`; here it is `Some(0)`, because Zontan's `%` gives `0` and the rule of §2 follows
the operator. That Go's integers wrap and Python's do not overflow is likewise general knowledge, and both were
observed in the run of §1.
Not opened: the source of rustc, of the Rust standard library, or of any other compiler or library, and no copy
of one on disk.
