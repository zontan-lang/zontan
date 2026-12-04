import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from blackbox import Case

PROGRAMS = [
    ('arithmetic_and_precedence', 'print 1 + 2 * 3; print (1 + 2) * 3; print 10 - 4 - 3; print 100 / 10 / 5;', ['7', '9', '3', '2'], None),
    ('arithmetic_and_precedence', 'print -7 / 2; print 7 % 3; print -7 % 3; print 7 % -3; print --4; print 2 * -3;', ['-3', '1', '-1', '1', '4', '-6'], None),
    ('arithmetic_and_precedence', 'print 0;', ['0'], None),
    ('booleans_and_comparisons', 'print 1 < 2; print 2 <= 1; print 3 == 3; print true != false; print !true; print 1 + 1 == 2 && 3 > 2;', ['true', 'false', 'true', 'true', 'false', 'true'], None),
    ('booleans_and_comparisons', 'print false || true && false; print (false || true) && false;', ['false', 'false'], None),
    ('booleans_and_comparisons', 'print true == (1 < 2); print 5 >= 5;', ['true', 'true'], None),
    ('calls', 'print 1; print nope(1);', ['1'], 'unknown function nope at 15'),
    ('calls', 'fn f(a, b) { return a; } print f(1);', [], 'wrong arity at 31: expected 2, given 1'),
    ('calls', 'fn f() { return 1; } print f(x);', [], 'wrong arity at 27: expected 0, given 1'),
    ('calls', 'print nope(x);', [], 'unknown function nope at 6'),
    ('calls', 'fn f(a, b) { return a + b; } fn p(v) { print v; return v; } print f(p(1), p(x));', ['1'], 'unknown variable x at 76'),
    ('comments_and_whitespace', '# header\nlet a = 4; # four\n\tprint a\n*\na; #end', ['16'], None),
    ('comments_and_whitespace', '', [], None),
    ('comments_and_whitespace', '# only a comment', [], None),
    ('comments_and_whitespace', 'fn f() { print 1; }', [], None),
    ('division_by_zero', 'print 6 / 3; print 1 % (2 - 2);', ['2'], 'division by zero at 21'),
    ('division_by_zero', 'let z = 0; print 5 / z;', [], 'division by zero at 19'),
    ('expression_statements', 'fn p(x) { print x; return x; } p(4); 1 + 2; p(p(5));', ['4', '5', '5'], None),
    ('expression_statements', 'let x = 3; x; (x);', [], None),
    ('function_scope_is_isolated', 'let g = 7; fn f(x) { let g = x; return g; } print f(3); print g;', ['3', '7'], None),
    ('function_scope_is_isolated', 'let g = 7; fn f() { return g; } print f();', [], 'unknown variable g at 27'),
    ('function_scope_is_isolated', 'let f = 2; fn f(f) { return f * 10; } print f(f);', ['20'], None),
    ('functions_and_recursion', '\n    print fact(10);\n    fn fact(n) { if n <= 1 { return 1; } return n * fact(n - 1); }\n    fn fib(n) { if n < 2 { return n; } return fib(n - 1) + fib(n - 2); }\n    print fib(15);\n    fn nothing() { let a = 1; }\n    print nothing();\n    fn both(a, b) { print a; print b; return a == b; }\n    print both(1, 2);\n    ', ['3628800', '610', '0', '1', '2', 'false'], None),
    ('if_else_chains', '\n    fn sign(n) {\n        if n < 0 { return -1; } else if n == 0 { return 0; } else { return 1; }\n    }\n    print sign(-5); print sign(0); print sign(9);\n    if false { print 1; }\n    if false { print 2; } else { print 3; }\n    ', ['-1', '0', '1', '3'], None),
    ('operands_evaluated_before_type_check', 'print true + x;', [], 'unknown variable x at 13'),
    ('operands_evaluated_before_type_check', 'print (1 / 0) + true;', [], 'division by zero at 9'),
    ('operands_evaluated_before_type_check', 'fn p(v) { print v; return v; } print p(true) + p(2);', ['true', '2'], 'type mismatch at 45'),
    ('parse_errors_run_nothing', 'print 1; print 2 +;', [], 'unexpected token at 18'),
    ('parse_errors_run_nothing', 'print 1;\nfn f() { }\nfn g() { }\nfn f(x) { }', [], 'duplicate function f at 34'),
    ('parse_errors_run_nothing', 'fn a() {} fn a() {} fn a() {} print 1 +', [], 'unexpected end'),
    ('return_inside_loops', '\n    fn first_square_over(limit) {\n        let i = 0;\n        while true { if i * i > limit { return i; } i = i + 1; }\n    }\n    print first_square_over(50);\n    ', ['8'], None),
    ('runtime_errors_keep_output', 'print 1; print x; print 2;', ['1'], 'unknown variable x at 15'),
    ('runtime_errors_keep_output', 'let a = 1; print a; b = 2;', ['1'], 'unknown variable b at 20'),
    ('runtime_errors_keep_output', 'if true { let t = 1; } print 5; t = 2;', ['5'], 'unknown variable t at 32'),
    ('runtime_errors_keep_output', 'b = c;', [], 'unknown variable c at 4'),
    ('short_circuit', 'fn boom() { print 99; return true; } print false && boom(); print true || boom(); print true && boom();', ['false', 'true', '99', 'true'], None),
    ('short_circuit', 'print false && 1 / 0 == 0;', ['false'], None),
    ('stack_overflow', 'fn down(n) { if n == 0 { return 0; } return 1 + down(n - 1); } print down(49);', ['49'], None),
    ('stack_overflow', 'fn down(n) { if n == 0 { return 0; } return 1 + down(n - 1); } print 7; print down(50);', ['7'], 'stack overflow at 48'),
    ('stack_overflow', 'fn loop(n) { print n; loop(n + 1); } loop(1);', ['1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12', '13', '14', '15', '16', '17', '18', '19', '20', '21', '22', '23', '24', '25', '26', '27', '28', '29', '30', '31', '32', '33', '34', '35', '36', '37', '38', '39', '40', '41', '42', '43', '44', '45', '46', '47', '48', '49', '50'], 'stack overflow at 22'),
    ('step_limit', 'let i = 0; while true { i = i + 1; }', [], 'step limit'),
    ('step_limit', 'let i = 0; while i < 5000 { print i; i = i + 1; }', ('RANGE', 0, 4999), 'step limit'),
    ('step_limit', 'let i = 0; while i < 9998 { i = i + 1; }', [], None),
    ('step_limit', 'let i = 0; while i < 9998 { i = i + 1; } print i;', [], 'step limit'),
    ('step_limit', 'let i = 0; while i < 9997 { i = i + 1; } print i;', ['9997'], None),
    ('step_limit', 'fn f(n) { if n > 0 { return n; } return 0; } let i = 0; while i < 3332 { i = i + f(1); } print i;', ['3332'], None),
    ('step_limit', 'fn f(n) { if n > 0 { return n; } return 0; } let i = 0; while i < 3333 { i = i + f(1); } print i;', [], 'step limit'),
    ('step_limit', 'let i = 0; while i < 3332 { if false { } else if i < 0 { } i = i + 1; } print i;', ['3332'], None),
    ('step_limit', 'let i = 0; while i < 3333 { if false { } else if i < 0 { } i = i + 1; } print i;', [], 'step limit'),
    ('type_mismatch', 'print 1 + true;', [], 'type mismatch at 8'),
    ('type_mismatch', 'print !5;', [], 'type mismatch at 6'),
    ('type_mismatch', 'print -false;', [], 'type mismatch at 6'),
    ('type_mismatch', 'print 1 == true;', [], 'type mismatch at 8'),
    ('type_mismatch', 'print 1 && true;', [], 'type mismatch at 8'),
    ('type_mismatch', 'print false || 1;', [], 'type mismatch at 12'),
    ('type_mismatch', 'print false < true;', [], 'type mismatch at 12'),
    ('type_mismatch', 'if 1 { print 1; }', [], 'type mismatch at 0'),
    ('type_mismatch', 'print 0; while 2 - 2 { }', ['0'], 'type mismatch at 9'),
    ('type_mismatch', 'let ok = false; if ok { } else if 3 { }', [], 'type mismatch at 31'),
    ('type_mismatch', 'print true && 5;', [], 'type mismatch at 11'),
    ('unexpected_char', 'print 1;\nprint 2 $ 3;', [], 'unexpected character $ at 17'),
    ('unexpected_char', 'print true & false;', [], 'unexpected character & at 11'),
    ('unexpected_char', 'print (1 + ;  |', [], 'unexpected character | at 14'),
    ('unexpected_char', 'let x = 1.5;', [], 'unexpected character . at 9'),
    ('unexpected_end', 'print 1', [], 'unexpected end'),
    ('unexpected_end', 'let x =', [], 'unexpected end'),
    ('unexpected_end', 'if true { print 1;', [], 'unexpected end'),
    ('unexpected_end', 'fn f(', [], 'unexpected end'),
    ('unexpected_end', 'print (1 + 2', [], 'unexpected end'),
    ('unexpected_end', 'while x', [], 'unexpected end'),
    ('unexpected_end', 'print f(1,', [], 'unexpected end'),
    ('unexpected_token', 'print 1 print 2;', [], 'unexpected token at 8'),
    ('unexpected_token', 'let 5 = 1;', [], 'unexpected token at 4'),
    ('unexpected_token', 'let if = 1;', [], 'unexpected token at 4'),
    ('unexpected_token', 'print 1 < 2 < 3;', [], 'unexpected token at 12'),
    ('unexpected_token', 'print (1 + 2;', [], 'unexpected token at 12'),
    ('unexpected_token', 'print 1 +;', [], 'unexpected token at 9'),
    ('unexpected_token', 'return 1;', [], 'unexpected token at 0'),
    ('unexpected_token', 'if true { return 1; }', [], 'unexpected token at 10'),
    ('unexpected_token', 'fn f() { fn g() { } }', [], 'unexpected token at 9'),
    ('unexpected_token', 'while true { fn g() { } }', [], 'unexpected token at 13'),
    ('unexpected_token', 'f(1) = 2;', [], 'unexpected token at 5'),
    ('unexpected_token', 'fn f(a b) { }', [], 'unexpected token at 7'),
    ('unexpected_token', 'fn (a) { }', [], 'unexpected token at 3'),
    ('unexpected_token', 'print 1; }', [], 'unexpected token at 9'),
    ('unexpected_token', 'else { }', [], 'unexpected token at 0'),
    ('unexpected_token', 'x == 1 = 2;', [], 'unexpected token at 7'),
    ('unexpected_token', 'print f(1,);', [], 'unexpected token at 10'),
    ('unexpected_token', 'let x = = 1;', [], 'unexpected token at 8'),
    ('variables_and_scopes', 'let x = 1; x = x + 1; print x;', ['2'], None),
    ('variables_and_scopes', 'let x = 1; if true { let x = 10; print x; } print x;', ['10', '1'], None),
    ('variables_and_scopes', 'let x = 1; if true { x = 5; let y = 2; } print x;', ['5'], None),
    ('variables_and_scopes', 'let x = 1; let x = x + 1; print x;', ['2'], None),
    ('variables_and_scopes', 'let n = 0; while n < 3 { let sq = n * n; print sq; n = n + 1; }', ['0', '1', '4'], None),
]


def expected_lines(output):
    if isinstance(output, tuple):
        _, start, stop = output
        return [str(n) for n in range(start, stop)]
    return output


def cases():
    found = []
    for index, (group, source, output, error) in enumerate(PROGRAMS):
        stdout = "".join(line + "\n" for line in expected_lines(output))
        stderr_has = [] if error is None else [f"error: {error}\n"]
        found.append(Case(f"{group}-{index}", stdin=source, stdout=stdout, stderr_has=stderr_has,
                          exit_code=0 if error is None else 1))
    return found
