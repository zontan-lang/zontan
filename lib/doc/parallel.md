# Program: parallel work with tasks

`primes <ranges_file> [--workers N]` reads lines `<name> <low> <high>` and prints, for each line in input order,
`<name> <count>`: how many primes lie in `low..high` (end-exclusive). The ranges are independent, so they run in
parallel tasks, at most `N` (default 4) at a time.

- The whole input is validated before any task starts; a bad line is an error with its line number (exit 1).
- `spawn(fn() { ... })` starts a task whose lambda captures a copy of the job; the task returns its result instead
  of printing, and the parent prints after `wait`, so output stays in input order.
- Tasks run in windows: spawn up to `N`, wait for each in order, then start the next window.
- `wait` returns `Err(report)` when a task aborted; `main` returns that as its error (exit 1).
- Options may come before or after the path; usage errors exit with 2.

```
module main

import std.io (print, eprint)
import std.env (args, exit)
import std.fs (read_file)
import std.task (spawn, wait, Task)

struct Options {
    path: Str,
    workers: Int,
}

struct Job {
    name: Str,
    low: Int,
    high: Int,
}

fn parse_options(argv: List[Str]) -> Result[Options, Str] {
    let mut path: Option[Str] = None
    let mut workers: Option[Int] = None
    let mut i = 0
    while i < argv.len() {
        let arg = argv[i]
        if arg == "--workers" {
            if workers.is_some() {
                return Err("--workers given twice")
            }
            let value = argv.get(i + 1).ok_or("--workers needs a value")?
            let n = to_int(value).ok_or("--workers needs a number, got `${value}`")?
            if n < 1 || n > 64 {
                return Err("--workers must be 1 to 64")
            }
            workers = Some(n)
            i += 2
        } else if arg.starts_with("-") {
            return Err("unknown option `${arg}`")
        } else if path.is_some() {
            return Err("unexpected argument `${arg}`")
        } else {
            path = Some(arg)
            i += 1
        }
    }
    Ok(Options { path: path.ok_or("missing <ranges_file>")?, workers: workers.unwrap_or(4) })
}

fn usage(reason: Str) -> Options uses io, env {
    eprint("usage: primes <ranges_file> [--workers N]: ${reason}")
    exit(2)
}

fn parse_job(line: Str) -> Option[Job] {
    match line.split(" ") {
        [name, low, high] if name != "" => {
            let job = Job { name: name, low: to_int(low)?, high: to_int(high)? }
            if job.low < 0 || job.high < job.low { None } else { Some(job) }
        }
        _ => None,
    }
}

fn parse_jobs(text: Str) -> Result[List[Job], Str] {
    let mut jobs: List[Job] = []
    for entry in text.split("\n").enumerate() {
        if entry.item == "" {
            continue
        }
        let job = parse_job(entry.item).ok_or("line ${entry.index + 1}: expected `<name> <low> <high>`")?
        jobs = jobs.push(job)
    }
    Ok(jobs)
}

fn is_prime(n: Int) -> Bool {
    if n < 2 {
        return false
    }
    let mut d = 2
    while d * d <= n {
        if n % d == 0 {
            return false
        }
        d += 1
    }
    true
}

fn count_primes(job: Job) -> Int {
    range(job.low, job.high).filter(is_prime).len()
}

fn run_window(window: List[Job]) -> Result[List[Str], Str] uses task {
    let mut tasks: List[Task[Int]] = []
    for job in window {
        tasks = tasks.push(spawn(fn() { count_primes(job) }))
    }
    let mut lines: List[Str] = []
    for entry in tasks.enumerate() {
        let name = window[entry.index].name
        let count = wait(entry.item).map_err(fn(report) { "job ${name}: ${report}" })?
        lines = lines.push("${name} ${count}")
    }
    Ok(lines)
}

fn main() -> Result[Unit, Str] uses io, env, fs, task {
    let options = match parse_options(args()) {
        Ok(o) => o,
        Err(reason) => usage(reason),
    }
    let text = read_file(options.path).map_err(fn(e) { "cannot read ${options.path}: ${to_str(e)}" })?
    let jobs = parse_jobs(text)?
    let mut start = 0
    while start < jobs.len() {
        for line in run_window(jobs.drop(start).take(options.workers))? {
            print(line)
        }
        start += options.workers
    }
    Ok(())
}

test "parses jobs and counts primes" {
    assert parse_jobs("a 0 10\n\nb 10 20\n") == Ok([Job { name: "a", low: 0, high: 10 }, Job { name: "b", low: 10, high: 20 }])
    assert parse_jobs("a 0 10\nb 5\n") == Err("line 2: expected `<name> <low> <high>`")
    assert parse_jobs("a 9 3") == Err("line 1: expected `<name> <low> <high>`")
    assert count_primes(Job { name: "a", low: 0, high: 30 }) == 10
    assert parse_options(["--workers", "2", "r.txt"]) == Ok(Options { path: "r.txt", workers: 2 })
    assert parse_options(["r.txt", "--workers", "0"]) == Err("--workers must be 1 to 64")
}
