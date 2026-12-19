# Writer correctness: Zontan against Python (run1–run116)

Measured 2026-11-16. Raw results and their file names are in [bench/README](../bench/README.md); this file is the
summary. It answers one question only: does an agent write more correct code in Zontan than in Python? It does not.
The advice this study ended with, to stop adding features, has been replaced by the case of
[capabilities](capabilities.md): what Zontan offers goes to whoever runs agent-written code, not to the writer. The
measurements stand. Section numbers (§) of SPEC.md below are those of that date.

## Question

Zontan was designed for AI agents: static types, declared effects (`uses`), errors as values (`Result` and `?`), enums
with exhaustive `match`, value semantics, a checker with `--json` and fix-its. The hypothesis was that these rules make
an agent write correct code more often (fewer repair rounds, fewer silent bugs), by enough to pay for an unfamiliar
language.

Method: `bench/harness.py` gives the same model the same task twice, once writing Zontan (SPEC.md in the system
prompt), once writing Python. Measured: pass rate, rounds, first-try passes, thinking tokens. Most probes ran Small
at low effort (cheap, strongest signal); run1–run6 checked Large, Mid and Small at high effort, with the same
conclusion.

## Results

| Task | Size | Pass (Zontan / Python) | Thinking Zontan / Python |
|---|---|---|---|
| 001–009 (new, small) | 50–200 lines | 27/27 / 27/27, 1.00 rounds | 3210 / 908 (3.5x) |
| 010–011 (small edits) | | 6/6 / 6/6 | 3.3x |
| 012 tiny-interp | ~700 lines | 8/8 / 8/8 | ~30000 / 12224 (2.5x) |
| 013 tiny-arrays, 014 spreadsheet | | 5/5 / 5/5 each | 2.6x, 2.4x |
| 015 assembler, first try only | | 7/15 / 8/15 | 48827 / 22062 (2.2x) |
| 016 calc-cond (edit of 450 lines), first try only | | 15/15 / 15/15 | 6458 / 2742 (2.4x) |
| 017 mini-cond (edit of 1200 lines), first try only | | 15/15 / 13/15 (p 0.48) | 10758 / 5949 (1.8x) |
| 018 mini-modules (017 split into 14 modules, the agent reads files with tools), first try only | 1567 Zontan lines | 14/15 / 14/15 | 10473 / 8381 (1.25x) |

**The cost was measurable and stable.** Zontan took 1.8–3.5x the thinking of Python on every task, model and effort.
The ratio falls as tasks grow (3.5x on small ones, about 2x at 1000 lines and more), because learning the language is a
fixed cost.

**A correctness gain never appeared.**

- Pass rate was saturated on both sides over 001–014. When the first failures showed (015), both languages failed at the
  same rate and for the same reason: the task was misread.
- 016 and 017 were built so that exhaustive `match` could help: adding an AST variant touches 7–13 traversal functions,
  and the Python starter falls silently through a default branch. Result: 0 of 60 agents missed a function, in either
  language, and the Zontan checker raised no E0239. The agents read all the code and added the branches.
- Python failed twice on 017: once calling `fold` with its old signature (Zontan would have reported the arity, the one
  case where the checker would have helped), once misreading the task on purpose. The difference is not significant.
- The checker as a tool: every agent called `check` once, on its final draft, and nearly every draft was clean. What it
  caught were name clashes (`test` is a keyword, `sum` a prelude name), not logic errors.

## Where the cost is

- **Rules, not syntax.** `pysub` (Zontan's rules written as typed Python) cost almost as much as Zontan (001–009: 5445
  against 4956; 012: 42647 against 49937), where plain Python took 960 and 16577.
- **Value semantics is the largest part on stateful programs.** Bisecting `pysub` on 012, allowing free mutation took
  30% off; each other group of rules (annotations, effects, contracts, methods, frozen dataclasses) was within noise.
- **Errors as values** cost much in the first measurement (-29% to -33% without them), but the repeat did not reproduce
  the gap between checked and unchecked exceptions; Zontan kept `Result` and `?`.
- **Thinking is planning before the first draft**, not re-checking: telling the agent to check early (`--check-first`)
  changed nothing.

## What reduced thinking (taken into SPEC.md or the harness)

| Change | Effect |
|---|---|
| A complete example module (§13) | -16% (001–009) |
| Shadowing of local variables allowed | -10% |
| A `check` tool and "write fast, let the checker catch mechanical errors" (`--draft-first`) | -27% (001–009), -35% (012); Python also fell 14% and 37% |
| `mut` parameters (inout, copy-in/copy-out) | -21% on 012, small tasks unchanged |
| Interpolation `"${expr}"` in place of `"{expr}"` | no more mis-lexed `"{"`; thinking unchanged |
| `test` a keyword only at item level | rejected drafts 4/15 to 1/15; thinking within noise |
| §14: one example module of stateful patterns (cursor, machine, `Flow`, scopes as a stack of `Map`, ...) | -10.9% on 012 (24 against 24 runs, z -2.74, reproduced), -8.8% on 014 (z -1.47) |

Only changes that **alter the shape of the whole program** (`mut` parameters) or **let the agent check less itself**
(the tool with draft-first) reduced thinking.

## What did not

Cutting the spec (§10–§12, §7), a "differences from Rust" list, a second §13 example, a §13 example using `mut`,
tuples, nested strings in interpolation (kept, since it removed a limit), reusing module function names for variables,
effect inference for private functions, inout inference (dropping `mut`), index assignment `xs[i] = e`, bit operators
`band`/`bor`/..., prompting for an early check. A Python spec as long as SPEC.md in the Python prompt also cost only a
few percent: prompt length is not the cost.

Replacing a helper the agent writes anyway with a builtin does not reduce planning, and neither does shorter spec text.

## Conclusions

1. For these agents (Small, Mid and Large), on tasks up to 1200 lines that the agent can read whole, Zontan is
   **about 2–3.5x more expensive in thinking and not more correct** than Python.
2. Zontan's safety rules (exhaustive match, arity, effects) had nothing to catch, because agents do not make those
   mistakes when they can read all the code. Their real mistake is misreading the task, which no language catches.
3. The levers on cost are used up: the latest rule relaxations are all within noise.

## Last experiment: many modules (018)

017 was split into 14 modules. The prompt held no code, the agent had to find the places to change with Read, Grep and
Edit, and the Zontan checker reports 12 E0239 across 8 modules if they are missed. Result (Small low, 15 runs a side,
first try only): 14/15 on both sides, and the checker rejected no Zontan draft. Every agent in both languages read
**all 14 files** before editing, so "sees only part of the code" never happened: about 1500 lines are still cheap to read
whole. The two failures were misread tasks, one a side.

The hypothesis that the checker makes an agent write more correct code was not confirmed at any size measured (50 to
about 1500 lines, one file or 14 modules). A codebase of tens of thousands of lines would be needed for an agent to leave
code unread; it is expensive to build, and there is no concrete reason to expect a different result.
