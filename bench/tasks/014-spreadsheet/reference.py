import re

CELL_NAME = re.compile(r"[A-Z][1-9][0-9]?")
NUMBER_CONTENT = re.compile(r"-?[0-9]+")
COMPARISONS = ("=", "<>", "<", ">", "<=", ">=")
AGGREGATES = ("SUM", "MIN", "MAX", "COUNT")


class ParseFailure(Exception):
    pass


class Err:
    def __init__(self, code):
        self.code = code


def tokenize(text):
    tokens = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == " ":
            i += 1
        elif ch.isascii() and ch.isdigit():
            j = i
            while j < len(text) and text[j].isascii() and text[j].isdigit():
                j += 1
            tokens.append(("num", int(text[i:j])))
            i = j
        elif ch.isascii() and ch.isalpha():
            j = i
            while j < len(text) and text[j].isascii() and text[j].isalpha():
                j += 1
            while j < len(text) and text[j].isascii() and text[j].isdigit():
                j += 1
            tokens.append(("word", text[i:j]))
            i = j
        elif text[i:i + 2] in ("<=", ">=", "<>"):
            tokens.append(("sym", text[i:i + 2]))
            i += 2
        elif ch in "+-*/(),:=<>":
            tokens.append(("sym", ch))
            i += 1
        else:
            raise ParseFailure()
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self, offset=0):
        at = self.pos + offset
        return self.tokens[at] if at < len(self.tokens) else None

    def is_sym(self, sym, offset=0):
        return self.peek(offset) == ("sym", sym)

    def take(self):
        token = self.peek()
        if token is None:
            raise ParseFailure()
        self.pos += 1
        return token

    def expect(self, sym):
        if self.take() != ("sym", sym):
            raise ParseFailure()

    def formula(self):
        expr = self.compare()
        if self.peek() is not None:
            raise ParseFailure()
        return expr

    def compare(self):
        left = self.sum()
        token = self.peek()
        if token is not None and token[0] == "sym" and token[1] in COMPARISONS:
            self.pos += 1
            return ("bin", token[1], left, self.sum())
        return left

    def sum(self):
        left = self.product()
        while self.is_sym("+") or self.is_sym("-"):
            op = self.take()[1]
            left = ("bin", op, left, self.product())
        return left

    def product(self):
        left = self.unary()
        while self.is_sym("*") or self.is_sym("/"):
            op = self.take()[1]
            left = ("bin", op, left, self.unary())
        return left

    def unary(self):
        if self.is_sym("-"):
            self.pos += 1
            return ("neg", self.unary())
        return self.primary()

    def primary(self):
        kind, value = self.take()
        if kind == "num":
            return ("num", value)
        if kind == "word":
            if self.is_sym("("):
                return self.call(value)
            return ("ref", value)
        if value == "(":
            expr = self.compare()
            self.expect(")")
            return expr
        raise ParseFailure()

    def call(self, name):
        self.expect("(")
        args = []
        if self.is_sym(")"):
            self.pos += 1
        else:
            args.append(self.arg())
            while self.is_sym(","):
                self.pos += 1
                args.append(self.arg())
            self.expect(")")
        ranges = [a for a in args if a[0] == "range"]
        if name == "IF" and (len(args) != 3 or ranges):
            raise ParseFailure()
        if name in AGGREGATES and not args:
            raise ParseFailure()
        return ("call", name, args)

    def arg(self):
        token = self.peek()
        if token is not None and token[0] == "word" and self.is_sym(":", 1):
            self.pos += 2
            end = self.take()
            if end[0] != "word" or self.is_sym("("):
                raise ParseFailure()
            return ("range", token[1], end[1])
        return self.compare()


def parse(text):
    try:
        return Parser(tokenize(text)).formula()
    except ParseFailure:
        return None


def split_cell(name):
    return name[0], int(name[1:])


class Sheet:
    def __init__(self, cells):
        self.cells = cells
        self.memo = {}
        self.active = set()

    def value_of(self, name):
        if name in self.memo:
            return self.memo[name]
        if name in self.active:
            return Err("#CYCLE!")
        self.active.add(name)
        value = self.compute(self.cells.get(name, ""))
        self.active.discard(name)
        self.memo[name] = value
        return value

    def compute(self, content):
        if content == "":
            return None
        if NUMBER_CONTENT.fullmatch(content):
            return int(content)
        if content.startswith("="):
            expr = parse(content[1:])
            if expr is None:
                return Err("#PARSE!")
            return self.eval(expr)
        return content

    def ref(self, name):
        if not CELL_NAME.fullmatch(name):
            return Err("#REF!")
        value = self.value_of(name)
        return 0 if value is None else value

    def eval(self, expr):
        kind = expr[0]
        if kind == "num":
            return expr[1]
        if kind == "ref":
            return self.ref(expr[1])
        if kind == "neg":
            value = self.eval(expr[1])
            if isinstance(value, Err):
                return value
            if not isinstance(value, int):
                return Err("#VALUE!")
            return -value
        if kind == "bin":
            return self.binary(expr[1], expr[2], expr[3])
        return self.call(expr[1], expr[2])

    def binary(self, op, left_expr, right_expr):
        left = self.eval(left_expr)
        if isinstance(left, Err):
            return left
        right = self.eval(right_expr)
        if isinstance(right, Err):
            return right
        if not isinstance(left, int) or not isinstance(right, int):
            return Err("#VALUE!")
        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op == "/":
            if right == 0:
                return Err("#DIV/0!")
            quotient = abs(left) // abs(right)
            return quotient if (left < 0) == (right < 0) else -quotient
        results = {
            "=": left == right,
            "<>": left != right,
            "<": left < right,
            ">": left > right,
            "<=": left <= right,
            ">=": left >= right,
        }
        return 1 if results[op] else 0

    def call(self, name, args):
        if name == "IF":
            cond = self.eval(args[0])
            if isinstance(cond, Err):
                return cond
            if not isinstance(cond, int):
                return Err("#VALUE!")
            return self.eval(args[1] if cond != 0 else args[2])
        if name not in AGGREGATES:
            return Err("#NAME?")
        numbers = []
        for arg in args:
            failure = self.collect(arg, numbers)
            if failure is not None:
                return failure
        if name == "SUM":
            return sum(numbers)
        if name == "COUNT":
            return len(numbers)
        if not numbers:
            return 0
        return min(numbers) if name == "MIN" else max(numbers)

    def collect(self, arg, numbers):
        if arg[0] == "range":
            return self.collect_range(arg[1], arg[2], numbers)
        value = self.eval(arg)
        if isinstance(value, Err):
            return value
        if not isinstance(value, int):
            return Err("#VALUE!")
        numbers.append(value)
        return None

    def collect_range(self, first, second, numbers):
        if not CELL_NAME.fullmatch(first) or not CELL_NAME.fullmatch(second):
            return Err("#REF!")
        (col_a, row_a), (col_b, row_b) = split_cell(first), split_cell(second)
        for row in range(min(row_a, row_b), max(row_a, row_b) + 1):
            for col in range(ord(min(col_a, col_b)), ord(max(col_a, col_b)) + 1):
                value = self.value_of(chr(col) + str(row))
                if isinstance(value, Err):
                    return value
                if isinstance(value, int):
                    numbers.append(value)
        return None


def display(value):
    if value is None:
        return ""
    if isinstance(value, Err):
        return value.code
    return str(value)


def evaluate(cells):
    sheet = Sheet(cells)
    for name in sorted(cells, key=split_cell):
        sheet.value_of(name)
    return {name: display(sheet.memo[name]) for name in cells}
