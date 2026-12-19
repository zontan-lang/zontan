# Tooling

| Command | Meaning |
|---|---|
| `zontan check <file> [--json] [--fix]` | Parse and type-check; `--fix` also applies every `fix` to the file |
| `zontan test [<policy>] [<limits>] <file> [--json] [--no-opt]` | Run `test` blocks; `zontan test std.crypto` runs a standard module's own tests |
| `zontan run [<policy>] [<limits>] [--no-opt] <file> [args...]` | Run `main`; `args()` returns `args` |
| `zontan effects <file\|binary> [--json]` | Print `main`'s `uses` and the union of the tests' `uses`; for a built executable, its `uses`, the policy it enforces (`policy none` without one) and its limits (a `limits` line only when set) |
| `zontan doc [<topic> [<name>\|--short]\|<name>\|all]` | Lists the documentation topics, prints one, or `all` of them in order; `<name>` prints one function, type or variant: its import, its rows or signatures and the rules that name it, from every module that has it (`zontan doc parse_json`; one topic: `zontan doc std.net read`, `zontan doc net.read`); `--short` prints only a topic's import, tables and signatures |
| `zontan --version` | Prints the compiler version (`zontan version` is the same) |
| `zontan build [<policy>] [<limits>] <file> [-o <out>] [--target web\|wasm\|linux-arm64\|linux-x86-64\|macos-arm64] [--no-opt] [--test]` | Compile `main` to a native executable (`linux-*`: static ELF, `macos-arm64`: Mach-O calling libSystem; `linux` and `macos` name the arm64 targets; default: the host, `linux-arm64` on wasm), or to `<out>.wasm`, run with `zontan run <out>.wasm`; `--target web` builds a page whose `main` calls `start` (std.web): `-o <name>.html` (the default, `<stem>.html`) writes one self-contained file that opens in a browser, `-o <name>.js` writes the module and `<name>.wasm` beside it, and `zontan run <name>.wasm < script` plays the page like `zontan run`; `-o *.html` and `-o *.js` need `--target web`; `--test` compiles the `test` blocks instead, into an image run as `<out> <file> [--json]` with the output of `zontan test` |

A `<policy>` confines the program and `<limits>` bound its memory and CPU time (both below); `build` embeds them in the executable.

`--session` (run, build, test; before the file) runs a `std.desktop` program against the reference session of `zontan doc std.desktop`; without it such a program is E0305, except a program (not its tests) for `macos-arm64`, which runs for real.

`--no-opt` (run, build, test) skips every optional IR pass. Output, aborts and exit codes are the same with and without it; only speed
and memory differ.

`zontan doc` with an unknown topic or name exits with `2` and names the closest topic or item. A name that is also a topic (`regex`, `text`) prints the topic and, on stderr, the `<topic>.<name>` spelling of the item.

Exit codes: `0` ok, `1` diagnostics, test failures, an abort or `main` returning `Err`, `2` usage or internal error.
A program that calls `exit(code)` exits with `code`.

`zontan test` and `zontan run` first check the file and its imports; if there are diagnostics they print them (as
`zontan check` would) and run nothing. Run them from the directory that holds the modules, since file paths in the
program are relative to the working directory.

`zontan test <file>` runs every `test` block of that file in order. Each test starts fresh, and an abort fails only
that test. A test passes when its block finishes without aborting. While tests run, `print` writes to stderr.
Output lists only the failures, then a count:

```
test "total multiplies price by qty" failed:
  billing.zt:12:5: index 3 is out of bounds for a list of length 3
    called from billing_test.zt:4:12
1 passed, 1 failed
```

`zontan test <file> --json` prints one object:

```json
{"file":"billing_test.zt","ok":false,"passed":1,"failed":1,"tests":[
  {"name":"empty list","ok":true},
  {"name":"total multiplies price by qty","ok":false,"failure":{
    "message":"assertion failed: `total(items) == 6`\nleft: 5\nright: 6",
    "file":"billing_test.zt","start":{"line":9,"col":12},"end":{"line":9,"col":29},
    "trace":[]}}]}
```

`file` is the path of the module where the failing expression is (below the directory of the file the command named: `shapes/area.zt`; a module in that directory shows its file name), `trace` lists the call sites from innermost
to outermost, and a failed `assert a == b` (or any comparison) adds `left:` and `right:` lines in Zontan syntax.

`zontan run <file>` calls `main`. If `main` returns `Err(message)`, it prints `error: message` to stderr; an abort
prints its location, message and call sites to stderr.

The `--json` output is one object per invocation:

```json
{"file":"a.zt","ok":false,"diagnostics":[
  {"code":"E0007","message":"value and function names must be snake_case: `getUser` should be `get_user`",
   "start":{"line":3,"col":4},"end":{"line":3,"col":11},
   "fix":{"start":{"line":3,"col":4},"end":{"line":3,"col":11},"replacement":"get_user"}}]}
```

Lines and columns are 1-based, columns count characters, and `end` is exclusive. When `fix` is present, applying the
replacement resolves the diagnostic.

`zontan check <file> --fix` applies the fixes, checks again, and repeats until no diagnostic has a fix; it rewrites
the file only if something changed. It first prints one `<file>:<line>:<col>: fixed[<code>]: <edit>` line per applied
fix (positions in the text as it was before that edit), then the remaining diagnostics as `check` would; with
`--json`, the object gains a `"fixed"` list of the applied diagnostics. The exit code reflects the remaining
diagnostics. Write the whole draft, run `check --fix`, then fix by hand only what is left.

Every type and name diagnostic cites the section of `zontan doc spec` that states the rule, e.g. `(§5)`. Codes: `E00xx` lexer, `E01xx` parser, `E02xx` names and types, `E03xx` effects.

## Run policy

Without a policy a program may do whatever its `uses` list allows. Under a policy, a call outside it fails with the
error it already has (`PermissionDenied` for files, `NetOther` for the network, `Err` for `run`) whose text names the
flag to add, and prints one `zontan: denied ...` line to stderr; `exists` and `is_dir` give `false`, `getenv` gives
`None`, `exec` aborts. `main` (or a test) declaring `fs`, `net` or `process` with no grant of that kind is E0302.
Policy flags with `--target wasm` or `--target web` are a usage error; a web page instead may not declare `fs`, `env`,
`task` or `process` on `main` (E0303) nor call a function that blocks (std.net waits, `sleep_millis`, stdin reads:
E0304), and a wasm program may not reach a `std.net` socket call (E0304). A function passed as a value counts as a call.

| Flag | Allows |
|---|---|
| `--sandbox` | nothing beyond `io`, `time`, `rand`, `task`, `args()` and `exit()`, which are always allowed |
| `--allow-read[=<paths>]` | `read_file`, `read_bytes`, `read_lines`, `read_chunks`, `list_dir`, `exists`, `is_dir` |
| `--allow-write[=<paths>]` | `write_file`, `write_bytes`, `create`, `append_file`, `make_dir`, `remove_file`, `remove_dir` |
| `--allow-net[=<hosts>]` | `connect`, `listen`, `http_get`, `http_post`, `http_request` to each `host` or `host:port` |
| `--allow-env[=<names>]` | `getenv` of each name |
| `--allow-run[=<programs>]` | `run` of each program name (looked up in `PATH` once at start) or path |
| `--allow-desktop`, `--allow-keys` | `std.desktop`: the menu bar item and the window; the keys of every application. No list |

Items are comma-separated, a flag without `=` allows every item of its kind, and flags repeat. A path grants a
directory and everything beneath it, or one file; a relative path starts at the directory the program starts in; a
path that does not exist yet may be created (`--allow-write=./out` lets the program make `out`, nothing else in `.`).
Writing does not imply reading. `..` and symlinks cannot leave a granted path, and a denial looks the same whether the
target exists or not. Once a request stands on a granted directory, a `..` above it is denied: with
`--allow-read=.,../data`, the relative `../data/x` is denied, while `/abs/path/data/x` is allowed. `Command.dir` must
lie within a read or write path. A run grant the program could write (`--allow-run=./bin/tool --allow-write=./bin`) is a
usage error, exit `2`.

A kernel layer (Linux Landlock and seccomp, macOS `sandbox_init`) also binds the program and every child of `--allow-run` to the read and write grants, the system programs and libraries, and the network grants. Where the kernel cannot apply it (qemu-user, old kernels, gVisor), the program still runs but `run` returns `Err("git: not started: no OS sandbox here ...")` after one start line.
On macOS grant `$(xcrun -f git)`, not `/usr/bin/git`, and set `HOME` to a granted directory in `Command.env`.

```
zontan run --allow-read=./in --allow-write=./out main.zt in/orders.json
zontan run --allow-net=api.example.com:443 --allow-env=API_TOKEN sync.zt
zontan build --allow-read=/srv/data --allow-net=127.0.0.1:8080 server.zt -o server
```

## Run limits

`<limits>` = `--max-memory=<n>k|m|g` and `--max-cpu-time=<seconds>`, each at most once, independent of the policy. A size
needs a unit (`256m`; at least `1m`). `--max-memory` counts the heap and the stacks of every task together: at the
limit the task aborts with `out of memory: over --max-memory=256m` (exit 1 in `main`). `--max-cpu-time` stops the whole
program with `zontan: stopped: over --max-cpu-time=10` and exit 1. Child programs of `--allow-run` are not bound by
`--max-memory` and inherit the CPU limit. Both flags are a usage error with `--target wasm` or `--target web`.

```
zontan run --max-memory=256m --max-cpu-time=10 main.zt
```

Format (a convention, never a diagnostic): 4-space indentation, one statement per line, a trailing comma in multi-line lists, at most 100
columns per line.
