import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from blackbox import Case

LOG = "ERROR disk full\nINFO started\nWARN slow 120ms\nerror again\nINFO done 7ms\n"


def found(name, args, stdout, stdin="", files=None, code=0):
    return Case(name, args, stdin=stdin, files=files or {}, stdout=stdout, exit_code=code)


def failed(name, args, stdin="", files=None):
    return Case(name, args, stdin=stdin, files=files or {}, stdout="", exit_code=2, stderr_has=["error:"])


def cases():
    return [
        found("plain match on stdin", ["INFO"], "INFO started\nINFO done 7ms\n", stdin=LOG),
        found("unanchored search", ["art"], "INFO started\n", stdin=LOG),
        found("no match exits 1", ["nothing"], "", stdin=LOG, code=1),
        found("empty input exits 1", ["a"], "", code=1),
        found("file argument", ["WARN", "app.log"], "WARN slow 120ms\n", files={"app.log": LOG}),
        found("no final line end", ["b"], "b\n", stdin="a\nb"),
        found("blank lines are lines", ["-n", "^$"], "2:\n", stdin="a\n\nb\n"),
        found("alternation", ["^(INFO|WARN)"], "INFO started\nWARN slow 120ms\nINFO done 7ms\n", stdin=LOG),
        found("alternation is leftmost-first", ["-o", "a|ab"], "a\n", stdin="ab\n"),
        found("greedy repeat", ["-o", "a.*b"], "axxbxxb\n", stdin="axxbxxb\n"),
        found("lazy repeat", ["-o", "a.*?b"], "axxb\n", stdin="axxbxxb\n"),
        found("digits", ["-o", r"\d+ms"], "120ms\n7ms\n", stdin=LOG),
        found("counted repeat", ["-o", r"[0-9]{2,3}"], "120\n", stdin=LOG),
        found("word boundary", [r"\bcat\b"], "a cat sat\n", stdin="concat\na cat sat\ncats\n"),
        found("ascii word class", ["-o", r"\w+"], "caf\nau\nlait\n", stdin="café au lait\n"),
        found("dot is one character", ["-o", "caf."], "café\n", stdin="café\n"),
        found("negated class", ["-o", r"[^a-c ]+"], "xyz\n", stdin="abc xyz abc\n"),
        found("escaped punctuation", [r"a\.b"], "a.b\n", stdin="a.b\naxb\n"),
        found("ignore case", ["-i", "error"], "ERROR disk full\nerror again\n", stdin=LOG),
        found("ignore case in a class", ["-i", "^[a-c]x"], "Ax\nbX\n", stdin="Ax\nbX\ndx\n"),
        found("invert", ["-v", "INFO"], "ERROR disk full\nWARN slow 120ms\nerror again\n", stdin=LOG),
        found("invert with nothing selected exits 1", ["-v", "."], "", stdin="a\nb\n", code=1),
        found("count", ["-c", "INFO"], "2\n", stdin=LOG),
        found("count of none exits 1", ["-c", "zzz"], "0\n", stdin=LOG, code=1),
        found("count inverted", ["-c", "-v", "INFO"], "3\n", stdin=LOG),
        found("line numbers", ["-n", "INFO"], "2:INFO started\n5:INFO done 7ms\n", stdin=LOG),
        found("only matches", ["-o", "[A-Z]+"], "ERROR\nINFO\nWARN\nINFO\n", stdin=LOG),
        found("several matches in a line", ["-o", r"\d"], "1\n2\n3\n", stdin="a1b2\nc3\n"),
        found("only matches with line numbers", ["-o", "-n", "o"], "1:o\n1:o\n3:o\n", stdin="foo\nbar\nbo\n"),
        found("only matches skips empty ones", ["-o", "x*"], "xx\n", stdin="axxb\nc\n"),
        found("invert with only matches prints nothing", ["-o", "-v", "a"], "", stdin="a\nb\n"),
        found("replace with a group", ["--replace", "<$1>", r"(\d+)ms"], "WARN slow <120>\nINFO done <7>\n", stdin=LOG),
        found("replace swaps groups", ["--replace", "$2 $1", "(\\w+)@(\\w+)"], "example user\n", stdin="user@example\n"),
        found("replace all matches", ["--replace", "-", "[0-9]"], "a-b-\n", stdin="a1b2\n"),
        found("replace with a dollar", ["--replace", "$$$1", "(\\d+)"], "cost $5\n", stdin="cost 5\n"),
        found("replace keeps other dollars", ["--replace", "$x", "a"], "$x\n", stdin="a\n"),
        found("replace with an unmatched group", ["--replace", "[$1]", "a(b)?c"], "[]\n[b]\n", stdin="ac\nabc\n"),
        found("replace prints selected lines only", ["--replace", "X", "a"], "X\n", stdin="a\nb\n"),
        found("replace with line numbers", ["-n", "--replace", "#", "o"], "2:f##\n", stdin="bar\nfoo\n"),
        found("replace with ignore case", ["-i", "--replace", "_", "hello"], "_ _\n", stdin="Hello HELLO\n"),
        found("options in any order", ["-n", "-i", "-v", "warn"], "1:ERROR disk full\n2:INFO started\n4:error again\n5:INFO done 7ms\n",
              stdin=LOG),
        found("two files get names", ["a", "one.txt", "two.txt"], "one.txt:a\ntwo.txt:ba\n",
              files={"one.txt": "a\nb\n", "two.txt": "ba\nc\n"}),
        found("two files with line numbers", ["-n", "a", "one.txt", "two.txt"], "one.txt:1:a\ntwo.txt:1:ba\n",
              files={"one.txt": "a\nb\n", "two.txt": "ba\nc\n"}),
        found("two files counted", ["-c", "a", "one.txt", "two.txt"], "one.txt:1\ntwo.txt:1\n",
              files={"one.txt": "a\nb\n", "two.txt": "ba\nc\n"}),
        found("two files, one without matches", ["-c", "c", "one.txt", "two.txt"], "one.txt:0\ntwo.txt:1\n",
              files={"one.txt": "a\nb\n", "two.txt": "ba\nc\n"}),
        found("count with other options ignores them", ["-c", "-o", "-n", "a"], "2\n", stdin="a\nba\nc\n"),
        failed("unclosed group", ["(a"], stdin="a\n"),
        failed("unclosed class", ["[a"], stdin="a\n"),
        failed("repeat with nothing before it", ["*a"], stdin="a\n"),
        failed("missing file", ["a", "nothing.txt"]),
        failed("missing file among several prints nothing", ["a", "one.txt", "nothing.txt"], files={"one.txt": "a\n"}),
        failed("not UTF-8", ["a", "bin.txt"], files={"bin.txt": b"a\xff\n"}),
        failed("no pattern", []),
        failed("only options", ["-i", "-n"]),
        failed("unknown option", ["-z", "a"], stdin="a\n"),
        failed("replace without a template", ["--replace"]),
    ]
