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


class StackOverflow(TinyError):
    def __init__(self, pos):
        super().__init__(pos=pos)


class StepLimit(TinyError):
    def __init__(self):
        super().__init__()


KEYWORDS = {"let", "if", "else", "while", "fn", "return", "print", "true", "false"}
TWO_CHAR = {"==", "!=", "<=", ">=", "&&", "||"}
ONE_CHAR = set("+-*/%<>!=(){},;")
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
                body = self.block(True)
                definitions.append((name, pos, params, body))
            else:
                statements.append(self.stmt(False))
        functions = {}
        for name, pos, params, body in definitions:
            if name in functions:
                raise DuplicateFunction(pos, name)
            functions[name] = (params, body)
        return functions, statements

    def block(self, in_function):
        self.expect_sym("{")
        statements = []
        while not self.is_sym("}"):
            if self.peek() is None:
                raise UnexpectedEnd()
            statements.append(self.stmt(in_function))
        self.at += 1
        return statements

    def stmt(self, in_function):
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
        if kind == "id" and self.is_sym("=", 1):
            self.at += 2
            expr = self.expr()
            self.expect_sym(";")
            return ("assign", value, pos, expr)
        if kind == "kw" and value == "print":
            self.at += 1
            expr = self.expr()
            self.expect_sym(";")
            return ("print", expr)
        if kind == "kw" and value == "if":
            return self.if_stmt(in_function)
        if kind == "kw" and value == "while":
            self.at += 1
            cond = self.expr()
            return ("while", pos, cond, self.block(in_function))
        if kind == "kw" and value == "return" and in_function:
            self.at += 1
            expr = self.expr()
            self.expect_sym(";")
            return ("return", expr)
        expr = self.expr()
        self.expect_sym(";")
        return ("expr", expr)

    def if_stmt(self, in_function):
        pos = self.peek()[2]
        self.at += 1
        cond = self.expr()
        then = self.block(in_function)
        otherwise = []
        if self.is_kw("else"):
            self.at += 1
            if self.is_kw("if"):
                otherwise = [self.if_stmt(in_function)]
            else:
                otherwise = self.block(in_function)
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
        return self.primary()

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
        self.fail()


class Return(Exception):
    def __init__(self, value):
        self.value = value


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
            _, name, pos, expr = statement
            value = self.eval(expr, scopes)
            for scope in reversed(scopes):
                if name in scope:
                    scope[name] = value
                    return
            raise UnknownVariable(pos, name)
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
                self.run_block(body, scopes)
        elif kind == "return":
            raise Return(self.eval(statement[1], scopes))
        else:
            self.eval(statement[1], scopes)

    def condition(self, cond, pos, scopes):
        value = self.eval(cond, scopes)
        if type(value) is not bool:
            raise TypeMismatch(pos)
        return value

    def eval(self, expr, scopes):
        kind = expr[0]
        if kind == "lit":
            return expr[1]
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
            return (left == right) == (op == "==")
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


def expect_int(value, pos):
    if type(value) is not int:
        raise TypeMismatch(pos)
    return value


def expect_bool(value, pos):
    if type(value) is not bool:
        raise TypeMismatch(pos)
    return value


def show(value):
    if type(value) is bool:
        return "true" if value else "false"
    return str(value)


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



MESSAGES = {
    UnexpectedChar: "unexpected character {ch} at {pos}",
    UnexpectedToken: "unexpected token at {pos}",
    UnexpectedEnd: "unexpected end",
    DuplicateFunction: "duplicate function {name} at {pos}",
    UnknownVariable: "unknown variable {name} at {pos}",
    UnknownFunction: "unknown function {name} at {pos}",
    WrongArity: "wrong arity at {pos}: expected {expected}, given {given}",
    TypeMismatch: "type mismatch at {pos}",
    DivisionByZero: "division by zero at {pos}",
    StackOverflow: "stack overflow at {pos}",
    StepLimit: "step limit",
}


def message(error):
    return MESSAGES[type(error)].format(**error.__dict__)


def main():
    import sys
    output, error = run(sys.stdin.read())
    for line in output:
        print(line)
    if error is not None:
        print(f"error: {message(error)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
