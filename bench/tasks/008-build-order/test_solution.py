from solution import (
    BadLine,
    BuildError,
    Cycle,
    DuplicateTarget,
    UnknownDependency,
    UnknownTarget,
    affected,
    build_order,
)

PROJECT = "app: lib\nlib: core\ncli: core\ncore:\ndocs:"


def error_of(function, *args):
    try:
        function(*args)
    except BuildError as err:
        return err
    raise AssertionError(f"expected BuildError for {args!r}")


def bad_line(text):
    err = error_of(build_order, text)
    assert type(err) is BadLine, repr(err)
    return err.line


def test_dependencies_come_first():
    assert build_order("app: lib utils\nlib: utils\nutils:\n") == ["utils", "lib", "app"]
    assert build_order("") == []


def test_smallest_ready_target_is_built_next():
    assert build_order("z:\ny: z\na: y\nb:") == ["b", "z", "y", "a"]
    assert build_order(PROJECT) == ["core", "cli", "docs", "lib", "app"]


def test_comments_spacing_and_repeated_dependencies():
    assert build_order("# build\n\n  web :  api   api db \napi: db\ndb:\n") == ["db", "api", "web"]
    assert build_order("my-lib_2:\nx: my-lib_2") == ["my-lib_2", "x"]


def test_bad_lines():
    assert bad_line("a: b\nno colon here") == 2
    assert bad_line("A: b") == 1
    assert bad_line(": x") == 1
    assert bad_line("a: b:c") == 1
    assert bad_line("a: B") == 1
    assert bad_line("a: x\n!!") == 2


def test_duplicate_targets():
    for text, line in [("a:\nb:\n\na: b", 4), ("a:\na:\nbad", 2)]:
        err = error_of(build_order, text)
        assert type(err) is DuplicateTarget, repr(err)
        assert (err.name, err.line) == ("a", line)


def test_unknown_dependencies():
    for text, dependency in [("a: b c\nb:", "c"), ("a: x\nb: y", "x")]:
        err = error_of(build_order, text)
        assert type(err) is UnknownDependency, repr(err)
        assert (err.target, err.dependency) == ("a", dependency)


def test_cycles_report_every_unbuilt_target():
    for text, names in [("a: b\nb: a\nc:\nd: a", ["a", "b", "d"]), ("a: a", ["a"])]:
        err = error_of(build_order, text)
        assert type(err) is Cycle, repr(err)
        assert list(err.names) == names


def test_affected_targets_in_build_order():
    assert affected(PROJECT, ["lib"]) == ["lib", "app"]
    assert affected(PROJECT, ["core"]) == ["core", "cli", "lib", "app"]
    assert affected(PROJECT, []) == []
    assert affected(PROJECT, ["lib", "docs"]) == ["docs", "lib", "app"]


def test_affected_errors():
    err = error_of(affected, PROJECT, ["lib", "nope", "zzz"])
    assert type(err) is UnknownTarget and err.name == "nope", repr(err)
    err = error_of(affected, "a: a", ["zzz"])
    assert type(err) is Cycle and list(err.names) == ["a"], repr(err)
