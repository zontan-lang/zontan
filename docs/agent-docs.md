# Agent documentation

How Zontan's documentation reaches an agent, and why it has this shape. Measurements are in
[goals.md](goals.md#goal-1-agents-use-zontan-easily).

## Layout

- `SPEC.md` is the core: §1-§8 (files, lexical structure, types, declarations, expressions, errors, effects,
  contracts and tests), §9 the prelude table and one table of the standard modules with their main items and
  effects, §10 the commands, §11 the cost model, §12 one `module main` program. 36.8 KB, 15.8k Small tokens (2026-12-03)
  (the previous single-file spec was 51 KB, 21.7k tokens).
- `lib/doc/<name>.md` holds every other topic; `lib/doc/topics` lists them in order, one line each: name, spaces, a
  one-line summary. The topic `spec` is `SPEC.md` itself.
- Reference topics: `prelude` (every signature and exact rule), `bytes`, `std.io`, `std.fs`, `std.env`, `std.time`,
  `std.rand`, `std.net`, `std.task`, `std.json` (full signatures, semantics, a tested example), `tooling` (output
  formats, `--fix`, build targets), `grammar`, `patterns` (stateful shapes, one tested module).
- Program topics (cookbooks): `cli`, `stdin`, `http-client`, `http-server`, `parallel`. Each opens with what it
  shows, then one `module main` program with tests, written in a different domain from the eval tasks and run by hand
  once (a fixture directory, a 3M-line pipe, a fixture HTTP service with 503s and 404s, curl against the server, a
  ranges file over tasks).
- `libraries`: the layout of a library (a directory of modules copied into the program, imported by `import dir.module`), its conventions and how a program tests it. Packages stay given up ([direction](direction.md) §6.3).
- `skill` is an agent skill, a `SKILL.md` (`name: zontan`): read `zontan doc spec`, list topics, copy a program topic's
  shape, write the whole draft, `zontan check --fix`, then test, run or build. Install by saving it as
  `zontan/SKILL.md` in the agent's skills directory.

## Serving

`tools/embed.zt` embeds `lib/doc/topics`, `SPEC.md` and every topic file into `compiler/stdlib.zt` as
`doc_topics() -> List[DocTopic]` (regenerate with `bin/zontan run tools/embed.zt` after editing a topic). The binary
alone is then a complete documentation source:

- `zontan doc` prints how to use it, then one padded `name  summary` line per topic.
- `zontan doc <topic>` prints the topic byte for byte (an exact name, else `std.<topic>`, so `zontan doc net` works).
- `zontan doc all` prints every topic in listing order, separated by a blank line.
- `zontan doc <name>` for a name that is not a topic prints that item from every item topic (`std.*`, `prelude`,
  `bytes`) that defines it, a blank line between topics: the import line, the rows that define it, the other rows
  naming it inside a code span, the signature lines that define it in one fence, then the bullets and paragraphs
  naming it inside a code span, under their `##` heading. Defining rows come only from tables headed `Item` or
  `Function` without a `Module` column; the names of a topic's import block, `enum X { ... }` spans and `Also `x``
  in a meaning cell define items too. `zontan doc <topic> <name>` and `zontan doc <topic>.<name>` look in one topic
  (and name the topics that have the item when it lacks it). Example fences are never printed. A name that is also
  a topic prints the topic, with a stderr note naming the `<topic>.<name>` spelling.
- `zontan doc <topic> --short` prints the title, the import block, every table row and every signature line.
- An unknown name prints `unknown topic or item `x`` to stderr and exits with 2, followed by the closest item, near
  names or the closest topic, else `; run `zontan doc` for the list`. A topic that lacks the item prints `topic `t`
  has no item `x`` with the same hints; an unknown topic before an item or `--short` prints `unknown topic `x``.

## Keeping it true

`tests/golden.sh` has one job per markdown file (`SPEC.md`, `lib/doc/*.md`): it extracts every fenced block whose
first line starts with `module `, writes it as `<module>.zt` in a fresh directory and runs `zontan test` when it has a
`test "` line, else `zontan check`. Under the wasm golden, programs that import `std.net` or `std.task`, read standard
input as a stream or use `Bytes` are only checked. The `doc_cli` job compares `zontan doc <name>` with each file,
which catches a stale `compiler/stdlib.zt`, checks the exit codes of `zontan doc` and an unknown topic, and checks one
item (`parse_json`), `std.net --short` and the hint for a misspelled item.

## Why SPEC.md stays the core

Diagnostics cite `§1`-`§9` of the spec, so the core keeps that numbering and its name: the file agents read first is
the file the checker points at. Checker rejections in run 125 named the core's gaps (`exit[Unit](2)`, `module orders`
in `main.zt`, missing imports, missing `mut`), so the core states type-argument inference, `main.zt` starting with
`module main` and `exit(2)` as a function's value, and its program in §12 is a `module main` CLI.

## Token measurement

The agent CLI with Small on a file, minus the same call on an empty file, in a temporary directory (run from the
repository, the project memory inflates the count). Small averages about 2.35 bytes per token on these files; the
older bytes / 4.5 estimate undercounted by half.

| Text | Bytes | Small tokens |
|---|---|---|
| Old single-file `SPEC.md` (6fcf56e) | 51 KB | 21.7k |
| Core `SPEC.md` (2026-12-03, `--tools "" --strict-mcp-config --setting-sources ""`) | 36.8 KB | 15.8k |
| `zontan doc all` (every topic) | 98.8 KB | 42.4k |

## Harness

`bench/harness.py --docs {core,all,tool}` picks what a Zontan agent gets: `core` (default) puts `SPEC.md` in the system
prompt and adds a `doc` tool to the checker's MCP server (`ZONTAN_BIN doc <topic>`, stdout or the error); `all` puts
the output of `zontan doc all` in the prompt and offers no `doc` tool; `tool` gives only the `doc` tool, the
fresh-sandbox case. Records carry `docs` and `doc_calls` (topics in call order, `""` for the listing).

## Result

Run 127-129 (Small low, programs 019-023, 8 runs): the core plus the `doc` tool passes 40/40 first try with 9286
output tokens per pass (11073 with the old spec, Go 5896) and 5244 thinking (6973, Go 2299); `--docs all` gives the
same output with twice the cache reads; the doc tool alone (fresh sandbox) passes 40/40 with 25.7k fresh input. Full
table: [goals.md](goals.md#targets-and-todays-value).
