from solution import (
    CalcError,
    DivisionByZero,
    UnexpectedChar,
    UnexpectedEnd,
    UnexpectedToken,
    UnknownVariable,
    evaluate,
)


def calc(text):
    return evaluate(text, {})


def error_of(text, variables=None):
    try:
        evaluate(text, variables or {})
    except CalcError as err:
        return err
    raise AssertionError(f"expected CalcError for {text!r}")


def char_error(text):
    err = error_of(text)
    assert type(err) is UnexpectedChar, repr(err)
    return (err.pos, err.ch)


def token_error(text):
    err = error_of(text)
    assert type(err) is UnexpectedToken, repr(err)
    return err.pos


def unknown_name(text):
    err = error_of(text)
    assert type(err) is UnknownVariable, repr(err)
    return err.name


def test_precedence_and_associativity():
    assert calc("1 + 2 * 3") == 7
    assert calc("(1 + 2) * 3") == 9
    assert calc("10 - 4 - 3") == 3
    assert calc("100 / 10 / 5") == 2
    assert calc("2*3+4*5") == 26
    assert calc("42") == 42


def test_unary_minus():
    assert calc("2 * -3") == -6
    assert calc("--4") == 4
    assert calc("-(1 + 2) * 2") == -6


def test_division_truncates_toward_zero():
    assert calc("7 / 2") == 3
    assert calc("-7 / 2") == -3
    assert calc(" 8/ -3 ") == -2


def test_variables():
    variables = {"x": 3, "y": 4, "rate_2": 5}
    assert evaluate("x * y + 1", variables) == 13
    assert evaluate("rate_2 * 10 - x", variables) == 47
    assert evaluate("_", {"_": 9}) == 9


def test_let_bindings():
    assert calc("let x = 2 in x * x") == 4
    assert calc("let x = 2 in let y = x + 1 in x * y") == 6
    assert calc("let x = 1 in let x = x + 10 in x") == 11
    assert calc("let x = let y = 3 in y * y in x + 1") == 10
    assert calc("let x = 2 in x + 1 * 3") == 5
    assert evaluate("x + (let x = 5 in x) + x", {"x": 1}) == 7


def test_unexpected_characters():
    assert char_error("2 $ 3") == (2, "$")
    assert char_error("Abc") == (0, "A")
    assert char_error("(1 + $") == (5, "$")
    assert char_error("1 2 %") == (4, "%")


def test_unexpected_end():
    for text in ["", "1 +", "(1 + 2", "let x = 1", "let x"]:
        assert type(error_of(text)) is UnexpectedEnd, text


def test_unexpected_tokens():
    assert token_error("1 2") == 2
    assert token_error("1 + )") == 4
    assert token_error("1 = 2") == 2
    assert token_error("in") == 0
    assert token_error("let in = 3 in 4") == 4
    assert token_error("let x 3 in x") == 6
    assert token_error("let x = 1 x") == 10
    assert token_error("1 + let x = 2 in x") == 4
    assert token_error("(1))") == 3


def test_evaluation_errors():
    assert unknown_name("a + 1") == "a"
    assert type(error_of("1 / (2 - 2)")) is DivisionByZero
    assert unknown_name("b / 0") == "b"
    assert type(error_of("1 / 0 + c")) is DivisionByZero
    assert unknown_name("let x = y in 1") == "y"
    assert unknown_name("(let x = 1 in x) + x") == "x"
