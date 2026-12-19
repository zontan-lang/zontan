import blackbox
from blackbox import Case

PROGRAM_HELP = """usage: tally [options] <command>

commands:
  repeat         print a text several times
  join           join the parts into one line
  sum            add up integers

options:
  -v, --verbose  print the command word first
  -h, --help     show this help

run `tally <command> --help` for the options of a command
"""

REPEAT_HELP = """usage: tally repeat [options] <text>

arguments:
  <text>         the text to repeat

options:
  -v, --verbose  print the command word first
  -n, --times N  how many copies (default 2)
  --sep TEXT     put between the copies (default " ")
  -h, --help     show this help
"""

JOIN_HELP = """usage: tally join [options] [<part>...]

arguments:
  <part>...      the parts to join

options:
  -v, --verbose  print the command word first
  --sep TEXT     put between the parts (default ",")
  -u, --upper    turn ASCII letters to upper case
  -h, --help     show this help
"""

SUM_HELP = """usage: tally sum [options] [<number>...]

arguments:
  <number>...    the integers to add

options:
  -v, --verbose  print the command word first
  -s, --scale N  multiply the total by this (default 1)
  -h, --help     show this help
"""

PROGRAM_USAGE = "usage: tally [options] <command>"
REPEAT_USAGE = "usage: tally repeat [options] <text>"
JOIN_USAGE = "usage: tally join [options] [<part>...]"
SUM_USAGE = "usage: tally sum [options] [<number>...]"


def ran(name, args, stdout):
    return Case(name, args, stdout=stdout)


def refused(name, args, usage, reason):
    return Case(name, args, stdout="", exit_code=2, stderr_has=[f"error: {reason}\n{usage}\n"])


def cases():
    return [
        ran("repeat defaults", ["repeat", "ab"], "ab ab\n"),
        ran("repeat times and separator", ["repeat", "ab", "--times", "3", "--sep", "-"], "ab-ab-ab\n"),
        ran("repeat with equals", ["repeat", "--times=1", "--sep=,", "x"], "x\n"),
        ran("repeat short value attached", ["repeat", "-n3", "x"], "x x x\n"),
        ran("repeat short value apart", ["repeat", "-n", "3", "x", "--sep=+"], "x+x+x\n"),
        ran("repeat empty separator", ["repeat", "ab", "-n", "2", "--sep="], "abab\n"),
        ran("repeat last value counts", ["repeat", "a", "-n", "5", "--times=2", "--sep=-", "--sep", "+"], "a+a\n"),
        ran("repeat separator may start with a dash", ["repeat", "a", "--sep", "--", "-n", "2"], "a--a\n"),
        ran("repeat text after double dash", ["repeat", "-n", "2", "--", "-5 degrees"], "-5 degrees -5 degrees\n"),
        ran("repeat dash is a text", ["repeat", "-", "-n1"], "-\n"),
        ran("repeat empty text", ["repeat", "", "-n", "3", "--sep", "|"], "||\n"),
        ran("join defaults", ["join", "a", "b", "c"], "a,b,c\n"),
        ran("join nothing", ["join"], "\n"),
        ran("join one part", ["join", "a"], "a\n"),
        ran("join upper", ["join", "-u", "ab1", "é", "cD"], "AB1,é,CD\n"),
        ran("join options between parts", ["join", "a", "--sep", "; ", "b", "--upper", "c"], "A; B; C\n"),
        ran("join parts after double dash", ["join", "--sep=/", "--", "-a", "--b", "--"], "-a/--b/--\n"),
        ran("sum", ["sum", "1", "2", "3"], "6\n"),
        ran("sum nothing", ["sum"], "0\n"),
        ran("sum signs", ["sum", "+4", "--", "-10", "7"], "1\n"),
        ran("sum scale", ["sum", "-s", "3", "1", "2"], "9\n"),
        ran("sum negative number after double dash", ["sum", "--scale=2", "--", "-5", "-6"], "-22\n"),
        ran("sum scale may be negative", ["sum", "1", "2", "-s", "-1"], "-3\n"),
        ran("verbose before the command", ["-v", "join", "a"], "[join]\na\n"),
        ran("verbose long after the command", ["sum", "1", "--verbose"], "[sum]\n1\n"),
        ran("verbose bundled with a switch", ["join", "-vu", "a", "b"], "[join]\nA,B\n"),
        ran("verbose bundled with a value", ["repeat", "-vn2", "x"], "[repeat]\nx x\n"),
        ran("verbose bundled with a separate value", ["repeat", "-vn", "2", "x"], "[repeat]\nx x\n"),
        ran("verbose twice", ["-v", "sum", "-v", "4"], "[sum]\n4\n"),
        refused("verbose with an error prints nothing", ["-v", "repeat", "a", "-n", "0"], REPEAT_USAGE,
                "`--times` must be at least 1"),
        ran("program help", ["--help"], PROGRAM_HELP),
        ran("program help short", ["-h"], PROGRAM_HELP),
        ran("help after verbose", ["-v", "-h"], PROGRAM_HELP),
        ran("help stops at the first error", ["--help", "--nothing"], PROGRAM_HELP),
        ran("help beats later errors in a command", ["repeat", "-h", "--nothing", "x"], REPEAT_HELP),
        ran("repeat help", ["repeat", "--help"], REPEAT_HELP),
        ran("repeat help in a bundle", ["repeat", "-vh"], REPEAT_HELP),
        ran("repeat help before the command word", ["-h", "repeat"], PROGRAM_HELP),
        ran("join help", ["join", "-h"], JOIN_HELP),
        ran("sum help after arguments", ["sum", "1", "2", "--help"], SUM_HELP),
        refused("no command", [], PROGRAM_USAGE, "missing <command>: one of repeat, join, sum"),
        refused("only verbose", ["-v"], PROGRAM_USAGE, "missing <command>: one of repeat, join, sum"),
        refused("unknown command", ["split", "a"], PROGRAM_USAGE, "unknown command `split`: one of repeat, join, sum"),
        refused("command word after double dash", ["--", "-v"], PROGRAM_USAGE,
                "unknown command `-v`: one of repeat, join, sum"),
        refused("unknown long option", ["join", "--all", "a"], JOIN_USAGE, "unknown option `--all`"),
        refused("unknown long option before the command", ["--all", "join"], PROGRAM_USAGE, "unknown option `--all`"),
        refused("unknown short option", ["sum", "-x"], SUM_USAGE, "unknown option `-x`"),
        refused("unknown short option in a bundle", ["join", "-vx", "a"], JOIN_USAGE, "unknown option `-x`"),
        refused("option of another command", ["sum", "--upper", "1"], SUM_USAGE, "unknown option `--upper`"),
        refused("option of a command before its word", ["-n", "2", "repeat", "a"], PROGRAM_USAGE,
                "unknown option `-n`"),
        refused("long name after one dash", ["repeat", "-times", "3", "a"], REPEAT_USAGE,
                "unknown option `-times`; long options take two dashes: `--times`"),
        refused("long name after one dash with equals", ["join", "-sep=x"], JOIN_USAGE,
                "unknown option `-sep`; long options take two dashes: `--sep`"),
        refused("short option takes the rest of the bundle", ["sum", "-sep", "x"], SUM_USAGE,
                "`-s` needs an integer, got `ep`"),
        refused("value missing at the end", ["repeat", "a", "--times"], REPEAT_USAGE, "`--times` needs a value"),
        refused("short value missing", ["repeat", "a", "-n"], REPEAT_USAGE, "`-n` needs a value"),
        refused("short value missing in a bundle", ["repeat", "a", "-vn"], REPEAT_USAGE, "`-n` needs a value"),
        refused("separator missing", ["join", "a", "--sep"], JOIN_USAGE, "`--sep` needs a value"),
        refused("integer expected", ["repeat", "a", "--times", "two"], REPEAT_USAGE,
                "`--times` needs an integer, got `two`"),
        refused("integer expected short", ["repeat", "a", "-n2x"], REPEAT_USAGE, "`-n` needs an integer, got `2x`"),
        refused("integer expected empty", ["sum", "--scale="], SUM_USAGE, "`--scale` needs an integer, got ``"),
        refused("switch with a value", ["join", "--upper=1", "a"], JOIN_USAGE, "`--upper` takes no value"),
        refused("verbose with a value", ["--verbose=yes", "sum"], PROGRAM_USAGE, "`--verbose` takes no value"),
        refused("text missing", ["repeat"], REPEAT_USAGE, "missing <text>"),
        refused("text missing after options", ["repeat", "-n", "3", "-v"], REPEAT_USAGE, "missing <text>"),
        refused("extra argument", ["repeat", "a", "b"], REPEAT_USAGE, "unexpected argument `b`"),
        refused("the first error counts", ["repeat", "a", "b", "--nothing"], REPEAT_USAGE, "unexpected argument `b`"),
        refused("an option error before a missing text", ["repeat", "--nothing"], REPEAT_USAGE,
                "unknown option `--nothing`"),
        refused("times below one", ["repeat", "a", "-n", "0"], REPEAT_USAGE, "`--times` must be at least 1"),
        refused("times negative", ["repeat", "a", "--times=-2"], REPEAT_USAGE, "`--times` must be at least 1"),
        refused("sum number not an integer", ["sum", "1", "x", "2"], SUM_USAGE, "`x` is not an integer"),
        refused("sum number with a point", ["sum", "1.5"], SUM_USAGE, "`1.5` is not an integer"),
        refused("sum bare sign", ["sum", "+"], SUM_USAGE, "`+` is not an integer"),
        refused("sum scale not an integer before number error", ["sum", "x", "--scale", "y"], SUM_USAGE,
                "`--scale` needs an integer, got `y`"),
    ]
