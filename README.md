# Zontan

Run code an AI agent wrote without a container: a Zontan run policy bounds files, hosts, variables and programs, at
0.001-0.004x a container's start time and 0.03-0.04x its memory. One known gap on Linux kernels before Landlock ABI 6:
a granted child program can signal other processes of the same user
([docs/capabilities.md](docs/capabilities.md), [measured](docs/notes/capability-eval.md)).

Zontan (`zontan`, files `.zt`) is a small, statically typed language written for AI coding agents to write. It
compiles straight to native executables with its own backends and needs no other toolchain: no C compiler, linker,
Node or Docker. The compiler is written in Zontan. Zontan was created by Hưng Quang Nguyễn.

**Status: release 0.1.** The syntax is frozen and the prelude is closed; several measured bars are missed (see
[Status](#status)). TLS and the cryptography have had no outside audit; report security problems through
[private vulnerability reporting](https://github.com/zontan-lang/zontan/security/advisories/new).

## What it is for

- **Safe to run agent-written code.** What a program may do is declared in `uses` on `main` (`io`, `fs`, `net`, ...),
  and a run policy (`--sandbox`, `--allow-read`, `--allow-net`, ...) narrows it further.
- **Fast static binaries.** Targets Linux arm64, Linux x86-64, macOS arm64, wasm and web pages. Value semantics
  throughout.
- **Cheap for an agent to learn.** The core spec, [SPEC.md](SPEC.md), is one file; `zontan doc <topic>` prints the rest.
  Diagnostics cite the section of the spec that states the rule, and `zontan check --fix` applies the mechanical fixes.

## Supported hosts

Linux arm64, Linux x86-64 and macOS arm64. Any other host prints an error and exits non-zero.

## Get the compiler

On macOS, fetch the released binary with `curl`. It is signed ad hoc, so macOS blocks a copy downloaded by a
browser:

```sh
curl -fLo zontan https://github.com/zontan-lang/zontan/releases/latest/download/zontan-macos-arm64
chmod +x zontan
./zontan doc
```

Or build from source: clone the repository and run `bin/zontan`. On first use (and after any change under
`compiler/`) it builds the compiler from the seeds in [bootstrap/](bootstrap/README.md) into `~/.cache/zontan`, then runs it:

```sh
git clone https://github.com/zontan-lang/zontan.git && cd zontan
bin/zontan doc
```

Put `bin/` on your `PATH` to call it as `zontan`.

## The commands

| Command | Does |
|---|---|
| `zontan check <file.zt> [--fix]` | Parse and type-check; `--fix` applies the fixes diagnostics carry; `--json` for machines |
| `zontan test <file.zt>` | Run the `test` blocks |
| `zontan run <file.zt> [args...]` | Run `main` |
| `zontan build <file.zt> [-o out] [--target ...]` | Write a static native executable (or a web page, wasm) |
| `zontan doc [topic]` | List the documentation topics, or print one |

`run`, `test` and `build` take a run policy before the file. `zontan doc tooling` has the details.

## A program

`main.zt`:

```
module main

import std.io (print)

fn greeting(name: Str) -> Str {
    "hello, ${name}"
}

test "greeting names the person" {
    assert greeting("Ada") == "hello, Ada"
}

fn main() -> Result[Unit, Str] uses io {
    print(greeting("world"))
    Ok(())
}
```

```sh
zontan check main.zt     # main.zt: ok
zontan test main.zt      # 1 passed, 0 failed
zontan run main.zt       # hello, world
zontan build main.zt -o hello && ./hello
zontan effects hello     # main uses io, then policy none
```

Leave out `uses io` and `check` fails with `` `print` needs the `io` effect; declare it with `uses io` (§7) `` and a fix.

## The standard library

From release 0.1 the syntax is frozen and the prelude is closed. A standard module is `stable` when an agent eval has
run against it; every other module is `preview` and its interface may still change.

| Module | Status |
|---|---|
| `std.io`, `std.fs`, `std.env`, `std.time`, `std.net`, `std.task`, `std.process`, `std.crypto`, `std.regex`, `std.json` | stable |
| `std.rand`, `std.unicode`, `std.text`, `std.flags`, `std.csv`, `std.compress`, `std.archive`, `std.postgres`, `std.web` | preview |

`zontan doc std.<name>` prints each one.

## Documentation

- [SPEC.md](SPEC.md): the language core, read first. `zontan doc spec` prints the same text.
- `zontan doc`: every topic, the standard modules in full and whole example programs (`cli`, `stdin`, `http-client`,
  `http-server`, `parallel`, `web-page`).
- [docs/direction.md](docs/direction.md): what Zontan is for and how it is measured.
- [docs/goals.md](docs/goals.md): the goals, today's measured values and every missed bar.
- [docs/capabilities.md](docs/capabilities.md) and [docs/sandbox.md](docs/sandbox.md): effects and run policy.
- [bootstrap/README.md](bootstrap/README.md): seeds, the bootstrap stages and the seed chain.

## Status

Measured numbers, from [docs/goals.md](docs/goals.md) (main 991fc3f, 2026-12-02, Linux arm64 container, M4 Pro):

- Time over 17 benchmark programs against the best of C/C++, Rust and Go: geomean 0.97x (lower is faster), with
  `http` 1.31x, `grid` 1.29x and `stats` 1.27x over the 1.25x bar.
- Peak memory, over the programs that use more than 5 MB: geomean 0.78x of the best. Hello starts in 0.085 ms.
- Agent tasks (five program-shaped tasks, hidden tests, against Go): pass rate equal to Go on the Small, Mid and Large
  model tiers ([bench](bench/README.md#agents)); output tokens per passed task 1.71x Go on Small, 1.10x on Mid, 0.77x on Large.

Known misses are listed under "Missed bars" in docs/goals.md, among them HTTP server tail latency and requests
per second, and the Mid output tokens. The Small token cost is reported there, not held to a bar.

## Licence

Apache-2.0 WITH LLVM-exception, for the whole repository: [LICENSE](LICENSE). The licence does not grant the name
"Zontan".

Code contributions wait for a contributor licence agreement: outside code enters this repository only under one, and
none exists yet. Issues and security reports are welcome.
