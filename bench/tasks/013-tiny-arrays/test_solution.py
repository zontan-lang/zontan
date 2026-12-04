from solution import (
    DivisionByZero,
    DuplicateFunction,
    IndexOutOfRange,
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
    return {name: getattr(error, name) for name in ("pos", "ch", "name", "expected", "given", "index", "length") if hasattr(error, name)}


def expect_failure(source, output, kind, expected_fields):
    actual_output, error = failure(source, kind)
    assert actual_output == output
    assert fields(error) == expected_fields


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


def test_array_literals_and_printing():
    assert output_of('print [1, 2, 3]; print []; print [true, [1, [2, []]], -4];') == ['[1, 2, 3]', '[]', '[true, [1, [2, []]], -4]']
    assert output_of('let a = [1 + 1, 2 * 3]; print a; print a[0] + a[1];') == ['[2, 6]', '8']
    assert output_of('print [1, 2][1]; print [[5, 6], [7]][0][1]; print -[3][0]; print !([true][0]);') == ['2', '6', '-3', 'false']
    assert output_of('fn f() { return [4, 5]; } print f()[1]; print len(f());') == ['5', '2']
    assert output_of('let a = [1]; push(a, a); print a; print a[1][1][0];') == ['[1, [...]]', '1']
    assert output_of('let a = [1]; let b = [a, a]; print b; let c = [b, [b]]; print c;') == ['[[1], [1]]', '[[[1], [1]], [[[1], [1]]]]']
    assert output_of('let a = []; let b = [a]; push(a, b); print a; print b;') == ['[[[...]]]', '[[[...]]]']
    assert output_of('let a = [0]; a[0] = a; print a; print [a];') == ['[[...]]', '[[[...]]]']


def test_arrays_are_shared():
    assert output_of('let a = [1, 2]; let b = a; b[0] = 9; print a; print a == b;') == ['[9, 2]', 'true']
    assert output_of('fn set(xs, v) { xs[0] = v; } let a = [1]; set(a, 7); print a;') == ['[7]']
    assert output_of('fn make() { let r = [0]; return r; } let a = make(); let b = make(); print a == b; a[0] = 1; print b;') == ['false', '[0]']
    assert output_of('let inner = [1]; let outer = [inner, inner]; outer[0][0] = 5; print outer; print inner;') == ['[[5], [5]]', '[5]']
    assert output_of('fn grow(xs, n) { while n > 0 { push(xs, n); n = n - 1; } return xs; } let a = []; let b = grow(a, 3); print a; print b == a;') == ['[3, 2, 1]', 'true']
    assert output_of('let a = [1]; let b = a; a = [2]; print b; print a;') == ['[1]', '[2]']
    assert output_of('let a = [[1, 2], [3, 4]]; let row = a[1]; row[0] = 30; print a; a[1] = [0]; print row; print a;') == ['[[1, 2], [30, 4]]', '[30, 4]', '[[1, 2], [0]]']


def test_array_equality():
    assert output_of('print [1] == [1]; let a = [1]; print a == a; print a != [1]; print [] != [];') == ['false', 'true', 'true', 'true']
    assert output_of('let a = []; let b = [a]; print b[0] == a;') == ['true']
    expect_failure('print [1] == 1;', [], TypeMismatch, {'pos': 10})
    expect_failure('print true != [];', [], TypeMismatch, {'pos': 11})
    expect_failure('print [1] < [2];', [], TypeMismatch, {'pos': 10})
    expect_failure('print [1] + [2];', [], TypeMismatch, {'pos': 10})
    expect_failure('let a = [1]; print -a;', [], TypeMismatch, {'pos': 19})
    expect_failure('print ![];', [], TypeMismatch, {'pos': 6})
    expect_failure('if [] { print 1; }', [], TypeMismatch, {'pos': 0})
    expect_failure('while [true] { }', [], TypeMismatch, {'pos': 0})
    expect_failure('print [1] && true;', [], TypeMismatch, {'pos': 10})


def test_element_assignment():
    assert output_of('let a = [1, 2, 3]; a[1] = 20; a[2] = a[1] + 1; print a;') == ['[1, 20, 21]']
    assert output_of('let a = [[1, 2], [3, 4]]; a[1][0] = 9; a[0] = 5; print a;') == ['[5, [9, 4]]']
    assert output_of('let a = [1]; if true { a[0] = 2; let a = [7]; a[0] = 8; print a; } print a;') == ['[8]', '[2]']
    assert output_of('let a = [[[0]]]; a[0][0][0] = 1; print a; let i = 0; a[i][i] = [i, i + 1]; print a;') == ['[[[1]]]', '[[[0, 1]]]']
    assert output_of('let a = [1, 2]; a[a[0]] = 0; print a;') == ['[1, 0]']
    assert output_of('fn p(v) { print v; return v; } let a = [0, 0]; a[p(1)] = p(2); print a;') == ['2', '1', '[0, 2]']
    expect_failure('fn p(v) { print v; return v; } x[p(0)] = p(1);', ['1'], UnknownVariable, {'pos': 31, 'name': 'x'})
    expect_failure('fn p(v) { print v; return v; } let a = [0]; a[p(5)] = p(1);', ['1', '5'], IndexOutOfRange, {'pos': 45, 'index': 5, 'length': 1})
    expect_failure('let a = [[1], 2]; a[1][0] = 3;', [], TypeMismatch, {'pos': 22})
    expect_failure('let a = [[1], [2]]; a[2][0] = 3;', [], IndexOutOfRange, {'pos': 21, 'index': 2, 'length': 2})
    expect_failure('let a = [1]; a[true] = 3;', [], TypeMismatch, {'pos': 14})
    expect_failure('let n = 3; n[0] = 1;', [], TypeMismatch, {'pos': 12})
    expect_failure('let a = [[1, 2]]; a[0][-1] = 3;', [], IndexOutOfRange, {'pos': 22, 'index': -1, 'length': 2})
    expect_failure('let a = [1]; a[0] = [1][5];', [], IndexOutOfRange, {'pos': 23, 'index': 5, 'length': 1})


def test_indexing_errors():
    expect_failure('let a = [1, 2, 3]; print a[2]; print a[3];', ['3'], IndexOutOfRange, {'pos': 38, 'index': 3, 'length': 3})
    expect_failure('let a = [1, 2, 3]; print a[-1];', [], IndexOutOfRange, {'pos': 26, 'index': -1, 'length': 3})
    expect_failure('print [][0];', [], IndexOutOfRange, {'pos': 8, 'index': 0, 'length': 0})
    expect_failure('print 5[0];', [], TypeMismatch, {'pos': 7})
    expect_failure('print true[0];', [], TypeMismatch, {'pos': 10})
    expect_failure('print [1][false];', [], TypeMismatch, {'pos': 9})
    expect_failure('print [1][[0]];', [], TypeMismatch, {'pos': 9})
    expect_failure('let a = [[1, 2], [3]]; print a[1][1];', [], IndexOutOfRange, {'pos': 33, 'index': 1, 'length': 1})
    expect_failure('print [1, 2][1 / 0];', [], DivisionByZero, {'pos': 15})
    expect_failure('print x[0];', [], UnknownVariable, {'pos': 6, 'name': 'x'})
    expect_failure('print [1][y];', [], UnknownVariable, {'pos': 10, 'name': 'y'})
    expect_failure('fn p(v) { print v; return v; } print p(7)[p(0)];', ['7', '0'], TypeMismatch, {'pos': 41})
    expect_failure('fn p(v) { print v; return v; } print p([1])[p(2)];', ['[1]', '2'], IndexOutOfRange, {'pos': 43, 'index': 2, 'length': 1})


def test_len_and_push():
    assert output_of('let a = []; print push(a, 1); print push(a, [2]); print len(a); print a; print len([[], []]);') == ['1', '2', '2', '[1, [2]]', '2']
    assert output_of('let len = 3; let push = 4; print len + push; print len([1]);') == ['7', '1']
    expect_failure('print len(5);', [], TypeMismatch, {'pos': 6})
    expect_failure('print len([1], 2);', [], WrongArity, {'pos': 6, 'expected': 1, 'given': 2})
    expect_failure('print push([1]);', [], WrongArity, {'pos': 6, 'expected': 2, 'given': 1})
    expect_failure('print len();', [], WrongArity, {'pos': 6, 'expected': 1, 'given': 0})
    expect_failure('print push(1, 2);', [], TypeMismatch, {'pos': 6})
    expect_failure('print push(1, x);', [], UnknownVariable, {'pos': 14, 'name': 'x'})
    expect_failure('print len(x, y);', [], WrongArity, {'pos': 6, 'expected': 1, 'given': 2})
    expect_failure('fn len(a) { return 1; }', [], DuplicateFunction, {'pos': 3, 'name': 'len'})
    expect_failure('fn f() { } fn push(a, b) { return 1; } print 1;', [], DuplicateFunction, {'pos': 14, 'name': 'push'})
    assert output_of('fn deep(n) { if n == 0 { return len([1, 2]); } return deep(n - 1); } print deep(49);') == ['2']
    assert output_of('let a = []; let i = 0; while i < 5 { push(a, i * i); i = i + 1; } print a; print len(a);') == ['[0, 1, 4, 9, 16]', '5']


def test_break_and_continue():
    assert output_of('let i = 0; while true { i = i + 1; if i == 3 { continue; } if i > 5 { break; } print i; } print i;') == ['1', '2', '4', '5', '6']
    assert output_of('let i = 0; while i < 3 { let j = 0; while true { if j == i { break; } print j; j = j + 1; } i = i + 1; }') == ['0', '0', '1']
    assert output_of('let i = 0; while i < 4 { i = i + 1; if i % 2 == 0 { continue; } else { if i == 3 { break; } } print i; } print i;') == ['1', '3']
    assert output_of('let x = 1; while true { let x = 2; if true { let y = 3; break; } } print x;') == ['1']
    expect_failure('let x = 1; while true { let y = 5; break; } print y;', [], UnknownVariable, {'pos': 50, 'name': 'y'})
    assert output_of('fn first(xs, v) { let i = 0; while i < len(xs) { if xs[i] == v { return i; } i = i + 1; } return -1; } print first([4, 5, 6], 6); print first([], 1);') == ['2', '-1']
    assert output_of('fn f() { while true { break; } return 7; } print f();') == ['7']
    assert output_of('let n = 0; while n < 10 { n = n + 1; if n < 9 { continue; } print n; }') == ['9', '10']
    assert output_of('while false { break; } print 1;') == ['1']
    assert output_of('let i = 0; while i < 2 { i = i + 1; if i == 1 { continue; } else if i == 2 { print i; } }') == ['2']


def test_break_and_continue_placement():
    expect_failure('break;', [], UnexpectedToken, {'pos': 0})
    expect_failure('continue;', [], UnexpectedToken, {'pos': 0})
    expect_failure('if true { break; }', [], UnexpectedToken, {'pos': 10})
    expect_failure('fn f() { break; }', [], UnexpectedToken, {'pos': 9})
    expect_failure('while true { fn g() { break; } }', [], UnexpectedToken, {'pos': 13})
    assert output_of('fn f() { while true { if true { continue; } } } print 1;') == ['1']
    expect_failure('while true { break }', [], UnexpectedToken, {'pos': 19})
    expect_failure('let break = 1;', [], UnexpectedToken, {'pos': 4})
    expect_failure('print continue;', [], UnexpectedToken, {'pos': 6})


def test_assignment_parsing():
    expect_failure('let a = [1]; a[0] + 1 = 2;', [], UnexpectedToken, {'pos': 22})
    assert output_of('let a = [1]; a[0] == 1;') == []
    assert output_of('let a = [1]; a[0];') == []
    assert output_of('let a = [[1]]; a[0][0] = 2; a[0][0]; print a;') == ['[[2]]']
    expect_failure('let a = [1]; a[0 = 1;', [], UnexpectedToken, {'pos': 17})
    expect_failure('let a = [1]; a[] = 1;', [], UnexpectedToken, {'pos': 15})
    expect_failure('f()[0] = 1;', [], UnexpectedToken, {'pos': 7})
    expect_failure('[1][0] = 2;', [], UnexpectedToken, {'pos': 7})
    expect_failure('let a = [1, 2, ];', [], UnexpectedToken, {'pos': 15})
    expect_failure('print [;', [], UnexpectedToken, {'pos': 7})
    expect_failure('let a = [1]; a[0] = ;', [], UnexpectedToken, {'pos': 20})
    expect_failure('let a = [1]; a[0', [], UnexpectedEnd, {})
    expect_failure('print [1, 2', [], UnexpectedEnd, {})
    expect_failure('print a]', [], UnexpectedToken, {'pos': 7})
    expect_failure('let a = [1,, 2];', [], UnexpectedToken, {'pos': 11})
    expect_failure('print len([1, 2) ;', [], UnexpectedToken, {'pos': 15})


def test_steps_with_loop_control():
    assert output_of('let i = 0; while true { i = i + 1; if i < 3332 { continue; } break; } print i;') == ['3332']
    expect_failure('let i = 0; while true { i = i + 1; if i < 3333 { continue; } break; } print i;', [], StepLimit, {})
    assert output_of('let i = 0; while i < 4998 { i = i + 1; continue; } print i;') == ['4998']
    expect_failure('let i = 0; while i < 4999 { i = i + 1; continue; } print i;', [], StepLimit, {})
    expect_failure('let i = 0; while i < 5000 { i = i + 1; continue; } print i;', [], StepLimit, {})
    expect_failure('let a = []; while true { push(a, 0); } ', [], StepLimit, {})


def test_bigger_programs():
    assert output_of('\nfn sort(xs) {\n    let n = len(xs);\n    let i = 1;\n    while i < n {\n        let j = i;\n        while j > 0 {\n            if xs[j - 1] <= xs[j] { break; }\n            let t = xs[j]; xs[j] = xs[j - 1]; xs[j - 1] = t;\n            j = j - 1;\n        }\n        i = i + 1;\n    }\n    return xs;\n}\nlet data = [5, -2, 9, 0, 5, 3];\nlet same = sort(data);\nprint data; print same == data;\n') == ['[-2, 0, 3, 5, 5, 9]', 'true']
    assert output_of('\nfn matrix(n) {\n    let m = []; let i = 0;\n    while i < n {\n        let row = []; let j = 0;\n        while j < n { push(row, i * n + j); j = j + 1; }\n        push(m, row); i = i + 1;\n    }\n    return m;\n}\nfn transpose(m) {\n    let i = 0;\n    while i < len(m) {\n        let j = i + 1;\n        while j < len(m) { let t = m[i][j]; m[i][j] = m[j][i]; m[j][i] = t; j = j + 1; }\n        i = i + 1;\n    }\n}\nlet m = matrix(3); transpose(m); print m; print len(m[2]);\n') == ['[[0, 3, 6], [1, 4, 7], [2, 5, 8]]', '3']
    assert output_of('\nfn primes(limit) {\n    let out = []; let n = 2;\n    while true {\n        if n > limit { break; }\n        let d = 2; let prime = true;\n        while d * d <= n { if n % d == 0 { prime = false; break; } d = d + 1; }\n        n = n + 1;\n        if !prime { continue; }\n        push(out, n - 1);\n    }\n    return out;\n}\nprint primes(30);\n') == ['[2, 3, 5, 7, 11, 13, 17, 19, 23, 29]']
    expect_failure('\nfn stack() { return [[], 0]; }\nfn put(s, v) { push(s[0], v); s[1] = s[1] + 1; }\nfn pop(s) { let items = s[0]; let top = items[s[1] - 1]; s[1] = s[1] - 1; return top; }\nlet s = stack(); put(s, 4); put(s, 8); print pop(s); print s; print pop(s); print pop(s);\n', ['8', '[[4, 8], 1]', '4'], IndexOutOfRange, {'pos': 126, 'index': -1, 'length': 2})
