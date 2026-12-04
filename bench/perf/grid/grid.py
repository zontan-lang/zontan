import sys


def sequence(length, seed):
    state = seed
    result = []
    for _ in range(length):
        state = (state * 1103515245 + 12345) % 2147483648
        result.append((state // 65536) % 4)
    return result


def lcs_table(a, b):
    table = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        row, above = table[i], table[i - 1]
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                row[j] = above[j - 1] + 1
            else:
                row[j] = max(above[j], row[j - 1])
    return table


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        current = [i]
        for j in range(1, len(b) + 1):
            substitute = previous[j - 1] + (0 if a[i - 1] == b[j - 1] else 1)
            current.append(min(substitute, previous[j] + 1, current[j - 1] + 1))
        previous = current
    return previous[len(b)]


def main():
    n = int(sys.stdin.readline())
    a = sequence(n, 3)
    b = sequence(n + n // 10, 5)
    table = lcs_table(a, b)
    diagonal = 0
    for k in range(len(a) + 1):
        diagonal = (diagonal + table[k][k * len(b) // len(a)]) % 1000000007
    print("%d %d %d" % (table[len(a)][len(b)], diagonal, edit_distance(a, b)))


main()
