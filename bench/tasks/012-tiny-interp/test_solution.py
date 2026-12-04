from solution import (
    DivisionByZero,
    DuplicateFunction,
    StackOverflow,
    StepLimit,
    TinyError,
    TypeMismatch,
    UnexpectedChar,
    UnexpectedEnd,
    UnexpectedToken,
    UnknownFunction,
    UnknownVariable,
    WrongArity,
    run,
)


def output_of(source):
    output, error = run(source)
    assert error is None, repr(error)
    return output


def failure(source, kind):
    output, error = run(source)
    assert isinstance(error, TinyError), repr(error)
    assert type(error) is kind, repr(error)
    return output, error


def fields(error):
    return {name: getattr(error, name) for name in ("pos", "ch", "name", "expected", "given") if hasattr(error, name)}


def test_arithmetic_and_precedence():
    assert output_of("print 1 + 2 * 3; print (1 + 2) * 3; print 10 - 4 - 3; print 100 / 10 / 5;") == [
        "7", "9", "3", "2",
    ]
    assert output_of("print -7 / 2; print 7 % 3; print -7 % 3; print 7 % -3; print --4; print 2 * -3;") == [
        "-3", "1", "-1", "1", "4", "-6",
    ]
    assert output_of("print 0;") == ["0"]


def test_booleans_and_comparisons():
    source = "print 1 < 2; print 2 <= 1; print 3 == 3; print true != false; print !true; print 1 + 1 == 2 && 3 > 2;"
    assert output_of(source) == ["true", "false", "true", "true", "false", "true"]
    assert output_of("print false || true && false; print (false || true) && false;") == ["false", "false"]
    assert output_of("print true == (1 < 2); print 5 >= 5;") == ["true", "true"]


def test_variables_and_scopes():
    assert output_of("let x = 1; x = x + 1; print x;") == ["2"]
    assert output_of("let x = 1; if true { let x = 10; print x; } print x;") == ["10", "1"]
    assert output_of("let x = 1; if true { x = 5; let y = 2; } print x;") == ["5"]
    assert output_of("let x = 1; let x = x + 1; print x;") == ["2"]
    assert output_of("let n = 0; while n < 3 { let sq = n * n; print sq; n = n + 1; }") == ["0", "1", "4"]


def test_if_else_chains():
    source = """
    fn sign(n) {
        if n < 0 { return -1; } else if n == 0 { return 0; } else { return 1; }
    }
    print sign(-5); print sign(0); print sign(9);
    if false { print 1; }
    if false { print 2; } else { print 3; }
    """
    assert output_of(source) == ["-1", "0", "1", "3"]


def test_functions_and_recursion():
    source = """
    print fact(10);
    fn fact(n) { if n <= 1 { return 1; } return n * fact(n - 1); }
    fn fib(n) { if n < 2 { return n; } return fib(n - 1) + fib(n - 2); }
    print fib(15);
    fn nothing() { let a = 1; }
    print nothing();
    fn both(a, b) { print a; print b; return a == b; }
    print both(1, 2);
    """
    assert output_of(source) == ["3628800", "610", "0", "1", "2", "false"]


def test_function_scope_is_isolated():
    source = "let g = 7; fn f(x) { let g = x; return g; } print f(3); print g;"
    assert output_of(source) == ["3", "7"]
    _, error = failure("let g = 7; fn f() { return g; } print f();", UnknownVariable)
    assert fields(error) == {"pos": 27, "name": "g"}
    assert output_of("let f = 2; fn f(f) { return f * 10; } print f(f);") == ["20"]


def test_return_inside_loops():
    source = """
    fn first_square_over(limit) {
        let i = 0;
        while true { if i * i > limit { return i; } i = i + 1; }
    }
    print first_square_over(50);
    """
    assert output_of(source) == ["8"]


def test_short_circuit():
    source = "fn boom() { print 99; return true; } print false && boom(); print true || boom(); print true && boom();"
    assert output_of(source) == ["false", "true", "99", "true"]
    assert output_of("print false && 1 / 0 == 0;") == ["false"]


def test_comments_and_whitespace():
    source = "# header\nlet a = 4; # four\n\tprint a\n*\na; #end"
    assert output_of(source) == ["16"]
    assert output_of("") == []
    assert output_of("# only a comment") == []
    assert output_of("fn f() { print 1; }") == []


def test_expression_statements():
    assert output_of("fn p(x) { print x; return x; } p(4); 1 + 2; p(p(5));") == ["4", "5", "5"]
    assert output_of("let x = 3; x; (x);") == []


def test_unexpected_char():
    _, error = failure("print 1;\nprint 2 $ 3;", UnexpectedChar)
    assert fields(error) == {"pos": 17, "ch": "$"}
    _, error = failure("print true & false;", UnexpectedChar)
    assert fields(error) == {"pos": 11, "ch": "&"}
    _, error = failure("print (1 + ;  |", UnexpectedChar)
    assert fields(error) == {"pos": 14, "ch": "|"}
    _, error = failure("let x = 1.5;", UnexpectedChar)
    assert fields(error) == {"pos": 9, "ch": "."}


def test_unexpected_token():
    cases = {
        "print 1 print 2;": 8,
        "let 5 = 1;": 4,
        "let if = 1;": 4,
        "print 1 < 2 < 3;": 12,
        "print (1 + 2;": 12,
        "print 1 +;": 9,
        "return 1;": 0,
        "if true { return 1; }": 10,
        "fn f() { fn g() { } }": 9,
        "while true { fn g() { } }": 13,
        "f(1) = 2;": 5,
        "fn f(a b) { }": 7,
        "fn (a) { }": 3,
        "print 1; }": 9,
        "else { }": 0,
        "x == 1 = 2;": 7,
        "print f(1,);": 10,
        "let x = = 1;": 8,
    }
    for source, pos in cases.items():
        output, error = failure(source, UnexpectedToken)
        assert (source, error.pos) == (source, pos)
        assert output == []


def test_unexpected_end():
    for source in ["print 1", "let x =", "if true { print 1;", "fn f(", "print (1 + 2", "while x", "print f(1,"]:
        output, _ = failure(source, UnexpectedEnd)
        assert output == []


def test_parse_errors_run_nothing():
    output, _ = failure("print 1; print 2 +;", UnexpectedToken)
    assert output == []
    output, error = failure("print 1;\nfn f() { }\nfn g() { }\nfn f(x) { }", DuplicateFunction)
    assert output == []
    assert fields(error) == {"pos": 34, "name": "f"}
    _, error = failure("fn a() {} fn a() {} fn a() {} print 1 +", UnexpectedEnd)


def test_runtime_errors_keep_output():
    output, error = failure("print 1; print x; print 2;", UnknownVariable)
    assert output == ["1"]
    assert fields(error) == {"pos": 15, "name": "x"}
    output, error = failure("let a = 1; print a; b = 2;", UnknownVariable)
    assert output == ["1"]
    assert fields(error) == {"pos": 20, "name": "b"}
    output, error = failure("if true { let t = 1; } print 5; t = 2;", UnknownVariable)
    assert output == ["5"]
    assert fields(error) == {"pos": 32, "name": "t"}
    output, error = failure("b = c;", UnknownVariable)
    assert fields(error) == {"pos": 4, "name": "c"}


def test_division_by_zero():
    output, error = failure("print 6 / 3; print 1 % (2 - 2);", DivisionByZero)
    assert output == ["2"]
    assert fields(error) == {"pos": 21}
    _, error = failure("let z = 0; print 5 / z;", DivisionByZero)
    assert fields(error) == {"pos": 19}


def test_type_mismatch():
    cases = {
        "print 1 + true;": 8,
        "print !5;": 6,
        "print -false;": 6,
        "print 1 == true;": 8,
        "print 1 && true;": 8,
        "print false || 1;": 12,
        "print false < true;": 12,
        "if 1 { print 1; }": 0,
        "print 0; while 2 - 2 { }": 9,
        "let ok = false; if ok { } else if 3 { }": 31,
        "print true && 5;": 11,
    }
    for source, pos in cases.items():
        _, error = failure(source, TypeMismatch)
        assert (source, error.pos) == (source, pos)


def test_operands_evaluated_before_type_check():
    _, error = failure("print true + x;", UnknownVariable)
    assert fields(error) == {"pos": 13, "name": "x"}
    _, error = failure("print (1 / 0) + true;", DivisionByZero)
    assert fields(error) == {"pos": 9}
    output, error = failure("fn p(v) { print v; return v; } print p(true) + p(2);", TypeMismatch)
    assert output == ["true", "2"]
    assert fields(error) == {"pos": 45}


def test_calls():
    _, error = failure("print 1; print nope(1);", UnknownFunction)
    assert fields(error) == {"pos": 15, "name": "nope"}
    _, error = failure("fn f(a, b) { return a; } print f(1);", WrongArity)
    assert fields(error) == {"pos": 31, "expected": 2, "given": 1}
    _, error = failure("fn f() { return 1; } print f(x);", WrongArity)
    assert fields(error) == {"pos": 27, "expected": 0, "given": 1}
    _, error = failure("print nope(x);", UnknownFunction)
    assert fields(error) == {"pos": 6, "name": "nope"}
    output, error = failure("fn f(a, b) { return a + b; } fn p(v) { print v; return v; } print f(p(1), p(x));", UnknownVariable)
    assert output == ["1"]
    assert fields(error) == {"pos": 76, "name": "x"}


def test_stack_overflow():
    deep = "fn down(n) { if n == 0 { return 0; } return 1 + down(n - 1); } print down(49);"
    assert output_of(deep) == ["49"]
    output, error = failure(
        "fn down(n) { if n == 0 { return 0; } return 1 + down(n - 1); } print 7; print down(50);", StackOverflow)
    assert output == ["7"]
    assert fields(error) == {"pos": 48}
    output, error = failure("fn loop(n) { print n; loop(n + 1); } loop(1);", StackOverflow)
    assert output == [str(n) for n in range(1, 51)]
    assert fields(error) == {"pos": 22}


def test_step_limit():
    output, error = failure("let i = 0; while true { i = i + 1; }", StepLimit)
    assert output == []
    output, error = failure("let i = 0; while i < 5000 { print i; i = i + 1; }", StepLimit)
    assert len(output) == 4999
    assert output[-1] == "4998"
    assert output_of("let i = 0; while i < 9998 { i = i + 1; }") == []
    output, _ = failure("let i = 0; while i < 9998 { i = i + 1; } print i;", StepLimit)
    assert output == []
    assert output_of("let i = 0; while i < 9997 { i = i + 1; } print i;") == ["9997"]
    calls = "fn f(n) { if n > 0 { return n; } return 0; } let i = 0; while i < LIMIT { i = i + f(1); } print i;"
    assert output_of(calls.replace("LIMIT", "3332")) == ["3332"]
    failure(calls.replace("LIMIT", "3333"), StepLimit)
    chain = "let i = 0; while i < LIMIT { if false { } else if i < 0 { } i = i + 1; } print i;"
    assert output_of(chain.replace("LIMIT", "3332")) == ["3332"]
    output, _ = failure(chain.replace("LIMIT", "3333"), StepLimit)
    assert output == []
