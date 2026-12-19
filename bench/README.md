# Benchmark

Each task in `tasks/` compares an agent writing Zontan against the same agent writing Python.

| File | Shown to the agent | Purpose |
|---|---|---|
| `task.md` | yes | Problem statement plus both interfaces |
| `tests.zt`, `test_solution.py` | no | Hidden tests |
| `reference.zt`, `reference.py` | no | Known-good solutions |
| `fixtures/` | yes | Files read by the task, relative to the task directory |
| `starter.zt`, `starter.py` | yes, to that language's agent | Existing code the task asks to change (edit tasks such as `010-calc-extend`) |
| `starter-zt/`, `starter-py/` | through file tools only | A multi-module project to change (project tasks such as `018-mini-modules`) |
| `reference-zt/`, `reference-py/` | no | Known-good projects |
| `library/` | no | Zontan-only tasks (no Python or Go run): files staged into the working directory before grading and checking, a vendored library the task text describes (`039-vendored-lib` holds it in the directory `wordkit/`; `040-vendored-lib-flat`, the control, has the same files next to the solution) |

`python3 bench/verify_refs.py` runs every hidden Python test against its reference, to prove the tests are correct.

A module must live in `<module>.zt` (SPEC §1), so the harness copies `reference.zt` (or the agent's solution) to
`<module>.zt` and `tests.zt` to `<module>_test.zt` in a temporary directory, as `verify_refs.py` does for Python.
`tests/golden.sh` stages every task that way (each file named after its `module` line, `fixtures/` copied next to
the modules) and requires `zontan test` on the test module to pass there.

## Harness

`harness.py` gives an agent a task (`task.md`, fixture contents, and for Zontan the whole `SPEC.md` as the system prompt),
extracts the last fenced code block of each reply, grades it, and feeds failures back for up to `--max-iterations`
attempts. Each attempt is one iteration. The prompt tells the agent not to write tests of its own, so output tokens
compare the solutions alone in both languages.

| Language | Grading | Feedback shown to the agent |
|---|---|---|
| Zontan | `zontan check <module>.zt --json`, then `zontan test <module>_test.zt --json` | check diagnostics, or the failing test entries |
| Python | `pytest -q --tb=short test_solution.py` | pytest output (failing assert line and values) |
| pysub | as Python, with `ablations/pysub.md` (Zontan's rules restated on typed Python) as the system prompt | as Python |

pysub rules are not graded; `uv run --python 3.11 python -I bench/pysub_lint.py bench/results/<file>.jsonl` (3.11, so
`ast` parses `match`) counts the final pysub
solutions that break each rule (the task's Python interface is exempt from the class and exception rules).

## Agents

The harness drives an agent CLI in print mode, with no tools, no setting sources (so no project instructions, hooks,
plugins or skills) and no MCP servers, resuming the session for each retry. `ZT_AGENT` holds the command. Models are
named by tier, `--model small|mid|large|top` from the cheapest to the strongest model the evals ran; `ZT_MODEL_<TIER>`
(`ZT_MODEL_LARGE`, ...) gives the model id the CLI takes, and records store the tier. Neither lives in the
repository. Run through `uv`:

```
uv run --python 3.11 --with pytest python bench/harness.py --runs 3 --jobs 4
uv run --python 3.11 --with pytest python bench/harness.py --summary bench/results/<file>.jsonl
uv run --python 3.11 --with pytest python -m pytest -q -p no:cacheprovider bench/test_harness.py
```

`--check-tool` (on by default since run46, `--no-check-tool` for the older setting) gives the agent one MCP tool, `check(code)`, served by `check_tool.py`: it writes the draft as the
solution file in a temporary directory and returns the checker's report (`zontan check --json` for Zontan,
`python -m py_compile` for Python and pysub; no tests in either), or `No problems found.`. The prompt says the tool
exists. `--draft-first` (also on by default, `--no-draft-first` to drop it) adds one sentence telling the agent to
write quickly and leave syntax, type, effect and pattern mistakes to the checker (without the tool: to the grader's
retry). `--check-first` (off by default, needs the tool) adds a sentence asking the agent to check its first draft
before reviewing it. Records add `check_tool`, `draft_first`, `check_first` and `check_calls`, one boolean per call (true when the draft was clean), `check_reports` (the checker's report for each rejected draft, since run113),
and the summary shows the mean number of calls. Usage then sums every API call of the agent's tool loop. Runs before
run38 used neither.

Project tasks (a task with `starter-py/`) run the agent with the starter directory copied as its working directory,
the agent CLI's tools `Read`, `Edit`, `Write`, `Glob` and `Grep`, and no code in the prompt: it lists the modules with
their line counts, and the agent edits the files in place and replies with one sentence. `check` takes no argument and
checks every file of the project (`zontan check --json` per module without E0207, the echo of an imported module's
errors; `py_compile` per file). Grading copies the project directory; the tests import the entry module (`mini` /
`solution`). Records store the changed files per attempt (`files`) and `tool_calls` (tool name with the file name or
grep pattern), read from `--output-format stream-json`, which every agent call now uses.

Understand tasks (a task with `base`, docs/notes/understand.md §2.4) are project tasks on the compiler itself. `base`
holds `<commit> <tree id>`; the agent gets that commit's `compiler/`, `lib/` and `SPEC.md`, and `check` runs the
compiler built from it (cached in `~/.cache/zontan-bench`, `ZT_BENCH_CACHE`), then its seed on the changed modules. A
task directory also holds `task.md` and either `answers` (accepted `<module>.<function>` names, two tries) or the hidden
cases: `cases/` mirrors `tests/` in its form after the change, `test_modules/` is copied into `compiler/`, `regression`
lists base case paths such as `tests/native/depth_equal.zt`. The grader runs those and every error fixture with the
compiler built from the agent's `compiler/` (`run_cases.zt`). An episode stops at 150 turns (`capped`); a run needs
`--max-cost <USD>` and starts no new episode past it, counting the episodes already in `--out`; episodes already running
finish, so a run can end above it by up to `--jobs` episodes. A tool call outside the working copy is recorded with its
full path: look for one before trusting a result. `--doc-files` is the
tool-on arm.

Tasks 045-052 are the eight understand tasks of the note's §2.2: 045 and 046 bug fixes (0263b4bd, 88bb0cb0), 047 and
048 features (90956f7c, 1036da6e), 049 and 050 API changes of `diag.make_error` and `diag.with_fix` (their reference is
`reference.patch`, written for the task), 051 and 052 find the cause (811e0bb8, c9e94db4). A task's `reference` file
names the commit whose `compiler/` change is the reference; each base has a local tag `understand/<task>-base`, not
pushed. `uv run --python 3.11 python bench/understand_check.py bench/tasks/<task>...` checks a task: the new compiler
checks the base tree, the base compiler and seed check it with the reference applied, grading the base fails and
grading the reference passes (answer tasks: the accepted function exists in the base). It takes 1-2 minutes per task.

`--spec <file>` gives Zontan agents another specification instead of `SPEC.md`, for ablations; Zontan records store it as
`spec`. `ablations/` holds the variants that were measured. With pass rate saturated, compare mean thinking tokens of
`--languages zontan --model small --effort low` runs (the largest and cheapest signal; run to run noise of the
27-episode mean is up to 8%, so rerun the baseline when a result is close):

| Results file | Specification | Zontan thinking |
|---|---|---|
| `run7-small-low-base` | `SPEC.md` without §13 | 6299 |
| `run7-small-low-trimmed` | `ablations/trimmed.md`: without §10-§12 | 6606 |
| `run7-small-low-idioms` | `ablations/idioms.md`: with the §13 example, now in `SPEC.md` | 5330 |
| `run8-small-low-rust-diff` | `ablations/rust-diff.md`: `SPEC.md` plus a §0 "differences from Rust" list | 5433 |
| `run9-small-low-two-examples` | `ablations/two-examples.md`: `SPEC.md` plus a second §13 module (index loop, field updates, effects) | 5552 |
| `run10-small-low-shadowing` | `ablations/shadowing.md`: §4 allows shadowing (compiler changed too), now in `SPEC.md` | 4823 |
| `run11-small-low-spec` | `SPEC.md` before shadowing, rerun of `run7-small-low-idioms` | 5768 |
| `run12-small-low-tuples` | `ablations/tuples.md`: `SPEC.md` plus tuples (compiler supports them; used in 5/27 episodes) | 4852 |
| `run13-small-low-nested-strings` | `ablations/nested-strings.md`: string literals allowed inside interpolation (compiler changed too; used in ~7/27 episodes), now in `SPEC.md` | 4777 |
| `run14-small-low-no-e0202` | `ablations/no-e0202.md`: locals may reuse module function names (compiler accepts it; used in 0/27 episodes), not adopted | 4939 |
| `run18-small-low-dollar-interp` | `SPEC.md` with `"${expr}"` interpolation (001-009; the file also covers 010-012, 36/36 passed) | 4956 |

Edit tasks (`010-calc-extend`, `011-ledger-extend`, both languages, Small low): `run15-small-low-edit-tasks` passed 6/6
in both at 1.00 iterations; Zontan thinking 3929 vs Python 1185 (3.3x, against about 6x when writing from scratch).

`012-tiny-interp` (a ~450 line Zontan interpreter for a small imperative language, Small low, 5 runs each):
`run16-small-low-tiny-interp` passed 5/5 in both; Zontan 1.40 iterations vs Python 1.20, thinking 55962 vs 16032 (3.5x).
Both failed Zontan attempts were `check` errors from writing `"{"` and `"}"` as brace tokens, which lex as string
interpolation. Interpolation is now `"${expr}"` (braces are plain characters), and a broken string (E0002, E0004)
reports only lexer diagnostics instead of a parser cascade: `run17-small-low-dollar-interp-012` (Zontan, 5 runs) passed
5/5 at 1.20 iterations with no `check` failure (the one retry was a step-count bug), but thinking only moved to 53213,
so the brace bug was not where the thinking goes.

Strict Python subset (`ablations/pysub.md`, Small low): does Zontan's thinking cost come from unfamiliar syntax or from
its rules? `run19-small-low-pysub-012` (5 runs) and `run20-small-low-pysub-python` (all tasks, 3 runs, pysub and Python
side by side) passed 36/36 at 1.00 iterations in both, and every final pysub solution followed every linted rule. Mean
thinking: 001-009 pysub 5445, Zontan 4956 (`run18`), Python 960; 012 pysub 42647, Zontan 49937, Python 16577. The edit
tasks cost pysub most (010: 11811 vs Zontan 3203) because their Python starters break the rules and get rewritten. The
rules on familiar Python syntax cost about as much as Zontan does, so the cost is the rules themselves (value semantics,
errors as values, enums as unions, effects, contracts, full annotations), not the syntax; Zontan's syntax stays.

Which rules cost the thinking: `--pysub-spec <file>` swaps the pysub rules (records store it as `spec`). Each
`ablations/pysub-<variant>.md` removes one rule group; pysub only, 001-009 and 012, 3 runs each, Small low, all passed
with 0 errors. Change against the rerun baseline `run27-small-low-pysub-rebase` (001-009 5249, 012 40695):

| Results file | Rule removed | 001-009 | 012 |
|---|---|---|---|
| `run21`, `run29` `-exceptions` | errors as values: exceptions instead of `Ok`/`Err` | 3535 (-33%) | 29039 (-29%) |
| `run28-small-low-pysub-checked` | as exceptions, but every raising function declares `@raises(...)` | 4139 (-21%) | 39205 (-4%) |
| `run23-small-low-pysub-no-effects` | `@uses` effects | 4261 (-19%) | 38328 (-6%) |
| `run22-small-low-pysub-mutation` | value semantics for lists and dicts | 4544 (-13%) | 36414 (-11%) |
| `run25-small-low-pysub-plain-classes` | frozen dataclasses, union enums, exhaustive `match` | 4540 (-13%) | 38471 (-5%) |
| `run26-small-low-pysub-optional-annotations` | mandatory annotations | 4665 (-11%) | 38185 (-6%) |
| `run24-small-low-pysub-no-contracts` | `assert` contracts | 4749 (-10%) | 35881 (-12%) |

Errors as values cost most, and most of it is propagation: the baseline's 012 solutions hold about 58
`isinstance(r, Err)` checks each, against 3 with exceptions. Checked exceptions (propagation free, failure declared,
which is what Zontan's `Result` plus `?` gives) keep two thirds of the gain on 001-009 and almost none on 012, so Zontan
already has the cheap form of this rule and keeps it. The other rules each cost 5-19%, about the same size as the noise
on 012.

Do the pysub costs transfer to Zontan? Zontan tasks barely touch effects (3 of 30 solutions write `uses`), so the
`@uses` cost could be reading the rule rather than following it. `ablations/no-effects-section.md` cuts SPEC §7 to
one line while the checker still enforces it (E0300 carries the fix). Run in parallel with a fresh baseline, 3 runs,
all passed, 0 errors:

| Results file | Spec | 001-009 | 012 |
|---|---|---|---|
| `run30-small-low-lang-rebase` | SPEC.md | 4582 | 51834 |
| `run31-small-low-no-effects-section` | §7 cut to one line | 4991 (+9%) | 58135 (+12%) |

No gain: shorter spec text does not buy thinking, so effects stay as specified and effect inference is not built.
The other pysub candidates do not transfer either: Zontan contracts are optional and no Zontan solution in run17/18 writes
`requires` or `ensures`, and Zontan's value semantics has no aliasing to reason about (pysub's cost is deciding whether
a list may be appended to in place), only the `xs = xs.push(x)` form.

Do the small rules add up? `ablations/pysub-result-only.md` removes effects, value semantics, plain classes, mandatory
annotations and contracts at once and keeps errors as values. Run beside a fresh pysub baseline, 3 runs, all passed:

| Results file | Spec | 001-009 | 012 |
|---|---|---|---|
| `run32-small-low-pysub-rebase` | pysub | 4829 | 42382 |
| `run33-small-low-pysub-result-only` | errors as values only | 3424 (-29%) | 27091 (-36%) |

Together they save as much as dropping errors as values alone (`run21` 3590 / 30149), although run33's 012 solutions
still hold about 57 `isinstance(r, Err)` checks each: each small rule sits inside the noise, their sum does not. So
one-rule probes are too weak to clear a rule in Zontan; the next Zontan probe must relax several rules together. pysub's
rules are checked only after the agent finishes, so its agents verify them by hand, while Zontan's checker reports them
with fixes; the Zontan gain may be smaller.

Signatures and effects only on the public interface (`ablations/pysub-signatures-effects.md`: helpers may drop
annotations and never declare `@uses`), the two rules Zontan could relax for non-`pub` functions, against three pysub
baselines (run27, run32, `run34-small-low-pysub-rebase`: mean 5198 / 39952, range 4829-5515 / 36779-42382):
`run35-small-low-pysub-signatures-effects` 4230 (-19%) / 31956 (-20%), all passed. Its agents still annotated 339 of
373 top-level functions and wrote `@uses` only in 005, so the saving is not in writing less.

Zontan agents also run without tools (`--tools ""`) and must get the rules right before the checker sees the code, so
effect inference was built: a non-`pub` function other than `main` needs no `uses` and gets the effects of its callees
(fixed point in `infer_private_effects`, compiler/check.zt); E0300 is reported only on `pub` functions, `main` and
tests. With SPEC §7 rewritten to say so, two Zontan probes (`run36`, `run37-small-low-effect-inference`, 60/60 passed)
gave 4879 on 001-009 (baselines run30 4582, run18 4956) and 55195 on 012 (51834, 49937): no gain. SPEC §7 is back to
the original text; the checker keeps the inference, as it only accepts more programs. Signature inference for
non-`pub` functions is not built: effects were the larger half of the pysub gain and did not transfer.

Can the agent offload verification to the checker? The harness agents ran with no tools, so they had to verify every
rule in their heads before answering. `--check-tool` and `--draft-first`, Small low, 001-009 and 012, 3 runs unless
noted, all 30/30 passed at 1.00-1.04 iterations, mean thinking (Python no-tool baseline is run20):

| Results files | Setting | Zontan 001-009 | Zontan 012 | Python 001-009 | Python 012 |
|---|---|---|---|---|---|
| run30, `run41-small-low-lang-012-no-tool` (5 runs), run20 | neither | 4582 | 52517 | 960 | 16577 |
| `run38`, `run42` (012, 5 more runs), `run39` | tool | 4540 (-1%) | 41577 (-21%, 8 runs) | 995 | 14658 |
| `run43`, `run45` `-draft-first-no-tool` | draft-first | 4250 (-7%) | 43806 (-17%) | 860 | 13227 |
| `run40-small-low-lang-draft-first`, `run44` | both | 3323 (-27%) | 34294 (-35%) | 826 (-14%) | 10486 (-37%) |

The 012 runs with the tool (38074-46693) and without (50025-56396 in run41) barely overlap. Every Zontan episode with
the tool called it exactly once, on its final draft, and all 65 Zontan drafts it saw were clean; Python agents called it
once on 012 and less elsewhere (0.2-0.9 calls per episode), and all 34 Python drafts were clean too. So the agents do not lean on the
diagnostics: having a checker in reach, and being told to trust it, lets them stop re-verifying a draft they would
have written correctly anyway. The two together cut Zontan's small-task thinking twice as much as Python's (Zontan/Python
4.8x to 4.0x); on 012 both fall about a third. Better fix-its would not show here, since the checker never fired.
Both settings are the harness default from here on, because a real agent has a checker; compare new probes against
baselines run with them.

Probes under the defaults (Small low, 3 runs, all 30/30 at 1.00 iterations, mean thinking):

| Results files | Setting | Zontan 001-009 | Zontan 012 | Python 001-009 | Python 012 |
|---|---|---|---|---|---|
| `run40`, `run44` | defaults | 3323 | 34294 | 826 | 10486 |
| `run46-small-low-lang-defaults`, `run47-small-low-python-defaults` | defaults again | 3210 | 38319 | 908 | 12247 |
| `run48-small-low-effect-inference-defaults` | `ablations/effect-inference.md` | 3467 | 37077 | | |
| `run49-small-low-lang-check-first`, `run50-small-low-python-check-first` | `--check-first` | 3426 | 36676 | 659 | 10763 |

The two default runs differ by 3-12%, so that is the noise. Effect inference (SPEC §7: only `pub` functions and
`main` declare `uses`) gives nothing even with the checker in reach, and the code shows why: none of the 265 private
functions in run46 declares `uses`, the agents keep effects in `main`, so the rule costs nothing on these tasks.
`--check-first` (one more sentence: call `check` on the first draft before reviewing it yourself) did not change
behaviour: still exactly one check per episode, on a clean draft, and no change in Zontan thinking. The remaining Zontan
thinking is spent before the first draft is written, so it is planning against the language, not re-verifying a draft.
Zontan/Python stays about 3.5x on 001-009 and 3.1x on 012. `--check-first` stays off.

What is that planning about? Comparing the final code of run46/49 (Zontan) with run47/50 (Python): Zontan solutions are
35-70% longer. The largest structural difference is state. Python writes `class Parser` with `self.i += 1` and an
`Interp` that changes `self` about 41 times on 012; Zontan has no shared mutable state, so its parsers pass the
position in and return it inside a carrier struct (`Parsed[T] { expr, next }`), and its interpreters pass
`fs, env, st` through every function and return `Got[T]` / `Fail` records. Half of the 006 functions, 5.7 of 13 on 009
and 27 of 48 on 012 thread state this way. The rest is smaller: helpers for missing conveniences (`column_index` for
`list.index`, `tok_at`, `is_sym_at`), `sort_by` taking `less` instead of a key. Thinking does not track threading
alone, though: 007 threads nothing, is almost line-for-line the Python, and still costs 2.8x.

Earlier pysub probes never allowed what Zontan lacks: `pysub-mutation` kept dataclasses frozen. `ablations/pysub-mut-params.md`
adds one exception to value semantics, an `inout`-style parameter: a function taking `p: Mut[State]` (a plain
dataclass) may change its fields and the lists and dicts they hold, and the caller sees the change. Small low,
defaults, pysub, all passed, 0 errors:

| Results files | Spec | 001-009 | 006 | 009 | 012 |
|---|---|---|---|---|---|
| `run51-small-low-pysub-defaults` + `run53-...-012-defaults` (5 more 012 runs) | pysub | 3759 | 7585 | 4116 | 29790 (26457-34583, 8 runs) |
| `run52-small-low-pysub-mut-params` + `run54-...-012-mut-params` | `Mut` params | 3891 | 7648 | 4654 | 24142 (20711-26829, 8 runs) |

Every 012 solution used `Mut` (8/8, also 3/3 on 006 and 2/3 on 009). 012 falls 19% with barely overlapping ranges;
006, 009 and the small tasks do not move. The gain is on the large stateful program, which is also where Zontan's
absolute gap to Python is (about 26000 of the thinking tokens on 012 against about 2500 per small task).

Zontan now has the same construct: `fn advance(p: mut Parser)`, called `advance(mut p)` or `p.advance()` (SPEC §4,
copy-in/copy-out, value semantics kept). Probe against `ablations/no-mut-params.md` (SPEC.md without the `mut`
text, same binary), Small low, defaults, Zontan, all passed:

| Results files | Spec | 001-009 | 006 | 012 |
|---|---|---|---|---|
| `run57-small-low-lang-no-mut-params` + `run58-...-012-no-mut-params` (5 more 012 runs) | no `mut` | 3363 | 7747 | 37995 (30364-45183, 8 runs) |
| `run55-small-low-lang-mut-params` + `run56-...-012-mut-params` | SPEC.md | 3275 | 7076 | 29900 (23210-35424, 8 runs) |

Every 012 solution used `mut` params (8/8, about 23 `mut` parameters and 80 `mut` arguments each, also 3/3 on 006);
the baseline never did, although E0234 now mentions `mut T`. 012 falls 21% (earlier 012 baselines: 34294, 38319),
as in the pysub simulation; the small tasks do not move. Adopted into SPEC.md.

The structure comparison on run55/56 vs run47 then showed the next most common workaround: 7 of 8 Zontan 012 solutions
keep variables in a `List[Binding]` and replace one with a `set_at` helper (`take(xs, i) + [b] + drop(xs, i + 1)`)
plus a hand-written backwards `find_index`, where Python writes `scope[name] = v`. The toolchain now accepts item
assignment: `xs[i] = e`, `m[k] = e` (adds or replaces), nested targets such as `st.vars[i].value += 1`, and `m[k]`
reads (abort when the key is missing). `mut` arguments stay variables and fields. Probe against SPEC.md on the same
binary (`ablations/index-assign.md` adds three lines to §5/§6), Small low, defaults, Zontan, all passed at 1.00:

| Results files | Spec | 001-009 | 006 | 007 | 012 |
|---|---|---|---|---|---|
| `run61-small-low-lang-rebase` + `run62-...-012-rebase` (5 more 012 runs) | SPEC.md | 3078 | 6887 | 5299 | 30027 (24556-33925, 8 runs) |
| `run59-small-low-lang-index-assign` + `run60-...-012-index-assign` | item assignment | 3211 | 7279 | 6292 | 29692 (26994-31590, 8 runs) |

7 of 8 012 solutions used item assignment and the splice helpers disappeared (7/8 -> 0/8), yet 012 code length
(698 vs 685 lines) and thinking did not move. Not adopted into SPEC.md at the time; the toolchain kept it as an
undocumented superset. Since 2026-11-16 SPEC.md documents it (§5), because the native backend's in-place updates
(`bench/perf`, `tests/native`) are written with it, and §14 uses it instead of `take(i).push(v) + drop(i + 1)`. Lesson: removing a helper the agent would write anyway does not reduce planning; only `mut`
params, which change how the whole program is shaped, did.

Does the §13 example need to show `mut`? `ablations/mut-example.md` replaces the `Tree` part of §13 with a parser
over a `Cursor { chars, pos }` that uses `mut` params, `c.expect("(")?` and `parse_node(mut c)?`. Small low, Zontan,
all passed at 1.00, 012 only (thinking):

| Results files | Spec | 001-009 | 012 |
|---|---|---|---|
| `run63-...-mut-example` + `run64` | `mut` example | 3102 | 28114 (8 runs) |
| `run71` + `run72` `-012-mut-example` | `mut` example | | 29416 (8 runs) |
| `run65-...-rebase2` + `run66` | SPEC.md | 3280 | 31091 (8 runs) |
| `run73` + `run74` `-012-rebase3` | SPEC.md | | 28329 (8 runs) |

The first round looked like -8%; the replication reversed it. Pooled: 28765 (16 runs) vs 29816 (24 runs with
run61/62), -3.5%, Mann-Whitney z 1.35. Not adopted. The three SPEC.md batches (30027, 31091, 28329) put the noise of
an 8-run 012 mean at about +-5%.

Is the 500-line spec itself the cost? Harness `--python-spec <file>` appends a reference to the Python prompt.
`ablations/python-reference.md` is a neutral Python 3.11 reference with the same sections and length as SPEC.md
(24467 vs 24306 characters, no rules added, the §13 playlist example ported). Small low, Python, all passed at 1.00:
`run67-small-low-python-reference` + `run68-...-012-reference` 911 / 12783 (8 runs) vs
`run69-small-low-python-rebase` + `run70-...-012-rebase` 859 / 12224 (8 runs). A long spec in the prompt costs at
most a few percent: Zontan's gap is the language, not the prompt.

What still differs on 012: Python solutions (about 520 lines) keep the AST in untyped tuples and use exceptions for
both errors and Tiny's `return` (`class _Return(Exception)`); Zontan solutions (about 730 lines) declare
`Expr`/`Stmt`/`Val` enums, return `Result` from 24-41 functions with 61-71 `?`, and thread a `Flow` enum for
`return`. The pysub table above showed the error rule as the largest single cost, and that declaring failure
(`@raises` everywhere) cost nearly as much on 012 as the `Ok`/`Err` boilerplate.

Rerun of the declaration question, with a lang-like middle variant (`ablations/pysub-checked-public.md`: only the
public interface declares `@raises`, helpers raise freely). Small low, pysub, all passed (iterations 1.03):

| Results files | Errors | 001-009 | 006 | 012 |
|---|---|---|---|---|
| `run77-small-low-pysub-checked` + `run78-...-012-checked` | `@raises` on every raising function (25 per 012 solution) | 3002 | 5143 | 27680 (8 runs) |
| `run75-small-low-pysub-checked-public` + `run76-...-012-checked-public` | `@raises` on the interface only | 3040 | 6397 | 27518 (8 runs) |
| `run79-small-low-pysub-exceptions` + `run80-...-012-exceptions` | unchecked exceptions | 2631 | 4662 | 25474 (8 runs) |

The earlier 012 gap between checked (39205) and unchecked (29039) exceptions does not reproduce: the three are within
8% of each other, and solution length is the same (724-775 lines). Declaring failure is not a lever, so inferred or
unchecked failure is not worth building into Zontan. All three still cost about twice Python (12224) with Python syntax
and exceptions, so the remaining 012 gap lies in the other pysub rules together (annotations, frozen dataclasses
without methods, value semantics, effects, contracts, exhaustive `match`), which one-rule probes cannot separate
from noise.

Bisect of those rules, all on top of `ablations/pysub-exceptions.md`. Small low, pysub, all passed (0/35 failed per
variant, iterations 1.00-1.09); each row is `--runs 3` on 001-009 + 012 plus `--runs 5` on 012:

| Results files | Rules dropped | 001-009 | 012 |
|---|---|---|---|
| `run79`/`run80` + `run85`/`run86` `-exceptions(-rebase)` | none | 2746 | 26036 (16 runs) |
| `run81-small-low-pysub-exc-no-sig` + `run82` | annotations, effects, contracts | 2281 | 23069 (8 runs) |
| `run83-small-low-pysub-exc-no-data` + `run84` + `run91` (8 more 012) | frozen dataclasses, no methods/classes, value semantics | 2478 | 18646 (16 runs) |
| `run87-small-low-pysub-exc-methods` + `run88` | no methods only (frozen dataclasses may have non-mutating methods) | 2771 | 26741 (8 runs) |
| `run89-small-low-pysub-exc-mutation` + `run90` + `run94` (8 more 012) | value semantics only (mutable dataclasses, any function mutates anything, no methods) | 2692 | 18292 (16 runs) |
| `run92-small-low-pysub-exc-mut-params` + `run93` + `run97` (8 more 012) | value semantics except `Mut[T]` params (Zontan's model) | 2657 | 21900 (16 runs) |
| `run95-small-low-pysub-exc-mut-marker` + `run96` | as mutation, but a mutated parameter must be annotated `Mut[T]` | 2624 | 21623 (8 runs) |

The data half carries the 012 gap, and inside it only mutation matters: free mutation alone gives the full -30%
(replicated), methods alone nothing. No variant moves 001-009 beyond noise. Allowing mutation through declared
`Mut[T]` parameters cuts 26036 to 21808 (24 runs pooled, Mann-Whitney z 3.6); dropping the declaration cuts it again
to 18292 (z 4.0). Frozen dataclasses and the "caller holds the state in its own variable" rule cost nothing
(mut-marker 21623 vs mut-params 21900). The final code of the marked and unmarked variants is the same program
(about 750 vs 727 lines, 54 vs 51 functions, same parser/machine state structs, 27 `Mut[` annotations): the 16% is
planning spent on deciding and declaring which parameters change. Zontan's `p: mut T` + `mut x` at the call site +
`let mut` is the marked model, so the candidate relaxation is inferred inout parameters.

Inferred inout parameters in Zontan (`ablations/inferred-inout.md`: a parameter changed through a field or passed on to
one that changes it is inout, no `mut` anywhere, every `let` reassignable), probed against `SPEC.md` on the same
binary. Small low, Zontan, all passed (0/35 each):

| Results files | Spec | 001-009 | 012 |
|---|---|---|---|
| `run98-small-low-lang-inferred-inout` + `run99` | inferred inout | 3436 | 32178 (8 runs) |
| `run100-small-low-lang-rebase` + `run101` | `SPEC.md` (marked `mut`) | 3003 | 30789 (8 runs) |

Agents took the new rule fully (0 `mut` in all 8 inferred 012 solutions vs ~22 `mut` params, ~75 `mut` args and ~25
`let mut` per baseline solution, same code length), yet 012 thinking did not drop (+4.5%, z 1.1). The pysub -16% for
dropping `Mut[T]` does not transfer: Zontan's marked model is already cheap. Not adopted into `SPEC.md`; the toolchain
kept inference as an undocumented superset until 2026-11-16; it is now removed, because it let a function whose
signature says `p: Parser` change its caller's variable. The checker enforces §4 as written: `let mut` to assign, `mut x`
at the call (E0245), no assignment through a non-`mut` parameter (E0234).

## Harder tasks

Pass rate is saturated on 001-012, so two tasks with many hidden edge cases try to make agents fail:
`013-tiny-arrays` (012's interpreter plus shared arrays, `break`/`continue`; starters given) and `014-spreadsheet`
(write from scratch: formula parser, six error codes, ranges, cycles; 17 test groups over 45 sheets). Small low,
defaults, 5 runs each:

| Results files | Language | 013 passed / iterations / thinking | 014 passed / iterations / thinking |
|---|---|---|---|
| `run102-small-low-lang-013-014` | Zontan | 5/5, 1.00, 22139 | 5/5, 1.20, 24944 |
| `run103-small-low-python-013-014` | Python | 5/5, 1.00, 8408 | 5/5, 1.00, 10233 |

Still saturated: the one retry (Zontan 014) was a missed `#PARSE!` case, fixed on the next attempt. Thinking is 2.6x
(013) and 2.4x (014) Python's, below the 3-3.5x of 012 and the small tasks.

`015-assembler` (write from scratch: an 8-bit assembler and VM with code and data labels, flags, a stack, a step
limit, and eight ordered error checks per line where the lowest erroneous line wins; 16 test groups, about 230
programs; generated by `2026-11-15-gen015.py`, both references cross-checked on 6100 random
programs) has many interacting rules instead of more cases on a small spec. Small low, defaults, 5 runs each:

| Results files | Language | passed | first-attempt passes | iterations | thinking |
|---|---|---|---|---|---|
| `run104-small-low-lang-015` | Zontan | 5/5 | 2/5 | 1.60 | 52784 |
| `run105-small-low-python-015` | Python | 5/5 | 2/5 | 1.60 | 21404 |

The first task where first attempts fail often. Every failure was a misread rule, not a language error (no `check`
failure): a name in a `.byte` reported as `label` instead of `operand` (step 6 before step 8, 2 Zontan runs), `[-1]`
not a `range` error, a numeric or label edge case, or an empty source reported as an error. All were fixed on the
next attempt, so pass rate within 5 iterations stays saturated; first-attempt pass rate (`--max-iterations 1`) is the
measure that discriminates, but it is the same in both languages here and 5 runs cannot separate them.

First attempts only (`--max-iterations 1`), Small low, 15 runs each:

| Results files | Language | first-attempt passes | thinking (passed / failed) |
|---|---|---|---|
| `run106-small-low-lang-015-first` | Zontan | 7/15 | 48827 (48892 / 48770) |
| `run107-small-low-python-015-first` | Python | 8/15 | 22062 (21207 / 23039) |

Same failure rate (one run apart, far inside the noise of 15 runs) and the same failures: `.byte x` reported as
`label` instead of `operand` (5 Zontan, 4 Python runs), plus single misreads in each language (spaces inside `[ r0 ]`,
negative immediates not wrapped, `[-1]` not a `range` error; `0X1` accepted, data labels resolved too early, `r0:` as a
label). No failure was a `check` error or a wrong stdlib assumption. Zontan has no bitwise operators, so all 15 Zontan
solutions built `and`/`or`/`xor` from `% 2` loops; none failed there, but it is planning Python does not need. On a
spec-heavy task the language does not cost correctness, only thinking (2.2x), and thinking does not predict passing.

Bitwise builtins: the toolchain now has `band`, `bor`, `bxor`, `shl`, `shr` on Int (arithmetic `shr`; a shift amount
outside 0..63 or a `shl` that loses bits aborts). Ablation `bench/ablations/bitwise.md` (SPEC.md plus the five names)
against SPEC.md, same binary, Small low, defaults, 8 runs each:

| Results files | Spec | passed | first-attempt passes | iterations | thinking |
|---|---|---|---|---|---|
| `run108-small-low-lang-015-bitwise` | bitwise.md | 8/8 | 4/8 | 1.50 | 49326 |
| `run109-small-low-lang-015-baseline` | SPEC.md | 8/8 | 5/8 | 1.38 | 49034 |

All 8 ablation solutions used `band`/`bor`/`bxor` (shifts by one stayed `* 2` and `/ 2`) and dropped the `% 2` loops;
all baseline solutions kept them. Thinking is unchanged and every retry in both was a misread rule (`tests` stage).
`run110-small-low-lang-001-009-bitwise`: 9/9 at 1.00, thinking 3053 (no regression). Not adopted into SPEC.md at the time; since
2026-11-16 §9 lists them, because they are prelude names either way. The five names are now prelude names, so a user `fn shl` is E0203; none of
the 23 Zontan 015 solutions so far defined one.

`016-calc-cond` (edit task: add `c ? a : b` to a ~450 line Calc pipeline of tokenizer, parser, checker, unused-variable
pass, constant folder, printer with minimal parentheses, and evaluator; generated by
`2026-11-15-gen016.py`, 9 test groups, 185 programs; both references agree on 12000 fuzz programs,
and so do both starters on programs without `?`) tests the reason Zontan exists: a change that must reach every
dispatch site over an AST enum. The Python starter's `isinstance` chains fall through silently in `check_expr`,
`reads`, `zero_divisions`, `fold` and `level` and raise in `show` and `evaluate`; the Zontan starter's `match`es are
exhaustive in `check_expr`, `reads`, `fold_expr`, `show` and `evaluate` (adding the variant gives five E0239s) and end
in `_ =>` in `zero_divisions` and `level`. Dropping the conditional from any one site of the Python reference fails 2-6
of the 9 groups. First attempts only, Small low, 15 runs each:

| Results files | Language | first-attempt passes | thinking | drafts the checker rejected |
|---|---|---|---|---|
| `run111-small-low-lang-016-first` | Zontan | 15/15 | 6909 | 9/15 (diagnostics not recorded) |
| `run113-small-low-lang-016-first-reports` | Zontan | 15/15 | 6827 | 4/15, all E0100 |
| `run114-small-low-lang-016-contextual-test` | Zontan, `test` contextual | 15/15 | 6458 | 1/15, E0203 (`sum`) |
| `run112-small-low-python-016-first` | Python | 15/15 | 2742 | 0/15 |

No agent in either language missed a site, so the exhaustive `match` had nothing to catch: in run113 (records now
carry `check_reports`, the report of every rejected `check` call) no draft got an E0239. Every rejected draft named
the conditional's field or variable `test`, a Zontan keyword; the checker caught it and the agent renamed it. On a
450-line starter the agents read every function and add the arm by hand, in both languages; Zontan costs 2.5x the
thinking. The silent-default bug class this task was built to expose does not occur at this size.

Since run114 `test` is a keyword only at item level (SPEC §2); elsewhere it is an ordinary name. On the same probe the
rejected drafts fell from 4/15 to 1/15 (a function named `sum`, a prelude name) and thinking from 6827 to 6458, within
run-to-run noise.

`017-mini-cond` scales the same edit up: add `c ? a : b` to Mini, a ~1200 line pipeline (functions, block scopes,
`if`/`while`, 13 operators, checker, unused variable/parameter/function and recursion warnings, purity, unreachable
code, `same operands`, effect-aware simplification, folding, printer, interpreter with step and call-depth limits,
statistics). 13 functions walk `Expr`; task.md names only the new grammar, value, folding and printing rules and says
every other analysis looks into all three subexpressions. The Zontan starter's `match`es are exhaustive in 12 of them
(adding the variant gives 12 E0239s) and end in `_ =>` in `level`; the Python `isinstance` chains fall through silently
in 11 and raise in `show` and `evaluate`. Generated by `2026-11-16-gen017.py` (13 groups, 182
programs; dropping the conditional from any one walker of `reference.py` fails 1-11 groups; both references agree on
8000 fuzz programs, both starters on 2000 programs without `?`). First attempts only, Small low, 15 runs each:

| Results files | Language | first-attempt passes | thinking | drafts the checker rejected |
|---|---|---|---|---|
| `run115-small-low-lang-017-first` | Zontan | 15/15 | 10758 | 0/15 |
| `run116-small-low-python-017-first` | Python | 13/15 | 5949 | 0/15 |

Again no agent missed a walker in either language, and no Zontan draft got an E0239: the Zontan agents added all 12 arms
(and `level`) before the first `check`. The two Python failures were not silent defaults: one solution made `fold` a
method taking the warnings list but left `fold_condition` calling the old one-argument `fold`, so conditionals inside
`if`/`while` conditions lost their `constant condition` warnings (a stale call site; in Zontan the changed signature
would be an arity error), and one parsed `if`/`while` conditions without the conditional on purpose (a misread rule).
13/15 vs 15/15 is far from significant (Fisher p 0.48). Zontan costs 1.8x Python's thinking here (2.5x on 016). At
1200 lines the exhaustive `match` still has nothing to catch.

`018-mini-modules` is 017 split into 14 modules (1567 Zontan lines, 1334 Python: `nodes`, `lexer`, `parsing`, `walk`,
`checks`, `usage`, `callgraph`, `lint`, `arith`, `optimize`, `printing`, `machine`, `stats` and the entry `mini.zt` /
`solution.py`; splitter `2026-11-16-split018.py`), run as a project task: the prompt shows no code,
and the agent must find the 13 walkers itself with file tools. Adding `Cond` to the Zontan starter gives 12 E0239s in 8
modules. Same tests as 017. First attempts only, Small low, 15 runs each:

| Results files | Language | first-attempt passes | thinking | drafts the checker rejected | files read |
|---|---|---|---|---|---|
| `run117-small-low-lang-018-first` | Zontan | 14/15 | 10473 | 0/15 | all 14 in 15/15 runs |
| `run118-small-low-python-018-first` | Python | 14/15 | 8381 | 0/15 | all 14 in 15/15 runs |

Every agent in both languages read every module before editing (Python agents grepped once in 4 runs), so the partial
view never happened: at about 1500 lines reading everything is cheap. No Zontan draft got an E0239. Both failures were misread
rules: Zontan dropped the `constant condition` warning of a conditional inside a condition that is itself folded
(`(1 ? 0 : 1) ? 7 : 8`), Python parsed `if`/`while` conditions without the conditional (as in 017). Zontan costs 1.25x
Python's thinking here, the smallest gap so far (reading files costs both languages the same).

## Patterns section (§14)

018's small gap suggested that existing code to copy cuts planning. `ablations/cookbook.md` (now `SPEC.md`) adds
§14: one checked module showing the standard shapes of stateful code under value semantics (cursor passed `mut`,
machine struct, `Flow` enum for early exit, partial results after `?`, keyed state in a `Map`, nested scopes as a
stack of maps, updating one record, accumulation, tree walks). Small low, Zontan, all passed; each pair ran
concurrently on the same binary:

| Results files | Spec | Task | thinking | change | Mann-Whitney z |
|---|---|---|---|---|---|
| `run119-small-low-lang-012-cookbook` vs `run120-...-012-rebase` | §14 vs SPEC.md | 012 | 27473 vs 30064 (16 runs each) | -8.6% | -2.19 |
| `run123-small-low-lang-012-cookbook` vs `run124-...-012-rebase` | §14 vs SPEC.md | 012 | 27987 vs 32925 (8 runs each) | -15.0% | -1.68 |
| pooled 012 | | 012 | 27644 vs 31018 (24 runs each) | -10.9% | -2.74 |
| `run121-small-low-lang-014-cookbook` vs `run122-...-014-rebase` | §14 vs SPEC.md | 014 | 23010 vs 25230 (8 runs each) | -8.8% | -1.47 |

Agents took the pattern: 16/16 run119 solutions keep scopes as `List[Map[Str, ...]]`, against 0/16 in run120. The
012 effect replicated (unlike `mut-example`), and 014, a spreadsheet with no scopes, moved the same way, so §14 helps
beyond the one pattern 012 needs. Adopted into SPEC.md. Lesson: a whole module of reusable shapes cuts planning where
one changed example did not; 001-009 were not rerun with §14.

Every episode appends one JSON line to `bench/results/<timestamp>-<model>.jsonl`: task, language, run, model, effort,
`passed`, `iterations`, `stages` (per attempt: `no_code`, `check`, `tests`, `timeout`, `crash` or `passed`), `usage`
(input, cache write, cache read, output tokens, and the thinking tokens included in the output), `agent_seconds`,
`wall_seconds`, `stop_reason`, and `attempts` with the code and feedback of each attempt. The summary table reports per
task and language the pass count, mean iterations of passing runs, mean total input tokens, mean output tokens, mean
thinking tokens (`-` for records written before they were measured) and mean wall time. Solutions run unsandboxed on the
local machine with a 60 second timeout.


## Program tasks

Tasks 019-023 and 029-030 are program-shaped: a language-neutral `task.md`, hidden black-box tests in `cases.py` (arguments,
stdin, files, stdout, exit code, HTTP status; `check()` for the two server tasks) and reference programs in Zontan, Go
and Python. The harness builds the agent's single file (`main.zt`, `main.go`, `main.py`) in a fresh temp directory and
runs the tests against the binary or script, so any language is graded the same way; add a language by giving it
`program_command`. Conventions: exit 0 ok, 1 data or runtime error with `error:` on stderr, 2 usage error with `usage:`.

| Task | Shape |
|---|---|
| 019-orders-report | CLI over a directory of JSON files, validation, aggregation |
| 020-log-stats | stdin log statistics, percentiles |
| 021-http-fetch | HTTP client with retries against a fixture server |
| 022-kv-server | in-memory HTTP server (single-process accept loop) |
| 023-batch-sim | parallel work, `--workers` |
| 029-chat-hub | TCP line chat, many clients, a silent client must not stall the others |
| 030-job-queue | HTTP job queue, `<workers>` run in parallel, held requests (`?wait=`) |

`--languages go` is for program tasks only (check tool = `go vet`). `--spec-in-file` gives Zontan agents `SPEC.md` as a
file read with `Read`, `Glob` and `Grep` instead of in the system prompt (records carry `spec_in_file`). `--docs
{core,all,tool}` (Zontan; default `core`) chooses the documentation: `core` = `SPEC.md` in the prompt plus a `doc`
tool on the checker's MCP server that runs `zontan doc <topic>`, `all` = the output of `zontan doc all` in the prompt
and no `doc` tool, `tool` = only the `doc` tool (a fresh sandbox). Records carry `docs` and `doc_calls` (topics in
call order); the summary adds mean doc calls. The summary
adds first-attempt passes, fresh input (input + cache write), cache reads and output tokens per passed task.
`program_resources.zt results.jsonl ...` rebuilds one passing solution per task and language, runs it once on the
large input (`large()` in `cases.py`) and prints wall, CPU and peak RSS next to the reference solutions.
`verify_refs.py` grades `reference.py` of each program task through the same black-box tests.

Results (Small low, 5 attempts, check tool and draft-first, 8 runs per task and language, 2026-11-20; run 127, Zontan
with the core `SPEC.md` and the `doc` tool):

| Language | Passed | First attempt | Output tokens per pass | Thinking | Fresh input | Cache read | Doc calls |
|---|---|---|---|---|---|---|---|
| Zontan | 40/40 | 40/40 | 9286 | 5244 | 12377 | 46364 | 1.6 |
| Go | 40/40 | 40/40 | 5896 | 2299 | 5076 | 4676 | - |
| Python | 40/40 | 37/40 | 4869 | 2208 | 4486 | 5267 | - |

Zontan documentation variants (8 runs per task):

| Run | Documentation | Passed | First attempt | Output per pass | Thinking | Fresh input | Cache read |
|---|---|---|---|---|---|---|---|
| 125 | old single-file `SPEC.md` (21.7k tokens) in the prompt | 40/40 | 40/40 | 11073 | 6973 | 11330 | 52292 |
| 126 | old `SPEC.md` as a file | 40/40 | - | 11306 | - | 31885 | 49777 |
| 127 | core `SPEC.md` (11.3k) + `doc` tool | 40/40 | 40/40 | 9286 | 5244 | 12377 | 46364 |
| 128 | `zontan doc all` (42.4k) in the prompt | 40/40 | 38/40 | 9139 | 5408 | 12601 | 91663 |
| 129 | `doc` tool only (fresh sandbox, 4.0 calls) | 40/40 | 39/40 | 9374 | 4973 | 25665 | 48999 |

The core cuts output per pass 16% and thinking 25% against run 125; putting every topic in the prompt buys nothing
more and doubles cache reads; the fresh sandbox reaches the same output for 2x the fresh input. The layout is in
[docs/agent-docs.md](../docs/agent-docs.md). Resources
and the goal table are in [docs/goals.md](../docs/goals.md#goal-3-speed-and-resources); the headline is that agent
Zontan matches or beats Go in time with 2-10x less memory, except 020, where the natural nested `push` was quadratic
(64 s against 0.76 s) until map value takes (2026-11-20: 0.92 s, Go agent 0.48 s).

## Where the thinking goes

Agent runs pass `--thinking-display summarized`, so each attempt stores the summary of the agent's thinking
(`attempts[].thinking`). The summarizer writes one paragraph per about 250 thinking tokens (243-269 in every record of
`run-thinking-a`), so counting paragraphs splits the thinking by subject. Small low, defaults, 2 runs per task and
language, all passed (`run-thinking-a`, tasks 006 008 009 012 014 015 019 024): Zontan 15313 thinking per episode,
Python 7658 (2.0x).

| Task | Zontan thinking | Python thinking | Zontan / Python final code chars | drafting paragraphs Zontan / Python | other paragraphs Zontan / Python |
|---|---|---|---|---|---|
| 006 | 6784 | 3207 | 1.33x | 23.5 / 7.5 | 3.5 / 5 |
| 012 | 26776 (run 0) | 13155 (run 0) | 1.29x | 90 / 29 | 18 / 25 |
| 014 | 23975 (run 0) | 11233 (run 0) | 1.41x | 76 / 18 | 21 / 27 |
| 015 | 41421 (run 0) | 28623 (run 0) | 1.46x | 93 / 49 | 73 / 65 |

Drafting paragraphs are those that say the agent is writing code ("Still writing the parser..."). Over the 16
episodes per language: drafting 660 vs 215 paragraphs, everything else (task rules, design, edge cases) 330 vs 278.
The gap is code written out inside the thinking before the first `check` call, about three times Python's,
although the final Zontan code is only 1.2-1.5x longer; design and task reasoning cost the same in both languages. On
012 the agent drafted the whole interpreter twice, restarting after "checking that the module-level names I pick don't
collide with prelude functions". The rule questions the summaries name, about 5-10 paragraphs per large episode: names
that might clash with prelude functions, built-in types or variants (§1), whether a lambda may read a `let mut`
variable (008, 009: "avoid closures that read the mutable map"), a wrong belief that Zontan has no `mut` parameters
(006 "no tuples and no mutable parameters", 015 "Zontan functions can't change the caller's variables"), values that
cannot be discarded (012), missing or-patterns (015), saturating number parsers because `Int` overflow aborts (015),
whether a generic `die` helper that calls `exit` type-checks (024), method calls needing imports (019).

Can the docs tell the agent to stop drafting? `ablations/write-once.md` is `SPEC.md` plus one paragraph at the top:
write the code once, in the file, let `check` find rule violations, spend reasoning on behaviour. Small low, 3 runs,
24/24 passed (`run-thinking-write-once`): 15724 thinking per episode against 15313, and 41.2 drafting paragraphs per
episode in both. The agents ignore the instruction, so it is not adopted: the drafting has to be made unnecessary
(fewer rules to rehearse, shorter code), not forbidden.

Which rule costs the most? `thinking.py <results.jsonl>...` prints thinking, paragraphs, drafting paragraphs (those
saying "writing"), drafting before the first checker result, and paragraphs checking names, per task. Over the 40
Zontan episodes of `run-thinking-a` and `run-thinking-write-once`: 15560 thinking, 41.7 drafting paragraphs, all of
them before the first check. Paragraphs that rehearse a language rule, counted by reading them:

| Rule | Paragraphs | Episodes |
|---|---|---|
| Names: a top-level function vs a prelude function (22), a variant shared by two enums such as `Num` in `Tok` and `Expr` (12), a variant or type named `Bool`, `Int`, `Err`, `Ok`, `Result` (9), keywords or unspecified (4) | 47 | 23 |
| Values cannot be discarded (§5) | 14 | 5 |
| Whether a `die` helper calling `exit` fits a match arm | 14 | 7 |
| Importing `Json` brings its variants; unused imports | 9 | 5 |
| A lambda reading a `let mut` variable | 7 | 5 |
| `mut` parameters: believed missing (3), `x: mut T` vs `mut x: T` (4) | 7 | 3 |
| Saturating number parsers because `Int` overflow aborts | 6 | 5 |
| No tuples | 4 | 3 |
| No or-patterns | 1 | 1 |

The rehearsal also misses: 2 of the 5 runs of 014 still named a helper `is_err` and got E0203 at the first check.
The name rule matters beyond its own paragraphs. Every Zontan episode of 012 and 014 (10 of 10) drafts the program
twice in its thinking: a first pass in the order the agent designs it (parser, evaluator, then tokenizer), then a
second full pass in file order that starts with the type definitions, 35-50 paragraphs, before the file is written.
In 8 of the 10 the name check sits at the start of the second pass, and in 012 run 0 it is the trigger: "checking that
the module-level names I pick don't collide with prelude functions ... renaming the expression variants", then
tokenizer, parser and evaluator again. The Python episodes of 012 and 014 design in prose and draft once. 015 is
different in both languages: design and drafting alternate without two clean passes.

Free-names ablation (2026-11-23, `ablations/free-names.md`: SPEC §1 and §3 allow prelude, built-in and shared variant
names; `run-thinking-free-names.jsonl`, 8 tasks x 3 runs, stock checker, small low): 24/24 passed, 15668 thinking
(baseline 15560), drafting before the first check 40.0 per episode (baseline 41.7, -4%), name-check paragraphs 0.8
(1.1). Only 2 episodes (019) still hit E0203. All 6 episodes of 012 and 014 still draft the parser or lexer again in a
second block, and the name check starts none of them. So the name rules are not what causes the second pass. Go cannot
serve as the control here: the harness grades Go on program tasks only (019 and 024 of these 8), and neither draws two
passes in Zontan, so a Go twin of 012 or 014 would need a new program task.

Go control (2026-11-23): `028-tiny-run` is 012 as a program task (Tiny source on stdin, printed lines on stdout, one
`error: <message>` line on stderr and exit code 1; the 94 cases are the sources of 012's hidden tests, generated with
the reference), so Go can run it. Small low, defaults, `run-thinking-028.jsonl` (run 0; runs 1-2 lost to a DNS outage)
plus `run-thinking-028b.jsonl` (2 runs): 3 episodes per language, all 9 passed first try. Means:

| Language | thinking | drafting before first check | final code lines (run 0) |
|---|---|---|---|
| Zontan | 27345 | 82.0 | 643 |
| Go | 14480 | 35.7 | 688 |
| Python | 12693 | 25.7 | 463 |

Zontan drafts 2.3x Go's paragraphs and thinks 1.9x as long, replicated in every episode. Pass structure (read by hand
from the paragraph heads): the tokenizer is drafted twice in 3/3 Zontan episodes, 1/3 Go and 2/3 Python, so "Go and
Python draft once" holds for most but not all episodes, while "Zontan drafts twice" holds for all. Zontan's first pass
opens on its own rules in run 0 ("no tuples and only allows mutation through mut parameters", state as a `mut` struct,
scope swap for a call, a `Flow` enum for `return`, `uses io` on the call chain) and starts with the runtime and
evaluator; in the other two runs it starts with the tokenizer, so the order varies but the second whole-file pass does
not. The gap is mainly volume: Zontan's passes run 40-50 paragraphs each against 20-30 for Go and Python.

Is the volume per pass longer code? No. Final code of the 028 episodes above, without whitespace: Zontan 10.9k
characters, Go 9.8k, Python 7.6k (Zontan 1.1x Go), while Zontan's thinking is 1.9x Go's. Each pass is longer because
the agent deliberates over more of the code it drafts (state threading, scope handling, the call frame), not because
there is more code to write.

Patterns lever (2026-11-23). Since the docs were split into the core and topics, `patterns` (the former §14 that cut
012's thinking by 11%) is a topic, and no agent read it: 0 `doc` calls in all 19 Zontan episodes of 012, 014 and 028
above. Two variants, each run concurrently with a stock baseline on the same binary (Small low, 3 runs per task, all 27
episodes passed): `ablations/patterns-core.md` appends the topic to `SPEC.md` as §13 (+8.7 KB), and
`ablations/patterns-pointer.md` adds one sentence to the introduction: before designing a program that keeps state,
read `zontan doc patterns`. Results files `run-thinking-lever-{base,patterns-core,patterns-pointer}.jsonl`:

| Spec | 012 thinking | 028 thinking | 012 + 028 drafting before first check | 019 thinking | `doc patterns` calls | scopes as `List[Map]` (012 + 028) |
|---|---|---|---|---|---|---|
| `SPEC.md` | 24993 | 28424 | 76.7 | 7418 | 0/9 | 3/6 |
| patterns as §13 | 25560 | 24298 | 81.0 | 9633 | - | 6/6 |
| pointer sentence | 27471 | 28778 | 84.2 | 9984 | 0/9 | 1/6 |

The pointer is ignored like the write-once paragraph: no agent called `doc patterns`. With the patterns in the prompt
the agents take the shapes (every 012 and 028 solution keeps scopes as `List[Map]`), but thinking on 012 + 028 moves
-6.7% (Mann-Whitney z = -0.32, 6 against 6) and drafting before the first check does not drop; 019's +30% is within
its noise (the pointer, three lines of text, moved it +35%). Neither is adopted. The baseline replicates part 5 on 028
(28424 against 27345); 012 ran lower than the earlier pooled 30477, run-to-run drift of the same size as the effects
tested. Documentation levers on the drafting are now exhausted: an instruction not to draft (write-once), freer names,
a pointer to the patterns, and the patterns themselves in the prompt each leave drafting before the first check where
it was.

Model familiarity check (2026-11-23). 028-tiny-run with Mid at low effort, 3 episodes per language, all 6 passed
first try (`run-thinking-028-mid.jsonl`). Thinking: Zontan 4773 tokens, Go 772, a ratio of 6.2x against Small's
1.9x. Drafting paragraphs before the first check: Zontan 11.7, Go 0.0. Mid thinks far less in absolute terms (Go 772
against Small's 14480) but still drafts Zontan in thinking while writing Go straight into the answer, so the gap does
not shrink with model size. Output tokens per pass: Zontan 23436, Go 10692 (2.2x).

How this fits the [program-task meter](#targets-and-todays-value), where Mid low thinks 0.94x Go (326 against 345
tokens): they measure different programs. Tasks 019-023 are the gate; each needs little planning in either language.
028 is a probe of one large stateful program (about 650 lines), outside the gate, run 3 times per language on
2026-11-23 and not since. So the Mid thinking target is met at the size of 019-023 only, and is not shown for a
program like 028.
