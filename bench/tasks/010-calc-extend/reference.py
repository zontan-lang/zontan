SYMBOLS = set("+-*/%<>()=")
KEYWORDS = {"let", "in", "if", "then", "else"}
WORD_START = set("abcdefghijklmnopqrstuvwxyz_")
DIGITS = set("0123456789")


class CalcError(Exception):
    pass


class UnexpectedChar(CalcError):
    def __init__(self, pos: int, ch: str):
        super().__init__(pos, ch)
        self.pos = pos
        self.ch = ch


class UnexpectedToken(CalcError):
    def __init__(self, pos: int):
        super().__init__(pos)
        self.pos = pos


class UnexpectedEnd(CalcError):
    pass


class UnknownVariable(CalcError):
    def __init__(self, name: str):
        super().__init__(name)
        self.name = name


class DivisionByZero(CalcError):
    pass


def tokenize(text):
    tokens = []
    i = 0
    while i < len(text):
        start = i
        ch = text[i]
        if ch == " ":
            i += 1
        elif ch in DIGITS:
            while i < len(text) and text[i] in DIGITS:
                i += 1
            tokens.append(("number", int(text[start:i]), start))
        elif ch in WORD_START:
            while i < len(text) and (text[i] in WORD_START or text[i] in DIGITS):
                i += 1
            tokens.append(("word", text[start:i], start))
        elif ch in SYMBOLS:
            tokens.append(("symbol", ch, start))
            i += 1
        else:
            raise UnexpectedChar(start, ch)
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.at = 0

    def unexpected(self):
        if self.at < len(self.tokens):
            return UnexpectedToken(self.tokens[self.at][2])
        return UnexpectedEnd()

    def peek(self, kind):
        if self.at < len(self.tokens) and self.tokens[self.at][0] == kind:
            return self.tokens[self.at][1]
        return None

    def expect_symbol(self, symbol):
        if self.peek("symbol") != symbol:
            raise self.unexpected()
        self.at += 1

    def expect_word(self, word):
        if self.peek("word") != word:
            raise self.unexpected()
        self.at += 1

    def expr(self):
        if self.peek("word") == "if":
            self.at += 1
            cond = self.expr()
            self.expect_word("then")
            then = self.expr()
            self.expect_word("else")
            return ("if", cond, then, self.expr())
        if self.peek("word") != "let":
            return self.compare()
        self.at += 1
        name = self.peek("word")
        if name is None or name in KEYWORDS:
            raise self.unexpected()
        self.at += 1
        self.expect_symbol("=")
        value = self.expr()
        if self.peek("word") != "in":
            raise self.unexpected()
        self.at += 1
        return ("let", name, value, self.expr())

    def compare(self):
        left = self.sum()
        op = self.peek("symbol")
        if op not in ("<", ">"):
            return left
        self.at += 1
        return ("binary", op, left, self.sum())

    def sum(self):
        left = self.product()
        while self.peek("symbol") in ("+", "-"):
            op = self.peek("symbol")
            self.at += 1
            left = ("binary", op, left, self.product())
        return left

    def product(self):
        left = self.factor()
        while self.peek("symbol") in ("*", "/", "%"):
            op = self.peek("symbol")
            self.at += 1
            left = ("binary", op, left, self.factor())
        return left

    def factor(self):
        if self.at >= len(self.tokens):
            raise UnexpectedEnd()
        kind, value, pos = self.tokens[self.at]
        self.at += 1
        if kind == "number":
            return ("literal", value)
        if kind == "word" and value not in KEYWORDS:
            return ("variable", value)
        if kind == "symbol" and value == "-":
            return ("negate", self.factor())
        if kind == "symbol" and value == "(":
            inner = self.expr()
            self.expect_symbol(")")
            return inner
        raise UnexpectedToken(pos)


def truncating_divide(a, b):
    quotient = abs(a) // abs(b)
    return quotient if (a < 0) == (b < 0) else -quotient


def eval_expr(expr, env):
    kind = expr[0]
    if kind == "literal":
        return expr[1]
    if kind == "variable":
        if expr[1] not in env:
            raise UnknownVariable(expr[1])
        return env[expr[1]]
    if kind == "negate":
        return -eval_expr(expr[1], env)
    if kind == "let":
        _, name, value, body = expr
        return eval_expr(body, {**env, name: eval_expr(value, env)})
    if kind == "if":
        _, cond, then, otherwise = expr
        return eval_expr(then if eval_expr(cond, env) != 0 else otherwise, env)
    _, op, left, right = expr
    a = eval_expr(left, env)
    b = eval_expr(right, env)
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op == "<":
        return int(a < b)
    if op == ">":
        return int(a > b)
    if b == 0:
        raise DivisionByZero()
    quotient = truncating_divide(a, b)
    return a - quotient * b if op == "%" else quotient


def evaluate(text: str, variables: dict) -> int:
    parser = Parser(tokenize(text))
    expr = parser.expr()
    if parser.at < len(parser.tokens):
        raise parser.unexpected()
    return eval_expr(expr, dict(variables))
