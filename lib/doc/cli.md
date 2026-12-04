# Program: command-line tool over a directory

`wordcount <dir> [--ext EXT] [--top N]` counts the lines and words of every file in `<dir>` whose name ends with
`EXT` (default `.txt`), then prints the `N` most frequent words (default 3).

- `std.flags` reads the options (`zontan doc std.flags`): they may come before or after the positional argument, and
  `-n 5`, `--top=5` and `-vn5` all work. A missing value, an unknown option, a bad number or a second path is a usage
  error: `error: ...` and the `usage:` line on stderr, exit code 2. `--help` prints the help and exits 0.
- A check the spec cannot express (`--top` at least 1) calls `usage_error` after the parse.
- `list_dir` gives sorted names; `is_dir` and a suffix filter pick the files; paths are built as `"${dir}/${name}"`.
- A file that cannot be read does not stop the run: the error is collected, the other files are still reported, and
  the program ends with exit code 1 (`main` returns `Err`) after printing everything else.
- A `mut` map parameter accumulates across files; pure functions are covered by a `test` block.
- To let it read only that directory, run it under a policy: `zontan run --allow-read=./notes main.zt notes`
  (`zontan doc tooling`); a path outside `notes` then fails with `PermissionDenied`.

```
module main

import std.io (print, eprint)
import std.fs (read_file, list_dir, is_dir, FsError)
import std.flags (Flag, parse_flags, parse_flags_from, usage_error, arg, str_flag, int_flag, bool_flag, short)

struct FileCount {
    name: Str,
    lines: Int,
    words: Int,
}

struct WordCount {
    word: Str,
    count: Int,
}

fn spec() -> List[Flag] {
    [
        arg("dir", "folder to scan"),
        str_flag("ext", ".txt", "suffix of the files to count"),
        int_flag("top", 3, "how many words to print").short("n"),
        bool_flag("verbose", "print each file name before its counts").short("v"),
    ]
}

fn describe(e: FsError) -> Str {
    match e {
        NotFound(path) => "${path}: not found",
        PermissionDenied(path) => "${path}: permission denied",
        Other(reason) => reason,
    }
}

fn count_text(name: Str, text: Str, freq: mut Map[Str, Int]) -> FileCount {
    let mut lines = 0
    let mut words = 0
    for line in text.split("\n") {
        let found = line.split(" ").filter(fn(w) { w != "" })
        if found.len() > 0 {
            lines += 1
        }
        for w in found {
            let word = w.lower()
            freq[word] = freq.get(word).unwrap_or(0) + 1
            words += 1
        }
    }
    FileCount { name: name, lines: lines, words: words }
}

fn top_words(freq: Map[Str, Int], n: Int) -> List[WordCount] {
    let rows = freq.entries().map(fn(e) { WordCount { word: e.key, count: e.value } })
    rows.sort_by(fn(a, b) { a.count > b.count || (a.count == b.count && a.word < b.word) }).take(n)
}

fn matching_files(dir: Str, ext: Str) -> Result[List[Str], Str] uses fs {
    let names = list_dir(dir).map_err(fn(e) { "cannot list ${dir}: ${describe(e)}" })?
    Ok(names.filter(fn(name) { name.ends_with(ext) && !is_dir("${dir}/${name}") }))
}

fn main() -> Result[Unit, Str] uses io, env, fs {
    let f = parse_flags("wordcount", spec())
    if f.ints["top"] < 1 {
        usage_error(f, "`--top` must be at least 1")
    }
    let dir = f.strs["dir"]
    let mut freq: Map[Str, Int] = empty_map()
    let mut counts: List[FileCount] = []
    let mut failures: List[Str] = []
    for name in matching_files(dir, f.strs["ext"])? {
        if f.bools["verbose"] {
            eprint("reading ${dir}/${name}")
        }
        match read_file("${dir}/${name}") {
            Ok(text) => counts = counts.push(count_text(name, text, mut freq)),
            Err(e) => failures = failures.push(describe(e)),
        }
    }
    for c in counts {
        print("${c.name} ${c.lines} ${c.words}")
    }
    print("total ${counts.map(fn(c) { c.lines }).sum()} ${counts.map(fn(c) { c.words }).sum()}")
    for w in top_words(freq, f.ints["top"]) {
        print("${w.word} ${w.count}")
    }
    for f in failures {
        eprint("cannot read ${f}")
    }
    if failures.len() > 0 {
        return Err("${failures.len()} file(s) could not be read")
    }
    Ok(())
}

test "options in any order" {
    let f = parse_flags_from("wordcount", spec(), ["-n", "5", "notes", "--ext", ".md"])?
    assert f.strs["dir"] == "notes" && f.strs["ext"] == ".md" && f.ints["top"] == 5 && !f.bools["verbose"]
    assert parse_flags_from("wordcount", spec(), ["notes"])?.ints["top"] == 3
    assert parse_flags_from("wordcount", spec(), ["notes", "--top"]) == Err("`--top` needs a value")
    assert parse_flags_from("wordcount", spec(), ["notes", "--top", "x"]) == Err("`--top` needs an integer, got `x`")
    assert parse_flags_from("wordcount", spec(), ["a", "b"]) == Err("unexpected argument `b`")
    assert parse_flags_from("wordcount", spec(), ["-x", "a"]) == Err("unknown option `-x`")
    assert parse_flags_from("wordcount", spec(), []) == Err("missing <dir>")
}

test "counts lines and words" {
    let mut freq: Map[Str, Int] = empty_map()
    assert count_text("a.txt", "The cat\n\nthe  dog\n", mut freq) == FileCount { name: "a.txt", lines: 2, words: 4 }
    assert top_words(freq, 2) == [WordCount { word: "the", count: 2 }, WordCount { word: "cat", count: 1 }]
}
