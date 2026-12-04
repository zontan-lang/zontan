from pathlib import Path

from solution import BadLine, DuplicateKey, load_config, parse_config

FIXTURES = Path(__file__).parent / "fixtures"


def raised_by(text):
    try:
        parse_config(text)
    except Exception as err:
        return err
    raise AssertionError(f"expected ConfigError for {text!r}")


def bad_line_of(text):
    err = raised_by(text)
    assert isinstance(err, BadLine)
    return (err.line, err.text)


def test_parses_keys_and_values():
    assert parse_config("a = 1\nb.c=two words\n") == {"a": "1", "b.c": "two words"}


def test_skips_blanks_and_comments():
    assert parse_config("\n   \n# x = 1\n  # note") == {}


def test_splits_at_first_equals_and_allows_empty_value():
    assert parse_config("k = a = b\nempty =") == {"k": "a = b", "empty": ""}


def test_bad_lines():
    assert bad_line_of("ok = 1\njust text") == (2, "just text")
    assert bad_line_of(" = 5") == (1, "= 5")
    assert bad_line_of("Upper = 5") == (1, "Upper = 5")
    assert bad_line_of("has space = 5") == (1, "has space = 5")


def test_duplicate_key_reports_second_line():
    err = raised_by("a = 1\n\na = 2")
    assert isinstance(err, DuplicateKey)
    assert (err.key, err.line) == ("a", 3)


def test_loads_fixture_file():
    assert load_config(str(FIXTURES / "app.cfg")) == {
        "name": "billing",
        "db.url": "postgres://localhost/billing",
        "retries": "3",
        "banner": "a = b",
        "empty": "",
    }


def test_missing_file_raises_file_not_found():
    try:
        load_config(str(FIXTURES / "missing.cfg"))
    except FileNotFoundError:
        return
    raise AssertionError("expected FileNotFoundError")
