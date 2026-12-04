from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

Pos = Tuple[int, int]

KEYWORDS = ("let", "print", "if", "else", "while", "fn", "return")
TWO_CHAR_SYMBOLS = ("==", "!=", "<=", ">=", "&&", "||")
ONE_CHAR_SYMBOLS = "+-*/%(){},;=<>!?:"
BUILTINS = {"min": 2, "max": 2, "abs": 1}
PRECEDENCE = {
    "||": 1,
    "&&": 2,
    "==": 3,
    "!=": 3,
    "<": 4,
    "<=": 4,
    ">": 4,
    ">=": 4,
    "+": 5,
    "-": 5,
    "*": 6,
    "/": 6,
    "%": 6,
}
CONDITIONAL_LEVEL = 0
LOWEST_BINARY_LEVEL = 1
UNARY_LEVEL = 7
ATOM_LEVEL = 8
SAME_OPERAND_OPS = ("-", "/", "%", "==", "!=", "<", "<=", ">", ">=", "&&", "||")
STEP_LIMIT = 1000
CALL_DEPTH_LIMIT = 50
INDENT = "    "


@dataclass
class Report:
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    optimized: List[str] = field(default_factory=list)
    output: List[str] = field(default_factory=list)
    stats: List[str] = field(default_factory=list)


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
class Unary:
    op: str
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
    condition: "Expr"
    then: "Expr"
    otherwise: "Expr"
    pos: Pos


Expr = object


@dataclass
class Let:
    name: str
    value: Expr
    pos: Pos
    name_pos: Pos


@dataclass
class Assign:
    name: str
    value: Expr
    pos: Pos


@dataclass
class Print:
    value: Expr
    pos: Pos


@dataclass
class CallStmt:
    call: Call
    pos: Pos


@dataclass
class Return:
    value: Expr
    pos: Pos


@dataclass
class If:
    condition: Expr
    then_body: list
    else_body: Optional[list]
    pos: Pos


@dataclass
class While:
    condition: Expr
    body: list
    pos: Pos


Stmt = object


@dataclass
class Param:
    name: str
    pos: Pos


@dataclass
class FnDecl:
    name: str
    params: List[Param]
    body: list
    pos: Pos


@dataclass
class Program:
    items: list

    def functions(self) -> List[FnDecl]:
        return [item for item in self.items if isinstance(item, FnDecl)]

    def top_level(self) -> list:
        return [item for item in self.items if not isinstance(item, FnDecl)]


class MiniError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def at(pos: Pos, message: str) -> str:
    return f"{pos[0]}:{pos[1]} {message}"


def sorted_messages(problems: List[Tuple[Pos, str]]) -> List[str]:
    return [at(pos, message) for pos, message in sorted(problems)]


def is_digit(ch: str) -> bool:
    return ch.isascii() and ch.isdigit()


def is_name_start(ch: str) -> bool:
    return ch == "_" or (ch.isascii() and ch.isalpha())


def is_name_char(ch: str) -> bool:
    return is_name_start(ch) or is_digit(ch)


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
        elif is_digit(ch):
            j = i
            while j < len(source) and is_digit(source[j]):
                j += 1
            tokens.append(Token("number", source[i:j], start))
            col += j - i
            i = j
        elif is_name_start(ch):
            j = i
            while j < len(source) and is_name_char(source[j]):
                j += 1
            word = source[i:j]
            tokens.append(Token("keyword" if word in KEYWORDS else "name", word, start))
            col += j - i
            i = j
        elif source[i:i + 2] in TWO_CHAR_SYMBOLS:
            tokens.append(Token("symbol", source[i:i + 2], start))
            col += 2
            i += 2
        elif ch in ONE_CHAR_SYMBOLS:
            tokens.append(Token("symbol", ch, start))
            col += 1
            i += 1
        else:
            raise MiniError(at(start, f"unexpected character {ch}"))
    return tokens


class Parser:
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.at = 0

    def peek(self, offset: int = 0) -> Optional[Token]:
        index = self.at + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def next(self) -> Token:
        token = self.peek()
        if token is None:
            raise MiniError("unexpected end")
        self.at += 1
        return token

    def fail(self, token: Token):
        raise MiniError(at(token.pos, "unexpected token"))

    def is_symbol(self, text: str, offset: int = 0) -> bool:
        token = self.peek(offset)
        return token is not None and token.kind == "symbol" and token.text == text

    def is_keyword(self, text: str) -> bool:
        token = self.peek()
        return token is not None and token.kind == "keyword" and token.text == text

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

    def program(self) -> Program:
        items = []
        while self.peek() is not None:
            if self.is_keyword("fn"):
                items.append(self.function())
            else:
                items.append(self.statement())
        return Program(items)

    def function(self) -> FnDecl:
        self.next()
        name = self.expect_name()
        self.expect_symbol("(")
        params = []
        if self.is_symbol(")"):
            self.next()
        else:
            while True:
                param = self.expect_name()
                params.append(Param(param.text, param.pos))
                token = self.next()
                if token.kind == "symbol" and token.text == ")":
                    break
                if token.kind != "symbol" or token.text != ",":
                    self.fail(token)
        body = self.block()
        return FnDecl(name.text, params, body, name.pos)

    def block(self) -> list:
        self.expect_symbol("{")
        statements = []
        while not self.is_symbol("}"):
            statements.append(self.statement())
        self.next()
        return statements

    def statement(self) -> Stmt:
        token = self.next()
        if token.kind == "keyword":
            if token.text == "let":
                name = self.expect_name()
                self.expect_symbol("=")
                value = self.expr()
                self.expect_symbol(";")
                return Let(name.text, value, token.pos, name.pos)
            if token.text == "print":
                value = self.expr()
                self.expect_symbol(";")
                return Print(value, token.pos)
            if token.text == "return":
                value = self.expr()
                self.expect_symbol(";")
                return Return(value, token.pos)
            if token.text == "if":
                return self.if_statement(token)
            if token.text == "while":
                condition = self.expr()
                body = self.block()
                return While(condition, body, token.pos)
            self.fail(token)
        if token.kind == "name":
            if self.is_symbol("="):
                self.next()
                value = self.expr()
                self.expect_symbol(";")
                return Assign(token.text, value, token.pos)
            if self.is_symbol("("):
                call = self.call(token)
                self.expect_symbol(";")
                return CallStmt(call, token.pos)
            self.fail(self.next())
        self.fail(token)

    def if_statement(self, keyword: Token) -> If:
        condition = self.expr()
        then_body = self.block()
        else_body = None
        if self.is_keyword("else"):
            self.next()
            if self.is_keyword("if"):
                else_body = [self.if_statement(self.next())]
            else:
                else_body = self.block()
        return If(condition, then_body, else_body, keyword.pos)

    def expr(self) -> Expr:
        condition = self.binary(LOWEST_BINARY_LEVEL)
        if not self.is_symbol("?"):
            return condition
        pos = self.next().pos
        then = self.expr()
        self.expect_symbol(":")
        otherwise = self.expr()
        return Cond(condition, then, otherwise, pos)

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
        if self.is_symbol("-") or self.is_symbol("!"):
            op = self.next().text
            return Unary(op, self.unary())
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

    def call(self, name: Token) -> Call:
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


def parse(source: str) -> Program:
    return Parser(tokenize(source)).program()


def statement_exprs(statement: Stmt) -> List[Expr]:
    if isinstance(statement, CallStmt):
        return [statement.call]
    return [statement.condition] if isinstance(statement, (If, While)) else [statement.value]


def child_blocks(statement: Stmt) -> List[list]:
    if isinstance(statement, If):
        return [statement.then_body] if statement.else_body is None else [statement.then_body, statement.else_body]
    if isinstance(statement, While):
        return [statement.body]
    return []


def all_statements(statements: list) -> list:
    found = []
    for statement in statements:
        found.append(statement)
        for block in child_blocks(statement):
            found.extend(all_statements(block))
    return found


def program_statements(program: Program) -> list:
    found = all_statements(program.top_level())
    for function in program.functions():
        found.extend(all_statements(function.body))
    return found


def program_exprs(program: Program) -> List[Expr]:
    return [expr for statement in program_statements(program) for expr in statement_exprs(statement)]


def all_blocks(statements: list) -> List[list]:
    blocks = [statements]
    for statement in statements:
        for block in child_blocks(statement):
            blocks.extend(all_blocks(block))
    return blocks


class Checker:
    def __init__(self, program: Program):
        self.program = program
        self.functions: Dict[str, FnDecl] = {}
        self.problems: List[Tuple[Pos, str]] = []

    def report(self, pos: Pos, message: str):
        self.problems.append((pos, message))

    def run(self) -> List[str]:
        self.declare_functions()
        for function in self.program.functions():
            self.check_function(function)
        self.check_block(self.program.top_level(), [set()], in_function=False)
        return sorted_messages(self.problems)

    def declare_functions(self):
        for function in self.program.functions():
            if function.name in self.functions or function.name in BUILTINS:
                self.report(function.pos, f"duplicate function {function.name}")
            else:
                self.functions[function.name] = function

    def check_function(self, function: FnDecl):
        names = set()
        for param in function.params:
            if param.name in names:
                self.report(param.pos, f"duplicate parameter {param.name}")
            names.add(param.name)
        self.check_block(function.body, [names], in_function=True)

    def check_block(self, statements: list, scopes: List[Set[str]], in_function: bool):
        scopes.append(set())
        for statement in statements:
            self.check_statement(statement, scopes, in_function)
        scopes.pop()

    def check_statement(self, statement: Stmt, scopes: List[Set[str]], in_function: bool):
        if isinstance(statement, Let):
            self.check_expr(statement.value, scopes)
            scopes[-1].add(statement.name)
        elif isinstance(statement, Assign):
            if not is_defined(statement.name, scopes):
                self.report(statement.pos, f"unknown variable {statement.name}")
            self.check_expr(statement.value, scopes)
        elif isinstance(statement, Return):
            if not in_function:
                self.report(statement.pos, "return outside function")
            self.check_expr(statement.value, scopes)
        elif isinstance(statement, If):
            self.check_expr(statement.condition, scopes)
            self.check_block(statement.then_body, scopes, in_function)
            if statement.else_body is not None:
                self.check_block(statement.else_body, scopes, in_function)
        elif isinstance(statement, While):
            self.check_expr(statement.condition, scopes)
            self.check_block(statement.body, scopes, in_function)
        else:
            for expr in statement_exprs(statement):
                self.check_expr(expr, scopes)

    def check_expr(self, expr: Expr, scopes: List[Set[str]]):
        if isinstance(expr, Var):
            if not is_defined(expr.name, scopes):
                self.report(expr.pos, f"unknown variable {expr.name}")
        elif isinstance(expr, Unary):
            self.check_expr(expr.operand, scopes)
        elif isinstance(expr, Binary):
            self.check_expr(expr.left, scopes)
            self.check_expr(expr.right, scopes)
        elif isinstance(expr, Call):
            self.check_call(expr)
            for arg in expr.args:
                self.check_expr(arg, scopes)
        elif isinstance(expr, Cond):
            self.check_expr(expr.condition, scopes)
            self.check_expr(expr.then, scopes)
            self.check_expr(expr.otherwise, scopes)

    def check_call(self, call: Call):
        if call.name in BUILTINS:
            arity = BUILTINS[call.name]
        elif call.name in self.functions:
            arity = len(self.functions[call.name].params)
        else:
            self.report(call.pos, f"unknown function {call.name}")
            return
        if arity != len(call.args):
            self.report(call.pos, f"wrong arity {call.name}")


def is_defined(name: str, scopes: List[Set[str]]) -> bool:
    return any(name in scope for scope in scopes)


@dataclass
class Binding:
    name: str
    pos: Pos
    kind: str
    used: bool = False


class UsageTracker:
    def __init__(self):
        self.bindings: List[Binding] = []

    def bind(self, scopes: List[Dict[str, Binding]], name: str, pos: Pos, kind: str):
        binding = Binding(name, pos, kind)
        self.bindings.append(binding)
        scopes[-1][name] = binding

    def visit_block(self, statements: list, scopes: List[Dict[str, Binding]]):
        scopes.append({})
        for statement in statements:
            self.visit_statement(statement, scopes)
        scopes.pop()

    def visit_statement(self, statement: Stmt, scopes: List[Dict[str, Binding]]):
        for expr in statement_exprs(statement):
            mark_reads(expr, scopes)
        if isinstance(statement, Let):
            self.bind(scopes, statement.name, statement.name_pos, "variable")
        for block in child_blocks(statement):
            self.visit_block(block, scopes)

    def visit_function(self, function: FnDecl):
        scopes: List[Dict[str, Binding]] = [{}]
        for param in function.params:
            self.bind(scopes, param.name, param.pos, "parameter")
        self.visit_block(function.body, scopes)

    def warnings(self) -> List[Tuple[Pos, str]]:
        return [(b.pos, f"unused {b.kind} {b.name}") for b in self.bindings if not b.used]


def lookup(name: str, scopes: List[Dict[str, Binding]]) -> Optional[Binding]:
    for scope in reversed(scopes):
        if name in scope:
            return scope[name]
    return None


def mark_reads(expr: Expr, scopes: List[Dict[str, Binding]]):
    if isinstance(expr, Var):
        binding = lookup(expr.name, scopes)
        if binding is not None:
            binding.used = True
    elif isinstance(expr, Unary):
        mark_reads(expr.operand, scopes)
    elif isinstance(expr, Binary):
        mark_reads(expr.left, scopes)
        mark_reads(expr.right, scopes)
    elif isinstance(expr, Call):
        for arg in expr.args:
            mark_reads(arg, scopes)
    elif isinstance(expr, Cond):
        mark_reads(expr.condition, scopes)
        mark_reads(expr.then, scopes)
        mark_reads(expr.otherwise, scopes)


def unused_bindings(program: Program) -> List[Tuple[Pos, str]]:
    tracker = UsageTracker()
    for function in program.functions():
        tracker.visit_function(function)
    tracker.visit_block(program.top_level(), [])
    return tracker.warnings()


def calls_in(expr: Expr, names: Set[str]):
    if isinstance(expr, Call):
        if expr.name not in BUILTINS:
            names.add(expr.name)
        for arg in expr.args:
            calls_in(arg, names)
    elif isinstance(expr, Unary):
        calls_in(expr.operand, names)
    elif isinstance(expr, Binary):
        calls_in(expr.left, names)
        calls_in(expr.right, names)
    elif isinstance(expr, Cond):
        calls_in(expr.condition, names)
        calls_in(expr.then, names)
        calls_in(expr.otherwise, names)


def calls_in_block(statements: list) -> Set[str]:
    names: Set[str] = set()
    for statement in all_statements(statements):
        for expr in statement_exprs(statement):
            calls_in(expr, names)
    return names


class CallGraph:
    def __init__(self, program: Program):
        self.functions = program.functions()
        self.callees: Dict[str, Set[str]] = {f.name: calls_in_block(f.body) for f in self.functions}
        self.top_level_calls = calls_in_block(program.top_level())

    def is_called_from_elsewhere(self, name: str) -> bool:
        if name in self.top_level_calls:
            return True
        return any(name in callees for caller, callees in self.callees.items() if caller != name)

    def reaches(self, start: str, target: str) -> bool:
        seen: Set[str] = set()
        pending = list(self.callees.get(start, ()))
        while pending:
            name = pending.pop()
            if name == target:
                return True
            if name not in seen:
                seen.add(name)
                pending.extend(self.callees.get(name, ()))
        return False

    def warnings(self) -> List[Tuple[Pos, str]]:
        warnings = []
        for function in self.functions:
            if not self.is_called_from_elsewhere(function.name):
                warnings.append((function.pos, f"unused function {function.name}"))
            if self.reaches(function.name, function.name):
                warnings.append((function.pos, f"recursive function {function.name}"))
        return warnings

    def pure_functions(self) -> List[str]:
        impure = {f.name for f in self.functions if prints_directly(f.body)}
        changed = True
        while changed:
            changed = False
            for name, callees in self.callees.items():
                if name not in impure and callees & impure:
                    impure.add(name)
                    changed = True
        return sorted(name for name in self.callees if name not in impure)


def prints_directly(statements: list) -> bool:
    return any(isinstance(statement, Print) for statement in all_statements(statements))


def unreachable_code(program: Program) -> List[Tuple[Pos, str]]:
    warnings = []
    blocks = all_blocks(program.top_level())
    for function in program.functions():
        blocks.extend(all_blocks(function.body))
    for block in blocks:
        for index, statement in enumerate(block[:-1]):
            if isinstance(statement, Return):
                warnings.append((block[index + 1].pos, "unreachable code"))
                break
    return warnings


def same_expr(a: Expr, b: Expr) -> bool:
    if type(a) is not type(b):
        return False
    if isinstance(a, Num):
        return a.value == b.value
    if isinstance(a, Var):
        return a.name == b.name
    if isinstance(a, Unary):
        return a.op == b.op and same_expr(a.operand, b.operand)
    if isinstance(a, Binary):
        return a.op == b.op and same_expr(a.left, b.left) and same_expr(a.right, b.right)
    if isinstance(a, Call):
        return (
            a.name == b.name
            and len(a.args) == len(b.args)
            and all(same_expr(x, y) for x, y in zip(a.args, b.args))
        )
    if isinstance(a, Cond):
        return (
            same_expr(a.condition, b.condition)
            and same_expr(a.then, b.then)
            and same_expr(a.otherwise, b.otherwise)
        )
    return False


def lint_expr(expr: Expr, warnings: list):
    if isinstance(expr, Binary):
        if expr.op in SAME_OPERAND_OPS and same_expr(expr.left, expr.right):
            warnings.append((expr.pos, "same operands"))
        lint_expr(expr.left, warnings)
        lint_expr(expr.right, warnings)
    elif isinstance(expr, Unary):
        lint_expr(expr.operand, warnings)
    elif isinstance(expr, Call):
        for arg in expr.args:
            lint_expr(arg, warnings)
    elif isinstance(expr, Cond):
        lint_expr(expr.condition, warnings)
        lint_expr(expr.then, warnings)
        lint_expr(expr.otherwise, warnings)


def lint_program(program: Program) -> List[Tuple[Pos, str]]:
    warnings: List[Tuple[Pos, str]] = []
    for expr in program_exprs(program):
        lint_expr(expr, warnings)
    return warnings


def truth(value: int) -> int:
    return 1 if value != 0 else 0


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
    if op in ("/", "%"):
        return divide(op, a, b)
    if op == "==":
        return truth(a == b)
    if op == "!=":
        return truth(a != b)
    if op == "<":
        return truth(a < b)
    if op == "<=":
        return truth(a <= b)
    if op == ">":
        return truth(a > b)
    if op == ">=":
        return truth(a >= b)
    if op == "&&":
        return truth(a != 0 and b != 0)
    return truth(a != 0 or b != 0)


def apply_unary(op: str, value: int) -> int:
    return -value if op == "-" else truth(value == 0)


def apply_builtin(name: str, args: List[int]) -> int:
    if name == "min":
        return min(args)
    if name == "max":
        return max(args)
    return abs(args[0])


def is_number(expr: Expr, value: Optional[int] = None) -> bool:
    return isinstance(expr, Num) and (value is None or expr.value == value)


def may_have_effects(expr: Expr) -> bool:
    if isinstance(expr, Call):
        return expr.name not in BUILTINS or any(may_have_effects(arg) for arg in expr.args)
    if isinstance(expr, Unary):
        return may_have_effects(expr.operand)
    if isinstance(expr, Binary):
        if expr.op in ("/", "%") and not (is_number(expr.right) and expr.right.value != 0):
            return True
        return may_have_effects(expr.left) or may_have_effects(expr.right)
    if isinstance(expr, Cond):
        return may_have_effects(expr.condition) or may_have_effects(expr.then) or may_have_effects(expr.otherwise)
    return False


def simplify(op: str, left: Expr, right: Expr, pos: Pos) -> Expr:
    if op == "+" and is_number(right, 0):
        return left
    if op == "+" and is_number(left, 0):
        return right
    if op == "-" and is_number(right, 0):
        return left
    if op == "*" and is_number(right, 1):
        return left
    if op == "*" and is_number(left, 1):
        return right
    if op == "*" and is_number(right, 0) and not may_have_effects(left):
        return Num(0)
    if op == "*" and is_number(left, 0) and not may_have_effects(right):
        return Num(0)
    if op == "/" and is_number(right, 1):
        return left
    if op == "%" and is_number(right, 1) and not may_have_effects(left):
        return Num(0)
    return Binary(op, left, right, pos)


def fold(expr: Expr, warnings: list) -> Expr:
    if isinstance(expr, Unary):
        operand = fold(expr.operand, warnings)
        if isinstance(operand, Num):
            return Num(apply_unary(expr.op, operand.value))
        return Unary(expr.op, operand)
    if isinstance(expr, Binary):
        left = fold(expr.left, warnings)
        right = fold(expr.right, warnings)
        divides_by_zero = expr.op in ("/", "%") and is_number(right, 0)
        if isinstance(left, Num) and isinstance(right, Num) and not divides_by_zero:
            return Num(apply_binary(expr.op, left.value, right.value))
        if expr.op == "&&" and is_number(left, 0):
            return Num(0)
        if expr.op == "||" and isinstance(left, Num) and left.value != 0:
            return Num(1)
        return simplify(expr.op, left, right, expr.pos)
    if isinstance(expr, Call):
        args = [fold(arg, warnings) for arg in expr.args]
        if expr.name in BUILTINS and all(isinstance(arg, Num) for arg in args):
            return Num(apply_builtin(expr.name, [arg.value for arg in args]))
        return Call(expr.name, args, expr.pos)
    if isinstance(expr, Cond):
        condition = fold(expr.condition, warnings)
        if isinstance(condition, Num):
            warnings.append((expr.pos, "constant condition"))
            return fold(expr.then if condition.value != 0 else expr.otherwise, warnings)
        return Cond(condition, fold(expr.then, warnings), fold(expr.otherwise, warnings), expr.pos)
    return expr


class Optimizer:
    def __init__(self):
        self.warnings: List[Tuple[Pos, str]] = []

    def fold_condition(self, condition: Expr, pos: Pos) -> Expr:
        folded = fold(condition, self.warnings)
        if isinstance(folded, Num):
            self.warnings.append((pos, "constant condition"))
        return folded

    def block(self, statements: list) -> list:
        return [self.statement(statement) for statement in statements]

    def statement(self, statement: Stmt) -> Stmt:
        if isinstance(statement, Let):
            return Let(statement.name, fold(statement.value, self.warnings), statement.pos, statement.name_pos)
        if isinstance(statement, Assign):
            return Assign(statement.name, fold(statement.value, self.warnings), statement.pos)
        if isinstance(statement, Print):
            return Print(fold(statement.value, self.warnings), statement.pos)
        if isinstance(statement, Return):
            return Return(fold(statement.value, self.warnings), statement.pos)
        if isinstance(statement, CallStmt):
            return CallStmt(fold(statement.call, self.warnings), statement.pos)
        if isinstance(statement, If):
            condition = self.fold_condition(statement.condition, statement.pos)
            else_body = None if statement.else_body is None else self.block(statement.else_body)
            return If(condition, self.block(statement.then_body), else_body, statement.pos)
        condition = self.fold_condition(statement.condition, statement.pos)
        return While(condition, self.block(statement.body), statement.pos)

    def program(self, program: Program) -> Program:
        items = []
        for item in program.items:
            if isinstance(item, FnDecl):
                items.append(FnDecl(item.name, item.params, self.block(item.body), item.pos))
            else:
                items.append(self.statement(item))
        return Program(items)


def zero_divisions(expr: Expr, warnings: list):
    if isinstance(expr, Unary):
        zero_divisions(expr.operand, warnings)
    elif isinstance(expr, Binary):
        if expr.op in ("/", "%") and is_number(expr.right, 0):
            warnings.append((expr.pos, "division by zero"))
        zero_divisions(expr.left, warnings)
        zero_divisions(expr.right, warnings)
    elif isinstance(expr, Call):
        for arg in expr.args:
            zero_divisions(arg, warnings)
    elif isinstance(expr, Cond):
        zero_divisions(expr.condition, warnings)
        zero_divisions(expr.then, warnings)
        zero_divisions(expr.otherwise, warnings)


def division_warnings(program: Program) -> List[Tuple[Pos, str]]:
    warnings: List[Tuple[Pos, str]] = []
    for expr in program_exprs(program):
        zero_divisions(expr, warnings)
    return warnings


def level(expr: Expr) -> int:
    if isinstance(expr, Binary):
        return PRECEDENCE[expr.op]
    if isinstance(expr, Unary):
        return UNARY_LEVEL
    if isinstance(expr, Cond):
        return CONDITIONAL_LEVEL
    return ATOM_LEVEL


def show_at(expr: Expr, minimum: int) -> str:
    text = show(expr)
    return f"({text})" if level(expr) < minimum else text


def show(expr: Expr) -> str:
    if isinstance(expr, Num):
        return str(expr.value)
    if isinstance(expr, Var):
        return expr.name
    if isinstance(expr, Unary):
        return expr.op + show_at(expr.operand, UNARY_LEVEL)
    if isinstance(expr, Binary):
        own = PRECEDENCE[expr.op]
        return f"{show_at(expr.left, own)} {expr.op} {show_at(expr.right, own + 1)}"
    if isinstance(expr, Call):
        return f"{expr.name}({', '.join(show(arg) for arg in expr.args)})"
    if isinstance(expr, Cond):
        return f"{show_at(expr.condition, LOWEST_BINARY_LEVEL)} ? {show(expr.then)} : {show(expr.otherwise)}"
    raise AssertionError(f"cannot show {expr!r}")


class Printer:
    def __init__(self):
        self.lines: List[str] = []

    def emit(self, depth: int, text: str):
        self.lines.append(INDENT * depth + text)

    def block(self, statements: list, depth: int):
        for statement in statements:
            self.statement(statement, depth)

    def statement(self, statement: Stmt, depth: int):
        if isinstance(statement, Let):
            self.emit(depth, f"let {statement.name} = {show(statement.value)};")
        elif isinstance(statement, Assign):
            self.emit(depth, f"{statement.name} = {show(statement.value)};")
        elif isinstance(statement, Print):
            self.emit(depth, f"print {show(statement.value)};")
        elif isinstance(statement, Return):
            self.emit(depth, f"return {show(statement.value)};")
        elif isinstance(statement, CallStmt):
            self.emit(depth, f"{show(statement.call)};")
        elif isinstance(statement, If):
            self.if_statement(statement, depth, "if")
            self.emit(depth, "}")
        elif isinstance(statement, While):
            self.emit(depth, f"while {show(statement.condition)} {{")
            self.block(statement.body, depth + 1)
            self.emit(depth, "}")

    def if_statement(self, statement: If, depth: int, opener: str):
        self.emit(depth, f"{opener} {show(statement.condition)} {{")
        self.block(statement.then_body, depth + 1)
        else_body = statement.else_body
        if else_body is None:
            return
        if len(else_body) == 1 and isinstance(else_body[0], If):
            self.if_statement(else_body[0], depth, "} else if")
            return
        self.emit(depth, "} else {")
        self.block(else_body, depth + 1)

    def function(self, function: FnDecl):
        params = ", ".join(param.name for param in function.params)
        self.emit(0, f"fn {function.name}({params}) {{")
        self.block(function.body, 1)
        self.emit(0, "}")

    def program(self, program: Program) -> List[str]:
        for item in program.items:
            if isinstance(item, FnDecl):
                self.function(item)
            else:
                self.statement(item, 0)
        return self.lines


class ReturnSignal(Exception):
    def __init__(self, value: int):
        super().__init__(value)
        self.value = value


class Machine:
    def __init__(self, program: Program):
        self.functions = {f.name: f for f in reversed(program.functions())}
        self.output: List[str] = []
        self.steps = 0
        self.depth = 0

    def step(self):
        self.steps += 1
        if self.steps > STEP_LIMIT:
            raise MiniError("step limit")

    def run(self, program: Program) -> List[str]:
        try:
            self.block(program.top_level(), [])
        except MiniError as error:
            self.output.append(f"error {error.message}")
        return self.output

    def block(self, statements: list, scopes: List[Dict[str, int]]):
        scopes.append({})
        try:
            for statement in statements:
                self.statement(statement, scopes)
        finally:
            scopes.pop()

    def statement(self, statement: Stmt, scopes: List[Dict[str, int]]):
        self.step()
        if isinstance(statement, Let):
            scopes[-1][statement.name] = self.evaluate(statement.value, scopes)
        elif isinstance(statement, Assign):
            value = self.evaluate(statement.value, scopes)
            for scope in reversed(scopes):
                if statement.name in scope:
                    scope[statement.name] = value
                    break
        elif isinstance(statement, Print):
            self.output.append(str(self.evaluate(statement.value, scopes)))
        elif isinstance(statement, Return):
            raise ReturnSignal(self.evaluate(statement.value, scopes))
        elif isinstance(statement, CallStmt):
            self.evaluate(statement.call, scopes)
        elif isinstance(statement, If):
            if self.evaluate(statement.condition, scopes) != 0:
                self.block(statement.then_body, scopes)
            elif statement.else_body is not None:
                self.block(statement.else_body, scopes)
        elif isinstance(statement, While):
            while self.evaluate(statement.condition, scopes) != 0:
                self.block(statement.body, scopes)
                self.step()

    def call(self, call: Call, scopes: List[Dict[str, int]]) -> int:
        args = [self.evaluate(arg, scopes) for arg in call.args]
        if call.name in BUILTINS:
            return apply_builtin(call.name, args)
        if self.depth >= CALL_DEPTH_LIMIT:
            raise MiniError(at(call.pos, "call depth"))
        function = self.functions[call.name]
        frame = [{param.name: value for param, value in zip(function.params, args)}]
        self.depth += 1
        try:
            self.block(function.body, frame)
        except ReturnSignal as signal:
            return signal.value
        finally:
            self.depth -= 1
        return 0

    def evaluate(self, expr: Expr, scopes: List[Dict[str, int]]) -> int:
        if isinstance(expr, Num):
            return expr.value
        if isinstance(expr, Var):
            return lookup_value(expr.name, scopes)
        if isinstance(expr, Unary):
            return apply_unary(expr.op, self.evaluate(expr.operand, scopes))
        if isinstance(expr, Binary):
            return self.binary(expr, scopes)
        if isinstance(expr, Call):
            return self.call(expr, scopes)
        if isinstance(expr, Cond):
            chosen = expr.then if self.evaluate(expr.condition, scopes) != 0 else expr.otherwise
            return self.evaluate(chosen, scopes)
        raise AssertionError(f"cannot evaluate {expr!r}")

    def binary(self, expr: Binary, scopes: List[Dict[str, int]]) -> int:
        left = self.evaluate(expr.left, scopes)
        if expr.op == "&&" and left == 0:
            return 0
        if expr.op == "||" and left != 0:
            return 1
        right = self.evaluate(expr.right, scopes)
        if expr.op in ("/", "%") and right == 0:
            raise MiniError(at(expr.pos, "division by zero"))
        return apply_binary(expr.op, left, right)


def lookup_value(name: str, scopes: List[Dict[str, int]]) -> int:
    for scope in reversed(scopes):
        if name in scope:
            return scope[name]
    raise AssertionError(f"unbound {name}")


def count_nodes(expr: Expr, counts: Dict[str, int]):
    counts["expressions"] += 1
    if isinstance(expr, Call):
        counts["calls"] += 1
        for arg in expr.args:
            count_nodes(arg, counts)
    elif isinstance(expr, Unary):
        count_nodes(expr.operand, counts)
    elif isinstance(expr, Binary):
        count_nodes(expr.left, counts)
        count_nodes(expr.right, counts)
    elif isinstance(expr, Cond):
        count_nodes(expr.condition, counts)
        count_nodes(expr.then, counts)
        count_nodes(expr.otherwise, counts)


def depth(expr: Expr) -> int:
    if isinstance(expr, Unary):
        return 1 + depth(expr.operand)
    if isinstance(expr, Binary):
        return 1 + max(depth(expr.left), depth(expr.right))
    if isinstance(expr, Call):
        return 1 + max((depth(arg) for arg in expr.args), default=0)
    if isinstance(expr, Cond):
        return 1 + max(depth(expr.condition), depth(expr.then), depth(expr.otherwise))
    return 1


def nesting(statements: list, level_now: int) -> int:
    deepest = level_now
    for statement in statements:
        for block in child_blocks(statement):
            deepest = max(deepest, nesting(block, level_now + 1))
    return deepest


def statistics(program: Program, graph: CallGraph) -> List[str]:
    counts = {"expressions": 0, "calls": 0}
    exprs = program_exprs(program)
    for expr in exprs:
        count_nodes(expr, counts)
    max_nesting = nesting(program.top_level(), 0)
    for function in program.functions():
        max_nesting = max(max_nesting, nesting(function.body, 1))
    pure = graph.pure_functions()
    return [
        f"functions {len(program.functions())}",
        f"statements {len(program_statements(program))}",
        f"expressions {counts['expressions']}",
        f"calls {counts['calls']}",
        f"max depth {max((depth(expr) for expr in exprs), default=0)}",
        f"max nesting {max_nesting}",
        f"pure {', '.join(pure) if pure else '-'}",
    ]


def run(source: str) -> Report:
    try:
        program = parse(source)
    except MiniError as error:
        return Report(errors=[error.message])
    errors = Checker(program).run()
    if errors:
        return Report(errors=errors)
    graph = CallGraph(program)
    optimizer = Optimizer()
    optimized = optimizer.program(program)
    warnings = (
        unused_bindings(program)
        + graph.warnings()
        + unreachable_code(program)
        + lint_program(program)
        + optimizer.warnings
        + division_warnings(optimized)
    )
    return Report(
        warnings=sorted_messages(warnings),
        optimized=Printer().program(optimized),
        output=Machine(program).run(program),
        stats=statistics(program, graph),
    )
