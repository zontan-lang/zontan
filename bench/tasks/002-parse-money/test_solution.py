from solution import MoneyError, parse_cents


def error_of(text):
    try:
        parse_cents(text)
    except MoneyError as err:
        return (err.kind, err.char)
    raise AssertionError(f"expected MoneyError for {text!r}")


def test_whole_amounts():
    assert parse_cents("12") == 1200
    assert parse_cents("007") == 700


def test_fractions_are_padded_to_cents():
    assert parse_cents("12.3") == 1230
    assert parse_cents("12.34") == 1234


def test_whitespace_and_sign():
    assert parse_cents(" -0.05 ") == -5
    assert parse_cents("-0") == 0


def test_empty_input():
    assert error_of("") == ("empty", None)
    assert error_of("   ") == ("empty", None)
    assert error_of("-") == ("empty", None)


def test_first_invalid_character_is_reported():
    assert error_of("1,000") == ("invalid_char", ",")
    assert error_of("--5") == ("invalid_char", "-")
    assert error_of("1.2.3") == ("invalid_char", ".")
    assert error_of("12a.345") == ("invalid_char", "a")


def test_invalid_format():
    assert error_of("12.") == ("invalid_format", None)
    assert error_of(".5") == ("invalid_format", None)


def test_too_many_decimals():
    assert error_of("12.345") == ("too_many_decimals", None)


def test_overflow():
    assert parse_cents("999999999999999.99") == 99999999999999999
    assert error_of("1000000000000000") == ("overflow", None)
