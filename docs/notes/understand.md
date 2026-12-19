# Understand: edit tasks on a large codebase, then `zontan doc <file.zt>`

Status: CLOSED 2026-12-13 by the user's decision after the pilot (U3a); step 2 (U3b, D1-D3, M) is not built. See
"Closed after the pilot" under §6. Before that: APPROVED by the user 2026-12-11 (all thirteen points of §7). Nothing is built and no eval has run; every eval
run still needs the user's yes. Reviewed once by a separate
agent (top tier); its findings are worked in, the decisions that changed are marked (`changed`, with the finding, in the
table below; the list is §8). The reviewer read the first draft (e8cad092): item 11 of §7 and the text behind it were
added after the review started and were not reviewed. Branch `understand-note` (from main 6d9a04b9); numbers were
measured on the M-series Mac with the compiler of 6d9a04b9 unless a row says otherwise.

The question. An agent constructs, understands, verifies and executes programs. Zontan serves three of the four:
construct (the core SPEC, `check --fix`, the checker's hints), verify (types, contracts, tests) and execute (effects,
the run policy, the sandbox). To understand code that already exists, an agent can only read the source, although
the compiler knows every function's signature, its effects (inferred ones too), its contracts and every place that
calls it. The meter cannot see the gap either: the Goal 1 gate tasks 019-023 are all written from nothing. This note
designs two steps in order: (1) measure understanding work on a large codebase, before any new tool; (2) let the
agent ask the compiler about its own code with `zontan doc <file.zt>`, built only if step 1 shows that reading is
where agents pay, and shipped only if it then moves step 1's numbers. The need came from an outside review of
release 0.2 that the user supplied (2026-12-11) and the analysis of it the user accepted.

## Decisions at a glance

| Question | Decision |
|---|---|
| Order | Step 1 (measure) first. Step 2 (the tool) is built only on the go rule of §2.7 and merged only if it meets the bars of §3.8 |
| Codebase | This repository's `compiler/` at the parent commit of a past change (§2.1): 83,686 hand-written lines. `lib/` is in the copy to read, and no task changes it (changed, H2) |
| Tasks | Eight, two of each kind: bug fix, feature across modules, API change across callers, find the cause (§2.2; the picking rules and the candidates changed, M3) |
| Grading | The task's hidden cases, then a fixed list of regression cases, run by a small runner of the bench; find-the-cause by the function named in the reply (changed, M4) |
| The agent's `check` | Every module on its own, with the compiler of the base and then its seed, against the base's SPEC (§2.4; changed, H1 and M1) |
| Comparison | Zontan alone: today's tools as the baseline, then tool off against tool on. No Go column (§2.3) |
| Metrics | Goal 1's, plus cost per episode and per passed task, reading tokens, replaceable reading, lines and files read, calls per tool, `check` diagnostics by code, each failed first attempt classified (§2.5) |
| Tiers and runs | A pilot of 8 episodes on Mid low, then Mid low and Large, 3 runs per task (48 episodes); each run needs the user's yes and stops at the amount approved |
| Go rule | Replaceable reading is at least 20% of what enters the context, or two first attempts failed on a missed site (§2.7; changed, H3) |
| Tool surface | `zontan doc <file.zt>`, `<file.zt> --short`, `<file.zt> <name>`; no `--json`; no std bodies (§3.1) |
| What it shows | Every item with its lines, its declaration without the body, its effects (inferred ones marked); one item with every place that uses it |
| Callers | Yes, within the program that the named file starts: there is no program root, so the file is the root (§3.4). The count line names that scope every time (changed, M6) |
| Reuse | The checker's `Checked` result (signatures, effect sets, per-expression references), `closest`, `unknown_item_hint`, `line_index`; two small additions to the checker for record variants (§3.3; changed, M5) |
| Ship bar | Cost per episode lower by a test sized for a 15% saving, or the first-attempt rate higher, each by a named test; no rate significantly lower (§3.8; changed, H4) |
| SPEC | The §10 `doc` row grows by about 20 tokens; the detail goes into `zontan doc tooling` |
| Out | Types at a position, refactoring commands, a server or LSP, a program map, patterns in the uses list, std bodies and std items, `--json`, a Go column; each with a trigger (§4) |
| Later, named only | M: measure step 2 on step 1's tasks and on Small's drafting on 019-023. C: inputs generated from `requires`. T: trap tasks against Go |

## 1. What is missing, and why the meter cannot see it

What an agent can ask today (ran 2026-12-11):

- `zontan check <f> --json`: `{"file","ok","diagnostics":[{"code","message","start","end","fix"}]}`, the SPEC section
  inside `message` as `(§n)`, at most one fix.
- `zontan effects <f> --json`: `{"main":[...],"tests":[...],"policy":...,"limits":...}`, the union for `main` and for
  the tests, no row per function.
- `zontan doc`: the std topics and their items only (858e5533). `zontan doc x.zt` is an unknown topic.
- Nothing prints the effects of a private function that leaves out `uses`, although SPEC §7 infers them from its body
  and its callers need them.

What the compiler holds after a check (`Checked`, compiler/check.zt): every function's signature and effect set, with
the inferred effects of private functions written back (`infer_private_effects`); per module its items with their
spans and, for every expression, the item it refers to (`LoadedModule.globals`, an `OriginItem(module, item)` or an
`OriginVariant`). Listing the callers of a function needs no new analysis; record variants need one more recording
call (§3.3).

Grep is a poor stand-in in Zontan code. 237 function names in `compiler/` are declared in more than one module
(`rewrite` in seven; `report` in `body`, `lexer` and `parser`, with 109 call lines between them), an import can rename
an item (`a as b`), and `x.f()` calls `f`.

The meter. Tasks 019-023 hold `task.md`, `cases.py` and three references, no starter code. The edit tasks outside the
gate are small: 010 and 011 change one file, and in 018 (14 modules, 1,567 Zontan lines) every Zontan and Python agent
read every module before editing (bench/README, 018). At that size reading everything is cheap. That shows the task
is small, not that agents need no queries: past 20k lines an agent cannot read it all.

Two more gaps in the meter. A second outside review the user supplied (2026-12-11) rated the check-fix loop and
"fewer hidden traps than Go" as strengths, and the project has no number for either. The loop: with the `check` tool on
001-009 and 012, every Zontan episode called it once, on its final draft, and all 65 drafts were clean; "better fix-its
would not show here, since the checker never fired" (bench/README, Agents). The traps: the pass rate on 019-023 is
40/40 against Go's 40/40 on Small and 15/15 against 15/15 on Mid and on Large (goals.md, Goal 1), a ceiling that cannot
separate two languages. An edit in a large codebase is where diagnostics should fire, since a changed signature breaks
its callers, so step 1 records them (§2.5) and keeps its tasks off the ceiling (§2.2). The comparison with Go is not
step 1's (§2.3); §5 names it as stage T.

The rule. Every proposal is measured with the eval before it ships, and one that neither lowers tokens per passed task
nor raises the first-attempt rate is dropped (goals.md, Goal 1 Principles). So step 1 comes first, and each later stage
names the number it moves.

Not the drafting gap. Small's thinking gap on 019-023 is drafting in the thinking before the first `check` (660 against
215 paragraphs for Python over eight tasks, 019 the only gate task among them; bench/README "Where the thinking
goes"), and the 2026-11-23 ablations found no
documentation lever for it. A view of code that exists cannot help a draft that does not exist yet. Stage M measures
019-023 anyway, as the guard of §3.8: the SPEC row must not cost there, and a drop would count.

## 2. Step 1: understand tasks

### 2.1 The codebase: this repository's compiler at the parent of a past change

| Candidate | Size | Verdict |
|---|---|---|
| `compiler/` of this repository | 83,686 lines in 102 hand-written files (3.06 MB, about 1.3M tokens at an estimated 2.35 bytes per token), plus the generated `stdlib.zt` (59,565 lines, the std sources as string literals) | chosen |
| `lib/` of this repository | 53,495 lines in 40 files | read only: the agent's `check` cannot see an edited std (below) |
| One program of 20k+ lines in Zontan and in Go | none exists; the commonmark ports (about 3.3k lines each) lived only in a cache that is gone, and a port of third-party code may not enter the repository ([sources](../sources.md) §10.1) | no |
| `tools/` | 7,130 lines | too small |

Why this one:

- Nobody can read it all, so the agent has to find its way: 83,686 lines against 018's 1,567, 53 times as many.
- Real history. Fixes in it come with the test that shows them: an error fixture, a golden or a test block. A task is a
  past change: its base is the parent commit, its hidden cases come from the tests the change added, its reference is
  the change. The bugs are real and the tests come checked.
- Cheap to check: one module checks in about 0.1 s and the whole compiler from its entry in 0.37 s (2026-12-11).
- It is the code agents change in this project every day.

Limits:

- It is a compiler, not an application. The tasks spread over the command line, diagnostics, the front end and the
  passes, so no one kind of code dominates.
- `lib/` is not in the tasks (changed after the review, H2). `zontan check` never reads an edited std: with a wrong
  return type put into a copy of `lib/std/json.zt`, a program that imports `std.json` still checks `ok`, also under
  `ZONTAN_STD_DIR`; a std module cannot be checked by path (`zontan check lib/std/json.zt` is E0204 for `std.native`);
  only `ZONTAN_STD_DIR=... zontan test std.json` reports the error, and that runs tests. The agent's `check` would
  answer "no problems" on a broken std edit. `compiler/` alone is four times the 20k lines the question needs. `lib/`
  stays in the working copy to read. Trigger for std tasks: a check of an edited std exists. That agents editing std
  have no such check today is itself a gap this note records and does not design.
- Effects and contracts are rare in it: there is no `requires` or `ensures` in `compiler/` or `lib/std/`, and `uses`
  is written on 80 of 4,923 functions in `compiler/`. Step 1 therefore exercises the declaration view and the uses
  list of §3; the inferred-effect and contract lines will show in few episodes, and the note claims nothing for them
  from this meter (§3.2 says what follows from that).
- The repository has been public since 0.1.0 (2026-12-04), so a model trained later might know a fix. Records keep each
  task's base commit and date and the model id, so this can be checked.
- The bases are commits of the private line: the public root 26fed01e is not an ancestor of `main`. The tasks run only
  in a clone that has those commits (§2.2).

### 2.2 Tasks

Four kinds, two tasks each, eight tasks, numbered from the next free number (045 today).

| Kind | The agent gets | Graded by | Candidates (picked in U2) |
|---|---|---|---|
| Bug fix | The symptom as a user reports it: a program, the command, what it prints and what it should print. No file or function names | The hidden cases, then the regression list | 0263b4bd (the `==` depth abort reported at 1:1; four modules; its test is one changed line of an expected file), 88bb0cb0 (the rc pass loops on two field reads that share a first use; `rc.zt`; the base hangs on its case), 811e0bb8 (a std.web fix offered for an http-like module name; `check.zt`; U2 writes the fixture) |
| Feature across modules | The behaviour, as the commit's message and docs state it | The hidden cases, then the regression list | `%=` from b39137d4 (five modules, cut out of a larger commit), 90956f7c (float literals with an exponent; three modules), 937cc77b (a line that starts with a binary operator continues the line before; two modules), 1036da6e (a block that ends in `while true` diverges; three modules) |
| API change across callers | A new signature for a `pub` function with callers in several modules; behaviour unchanged | A hidden test module that calls the new form, then the regression list. The reference is written for the task | `make_error` (`diag.zt`; 78 call lines in 13 files), `with_fix` (`diag.zt`; 33 call lines in 6 files) |
| Find the cause | The symptom of a bug fix not used by the first kind. The reply's last line is `answer: <module>.<function>`; no edit | The functions whose existing lines the fix changed (a fixed list; a function the fix only adds is not on it) | Any bug fix that changed one function |

Changed after the review (M3): the first draft named eight candidates and two fitted its own rules. The two std
candidates are gone with `lib/` (H2); bc0bd280 (`zontan test --no-opt`, twelve lines in one module) is no change across
modules; `report` is private in three modules, not a `pub` function with callers.

Picking rules:

- The hidden cases fail on the base and pass on the change; U2 checks this for every task. Where the commit added no
  test, U2 writes the case.
- Finding the place is part of the work. A bug-fix or find-the-cause text names no file and no function, so the module
  has to be found among 102 whatever its size. A feature or an API change touches at least two modules. (The first
  draft's size rule, one module of at least 1,500 lines, is dropped: it measured the file, not the search.)
- The pool is deep enough: about 100 non-merge commits since 2026-11-20 change at least two compiler modules and a file
  under `tests/` within 200 changed module lines (94 by the reviewer's count, 104 by a second one).
- No task touches `zontan doc` or `compiler/doc_items.zt`: the tool under test must not be the subject.
- A task stores its base commit and that commit's tree id; the starter is made from git at run time, not copied into
  `bench/`. A local tag `understand/<task>-base` keeps each base alive through a `git gc`; the tags are not pushed.
  Whether the starters are ever published is a separate decision, with the publication of the bench.
- The tasks stay off the ceiling. If all eight pilot episodes (U3a) pass on the first attempt, the two cheapest tasks
  are swapped for candidates whose change touches more modules before the baseline is asked for: a first-attempt rate
  of 100% with the tool off leaves the second ship bar of §3.8 nothing to raise and §2.5 no failure to classify.

### 2.3 The comparison: Zontan with and without the tool

Step 1 measures Zontan with today's tools: the baseline. Step 2's gate runs the same tasks with the tool off and on,
both arms at the same time on the same binaries, as the bench's ablations do (§3.8).

There is no Go column. It needs one program of 20k+ lines in both languages that the project owns (§2.1), none exists,
and writing one is a larger project than this note. The rule that gates a tool compares Zontan with and without it, so
the gate needs no Go. Without Go, step 1's rows are reported with no `<= Go` target. Trigger for a Go column: a claim
that agents understand Zontan code as cheaply as Go code (README or goals.md), or a step 1 result where understanding
costs Zontan agents far more than writing; then an agent ports one Zontan program of 20k+ lines to Go, and the same
hidden tests grade both.

### 2.4 Harness changes (stage U1)

The project-task mode of `harness.py` (018) is the base: the agent works in a copy with `Read`, `Edit`, `Write`,
`Glob`, `Grep`, the `check` tool and the `doc` tool, no shell, and replies with one sentence. The changes:

1. Starter from git. A task's `base` file names the commit; the harness writes `git archive <commit>` of `compiler/`,
   `lib/` and `SPEC.md` into the working directory: 181 files today. No `.git` (it holds the fix), no `docs/` (a note
   at the base may describe the very change), no `bench/` (it holds the task), no `tests/` (2,522 files and 17 MB that
   the agent may not write and cannot run; changed, L4). Directories nest, so `project_files` and `changed_files` walk
   subdirectories.
2. Check per module, as today. `check` runs `zontan check --json` on every hand-written module under `compiler/` and
   drops E0207, as project mode does (`check_project`): 8-13 s for the 102 modules one after another (two
   measurements), less on four workers. The first draft checked only the entry file, for 0.37 s. That hides almost
   every diagnostic (H1): a module with errors shows in its importer as one E0207 line that names its first error, and
   the line is echoed up the import graph. With the parameters of `make_error` swapped, the entry check returned 55
   diagnostics, 53 of them E0207, against 156 in 13 files from the modules checked one by one (the reviewer's run).
   With the tool off the agent would have lost the compiler's own list of broken callers, and the comparison of §3.8
   would have favoured the tool through the harness.
3. The base's language (M1). The agent's specification is the base's `SPEC.md` (`--spec`), and `check` runs the
   compiler built from the base tree (16 s once per task, cached), not today's: today's accepts code the base cannot
   build (`n %= 4` is fine today and E0100 on the compiler of 0263b4bd^). The compiler's own code must also build with
   the base's seed, an older release. So when the first pass is clean, `check` runs the seed's `check` on the modules
   the agent changed and adds what it reports, marked `seed:`; the prompt says so in one sentence. Both arms use these
   two binaries. Only the `doc` tool of the tool-on arm runs the new compiler, and U2 confirms for every task that the
   new compiler checks the base tree clean; a base that fails is not picked (direction §6.4 lets a SPEC change break
   old code loudly).
4. Hidden cases and the runner (M4). A task directory holds its hidden cases in the form they have after the change:
   programs with their expected stdout, stderr and exit code, error fixtures, and for an API change a test module that
   calls the new form. A changed expectation is stored in its new form (0263b4bd). A small runner in `bench/` builds
   and runs each named case with the graded compiler and compares the three outputs, with a timeout per case (the base
   hangs on 88bb0cb0's case); error fixtures go through `compiler/error_fixtures.zt` (247 in 2.1 s). `tests/golden.sh`
   is not used: it runs every job or one internal job line, never a named case, and a base's copy stops before any job
   when the TLS vector cache is not that base's. The regression set is a fixed list stored with the task: every error
   fixture of the base, and the named golden cases next to the change. The case files come from the base's `tests/`,
   never from the agent.
5. Grading in a copy of its own (M2). The grader archives the base's `bin/`, `bootstrap/<host seed>`, `compiler/`,
   `lib/`, `tests/` and `tools/` (not the whole tree: 88 MB with three seeds), puts the agent's changed files under
   `compiler/` over it, never `stdlib.zt` and nothing outside `compiler/`, builds that tree's compiler with its own
   `bin/zontan` (its seed, then stage 1) and runs the hidden cases and the regression list with the result. The build
   gets a private `ZONTAN_CACHE` per grading: the shared cache keeps four builds, so four gradings would evict the
   harness's own compiler, and `--jobs 4` would race on it. The build has a timeout of its own (a base builds in 16 s;
   the test timeout is 60 s for everything). A draft that does not build fails at a `build` stage with the compiler's
   report.
6. Answer tasks. The last line `answer: <module>.<function>` is compared with the accepted names. A wrong answer is
   fed back as `wrong function` once: two answers at most, and the first is the one the first-attempt rate counts
   (changed, L8: after five tries a pass says little).
7. The prompt lists the top directories with their file and line counts instead of every module, names
   `compiler/zontan.zt` as the compiler's entry, says that the change is under `compiler/` and `lib/` is there to
   read, and says in one sentence that `stdlib.zt` is generated from `lib/std/` and is neither read nor edited (every
   std name is found a second time in it by `Grep`).
8. Records add, per tool call, its target, offset, limit and result size; for a `Grep`, its pattern; for a `check`
   call the codes of the diagnostics it returned and how many carried a fix; per episode the distinct files read, the
   lines read, the usage and the cost the agent CLI reports per turn and, for answer tasks, the answers.
9. Caps (L6). An episode stops at 150 turns and counts as failed, marked `capped`. A run starts no new episode once
   its summed cost passes the amount the user approved for it.
10. The `doc` tool takes the file forms of §3 in the working directory, for the tool-on arm of stage M.

Each change gets a test in `bench/test_harness.py`; for item 2, a changed signature with callers in several modules.

### 2.5 Metrics

Per tier and per kind, as Goal 1 reports them: pass rate, first-attempt pass rate, output tokens per passed task
(thinking included), thinking, fresh input, cache reads, wall time. New:

- cost per episode and per passed task, from the agent CLI's report: it weighs every kind of token by its price, and
  on a large codebase input dominates;
- reading tokens: the bytes of the results of `Read`, `Grep` and `Glob`, divided by the tier's bytes per token for
  tool results. The pilot measures that ratio from the usage the CLI reports per turn; until then 2.35 is an estimate
  (measured with Small on documentation, docs/agent-docs.md; source code and the line numbers of `Read` may differ).
  Reads of `stdlib.zt` are counted apart;
- replaceable reading: the part of the reading that a view of §3 could stand in for. Two patterns: the result of a
  `Grep` whose pattern is only names of items the base tree declares, every alternative of it, each optionally with its
  keyword (`fn`, `struct`, ...) (the item view answers it); and, for the feature and API-change tasks only, the result
  of a `Read` of more than 200 lines from a file the episode does not change (the module view answers it). A bug fix or
  a find-the-cause task needs the bodies a module view leaves out. It is an estimate, not a bound: it drops reads of
  changed files that a view might have shortened;
- lines read, distinct files read, calls per tool (`Read`, `Grep`, `Glob`, `Edit`, `Write`, `check`, `doc`);
- the check-fix loop: `check` calls that returned a diagnostic, diagnostics per episode by code, and the share that
  carried a fix. The agent has no shell, so `check --fix` itself is not run; the fixes offered say how often it could
  have been;
- each failed first attempt, read and classified: a missed site (a caller, a use, the wrong one of two same-named
  functions, an effect), a misread task, a wrong place, a language rule (named), the seed's older language, other.

### 2.6 Tiers, runs and cost

The gate tiers of Goal 1 are Mid low and Large at the harness's default effort (user decision 2026-11-28). Small is
left out of step 1: it is reported only, and stage M's 019-023 guard measures it.

| Run | Episodes | Estimate |
|---|---|---|
| U3a pilot: every task once, Mid low | 8 | $10-30 |
| U3b baseline: Mid low and Large, 3 runs per task | 48 | $70-250 |
| M, after D1-D3: tool off and on, sized from U3b's spread (§3.8) | Mid low: 96-192 (6-12 runs per task and arm); Large: the same, or 48 as the guard when Mid low ships; 019-023: 110 | 4-8 times the cost of U3b's half for each tier run at full size; asked for with the measured figure |

Basis of the estimate: an 018 episode on Small low took 44k cache-write, 237k cache-read and 19k output tokens for
1,567 lines; here an agent reads more and runs longer (20-60 turns), so 100-250k cache-write, 1-9M cache-read (60 turns
on a context of 150k) and 10-30k output; the commonmark port on Large high, 91 turns, cost $7.43. The dollar ranges
were made with a cache-read ceiling of 4M and may be low at the top (L6). Two things keep that harmless: the pilot
replaces the estimate with measured cost before the baseline is asked for, and a run stops at the amount approved
(§2.4 item 9). Each run needs the user's yes.

### 2.7 Go or no-go for step 2

After U3b, step 2 is built when, on Mid low or on Large:

- the tool could save enough: replaceable reading (§2.5) is on average at least 20% of the tokens that enter the
  context in an episode (fresh input plus cache writes, summed over its turns); or
- at least two first attempts in the tier failed on a missed site the tool would list (§2.5).

Otherwise step 2 is not built: goals.md records that reading this codebase is not where Zontan agents pay, and the
thread closes.

Why 20%. A module view is at most a quarter of its file (§3.8), so the tool removes at most three quarters of the
replaceable reading, and the ship bar is sized for a saving of 15% (§3.8): 0.15 / 0.75. Cost follows what enters the
context, because every later turn reads it again from the cache.

The rule can say no. An agent that greps for text of the symptom and reads windows of under 200 lines has little
replaceable reading. On 018 the rule would have fired: about 19.6k of the 43.7k cache-write tokens were whole files
read for one change. The open question is whether agents still read that way when they cannot read everything.

Changed after the review (H3). The first draft's rule was "reading tokens of at least 50k per episode". It could not
fail: one default `Read` of 2,000 lines is about 31k tokens here, so two of them pass it.

The pilot checks the classifier. Its eight episodes are read by hand; if the two patterns miss or over-count what a
view would replace, the definition is changed in this note, with the user's yes, before U3b is asked for.

Changed after the pilot (U3a, 2026-12-13, user's yes). The first definition counted any `Grep` holding one declared
name, and any read of more than 200 lines from a file with fewer than 20 changed lines. By hand, 046's whole-body
reads while hunting the bug were most of the second pattern. On the eight pilot episodes the mean share per episode is
about 16-24% under the first definition and 5-8% under this one (1.59-2.25 bytes per token, measured as a range). The
new definition was written after seeing these numbers.

### 2.8 Where the results go

`bench/README.md` gains a section "Understand tasks": the setup, the table and the classified failures. goals.md
Goal 1 gains a reported table under "Targets and today's value"; the rows of 2026-11-27 stay as they are.

## 3. Step 2: `zontan doc <file.zt>`

### 3.1 Forms

| Form | Prints |
|---|---|
| `zontan doc <file.zt>` | The module view: its imports and every item, private ones included, each with its lines, its declaration without the body and its effects |
| `zontan doc <file.zt> --short` | The same for `pub` items only: what an importer sees |
| `zontan doc <file.zt> <name>` | One item, and every place in the program the file starts that uses it |

- `<name>` is an item of the file's module, or `<module>.<name>` for any module of that program, spelled as the named
  file would import it (`lexer.next_token`, `wordkit.words.split_words`): an import path is relative to its importer,
  and two directories may hold a module of the same name. A bare name that the file's module lacks is looked up in
  every module of the program, and each module that declares it is printed, as `zontan doc <name>` does for std.
- A first argument that ends in `.zt` is a file; no topic name does. Std stays `zontan doc <name>` and
  `zontan doc <topic>`: a file under `lib/std/` cannot be served, since a std body imports `std.native` and does not
  check by path (E0204), and a std name is not accepted in the item form (§4, both with a trigger).
- `--short` means "signatures only" for a topic and "`pub` items only" for a file; `tooling` says so in one sentence.
- No `--json`. The reader is an agent reading text, JSON's keys and quotes cost tokens, and no program reads the output
  today. Trigger: an editor integration or a harness that needs it.

### 3.2 The module view

```
$ zontan doc billing.zt
module billing  billing.zt, 64 lines
import std.fs (read_file, FsError)
import rates (Rate, rate_for as find_rate)

4-8     pub struct Item { name: Str, price: Int, qty: Int }
10-15   pub fn total(items: List[Item]) -> Int
          ensures result >= 0
17-24   fn load(path: Str) -> Result[Str, FsError]  uses fs (inferred)
26-40   pub fn invoice(path: Str) -> Result[Int, Str] uses fs
42-46   test "total multiplies price by qty"
```

- One entry per top-level item in file order, led by its first and last line, so a `Read` with offset and limit gets
  the body.
- A function: its declaration up to the body, whitespace folded to one line, then its `requires` and `ensures` lines
  as written, indented. A struct: its fields on one line, or one per line past 100 columns; an enum: its variants the
  same way. A constant: its name and type, and its value when the line stays within 100 columns.
- Effects as declared. For a private function whose inferred set is larger, the whole inferred set, then `(inferred)`.
- A test: its name.
- Nothing else: no counts, no headings, quiet like the other commands.

Size: the first lines of the declarations (lines that start with `fn`, `struct`, `enum`, `const` or `test`, with or
without `pub`) are 13.6% of `compiler/`'s hand-written bytes (417 KB of 3.06 MB), 15.3% with the `import` lines, and
11-15% of each of its five largest files (2026-12-11; the first draft's 16.7% did not reproduce, M7). Folded
multi-line signatures, the line ranges, fields and variants add to that. One file runs high: `arm64.zt` (1,769 lines)
is 24.7% by first lines alone and about 30% as a view by the reviewer's estimate, being mostly small functions and
enums. So the bar is 25% over the whole and 35% for one file (§3.8). There is no absolute limit: by the same estimate
the views of `rt.zt` and `codegen.zt` are about 48 KB each, more than the SPEC core. The item form is the way to ask
for less; §4 names the trigger for a filter.

Effects and contracts have no evidence of their own (M9). Declared `uses` and contract lines are the declaration's own
text; the addition is the inferred set of a private function. Step 1's codebase has almost none of either (§2.1), so
stage M cannot show that these lines help. They ship with the view if the view passes the ship bar: they come from
what the view already loads and cost one clause on the lines that have them. §7 asks for this as its own point. The
other choice is a task that exercises them, a program with a run policy where a missed effect is E0302; it becomes
due when someone claims that the effect lines help.

### 3.3 The item view

```
$ zontan doc compiler/zontan.zt diag.make_error
diag.zt:34-36
pub fn make_error(code: Str, at: Span, message: Str) -> Diagnostic
used in <n> places in the program compiler/zontan.zt starts:
  body.zt:686  unsolved_lets
  declare.zt:...

$ zontan doc compiler/diag.zt make_error
diag.zt:34-36
pub fn make_error(code: Str, at: Span, message: Str) -> Diagnostic
used in <n> places in the program compiler/diag.zt starts:
  diag.zt:...
make_error is pub: files that import diag are not in this program; name the program's entry file to list their uses
```

- The first line gives the item's file, relative to the named file's directory, and its lines; then the entry as in the
  module view.
- `used in`: every expression the checker resolved to this item (a call, the function as a value, a constant read, a
  variant built), one per line as `file:line  <enclosing item>`, sorted by file and line. `used in 0 places` is printed
  too.
- The count line names its scope every time, and when the item is `pub` and the named file is its own module, one more
  line says that importers are outside this program (changed, M6). `zontan doc diag.zt make_error` is the form an agent
  tries first, and a bare `used in 2 places` there would hide 76 callers: a wrong count is worse than no tool for the
  missed-site failures the tool is meant to remove.
- A struct or an enum prints its declaration only; `zontan doc <file.zt> <Variant>` lists the places that build that
  variant. Tuple and unit variants are recorded today. A record variant is built with struct-literal syntax, which
  records nothing (`struct_literal`, body.zt:1615), and 165 of the 570 variants in `compiler/` are record variants. So
  D2 adds one `record_global` call there, and gives `Checked` the declaring module of each ADT (a variant's origin is
  `OriginVariant(adt, index)`, and `AdtDef` holds no module today). Both are changes outside `file_doc.zt` (§3.6;
  changed, M5).
- Patterns, type annotations and struct literals are not listed (§4).

### 3.4 Which program: the named file is the root

There is no program root, no search path and no manifest ([subdir-import](subdir-import.md) §2; direction,
the packages row), and imports go only downward. So the modules that call into a file sit above it, where the file
cannot see them: `zontan doc lexer.zt next_token` can list only uses inside `lexer.zt` and what it imports. The named
file is the root: uses are listed within the program it starts, the file and everything it imports, transitively. To
see a module's uses across a program, name the program's entry, `zontan doc main.zt lexer.next_token`; for a library,
its test file. A search of the directory for files that import the module was rejected: it is a program root by
another name, and its answer would depend on which files lie around.

### 3.5 Errors

- No such file: exit 2, as `check`.
- The file or an import does not parse: the diagnostics as `check` prints them, exit 1.
- Type errors: the view prints what was resolved, stderr gets one line `note: <n> diagnostics in this program; uses
  inside bodies with errors may be missing`, exit 0. An agent asks in the middle of an edit, when the tree often does
  not check.
- An unknown name: exit 2, `<file> has no item <name>`, with the closest names (`unknown_item_hint`).

### 3.6 What it reuses

- `check_program_with` (compiler/check.zt): `Checked.fns` (signatures and effect sets, inferred ones included) and
  `Checked.modules` (paths, sources, items with spans, `globals` per expression). The view calls it itself: `check`
  reaches it through `check_source` and `effects` through `checked_clean`, which stops at the first diagnostics, and
  the partial view of §3.5 must go on past them (L10).
- `line_index` and `position` (`diag.zt`) for lines; the effect names that `print_effects` prints (`zontan.zt`).
- `closest` (`suggest.zt`) and `unknown_item_hint` (`doc_items.zt`) for unknown names.
- New: one module, `compiler/file_doc.zt`, renders both views from `Checked`; `doc_command` (`zontan.zt`) sends a first
  argument ending in `.zt` there, and gains the effects `fs` and `env` beside `io`. It uses only what `compiler/`
  already uses; no `Bytes`, since `compiler/` must stay buildable by the wasm seed.
- Outside `file_doc.zt`, for record variants (§3.3): one `record_global` call in `struct_literal` (`body.zt`) and the
  declaring module of an ADT in `Checked` (`check.zt`). `lower.zt` reads `globals` too, so D2 checks that it takes the
  new entries, with the usual verify.

### 3.7 SPEC and the docs

- SPEC §10, the `doc` row: `zontan doc [<topic> [<name>\|--short]\|<name>\|<file.zt> [<name>\|--short]]`, meaning
  "...; for a file, its items with lines and effects, or where one is used". About 20 more tokens in a core that is
  15.8k against its 11.5k target; stage D3 measures the change with agent-docs' counter.
- `zontan doc tooling`: one section with the three forms, one example, what `used in` lists and what it does not,
  which program, the exit codes; about 1.5 KB.
- `skill`: one line. `libraries`: one sentence (`zontan doc wordkit/words.zt --short` is the library's interface).

### 3.8 Bars

| Bar | Value | Measured in |
|---|---|---|
| Ship | (a) Tool on lowers the cost per episode against tool off on Mid low or on Large: Mann-Whitney over all finished episodes, passed or not, each divided by its task's tool-off mean so tasks pool, z <= -1.96. Or (b) tool on raises the first-attempt rate on Mid low or on Large: Fisher exact, episodes pooled over tasks, p < 0.05. Guard for both: in no tier is the pass rate or the first-attempt rate lower with p < 0.05 (Fisher) | M, on step 1's tasks |
| No harm on greenfield | With the new SPEC row, thinking tokens per episode on 019-023 are not significantly higher than with tool off (Mann-Whitney, z < 1.96): Small low at 8 runs per task and arm (40 episodes), Mid low at 3 (15), Goal 1's sizes. A miss is rerun once and counts only if it repeats | M |
| Size | The module views of `compiler/`'s hand-written files are together at most 25% of their bytes, and no file of 1,000 lines or more is over 35% | D1 |
| Time | `zontan doc compiler/zontan.zt <name>` takes at most 1 s on the M-series Mac | D2 |

The ship metric is cost per episode, not output tokens: on large code the tool would save reading, which is input.
Failed episodes are in the test, because an agent that gives up early is cheap; the pass rate is the guard. Cost per
passed task, output and thinking are reported beside it. A miss drops the tool: neither the SPEC row nor the code is
merged, and the result is recorded (goals.md Principles).

The size of M. The smallest saving worth shipping is 15%. For 80% power at z 1.96 the test needs about 16.4 x (s /
0.15)^2 episodes per arm, where s is the spread of cost within one task (standard deviation / mean): 46 at s 0.25, 90
at 0.35, 117 at 0.40. Existing records give medians of 0.10 to 0.40 for a weighted token cost (the reviewer's
measurement on three runs; the weights were its assumption). U3b gives s for these tasks. M is then sized and asked for
with its episode count and its cost: with eight tasks, 6 runs per task and arm at 0.25, 12 at 0.35. At U3b's size, 24
per arm, a real saving of 15% is found about half the time (53% at s 0.25, 31% at 0.35), so the baseline's size is not
used for M. M runs Mid low first. If Mid low ships, Large runs at 3 runs per task and arm for the guard only; otherwise
Large runs at full size.

What the tests allow. The two tiers are two tests for (a) and two for (b), so a tool with no effect ships at most
about one time in ten. The guard at 48 episodes per arm sees a fall from 0.8 to about 0.6 and nothing smaller;
smaller falls are reported, not gated.

Changed after the review (H4, M7, M8). The first draft had "or tool on raises the first-attempt rate" with no
threshold: at 24 episodes per arm two arms with the same true rate differ by an episode or more in nearly nine runs of
ten, so a tool with no effect shipped 44% of the time, and the guard "no rate lower" blocked a good tool as often. The
cost test had no size. The greenfield guard was "within 8%" on two metrics, where 8% is the noise of a mean
(goals.md): a false drop of the tool was likely. The size bar was 25% for every file, which `arm64.zt` misses by its
shape (§3.2).

### 3.9 Tests and verify

- Unit tests in `compiler/file_doc.zt`.
- A golden job `doc_files` in `tests/golden.sh`, as `doc_cli` is, over a fixture program in `tests/doc_files/`: an
  entry, a library directory, two modules that declare the same private name, an aliased import, a private function
  with inferred effects, a contract, a test, a record variant. Expected output for the module view, `--short`, an item
  with uses, a `pub` item asked from its own module (the scope line and the importers line), a bare name found in two
  modules, a tuple variant and a record variant; errors for an unknown name, a missing file, a parse error and a type
  error elsewhere in the program.
- The usual verify of a compiler change: Ubuntu first, Docker or `--mac` for arm64 and the seeds.

## 4. What stays out, and what would bring it in

| Out | Why | Trigger |
|---|---|---|
| Types at a position (`file:line:col`) | No evidence yet that agents lack a local's type; E0225 asks for an annotation where inference fails | Stage M failures or transcripts that turn on a local's type |
| Refactoring commands (rename across a program) | The uses list finds the sites; the edit is the agent's | Stage M shows that the edits, not finding the sites, cost the API-change tasks |
| A server or LSP | Each query checks the program again: 0.37 s for the whole compiler. No incremental compilation ([optimizations](../optimizations.md)) | A query over 1 s on code agents work in, or more than 30 queries per episode |
| A program map (`--modules`) | The harness listing and `Glob` give the files; each module view starts with its imports | Transcripts that rebuild the import graph by reading many files' imports |
| Patterns, type annotations and struct literals in `used in`; the `match`es over an enum that have a `_` arm | Not resolved per site today (a struct literal is not recorded) | A stage M failure from a missed `match` arm, annotation or struct literal |
| A file under `lib/std/` | A std body imports `std.native` and does not check by path; std has no file above it to name as the root (§2.1) | Std tasks join the meter (§2.1) |
| A std name in the item form (`zontan doc main.zt std.fs.read_file`: where does this program read files) | The module view already marks each function that uses `fs`, inferred ones too | Transcripts that search a program for the callers of a std function |
| A filter or a limit for the module view | The item form and `--short` cut it; the largest views are about 48 KB (§3.2) | In stage M, module views of over 20 KB are more than a quarter of the tool-on arm's reading |
| `--json` | §3.1 | §3.1 |
| A Go column | §2.3 | §2.3 |

## 5. Later stages, named only

- **M**: measure step 2 on step 1's tasks (tool off and on) and on the thinking on 019-023, against the bars of §3.8,
  at the size §3.8 derives from U3b's spread.
- **C**: inputs generated from `requires` contracts, so an agent can exercise its code without writing tests of its
  own (the eval prompt forbids them, bench/README "Harness"). No codebase here has a `requires` today, so C needs a
  meter of its own.
- **T**: trap tasks against Go: small tasks built around the mistakes Zontan's rules exclude (a list or map changed
  through an alias, a nil value, a dropped error, an integer that wraps silently), each failed attempt classified in
  both languages. The pass rate on 019-023 is at the ceiling in both and cannot show a difference (§1). It is the
  meter a claim that agents make fewer such mistakes in Zontan would need.

## 6. Stages

| Stage | Work | Needs | Model, effort |
|---|---|---|---|
| U1 | Harness changes of §2.4, with tests | approval of this note | mid medium |
| U2 | The eight tasks: base and its tag, text, hidden cases failing on the base and passing on the change, accepted answers, regression list; the new compiler checks each base clean | U1 | mid medium |
| U3a | Pilot, 8 episodes; bytes per token measured, the replaceable-reading patterns read against the transcripts | the user's yes (API cost) | mid low |
| U3b | Baseline, 48 episodes; the go rule of §2.7; the spread that sizes M | the user's yes (API cost) | mid low |
| D1 | Module view and `--short`, golden job, size bar | go from U3b | large high |
| D2 | Item view with uses, record variants recorded (`body.zt`, `check.zt`), time bar | D1 | large high |
| D3 | SPEC row, `tooling`, `skill`, `libraries`; core tokens measured | D2 | mid medium |
| M | Tool off against on at the size of §3.8, the bars of §3.8 | the user's yes (API cost, asked with the episode count) | mid low |

D1-D3 stay on a branch until M decides; merging needs the user's yes.

**Closed after the pilot (2026-12-13, user's decision).** U1, U2 and U3a are done; the rest is not. The go rule of §2.7
is written for U3b, which did not run, so this is a decision on less evidence than the rule asks for.

- Records: [understand-u3a-mid-low](../../bench/results/understand-u3a-mid-low.jsonl). 8 of 8 passed, about $3.38 at
  API prices.
- Replaceable reading (§2.5): about 5-8% per episode on average, against the bar of 20%.
- Failed first attempts: one, 047, and none on a missed site. It failed on the wording of an error message that the
  hidden fixture expects and `task.md` does not give: a defect of the task, not fixed.
- Limits: eight episodes, one run per task, Mid low only, Large not tried. Without the 047 defect every first attempt
  passes, so the tasks were at the ceiling and §2.2 would have asked for two of them to be swapped before U3b.
- Reopen when an agent is seen failing on a missed site in a codebase too large to read, or reading whole modules for
  their signatures. Fix 047 and swap the two tasks first.

## 7. For approval

Points 1, 2, 3, 5, 8 and 9 changed after the review; 12 and 13 are new; 11 was not reviewed.

1. Step 1 before step 2; step 2 only on the go rule of §2.7 (replaceable reading at least 20% of what enters the
   context, or two missed-site failures).
2. The codebase: `compiler/` at the parent of past changes; `lib/` to read only (§2.1).
3. Eight tasks of four kinds, picked and graded as §2.2.
4. Zontan only, no Go column, with the trigger of §2.3.
5. The harness changes of §2.4: check per module with the base's compiler and seed, the base's SPEC, a runner for
   named cases, caps.
6. The tiers, runs and cost of §2.6; each run still asks for a yes and stops at the amount approved.
7. The surface of §3.1, without `--json` and without std bodies.
8. Uses listed within the program the named file starts, the count line naming that scope (§3.3, §3.4).
9. The bars of §3.8: cost per episode as the ship metric, 15% as the smallest saving worth shipping, M sized for 80%
   power, rates compared by Fisher's test.
10. The out list and its triggers (§4).
11. The check-fix metrics of §2.5, the off-the-ceiling rule of §2.2 and stage T named in §5.
12. The effect and contract lines ship with the view if the view passes §3.8, with no evidence of their own (§3.2).
13. The tasks' bases stay in the private history, kept by local tags that are not pushed (§2.2).

## 8. Changed after the review

One review, by a separate agent (model tier top), read the first draft e8cad092 and ran its checks on that tree: 4 HIGH,
9 MEDIUM, 10 LOW. Every finding is worked in; none is refused. For this revision the sizes, the call-line counts, the
first-line bytes, the per-module check time and the E0204 on a std path were measured again; the other measurements
named below are the reviewer's.

| Finding | Change |
|---|---|
| H1 check by entry hides almost every diagnostic | `check` stays per module with E0207 dropped (§2.4 item 2) |
| H2 std tasks cannot be checked or queried | `lib/` out of the tasks, the two std candidates dropped, std bodies out of step 2 with a trigger (§2.1, §3.1, §4) |
| H3 the go rule cannot say no-go | Replaceable reading, at least 20% of what enters the context; the pilot checks the classifier (§2.5, §2.7) |
| H4 the ship bar passes or fails by chance | Fisher's test for both rate clauses, the guard binds both, cost over all finished episodes, M sized for 80% power at a 15% saving (§3.8) |
| M1 today's checker and SPEC accept code the base's seed rejects | The base's SPEC, the base's compiler, then its seed on changed modules (§2.4 item 3) |
| M2 grading builds evict the cache and outrun the timeout | Private cache per grading, a narrow archive, a build timeout (§2.4 item 5) |
| M3 most candidates break the picking rules | Rules restated, candidates replaced from a pool of about 100 commits (§2.2) |
| M4 hidden tests and the regression set had no way to run | A runner for named cases, a timeout per case, a fixed list per task, nothing taken from the agent outside `compiler/` (§2.4 items 4 and 5) |
| M5 `used in` cannot list record variants | Two small checker changes in D2 (§3.3, §3.6) |
| M6 the item view prints a partial list without saying so | The count line names its scope; a line for a `pub` item asked from its own module (§3.3) |
| M7 the size bar is missed by one file; 16.7% does not reproduce | 13.6% with its definition; the bar is 25% over the whole and 35% per file (§3.2, §3.8) |
| M8 the greenfield guard is noisy | One metric, a significance test, one rerun, episode counts (§3.8) |
| M9 effect and contract lines would ship unmeasured | Stated, with approval point 12 (§3.2) |
| L1 018 is 1,567 Zontan lines | Corrected here and in bench/README and docs/findings |
| L2 115 call lines; `check_lets` | 109; `unsolved_lets` |
| L3 the 660 against 215 paragraphs are not from 019-023 | Said in §1 |
| L4 the working copy is 2,703 files | `tests/` left out: 181 files (§2.4 item 1) |
| L5 2.35 bytes per token is a Small figure for documentation | An estimate until the pilot measures it (§2.5) |
| L6 cost estimate | Cache reads to 9M, caps on turns and on a run's cost, an estimate for M (§2.4 item 9, §2.6) |
| L7 the bases live only in the private history | Tree id and a local tag; approval point 13 (§2.2) |
| L8 find-the-cause tasks | Two answers at most; the accepted list is the functions whose existing lines the fix changed (§2.2, §2.4 item 6) |
| L9 names in the file form | "As the named file would import it"; std names and a view filter are out with triggers; `--short` explained (§3.1, §4) |
| L10 reuse details | §3.6 |

## Sources read and not opened

Read: this repository only. `docs/goals.md` Goal 1; `docs/direction.md` (the packages and warnings rows);
`docs/sources.md` §4 and §10.1; `docs/agent-docs.md`; `docs/notes/subdir-import.md` (Decisions, alternatives);
`bench/README.md` (Harness, project tasks 017-018, program tasks, "Where the thinking goes"); `bench/harness.py`
(project tasks, grading, check); `bench/rewrite/commonmark/task.md` and `run_port.sh`; SPEC §1, §7, §8 and §10;
`lib/doc/tooling.md`; `compiler/doc_items.zt`; in `compiler/zontan.zt` `doc_command` and `print_effects`; in
`compiler/check.zt` `Checked`, `LoadedModule` and `infer_private_effects`; `compiler/types.zt` (`GlobalRef`,
`Origin`, `FnSig`); `compiler/ast.zt` (`FnDecl`, `Item`); `compiler/diag.zt`; `bin/zontan`; `tools/embed.zt`; the
records `run117` and `run-gate4-std-*`; `git log` of `compiler/` since 2026-11-20; the review's findings file (not in
the repository). The need came from an outside review
of release 0.2 that the user supplied (not in the repository), read in the session before this one. The check-fix
metrics, the off-the-ceiling rule and stage T came from a second such review (2026-12-11, not in the repository) and
from bench/README, Agents ("Can the agent offload verification to the checker?").

Outside sources: none read for this note. LSP is named in §4 as a kind of tool, from general knowledge; no
documentation or code of any language server, of `go doc` or of any other project was opened. `--short` follows the
existing `zontan doc <topic> --short` (858e5533).
