class TinyError(Exception):
    def __init__(self, **fields):
        super().__init__(fields)
        self.__dict__.update(fields)

    def __eq__(self, other):
        return type(self) is type(other) and self.__dict__ == other.__dict__

    def __repr__(self):
        return f"{type(self).__name__}({self.__dict__})"


class UnexpectedChar(TinyError):
    def __init__(self, pos, ch):
        super().__init__(pos=pos, ch=ch)


class UnexpectedToken(TinyError):
    def __init__(self, pos):
        super().__init__(pos=pos)


class UnexpectedEnd(TinyError):
    def __init__(self):
        super().__init__()


class DuplicateFunction(TinyError):
    def __init__(self, pos, name):
        super().__init__(pos=pos, name=name)


class UnknownVariable(TinyError):
    def __init__(self, pos, name):
        super().__init__(pos=pos, name=name)


class UnknownFunction(TinyError):
    def __init__(self, pos, name):
        super().__init__(pos=pos, name=name)


class WrongArity(TinyError):
    def __init__(self, pos, expected, given):
        super().__init__(pos=pos, expected=expected, given=given)


class TypeMismatch(TinyError):
    def __init__(self, pos):
        super().__init__(pos=pos)


class DivisionByZero(TinyError):
    def __init__(self, pos):
        super().__init__(pos=pos)


class IndexOutOfRange(TinyError):
    def __init__(self, pos, index, length):
        super().__init__(pos=pos, index=index, length=length)


class StackOverflow(TinyError):
    def __init__(self, pos):
        super().__init__(pos=pos)


class StepLimit(TinyError):
    def __init__(self):
        super().__init__()


KEYWORDS = {"let", "if", "else", "while", "fn", "return", "print", "true", "false", "break", "continue"}
TWO_CHAR = {"==", "!=", "<=", ">=", "&&", "||"}
ONE_CHAR = set("+-*/%<>!=(){}[],;")
BUILTINS = {"len": 1, "push": 2}
MAX_DEPTH = 50
MAX_STEPS = 10_000


def is_name_start(ch):
    return ch == "_" or ("a" <= ch <= "z") or ("A" <= ch <= "Z")


def tokenize(source):
    tokens = []
    i = 0
    while i < len(source):
        ch = source[i]
        if ch in " \t\n":
            i += 1
        elif ch == "#":
            while i < len(source) and source[i] != "\n":
                i += 1
        elif ch.isdigit() and ch.isascii():
            start = i
            while i < len(source) and source[i] in "0123456789":
                i += 1
            tokens.append(("num", int(source[start:i]), start))
        elif is_name_start(ch):
            start = i
            while i < len(source) and (is_name_start(source[i]) or source[i] in "0123456789"):
                i += 1
            word = source[start:i]
            tokens.append(("kw" if word in KEYWORDS else "id", word, start))
        elif source[i:i + 2] in TWO_CHAR:
            tokens.append(("sym", source[i:i + 2], i))
            i += 2
        elif ch in ONE_CHAR:
            tokens.append(("sym", ch, i))
            i += 1
        else:
            raise UnexpectedChar(i, ch)
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.at = 0

    def peek(self, offset=0):
        index = self.at + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def fail(self):
        token = self.peek()
        if token is None:
            raise UnexpectedEnd()
        raise UnexpectedToken(token[2])

    def is_sym(self, symbol, offset=0):
        token = self.peek(offset)
        return token is not None and token[0] == "sym" and token[1] == symbol

    def is_kw(self, word):
        token = self.peek()
        return token is not None and token[0] == "kw" and token[1] == word

    def expect_sym(self, symbol):
        if not self.is_sym(symbol):
            self.fail()
        self.at += 1

    def ident(self):
        token = self.peek()
        if token is None or token[0] != "id":
            self.fail()
        self.at += 1
        return token[1], token[2]

    def program(self):
        definitions = []
        statements = []
        while self.peek() is not None:
            if self.is_kw("fn"):
                self.at += 1
                name, pos = self.ident()
                self.expect_sym("(")
                params = []
                if not self.is_sym(")"):
                    params.append(self.ident()[0])
                    while self.is_sym(","):
                        self.at += 1
                        params.append(self.ident()[0])
                self.expect_sym(")")
                body = self.block(True, False)
                definitions.append((name, pos, params, body))
            else:
                statements.append(self.stmt(False, False))
        functions = {}
        for name, pos, params, body in definitions:
            if name in functions or name in BUILTINS:
                raise DuplicateFunction(pos, name)
            functions[name] = (params, body)
        return functions, statements

    def block(self, in_function, in_loop):
        self.expect_sym("{")
        statements = []
        while not self.is_sym("}"):
            if self.peek() is None:
                raise UnexpectedEnd()
            statements.append(self.stmt(in_function, in_loop))
        self.at += 1
        return statements

    def stmt(self, in_function, in_loop):
        token = self.peek()
        if token is None:
            raise UnexpectedEnd()
        kind, value, pos = token
        if kind == "kw" and value == "let":
            self.at += 1
            name, _ = self.ident()
            self.expect_sym("=")
            expr = self.expr()
            self.expect_sym(";")
            return ("let", name, expr)
        if kind == "id":
            start = self.at
            self.at += 1
            indices = []
            while self.is_sym("["):
                bracket = self.peek()[2]
                self.at += 1
                indices.append((bracket, self.expr()))
                self.expect_sym("]")
            if self.is_sym("="):
                self.at += 1
                expr = self.expr()
                self.expect_sym(";")
                return ("assign", value, pos, indices, expr)
            self.at = start
        if kind == "kw" and value == "print":
            self.at += 1
            expr = self.expr()
            self.expect_sym(";")
            return ("print", expr)
        if kind == "kw" and value == "if":
            return self.if_stmt(in_function, in_loop)
        if kind == "kw" and value == "while":
            self.at += 1
            cond = self.expr()
            return ("while", pos, cond, self.block(in_function, True))
        if kind == "kw" and value in ("break", "continue") and in_loop:
            self.at += 1
            self.expect_sym(";")
            return (value,)
        if kind == "kw" and value == "return" and in_function:
            self.at += 1
            expr = self.expr()
            self.expect_sym(";")
            return ("return", expr)
        expr = self.expr()
        self.expect_sym(";")
        return ("expr", expr)

    def if_stmt(self, in_function, in_loop):
        pos = self.peek()[2]
        self.at += 1
        cond = self.expr()
        then = self.block(in_function, in_loop)
        otherwise = []
        if self.is_kw("else"):
            self.at += 1
            if self.is_kw("if"):
                otherwise = [self.if_stmt(in_function, in_loop)]
            else:
                otherwise = self.block(in_function, in_loop)
        return ("if", pos, cond, then, otherwise)

    def binary_level(self, operators, operand, chain=True):
        left = operand()
        while self.peek() is not None and self.peek()[0] == "sym" and self.peek()[1] in operators:
            op, pos = self.peek()[1], self.peek()[2]
            self.at += 1
            left = ("bin", op, pos, left, operand())
            if not chain:
                break
        return left

    def expr(self):
        return self.binary_level({"||"}, self.conj)

    def conj(self):
        return self.binary_level({"&&"}, self.compare)

    def compare(self):
        return self.binary_level({"==", "!=", "<", "<=", ">", ">="}, self.sum, chain=False)

    def sum(self):
        return self.binary_level({"+", "-"}, self.product)

    def product(self):
        return self.binary_level({"*", "/", "%"}, self.unary)

    def unary(self):
        if self.is_sym("-") or self.is_sym("!"):
            op, pos = self.peek()[1], self.peek()[2]
            self.at += 1
            return ("un", op, pos, self.unary())
        node = self.primary()
        while self.is_sym("["):
            bracket = self.peek()[2]
            self.at += 1
            index = self.expr()
            self.expect_sym("]")
            node = ("index", bracket, node, index)
        return node

    def primary(self):
        token = self.peek()
        if token is None:
            raise UnexpectedEnd()
        kind, value, pos = token
        if kind == "num":
            self.at += 1
            return ("lit", value)
        if kind == "kw" and value in ("true", "false"):
            self.at += 1
            return ("lit", value == "true")
        if kind == "id":
            self.at += 1
            if not self.is_sym("("):
                return ("var", value, pos)
            self.at += 1
            args = []
            if not self.is_sym(")"):
                args.append(self.expr())
                while self.is_sym(","):
                    self.at += 1
                    args.append(self.expr())
            self.expect_sym(")")
            return ("call", value, pos, args)
        if kind == "sym" and value == "(":
            self.at += 1
            inner = self.expr()
            self.expect_sym(")")
            return inner
        if kind == "sym" and value == "[":
            self.at += 1
            items = []
            if not self.is_sym("]"):
                items.append(self.expr())
                while self.is_sym(","):
                    self.at += 1
                    items.append(self.expr())
            self.expect_sym("]")
            return ("array", items)
        self.fail()


class Return(Exception):
    def __init__(self, value):
        self.value = value


class Break(Exception):
    pass


class Continue(Exception):
    pass


class Machine:
    def __init__(self, functions):
        self.functions = functions
        self.output = []
        self.steps = 0
        self.depth = 0

    def run_block(self, statements, scopes):
        scopes.append({})
        try:
            for statement in statements:
                self.run_stmt(statement, scopes)
        finally:
            scopes.pop()

    def run_stmt(self, statement, scopes):
        if self.steps >= MAX_STEPS:
            raise StepLimit()
        self.steps += 1
        kind = statement[0]
        if kind == "let":
            scopes[-1][statement[1]] = self.eval(statement[2], scopes)
        elif kind == "assign":
            _, name, pos, indices, expr = statement
            value = self.eval(expr, scopes)
            scope = next((scope for scope in reversed(scopes) if name in scope), None)
            if scope is None:
                raise UnknownVariable(pos, name)
            if not indices:
                scope[name] = value
                return
            container = scope[name]
            for bracket, index_expr in indices[:-1]:
                container = self.element(container, index_expr, bracket, scopes)
            bracket, index_expr = indices[-1]
            array, index = self.locate(container, index_expr, bracket, scopes)
            array[index] = value
        elif kind == "print":
            self.output.append(show(self.eval(statement[1], scopes)))
        elif kind == "if":
            _, pos, cond, then, otherwise = statement
            if self.condition(cond, pos, scopes):
                self.run_block(then, scopes)
            else:
                self.run_block(otherwise, scopes)
        elif kind == "while":
            _, pos, cond, body = statement
            while self.condition(cond, pos, scopes):
                try:
                    self.run_block(body, scopes)
                except Break:
                    break
                except Continue:
                    pass
        elif kind == "return":
            raise Return(self.eval(statement[1], scopes))
        elif kind == "break":
            raise Break()
        elif kind == "continue":
            raise Continue()
        else:
            self.eval(statement[1], scopes)

    def condition(self, cond, pos, scopes):
        value = self.eval(cond, scopes)
        if type(value) is not bool:
            raise TypeMismatch(pos)
        return value

    def locate(self, container, index_expr, bracket, scopes):
        index = self.eval(index_expr, scopes)
        if type(container) is not list or type(index) is not int:
            raise TypeMismatch(bracket)
        if index < 0 or index >= len(container):
            raise IndexOutOfRange(bracket, index, len(container))
        return container, index

    def element(self, container, index_expr, bracket, scopes):
        array, index = self.locate(container, index_expr, bracket, scopes)
        return array[index]

    def eval(self, expr, scopes):
        kind = expr[0]
        if kind == "lit":
            return expr[1]
        if kind == "array":
            return [self.eval(item, scopes) for item in expr[1]]
        if kind == "index":
            _, bracket, base, index_expr = expr
            return self.element(self.eval(base, scopes), index_expr, bracket, scopes)
        if kind == "var":
            _, name, pos = expr
            for scope in reversed(scopes):
                if name in scope:
                    return scope[name]
            raise UnknownVariable(pos, name)
        if kind == "un":
            _, op, pos, inner = expr
            value = self.eval(inner, scopes)
            if op == "-":
                return -expect_int(value, pos)
            return not expect_bool(value, pos)
        if kind == "bin":
            return self.binary(expr, scopes)
        return self.call(expr, scopes)

    def binary(self, expr, scopes):
        _, op, pos, left_expr, right_expr = expr
        left = self.eval(left_expr, scopes)
        if op in ("&&", "||"):
            if type(left) is bool and left == (op == "||"):
                return left
            right = self.eval(right_expr, scopes)
            expect_bool(left, pos)
            return expect_bool(right, pos)
        right = self.eval(right_expr, scopes)
        if op in ("==", "!="):
            if type(left) is not type(right):
                raise TypeMismatch(pos)
            same = left is right if type(left) is list else left == right
            return same == (op == "==")
        a = expect_int(left, pos)
        b = expect_int(right, pos)
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if op in ("/", "%"):
            if b == 0:
                raise DivisionByZero(pos)
            quotient = abs(a) // abs(b) * (1 if (a >= 0) == (b >= 0) else -1)
            return quotient if op == "/" else a - b * quotient
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]

    def call(self, expr, scopes):
        _, name, pos, arg_exprs = expr
        if name in BUILTINS:
            return self.builtin(name, pos, arg_exprs, scopes)
        if name not in self.functions:
            raise UnknownFunction(pos, name)
        params, body = self.functions[name]
        if len(params) != len(arg_exprs):
            raise WrongArity(pos, len(params), len(arg_exprs))
        args = [self.eval(arg, scopes) for arg in arg_exprs]
        if self.depth >= MAX_DEPTH:
            raise StackOverflow(pos)
        self.depth += 1
        try:
            self.run_block(body, [dict(zip(params, args))])
        except Return as done:
            return done.value
        finally:
            self.depth -= 1
        return 0

    def builtin(self, name, pos, arg_exprs, scopes):
        if len(arg_exprs) != BUILTINS[name]:
            raise WrongArity(pos, BUILTINS[name], len(arg_exprs))
        args = [self.eval(arg, scopes) for arg in arg_exprs]
        if type(args[0]) is not list:
            raise TypeMismatch(pos)
        if name == "push":
            args[0].append(args[1])
        return len(args[0])


def expect_int(value, pos):
    if type(value) is not int:
        raise TypeMismatch(pos)
    return value


def expect_bool(value, pos):
    if type(value) is not bool:
        raise TypeMismatch(pos)
    return value


def show(value, enclosing=()):
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int:
        return str(value)
    if any(value is outer for outer in enclosing):
        return "[...]"
    inner = enclosing + (value,)
    return "[" + ", ".join(show(item, inner) for item in value) + "]"


def run(source):
    try:
        functions, statements = Parser(tokenize(source)).program()
    except TinyError as err:
        return [], err
    machine = Machine(functions)
    scopes = [{}]
    try:
        for statement in statements:
            machine.run_stmt(statement, scopes)
    except TinyError as err:
        return machine.output, err
    return machine.output, None

