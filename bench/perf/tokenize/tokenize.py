import sys

LETTERS = "abcdefghijklmnopqrstuvwxyz"
OPERATORS = "+-*/=();"


class Rng:
    def __init__(self):
        self.state = 7

    def next(self, bound):
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state // 65536) % bound


def word_for(k):
    word = ""
    while True:
        word += LETTERS[k % 26]
        k //= 26
        if k == 0:
            return word


def generate(count):
    rng = Rng()
    pieces = []
    for _ in range(count):
        kind = rng.next(4)
        if kind < 2:
            pieces.append(word_for(rng.next(3000)))
        elif kind == 2:
            pieces.append(str(rng.next(100000)))
        else:
            pieces.append(OPERATORS[rng.next(8)])
        if kind == 2 or rng.next(3) == 0:
            pieces.append(" ")
    return "".join(pieces)


def scan(text):
    tokens, idents, number_sum = [], {}, 0
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        start = i
        if c.isspace():
            i += 1
            continue
        if c.isalpha():
            while i < n and text[i].isalpha():
                i += 1
            word = text[start:i]
            idents[word] = idents.get(word, 0) + 1
        elif c.isdigit():
            while i < n and text[i].isdigit():
                i += 1
            number_sum = (number_sum + int(text[start:i])) % 1000000007
        else:
            i += 1
        tokens.append(text[start:i])
    return tokens, idents, number_sum


def main():
    n = int(sys.stdin.readline())
    tokens, idents, number_sum = scan(generate(n))
    weighted = 0
    for key, value in idents.items():
        weighted = (weighted + value * len(key)) % 1000000007
    longest = max((len(t) for t in tokens), default=0)
    print("%d %d %d %d %d" % (len(tokens), len(idents), number_sum, weighted, longest))


main()
