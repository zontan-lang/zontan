import sys

sys.setrecursionlimit(10000)

MODULUS = 1000000007
LETTERS = "abcdefghijklmnopqrstuvwxyz"


class Rng:
    def __init__(self, state):
        self.state = state

    def next(self, bound):
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state // 65536) % bound


def word(k):
    text = ""
    while True:
        text += LETTERS[k % 26]
        k //= 26
        if k == 0:
            return text


def gen_value(depth, rng):
    kind = rng.next(4 if depth == 0 else 6)
    if kind == 0:
        return ("num", rng.next(200000) - 100000)
    if kind == 1:
        return ("text", word(rng.next(5000)))
    if kind == 2:
        return ("flag", rng.next(2) == 0)
    if kind == 3:
        return ("null",)
    count = rng.next(4)
    if kind == 4:
        return ("arr", [gen_value(depth - 1, rng) for _ in range(count)])
    fields = {}
    for _ in range(count):
        key = word(rng.next(40))
        fields[key] = gen_value(depth - 1, rng)
    return ("obj", fields)


def gen_record(id, rng):
    fields = {"id": ("num", id), "name": ("text", word(rng.next(100000)))}
    tag_count = rng.next(4)
    fields["tags"] = ("arr", [("text", word(rng.next(30))) for _ in range(tag_count)])
    fields["score"] = ("num", rng.next(1000) - 400)
    fields["active"] = ("flag", rng.next(3) != 0)
    fields["meta"] = gen_value(3, rng)
    return ("obj", fields)


def render(v):
    tag = v[0]
    if tag == "null":
        return "null"
    if tag == "flag":
        return "true" if v[1] else "false"
    if tag == "num":
        return str(v[1])
    if tag == "text":
        return '"' + v[1] + '"'
    if tag == "arr":
        return "[" + ",".join(render(x) for x in v[1]) + "]"
    return "{" + ",".join('"' + k + '":' + render(x) for k, x in sorted(v[1].items())) + "}"


class Parser:
    def __init__(self, text):
        self.text = text
        self.pos = 0

    def peek(self):
        return self.text[self.pos] if self.pos < len(self.text) else ""

    def skip_space(self):
        while self.pos < len(self.text) and self.text[self.pos].isspace():
            self.pos += 1

    def expect(self, c):
        self.skip_space()
        if self.peek() != c:
            raise ValueError("expected %s at %d" % (c, self.pos))
        self.pos += 1

    def expect_word(self, w):
        if not self.text.startswith(w, self.pos):
            raise ValueError("expected %s at %d" % (w, self.pos))
        self.pos += len(w)

    def parse_string(self):
        self.expect('"')
        end = self.text.index('"', self.pos)
        s = self.text[self.pos:end]
        self.pos = end
        self.expect('"')
        return s

    def parse_number(self):
        start = self.pos
        if self.peek() == "-":
            self.pos += 1
        while self.pos < len(self.text) and self.text[self.pos].isdigit():
            self.pos += 1
        return ("num", int(self.text[start:self.pos]))

    def parse_array(self):
        self.expect("[")
        items = []
        self.skip_space()
        if self.peek() == "]":
            self.pos += 1
            return ("arr", items)
        while True:
            items.append(self.parse_value())
            self.skip_space()
            if self.peek() == "]":
                self.pos += 1
                return ("arr", items)
            self.expect(",")

    def parse_object(self):
        self.expect("{")
        fields = {}
        self.skip_space()
        if self.peek() == "}":
            self.pos += 1
            return ("obj", fields)
        while True:
            self.skip_space()
            key = self.parse_string()
            self.expect(":")
            fields[key] = self.parse_value()
            self.skip_space()
            if self.peek() == "}":
                self.pos += 1
                return ("obj", fields)
            self.expect(",")

    def parse_value(self):
        self.skip_space()
        c = self.peek()
        if c == "{":
            return self.parse_object()
        if c == "[":
            return self.parse_array()
        if c == '"':
            return ("text", self.parse_string())
        if c == "t":
            self.expect_word("true")
            return ("flag", True)
        if c == "f":
            self.expect_word("false")
            return ("flag", False)
        if c == "n":
            self.expect_word("null")
            return ("null",)
        if c == "-" or c.isdigit():
            return self.parse_number()
        raise ValueError("unexpected %s at %d" % (c, self.pos))


def tally(v, stats):
    stats[0] += 1
    tag = v[0]
    if tag == "num":
        stats[1] = (stats[1] + v[1] + 100000) % MODULUS
    elif tag == "arr":
        for x in v[1]:
            tally(x, stats)
    elif tag == "obj":
        for k, x in v[1].items():
            stats[2] += len(k)
            tally(x, stats)


def group_key(fields):
    score = fields.get("score")
    active = fields.get("active")
    if score is None or score[0] != "num" or active is None or active[0] != "flag":
        return None
    if score[1] <= 0 or not active[1]:
        return None
    tags = fields.get("tags")
    if tags is not None and tags[0] == "arr" and tags[1] and tags[1][0][0] == "text":
        return tags[1][0][1]
    return "none"


def main():
    n = int(sys.stdin.readline())
    rng = Rng(11)
    records = ("arr", [gen_record(id, rng) for id in range(n)])
    text = render(records)
    doc = Parser(text).parse_value()
    again = render(doc)
    stats = [0, 0, 0]
    tally(doc, stats)
    groups = {}
    for item in doc[1]:
        if item[0] == "obj":
            key = group_key(item[1])
            if key is not None:
                groups[key] = groups.get(key, 0) + 1
    best_tag, best_count = "", 0
    for k in sorted(groups):
        if groups[k] > best_count:
            best_tag, best_count = k, groups[k]
    print(len(text.encode()), "true" if again == text else "false", stats[0], stats[1], stats[2],
          len(groups), best_tag, best_count)


main()
