# Zontan

Run code an AI agent wrote without a container: a Zontan run policy bounds files, hosts, variables and programs, at
0.001-0.004x a container's start time and 0.03-0.04x its memory. One known gap on Linux kernels before Landlock ABI 6:
a granted child program can signal other processes of the same user
([docs/capabilities.md](docs/capabilities.md), [measured](docs/notes/capability-eval.md)).

Zontan (`zontan`, files `.zt`) is a small, statically typed language written for AI coding agents to write. It
compiles straight to native executables with its own backends and needs no other toolchain: no C compiler, linker,
Node or Docker. The compiler is written in Zontan. Zontan was created by Hưng Quang Nguyễn.

**Status: release 0.3.** The syntax is frozen and the prelude is closed; several measured bars are missed (see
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

## Targets

What `tools/verify.sh` and CI check per target (sources: [tools/verify.sh](tools/verify.sh),
[ci.yml](.github/workflows/ci.yml), [Status](#status), [docs/goals.md](docs/goals.md)).

| Target | Verified on | CI | Speed, release 0.2 (20 programs; bar 1.25x the best reference) | Not checked |
|---|---|---|---|---|
| Linux arm64 | Docker `linux/arm64` on an Apple Silicon Mac (golden, fuzz seeds 1-5, seed chain replay when the seeds changed) | `ubuntu-24.04-arm`, manual dispatch only | 1.07x | a real arm64 Linux machine in every verify |
| Linux x86-64 | an Ubuntu x86-64 machine (`verify.sh --host`; fuzz only when `ZT_FUZZ_SEEDS` is set) | `ubuntu-24.04`, on pushes to main and pull requests (not for `docs/**` only) | 1.52x, bar missed and accepted; the code is the arm64 code translated ([docs/x86_64.md](docs/x86_64.md)) | |
| macOS arm64 | `verify.sh --mac` (golden, `tests/desktop_real`) | `macos-15`, manual dispatch only | not measured as a whole | |
| wasm | golden and the compiler's fixed point through the engine in every verify except `--quick`; browser check with `ZONTAN_WEB_BROWSER=1` only in `--mac` | the `--host` run on every CI push | no bar | the browser leg in CI |
| Web page | `tests/web` in golden on every host; browser tests only in `--mac` | as wasm | table app 1.90x hand-written JavaScript against a 1.5x bar, missed; counter page 27.6 KB brotli against 20 KB, missed | the browser leg in CI |

`std.desktop` runs on macOS only: `build`, `run` and `test` report E0305 elsewhere unless `--session` is given.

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
| `std.io`, `std.fs`, `std.env`, `std.time`, `std.net`, `std.task`, `std.process`, `std.crypto`, `std.regex`, `std.json`, `std.rand`, `std.unicode`, `std.text`, `std.csv`, `std.compress`, `std.archive`, `std.flags` | stable |
| `std.web`, `std.path`, `std.url`, `std.desktop`, `std.smc`, and `http_follow`, `http_follow_bytes` and `Followed` of `std.net` | preview |

`zontan doc std.<name>` prints each one.

Libraries are copied into a program's directory: [zontan-csv](https://github.com/zontan-lang/zontan-csv),
[zontan-toml](https://github.com/zontan-lang/zontan-toml) and
[zontan-postgres](https://github.com/zontan-lang/zontan-postgres) (the PostgreSQL client that was `std.postgres` in 0.1).

## Documentation

- [SPEC.md](SPEC.md): the language core, read first. `zontan doc spec` prints the same text.
- `zontan doc`: every topic, the standard modules in full and whole example programs (`cli`, `stdin`, `http-client`,
  `http-server`, `parallel`, `web-page`).
- [docs/direction.md](docs/direction.md): what Zontan is for and how it is measured.
- [docs/goals.md](docs/goals.md): the goals, today's measured values and every missed bar.
- [docs/capabilities.md](docs/capabilities.md) and [docs/sandbox.md](docs/sandbox.md): effects and run policy.
- [bootstrap/README.md](bootstrap/README.md): seeds, the bootstrap stages and the seed chain.

## Status

Measured numbers, from [docs/goals.md](docs/goals.md). Speed and memory were not measured again for 0.3; they are release 0.2's: main 82b3d5bf, 2026-12-05, best of 3, one
core, Linux containers (arm64 on an M4 Pro, x86-64 on an Ubuntu host); full tables in
[bench/perf/README](bench/perf/README.md#goal-4-for-release-02-arm64-and-x86-64-2026-12-05-main-82b3d5bf).

| Zontan / best of C/C++, Rust and Go (lower is faster) | linux-arm64 | linux-x86-64 |
|---|---|---|
| Time, 17 benchmark programs, geomean | 0.96x | 1.35x |
| Time, with the three shapes added in 0.2 (call-heavy recursion, a `Bytes` interpreter, a parser), geomean | 1.07x | 1.52x |
| Programs over the 1.25x bar | bytecode 2.72x, calls 2.05x, `http_server` 1.72x, parser 1.39x, http 1.34x, stats 1.27x | 18 of 21, from interp 1.28x to bytecode 4.61x |
| Peak memory, programs over 5 MB, geomean | 0.80x | 0.81x |

x86-64 is slower because its code comes from the arm64 code through a translator; that miss is accepted for 0.2 and
0.3, the arm64 fixes carry over, and selecting x86-64 code from the IR is planned after 0.3. Hello starts in 0.085 ms (2026-12-02). Agent tasks (five program-shaped tasks, hidden tests,
against Go, 2026-12-02): pass rate equal to Go on the Small, Mid and Large model tiers ([bench](bench/README.md#agents)); output tokens per passed task 1.71x Go on
Small, 1.10x on Mid, 0.77x on Large.

Every missed bar is a row under "Missed bars" in docs/goals.md with its measured cause and a decision, among them
HTTP server tail latency and requests per second, the x86-64 rows and the Mid output tokens. The Small token cost is reported there, not held to a bar.

## Licence

Apache-2.0 WITH LLVM-exception, for the whole repository: [LICENSE](LICENSE). The licence does not grant the name
"Zontan".

Code contributions wait for a contributor licence agreement: outside code enters this repository only under one, and
none exists yet. Issues and security reports are welcome.
