#include <algorithm>
#include <charconv>
#include <cinttypes>
#include <cstdint>
#include <cstdio>
#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace {

constexpr std::string_view LETTERS = "abcdefghijklmnopqrstuvwxyz";
constexpr std::string_view OPERATORS = "+-*/=();";
constexpr int64_t MODULUS = 1000000007;

struct Rng {
    int64_t state;

    int64_t next(int64_t bound) {
        state = (state * 1103515245 + 12345) % 2147483648;
        return (state / 65536) % bound;
    }
};

bool is_ascii_whitespace(char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\f' || c == '\r';
}

bool is_ascii_alphabetic(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}

bool is_ascii_digit(char c) {
    return c >= '0' && c <= '9';
}

std::optional<int64_t> parse_int(std::string_view text) {
    int64_t value = 0;
    const auto result = std::from_chars(text.data(), text.data() + text.size(), value);
    if (result.ec != std::errc() || result.ptr != text.data() + text.size()) {
        return std::nullopt;
    }
    return value;
}

void push_word(std::string& text, int64_t k) {
    do {
        text.push_back(LETTERS[k % 26]);
        k /= 26;
    } while (k != 0);
}

std::string generate(size_t count) {
    Rng rng{7};
    std::string text;
    for (size_t i = 0; i < count; ++i) {
        const int64_t kind = rng.next(4);
        if (kind < 2) {
            push_word(text, rng.next(3000));
        } else if (kind == 2) {
            text += std::to_string(rng.next(100000));
        } else {
            text.push_back(OPERATORS[rng.next(8)]);
        }
        if (kind == 2 || rng.next(3) == 0) {
            text.push_back(' ');
        }
    }
    return text;
}

struct Summary {
    std::vector<std::string_view> tokens;
    std::unordered_map<std::string_view, int64_t> idents;
    int64_t number_sum = 0;
};

Summary scan(std::string_view text) {
    Summary summary;
    size_t i = 0;
    while (i < text.size()) {
        const char c = text[i];
        const size_t start = i;
        if (is_ascii_whitespace(c)) {
            ++i;
            continue;
        }
        if (is_ascii_alphabetic(c)) {
            while (i < text.size() && is_ascii_alphabetic(text[i])) {
                ++i;
            }
            ++summary.idents[text.substr(start, i - start)];
        } else if (is_ascii_digit(c)) {
            while (i < text.size() && is_ascii_digit(text[i])) {
                ++i;
            }
            const int64_t value = parse_int(text.substr(start, i - start)).value();
            summary.number_sum = (summary.number_sum + value) % MODULUS;
        } else {
            ++i;
        }
        summary.tokens.push_back(text.substr(start, i - start));
    }
    return summary;
}

}

int main() {
    std::ios::sync_with_stdio(false);
    std::string line;
    std::getline(std::cin, line);
    const size_t n = std::stoull(line);
    const std::string text = generate(n);
    const Summary summary = scan(text);
    int64_t weighted = 0;
    for (const auto& [ident, count] : summary.idents) {
        weighted = (weighted + count * static_cast<int64_t>(ident.size())) % MODULUS;
    }
    size_t longest = 0;
    for (const std::string_view token : summary.tokens) {
        longest = std::max(longest, token.size());
    }
    std::printf("%zu %zu %" PRId64 " %" PRId64 " %zu\n", summary.tokens.size(), summary.idents.size(), summary.number_sum, weighted, longest);
}
