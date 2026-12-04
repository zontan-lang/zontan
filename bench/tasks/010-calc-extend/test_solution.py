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
    assert char_error("1 2 !") == (4, "!")
    assert char_error("3 ! 4") == (2, "!")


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


def test_remainder():
    assert calc("7 % 3") == 1
    assert calc("-7 % 2") == -1
    assert calc("7 % -2") == 1
    assert calc("2 + 7 % 4 * 2") == 8
    assert calc("10 % 4 % 3") == 2
    assert type(error_of("5 % 0")) is DivisionByZero
    assert type(error_of("5 % (3 - 3)")) is DivisionByZero


def test_comparisons():
    assert calc("1 < 2") == 1
    assert calc("2 < 1") == 0
    assert calc("2 < 2") == 0
    assert calc("3 > 2") == 1
    assert calc("1 + 2 > 2 * 2") == 0
    assert calc("(1 < 2) + (3 > 4)") == 1
    assert calc("-1 < 0") == 1
    assert token_error("1 < 2 < 3") == 6
    assert token_error("(1 < 2 < 3)") == 7
    assert token_error("1 <= 2") == 3
    assert token_error("1 2 %") == 2
    assert token_error("< 1") == 0
    assert type(error_of("1 <")) is UnexpectedEnd


def test_if_expressions():
    assert calc("if 1 then 2 else 3") == 2
    assert calc("if 0 then 2 else 3") == 3
    assert calc("if -4 then 2 else 3") == 2
    assert evaluate("if x > 2 then x * 10 else -x", {"x": 3}) == 30
    assert evaluate("if x > 2 then x * 10 else -x", {"x": 1}) == -1
    assert calc("if 1 then 2 else 3 + 4") == 2
    assert calc("if 0 then 2 else 3 + 4") == 7
    assert calc("(if 0 then 2 else 3) + 4") == 7
    assert calc("if if 0 then 1 else 0 then 5 else 6") == 6
    assert calc("let x = 5 in if x % 2 > 0 then x else 0") == 5
    assert calc("if 1 then let y = 2 in y * y else 0") == 4


def test_only_the_selected_branch_is_evaluated():
    assert calc("if 1 then 2 else 1 / 0") == 2
    assert calc("if 0 then y else 4") == 4
    assert type(error_of("if 1 / 0 then 1 else 2")) is DivisionByZero
    assert unknown_name("if z then 1 else 2") == "z"
    assert type(error_of("if 0 then 1 else 7 % 0")) is DivisionByZero


def test_if_syntax_errors():
    assert type(error_of("if 1 then 2")) is UnexpectedEnd
    assert type(error_of("if 1")) is UnexpectedEnd
    assert token_error("if 1 2 else 3") == 5
    assert token_error("if 1 then 2 3") == 12
    assert token_error("1 + if 1 then 2 else 3") == 4
    assert token_error("then") == 0
    assert token_error("else + 1") == 0
    assert token_error("let else = 1 in 2") == 4
    assert char_error("if 1 then 2 else 3 $") == (19, "$")
