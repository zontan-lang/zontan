from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

Pos = Tuple[int, int]

KEYWORDS = ("let", "print")
SYMBOLS = "+-*/%(),=;?:"
BUILTINS = {"min": 2, "max": 2, "abs": 1}
PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2, "%": 2}
COND_LEVEL = 0
UNARY_LEVEL = 3
ATOM_LEVEL = 4


@dataclass
class Report:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    optimized: List[str] = field(default_factory=list)
    output: List[str] = field(default_factory=list)


@dataclass
class Token:
    kind: str
    text: str
    pos: Pos


@dataclass
class Num:
    value: int


@dataclass
class Var:
    name: str
    pos: Pos


@dataclass
class Neg:
    operand: "Expr"


@dataclass
class Binary:
    op: str
    left: "Expr"
    right: "Expr"
    pos: Pos


@dataclass
class Call:
    name: str
    args: List["Expr"]
    pos: Pos


@dataclass
class Cond:
    cond: "Expr"
    then: "Expr"
    otherwise: "Expr"
    pos: Pos


Expr = object


@dataclass
class Let:
    name: str
    value: Expr
    pos: Pos


@dataclass
class Print:
    value: Expr


class CalcError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def at(pos: Pos, message: str) -> str:
    return f"{pos[0]}:{pos[1]} {message}"


def tokenize(source: str) -> List[Token]:
    tokens = []
    line, col = 1, 1
    i = 0
    while i < len(source):
        ch = source[i]
        start = (line, col)
        if ch == "\n":
            line, col = line + 1, 1
            i += 1
        elif ch in " \t":
            col += 1
            i += 1
        elif ch == "#":
            while i < len(source) and source[i] != "\n":
                i += 1
                col += 1
        elif ch.isascii() and ch.isdigit():
            j = i
            while j < len(source) and source[j].isascii() and source[j].isdigit():
                j += 1
            tokens.append(Token("number", source[i:j], start))
            col += j - i
            i = j
        elif ch == "_" or (ch.isascii() and ch.isalpha()):
            j = i
            while j < len(source) and (source[j] == "_" or (source[j].isascii() and source[j].isalnum())):
                j += 1
            word = source[i:j]
            tokens.append(Token("keyword" if word in KEYWORDS else "name", word, start))
            col += j - i
            i = j
        elif ch in SYMBOLS:
            tokens.append(Token("symbol", ch, start))
            col += 1
            i += 1
        else:
            raise CalcError(at(start, f"unexpected character {ch}"))
    return tokens


class Parser:
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.at = 0

    def peek(self) -> Optional[Token]:
        return self.tokens[self.at] if self.at < len(self.tokens) else None

    def next(self) -> Token:
        token = self.peek()
        if token is None:
            raise CalcError("unexpected end")
        self.at += 1
        return token

    def fail(self, token: Token):
        raise CalcError(at(token.pos, "unexpected token"))

    def is_symbol(self, text: str) -> bool:
        token = self.peek()
        return token is not None and token.kind == "symbol" and token.text == text

    def expect_symbol(self, text: str) -> Token:
        token = self.next()
        if token.kind != "symbol" or token.text != text:
            self.fail(token)
        return token

    def expect_name(self) -> Token:
        token = self.next()
        if token.kind != "name":
            self.fail(token)
        return token

    def program(self) -> list:
        statements = []
        while self.peek() is not None:
            statements.append(self.statement())
        return statements

    def statement(self):
        token = self.next()
        if token.kind == "keyword" and token.text == "let":
            name = self.expect_name()
            self.expect_symbol("=")
            value = self.expr()
            self.expect_symbol(";")
            return Let(name.text, value, name.pos)
        if token.kind == "keyword" and token.text == "print":
            value = self.expr()
            self.expect_symbol(";")
            return Print(value)
        self.fail(token)

    def expr(self) -> Expr:
        cond = self.binary(1)
        if not self.is_symbol("?"):
            return cond
        question = self.next()
        then = self.expr()
        self.expect_symbol(":")
        otherwise = self.expr()
        return Cond(cond, then, otherwise, question.pos)

    def binary(self, level: int) -> Expr:
        if level == UNARY_LEVEL:
            return self.unary()
        left = self.binary(level + 1)
        while True:
            token = self.peek()
            if token is None or token.kind != "symbol" or PRECEDENCE.get(token.text) != level:
                return left
            self.next()
            right = self.binary(level + 1)
            left = Binary(token.text, left, right, token.pos)

    def unary(self) -> Expr:
        if self.is_symbol("-"):
            self.next()
            return Neg(self.unary())
        return self.primary()

    def primary(self) -> Expr:
        token = self.next()
        if token.kind == "number":
            return Num(int(token.text))
        if token.kind == "name":
            if self.is_symbol("("):
                return self.call(token)
            return Var(token.text, token.pos)
        if token.kind == "symbol" and token.text == "(":
            inner = self.expr()
            self.expect_symbol(")")
            return inner
        self.fail(token)

    def call(self, name: Token) -> Expr:
        self.expect_symbol("(")
        args = []
        if self.is_symbol(")"):
            self.next()
            return Call(name.text, args, name.pos)
        while True:
            args.append(self.expr())
            token = self.next()
            if token.kind == "symbol" and token.text == ")":
                return Call(name.text, args, name.pos)
            if token.kind != "symbol" or token.text != ",":
                self.fail(token)


def parse(source: str) -> list:
    return Parser(tokenize(source)).program()


def check_expr(expr: Expr, defined: set, problems: list):
    if isinstance(expr, Var):
        if expr.name not in defined:
            problems.append((expr.pos, f"unknown variable {expr.name}"))
    elif isinstance(expr, Neg):
        check_expr(expr.operand, defined, problems)
    elif isinstance(expr, Binary):
        check_expr(expr.left, defined, problems)
        check_expr(expr.right, defined, problems)
    elif isinstance(expr, Call):
        if expr.name not in BUILTINS:
            problems.append((expr.pos, f"unknown function {expr.name}"))
        elif BUILTINS[expr.name] != len(expr.args):
            problems.append((expr.pos, f"wrong arity {expr.name}"))
        for arg in expr.args:
            check_expr(arg, defined, problems)
    elif isinstance(expr, Cond):
        check_expr(expr.cond, defined, problems)
        check_expr(expr.then, defined, problems)
        check_expr(expr.otherwise, defined, problems)


def check_program(statements: list) -> List[str]:
    defined = set()
    problems = []
    for statement in statements:
        check_expr(statement.value, defined, problems)
        if isinstance(statement, Let):
            defined.add(statement.name)
    return [at(pos, message) for pos, message in sorted(problems)]


def reads(expr: Expr, names: set):
    if isinstance(expr, Var):
        names.add(expr.name)
    elif isinstance(expr, Neg):
        reads(expr.operand, names)
    elif isinstance(expr, Binary):
        reads(expr.left, names)
        reads(expr.right, names)
    elif isinstance(expr, Call):
        for arg in expr.args:
            reads(arg, names)
    elif isinstance(expr, Cond):
        reads(expr.cond, names)
        reads(expr.then, names)
        reads(expr.otherwise, names)


def unused_warnings(statements: list) -> list:
    pending: Dict[str, Pos] = {}
    warnings = []
    for statement in statements:
        names = set()
        reads(statement.value, names)
        for name in names:
            pending.pop(name, None)
        if isinstance(statement, Let):
            if statement.name in pending:
                warnings.append((pending[statement.name], f"unused variable {statement.name}"))
            pending[statement.name] = statement.pos
    for name, pos in pending.items():
        warnings.append((pos, f"unused variable {name}"))
    return warnings


def divide(op: str, a: int, b: int) -> int:
    quotient = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        quotient = -quotient
    return quotient if op == "/" else a - b * quotient


def apply_binary(op: str, a: int, b: int) -> int:
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    return divide(op, a, b)


def apply_builtin(name: str, args: List[int]) -> int:
    if name == "min":
        return min(args)
    if name == "max":
        return max(args)
    return abs(args[0])


def fold(expr: Expr, constants: Dict[str, int], warnings: list) -> Expr:
    if isinstance(expr, Var) and expr.name in constants:
        return Num(constants[expr.name])
    if isinstance(expr, Neg):
        operand = fold(expr.operand, constants, warnings)
        if isinstance(operand, Num):
            return Num(-operand.value)
        return Neg(operand)
    if isinstance(expr, Binary):
        left = fold(expr.left, constants, warnings)
        right = fold(expr.right, constants, warnings)
        divides_by_zero = expr.op in "/%" and isinstance(right, Num) and right.value == 0
        if isinstance(left, Num) and isinstance(right, Num) and not divides_by_zero:
            return Num(apply_binary(expr.op, left.value, right.value))
        return Binary(expr.op, left, right, expr.pos)
    if isinstance(expr, Call):
        args = [fold(arg, constants, warnings) for arg in expr.args]
        if all(isinstance(arg, Num) for arg in args):
            return Num(apply_builtin(expr.name, [arg.value for arg in args]))
        return Call(expr.name, args, expr.pos)
    if isinstance(expr, Cond):
        cond = fold(expr.cond, constants, warnings)
        if isinstance(cond, Num):
            warnings.append((expr.pos, "constant condition"))
            return fold(expr.then if cond.value != 0 else expr.otherwise, constants, warnings)
        return Cond(cond, fold(expr.then, constants, warnings), fold(expr.otherwise, constants, warnings), expr.pos)
    return expr


def fold_program(statements: list, warnings: list) -> list:
    constants: Dict[str, int] = {}
    folded = []
    for statement in statements:
        value = fold(statement.value, constants, warnings)
        if isinstance(statement, Let):
            if isinstance(value, Num):
                constants[statement.name] = value.value
            else:
                constants.pop(statement.name, None)
            folded.append(Let(statement.name, value, statement.pos))
        else:
            folded.append(Print(value))
    return folded


def zero_divisions(expr: Expr, warnings: list):
    if isinstance(expr, Neg):
        zero_divisions(expr.operand, warnings)
    elif isinstance(expr, Binary):
        if expr.op in "/%" and isinstance(expr.right, Num) and expr.right.value == 0:
            warnings.append((expr.pos, "division by zero"))
        zero_divisions(expr.left, warnings)
        zero_divisions(expr.right, warnings)
    elif isinstance(expr, Call):
        for arg in expr.args:
            zero_divisions(arg, warnings)
    elif isinstance(expr, Cond):
        zero_divisions(expr.cond, warnings)
        zero_divisions(expr.then, warnings)
        zero_divisions(expr.otherwise, warnings)


def level(expr: Expr) -> int:
    if isinstance(expr, Binary):
        return PRECEDENCE[expr.op]
    if isinstance(expr, Neg):
        return UNARY_LEVEL
    if isinstance(expr, Cond):
        return COND_LEVEL
    return ATOM_LEVEL


def show_at(expr: Expr, minimum: int) -> str:
    text = show(expr)
    return f"({text})" if level(expr) < minimum else text


def show(expr: Expr) -> str:
    if isinstance(expr, Num):
        return str(expr.value)
    if isinstance(expr, Var):
        return expr.name
    if isinstance(expr, Neg):
        return "-" + show_at(expr.operand, UNARY_LEVEL)
    if isinstance(expr, Binary):
        own = PRECEDENCE[expr.op]
        return f"{show_at(expr.left, own)} {expr.op} {show_at(expr.right, own + 1)}"
    if isinstance(expr, Call):
        return f"{expr.name}({', '.join(show(arg) for arg in expr.args)})"
    if isinstance(expr, Cond):
        return f"{show_at(expr.cond, 1)} ? {show(expr.then)} : {show(expr.otherwise)}"
    raise AssertionError(f"cannot show {expr!r}")


def show_statement(statement) -> str:
    if isinstance(statement, Let):
        return f"let {statement.name} = {show(statement.value)};"
    return f"print {show(statement.value)};"


def evaluate(expr: Expr, variables: Dict[str, int]) -> int:
    if isinstance(expr, Num):
        return expr.value
    if isinstance(expr, Var):
        return variables[expr.name]
    if isinstance(expr, Neg):
        return -evaluate(expr.operand, variables)
    if isinstance(expr, Binary):
        a = evaluate(expr.left, variables)
        b = evaluate(expr.right, variables)
        if expr.op in "/%" and b == 0:
            raise CalcError(at(expr.pos, "division by zero"))
        return apply_binary(expr.op, a, b)
    if isinstance(expr, Call):
        return apply_builtin(expr.name, [evaluate(arg, variables) for arg in expr.args])
    if isinstance(expr, Cond):
        chosen = expr.then if evaluate(expr.cond, variables) != 0 else expr.otherwise
        return evaluate(chosen, variables)
    raise AssertionError(f"cannot evaluate {expr!r}")


def execute(statements: list) -> List[str]:
    variables: Dict[str, int] = {}
    output = []
    for statement in statements:
        try:
            value = evaluate(statement.value, variables)
        except CalcError as error:
            output.append(f"error {error.message}")
            return output
        if isinstance(statement, Let):
            variables[statement.name] = value
        else:
            output.append(str(value))
    return output


def run(source: str) -> Report:
    try:
        statements = parse(source)
    except CalcError as error:
        return Report(errors=[error.message])
    errors = check_program(statements)
    if errors:
        return Report(errors=errors)
    warnings = unused_warnings(statements)
    optimized = fold_program(statements, warnings)
    for statement in optimized:
        zero_divisions(statement.value, warnings)
    return Report(
        warnings=[at(pos, message) for pos, message in sorted(warnings)],
        optimized=[show_statement(statement) for statement in optimized],
        output=execute(statements),
    )
