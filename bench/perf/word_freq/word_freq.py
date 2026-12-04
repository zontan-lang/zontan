import sys

LETTERS = "abcdefghijklmnopqrstuvwxyz"


def word_for(k):
    word = ""
    while True:
        word += LETTERS[k % 26]
        k //= 26
        if k == 0:
            return word


def main():
    n = int(sys.stdin.readline())
    seed = 42
    words = []
    for _ in range(n):
        seed = (seed * 1103515245 + 12345) % 2147483648
        words.append(word_for(seed % 20000))
    text = " ".join(words)
    counts = {}
    for word in text.split(" "):
        counts[word] = counts.get(word, 0) + 1
    print(len(counts))
    top = sorted(counts.items(), key=lambda e: (-e[1], e[0]))[:5]
    for word, count in top:
        print("%s %d" % (word, count))


main()
