#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { ESC = 27, SEQUENCE_LIMIT = 32 };

static const unsigned char *in;

static void show_bytes(const char *name, size_t start, size_t end) {
    printf("%s(", name);
    fwrite(in + start, 1, end - start, stdout);
    printf(")\n");
}

static size_t unknown(size_t start, size_t end) {
    printf("Unknown(b\"");
    for (size_t i = start; i < end; i++) {
        unsigned c = in[i];
        if (c == '\n') printf("\\n");
        else if (c == '\t') printf("\\t");
        else if (c == '\r') printf("\\r");
        else if (c == 0) printf("\\0");
        else if (c == '\\' || c == '"') printf("\\%c", c);
        else if (c >= 32 && c < 127) putchar(c);
        else printf("\\x%02x", c);
    }
    printf("\")\n");
    return end - start;
}

static size_t named(const char *name, size_t used) {
    printf("%s\n", name);
    return used;
}

static size_t ascii(unsigned c) {
    if (c == '\r' || c == '\n') return named("Enter", 1);
    if (c == '\t') return named("Tab", 1);
    if (c == 127 || c == 8) return named("Backspace", 1);
    if (c == 0 || (c >= 28 && c < 32)) printf("Ctrl(%c)\n", c + 64);
    else if (c < 32) printf("Ctrl(%c)\n", c + 96);
    else printf("Char(%c)\n", c);
    return 1;
}

static long utf8_extent(size_t start, size_t end) {
    unsigned lead = in[start];
    long size = lead >= 0xc2 && lead <= 0xdf ? 2 : lead >= 0xe0 && lead <= 0xef ? 3 : lead >= 0xf0 && lead <= 0xf4 ? 4 : 0;
    if (size == 0) return -1;
    for (size_t at = start + 1; at < start + size; at++) {
        if (at >= end) return 0;
        unsigned low = 0x80, high = 0xbf;
        if (at == start + 1) {
            if (lead == 0xe0) low = 0xa0;
            if (lead == 0xf0) low = 0x90;
            if (lead == 0xed) high = 0x9f;
            if (lead == 0xf4) high = 0x8f;
        }
        if (in[at] < low || in[at] > high) return (long)start - (long)at;
    }
    return size;
}

static const char *letter(unsigned final) {
    switch (final) {
    case 'A': return "Up";
    case 'B': return "Down";
    case 'C': return "Right";
    case 'D': return "Left";
    case 'H': return "Home";
    case 'F': return "End";
    }
    return NULL;
}

static int is(const unsigned char *p, size_t n, const char *text) {
    return n == strlen(text) && memcmp(p, text, n) == 0;
}

static int tilde(const unsigned char *p, size_t n) {
    static const char *const functions[] = {"11", "12", "13", "14", "15", "17", "18", "19", "20", "21", "23", "24"};
    if (is(p, n, "1") || is(p, n, "7")) return printf("Home\n");
    if (is(p, n, "4") || is(p, n, "8")) return printf("End\n");
    if (is(p, n, "2")) return printf("Insert\n");
    if (is(p, n, "3")) return printf("Delete\n");
    if (is(p, n, "5")) return printf("PageUp\n");
    if (is(p, n, "6")) return printf("PageDown\n");
    for (int i = 0; i < 12; i++) {
        if (is(p, n, functions[i])) return printf("Function(%d)\n", i + 1);
    }
    return 0;
}

static size_t csi(size_t start, size_t end) {
    size_t at = start + 2;
    while (at < end && at - start < SEQUENCE_LIMIT) {
        unsigned c = in[at];
        if (c >= 64 && c < 127) {
            const unsigned char *params = in + start + 2;
            size_t n = at - start - 2;
            if ((n == 0 || is(params, n, "1")) && letter(c)) return named(letter(c), at + 1 - start);
            if (c == '~' && tilde(params, n)) return at + 1 - start;
            return unknown(start, at + 1);
        }
        if (c < 32 || c > 63) {
            if (at == start + 2) return named("Alt([)", 2);
            return unknown(start, at);
        }
        at++;
    }
    if (at - start >= SEQUENCE_LIMIT) return unknown(start, at);
    if (at == start + 2) return named("Alt([)", 2);
    return unknown(start, end);
}

static size_t ss3(size_t start, size_t end) {
    if (start + 2 >= end) return named("Alt(O)", 2);
    unsigned final = in[start + 2];
    if (final < 64 || final >= 127) return named("Alt(O)", 2);
    if (letter(final)) return named(letter(final), 3);
    if (final >= 'P' && final <= 'S') {
        printf("Function(%u)\n", final - 79);
        return 3;
    }
    return unknown(start, start + 3);
}

static size_t escape(size_t start, size_t end) {
    if (start + 1 >= end) return named("Escape", 1);
    unsigned next = in[start + 1];
    if (next == '[') return csi(start, end);
    if (next == 'O') return ss3(start, end);
    if (next >= 32 && next < 127) {
        show_bytes("Alt", start + 1, start + 2);
        return 2;
    }
    if (next >= 0x80) {
        long extent = utf8_extent(start + 1, end);
        if (extent > 0) {
            show_bytes("Alt", start + 1, start + 1 + extent);
            return 1 + extent;
        }
        if (extent == 0) return unknown(start, end);
    }
    return named("Escape", 1);
}

static size_t key(size_t start, size_t end) {
    unsigned first = in[start];
    if (first == ESC) return escape(start, end);
    if (first < 0x80) return ascii(first);
    long extent = utf8_extent(start, end);
    if (extent > 0) {
        show_bytes("Char", start, start + extent);
        return extent;
    }
    if (extent < 0) return unknown(start, start - extent);
    return unknown(start, end);
}

int main(void) {
    size_t cap = 1 << 16, len = 0, n;
    unsigned char *buffer = malloc(cap);
    while ((n = fread(buffer + len, 1, cap - len, stdin)) > 0) {
        len += n;
        if (len == cap) buffer = realloc(buffer, cap *= 2);
    }
    in = buffer;
    for (size_t at = 0; at < len;) at += key(at, len);
    printf("EndOfInput\n");
    return 0;
}
